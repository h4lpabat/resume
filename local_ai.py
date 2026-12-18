"""Local AI (Ollama): prompts and structured answers."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, TypeVar

import httpx
import ollama
from pydantic import BaseModel, ValidationError

from notes import NotaSeccion, ResumenGlobal

if TYPE_CHECKING:
    from document_search import Passage

DEFAULT_MODEL = "qwen2.5:14b"  # ~9 GB in Q4: fits in 12 GB with this context size
NUM_CTX = 8192
MAX_ATTEMPTS = 2
STATUS_TIMEOUT_SECONDS = 3
QUESTION_TIMEOUT_SECONDS = 300  # loading a large model can take a minute or two
EMBEDDING_MODEL = "bge-m3"  # multilingual: understands Spanish questions
EMBEDDING_BATCH_SIZE = 32
EMBEDDING_FAMILIES = ("bert", "nomic-bert")  # they cannot write answers

AI_TOO_SLOW_MESSAGE = (
    "La IA tardó demasiado en responder. Espera a que termine lo que esté haciendo "
    "(por ejemplo, crear apuntes) y vuelve a preguntar."
)
AI_OFF_MESSAGE = (
    "La IA está apagada. Abre el programa Ollama, espera unos segundos y vuelve a "
    "intentarlo."
)

SECTION_SYSTEM_PROMPT = (
    "Eres un asistente que crea apuntes de estudio en español a partir de material de "
    "una especialización. Ignora relleno, publicidad, datos administrativos y repeticiones. "
    "Usa SOLO información presente en el texto; no inventes. "
    "Si el fragmento no tiene contenido académico útil, devuelve listas vacías."
)
QUESTION_SYSTEM_PROMPT = (
    "Eres un asistente de estudio. Responde en español, de forma clara y breve, usando "
    "SOLO la información de los fragmentos que te dan. Si los fragmentos no contienen la "
    "respuesta, dilo con sinceridad y no inventes. Menciona de qué documento sale cada idea."
)
OVERVIEW_SYSTEM_PROMPT = (
    "Eres un asistente académico. Responde en español y solo con lo que aparece en el "
    "texto."
)

# Only for quick checks: summaries may legitimately take minutes.
status_client = ollama.Client(timeout=STATUS_TIMEOUT_SECONDS)
# Questions: someone is waiting in front of the screen, so they must not hang forever.
question_client = ollama.Client(timeout=QUESTION_TIMEOUT_SECONDS)

Answer = TypeVar("Answer", bound=BaseModel)


class AiUnavailableError(Exception):
    """The AI cannot answer anything; its message is shown to the user."""


class InvalidAnswerError(Exception):
    """The model answered something unusable for one request."""


def list_chat_models() -> list[str]:
    try:
        installed = status_client.list().models
    except (ConnectionError, httpx.HTTPError, ollama.ResponseError, ValueError) as error:
        raise AiUnavailableError(AI_OFF_MESSAGE) from error
    return sorted(
        model.model
        for model in installed
        if not (model.details and model.details.family in EMBEDDING_FAMILIES)
    )


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Turn texts into numbers that can be compared to find related passages."""
    vectors: list[list[float]] = []
    try:
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            response = question_client.embed(
                model=EMBEDDING_MODEL, input=texts[start : start + EMBEDDING_BATCH_SIZE]
            )
            vectors.extend(list(vector) for vector in response.embeddings)
    except httpx.TimeoutException as error:
        raise AiUnavailableError(AI_TOO_SLOW_MESSAGE) from error
    except (ConnectionError, httpx.TransportError) as error:
        raise AiUnavailableError(AI_OFF_MESSAGE) from error
    except ollama.ResponseError as error:
        if error.status_code == 404:
            raise AiUnavailableError(
                "Falta el modelo que permite buscar en tus documentos. Instálalo una sola "
                f"vez desde PowerShell con: ollama pull {EMBEDDING_MODEL}"
            ) from error
        if "memory" in error.error.lower():
            raise AiUnavailableError(
                "No hay memoria suficiente para buscar en tus documentos. Cierra otros "
                "programas o espera a que terminen de crearse los apuntes."
            ) from error
        raise AiUnavailableError(
            f"La IA no pudo preparar la búsqueda: {error.error}"
        ) from error
    return vectors


