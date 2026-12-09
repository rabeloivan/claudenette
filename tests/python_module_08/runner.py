"""Run The Matrix: structure, mypy, then the scenario probe."""
from pathlib import Path

from tests.python_tree import run_tree_entry
from .checks import ENTRIES, mypy_verdict, run_tree_tool, structure_errors

PROBE = Path(__file__).with_name('probe.py')
DEPS = Path(__file__).resolve().parents[2] / '.deps'


def run_entry(index: int, label: str) -> bool:
    """Grade an entry's file tree: prechecks, then the probe."""
    files = ENTRIES[index][2]

    def structure(path: str) -> list[str]:
        """Return the structure errors of a file."""
        # The root is judged with each entry's first file, so every entry sees
        # it.
        return structure_errors(path)
    return run_tree_entry(
        index,
        label,
        files,
        structure,
        run_tree_tool,
        mypy_verdict,
        PROBE,
        probe_args=(DEPS,),
    )
