"""The Codex / Python Module 06, local subject version 2.0."""
from functools import partial

from utils.spec import TestMap

from .checks import ENTRIES, TREE, check_prechecks
from .runner import run_entry

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True
# The four parts grow one tree at the repository root: only its files and .git.
ROOT_ALLOWED = ['.git'] + sorted(
    set(TREE) | {'alchemy', 'alchemy/transmutation', 'alchemy/grimoire'}
)


def get_mapping() -> TestMap:
    """Return the Module 06 mapping, one entry per exercise."""
    mapping: TestMap = {}
    for index, (label, key, files) in enumerate(ENTRIES):
        mapping[key] = (
            label, partial(_run, index=index, label=label), [], {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': list(files),
                'requires_python_modules': ['flake8', 'mypy'],
                'allowed_files': ROOT_ALLOWED,
                'recursive_extra_files': True,
            },
        )
    return mapping


def _run(path: str, *, index: int, label: str) -> bool:
    """Grade the entry at index under its label."""
    return run_entry(index, label)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
