from pathlib import Path

import pytest

from local_ai import AiUnavailableError, InvalidAnswerError
from notes import Concepto, NotaSeccion, ResumenGlobal, Tarjeta
from pdf_factory import write_pdf
from pipeline import ExistingNotePolicy, Stage, generate_notes


class FakeStudyModel:
    """Answers instantly; can fail at chosen calls (1-based)."""

    def __init__(self, failures=None):
        self.failures = failures or {}
        self.section_calls = 0
        self.overview_inputs = []

    def summarize_section(self, text):
        self.section_calls += 1
        if self.section_calls in self.failures:
            raise self.failures[self.section_calls]
        return NotaSeccion(
            titulo=f"Sección {self.section_calls}.",
            puntos_clave=["idea " * 40] * 4,
            conceptos=[Concepto(termino="Virus", definicion="Programa dañino.")],
            tarjetas=[Tarjeta(pregunta="¿Qué es?", respuesta="Un programa.")],
        )

    def summarize_overview(self, text):
        self.overview_inputs.append(text)
        return ResumenGlobal(resumen="Resumen general", tags=["seguridad"])


def make_pdf(folder, name="tema.pdf", pages=1, lines_per_page=1):
    folder.mkdir(parents=True, exist_ok=True)
    page = [(50, 780 - 10 * n, f"Frase {n} " + "x" * 60 + ".") for n in range(lines_per_page)]
    return write_pdf(folder / name, [page] * pages)


def run(pdf_paths, output_dir, model=None, policy=ExistingNotePolicy.KEEP, **options):
    snapshots = []
    for documents in generate_notes(
        pdf_paths, output_dir, model or FakeStudyModel(), policy, **options
    ):
        snapshots.append([(d.stage, d.current_part, d.part_count) for d in documents])
    return documents, snapshots


# ------------------------------------------------------------------ progress
def test_progress_is_reported_before_each_part_is_summarized(tmp_path):
    pdf_path = make_pdf(tmp_path, lines_per_page=70)

    _, snapshots = run([pdf_path], tmp_path / "out")

    assert [s[0] for s in snapshots] == [
        (Stage.READING, 0, 0),
        (Stage.SUMMARIZING, 1, 2),
        (Stage.SUMMARIZING, 2, 2),
        (Stage.OVERVIEW, 2, 2),
        (Stage.OVERVIEW, 2, 2),  # last chance to stop before saving
        (Stage.DONE, 2, 2),
    ]


def test_remaining_documents_are_shown_as_waiting(tmp_path):
    pdf_paths = [make_pdf(tmp_path, "a.pdf"), make_pdf(tmp_path, "b.pdf")]

    _, snapshots = run(pdf_paths, tmp_path / "out")

    assert snapshots[0][1][0] is Stage.WAITING


def test_remaining_time_is_estimated_from_finished_parts(tmp_path):
    ticks = iter(range(0, 1000, 10))
    estimates = [
        documents[0].seconds_left
        for documents in generate_notes(
            [make_pdf(tmp_path, pages=2, lines_per_page=70)],
            tmp_path / "out",
            FakeStudyModel(),
            ExistingNotePolicy.KEEP,
            clock=lambda: next(ticks),
        )
        if documents[0].stage is Stage.SUMMARIZING
    ]

    assert estimates[0] is None
    assert estimates[1] > estimates[-1] > 0


# ------------------------------------------------------------ existing notes
def test_existing_note_is_kept_and_the_new_one_gets_another_name(tmp_path):
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    (output_dir / "tema.md").write_text("editado a mano", encoding="utf-8")

    documents, _ = run([make_pdf(tmp_path)], output_dir)

    assert (output_dir / "tema.md").read_text(encoding="utf-8") == "editado a mano"
    assert documents[0].note_path == output_dir / "tema (2).md"
    assert documents[0].note_path.exists()


def test_extracted_text_follows_the_name_of_its_note(tmp_path):
    output_dir = tmp_path / "out"
    run([make_pdf(tmp_path)], output_dir)
    run([make_pdf(tmp_path)], output_dir)

    assert sorted(p.name for p in (output_dir / "_limpios").iterdir()) == [
        "tema (2).md", "tema.md",
    ]


def test_existing_note_is_replaced_when_requested(tmp_path):
    output_dir = tmp_path / "out"
    run([make_pdf(tmp_path)], output_dir)
    (output_dir / "tema.md").write_text("viejo", encoding="utf-8")

    run([make_pdf(tmp_path)], output_dir, policy=ExistingNotePolicy.REPLACE)

    assert [p.name for p in output_dir.glob("*.md")] == ["tema.md"]
    assert "viejo" not in (output_dir / "tema.md").read_text(encoding="utf-8")


