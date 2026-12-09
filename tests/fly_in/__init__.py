"""Fly-in 3.1: a Python drone router, graded by replaying its turns."""
from pathlib import Path

from tests.python_project import readme_notes, tree_paths
from utils.spec import TestMap

from .checks import check_prechecks, python_files
from .runner import run_bonus, run_mandatory

__all__ = ['get_mapping', 'check_prechecks', 'get_advisories']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the Fly-in mapping: the mandatory part, then the bonus."""
    # "You are free to organise your source files as you see fit": everything
    # is a turn-in file except Python caches and virtual environments (EXTRA
    # FILES).
    options = {
        'python_precheck': True,
        'source_files': [str(p) for p in python_files(Path('.'))],
        'allowed_files': ['.git'] + tree_paths(),
        'turn_in_files': [
            'Makefile',
            'your sources and maps',
            'README.md',
            '.gitignore',
        ],
        'recursive_extra_files': True,
        'requires_python_modules': ['flake8', 'mypy'],
        'requires_tools': ['make'],
    }
    return {
        '.': ('fly-in', run_mandatory, [], options),
        'Makefile': (
            'fly-in bonus',
            run_bonus,
            [],
            {
                'skip_precheck': True,
                'bonus': True,
                'requires_mandatory': True,
                'allowed_files': options['allowed_files'],
                'recursive_extra_files': True,
                'requires_python_modules': ['flake8', 'mypy'],
            },
        ),
    }


def get_advisories() -> list[str]:
    """Return the README and .gitignore notes."""
    return readme_notes()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
