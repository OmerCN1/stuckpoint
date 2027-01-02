from pathlib import Path

from stuckpoint.folder import data_folder, shown


def test_an_installed_stuckpoint_keeps_its_files_out_of_the_current_folder(tmp_path):
    assert data_folder(tmp_path) == Path.home() / ".stuckpoint"
    (tmp_path / "pyproject.toml").touch()
    assert data_folder(tmp_path) == Path()


def test_paths_are_shown_as_the_user_types_them():
    assert shown(Path.home() / ".stuckpoint" / "gemini-key.txt") == "~/.stuckpoint/gemini-key.txt"
    assert shown(Path("gemini-key.txt")) == "gemini-key.txt"
