"""Run Cosmic Data: structure, mypy with Pydantic, then the behaviour probe."""
from pathlib import Path

from tests.python_tree import run_tree_entry
from .checks import ENTRIES, mypy_verdict, root_errors, run_tree_tool, structure_errors

PROBE = Path(__file__).with_name('probe.py')
DEPS = Path(__file__).resolve().parents[2] / '.deps'


def run_entry(index, label):
    files = ENTRIES[index][2]

    def structure(path):
        # The root is judged with each entry's file, so every entry sees it.
        return structure_errors(path) + (root_errors() if path == files[0] else [])
    return run_tree_entry(index, label, files, structure, run_tree_tool, mypy_verdict, PROBE,
                          probe_args=(DEPS,))
