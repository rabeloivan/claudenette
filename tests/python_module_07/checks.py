"""Static checks for DataDeck (07): ex0-ex2 packages and their root scripts."""
import ast
from pathlib import Path
import subprocess
from typing import Union

from tests.python_tools import hint_errors, read_tree
from tests.python_tree import run_tree_tool as shared_tree_tool
from utils.ui import print_command_execution
from utils.result_lines import print_check_result

__all__ = [
    'PACKAGES',
    'SCRIPTS',
    'entries',
    'tree',
    'root_allowed',
    'forbidden_errors',
    'structure_errors',
    'run_tree_tool',
    'mypy_verdict',
    'check_prechecks',
    'package_files',
]

# (label, key, root scripts, package directory), in subject order.
PACKAGES = (('ex0 factory', 'battle.py', ('battle.py',), 'ex0'),
            ('ex1 capabilities', 'capacitor.py', ('capacitor.py',), 'ex1'),
            ('ex2 strategy', 'tournament.py', ('tournament.py',), 'ex2'))
SCRIPTS = {script for _, _, scripts, _ in PACKAGES for script in scripts}
CACHES = {'__pycache__', '.mypy_cache'}
IMPORTS = {'abc', 'typing'}
OWN = {'ex0', 'ex1', 'ex2'}
# Abstract classes the subject names (entity, factory and strategy names are
# free).
ABSTRACT: dict[str, dict[str, tuple[str, ...]]] = {
    'ex0': {
        'Creature': ('ABC', 'attack'),
        'CreatureFactory': ('ABC', 'create_base', 'create_evolved'),
    },
    'ex1': {
        'HealCapability': ('ABC', 'heal'),
        'TransformCapability': ('ABC', 'transform', 'revert'),
    },
    'ex2': {'BattleStrategy': ('ABC', 'act', 'is_valid')},
}
CAPABILITIES = ('HealCapability', 'TransformCapability')


def package_files(package: str, root: Union[str, Path] = '.') -> list[str]:
    """Every .py file of a package at any depth, caches and hidden directories
    aside."""
    base = Path(root) / package
    found: list[str] = []
    for path in sorted(base.rglob('*.py')):
        parts = path.relative_to(root).parts
        if not any(p in CACHES or p.startswith('.') for p in parts[:-1]):
            found.append(path.relative_to(root).as_posix())
    return found


def entries(
    root: Union[str, Path] = '.',
) -> list[tuple[str, str, tuple[str, ...]]]:
    """(label, key, files) for the three exercises, read from the submission
    tree."""
    found = []
    for label, key, scripts, package in PACKAGES:
        init = f'{package}/__init__.py'
        files = [init] + [f for f in package_files(package, root) if f != init]
        found.append((label, key, tuple(scripts) + tuple(files)))
    return found


def tree(root: Union[str, Path] = '.') -> tuple[str, ...]:
    """Return every file of the expected tree under root."""
    return tuple(path for _, _, files in entries(root) for path in files)


def root_allowed(root: Union[str, Path] = '.') -> list[str]:
    """The turn-in files plus .git: .py files at any depth inside ex0/, ex1/
    and ex2/."""
    allowed = ['.git', *sorted(SCRIPTS)]
    for _, _, _, package in PACKAGES:
        allowed += [package, f'{package}/*.py']
        base = Path(root) / package
        if base.is_dir():
            allowed += sorted(
                p.relative_to(root).as_posix()
                for p in base.rglob('*')
                if p.is_dir()
                and not any(
                    part in CACHES or part.startswith('.')
                    for part in p.relative_to(base).parts
                )
            )
    return allowed


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """abc, typing and this project's ex0-ex2 packages; never eval()/exec()."""
    try:
        tree_ = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    errors = []
    for node in ast.walk(tree_):
        if isinstance(node, ast.Import):
            errors += [
                f'line {node.lineno}: import {a.name} is not authorized'
                for a in node.names
                if a.name not in IMPORTS and a.name.split('.')[0] not in OWN
            ]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 \
                and node.module not in IMPORTS \
                and (node.module or '').split('.')[0] not in OWN:
            errors.append(
                f'line {node.lineno}: from {node.module} import is not'
                ' authorized'
            )
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in ('eval', 'exec'):
            errors.append(
                f'line {node.lineno}: {node.func.id}() is not authorized'
            )
    return errors


def _text(node: ast.AST) -> str:
    """Return a node as compact source."""
    return ast.unparse(node).replace(' ', '')


