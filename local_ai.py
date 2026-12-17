"""Local AI (Ollama): prompts and structured answers."""

from __future__ import annotations

from typing import TypeVar

import httpx
import ollama
from pydantic import BaseModel, ValidationError

from notes import NotaSeccion, ResumenGlobal

DEFAULT_MODEL = "qwen2.5:14b"  # ~9 GB in Q4: fits in 12 GB with this context size
NUM_CTX = 8192
MAX_ATTEMPTS = 2
STATUS_TIMEOUT_SECONDS = 3
EMBEDDING_FAMILIES = ("bert", "nomic-bert")  # they cannot write answers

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
OVERVIEW_SYSTEM_PROMPT = (
    "Eres un asistente académico. Responde en español y solo con lo que aparece en el "
    "texto."
)

# Only for quick checks: summaries may legitimately take minutes.
status_client = ollama.Client(timeout=STATUS_TIMEOUT_SECONDS)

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


def choose_default_model(installed: list[str]) -> str | None:
    if DEFAULT_MODEL in installed:
        return DEFAULT_MODEL
    return installed[0] if installed else None


class LocalAi:
    def __init__(self, model_name: str, cards_per_section: int) -> None:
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
                if error.status_code == 404:
                    raise AiUnavailableError(
                        f"El modelo «{self._model_name}» no está instalado. Elige otro "
                        "en «Más opciones»."
                    ) from error
                if "memory" in error.error.lower():
                    raise AiUnavailableError(
                        f"No hay memoria suficiente para el modelo «{self._model_name}». "
                        "Cierra otros programas o elige uno más pequeño en «Más opciones»."
                    ) from error
                last_error = error
            except ValidationError as error:
                last_error = error
        raise InvalidAnswerError(str(last_error))
