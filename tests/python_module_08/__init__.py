"""The Matrix / Python Module 08, local subject."""
from functools import partial
from pathlib import Path

from utils.spec import TestMap

from .checks import ENTRIES, check_prechecks
from .runner import run_entry

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True
LIBRARIES = ['pandas', 'numpy', 'matplotlib']


def get_mapping() -> TestMap:
    """Return the Module 08 mapping, one entry per exercise."""
    mapping: TestMap = {}
    for index, (label, key, files) in enumerate(ENTRIES):
        mapping[key] = (
            label,
            partial(_run, index=index, label=label),
            [],
            {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': list(files),
                'allowed_files': [Path(f).name for f in files],
                'requires_python_modules': ['flake8', 'mypy']
                + (['dotenv'] if index == 2 else []),
                'requires_student_libraries': LIBRARIES if index == 1 else [],
            },
        )
    return mapping


def _run(path: str, *, index: int, label: str) -> bool:
    """Grade the entry at index under its label."""
    return run_entry(index, label)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
