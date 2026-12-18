import os

import file_storage
from file_storage import write_safely


def test_file_held_open_for_a_moment_is_still_replaced(tmp_path, monkeypatch):
    target = tmp_path / "nota.md"
    target.write_text("vieja", encoding="utf-8")
    real_replace = os.replace
    attempts = []

    def busy_once(source, destination):
        attempts.append(destination)
        if len(attempts) == 1:
            raise PermissionError("another program is reading it")
        real_replace(source, destination)

    monkeypatch.setattr(file_storage.os, "replace", busy_once)
    monkeypatch.setattr(file_storage.time, "sleep", lambda seconds: None)

    write_safely(target, "nueva")

    assert target.read_text(encoding="utf-8") == "nueva"
    assert [path.name for path in tmp_path.iterdir()] == ["nota.md"]
