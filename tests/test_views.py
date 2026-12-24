from pathlib import Path

from notes import Concepto, NotaSeccion, ResumenGlobal, Tarjeta
from pipeline import DocumentProgress, Stage
from views import render_ai_status, render_note_preview, render_progress


def document(name="tema.pdf", **fields):
    return DocumentProgress(name=name, **fields)


def test_progress_names_the_current_part_and_the_time_left():
    html = render_progress(
        [document(stage=Stage.SUMMARIZING, current_part=3, part_count=10, seconds_left=170)]
    )

    assert "Resumiendo parte 3 de 10" in html
    assert "unos 3 min" in html
    assert 'role="progressbar"' in html
    assert 'aria-valuenow="20"' in html  # two of ten parts are finished


def test_progress_escapes_file_names():
    html = render_progress([document("<img src=x>.pdf", stage=Stage.WAITING)])

    assert "<img" not in html


def test_finished_document_tells_where_it_was_saved_and_its_warnings():
    html = render_progress(
        [document(stage=Stage.DONE, note_path=Path("out/tema (2).md"), warnings=["Falta algo."])]
    )

    assert "tema (2).md" in html
    assert "Falta algo." in html


def test_failed_document_shows_its_error():
    html = render_progress([document(stage=Stage.FAILED, error="El PDF está dañado.")])

    assert "El PDF está dañado." in html


def test_empty_progress_explains_what_to_do():
    assert "PDF" in render_progress([])


def preview_document(**section_fields):
    section = NotaSeccion(
        **{"titulo": "S", "puntos_clave": [], "conceptos": [], "tarjetas": []}
        | section_fields
    )
    return document(
        stage=Stage.DONE,
        overview=ResumenGlobal(resumen="Resumen <b>x</b>", tags=[]),
        sections=[section],
    )


def test_preview_shows_concepts_and_cards_as_expandable_items():
    html = render_note_preview(
        preview_document(
            conceptos=[Concepto(termino="Virus", definicion="Dañino.")],
            tarjetas=[Tarjeta(pregunta="¿Qué es?", respuesta="Un programa.")],
        )
    )

    assert "Virus" in html and "Dañino." in html
    assert "¿Qué es?</summary>" in html and "Un programa." in html


def test_preview_escapes_content_written_by_the_ai():
    html = render_note_preview(preview_document(puntos_clave=["<script>x</script>"]))

    assert "<script>" not in html and "<b>x</b>" not in html


def test_preview_shows_repeated_concepts_and_cards_once():
    repeated = preview_document(
        conceptos=[Concepto(termino="Virus", definicion="Corta.")] * 2,
        tarjetas=[Tarjeta(pregunta="¿Qué?", respuesta="Eso.")] * 2,
    )

    html = render_note_preview(repeated)

    assert html.count("Corta.") == 1 and html.count("Eso.") == 1


def test_preview_is_empty_without_a_finished_note():
    assert render_note_preview(None) == ""


def test_ai_status_explains_how_to_recover():
    html = render_ai_status(models=[], error="Abre Ollama.")

    assert "Abre Ollama." in html and 'role="status"' in html


def test_ai_status_without_models_tells_how_to_install_one():
    assert "ollama pull" in render_ai_status(models=[], error=None)


def test_finished_document_shows_notices_without_marking_it_as_incomplete():
    html = render_progress(
        [document(stage=Stage.DONE, note_path=Path("tema.md"), notices=["Empieza <así>."])]
    )

    assert '<ul class="notices"><li>Empieza &lt;así&gt;.</li></ul>' in html
    assert "Guardado como" in html
    assert "icon-done" in html
