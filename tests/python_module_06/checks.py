"""Static checks for The Codex 2.0: own-module imports, sys.path, import forms,
hints."""
import ast
from pathlib import Path
import re
import subprocess
from typing import Optional, Union

from tests.python_tools import hint_errors, read_tree
from tests.python_tree import run_tree_tool as shared_tree_tool
from utils.ui import print_command_execution
from utils.result_lines import print_check_result

__all__ = [
    'ENTRIES',
    'TREE',
    'check_prechecks',
    'forbidden_errors',
    'structure_errors',
    'run_tree_tool',
    'mypy_verdict',
    'entry_of',
]

# (label, key, turn-in files): the four parts of one tree at the repository
# root.
ENTRIES = (
    (
        'part1 alembic',
        'ft_alembic_0.py',
        (
            'elements.py',
            'alchemy/__init__.py',
            'alchemy/elements.py',
            'ft_alembic_0.py',
            'ft_alembic_1.py',
            'ft_alembic_2.py',
            'ft_alembic_3.py',
            'ft_alembic_4.py',
            'ft_alembic_5.py',
        ),
    ),
    (
        'part2 distillation',
        'ft_distillation_0.py',
        ('alchemy/potions.py', 'ft_distillation_0.py', 'ft_distillation_1.py'),
    ),
    (
        'part3 transmutation',
        'ft_transmutation_0.py',
        (
            'alchemy/transmutation/__init__.py',
            'alchemy/transmutation/recipes.py',
            'ft_transmutation_0.py',
            'ft_transmutation_1.py',
            'ft_transmutation_2.py',
        ),
    ),
    (
        'part4 kaboom',
        'ft_kaboom_0.py',
        (
            'alchemy/grimoire/__init__.py',
            'alchemy/grimoire/dark_spellbook.py',
            'alchemy/grimoire/dark_validator.py',
            'alchemy/grimoire/light_spellbook.py',
            'alchemy/grimoire/light_validator.py',
            'ft_kaboom_0.py',
            'ft_kaboom_1.py',
        ),
    ),
)
TREE = tuple(path for _, _, files in ENTRIES for path in files)
OWN = {'elements', 'alchemy'}
REQUIRED = {
    'elements.py': ('create_fire', 'create_water'),
    'alchemy/elements.py': ('create_earth', 'create_air'),
    'alchemy/potions.py': ('healing_potion', 'strength_potion'),
    'alchemy/transmutation/recipes.py': ('lead_to_gold',),
    'alchemy/grimoire/light_spellbook.py': ('light_spell_allowed_ingredients',
                                            'light_spell_record'),
    'alchemy/grimoire/light_validator.py': ('validate_ingredients',),
    'alchemy/grimoire/dark_spellbook.py': ('dark_spell_allowed_ingredients',
                                           'dark_spell_record'),
}
# Each script's required import, as (kind, module, imported name or None).
FORMS = {
    'ft_alembic_0.py': ('import', 'elements'),
    'ft_alembic_1.py': ('from', 'elements'),
    'ft_alembic_2.py': ('import', 'alchemy.elements'),
    'ft_alembic_3.py': ('from', 'alchemy.elements'),
    'ft_alembic_4.py': ('import', 'alchemy'),
    'ft_alembic_5.py': ('from', 'alchemy'),
    'ft_distillation_0.py': ('from', 'alchemy.potions'),
    'ft_distillation_1.py': ('import', 'alchemy'),
    'ft_transmutation_0.py': ('import', 'alchemy.transmutation.recipes'),
    'ft_transmutation_1.py': ('import', 'alchemy.transmutation'),
    'ft_transmutation_2.py': ('import', 'alchemy'),
}
MYPY_ERROR = re.compile(r'^([^:]+):(\d+): error: (.*)\[([a-z-]+)\]$')