def test_replacing_never_overwrites_a_note_created_in_the_same_run(tmp_path):
    pdf_paths = [make_pdf(tmp_path / "a"), make_pdf(tmp_path / "b")]

    documents, _ = run(
        pdf_paths, tmp_path / "out", policy=ExistingNotePolicy.REPLACE
    )

    assert documents[0].note_path != documents[1].note_path


def test_incomplete_note_does_not_replace_an_existing_one(tmp_path):
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    (output_dir / "tema.md").write_text("completo", encoding="utf-8")
    model = FakeStudyModel({1: InvalidAnswerError("x")})

    run(
        [make_pdf(tmp_path, lines_per_page=70)], output_dir, model,
        ExistingNotePolicy.REPLACE,
    )

    assert (output_dir / "tema.md").read_text(encoding="utf-8") == "completo"


# ------------------------------------------------------------------ warnings
def test_failed_part_is_reported_on_screen_and_inside_the_note(tmp_path):
    model = FakeStudyModel({1: InvalidAnswerError("x")})

    documents, _ = run([make_pdf(tmp_path, lines_per_page=70)], tmp_path / "out", model)

    assert documents[0].stage is Stage.DONE
    assert "parte 1 de 2" in documents[0].warnings[0]
    note = documents[0].note_path.read_text(encoding="utf-8")
    assert "> [!warning] Apunte incompleto" in note
    assert documents[0].warnings[0] in note


def test_pages_without_text_are_reported(tmp_path):
    words = [(50, 700, "Contenido con texto.")]
    pdf_path = write_pdf(tmp_path / "mixto.pdf", [words, [], words, []])

    documents, _ = run([pdf_path], tmp_path / "out")

    assert "2 y 4" in documents[0].warnings[0]


def test_complete_note_has_no_warning(tmp_path):
    documents, _ = run([make_pdf(tmp_path)], tmp_path / "out")

    assert documents[0].warnings == []
    assert "[!warning]" not in documents[0].note_path.read_text(encoding="utf-8")


# ------------------------------------------------------- parts without content
class PartlyEmptyModel(FakeStudyModel):
    """Finds nothing useful in the chosen parts (1-based)."""

    def __init__(self, empty_parts):
        super().__init__()
        self.empty_parts = empty_parts

    def summarize_section(self, text):
        section = super().summarize_section(text)
        if self.section_calls in self.empty_parts:
            return NotaSeccion(titulo="Nada", puntos_clave=[], conceptos=[], tarjetas=[])
        return section


def test_part_without_content_is_reported_with_its_first_words(tmp_path):
    pdf_path = make_pdf(tmp_path, lines_per_page=70)

    documents, _ = run([pdf_path], tmp_path / "out", PartlyEmptyModel({1}))

    [notice] = documents[0].notices
    assert "parte 1 de 2" in notice
    assert "«Frase 0" in notice
    assert len(notice) < 200
    note = documents[0].note_path.read_text(encoding="utf-8")
    assert "> [!note] Partes sin contenido" in note
    assert notice in note


def test_part_without_content_does_not_make_the_note_incomplete(tmp_path):
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    (output_dir / "tema.md").write_text("viejo", encoding="utf-8")
    pdf_path = make_pdf(tmp_path, lines_per_page=70)

    documents, _ = run(
        [pdf_path], output_dir, PartlyEmptyModel({1}), ExistingNotePolicy.REPLACE
    )

    assert documents[0].warnings == []
    assert documents[0].note_path == output_dir / "tema.md"
    assert "[!warning]" not in documents[0].note_path.read_text(encoding="utf-8")


def test_document_without_any_content_only_shows_the_error(tmp_path):
    pdf_path = make_pdf(tmp_path, lines_per_page=70)

    documents, _ = run([pdf_path], tmp_path / "out", PartlyEmptyModel({1, 2}))

    assert "otro modelo" in documents[0].error
    assert documents[0].notices == []


def test_note_with_content_in_every_part_has_no_notice(tmp_path):
    documents, _ = run([make_pdf(tmp_path)], tmp_path / "out")

    assert documents[0].notices == []
    assert "[!note]" not in documents[0].note_path.read_text(encoding="utf-8")


# -------------------------------------------------------------------- errors
def test_scanned_pdf_is_explained_without_calling_the_ai(tmp_path):
    model = FakeStudyModel()

    documents, _ = run(
        [write_pdf(tmp_path / "foto.pdf", [[], []])], tmp_path / "out", model
    )

    assert documents[0].stage is Stage.FAILED
    assert "escaneado" in documents[0].error
    assert model.section_calls == 0


def test_damaged_pdf_does_not_stop_the_next_one(tmp_path):
    damaged = tmp_path / "roto.pdf"
    damaged.write_bytes(b"esto no es un pdf")

    documents, _ = run([damaged, make_pdf(tmp_path)], tmp_path / "out")

    assert [d.stage for d in documents] == [Stage.FAILED, Stage.DONE]
    assert "dañado" in documents[0].error


