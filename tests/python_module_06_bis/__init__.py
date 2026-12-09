"""Code Nexus / Python Module 06-bis, local subject version 1.0."""
from functools import partial

from utils.spec import TestMap

from .checks import check_prechecks, entries, root_allowed
from .runner import run_package, run_root_file

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the Module 06-bis mapping, one entry per exercise."""
    # One tree at the repository root: ex0-2 single files, ex3/ex4 packages
    # with their root scripts. Every entry checks the whole tree against the
    # same list.
    allowed = root_allowed()
    mapping: TestMap = {}
    for index, (label, key, files) in enumerate(entries()):
        run = (partial(_root, label=label) if index < 3
               else partial(_package, index=index, label=label))
        mapping[key] = (
            label, run, [], {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': list(files),
                'requires_python_modules': ['flake8', 'mypy'],
                'allowed_files': allowed,
                'recursive_extra_files': True,
            },
        )
    return mapping


def _root(path: str, *, label: str) -> bool:
    """Grade a root exercise file under its label."""
    return run_root_file(path, label)


def _package(path: str, *, index: int, label: str) -> bool:
    """Grade the package entry at index under its label."""
    return run_package(index, label)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
