import json

import pytest

import document_search

from document_search import INDEX_FILE_NAME, SEARCH_CHUNK_CHARS, SearchIndex

KEYWORDS = ("firewall", "cifrado", "riesgo")


class FakeEmbedder:
    """One dimension per keyword, so similarity is easy to predict."""

    def __init__(self, fail_on=None):
        self.embedded = []
        self.fail_on = fail_on

    def __call__(self, texts):
        self.embedded.extend(texts)
        if self.fail_on and any(self.fail_on in text for text in texts):
            raise RuntimeError("embedding failed")
        return [
            [text.lower().count(word) for word in KEYWORDS] + [0.01] for text in texts
        ]


def write_texts(folder, **texts):
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        (folder / f"{name}.md").write_text(text, encoding="utf-8")


def prepare(folder, embedder):
    index = SearchIndex(folder, embedder)
    progress = list(index.update())
    return index, progress


def test_search_returns_the_most_related_passage_with_its_document(tmp_path):
    write_texts(
        tmp_path,
        redes="Un firewall filtra el tráfico de red.",
        cripto="El cifrado protege la confidencialidad.",
    )
    index, _ = prepare(tmp_path, FakeEmbedder())

    [best, *_] = index.search("¿Qué hace el cifrado?")

    assert best.source == "cripto"
    assert "cifrado protege" in best.text


def test_search_returns_at_most_the_requested_number_of_passages(tmp_path):
    write_texts(tmp_path, a="firewall", b="cifrado", c="riesgo")
    index, _ = prepare(tmp_path, FakeEmbedder())

    assert len(index.search("firewall", limit=2)) == 2


def test_progress_is_reported_for_each_document_to_prepare(tmp_path):
    write_texts(tmp_path, a="firewall", b="cifrado")

    _, progress = prepare(tmp_path, FakeEmbedder())

    assert progress == [(0, 2), (1, 2), (2, 2)]


def test_prepared_documents_are_not_prepared_again(tmp_path):
    write_texts(tmp_path, a="firewall", b="cifrado")
    prepare(tmp_path, FakeEmbedder())
    second_embedder = FakeEmbedder()

    index, progress = prepare(tmp_path, second_embedder)

    assert second_embedder.embedded == []
    assert progress == []
    assert index.search("cifrado")[0].source == "b"


def test_changed_document_is_prepared_again(tmp_path):
    write_texts(tmp_path, a="firewall", b="cifrado")
    prepare(tmp_path, FakeEmbedder())
    write_texts(tmp_path, b="Ahora habla de riesgo y nada más.")
    second_embedder = FakeEmbedder()

    index, _ = prepare(tmp_path, second_embedder)

    assert second_embedder.embedded == ["Ahora habla de riesgo y nada más."]
    assert index.search("riesgo")[0].source == "b"


def test_deleted_document_is_no_longer_found(tmp_path):
    write_texts(tmp_path, a="firewall", b="cifrado")
    prepare(tmp_path, FakeEmbedder())
    (tmp_path / "b.md").unlink()

    index, _ = prepare(tmp_path, FakeEmbedder())

    assert {passage.source for passage in index.search("cifrado")} == {"a"}
    assert index.document_count == 1


def test_work_done_before_a_failure_is_kept(tmp_path):
    write_texts(tmp_path, a="firewall", b="cifrado")
    with pytest.raises(RuntimeError):
        prepare(tmp_path, FakeEmbedder(fail_on="cifrado"))
    second_embedder = FakeEmbedder()

    prepare(tmp_path, second_embedder)

    assert second_embedder.embedded == ["cifrado"]


def test_damaged_saved_index_is_rebuilt(tmp_path):
    write_texts(tmp_path, a="firewall")
    prepare(tmp_path, FakeEmbedder())
    for saved_file in tmp_path.glob(".*"):
        saved_file.write_text("{ not json", encoding="utf-8")

    index, _ = prepare(tmp_path, FakeEmbedder())

    assert index.search("firewall")[0].source == "a"


def test_missing_folder_has_no_documents(tmp_path):
    index, progress = prepare(tmp_path / "nothing", FakeEmbedder())

    assert index.document_count == 0
    assert index.search("firewall") == []
    assert progress == []


