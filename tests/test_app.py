import pytest

import app
from local_ai import AiUnavailableError
from notes import NotaSeccion, ResumenGlobal
from pdf_factory import write_pdf
from pipeline import DocumentProgress, Stage


class FakeLocalAi:
    def __init__(self, model_name, cards_per_section):
        pass

    def summarize_section(self, text):
        return NotaSeccion(titulo="Redes", puntos_clave=["Punto"], conceptos=[], tarjetas=[])

    def summarize_overview(self, text):
        return ResumenGlobal(resumen="Resumen de prueba", tags=[])


@pytest.fixture
def ready_ai(monkeypatch):
    monkeypatch.setattr(app, "LocalAi", FakeLocalAi)
    monkeypatch.setattr(app, "list_chat_models", lambda: ["qwen2.5:14b"])


def turn_ai_off(monkeypatch):
    def fail():
        raise AiUnavailableError("La IA está apagada.")

    monkeypatch.setattr(app, "list_chat_models", fail)


def create(pdf_paths, output_dir, model="qwen2.5:14b"):
    return list(
        app.create_notes(pdf_paths, 3, str(output_dir), model, "keep", False)
    )


def test_missing_pdf_is_explained(ready_ai, tmp_path):
    [view] = create(None, tmp_path)

    assert "PDF" in view[app.message]["value"]


def test_ai_off_is_explained_before_starting(monkeypatch, tmp_path):
    turn_ai_off(monkeypatch)
    pdf_path = write_pdf(tmp_path / "tema.pdf", [[(50, 700, "Texto.")]])

    [view] = create([str(pdf_path)], tmp_path / "out")

    assert "La IA está apagada." in view[app.message]["value"]
    assert not (tmp_path / "out").exists()


def test_missing_model_is_explained(ready_ai, tmp_path):
    [view] = create(["tema.pdf"], tmp_path, model=None)

    assert "modelo" in view[app.message]["value"]


def test_create_button_is_blocked_only_while_working(ready_ai, tmp_path):
    pdf_path = write_pdf(tmp_path / "tema.pdf", [[(50, 700, "Texto.")]])

    views = create([str(pdf_path)], tmp_path / "out")

    assert all(view[app.create_button]["interactive"] is False for view in views[:-1])
    assert all(view[app.stop_button]["visible"] is True for view in views[:-1])
    assert views[-1][app.create_button]["interactive"] is True
    assert views[-1][app.stop_button]["visible"] is False


def test_finished_note_is_previewed_and_its_folder_can_be_opened(ready_ai, tmp_path):
    pdf_path = write_pdf(tmp_path / "tema.pdf", [[(50, 700, "Texto.")]])

    last_view = create([str(pdf_path)], tmp_path / "out")[-1]

    assert "Resumen de prueba" in last_view[app.preview]
    assert last_view[app.open_folder_button]["visible"] is True


def test_stopping_keeps_finished_documents_and_marks_the_rest():
    documents = [
        DocumentProgress("a.pdf", stage=Stage.FAILED, error="Dañado."),
        DocumentProgress("b.pdf", stage=Stage.SUMMARIZING, current_part=1, part_count=2),
    ]

    view = app.stop_creating(documents)

    assert "Dañado." in view[app.progress]
    assert "Detenido" in view[app.progress]
    assert view[app.create_button]["interactive"] is True


def test_refresh_keeps_the_selected_model(monkeypatch):
    monkeypatch.setattr(app, "list_chat_models", lambda: ["a:1b", "qwen2.5:14b"])

    assert app.refresh_ai("a:1b", None)[app.model_selector]["value"] == "a:1b"


def test_refresh_selects_an_installed_model_when_the_ai_comes_back(monkeypatch):
    monkeypatch.setattr(app, "list_chat_models", lambda: ["a:1b"])

    assert app.refresh_ai(None, None)[app.model_selector]["value"] == "a:1b"


def test_refresh_reports_the_ai_being_off(monkeypatch):
    turn_ai_off(monkeypatch)

    assert "La IA está apagada." in app.refresh_ai("a:1b", None)[app.ai_status]


def test_interface_makes_no_external_requests():
    assert app.ui.analytics_enabled is False
    assert "fonts.googleapis.com" not in "".join(app.THEME._stylesheets)


def test_existing_note_is_kept_by_default(ready_ai, tmp_path):
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    (output_dir / "tema.md").write_text("original", encoding="utf-8")
    pdf_path = write_pdf(tmp_path / "tema.pdf", [[(50, 700, "Texto.")]])

    list(
        app.create_notes(
            [str(pdf_path)], 3, str(output_dir), "m", app.existing_note_policy.value, False
        )
    )

    assert (output_dir / "tema.md").read_text(encoding="utf-8") == "original"
    assert (output_dir / "tema (2).md").exists()


def test_folder_copied_from_windows_with_quotes_is_accepted(ready_ai, tmp_path):
    pdf_path = write_pdf(tmp_path / "tema.pdf", [[(50, 700, "Texto.")]])

    create([str(pdf_path)], f'"{tmp_path / "out"}" ')

    assert (tmp_path / "out" / "tema.md").exists()


def test_uploaded_pdfs_outlive_a_long_batch():
    assert min(app.ui.delete_cache) >= 24 * 3600


def test_stop_button_cancels_the_creation():
    handlers = app.ui.fns.values()
    creation = next(h for h in handlers if h.fn and h.fn.__name__ == "create_notes")
    cancelled_by_stop = [
        h.cancels for h in handlers if (app.stop_button._id, "click") in h.targets
    ]

    assert [creation._id] in cancelled_by_stop


def test_finished_documents_are_announced_to_screen_readers(ready_ai, tmp_path):
    pdf_path = write_pdf(tmp_path / "tema.pdf", [[(50, 700, "Texto.")]])

    views = create([str(pdf_path)], tmp_path / "out")

    assert "tema.pdf" not in views[0][app.announcement]
    assert "tema.pdf: Guardado como" in views[-1][app.announcement]


def test_uploaded_pdfs_are_kept_in_a_folder_of_this_program():
    session_folder = app.temporary_session.folder

    assert app.pdf_files.GRADIO_CACHE == str(session_folder)
    assert session_folder.parent.name == "resumidor-obsidian"
