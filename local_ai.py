"""Local AI (Ollama): prompts and structured answers."""

from __future__ import annotations

import ollama
from pydantic import BaseModel

from notes import NotaSeccion, ResumenGlobal

DEFAULT_MODEL = "qwen2.5:14b"  # ~9 GB in Q4: fits in 12 GB with this context size
NUM_CTX = 8192


def modelos_instalados() -> list[str]:
    try:
        resp = ollama.list()
        items = resp["models"] if isinstance(resp, dict) else resp.models
        nombres = [(m["model"] if isinstance(m, dict) else m.model) for m in items]
        return sorted(nombres) or [DEFAULT_MODEL]
    except Exception:
        return [DEFAULT_MODEL]


def _llamar(
    modelo: str, sistema: str, usuario: str, esquema: type[BaseModel]
) -> BaseModel:
    ultimo_error = None
    for _ in range(2):  # un reintento si el JSON sale mal
        try:
            r = ollama.chat(
                model=modelo,
                messages=[
                    {"role": "system", "content": sistema},
                    {"role": "user", "content": usuario},
                ],
                format=esquema.model_json_schema(),
                options={"temperature": 0.2, "num_ctx": NUM_CTX},
            )
            contenido = (
                r["message"]["content"] if isinstance(r, dict) else r.message.content
            )
            return esquema.model_validate_json(contenido)
        except Exception as e:  # noqa: BLE001
            ultimo_error = e
    raise RuntimeError(f"El modelo no devolvió un JSON válido: {ultimo_error}")


SISTEMA_SECCION = (
    "Eres un asistente que crea apuntes de estudio en español a partir de material de "
    "una especialización. Ignora relleno, publicidad, datos administrativos y repeticiones. "
    "Usa SOLO información presente en el texto; no inventes. "
    "Si el fragmento no tiene contenido académico útil, devuelve listas vacías."
)


def resumir_seccion(modelo: str, fragmento: str, n_tarjetas: int) -> NotaSeccion:
    usuario = (
        f"Genera para este fragmento:\n"
        f"- titulo: corto y descriptivo.\n"
        f"- puntos_clave: 3 a 7 ideas esenciales, frases breves.\n"
        f"- conceptos: términos importantes con definición de una frase.\n"
        f"- tarjetas: hasta {n_tarjetas} pares pregunta/respuesta para repasar "
        f"(preguntas claras y autocontenidas, respuestas breves).\n\n"
        f"FRAGMENTO:\n{fragmento}"
    )
    return _llamar(modelo, SISTEMA_SECCION, usuario, NotaSeccion)


def resumen_global(modelo: str, titulos_y_puntos: str) -> ResumenGlobal:
    sistema = "Eres un asistente académico. Responde en español y solo con lo que aparece en el texto."
    usuario = (
        "A partir de estos apuntes por sección, escribe un resumen general "
        "(3 a 5 frases) y 3 a 6 etiquetas.\n\n" + titulos_y_puntos
    )
    return _llamar(modelo, sistema, usuario, ResumenGlobal)
