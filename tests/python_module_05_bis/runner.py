"""Run The Codex: structure, mypy on the tree, then the scenario probe."""
from pathlib import Path

from tests.python_tree import run_tree_entry
from .checks import ENTRIES, mypy_verdict, run_tree_tool, structure_errors

PROBE = Path(__file__).with_name('probe.py')
DEPS = Path(__file__).resolve().parents[2] / '.deps'


def run_entry(index: int, label: str) -> bool:
    """Grade an entry's file tree: prechecks, then the probe."""
    return run_tree_entry(
        index,
        label,
        ENTRIES[index][2],
        structure_errors,
        run_tree_tool,
        mypy_verdict,
        PROBE,
        probe_args=(DEPS,),
    )