def test_run_stops_when_the_ai_goes_off(tmp_path):
    model = FakeStudyModel({1: AiUnavailableError("La IA está apagada.")})
    pdf_paths = [make_pdf(tmp_path, "a.pdf"), make_pdf(tmp_path, "b.pdf")]

    documents, _ = run(pdf_paths, tmp_path / "out", model)

    assert [d.stage for d in documents] == [Stage.FAILED, Stage.FAILED]
    assert documents[0].error == "La IA está apagada."
    assert model.section_calls == 1


def test_all_parts_failing_is_an_error_instead_of_an_empty_note(tmp_path):
    model = FakeStudyModel({1: InvalidAnswerError("x")})

    documents, _ = run([make_pdf(tmp_path)], tmp_path / "out", model)

    assert documents[0].stage is Stage.FAILED
    assert "otro modelo" in documents[0].error
    assert list((tmp_path / "out").glob("*.md")) == []


def test_failed_overview_still_saves_the_note_with_a_warning(tmp_path):
    model = FakeStudyModel()

    def fail(text):
        raise InvalidAnswerError("x")

    model.summarize_overview = fail

    documents, _ = run([make_pdf(tmp_path)], tmp_path / "out", model)

    assert documents[0].stage is Stage.DONE
    assert "resumen general" in documents[0].warnings[0]


def test_unwritable_folder_is_explained(tmp_path):
    blocked = tmp_path / "archivo"
    blocked.write_text("no soy una carpeta")

    documents, _ = run([make_pdf(tmp_path)], blocked)

    assert documents[0].stage is Stage.FAILED
    assert "carpeta" in documents[0].error


# ------------------------------------------------------------------ overview
def test_overview_of_a_long_document_includes_its_last_section(tmp_path):
    model = FakeStudyModel()
    pdf_path = make_pdf(tmp_path, pages=50, lines_per_page=70)

    run([pdf_path], tmp_path / "out", model)

    assert model.section_calls > 50
    assert f"Sección {model.section_calls}." in model.overview_inputs[0]
    assert len(model.overview_inputs[0]) < 17_000


@pytest.mark.parametrize("use_wikilinks", [True, False])
def test_wikilinks_are_optional(tmp_path, use_wikilinks):
    documents, _ = run(
        [make_pdf(tmp_path)], tmp_path / "out", use_wikilinks=use_wikilinks
    )

    note = documents[0].note_path.read_text(encoding="utf-8")
    assert ("[[Virus]]" in note) is use_wikilinks


# -------------------------------------------------------- stopping and safety
def test_stopping_during_the_overview_leaves_the_existing_note_untouched(tmp_path):
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    (output_dir / "tema.md").write_text("original", encoding="utf-8")
    model = FakeStudyModel()
    run_in_progress = generate_notes(
        [make_pdf(tmp_path)], output_dir, model, ExistingNotePolicy.REPLACE
    )

    while not model.overview_inputs:  # the page stops between two reports
        next(run_in_progress)
    run_in_progress.close()

    assert (output_dir / "tema.md").read_text(encoding="utf-8") == "original"


def test_failed_write_keeps_the_old_note_and_leaves_no_leftovers(tmp_path, monkeypatch):
    output_dir = tmp_path / "out"
    run([make_pdf(tmp_path)], output_dir)
    (output_dir / "tema.md").write_text("original", encoding="utf-8")
    write_text = Path.write_text

    def write_half_and_fail(path, text, **options):
        write_text(path, text[:5], **options)
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", write_half_and_fail)
    documents, _ = run(
        [make_pdf(tmp_path)], output_dir, policy=ExistingNotePolicy.REPLACE
    )

    assert documents[0].stage is Stage.FAILED
    assert (output_dir / "tema.md").read_text(encoding="utf-8") == "original"
    assert sorted(p.name for p in output_dir.iterdir()) == ["_limpios", "tema.md"]


def test_missing_pdf_is_not_blamed_on_the_output_folder(tmp_path):
    documents, _ = run([tmp_path / "borrado.pdf"], tmp_path / "out")

    assert "vuelve a cargarlo" in documents[0].error
    assert "carpeta" not in documents[0].error


def test_unexpected_error_affects_only_its_document(tmp_path):
    model = FakeStudyModel({1: ValueError("inesperado")})
    pdf_paths = [make_pdf(tmp_path, "a.pdf"), make_pdf(tmp_path, "b.pdf")]

    documents, _ = run(pdf_paths, tmp_path / "out", model)

    assert [d.stage for d in documents] == [Stage.FAILED, Stage.DONE]
    assert "inesperado" in documents[0].error
