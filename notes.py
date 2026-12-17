"""Study note: content returned by the model and its Obsidian rendering."""

from __future__ import annotations

import re
import unicodedata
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
    decomposed = unicodedata.normalize("NFD", term.casefold().replace("ñ", ENYE_MARK))
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(without_accents.split())


def _merge_repeated_concepts(sections: list[NotaSeccion]) -> list[list[Concepto]]:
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


def render_obsidian(
    titulo: str,
    origen: str,
    glob: ResumenGlobal,
    secciones: list[NotaSeccion],
    wikilinks: bool,
) -> str:
    tags = ["resumen"] + [_tag(t) for t in glob.tags if _tag(t)]
    out = [
        "---",
        f'titulo: "{titulo}"',
        f'origen: "{origen}"',
        f"fecha: {date.today().isoformat()}",
        f"tags: [{', '.join(dict.fromkeys(tags))}]",
        "---",
        "",
        f"# {titulo}",
        "",
        _callout("abstract", "Resumen general", glob.resumen),
        "",
    ]

    tarjetas_total: list[Tarjeta] = []
    for s, conceptos in zip(secciones, _merge_repeated_concepts(secciones)):
        out += [f"## {s.titulo}", ""]
        out += [f"- {p}" for p in s.puntos_clave]
        out.append("")
        for c in conceptos:
            nombre = f"[[{c.termino}]]" if wikilinks else f"**{c.termino}**"
            out += [
                _callout("info", c.termino, f"{nombre}: {c.definicion}", plegable=True),
                "",
            ]
        tarjetas_total += s.tarjetas

    # Tarjetas de repaso al final, sin duplicados
    vistas, unicas = set(), []
    for t in tarjetas_total:
        clave = t.pregunta.strip().lower()
        if clave not in vistas:
            vistas.add(clave)
            unicas.append(t)
    if unicas:
        out += ["## Tarjetas de repaso", ""]
        for t in unicas:
            out += [
                _callout("question", t.pregunta.strip(), t.respuesta, plegable=True),
                "",
            ]

    return "\n".join(out).rstrip() + "\n"