def test_long_documents_are_split_into_short_passages(tmp_path):
    sentence = "El firewall revisa cada paquete que entra en la red. "
    write_texts(tmp_path, largo=sentence * 200)

    index, _ = prepare(tmp_path, FakeEmbedder())

    passages = index.search("firewall", limit=100)
    assert len(passages) > 1
    assert all(len(passage.text) <= SEARCH_CHUNK_CHARS for passage in passages)


def saved_index_path(folder):
    return folder / INDEX_FILE_NAME


def test_unreadable_documents_are_skipped_and_named(tmp_path):
    write_texts(tmp_path, bueno="El cifrado protege.")
    (tmp_path / "ansi.md").write_bytes("Información en ANSI".encode("cp1252"))
    (tmp_path / "carpeta.md").mkdir()

    index, _ = prepare(tmp_path, FakeEmbedder())

    assert index.search("cifrado")[0].source == "bueno"
    assert index.skipped_documents == ["ansi"]


def test_blank_documents_are_not_counted(tmp_path):
    write_texts(tmp_path, vacio="   \n\n", bueno="cifrado")

    index, _ = prepare(tmp_path, FakeEmbedder())

    assert index.document_count == 1


def test_wrong_number_of_vectors_is_an_error_and_is_not_saved(tmp_path):
    write_texts(tmp_path, a="cifrado")

    def short_embedder(texts):
        return []

    with pytest.raises(ValueError):
        prepare(tmp_path, short_embedder)
    second_embedder = FakeEmbedder()
    prepare(tmp_path, second_embedder)
    assert second_embedder.embedded == ["cifrado"]


def test_documents_are_prepared_again_when_the_search_model_changes(tmp_path):
    write_texts(tmp_path, a="cifrado")
    list(SearchIndex(tmp_path, FakeEmbedder(), embedder_name="viejo").update())
    second_embedder = FakeEmbedder()

    list(SearchIndex(tmp_path, second_embedder, embedder_name="nuevo").update())

    assert second_embedder.embedded == ["cifrado"]


def test_saved_index_is_compact_and_hidden_from_obsidian(tmp_path):
    write_texts(tmp_path, a="cifrado " * 100)

    prepare(tmp_path, FakeEmbedder())

    assert INDEX_FILE_NAME.startswith(".")
    assert saved_index_path(tmp_path).is_file()
    assert "0.01" not in saved_index_path(tmp_path).read_text(encoding="utf-8")


def test_index_that_cannot_be_saved_still_answers(tmp_path, monkeypatch):
    write_texts(tmp_path, a="cifrado")

    def refuse(path, text):
        raise PermissionError("locked by OneDrive")

    monkeypatch.setattr(document_search, "write_safely", refuse)

    index, _ = prepare(tmp_path, FakeEmbedder())

    assert index.search("cifrado")[0].source == "a"


def test_index_is_saved_once_per_preparation(tmp_path, monkeypatch):
    write_texts(tmp_path, a="cifrado", b="firewall", c="riesgo")
    saves = []
    monkeypatch.setattr(document_search, "write_safely", lambda path, text: saves.append(path))

    prepare(tmp_path, FakeEmbedder())

    assert len(saves) == 1


def test_old_index_format_is_rebuilt(tmp_path):
    write_texts(tmp_path, a="cifrado")
    prepare(tmp_path, FakeEmbedder())
    saved = json.loads(saved_index_path(tmp_path).read_text(encoding="utf-8"))
    saved["version"] = 0
    saved_index_path(tmp_path).write_text(json.dumps(saved), encoding="utf-8")
    second_embedder = FakeEmbedder()

    prepare(tmp_path, second_embedder)

    assert second_embedder.embedded == ["cifrado"]


def test_passage_without_any_number_does_not_break_the_search(tmp_path):
    write_texts(tmp_path, a="nada relevante")

    index, _ = prepare(tmp_path, lambda texts: [[0.0, 0.0, 0.0, 0.0] for _ in texts])

    assert index.search("cifrado")[0].source == "a"
