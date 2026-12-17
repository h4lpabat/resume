from types import SimpleNamespace

import httpx
import ollama
import pytest

import local_ai

from local_ai import (
    AiUnavailableError, InvalidAnswerError, LocalAi, choose_default_model,
    list_chat_models,
)

VALID_SECTION = (
    '{"titulo": "T", "puntos_clave": ["a"], "conceptos": [], "tarjetas": []}'
)


def fake_chat(monkeypatch, *outcomes):
    """Each call consumes one outcome: an exception to raise or a text to answer."""
    pending = list(outcomes)

    def chat(**request):
        outcome = pending.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(message=SimpleNamespace(content=outcome))

    monkeypatch.setattr(ollama, "chat", chat)
    return pending


def fake_models(monkeypatch, *models):
    listed = [
        SimpleNamespace(model=name, details=SimpleNamespace(family=family))
        for name, family in models
    ]
    monkeypatch.setattr(local_ai.status_client, "list", lambda: SimpleNamespace(models=listed))


def test_invalid_answer_is_retried_once(monkeypatch):
    fake_chat(monkeypatch, "no es json", VALID_SECTION)

    assert LocalAi("modelo", 3).summarize_section("texto").titulo == "T"


def test_two_invalid_answers_are_an_error(monkeypatch):
    fake_chat(monkeypatch, "no es json", "tampoco")

    with pytest.raises(InvalidAnswerError):
        LocalAi("modelo", 3).summarize_section("texto")


@pytest.mark.parametrize(
    "error", [ConnectionError("off"), httpx.RemoteProtocolError("closed")]
)
def test_ai_turned_off_is_reported_without_retrying(monkeypatch, error):
    pending = fake_chat(monkeypatch, error, VALID_SECTION)

    with pytest.raises(AiUnavailableError, match="Ollama"):
        LocalAi("modelo", 3).summarize_section("texto")
    assert len(pending) == 1


def test_missing_model_is_named(monkeypatch):
    fake_chat(monkeypatch, ollama.ResponseError("not found", 404))

    with pytest.raises(AiUnavailableError, match="qwen9"):
        LocalAi("qwen9", 3).summarize_section("texto")


def test_embedding_models_are_not_offered(monkeypatch):
    fake_models(monkeypatch, ("qwen2.5:14b", "qwen2"), ("bge-m3:latest", "bert"))

    assert list_chat_models() == ["qwen2.5:14b"]


def test_listing_models_with_the_ai_off_is_an_explicit_error(monkeypatch):
    def refuse():
        raise ConnectionError("off")

    monkeypatch.setattr(local_ai.status_client, "list", refuse)

    with pytest.raises(AiUnavailableError, match="Ollama"):
        list_chat_models()


@pytest.mark.parametrize(
    ("installed", "expected"),
    [
        (["a:1b", "qwen2.5:14b"], "qwen2.5:14b"),
        (["a:1b", "b:2b"], "a:1b"),
        ([], None),
    ],
)
def test_default_model_is_one_that_is_installed(installed, expected):
    assert choose_default_model(installed) == expected


def test_not_enough_memory_stops_at_once_and_suggests_a_smaller_model(monkeypatch):
    error = ollama.ResponseError("model requires more system memory", 500)
    pending = fake_chat(monkeypatch, error, VALID_SECTION)

    with pytest.raises(AiUnavailableError, match="más pequeño"):
        LocalAi("modelo", 3).summarize_section("texto")
    assert len(pending) == 1


def test_another_program_answering_in_place_of_ollama_is_explained(monkeypatch):
    def answer_garbage():
        raise ValueError("not json")

    monkeypatch.setattr(local_ai.status_client, "list", answer_garbage)

    with pytest.raises(AiUnavailableError):
        list_chat_models()


def test_status_check_does_not_wait_for_an_unresponsive_ai():
    assert local_ai.status_client._client.timeout.read <= 5
