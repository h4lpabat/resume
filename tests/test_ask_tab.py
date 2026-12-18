import pytest

import app
import ask_tab
from local_ai import AiUnavailableError

KEYWORDS = ("firewall", "cifrado")


def fake_embed(texts):
    return [[text.lower().count(word) for word in KEYWORDS] + [0.01] for text in texts]


class FakeLocalAi:
    def __init__(self, model_name, cards_per_section=3):
        pass

    def answer_question(self, question, passages):
        yield "Según tus apuntes, "
        yield f"la respuesta sale de {passages[0].source}."


@pytest.fixture
def ready_ai(monkeypatch):
    monkeypatch.setattr(ask_tab, "list_chat_models", lambda: ["qwen2.5:14b"])
    monkeypatch.setattr(ask_tab, "embed_texts", fake_embed)
    monkeypatch.setattr(ask_tab, "LocalAi", FakeLocalAi)


@pytest.fixture
def notes_folder(tmp_path):
    texts = tmp_path / "_limpios"
    texts.mkdir()
    (texts / "redes.md").write_text("El firewall filtra el tráfico.", encoding="utf-8")
    (texts / "cripto.md").write_text("El cifrado protege <datos>.", encoding="utf-8")
    return tmp_path


def ask(question, folder, model="qwen2.5:14b"):
    return list(app.ask_tab.ask(question, str(folder), model))


def text_of(view, component):
    value = view.get(component)
    return value["value"] if isinstance(value, dict) else value


def test_empty_question_is_explained(ready_ai, notes_folder):
    [view] = ask("   ", notes_folder)

    assert "pregunta" in text_of(view, app.ask_tab.status).lower()


def test_ai_off_is_explained(monkeypatch, notes_folder):
    def fail():
        raise AiUnavailableError("La IA está apagada.")

    monkeypatch.setattr(ask_tab, "list_chat_models", fail)

    [view] = ask("¿Qué es el cifrado?", notes_folder)

    assert "La IA está apagada." in text_of(view, app.ask_tab.status)


def test_folder_without_documents_points_to_the_other_tab(ready_ai, tmp_path):
    views = ask("¿Qué es el cifrado?", tmp_path)

    assert "Crear apuntes" in text_of(views[-1], app.ask_tab.status)
    assert views[-1][app.ask_tab.ask_button]["interactive"] is True


def test_answer_appears_while_written_and_names_its_documents(ready_ai, notes_folder):
    views = ask("¿Qué es el cifrado?", notes_folder)

    answers = [view[app.ask_tab.answer] for view in views if app.ask_tab.answer in view]
    assert "<p>Según tus apuntes,</p>" in answers
    assert answers[-1] == "<p>Según tus apuntes, la respuesta sale de cripto.</p>"
    sources = views[-1][app.ask_tab.sources]
    assert sources.index("cripto") < sources.index("redes")
    assert "&lt;datos&gt;" in sources


def test_first_time_preparation_is_shown(ready_ai, notes_folder):
    views = ask("¿Qué es el cifrado?", notes_folder)

    statuses = [text_of(view, app.ask_tab.status) or "" for view in views]
    assert any("2 de 2" in status for status in statuses)
    assert ask("¿Y el firewall?", notes_folder)  # second time: nothing to prepare
    assert not any(
        "de 2" in (text_of(view, app.ask_tab.status) or "")
        for view in ask("¿Y el firewall?", notes_folder)
    )


def test_button_is_blocked_only_while_working(ready_ai, notes_folder):
    views = ask("¿Qué es el cifrado?", notes_folder)

    assert all(view[app.ask_tab.ask_button]["interactive"] is False for view in views[:-1])
    assert views[-1][app.ask_tab.ask_button]["interactive"] is True


def test_quoted_folder_is_accepted(ready_ai, notes_folder):
    views = ask("¿Qué es el cifrado?", f'"{notes_folder}"')

    answers = [view[app.ask_tab.answer] for view in views if app.ask_tab.answer in view]
    assert answers[-1].endswith("cripto.</p>")


def test_ai_failure_while_answering_is_explained_and_unblocks(monkeypatch, ready_ai, notes_folder):
    class FailingLocalAi(FakeLocalAi):
        def answer_question(self, question, passages):
            yield "Según "
            raise AiUnavailableError("La IA está apagada.")

    monkeypatch.setattr(ask_tab, "LocalAi", FailingLocalAi)

    views = ask("¿Qué es el cifrado?", notes_folder)

    assert "La IA está apagada." in text_of(views[-1], app.ask_tab.status)
    assert views[-1][app.ask_tab.ask_button]["interactive"] is True


