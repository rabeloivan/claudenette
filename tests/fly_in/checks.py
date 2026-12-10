"""Static checks for fly-in: flake8, forbidden graph libraries, OOP,
docstrings, Makefile."""
import ast
from pathlib import Path
import subprocess
from typing import Union

from tests.python_project import (
    IGNORED,
    MYPY_FLAGS,
    docstring_errors,
    makefile_errors,
    python_files,
)
from tests.python_tools import read_tree
from tests.python_tree import run_tree_tool
from utils.ui import print_command_execution
from utils.result_lines import print_check_result

# "Any library that helps with graph logic is forbidden (such as networkx,
# graphlib, etc.)"
GRAPH_LIBRARIES = {
    'networkx',
    'graphlib',
    'igraph',
    'rustworkx',
    'retworkx',
    'graph_tool',
    'dijkstar',
    'pygraph',
    'osmnx',
    'snap',
    'scipy.sparse.csgraph',
}


def _imported(node: ast.AST) -> list[str]:
    """Return the module names an import statement names."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and not node.level:
        return [node.module] + [
            f'{node.module}.{alias.name}' for alias in node.names
        ]
    return []


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Return the forbidden imports of a file."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    errors: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue  # _imported(node) is empty
        for name in _imported(node):
            if any(
                name == lib or name.startswith(lib + '.')
                for lib in GRAPH_LIBRARIES
            ):
                errors.append(
                    f'{path}:{node.lineno}: {name} is a graph library'
                    ' (forbidden)'
                )
                break  # one report per import statement
    return sorted(set(errors))


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """flake8 on the whole tree (FLAKE8 ERR) and graph libraries (FORBIDDEN
    FN)."""
    files = [str(p) for p in python_files(Path('.'))]
    norm_ok = calls_ok = True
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
    if not skip_fn:
        print_command_execution('checking imports for graph libraries')
        errors = [error for path in files for error in forbidden_errors(path)]
        calls_ok = not errors
        print_check_result(
            '\n'.join(errors) if errors else 'imports: OK!', not errors
        )
        print()
    return norm_ok, calls_ok


def structure_errors(root: Union[str, Path]) -> list[str]:
    """Docstrings on every function and class; no module-level function but
    main()."""
    errors = docstring_errors(root)
    for relative in python_files(root):
        try:
            tree = read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError):
            continue
        for node in tree.body:
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name != 'main'
            ):
                errors.append(
                    f'{relative}:{node.lineno}: function {node.name} lives'
                    ' outside a class ("completely object-oriented")'
                )
    return errors


__all__ = [
    'IGNORED',
    'MYPY_FLAGS',
    'GRAPH_LIBRARIES',
    'python_files',
    'forbidden_errors',
    'check_prechecks',
    'structure_errors',
    'makefile_errors',
]
