"""Static checks for The Codex: per-exercise imports, sys.path, structure,
hints."""
import ast
from pathlib import Path
import re
import subprocess
from typing import Callable, Iterable, Optional, Union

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

# (label, key, turn-in files) in subject order; ex2-ex4 grow one tree at the
# root.
ENTRIES = (
    (
        'ex0',
        'ex0',
        (
            'ex0/construct.py',
            'ex0/loading.py',
            'ex0/requirements.txt',
            'ex0/pyproject.toml',
        ),
    ),
    (
        'ex1',
        'ex1',
        (
            'ex1/oracle.py',
            'ex1/requirements.txt',
            'ex1/.env.example',
            'ex1/.gitignore',
        ),
    ),
    (
        'ex2 alembic',
        'ft_alembic_0.py',
        (
            'elements.py',
            'alchemy/__init__.py',
            'alchemy/elements.py',
            'ft_alembic_0.py',
            'ft_alembic_1.py',
        ),
    ),
    (
        'ex3 transmutation',
        'ft_distillation_0.py',
        (
            'alchemy/potions.py',
            'alchemy/transmutation/__init__.py',
            'alchemy/transmutation/recipes.py',
            'ft_distillation_0.py',
            'ft_transmutation_0.py',
        ),
    ),
    (
        'ex4 grimoire',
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
# Exercise 0 and 1 import external libraries; 2 to 4 only the modules created
# here.
EXTERNAL = (
    {'os', 'sys', 'site', 'importlib', 'pandas', 'numpy'},
    {'os', 'sys', 'dotenv'},
)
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
MYPY_ERROR = re.compile(r'^([^:]+):(\d+): error: (.*)\[([a-z-]+)\]$')


def entry_of(path: Union[str, Path]) -> int:
    """Return the index of the entry a file or key belongs to."""
    name = Path(path).as_posix()
    for index, (_, key, files) in enumerate(ENTRIES):
        if name == key or name in files:
            return index
    raise ValueError(path)


def _python(files: Iterable[str]) -> list[str]:
    """Return the Python files among files."""
    return [f for f in files if f.endswith('.py')]


def _top(name: Optional[str]) -> str:
    """Return the top-level package of a module name."""
    return (name or '').split('.')[0]


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Imports outside the exercise's list, eval()/exec(), and sys.path
    changes."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    index = entry_of(path)
    allowed = EXTERNAL[index] if index < 2 else OWN
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            errors += [f'line {node.lineno}: import {a.name} is not authorized'
                       for a in node.names if _top(a.name) not in allowed]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 \
                and _top(node.module) not in allowed:
            errors.append(
                f'line {node.lineno}: from {node.module} import is not'
                ' authorized'
            )
        elif isinstance(node, ast.ImportFrom) and node.level and index < 2:
            errors.append(
                f'line {node.lineno}: relative imports are not authorized here'
            )
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in ('eval', 'exec'):
            errors.append(
                f'line {node.lineno}: {node.func.id}() is not authorized'
            )
        # "It is forbidden to modify sys.path anywhere in this project."
        elif isinstance(node, ast.Call) and isinstance(
            node.func, ast.Attribute
        ):
            target = ast.unparse(node.func.value)
            if (
                target == 'sys.path'
                or ast.unparse(node.func) == 'site.addsitedir'
            ):
                errors.append(
                    f'line {node.lineno}: {ast.unparse(node.func)}() modifies '
                    'sys.path'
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


def _functions(tree: ast.Module) -> dict[str, ast.AST]:
    """Return the top-level functions of a module by name."""
    return {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def _module_imports(
    tree: ast.Module,
) -> list[Union[ast.Import, ast.ImportFrom]]:
    """Return the import statements at module level."""
    return [
        n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
    ]


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Structure of one turn-in file, by its role in the subject."""
    name = Path(path).as_posix()
    if not name.endswith('.py'):
        return []
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [f'{name}: {exc}']
    errors = [f'{name}: {e}' for e in hint_errors(tree)]
    functions = _functions(tree)
    for function in REQUIRED.get(name, ()):
        if function not in functions:
            errors.append(f'{name} must define {function}()')
    imports = _module_imports(tree)

    def has(predicate: Callable[[ast.AST], bool]) -> bool:
        """Whether some import of the tree satisfies predicate."""
        return any(predicate(n) for n in ast.walk(tree)
                   if isinstance(n, (ast.Import, ast.ImportFrom)))
    if name == 'ft_alembic_0.py' and not has(
        lambda n: isinstance(n, ast.Import)
        and any(a.name == 'elements' for a in n.names)
    ):
        errors.append('ft_alembic_0.py must use "import elements"')
    if name == 'ft_alembic_1.py' and not has(
        lambda n: isinstance(n, ast.Import)
        and any(a.name == 'alchemy' for a in n.names)
    ):
        errors.append('ft_alembic_1.py must use "import alchemy"')
    if name == 'ft_distillation_0.py' and not has(
        lambda n: isinstance(n, ast.ImportFrom)
        and n.module == 'alchemy.potions'
    ):
        errors.append(
            'ft_distillation_0.py must use "from alchemy.potions import ..."'
        )
    if name == 'ft_transmutation_0.py' and not has(
        lambda n: isinstance(n, ast.Import)
        and any(a.name == 'alchemy.transmutation.recipes' for a in n.names)
    ):
        errors.append(
            'ft_transmutation_0.py must use "import'
            ' alchemy.transmutation.recipes"'
        )
    if name == 'alchemy/transmutation/recipes.py':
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
    if name in (
        'alchemy/grimoire/dark_spellbook.py',
        'alchemy/grimoire/dark_validator.py',
    ):
        other = (
            'dark_validator'
            if name.endswith('dark_spellbook.py')
            else 'dark_spellbook'
        )
        naive = any(
            isinstance(n, ast.ImportFrom) and (n.module or '').endswith(other)
            for n in imports
        )
        if not naive:
            errors.append(
                f'{name} must import {other} naively at the top of the file'
            )
    if name == 'alchemy/grimoire/dark_spellbook.py':
        wanted = {'bats', 'frogs', 'arsenic', 'eyeball'}
        source = functions.get('dark_spell_allowed_ingredients')
        found = (
            {
                n.value
                for n in ast.walk(source)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            }
            if source
            else set()
        )
        if not wanted <= found:
            errors.append(
                'dark_spell_allowed_ingredients must list bats, frogs,'
                ' arsenic, eyeball'
            )
    return errors


def run_tree_tool(module: str, files: list[str],
                  root: Union[str, Path] = '.') -> tuple[bool, str]:
    """Run flake8 or mypy on files inside a copy of the whole turn-in tree."""
    return shared_tree_tool(module, files, TREE, root)


def mypy_verdict(ok: bool, diagnostic: str, index: int,
                 root: Union[str, Path] = '.') -> tuple[bool, str]:
    """Errors the subject expects: pandas/numpy not installed here (ex0) and
    the unreachable create_earth (ex2). Every other mypy error stays a
    failure."""
    if ok:
        return ok, diagnostic
    errors = [
        MYPY_ERROR.match(line)
        for line in diagnostic.splitlines()
        if ': error: ' in line
    ]

    def expected(match: Optional[re.Match[str]]) -> bool:
        """Whether a mypy error is one the subject expects."""
        if match is None:
            return False
        path, line, message, code = match.groups()
        if index == 0 and code in ('import-not-found', 'import-untyped'):
            return bool(re.search(r'"(pandas|numpy)(\.[\w.]+)?"', message))
        if index == 2 and code == 'attr-defined' and path == 'ft_alembic_1.py':
            try:
                text = (
                    (Path(root) / path)
                    .read_text(encoding='utf-8')
                    .splitlines()
                )
            except OSError:
                return False
            return 'create_earth' in text[int(line) - 1]
        return False
    if errors and all(expected(m) for m in errors):
        return True, ''
    return False, diagnostic


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    index = entry_of(paths[0])
    files = _python(ENTRIES[index][2])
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
