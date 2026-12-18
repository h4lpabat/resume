"""Where files are saved and how they are written without losing old content."""

from __future__ import annotations

import os
import time
from pathlib import Path

OUTPUT_DIR = Path("salida_obsidian")
EXTRACTED_TEXT_FOLDER = "_limpios"
REPLACE_ATTEMPTS = 5  # Windows refuses to replace a file another program is reading
REPLACE_WAIT_SECONDS = 0.2


def parse_folder(folder: str) -> Path:
    """Accept paths with the quotes added by the Windows "Copy as path" command."""
    return Path(folder.strip().strip('"') or OUTPUT_DIR)


def write_safely(path: Path, text: str) -> None:
    """Replace the file only once the new content is completely written."""
    temporary_path = path.with_name(f".{path.name}.tmp")
    try:
        temporary_path.write_text(text, encoding="utf-8")
        for attempt in range(1, REPLACE_ATTEMPTS + 1):
            try:
                os.replace(temporary_path, path)
                break
            except PermissionError:
                if attempt == REPLACE_ATTEMPTS:
                    raise
                time.sleep(REPLACE_WAIT_SECONDS)
    finally:
        temporary_path.unlink(missing_ok=True)