def entry_of(path: Union[str, Path]) -> int:
    """Return the index of the entry a file or key belongs to."""
    name = Path(path).as_posix()
    for index, (_, key, files) in enumerate(ENTRIES):
        if name == key or name in files:
            return index
    raise ValueError(path)


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Imports of anything but this project's modules, eval()/exec(), sys.path
    changes."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    errors: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            errors += [f'line {node.lineno}: import {a.name} is not authorized'
                       for a in node.names if a.name.split('.')[0] not in OWN]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 \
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
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and ast.unparse(node.func.value) == 'sys.path'
        ):
            errors.append(
                f'line {node.lineno}: {ast.unparse(node.func)}() modifies'
                ' sys.path'
            )
        elif isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = (
                node.targets if isinstance(node, ast.Assign) else [node.target]
            )
            if any(ast.unparse(t).startswith('sys.path') for t in targets):
                errors.append(
                    f'line {node.lineno}: assigning sys.path is forbidden'
                )
    return errors


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Return what the subject requires of the file's structure but is
    missing.
    """
    name = Path(path).as_posix()
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [f'{name}: {exc}']
    errors = [f'{name}: {e}' for e in hint_errors(tree)]
    functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    errors += [
        f'{name} must define {f}()'
        for f in REQUIRED.get(name, ())
        if f not in functions
    ]
    if name in FORMS:
        kind, module = FORMS[name]
        found = any(
            (
                isinstance(n, ast.Import)
                and any(a.name == module for a in n.names)
                if kind == 'import'
                else isinstance(n, ast.ImportFrom)
                and n.level == 0
                and n.module == module
            )
            for n in ast.walk(tree)
        )
        shown = (
            f'import {module}'
            if kind == 'import'
            else f'from {module} import ...'
        )
        if not found:
            errors.append(f'{name} must use "{shown}"')
        if name == 'ft_transmutation_2.py' and any(
            isinstance(n, (ast.Import, ast.ImportFrom))
            and not (
                isinstance(n, ast.Import)
                and [a.name for a in n.names] == ['alchemy']
            )
            for n in ast.walk(tree)
        ):
            errors.append(
                'ft_transmutation_2.py must import the alchemy module only'
            )
    if name == 'alchemy/transmutation/recipes.py':
        imports = [
            n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
        ]
        relative = [
            n for n in imports if isinstance(n, ast.ImportFrom) and n.level
        ]
        absolute = [n for n in imports if isinstance(n, ast.Import)
                    or (isinstance(n, ast.ImportFrom) and not n.level)]
        if not relative or not absolute:
            errors.append(
                'recipes.py needs at least one absolute and one relative'
                ' import'
            )
    if name == 'alchemy/grimoire/dark_spellbook.py':
        source = next((n for n in tree.body if isinstance(n, ast.FunctionDef)
                       and n.name == 'dark_spell_allowed_ingredients'), None)
        listed = (
            {
                n.value
                for n in ast.walk(source)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            }
            if source
            else set()
        )
        if not {'bats', 'frogs', 'arsenic', 'eyeball'} <= listed:
            errors.append(
                'dark_spell_allowed_ingredients must list bats, frogs,'
                ' arsenic, eyeball'
            )
    return errors


def run_tree_tool(module: str, files: list[str],
                  root: str = '.') -> tuple[bool, str]:
    """Run flake8 or mypy on files over the module's tree."""
    return shared_tree_tool(module, files, TREE, root)


def mypy_verdict(ok: bool, diagnostic: str, index: int,
                 root: str = '.') -> tuple[bool, str]:
    """Only ft_alembic_4.py's unreachable create_earth is the expected mypy
    error."""
    if ok:
        return ok, diagnostic
    errors = [
        MYPY_ERROR.match(line)
        for line in diagnostic.splitlines()
        if ': error: ' in line
    ]

    def expected(match: Optional[re.Match[str]]) -> bool:
        """Whether a mypy error is the one the subject expects."""
        if match is None or index != 0:
            return False
        path, line, _, code = match.groups()
        if code != 'attr-defined' or path != 'ft_alembic_4.py':
            return False
        try:
            text = (Path(root) / path).read_text(encoding='utf-8').splitlines()
        except OSError:
            return False
        return 'create_earth' in text[int(line) - 1]
    if errors and all(expected(m) for m in errors):
        return True, ''
    return False, diagnostic


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    files = [f for f in ENTRIES[entry_of(paths[0])][2] if f.endswith('.py')]
    norm_ok = calls_ok = True
    if not skip_norm:
        print_command_execution('flake8 ' + ' '.join(files))
        try:
            norm_ok, diagnostic = run_tree_tool('flake8', files)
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