def choose_default_model(installed: list[str]) -> str | None:
    if DEFAULT_MODEL in installed:
        return DEFAULT_MODEL
    return installed[0] if installed else None


class LocalAi:
    def __init__(self, model_name: str, cards_per_section: int = 3) -> None:
        self._model_name = model_name
        self._cards_per_section = cards_per_section

    def summarize_section(self, text: str) -> NotaSeccion:
        prompt = (
            f"Genera para este fragmento:\n"
            f"- titulo: corto y descriptivo.\n"
            f"- puntos_clave: 3 a 7 ideas esenciales, frases breves.\n"
            f"- conceptos: términos importantes con definición de una frase.\n"
            f"- tarjetas: hasta {self._cards_per_section} pares pregunta/respuesta para "
            f"repasar (preguntas claras y autocontenidas, respuestas breves).\n\n"
            f"FRAGMENTO:\n{text}"
        )
        return self._ask(SECTION_SYSTEM_PROMPT, prompt, NotaSeccion)

    def summarize_overview(self, text: str) -> ResumenGlobal:
        prompt = (
            "A partir de estos apuntes por sección, escribe un resumen general "
            "(3 a 5 frases) y 3 a 6 etiquetas.\n\n" + text
        )
        return self._ask(OVERVIEW_SYSTEM_PROMPT, prompt, ResumenGlobal)

    def answer_question(self, question: str, passages: list[Passage]) -> Iterator[str]:
        """Write the answer piece by piece, so it appears while it is being written."""
        fragments = "\n\n".join(
            f"[{number}] Documento «{passage.source}»:\n{passage.text}"
            for number, passage in enumerate(passages, start=1)
        )
        prompt = f"FRAGMENTOS:\n{fragments}\n\nPREGUNTA: {question}"
        try:
            stream = question_client.chat(
                model=self._model_name,
                messages=[
                    {"role": "system", "content": QUESTION_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                stream=True,
                options={"temperature": 0.2, "num_ctx": NUM_CTX},
            )
            for part in stream:
                if part.message.content:
                    yield part.message.content
        except httpx.TimeoutException as error:
            raise AiUnavailableError(AI_TOO_SLOW_MESSAGE) from error
        except (ConnectionError, httpx.TransportError) as error:
            raise AiUnavailableError(AI_OFF_MESSAGE) from error
        except ollama.ResponseError as error:
            raise _explain_failure(error, self._model_name) or AiUnavailableError(
                f"La IA no pudo responder: {error.error}"
            ) from error

    def _ask(self, system_prompt: str, prompt: str, schema: type[Answer]) -> Answer:
        last_error: Exception | None = None
        for _ in range(MAX_ATTEMPTS):
            try:
                response = ollama.chat(
                    model=self._model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt},
                    ],
                    format=schema.model_json_schema(),
                    options={"temperature": 0.2, "num_ctx": NUM_CTX},
                )
                return schema.model_validate_json(response.message.content or "")
            except (ConnectionError, httpx.TransportError) as error:
                raise AiUnavailableError(AI_OFF_MESSAGE) from error
            except ollama.ResponseError as error:
                explained = _explain_failure(error, self._model_name)
                if explained:
                    raise explained from error
                last_error = error
            except ValidationError as error:
                last_error = error
        raise InvalidAnswerError(str(last_error))


def _explain_failure(error: ollama.ResponseError, model_name: str) -> AiUnavailableError | None:
    """Errors that will not go away by asking again; None for the rest."""
    if error.status_code == 404:
        return AiUnavailableError(
            f"El modelo «{model_name}» no está instalado. Elige otro en «Más opciones», "
            "en la pestaña «Crear apuntes»."
        )
    if "memory" in error.error.lower():
        return AiUnavailableError(
            f"No hay memoria suficiente para el modelo «{model_name}». "
            "Cierra otros programas o elige uno más pequeño en «Más opciones», en la "
            "pestaña «Crear apuntes»."
        )
    return None