def _package_classes(package: str) -> dict[str, tuple[str, ast.ClassDef]]:
    """Return the classes of a package by name, with their files."""
    classes: dict[str, tuple[str, ast.ClassDef]] = {}
    for path in package_files(package):
        try:
            module = read_tree(path)
        except (SyntaxError, UnicodeError, OSError):
            continue
        for node in module.body:
            if isinstance(node, ast.ClassDef):
                classes.setdefault(node.name, (path, node))
    return classes


def _architecture_errors(package: str) -> list[str]:
    """Return what the package's class architecture lacks."""
    errors: list[str] = []
    classes = _package_classes(package)
    for name, (base, *methods) in ABSTRACT[package].items():
        if name not in classes:
            errors.append(f'{package}/ must define the abstract class {name}')
            continue
        path, node = classes[name]
        if not any(_text(b) in ('ABC', 'abc.ABC') for b in node.bases):
            errors.append(f'{path}: {name} must inherit from ABC')
        for method in methods:
            found = next(
                (
                    n
                    for n in node.body
                    if isinstance(n, ast.FunctionDef) and n.name == method
                ),
                None,
            )
            if found is None or not any(
                _text(d) in ('abstractmethod', 'abc.abstractmethod')
                for d in found.decorator_list
            ):
                errors.append(
                    f'{path}: {name} must declare the abstract method {method}'
                )
        if name == 'Creature' and not any(
            isinstance(n, ast.FunctionDef) and n.name == 'describe'
            for n in node.body
        ):
            errors.append(
                f'{path}: Creature must define the concrete method describe'
            )
        if name in CAPABILITIES and any(
            _text(b) == 'Creature' or _text(b).endswith('.Creature')
            for b in node.bases
        ):
            errors.append(f'{path}: {name} must not inherit from Creature')
    if package == 'ex1':
        own = sorted(
            n for n in ('Creature', 'CreatureFactory') if n in classes
        )
        if own:
            errors.append(
                "ex1/ must build on ex0's Creature and CreatureFactory, not "
                'define ' + ', '.join(own)
            )
    return errors


def _script_import_errors(path: str, tree_: ast.AST) -> list[str]:
    """Root scripts reach ex0-ex2 through what the packages expose, never a
    submodule."""
    errors = []
    for node in ast.walk(tree_):
        if isinstance(node, ast.Import):
            errors += [
                f'{path}: line {node.lineno}: import {a.name} bypasses the '
                f'{a.name.split(".")[0]} package'
                for a in node.names
                if a.name.split('.')[0] in OWN and '.' in a.name
            ]
        elif (
            isinstance(node, ast.ImportFrom)
            and (node.module or '').split('.')[0] in OWN
            and '.' in (node.module or '')
        ):
            errors.append(
                f'{path}: line {node.lineno}: from {node.module} import'
                f' bypasses the {(node.module or "").split(".")[0]} package'
                ' (import'
                ' from it directly)'
            )
    return errors


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Return what the subject requires of the file's structure but is
    missing.
    """
    name = Path(path).as_posix()
    try:
        tree_ = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [f'{name}: {exc}']
    errors = [f'{name}: {e}' for e in hint_errors(tree_)]
    if name in SCRIPTS:
        errors += _script_import_errors(name, tree_)
    for _, key, _, package in PACKAGES:
        if name == key:
            errors += _architecture_errors(package)
    return errors


def run_tree_tool(module: str, files: list[str],
                  root: Union[str, Path] = '.') -> tuple[bool, str]:
    """Run flake8 or mypy on files over the module's tree."""
    return shared_tree_tool(module, files, tree(root), root)


def mypy_verdict(ok: bool, diagnostic: str,
                 index: int) -> tuple[bool, str]:
    """DataDeck expects no mypy issue at all."""
    return ok, diagnostic


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    key = Path(paths[0]).as_posix()
    files = next(f for _, k, f in entries() if k == key)
    norm_ok = calls_ok = True
    if not skip_norm:
        print_command_execution('flake8 ' + ' '.join(files))
        try:
            norm_ok, diagnostic = run_tree_tool('flake8', list(files))
        except subprocess.TimeoutExpired:
            norm_ok, diagnostic = False, 'flake8 timed out'
        print_check_result('flake8: OK!' if norm_ok else diagnostic, norm_ok)
        print()
    if not skip_fn:
        print_command_execution('checking Python authorized imports and calls')
        for path in files:
            errors = forbidden_errors(path)
            calls_ok = calls_ok and not errors
            print_check_result(
                (
                    '\n'.join(f'{path}: {e}' for e in errors)
                    if errors
                    else f'{path}: OK!'
                ),
                not errors,
            )
        print()
    return norm_ok, calls_ok
