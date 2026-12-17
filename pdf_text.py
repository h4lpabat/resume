"""PDF text pipeline: extract pages, remove noise and split into model-sized chunks."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pypdfium2

MAX_CHUNK_CHARS = 6000  # approximate size of each chunk sent to the model

# A header/footer is a line found near the edge of almost every page.
EDGE_LINES = 5
MIN_PAGES_WITH_FOOTER = 3
FOOTER_PAGE_RATIO = 0.8

# PDFium emits this character where a word was hyphenated at a line break.
PDFIUM_HYPHEN = "\ufffe"

PAGE_NUMBER = re.compile(r"(p[áa]gina\s*)?\d{1,4}(\s*(de|/)\s*\d{1,4})?", re.I)
CONTENTS_ENTRY = re.compile(r"\.{4,}\s*\d{1,4}$")
BIBLIOGRAPHY_HEADING = re.compile(
    r"(?:(?P<number>\d+)\.?\s+)?"
    r"(referencias(\s+bibliogr[áa]ficas)?|bibliograf[íi]a|references|bibliography)"
    r"\s*:?",
    re.I,
)
APPENDIX_HEADING = re.compile(r"(\d+\.?\s+)?(anexos?|ap[ée]ndices?|glosario)\b", re.I)
SECTION_HEADING = re.compile(r"(#+|\d+(\.\d+)*)\s+[A-ZÁÉÍÓÚÑ¿].{0,100}")
SENTENCE_END = (".", "!", "?", ":", ";")


# ---------------------------------------------------------------- extraction
def extract_pages(pdf_path: Path) -> list[str]:
    """Return the text of each page in reading order."""
    with pypdfium2.PdfDocument(pdf_path) as document:
        return [_extract_page_text(page) for page in document]


def _extract_page_text(page: pypdfium2.PdfPage) -> str:
    text_page = page.get_textpage()
    try:
        return text_page.get_text_range().replace("\r\n", "\n")
    finally:
        text_page.close()
        page.close()


# ------------------------------------------------------------------ cleaning
def clean_pages(pages: list[str]) -> str:
    """Remove headers, footers, page numbers, contents entries and bibliography."""
    pages_lines = [
        [line.strip() for line in page.splitlines() if line.strip()] for page in pages
    ]
    footer_lines = _find_footer_lines(pages_lines)

    lines: list[str] = []
    for page_lines in pages_lines:
        lines += _remove_page_noise(page_lines, footer_lines)
    lines = [line for line in lines if not CONTENTS_ENTRY.search(line)]

    text = "\n".join(_remove_bibliography(lines))
    text = text.replace(PDFIUM_HYPHEN + "\n", "").replace(PDFIUM_HYPHEN, "")
    return re.sub(r"(\w)-\n(\w)", r"\1\2", text)


def _find_footer_lines(pages_lines: list[list[str]]) -> set[str]:
    if len(pages_lines) < MIN_PAGES_WITH_FOOTER:
        return set()
    page_count_by_line = Counter(
        line
        for page_lines in pages_lines
        for line in {*page_lines[:EDGE_LINES], *page_lines[-EDGE_LINES:]}
    )
    min_pages = max(MIN_PAGES_WITH_FOOTER, len(pages_lines) * FOOTER_PAGE_RATIO)
    return {line for line, count in page_count_by_line.items() if count >= min_pages}


def _remove_page_noise(page_lines: list[str], footer_lines: set[str]) -> list[str]:
    kept_lines = [line for line in page_lines if line not in footer_lines]
    if kept_lines and PAGE_NUMBER.fullmatch(kept_lines[0]):
        kept_lines = kept_lines[1:]
    if kept_lines and PAGE_NUMBER.fullmatch(kept_lines[-1]):
        kept_lines = kept_lines[:-1]
    return kept_lines


def _remove_bibliography(lines: list[str]) -> list[str]:
    """Drop the last bibliography, keeping any section that comes after it."""
    for start in range(len(lines) - 1, len(lines) // 2 - 1, -1):
        heading = BIBLIOGRAPHY_HEADING.fullmatch(lines[start])
        if heading:
            end = _find_bibliography_end(lines, start, heading["number"])
            return lines[:start] + lines[end:]
    return lines


def _find_bibliography_end(
    lines: list[str], start: int, section_number: str | None
) -> int:
    next_section = f"{int(section_number) + 1}" if section_number else None
    for position in range(start + 1, len(lines)):
        line = lines[position]
        follows_numbering = next_section and re.match(rf"{next_section}\.?\s+\w", line)
        if follows_numbering or APPENDIX_HEADING.match(line):
            return position
    return len(lines)


# ----------------------------------------------------------------- splitting
def split_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split into chunks of at most max_chars, cutting at headings or sentences."""
    chunks: list[str] = []
    pending: list[str] = []
    for line in _limit_line_length(text.splitlines(), max_chars):
        while pending and len("\n".join([*pending, line])) > max_chars:
            cut = _find_best_cut(pending, line)
            chunks.append("\n".join(pending[:cut]))
            pending = pending[cut:]
        pending.append(line)
    chunks.append("\n".join(pending))
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def _limit_line_length(lines: list[str], max_chars: int) -> list[str]:
    return [
        line[start : start + max_chars]
        for line in lines
        for start in range(0, max(len(line), 1), max_chars)
    ]


def _find_best_cut(pending: list[str], next_line: str) -> int:
    """Return how many pending lines to emit, looking only at the second half."""
    candidates = range(len(pending), max(1, len(pending) // 2) - 1, -1)
    upcoming = [*pending, next_line]
    for cut in candidates:
        if SECTION_HEADING.fullmatch(upcoming[cut]):
            return cut
    for cut in candidates:
        if pending[cut - 1].endswith(SENTENCE_END):
            return cut
    return len(pending)
