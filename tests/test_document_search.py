import pytest

from document_search import SEARCH_CHUNK_CHARS, SearchIndex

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


def test_saved_index_is_hidden_from_obsidian(tmp_path):
    write_texts(tmp_path, a="firewall")

    prepare(tmp_path, FakeEmbedder())

    assert sorted(path.name for path in tmp_path.iterdir() if path.name != "a.md")[0].startswith(".")
