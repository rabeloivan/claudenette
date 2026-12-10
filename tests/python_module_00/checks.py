"""Subject-specific source checks; no C norm or symbol checks apply here."""
import ast
from pathlib import Path
import subprocess
import tokenize
from typing import Union

from tests.python_tools import run_tool
from utils.ui import print_command_execution
from utils.result_lines import print_check_result

__all__ = [
    'run_tool',
    'structure_errors',
    'forbidden_errors',
    'check_prechecks',
]


def read_tree(path: Union[str, Path]) -> ast.Module:
    """Parse a Python file with its declared encoding."""
    with tokenize.open(path) as source:
        return ast.parse(source.read(), filename=str(path))


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Return what the subject requires of the file's structure but is
    missing.
    """
    name = Path(path).stem
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [str(exc)]
    definitions = [
        node for node in tree.body if isinstance(node, ast.FunctionDef)
    ]
    targets = [node for node in definitions if node.name == name]
    errors = []
    if len(targets) != 1:
        errors.append(f'file must define {name} exactly once')
    node: ast.AST
    for index, node in enumerate(tree.body):
        if (
            index == 0
            and isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            # A module docstring is documentation, not a main program.
            continue
        if not isinstance(node, ast.FunctionDef):
            errors.append(
                f'line {node.lineno}: only function definitions belong at'
                ' module level'
            )
    recursive = name == 'ft_count_harvest_recursive'
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not recursive and node not in targets:
                errors.append(
                    f'line {node.lineno}: extra function {node.name} is not'
                    ' requested'
                )
            if node.decorator_list:
                errors.append(
                    f'line {node.lineno}: decorators are not requested'
                )
            if any(
                isinstance(part, ast.Call)
                for default in node.args.defaults
                + [v for v in node.args.kw_defaults if v is not None]
                for part in ast.walk(default)
            ):
                errors.append(
                    f'line {node.lineno}: function defaults must not run'
                    ' input/output code'
                )
        if isinstance(node, ast.ClassDef):
            errors.append(f'line {node.lineno}: classes are not requested')
    if targets and name == 'ft_seed_inventory':
        function = targets[0]
        args = function.args
        expected = [('seed_type', 'str'), ('quantity', 'int'), ('unit', 'str')]
        actual = [
            (a.arg, ast.unparse(a.annotation) if a.annotation else None)
            for a in args.args
        ]
        # String forward references denote the same types without executing
        # them.
        actual = [(n, a.strip("'\"") if a else a) for n, a in actual]
        if (
            actual != expected
            or args.posonlyargs
            or args.kwonlyargs
            or args.vararg
            or args.kwarg
            or args.defaults
        ):
            errors.append(
                'signature must be (seed_type: str, quantity: int, unit: str)'
            )
        annotation = ast.unparse(function.returns) if function.returns else ''
        if annotation.strip("'\"") != 'None':
            errors.append('ft_seed_inventory must declare -> None')
    return errors


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Return the forbidden constructs of a file."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []  # Syntax is diagnosed by the structural/flake8 checks.
    name = Path(path).stem
    allowed = {'print'}
    if name not in ('ft_hello_garden', 'ft_seed_inventory'):
        allowed.add('input')
    if name not in ('ft_hello_garden', 'ft_garden_name', 'ft_seed_inventory'):
        allowed.add('int')
    if name.startswith('ft_count_harvest_'):
        allowed.add('range')
    if name == 'ft_count_harvest_recursive':
        allowed.update(
            n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
        )
    # Accept ordinary local aliases of authorized functions, without granting
    # arbitrary builtin calls merely because an alias is used.
    aliases: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(
                    node.value, ast.Name
                ):
                    aliases.setdefault(target.id, set()).add(node.value.id)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and isinstance(node.value, ast.Name)
        ):
            aliases.setdefault(node.target.id, set()).add(node.value.id)
    for _ in range(len(aliases)):
        allowed.update(
            alias for alias, values in aliases.items() if values <= allowed
        )
    methods = {m for m in dir(str) if not m.startswith('_')}
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            errors.append(f'line {node.lineno}: imports are not authorized')
        if not isinstance(node, ast.Call):
            continue
        valid = isinstance(node.func, ast.Name) and node.func.id in allowed
        if name == 'ft_seed_inventory' and isinstance(
            node.func, ast.Attribute
        ):
            valid = node.func.attr in methods
        if not valid:
            errors.append(
                f'line {node.lineno}: unauthorized call'
                f' {ast.unparse(node.func)}()'
            )
    return errors


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run the flake8 and forbidden-construct prechecks of the files."""
    norm_ok = calls_ok = True
    if not skip_norm:
        print_command_execution('flake8 ' + ' '.join(paths))
        try:
            norm_ok, diagnostic = run_tool('flake8', paths)
        except subprocess.TimeoutExpired:
            norm_ok, diagnostic = False, 'flake8 timed out'
        print_check_result('flake8: OK!' if norm_ok else diagnostic, norm_ok)
        print()
    if not skip_fn:
        print_command_execution('checking Python authorized calls')
        for path in paths:
            errors = forbidden_errors(path)
            calls_ok = calls_ok and not errors
            print_check_result(
                '\n'.join(errors) if errors else f'{Path(path).name}: OK!',
                not errors,
            )
        print()
    return norm_ok, calls_ok
