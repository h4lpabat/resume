"""Turns PDFs into study notes saved on disk, reporting progress along the way."""

from __future__ import annotations

import logging
import textwrap
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Protocol

from file_storage import EXTRACTED_TEXT_FOLDER, write_safely
from local_ai import AiUnavailableError, InvalidAnswerError
from notes import NotaSeccion, ResumenGlobal, render_obsidian
from pdf_text import UnreadablePdfError, clean_pages, extract_pages, split_text

MAX_EXCERPT_CHARS = 60  # enough to find the passage in the PDF
MAX_OVERVIEW_CHARS = 16_000  # fits in the model context together with the answer

logger = logging.getLogger(__name__)


class StudyModel(Protocol):
    def summarize_section(self, text: str) -> NotaSeccion: ...

    def summarize_overview(self, text: str) -> ResumenGlobal: ...


class ExistingNotePolicy(Enum):
    KEEP = "keep"
    REPLACE = "replace"


class Stage(Enum):
    WAITING = auto()
    READING = auto()
    SUMMARIZING = auto()
    OVERVIEW = auto()
    DONE = auto()
    FAILED = auto()


@dataclass
class DocumentProgress:
    name: str
    stage: Stage = Stage.WAITING
    current_part: int = 0
    part_count: int = 0
    seconds_left: float | None = None
    note_path: Path | None = None
    warnings: list[str] = field(default_factory=list)  # the note is incomplete
    notices: list[str] = field(default_factory=list)  # worth a look, maybe normal
    error: str | None = None
    overview: ResumenGlobal | None = None
    sections: list[NotaSeccion] = field(default_factory=list)
    extracted_text: str = ""


class DocumentError(Exception):
    """One document cannot become a note; its message is shown to the user."""


def generate_notes(
    pdf_paths: list[Path],
    output_dir: Path,
    study_model: StudyModel,
    existing_note_policy: ExistingNotePolicy,
    use_wikilinks: bool = False,
    clock: Callable[[], float] = time.monotonic,
) -> Iterator[list[DocumentProgress]]:
    """Yield the state of every document each time something changes."""
    documents = [DocumentProgress(pdf_path.name) for pdf_path in pdf_paths]
    created_notes: set[Path] = set()

    for position, (pdf_path, document) in enumerate(zip(pdf_paths, documents)):
        try:
            for _ in _summarize_document(pdf_path, document, output_dir, study_model, clock):
                yield documents
            document.note_path = _choose_note_path(
                output_dir, pdf_path.stem, document, existing_note_policy, created_notes
            )
            _save_note(pdf_path, document, use_wikilinks)
            created_notes.add(document.note_path)
            document.stage = Stage.DONE
        except AiUnavailableError as error:
            for pending in documents[position:]:
                _mark_failed(pending, str(error))
            yield documents
            return
        except (DocumentError, UnreadablePdfError) as error:
            _mark_failed(document, str(error))
        except OSError:
            _mark_failed(
                document,
                f"No se pudo guardar en la carpeta «{output_dir}». Revisa que exista y "
                "que tengas permiso, o elige otra.",
            )
        except Exception as error:  # one broken document must not stop the others
            logger.exception("Unexpected error while processing %s", pdf_path.name)
            _mark_failed(document, f"Ocurrió un error inesperado: {error}")
        yield documents


def _mark_failed(document: DocumentProgress, message: str) -> None:
    document.stage = Stage.FAILED
    document.error = message
    document.note_path = None


