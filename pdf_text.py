"""PDF text pipeline: extract pages, remove noise and split into model-sized chunks."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from markitdown import MarkItDown

MAX_CHUNK_CHARS = 6000  # approximate size of each chunk sent to the model

_converter = MarkItDown()


def extract_pages(pdf_path: Path) -> list[str]:
    return [_converter.convert(str(pdf_path)).text_content]


def clean_pages(pages: list[str]) -> str:
    """Remove typical PDF noise: repeated headers/footers, page numbers, images."""
    text = "\n".join(pages)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    lines = text.splitlines()

    frequency = Counter(
        line.strip() for line in lines if 3 < len(line.strip()) < 90
    )
    threshold = max(4, len(lines) // 150)
    repeated_lines = {
        line
        for line, count in frequency.items()
        if count >= threshold and not line.startswith("#")
    }

    page_number = re.compile(
        r"^\s*(p[áa]gina\s*)?\d{1,4}(\s*(de|/)\s*\d{1,4})?\s*$", re.I
    )
    kept_lines = [
        line.rstrip()
        for line in lines
        if line.strip() not in repeated_lines and not page_number.match(line)
    ]

    text = "\n".join(kept_lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Group paragraphs up to max_chars, preferably cutting before a heading."""
    chunks, current = [], ""
    for paragraph in text.split("\n\n"):
        starts_topic = paragraph.lstrip().startswith("#")
        if current and (
            len(current) + len(paragraph) > max_chars
            or (starts_topic and len(current) > max_chars * 0.5)
        ):
            chunks.append(current.strip())
            current = ""
        current += paragraph + "\n\n"
    if current.strip():
        chunks.append(current.strip())
    return chunks
