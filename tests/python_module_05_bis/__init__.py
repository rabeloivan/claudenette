"""The Codex / Python Module 05-bis, local subject."""
from functools import partial
from pathlib import Path

from utils.spec import TestMap

from .checks import ENTRIES, TREE, check_prechecks
from .runner import run_entry

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True
# Exercises 2-4 share the repository root: everything outside ex0/ and ex1/
# must be part of the final tree (ex0/ and ex1/ are judged by their own
# entries).
ROOT_ALLOWED = ['.git', 'ex0', 'ex0/*', 'ex1', 'ex1/*'] + sorted(
    {path for path in TREE if not path.startswith(('ex0/', 'ex1/'))}
    | {'alchemy', 'alchemy/transmutation', 'alchemy/grimoire'})


def get_mapping() -> TestMap:
    """Return the Module 05-bis mapping, one entry per exercise."""
    mapping: TestMap = {}
    for index, (label, key, files) in enumerate(ENTRIES):
        allowed: dict[str, object]
        if index < 2:
            allowed = {'allowed_files': [Path(f).name for f in files]}
        else:
            allowed = {
                'allowed_files': ROOT_ALLOWED,
                'recursive_extra_files': True,
            }
        mapping[key] = (
            label,
            partial(_run, index=index, label=label),
            [],
            {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': list(files),
                'requires_python_modules': ['flake8', 'mypy']
                + (['dotenv'] if index == 1 else []),
                'requires_student_libraries': (
                    ['pandas', 'numpy'] if index == 0 else []
                ),
                **allowed,
            },
        )
    return mapping


def _run(path: str, *, index: int, label: str) -> bool:
    """Grade the entry at index under its label."""
    return run_entry(index, label)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
