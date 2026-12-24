"""Study note: content returned by the model and its Obsidian rendering."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel, Field


# Field names are Spanish because the model reads them as part of the prompt.
class Concepto(BaseModel):
    termino: str
    definicion: str


class Tarjeta(BaseModel):
    pregunta: str
    respuesta: str


class NotaSeccion(BaseModel):
    titulo: str = Field(description="Título corto de la sección")
    puntos_clave: list[str]
    conceptos: list[Concepto]
    tarjetas: list[Tarjeta]


class ResumenGlobal(BaseModel):
    resumen: str = Field(description="Resumen general de 3 a 5 frases")
    tags: list[str] = Field(description="3 a 6 etiquetas de una o dos palabras")


def _tag(t: str) -> str:
    t = re.sub(r"[^\w\-/]", "", t.strip().lower().replace(" ", "-"))
    return t.lstrip("#-")


def _callout(tipo: str, titulo: str, cuerpo: str, plegable: bool = False) -> str:
    cabecera = f"> [!{tipo}]{'-' if plegable else ''} {titulo}".rstrip()
    lineas = [l for l in cuerpo.strip().splitlines()] or [""]
    return "\n".join([cabecera] + [f"> {l}" if l else ">" for l in lineas])


ENYE_MARK = "\0"  # keeps "año" and "ano" apart while accents are removed


def _normalize_term(term: str) -> str:
    composed = unicodedata.normalize("NFC", term.casefold())
    decomposed = unicodedata.normalize("NFD", composed.replace("ñ", ENYE_MARK))
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(without_accents.split())


def merge_repeated_concepts(sections: list[NotaSeccion]) -> list[list[Concepto]]:
    """Keep each concept once, where it first appears, with its longest definition."""
    merged: dict[str, Concepto] = {}
    concepts_by_section: list[list[Concepto]] = []
    for section in sections:
        new_concepts = []
        for concept in section.conceptos:
            key = _normalize_term(concept.termino)
            if key not in merged:
                merged[key] = concept.model_copy()
                new_concepts.append(merged[key])
            elif len(concept.definicion) > len(merged[key].definicion):
                merged[key].definicion = concept.definicion
        concepts_by_section.append(new_concepts)
    return concepts_by_section


def merge_repeated_cards(sections: list[NotaSeccion]) -> list[Tarjeta]:
    """Return every review card once, comparing their questions."""
    cards: dict[str, Tarjeta] = {}
    for section in sections:
        for card in section.tarjetas:
            cards.setdefault(card.pregunta.strip().lower(), card)
    return list(cards.values())


def render_obsidian(
    title: str,
    source_name: str,
    overview: ResumenGlobal,
    sections: list[NotaSeccion],
    use_wikilinks: bool,
    warnings: Sequence[str] = (),
    notices: Sequence[str] = (),
) -> str:
    tags = ["resumen"] + [_tag(tag) for tag in overview.tags if _tag(tag)]
    blocks = [
        "\n".join(
            [
                "---",
                f'titulo: "{title}"',
                f'origen: "{source_name}"',
                f"fecha: {date.today().isoformat()}",
                f"tags: [{', '.join(dict.fromkeys(tags))}]",
                "---",
            ]
        ),
        f"# {title}",
    ]
    if warnings:
        blocks.append(_callout("warning", "Apunte incompleto", "\n".join(warnings)))
    if notices:
        blocks.append(_callout("note", "Partes sin contenido", "\n".join(notices)))
    if overview.resumen:
        blocks.append(_callout("abstract", "Resumen general", overview.resumen))

    for section, concepts in zip(sections, merge_repeated_concepts(sections)):
        blocks.append(f"## {section.titulo}")
        if section.puntos_clave:
            blocks.append("\n".join(f"- {point}" for point in section.puntos_clave))
        for concept in concepts:
            term = f"[[{concept.termino}]]" if use_wikilinks else f"**{concept.termino}**"
            definition = f"{term}: {concept.definicion}"
            blocks.append(_callout("info", concept.termino, definition, plegable=True))

    cards = merge_repeated_cards(sections)
    if cards:
        blocks.append("## Tarjetas de repaso")
    for card in cards:
        blocks.append(
            _callout("question", card.pregunta.strip(), card.respuesta, plegable=True)
        )
    return "\n\n".join(blocks) + "\n"
