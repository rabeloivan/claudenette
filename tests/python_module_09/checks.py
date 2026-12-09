"""Static checks for Cosmic Data: imports, structure, v2 validators, mypy with
Pydantic."""
import ast
from pathlib import Path
import sys
from typing import Optional, Union

from tests.python_tools import (
    PYDANTIC_TYPED,
    hint_errors,
    read_tree,
    run_prechecks,
)
from tests.python_tree import run_tree_tool as shared_tree_tool

__all__ = [
    'ENTRIES',
    'TREE',
    'CLASSES',
    'check_prechecks',
    'forbidden_errors',
    'structure_errors',
    'root_errors',
    'run_tree_tool',
    'mypy_verdict',
    'entry_of',
]

# (label, key, turn-in files) in subject order.
ENTRIES = (
    ('ex0 space station', 'ex0', ('ex0/space_station.py',)),
    ('ex1 alien contact', 'ex1', ('ex1/alien_contact.py',)),
    ('ex2 space crew', 'ex2', ('ex2/space_crew.py',)),
)
TREE = tuple(path for _, _, files in ENTRIES for path in files)
# Class names the subject gives, and the model carrying
# @model_validator(mode='after').
CLASSES = (('SpaceStation',), ('ContactType', 'AlienContact'),
           ('Rank', 'CrewMember', 'SpaceMission'))
VALIDATED = (None, 'AlienContact', 'SpaceMission')
# "Pydantic 2.x for every exercise"; "Standard library modules (json, csv,
# datetime, etc.) are allowed". Any other third-party module is not.
STANDARD = set(sys.stdlib_module_names)
V1 = ('validator', 'root_validator')


def entry_of(path: Union[str, Path]) -> int:
    """Return the index of the entry a file or key belongs to."""
    name = Path(path).as_posix()
    for index, (_, key, files) in enumerate(ENTRIES):
        if (
            name == key
            or name in files
            or any(name.endswith('/' + f) for f in files)
        ):
            return index
    raise ValueError(path)


def _top(name: Optional[str]) -> str:
    """Return the top-level package of a module name."""
    return (name or '').split('.')[0]


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Imports other than pydantic and the standard library."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []

    def allowed(name: Optional[str]) -> bool:
        """Whether a module is pydantic or in the standard library."""
        return _top(name) == 'pydantic' or _top(name) in STANDARD
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            errors += [f'line {node.lineno}: import {a.name} is not authorized'
                       for a in node.names if not allowed(a.name)]
        elif isinstance(node, ast.ImportFrom) and node.level:
            errors.append(
                f'line {node.lineno}: relative imports are not authorized here'
            )
        elif isinstance(node, ast.ImportFrom) and not allowed(node.module):
            errors.append(
                f'line {node.lineno}: from {node.module} import is not'
                ' authorized'
            )
    if any('typing_extensions' in e for e in errors):
        errors.append(
            'typing_extensions is not the standard library; to return the'
            ' model from a validator, annotate it with the class name in'
            ' quotes, e.g. -> "AlienContact"'
        )
    return errors


def _pydantic_names(tree: ast.AST) -> tuple[set[str], dict[str, str]]:
    """Local names bound to the pydantic module and to its attributes."""
    modules: set[str] = set()
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {
                a.asname or a.name
                for a in node.names
                if _top(a.name) == 'pydantic'
            }
        elif (
            isinstance(node, ast.ImportFrom)
            and _top(node.module) == 'pydantic'
        ):
            names.update({a.asname or a.name: a.name for a in node.names})
    return modules, names


def _pydantic_attr(node: ast.AST, modules: set[str],
                   names: dict[str, str]) -> str:
    """The pydantic attribute a name or a pydantic.attr expression refers
    to."""
    if isinstance(node, ast.Name):
        return names.get(node.id, '')
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and node.value.id in modules:
        return node.attr
    return ''


def _after_validator(decorator: ast.AST, modules: set[str],
                     names: dict[str, str]) -> bool:
    """@model_validator(mode='after'), also @pydantic.model_validator or an
    alias."""
    if not isinstance(decorator, ast.Call):
        return False
    return _pydantic_attr(
        decorator.func, modules, names
    ) == 'model_validator' and any(
        k.arg == 'mode'
        and isinstance(k.value, ast.Constant)
        and k.value.value == 'after'
        for k in decorator.keywords
    )


def _v1_references(tree: ast.AST, modules: set[str],
                   names: dict[str, str]) -> list[str]:
    """Pydantic v1 decorators, imported or used: the subject says to avoid
    them. A local variable that merely happens to be called validator is not
    one."""
    found = {original for original in names.values() if original in V1}
    for node in ast.walk(tree):
        attr = _pydantic_attr(node, modules, names)
        if attr in V1:
            found.add(attr)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                target = (
                    decorator.func
                    if isinstance(decorator, ast.Call)
                    else decorator
                )
                if isinstance(target, ast.Name) and target.id in V1:
                    found.add(target.id)
    return sorted(found)


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Type hints, main(), the subject's classes and the v2 model validator."""
    name = Path(path).as_posix()
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [f'{name}: {exc}']
    index = entry_of(path)
    errors = list(hint_errors(tree))
    top = {node.name: node for node in tree.body
           if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    if not isinstance(top.get('main'), ast.FunctionDef):
        errors.append('a main() function is required')
    for cls in CLASSES[index]:
        if not isinstance(top.get(cls), ast.ClassDef):
            errors.append(f'class {cls} is required')
    modules, names = _pydantic_names(tree)
    validated = VALIDATED[index]
    model = top.get(validated) if validated else None
    if isinstance(model, ast.ClassDef) and not any(
            _after_validator(d, modules, names) for item in model.body
            if isinstance(item, ast.FunctionDef) for d in item.decorator_list):
        errors.append(
            f"{model.name} needs a @model_validator(mode='after') method"
        )
    errors += [f'{v} is the Pydantic v1 decorator: use model_validator'
               for v in _v1_references(tree, modules, names)]
    return [f'{name}: {e}' for e in errors]


def root_errors(root: Union[str, Path] = '.') -> list[str]:
    """The repository holds the three exercise directories only ("return only
    the files requested"); each entry's extra-file check covers its own
    directory."""
    allowed = {'.git'} | {key for _, key, _ in ENTRIES}
    try:
        names = sorted(p.name for p in Path(root).iterdir())
    except OSError as exc:
        return [str(exc)]
    return [f'unexpected file or directory at the repository root: {name}'
            for name in names if name not in allowed]


def run_tree_tool(module: str, files: list[str],
                  root: Union[str, Path] = '.') -> tuple[bool, str]:
    """flake8 or mypy on a copy of the turn-in tree; mypy reads the real
    Pydantic."""
    return shared_tree_tool(
        module, files, TREE, root, student_typed=PYDANTIC_TYPED
    )


def mypy_verdict(ok: bool, diagnostic: str, index: int,
                 root: Union[str, Path] = '.') -> tuple[bool, str]:
    """No mypy error is tolerated in this module."""
    return ok, diagnostic


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    # The mapping key is the exercise directory; the checks run on its file.
    files = list(ENTRIES[entry_of(paths[0])][2])
    return run_prechecks(files, forbidden_errors, skip_norm, skip_fn)