def test_unexpected_error_is_explained_and_unblocks(monkeypatch, ready_ai, notes_folder):
    def broken_embed(texts):
        raise RuntimeError("disco lleno")

    monkeypatch.setattr(ask_tab, "embed_texts", broken_embed)

    views = ask("¿Qué es el cifrado?", notes_folder)

    assert "disco lleno" in text_of(views[-1], app.ask_tab.status)
    assert views[-1][app.ask_tab.ask_button]["interactive"] is True


def test_page_has_a_tab_to_create_notes_and_one_to_ask():
    tab_labels = [
        block.label for block in app.ui.blocks.values() if type(block).__name__ == "Tab"
    ]

    assert tab_labels == ["Crear apuntes", "Preguntar"]


def test_ask_button_and_enter_key_both_ask():
    triggers = {
        trigger
        for handler in app.ui.fns.values()
        if handler.fn and handler.fn.__name__ == "ask"
        for trigger in handler.targets
    }

    assert triggers == {
        (app.ask_tab.ask_button._id, "click"),
        (app.ask_tab.question._id, "submit"),
    }


def test_enter_key_asks_instead_of_adding_a_line():
    # Gradio only sends the question on Enter when the box starts as one line;
    # it still grows for long questions, and Shift+Enter adds a new line.
    assert app.ask_tab.question.lines == 1
    assert app.ask_tab.question.max_lines > 1


def answer_with(monkeypatch, *pieces):
    class ScriptedLocalAi(FakeLocalAi):
        def answer_question(self, question, passages):
            self.question = question
            yield from pieces

    monkeypatch.setattr(ask_tab, "LocalAi", ScriptedLocalAi)


def last_answer(views):
    return [view[app.ask_tab.answer] for view in views if app.ask_tab.answer in view][-1]


def test_answer_cannot_load_anything_from_internet(monkeypatch, ready_ai, notes_folder):
    answer_with(monkeypatch, "Mira ![x](http://sitio.com/a.png?d=secreto) y <img src=x>")

    answer = last_answer(ask("¿Qué?", notes_folder))

    assert "<img" not in answer
    assert "&lt;img src=x&gt;" in answer


def test_answer_keeps_bold_text_and_lists(monkeypatch, ready_ai, notes_folder):
    answer_with(monkeypatch, "Hay **dos** tipos:\n\n- simétrico\n- asimétrico")

    answer = last_answer(ask("¿Qué?", notes_folder))

    assert "<strong>dos</strong>" in answer
    assert "<li>simétrico</li>" in answer and "<ul>" in answer


def test_empty_answer_is_explained(monkeypatch, ready_ai, notes_folder):
    answer_with(monkeypatch)

    views = ask("¿Qué es el cifrado?", notes_folder)

    assert "no escribió" in text_of(views[-1], app.ask_tab.status)


def test_unreadable_documents_are_named(ready_ai, notes_folder):
    (notes_folder / "_limpios" / "ansi.md").write_bytes("Información".encode("cp1252"))

    views = ask("¿Qué es el cifrado?", notes_folder)

    assert "ansi" in text_of(views[-1], app.ask_tab.status)
    assert last_answer(views).endswith("cripto.</p>")


def test_folder_with_only_blank_documents_has_no_documents(ready_ai, tmp_path):
    (tmp_path / "_limpios").mkdir()
    (tmp_path / "_limpios" / "vacio.md").write_text("  \n", encoding="utf-8")

    views = ask("¿Qué es el cifrado?", tmp_path)

    assert "Crear apuntes" in text_of(views[-1], app.ask_tab.status)


def test_folder_name_is_shown_safely(ready_ai, tmp_path):
    folder = tmp_path / "<b>bóveda"

    views = ask("¿Qué es el cifrado?", folder)

    assert "&lt;b&gt;bóveda" in text_of(views[-1], app.ask_tab.status)


def test_question_is_sent_without_surrounding_spaces(monkeypatch, ready_ai, notes_folder):
    received = []

    class RecordingLocalAi(FakeLocalAi):
        def answer_question(self, question, passages):
            received.append(question)
            yield "ok"

    monkeypatch.setattr(ask_tab, "LocalAi", RecordingLocalAi)

    ask("  ¿Qué es el cifrado?  \n", notes_folder)

    assert received == ["¿Qué es el cifrado?"]


def test_long_passages_are_shortened_in_the_list():
    from ask_views import EXCERPT_CHARS, render_sources
    from document_search import Passage

    html = render_sources([Passage("a", "palabra " * 200)])

    assert "…" in html
    assert len(html) < EXCERPT_CHARS + 600
