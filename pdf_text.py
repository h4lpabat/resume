"""PDF text pipeline: extract pages, remove noise and split into model-sized chunks."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pypdfium2

# Larger chunks are faster, but the model skips concepts when one holds many topics.
MAX_CHUNK_CHARS = 3000

# A header/footer is a line found near the edge of almost every page.
EDGE_LINES = 5
MIN_PAGES_WITH_FOOTER = 3
FOOTER_PAGE_RATIO = 0.8

# PDFium emits this character where a word was hyphenated at a line break.
PDFIUM_HYPHEN = "\ufffe"

LABELED_PAGE_NUMBER = re.compile(r"p[áa]gina\s*\d{1,4}(\s*(de|/)\s*\d{1,4})?", re.I)
BARE_PAGE_NUMBER = re.compile(r"(\d{1,4})(\s*(de|/)\s*\d{1,4})?")

CONTENTS_ENTRY = re.compile(r"(?<!\.)\.{4,}\s*(\d{1,4})$")
MIN_CONTENTS_ENTRIES = 2

BIBLIOGRAPHY_HEADING = re.compile(
    r"(?:(?P<number>\d+)\.?\s+)?"
    r"(referencias(\s+bibliogr[áa]ficas)?|bibliograf[íi]a|references|bibliography)"
    r"\s*:?",
    re.I,
)
# Signs of a bibliographic entry: "[12]", a year, a link or a DOI.
REFERENCE_SIGN = re.compile(r"\[\d+\]|\b(19|20)\d{2}\b|https?://|www\.|\bdoi\b", re.I)
REFERENCE_LOOKAHEAD = 5
MAX_LINES_AFTER_LAST_REFERENCE = 10
NEW_SECTION_HEADING = re.compile(
    r"(\d+\.?\s+)?(anexos?|ap[ée]ndices?|glosario|conclusi[óo]n(es)?"
    r"|(unidad|cap[íi]tulo|tema|m[óo]dulo)\s+(\d+|[IVX]+))\b.{0,80}",
    re.I,
)
NUMBERED_HEADING = re.compile(r"(\d{1,2})(\.\d+)*\.?\s+[A-ZÁÉÍÓÚÑ¿]")
SECTION_HEADING = re.compile(r"(#+|\d+(\.\d+)*)\s+[A-ZÁÉÍÓÚÑ¿].{0,100}")
SENTENCE_END = (".", "!", "?", ":", ";")


# ---------------------------------------------------------------- extraction
class UnreadablePdfError(Exception):
    """The file cannot be opened; its message is shown to the user."""


def extract_pages(pdf_path: Path) -> list[str]:
    """Return the text of each page in reading order; damaged pages come out empty."""
    try:
        document = pypdfium2.PdfDocument(pdf_path)
    except pypdfium2.PdfiumError as error:
        if error.err_code == pypdfium2.raw.FPDF_ERR_PASSWORD:
            message = "El PDF está protegido con contraseña. Guárdalo sin ella y vuelve a cargarlo."
        else:
            message = "El PDF está dañado o no es un PDF. Descárgalo de nuevo."
        raise UnreadablePdfError(message) from error
    except OSError as error:
        raise UnreadablePdfError(
            "No se pudo abrir el PDF. Quítalo de la lista y vuelve a cargarlo."
        ) from error
    with document:
        return [_extract_page_text(document, index) for index in range(len(document))]


def _extract_page_text(document: pypdfium2.PdfDocument, page_index: int) -> str:
    try:
        page = document[page_index]
        text_page = page.get_textpage()
    except pypdfium2.PdfiumError:
        return ""
    try:
        return text_page.get_text_range().replace("\r\n", "\n")
    except pypdfium2.PdfiumError:
        return ""
    finally:
        text_page.close()
        page.close()


# ------------------------------------------------------------------ cleaning
def clean_pages(pages: list[str]) -> str:
    """Remove headers, footers, page numbers, contents entries and bibliography."""
    pages_lines = [
        [line.strip() for line in page.splitlines() if line.strip()] for page in pages
    ]
    pages_lines = _remove_page_edges(pages_lines)
    lines = [
        line
        for page_lines in pages_lines
        for line in _remove_contents_entries(page_lines, page_count=len(pages))
    ]
    return _join_hyphenated_words("\n".join(_remove_bibliography(lines)))


def _remove_page_edges(pages_lines: list[list[str]]) -> list[list[str]]:
    footer_lines = _find_footer_lines(pages_lines)
    without_footers = [_strip_edges(lines, footer_lines) for lines in pages_lines]
    numbers_by_page = _find_page_numbers(without_footers)
    return [
        _strip_edges(lines, footer_lines | page_numbers)
        for lines, page_numbers in zip(without_footers, numbers_by_page)
    ]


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


def _find_page_numbers(pages_lines: list[list[str]]) -> list[set[str]]:
    """Find edge numbers that grow with the pages, unlike years or other figures."""
    candidates = [
        (page_index, line, int(number[1]) - page_index)
        for page_index, page_lines in enumerate(pages_lines)
        for line in {*page_lines[:1], *page_lines[-1:]}
        if (number := BARE_PAGE_NUMBER.fullmatch(line))
    ]
    pages_by_offset = Counter(offset for _, _, offset in candidates)
    min_pages = max(2, len(pages_lines) / 2)

    page_numbers: list[set[str]] = [
        {line for line in page_lines if LABELED_PAGE_NUMBER.fullmatch(line)}
        for page_lines in pages_lines
    ]
    for page_index, line, offset in candidates:
        if pages_by_offset[offset] >= min_pages:
            page_numbers[page_index].add(line)
    return page_numbers


def _strip_edges(page_lines: list[str], noise: set[str]) -> list[str]:
    """Remove noise only while it touches the top or the bottom of the page."""
    start, end = 0, len(page_lines)
    while start < end and page_lines[start] in noise:
        start += 1
    while end > start and page_lines[end - 1] in noise:
        end -= 1
    return page_lines[start:end]


def _remove_contents_entries(page_lines: list[str], page_count: int) -> list[str]:
    entries = {
        line
        for line in page_lines
        if (entry := CONTENTS_ENTRY.search(line)) and int(entry[1]) <= page_count
    }
    if len(entries) < MIN_CONTENTS_ENTRIES:
        return page_lines
    return [line for line in page_lines if line not in entries]


def _remove_bibliography(lines: list[str]) -> list[str]:
    """Drop the last bibliography, keeping any section that comes after it."""
    for start in range(len(lines) - 1, len(lines) // 2 - 1, -1):
        heading = BIBLIOGRAPHY_HEADING.fullmatch(lines[start])
        if heading and _starts_bibliography(lines, start):
            end = _find_bibliography_end(lines, start, heading["number"])
            return lines[:start] + lines[end:]
    return lines


def _starts_bibliography(lines: list[str], start: int) -> bool:
    following_lines = lines[start + 1 : start + 1 + REFERENCE_LOOKAHEAD]
    return not lines[start][0].islower() and any(
        REFERENCE_SIGN.search(line) for line in following_lines
    )


def _find_bibliography_end(
    lines: list[str], start: int, section_number: str | None
) -> int:
    last_reference = start
    for position in range(start + 1, len(lines)):
        if _starts_new_section(lines[position], section_number):
            return position
        if REFERENCE_SIGN.search(lines[position]):
            last_reference = position
    if len(lines) - last_reference > MAX_LINES_AFTER_LAST_REFERENCE:
        return last_reference + 1
    return len(lines)


def _starts_new_section(line: str, bibliography_number: str | None) -> bool:
    if not line[0].islower() and NEW_SECTION_HEADING.fullmatch(line):
        return True
    numbered = NUMBERED_HEADING.match(line)
    return bool(
        numbered
        and bibliography_number
        and int(numbered[1]) > int(bibliography_number)
    )


def _join_hyphenated_words(text: str) -> str:
    letter, lowercase = r"([^\W\d_])", r"([a-záéíóúüñ])"
    text = re.sub(rf"{letter}(?:-\n|{PDFIUM_HYPHEN}\n?){lowercase}", r"\1\2", text)
    return text.replace(PDFIUM_HYPHEN, "-")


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
