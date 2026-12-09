"""DataDeck / Python Module 07, local subject version 3.0."""
from functools import partial

from utils.spec import TestMap

from .checks import check_prechecks, entries, root_allowed
from .runner import run_package

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the Module 07 mapping, one entry per exercise."""
    # One tree at the repository root: three packages with their root scripts.
    # Every entry checks the whole tree against the same list.
    allowed = root_allowed()
    mapping: TestMap = {}
    for index, (label, key, files) in enumerate(entries()):
        mapping[key] = (
            label, partial(_package, index=index, label=label), [], {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': list(files),
                'requires_python_modules': ['flake8', 'mypy'],
                'allowed_files': allowed,
                'recursive_extra_files': True,
            },
        )
    return mapping


def _package(path: str, *, index: int, label: str) -> bool:
    """Grade the package entry at index under its label."""
    return run_package(index, label)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
