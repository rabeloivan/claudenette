"""The RAG static entry: structure, flake8, mypy, docstrings, the subject's
pydantic models, Fire and tqdm, read without running the project."""
import ast
from pathlib import Path
import subprocess
from typing import Union

from tests.case_kit import check_factory, report_counts
from tests.python_project import MYPY_FLAGS
from tests.python_tools import read_tree
from tests.python_tree import run_tree_tool
from tests.python_verdicts import record_mypy, skip_mypy
from utils.ui import print_command_execution, print_test_section

from .checks import model_errors, project_errors, python_files


def _docstring_errors(root: Union[str, Path]) -> list[str]:
    """Return the functions and classes that lack a docstring."""
    errors = []
    for relative in python_files(root):
        try:
            tree = read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError) as exc:
            errors.append(f'{relative}: {exc}')
            continue
        for node in ast.walk(tree):
            if (
                isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                )
                and ast.get_docstring(node) is None
            ):
                kind = (
                    'class' if isinstance(node, ast.ClassDef) else 'function'
                )
                errors.append(
                    f'{relative}:{node.lineno}: {kind} {node.name} has no '
                    'docstring'
                )
    return errors


def _static(root: Union[str, Path]) -> list[int]:
    """Grade the static part: structure, models, docstrings and the
    Makefile.
    """
    counter = [0, 0]
    check = check_factory(counter)
    print_command_execution(
        'Python tests for RAG against the machine (nothing runs)'
    )
    files = [str(p) for p in python_files(root)]

    print_test_section("Type checking (the subject's lint flags)")
    print_command_execution(
        'mypy ' + ' '.join(MYPY_FLAGS) + ' . (data/ and .venv excluded)'
    )
    if not skip_mypy():
        if files:
            try:
                ok, diagnostic = run_tree_tool(
                    'mypy',
                    files,
                    files,
                    root=str(root),
                    extra_flags=MYPY_FLAGS,
                )
            except subprocess.TimeoutExpired:
                ok, diagnostic = False, 'mypy timed out'
        else:
            ok, diagnostic = False, 'no Python file in the repository'
        record_mypy(ok)
        check(
            ok,
            "passes mypy with the subject's flags",
            'no mypy error',
            diagnostic,
            title='Type annotations',
            value='mypy passed',
        )

    print_test_section('Structure')
    errors = model_errors(root)
    check(
        not errors,
        "the subject's pydantic models",
        'MinimalSource, UnansweredQuestion, AnsweredQuestion, RagDataset,'
        ' MinimalSearchResults, MinimalAnswer, StudentSearchResults and'
        ' StudentSearchResultsAndAnswer, pydantic, with their fields',
        '; '.join(errors[:6]),
        title='Data models',
        value='all eight',
    )
    errors = _docstring_errors(root)
    check(
        not errors,
        'a docstring on every function and class',
        'PEP 257 docstrings',
        '; '.join(errors[:5]),
        title='Docstrings',
        value='everywhere',
    )
    errors = project_errors(root)
    check(
        not errors,
        'project layout, Fire, tqdm, Makefile',
        'src/__main__.py, pyproject.toml and uv.lock; fire and tqdm imported'
        ' and listed; the five Makefile rules',
        '; '.join(errors[:6]),
        title='Project',
        value='complete',
    )
    return counter


def run_static(path: str) -> bool:
    """Grade the static entry."""
    return report_counts('rag', _static, path)