def _summarize_document(
    pdf_path: Path,
    document: DocumentProgress,
    output_dir: Path,
    study_model: StudyModel,
    clock: Callable[[], float],
) -> Iterator[None]:
    document.stage = Stage.READING
    yield
    # Fails now, instead of after minutes of work, when the folder is not writable.
    (output_dir / EXTRACTED_TEXT_FOLDER).mkdir(parents=True, exist_ok=True)
    parts = _read_parts(pdf_path, document)

    document.stage = Stage.SUMMARIZING
    document.part_count = len(parts)
    started_at = clock()
    for part_number, part in enumerate(parts, 1):
        document.current_part = part_number
        finished_parts = part_number - 1
        if finished_parts:
            seconds_per_part = (clock() - started_at) / finished_parts
            document.seconds_left = seconds_per_part * (len(parts) - finished_parts)
        yield
        try:
            section = study_model.summarize_section(part)
        except InvalidAnswerError:
            document.warnings.append(
                f"Falta la parte {part_number} de {len(parts)}: la IA no pudo resumirla."
            )
            continue
        if section.puntos_clave or section.conceptos or section.tarjetas:
            document.sections.append(section)
        else:
            document.notices.append(_describe_empty_part(part_number, len(parts), part))

    if not document.sections:
        document.notices.clear()  # the error already covers every part
        raise DocumentError(
            "La IA no obtuvo contenido útil de este PDF. Prueba con otro modelo en "
            "«Más opciones»."
        )

    document.stage = Stage.OVERVIEW
    document.seconds_left = None
    yield
    try:
        document.overview = study_model.summarize_overview(
            _build_overview_input(document.sections)
        )
    except InvalidAnswerError:
        document.overview = ResumenGlobal(resumen="", tags=[])
        document.warnings.append("Falta el resumen general: la IA no pudo escribirlo.")
    # A run stopped while the overview was being written ends here, before saving.
    yield


def _read_parts(pdf_path: Path, document: DocumentProgress) -> list[str]:
    pages = extract_pages(pdf_path)
    document_text = clean_pages(pages)
    if not document_text:
        raise DocumentError(
            "Este PDF no tiene texto que se pueda leer. Seguramente está escaneado: sus "
            "páginas son fotos."
        )
    document.extracted_text = document_text
    pages_without_text = [
        str(page_number) for page_number, page in enumerate(pages, 1) if not page.strip()
    ]
    if pages_without_text:
        document.warnings.append(_describe_pages_without_text(pages_without_text))
    return split_text(document_text)


def _describe_pages_without_text(page_numbers: list[str]) -> str:
    if len(page_numbers) == 1:
        return (
            f"La página {page_numbers[0]} no tiene texto legible. Si es una foto o un "
            "gráfico, su contenido no está en el apunte."
        )
    listed = f"{', '.join(page_numbers[:-1])} y {page_numbers[-1]}"
    return (
        f"Las páginas {listed} no tienen texto legible. Si son fotos o gráficos, su "
        "contenido no está en el apunte."
    )


def _describe_empty_part(part_number: int, part_count: int, text: str) -> str:
    first_words = textwrap.shorten(text, MAX_EXCERPT_CHARS, placeholder="…")
    return (
        f"La parte {part_number} de {part_count} no dio contenido. Es normal en portadas "
        f"o publicidad; si no lo es, revísala en el PDF. Empieza así: «{first_words}»"
    )


def _build_overview_input(sections: list[NotaSeccion]) -> str:
    """Share the available space evenly, so the last sections are never left out."""
    max_section_chars = MAX_OVERVIEW_CHARS // len(sections) - 1
    return "\n".join(
        f"{section.titulo}: {'; '.join(section.puntos_clave[:4])}"[:max_section_chars]
        for section in sections
    )


def _choose_note_path(
    output_dir: Path,
    stem: str,
    document: DocumentProgress,
    existing_note_policy: ExistingNotePolicy,
    created_notes: set[Path],
) -> Path:
    """Replace a note only on request, when complete and not from this same run."""
    note_path = output_dir / f"{stem}.md"
    can_replace = (
        existing_note_policy is ExistingNotePolicy.REPLACE
        and not document.warnings
        and note_path not in created_notes
    )
    if can_replace:
        return note_path
    copy_number = 2
    while note_path.exists():
        note_path = output_dir / f"{stem} ({copy_number}).md"
        copy_number += 1
    return note_path


def _save_note(pdf_path: Path, document: DocumentProgress, use_wikilinks: bool) -> None:
    note_path = document.note_path
    note = render_obsidian(
        pdf_path.stem.replace("_", " "),
        pdf_path.name,
        document.overview,
        document.sections,
        use_wikilinks,
        document.warnings,
        document.notices,
    )
    extracted_text_path = note_path.parent / EXTRACTED_TEXT_FOLDER / note_path.name
    write_safely(extracted_text_path, document.extracted_text)
    write_safely(note_path, note)
