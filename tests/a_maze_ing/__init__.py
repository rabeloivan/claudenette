"""A-Maze-ing 2.3: a Python maze generator, graded on the maze files it
writes."""
from pathlib import Path
import subprocess

from tests.python_project import python_files, readme_notes, tree_paths
from tests.python_tree import run_tree_tool
from utils.spec import TestMap
from utils.ui import print_command_execution
from utils.result_lines import print_check_result

from .runner import run_bonus, run_mandatory

__all__ = ['get_mapping', 'check_prechecks', 'get_advisories']
PRESERVE_ORDER = True


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """flake8 on the whole tree (FLAKE8 ERR). The subject forbids no import."""
    files = [str(p) for p in python_files(Path('.'))]
    norm_ok = True
    if not skip_norm:
        print_command_execution(
            'flake8 . (every Python file, default configuration)'
        )
        try:
            norm_ok, diagnostic = run_tree_tool('flake8', files, files)
        except subprocess.TimeoutExpired:
            norm_ok, diagnostic = False, 'flake8 timed out'
        print_check_result('flake8: OK!' if norm_ok else diagnostic, norm_ok)
        print()
    return norm_ok, True


def get_mapping() -> TestMap:
    """Return the A-Maze-ing mapping: the mandatory part, then the bonus."""
    # Everything in the repository is a turn-in file except Python caches,
    # virtual environments and build output (build/, dist/, *.egg-info): EXTRA
    # FILES.
    allowed = ['.git'] + tree_paths()
    options = {
        'python_precheck': True,
        # check_prechecks runs no call check: the subject forbids no import,
        # so --skip-fn has nothing to skip (refused, 2026-12-09).
        'no_function_check': True,
        'source_files': [str(p) for p in python_files(Path('.'))],
        'allowed_files': allowed,
        'turn_in_files': [
            'a_maze_ing.py',
            'your sources',
            'a default configuration',
            'Makefile',
            'LICENSE.md',
            'the mazegen package',
            'README.md',
            '.gitignore',
        ],
        'recursive_extra_files': True,
        'requires_python_modules': ['flake8', 'mypy'],
        'requires_tools': ['make'],
    }
    return {
        '.': ('a-maze-ing', run_mandatory, [], options),
        'a_maze_ing.py': ('a-maze-ing bonus', run_bonus, [], {
            'skip_precheck': True, 'bonus': True, 'requires_mandatory': True,
            'allowed_files': allowed, 'recursive_extra_files': True,
            'requires_python_modules': ['flake8', 'mypy']}),
    }


def get_advisories() -> list[str]:
    """Return the README and .gitignore notes."""
    return readme_notes()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
