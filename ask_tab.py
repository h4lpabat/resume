"""The "Preguntar" tab: answers questions using the user's own documents."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import gradio as gr

from ask_views import (
    render_ask_intro,
    render_answer,
    render_no_documents,
    render_sources,
    render_working,
)
from document_search import SearchIndex
from file_storage import EXTRACTED_TEXT_FOLDER, parse_folder
from local_ai import (
    EMBEDDING_MODEL,
    AiUnavailableError,
    LocalAi,
    embed_texts,
    list_chat_models,
)
from views import render_message

logger = logging.getLogger(__name__)


class AskTab:
    """Components of the tab; create it inside the gr.Tab that holds it."""

    def __init__(self) -> None:
        self.question = gr.Textbox(
            label="Tu pregunta",
            placeholder="Ej.: ¿Qué diferencia hay entre el cifrado simétrico y el asimétrico?",
            lines=1,
            max_lines=6,
            submit_btn=False,
        )
        self.ask_button = gr.Button("Preguntar", variant="primary", elem_id="ask-button")
        self.status = gr.HTML(render_ask_intro(), elem_id="ask-status")
        self.answer = gr.HTML(elem_id="answer")
        self.sources = gr.HTML(elem_id="sources")

    def connect(self, folder: gr.Textbox, model_selector: gr.Dropdown) -> None:
        gr.on(
            [self.ask_button.click, self.question.submit],
            self.ask,
            [self.question, folder, model_selector],
            [self.status, self.answer, self.sources, self.ask_button],
            show_progress="hidden",
        )

    def ask(self, question: str, folder: str, model: str | None) -> Iterator[dict]:
        problem = _find_problem(question, model)
        if problem:
            yield {self.status: render_message(problem)}
            return
        try:
            yield from self._answer(question.strip(), folder, model)
        except AiUnavailableError as error:
            yield self._finish(render_message(str(error)))
        except Exception as error:  # the button must never stay blocked
            logger.exception("Unexpected error while answering a question")
            yield self._finish(
                render_message(
                    "Ocurrió un error inesperado. Vuelve a intentarlo; si se repite, cierra "
                    f"y abre de nuevo el programa. (Detalle: {error})"
                )
            )

    def _answer(self, question: str, folder: str, model: str) -> Iterator[dict]:
        output_dir = parse_folder(folder)
        index = SearchIndex(
            output_dir / EXTRACTED_TEXT_FOLDER, embed_texts, embedder_name=EMBEDDING_MODEL
        )
        yield self._working("Revisando tus documentos…", answer="", sources="")
        for prepared, total in index.update():
            yield self._working(
                "Preparando tus documentos para buscar (solo la primera vez): "
                f"{prepared} de {total}"
            )
        if not index.document_count:
            yield self._finish(render_no_documents(str(output_dir.resolve())))
            return

        yield self._working(f"Buscando en tus {index.document_count} documentos…")
        passages = index.search(question)
        answer = ""
        for piece in LocalAi(model).answer_question(question, passages):
            answer += piece
            yield self._working("Escribiendo la respuesta…", answer=render_answer(answer))
        notices = []
        if not answer.strip():
            notices.append("La IA no escribió ninguna respuesta. Vuelve a preguntar.")
        if index.skipped_documents:
            notices.append(
                "No pude leer estos documentos y no los usé: "
                + ", ".join(index.skipped_documents)
                + ". Vuelve a crear sus apuntes para arreglarlos."
            )
        status = "".join(render_message(notice) for notice in notices)
        yield self._finish(status, sources=render_sources(passages))

    def _working(self, text: str, **contents: str) -> dict:
        view = {
            self.status: render_working(text),
            self.ask_button: gr.update(value="Buscando…", interactive=False),
        }
        return view | self._contents(contents)

    def _finish(self, status: str, **contents: str) -> dict:
        view = {
            self.status: status,
            self.ask_button: gr.update(value="Preguntar", interactive=True),
        }
        return view | self._contents(contents)

    def _contents(self, contents: dict[str, str]) -> dict:
        components = {"answer": self.answer, "sources": self.sources}
        return {components[name]: value for name, value in contents.items()}


def _find_problem(question: str, model: str | None) -> str | None:
    if not question.strip():
        return "Escribe tu pregunta para empezar."
    try:
        list_chat_models()
    except AiUnavailableError as error:
        return str(error)
    if not model:
        return "Elige un modelo en «Más opciones» de la pestaña «Crear apuntes»."
    return None
