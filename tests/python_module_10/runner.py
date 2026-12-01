"""Run Functional Programming: structure and hints, then the behaviour probe (no mypy:
the subject asks for type hints, not for mypy)."""
from pathlib import Path

from tests.python_tree import run_tree_entry
from .checks import ENTRIES, root_errors, run_tree_tool, structure_errors

PROBE = Path(__file__).with_name('probe.py')


def run_entry(index, label):
    files = ENTRIES[index][2]

    def structure(path):
        # The root is judged with each entry's file, so every entry sees it.
        return structure_errors(path) + (root_errors() if path == files[0] else [])
    return run_tree_entry(index, label, files, structure, run_tree_tool, None, PROBE)
