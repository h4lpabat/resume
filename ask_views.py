"""HTML fragments of the "Preguntar" tab. Every dynamic text is escaped."""

from __future__ import annotations

import re
from html import escape

from document_search import Passage
from views import icon

EXCERPT_CHARS = 400
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
BOLD = re.compile(r"\*\*(.+?)\*\*")
HEADING = re.compile(r"^\s*#{1,6}\s+")


def render_answer(text: str) -> str:
    """Escaped answer with paragraphs, lists and bold; never links or images,
    so nothing written by the AI can make the page contact the internet."""
    blocks = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if all(BULLET.match(line) for line in lines):
            items = "".join(f"<li>{_inline(BULLET.sub('', line))}</li>" for line in lines)
            blocks.append(f"<ul>{items}</ul>")
        else:
            blocks.append("<p>" + "<br>".join(_inline(line) for line in lines) + "</p>")
    return "".join(blocks)


def _inline(line: str) -> str:
    line = HEADING.sub("", line)
    return BOLD.sub(r"<strong>\1</strong>", escape(line.strip()))


def render_ask_intro() -> str:
    return (
        '<div class="empty-state"><p><strong>Pregunta lo que quieras sobre tus '
        "documentos.</strong></p><p>La respuesta usa solo lo que dicen tus PDFs y te "
        "muestra qué partes revisó.</p></div>"
    )


def render_no_documents(folder_text: str) -> str:
    return (
        '<div class="empty-state"><p><strong>Todavía no hay documentos en esta '
        "carpeta.</strong></p><p>Crea apuntes de tus PDFs en la pestaña «Crear apuntes» "
        f"y vuelve aquí a preguntar. Carpeta: {escape(folder_text)}</p></div>"
    )


def render_working(text: str) -> str:
    return f'<p class="working-status" role="status">{icon("working")}<span>{escape(text)}</span></p>'


def render_sources(passages: list[Passage]) -> str:
    """Documents used for the answer, most related first, with the passages read."""
    passages_by_source: dict[str, list[str]] = {}
    for passage in passages:
        passages_by_source.setdefault(passage.source, []).append(passage.text)
    if not passages_by_source:
        return ""
    items = "".join(
        f'<details class="card"><summary>{escape(source)}</summary>'
        + "".join(f"<p>{escape(_shorten(text))}</p>" for text in texts)
        + "</details>"
        for source, texts in passages_by_source.items()
    )
    return (
        '<section class="sources" aria-label="Documentos consultados">'
        "<h3>Lo que revisó la IA</h3><p>Partes de tus documentos más relacionadas con "
        f"la pregunta. Ábrelas para confirmar la respuesta.</p>{items}</section>"
    )


def _shorten(text: str) -> str:
    if len(text) <= EXCERPT_CHARS:
        return text
    return text[:EXCERPT_CHARS].rsplit(" ", 1)[0] + "…"
