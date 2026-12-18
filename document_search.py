"""Find the passages of the user's documents that are related to a question.

Each document is split into short passages and turned into a list of numbers
(an embedding) once; the numbers are kept in a hidden file next to the texts,
so later questions are answered in seconds.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from file_storage import write_safely
from pdf_text import split_text

SEARCH_CHUNK_CHARS = 1500  # shorter than the summary parts: finds details better
TOP_RESULTS = 5
INDEX_FILE_NAME = ".indice_preguntas.json"  # leading dot: Obsidian hides it
INDEX_FORMAT_VERSION = 1

Embedder = Callable[[list[str]], list[list[float]]]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Passage:
    source: str
    text: str


class SearchIndex:
    def __init__(self, texts_dir: Path, embed: Embedder) -> None:
        self._texts_dir = texts_dir
        self._index_path = texts_dir / INDEX_FILE_NAME
        self._embed = embed
        self._documents: dict[str, dict] = {}

    @property
    def document_count(self) -> int:
        return len(self._documents)

    def update(self) -> Iterator[tuple[int, int]]:
        """Prepare new or changed documents, yielding (prepared, total) as it goes."""
        saved_documents = self._load_saved_documents()
        current_files = sorted(self._texts_dir.glob("*.md")) if self._texts_dir.is_dir() else []
        self._documents = {}
        pending_files = []
        for text_file in current_files:
            saved = saved_documents.get(text_file.name)
            if isinstance(saved, dict) and saved.get("signature") == _signature(text_file):
                self._documents[text_file.name] = saved
            else:
                pending_files.append(text_file)
        if len(self._documents) != len(saved_documents):
            self._save()  # forget deleted documents
        if not pending_files:
            return

        yield 0, len(pending_files)
        for prepared_count, text_file in enumerate(pending_files, start=1):
            self._documents[text_file.name] = self._prepare(text_file)
            self._save()  # an interruption keeps the documents already prepared
            yield prepared_count, len(pending_files)

    def search(self, question: str, limit: int = TOP_RESULTS) -> list[Passage]:
        if not self._documents:
            return []
        [question_vector] = self._embed([question])
        scored = [
            (_cosine_similarity(question_vector, passage["vector"]), file_name, passage["text"])
            for file_name, document in self._documents.items()
            for passage in document["passages"]
        ]
        scored.sort(key=lambda candidate: candidate[0], reverse=True)
        return [
            Passage(source=Path(file_name).stem, text=text)
            for _, file_name, text in scored[:limit]
        ]

    def _prepare(self, text_file: Path) -> dict:
        signature = _signature(text_file)  # before reading: a later change is noticed
        texts = split_text(text_file.read_text(encoding="utf-8"), SEARCH_CHUNK_CHARS)
        vectors = self._embed(texts) if texts else []
        return {
            "signature": signature,
            "passages": [
                {"text": text, "vector": vector} for text, vector in zip(texts, vectors)
            ],
        }

    def _load_saved_documents(self) -> dict[str, dict]:
        if not self._index_path.is_file():
            return {}
        try:
            saved = json.loads(self._index_path.read_text(encoding="utf-8"))
            if saved.get("version") != INDEX_FORMAT_VERSION:
                return {}
            return dict(saved["documents"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            logger.warning("Search index %s is damaged; rebuilding it", self._index_path)
            return {}

    def _save(self) -> None:
        if not self._texts_dir.is_dir():
            return
        content = {"version": INDEX_FORMAT_VERSION, "documents": self._documents}
        write_safely(self._index_path, json.dumps(content, ensure_ascii=False))


def _signature(text_file: Path) -> list[int]:
    status = text_file.stat()
    return [status.st_size, status.st_mtime_ns]


def _cosine_similarity(first: list[float], second: list[float]) -> float:
    norms = math.hypot(*first) * math.hypot(*second)
    if not norms:
        return 0.0
    return sum(a * b for a, b in zip(first, second)) / norms
