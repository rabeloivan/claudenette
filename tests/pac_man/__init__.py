"""Pac-Man 1.5: a maze-chase game in Python, graded statically and from its
command line."""
from pathlib import Path

from tests.a_maze_ing import check_prechecks
from tests.python_project import python_files, readme_notes, tree_paths
from utils.spec import TestMap
from .checks import library_notes, readme_section_notes
from .runner import run_program, run_static

__all__ = ['get_mapping', 'check_prechecks', 'get_advisories']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the Pac-Man mapping: static checks, then the program runs."""
    # Everything in the repository is a turn-in file except Python caches and
    # build output (build/, dist/, *.egg-info): EXTRA FILES. The virtual
    # environment the install rule builds is local and is how the game runs
    # here, so it is allowed.
    allowed = ['.git', '.venv', '.venv/*', 'venv', 'venv/*'] + tree_paths()
    common = {
        'allowed_files': allowed,
        'recursive_extra_files': True,
        'turn_in_files': [
            'pac-man.py',
            'your sources',
            'a configuration file',
            'Makefile',
            'the packaging script or spec',
            'a project-management directory',
            'README.md',
            '.gitignore',
        ],
    }
    return {
        '.': (
            'pac-man',
            run_static,
            [],
            {
                **common,
                'python_precheck': True,
                'source_files': [str(p) for p in python_files(Path('.'))],
                'requires_python_modules': ['flake8', 'mypy'],
                'requires_tools': ['make'],
            },
        ),
        'pac-man.py': (
            'pac-man run',
            run_program,
            [],
            {**common, 'skip_precheck': True},
        ),
    }


def get_advisories() -> list[str]:
    """Return the README, section and graphics-library notes."""
    return readme_notes() + readme_section_notes() + library_notes()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
