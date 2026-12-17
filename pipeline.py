"""Turns a PDF into a study note saved on disk."""

from __future__ import annotations

from pathlib import Path

from local_ai import resumen_global, resumir_seccion
from notes import NotaSeccion, render_obsidian
from pdf_text import clean_pages, extract_pages, split_text

MAX_OVERVIEW_CHARS = 16_000  # fits in the model context together with the answer


def _build_overview_input(sections: list[NotaSeccion]) -> str:
    """Share the available space evenly, so the last sections are never left out."""
    max_section_chars = MAX_OVERVIEW_CHARS // len(sections) - 1
    return "\n".join(
        f"{section.titulo}: {'; '.join(section.puntos_clave[:4])}"[:max_section_chars]
        for section in sections
    )


def procesar_pdf(
    ruta: Path, modelo: str, n_tarjetas: int, wikilinks: bool, carpeta: Path, log
) -> Path:
    log(f"📄 Convirtiendo {ruta.name}…")
    limpio = clean_pages(extract_pages(ruta))
    (carpeta / "_limpios").mkdir(parents=True, exist_ok=True)
    (carpeta / "_limpios" / f"{ruta.stem}.md").write_text(limpio, encoding="utf-8")

    fragmentos = split_text(limpio)
    log(f"   {len(limpio):,} caracteres → {len(fragmentos)} fragmentos")

    secciones: list[NotaSeccion] = []
    for i, frag in enumerate(fragmentos, 1):
        log(f"   🧠 Resumiendo fragmento {i}/{len(fragmentos)}…")
        try:
            nota = resumir_seccion(modelo, frag, n_tarjetas)
        except RuntimeError as e:
            log(f"   ⚠️ Fragmento {i} omitido: {e}")
            continue
        if nota.puntos_clave or nota.conceptos or nota.tarjetas:
            secciones.append(nota)

    if not secciones:
        raise RuntimeError("No se obtuvo contenido útil de este PDF.")

    glob = resumen_global(modelo, _build_overview_input(secciones))

    md = render_obsidian(
        ruta.stem.replace("_", " "), ruta.name, glob, secciones, wikilinks
    )
    destino = carpeta / f"{ruta.stem}.md"
    destino.write_text(md, encoding="utf-8")
    return destino
