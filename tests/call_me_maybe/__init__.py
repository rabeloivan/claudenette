"""call me maybe 1.7: function calling with constrained decoding on a small
LLM."""
from pathlib import Path

from tests.python_project import readme_notes
from utils.spec import TestMap
from .checks import IGNORED, check_prechecks, source_files
from .runner import run_behaviour, run_static

__all__ = ['get_mapping', 'check_prechecks', 'get_advisories']
PRESERVE_ORDER = True


def _tree() -> list[str]:
    """Every turn-in path; caches are extra files, .venv and data/output are
    local."""
    paths = []
    for path in sorted(Path('.').rglob('*')):
        parts = path.parts
        if parts[0] in ('.git', '.venv') or parts[:2] == ('data', 'output'):
            continue
        if (
            any(
                part in IGNORED or part.endswith('.egg-info') for part in parts
            )
            or path.suffix == '.pyc'
        ):
            continue
        paths.append(path.as_posix())
    # The subject has the student create a uv virtual environment and write
    # data/output/: both are local products of running the program, not turn-in
    # files.
    return paths + ['.venv', '.venv/*', 'data/output', 'data/output/*']


def get_mapping() -> TestMap:
    """Return the call-me-maybe mapping: static checks, then the run."""
    allowed = ['.git'] + _tree()
    common = {
        'allowed_files': allowed,
        'recursive_extra_files': True,
        'turn_in_files': [
            'src/',
            'llm_sdk/',
            'pyproject.toml',
            'uv.lock',
            'data/input/',
            'Makefile',
            'README.md',
            '.gitignore',
        ],
    }
    return {
        '.': (
            'call-me-maybe',
            run_static,
            [],
            {
                **common,
                'python_precheck': True,
                'source_files': [str(p) for p in source_files(Path('.'))],
                'requires_python_modules': ['flake8', 'mypy'],
                'requires_tools': ['make'],
            },
        ),
        'pyproject.toml': (
            'call-me-maybe run',
            run_behaviour,
            [],
            {**common, 'skip_precheck': True},
        ),
    }


def get_advisories() -> list[str]:
    """Return the README and .gitignore notes."""
    return readme_notes()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
