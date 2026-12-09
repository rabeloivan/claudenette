"""Run DataDeck: three packages graded as one tree with the shared creature
probe."""
from pathlib import Path

from tests.python_tree import run_tree_entry
from .checks import entries, mypy_verdict, run_tree_tool, structure_errors

PROBE = Path(__file__).with_name('probe.py')


def run_package(index: int, label: str) -> bool:
    """Grade a package entry's file tree: prechecks, then the probe."""
    files = entries()[index][2]
    return run_tree_entry(index, label, files, structure_errors, run_tree_tool,
                          mypy_verdict, PROBE)
