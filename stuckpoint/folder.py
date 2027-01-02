"""Where runs, settings and keys are kept."""
from pathlib import Path

PROJECT = Path(__file__).parent.parent


def data_folder(project: Path = PROJECT) -> Path:
    """In a clone of the repository, the current folder: Git ignores the files there.

    An installed Stuckpoint is started from anywhere, perhaps from the folder of the tested site.
    Keys and screenshots must not end up in that site's repository, so they go to the home folder.
    """
    return Path() if (project / "pyproject.toml").is_file() else Path.home() / ".stuckpoint"


def shown(path: Path) -> str:
    """The path as the user would type it."""
    try:
        return f"~/{path.relative_to(Path.home()).as_posix()}"
    except ValueError:
        return str(path)


DATA = data_folder()
RUNS_FOLDER = DATA / "runs"
