"""What main.py needs before it knows rich is installed: exit codes and install
hints.

Nothing here may import rich (or any other dependency): main.py prints these
when an import of the dependencies fails.
"""
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The verdict as an exit status, grep- and diff-style, so a script or a git
# hook can act on it without reading the output: 0 PASSED, 1 FAILED, and 2
# for no verdict - Status UNKNOWN, or a run that could not grade at all (not
# a module directory, an unknown option, no exercise matched, a missing
# tool). Every exit used to be 0 after grading and 1 before it, so FAILED
# and "could not run" looked the same and neither differed from PASSED.
EXIT_CODES = {"PASSED": 0, "FAILED": 1}


EXIT_NO_VERDICT = 2


# Not imported from utils.ui (home_path): it runs before rich is known to be
# installed, when utils.ui cannot be imported.
def _tilde(path: str) -> str:
    """Show a path under the home directory with a leading ~."""
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def install_lines() -> list[str]:
    """The README's install and run commands, with this checkout's real paths.

    main.py runs from the student's directory, so a bare `requirements.txt`
    names a file that isn't there. The local installer works without sudo,
    system pip or venv support, including on managed campus machines.
    """
    return [
        f"python3 {_tilde(os.path.join(REPO, 'install.py'))}",
        "Dependencies are installed in this checkout; no sudo is required.",
        f"python3 {_tilde(os.path.join(REPO, 'main.py'))}",
    ]
