"""RAG against the machine 2.0: retrieval-augmented answers over the vLLM
codebase."""
from pathlib import Path

from tests.python_project import readme_notes
from utils.spec import TestMap
from .checks import (
    check_prechecks,
    python_files,
    readme_section_notes,
    tree_paths,
)
from .runner import run_retrieval
from .answers import run_answers
from .static import run_static

__all__ = ['get_mapping', 'check_prechecks', 'get_advisories']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the RAG mapping: static checks, retrieval, then answers."""
    # .venv, data/{raw,processed,output,datasets} and a root moulinette binary
    # are the subject's own data and the pipeline's products: local, never
    # graded as extra files.
    allowed = [
        '.git',
        '.venv',
        '.venv/*',
        'data/raw',
        'data/raw/*',
        'data/processed',
        'data/processed/*',
        'data/output',
        'data/output/*',
        'data/datasets',
        'data/datasets/*',
        'moulinette',
        'moulinette-ubuntu',
        'moulinette-fedora',
    ] + tree_paths()
    common = {
        'allowed_files': allowed,
        'recursive_extra_files': True,
        'turn_in_files': [
            'src/',
            'pyproject.toml',
            'uv.lock',
            'Makefile',
            'README.md',
            '.gitignore',
            'any configuration file',
        ],
    }
    return {
        '.': (
            'rag',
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
        'pyproject.toml': (
            'rag retrieval',
            run_retrieval,
            [],
            {**common, 'skip_precheck': True},
        ),
        'uv.lock': (
            'rag answers',
            run_answers,
            [],
            {**common, 'skip_precheck': True},
        ),
    }


def get_advisories() -> list[str]:
    """Return the README notes, including the ones on its sections."""
    return readme_notes() + readme_section_notes()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
