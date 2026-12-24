import subprocess
import sys
from pathlib import Path

import pytest

from temporary_files import TemporarySession

PROJECT = Path(__file__).parents[1]
OPEN_SESSION_WITH_A_PDF = """
import sys
from pathlib import Path
from temporary_files import TemporarySession
session = TemporarySession(Path(sys.argv[1]))
session.open()
(session.folder / "tema.pdf").write_text("privado")
print(session.folder, flush=True)
sys.stdin.read()
"""


@pytest.fixture
def other_program(tmp_path):
    """Another copy of the program, already running with a loaded PDF."""
    process = subprocess.Popen(
        [sys.executable, "-c", OPEN_SESSION_WITH_A_PDF, str(tmp_path)],
        cwd=PROJECT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    process.folder = Path(process.stdout.readline().strip())
    yield process
    process.kill()
    process.communicate()


def test_copies_left_by_a_killed_program_are_deleted_on_the_next_start(
    tmp_path, other_program
):
    assert (other_program.folder / "tema.pdf").exists()
    other_program.kill()
    other_program.wait()

    session = TemporarySession(tmp_path)
    session.open()

    assert not other_program.folder.exists()
    assert session.folder.is_dir()
    session.close()


def test_copies_of_a_program_still_open_are_kept(tmp_path, other_program):
    session = TemporarySession(tmp_path)
    session.open()
    session.close()

    assert (other_program.folder / "tema.pdf").exists()


def test_closing_leaves_nothing_behind(tmp_path):
    session = TemporarySession(tmp_path)
    session.open()
    (session.folder / "tema.pdf").write_text("privado")

    session.close()

    assert list(tmp_path.iterdir()) == []


def test_files_of_other_programs_are_never_deleted(tmp_path):
    (tmp_path / "ajeno").mkdir()
    (tmp_path / "ajeno" / "foto.png").write_text("x")
    (tmp_path / "suelto.pdf").write_text("x")

    session = TemporarySession(tmp_path)
    session.open()
    session.close()

    assert (tmp_path / "ajeno" / "foto.png").exists()
    assert (tmp_path / "suelto.pdf").exists()


def test_creating_a_session_touches_nothing_until_it_is_opened(tmp_path):
    TemporarySession(tmp_path / "root")

    assert not (tmp_path / "root").exists()


def test_copies_that_cannot_be_deleted_do_not_stop_the_program(tmp_path, monkeypatch):
    abandoned = tmp_path / "session-old"
    abandoned.mkdir()

    def refuse(folder):
        raise PermissionError("in use")

    monkeypatch.setattr("temporary_files.shutil.rmtree", refuse)
    session = TemporarySession(tmp_path)
    session.open()
    monkeypatch.undo()

    assert session.folder.is_dir()
    session.close()
    next_session = TemporarySession(tmp_path)
    next_session.open()
    assert not abandoned.exists()  # tried again on the next start
    next_session.close()
