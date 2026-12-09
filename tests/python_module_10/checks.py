"""Static checks for Functional Programming: imports, globals, structure,
lambdas."""
import ast
from pathlib import Path
import sys
from typing import Any, Iterator, Optional, Union

from tests.python_tools import hint_errors, read_tree, run_prechecks
from tests.python_tree import run_tree_tool as shared_tree_tool

__all__ = [
    'ENTRIES',
    'TREE',
    'check_prechecks',
    'forbidden_errors',
    'structure_errors',
    'global_errors',
    'root_errors',
    'run_tree_tool',
    'entry_of',
]

# (label, key, turn-in files) in subject order.
ENTRIES = (
    ('ex0 lambda sanctum', 'ex0', ('ex0/lambda_spells.py',)),
    ('ex1 higher realm', 'ex1', ('ex1/higher_magic.py',)),
    ('ex2 memory depths', 'ex2', ('ex2/scope_mysteries.py',)),
    ('ex3 ancient library', 'ex3', ('ex3/functools_artifacts.py',)),
    ('ex4 master tower', 'ex4', ('ex4/decorator_mastery.py',)),
)
TREE = tuple(f for _, _, files in ENTRIES for f in files)
FUNCTIONS = (
    ('artifact_sorter', 'power_filter', 'spell_transformer', 'mage_stats'),
    (
        'spell_combiner',
        'power_amplifier',
        'conditional_caster',
        'spell_sequence',
    ),
    (
        'mage_counter',
        'spell_accumulator',
        'enchantment_factory',
        'memory_vault',
    ),
    (
        'spell_reducer',
        'partial_enchanter',
        'memoized_fibonacci',
        'spell_dispatcher',
    ),
    ('spell_timer', 'power_validator', 'retry_spell'),
)
# ex0: "Use sorted() with a lambda", "Use filter() with a lambda", "Use map()
# with a lambda", "Use lambdas with max(), min()".
LAMBDA_CALLS = {'artifact_sorter': ('sorted',), 'power_filter': ('filter',),
                'spell_transformer': ('map',), 'mage_stats': ('max', 'min')}
STANDARD = set(sys.stdlib_module_names)
FORBIDDEN_CALLS = {
    'eval': 'eval() is forbidden',
    'exec': 'exec() is forbidden',
    'open': 'open() is file I/O, which this subject forbids',
}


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
    """Imports and calls the subject does not authorize in this exercise."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    index = entry_of(path)
    errors = []

    def module_ok(name: Optional[str], line: int) -> None:
        """Record an import the exercise is not authorized to make."""
        top = _top(name)
        if top == 'functools' and index not in (3, 4):
            errors.append(
                f'line {line}: functools is authorized only in ex3 and ex4'
            )
        elif top == 'operator' and index != 3:
            errors.append(f'line {line}: operator is authorized only in ex3')
        elif top not in STANDARD:
            errors.append(f'line {line}: {name} is not the standard library')
    callable_hint = (
        'Callable comes from collections.abc, not typing '
        '("When using Callable as a type hint, use collections.abc")'
    )
    functools_modules = set()
    typing_modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                module_ok(alias.name, node.lineno)
                if alias.name == 'functools':
                    functools_modules.add(alias.asname or 'functools')
                if alias.name == 'typing':
                    typing_modules.add(alias.asname or 'typing')
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                errors.append(
                    f'line {node.lineno}: relative imports are not authorized'
                )
                continue
            module_ok(node.module, node.lineno)
            names = {a.name for a in node.names}
            if node.module == 'functools' and index == 4 and names - {'wraps'}:
                errors.append(
                    f'line {node.lineno}: only functools.wraps is authorized'
                    f' in ex4, not {", ".join(sorted(names - {"wraps"}))}'
                )
            if node.module == 'typing' and 'Callable' in names:
                errors.append(f'line {node.lineno}: {callable_hint}')
        elif isinstance(node, ast.Attribute) and isinstance(
            node.value, ast.Name
        ):
            if (
                node.value.id in functools_modules
                and index == 4
                and node.attr != 'wraps'
            ):
                errors.append(
                    f'line {node.lineno}: only functools.wraps is authorized'
                    f' in ex4, not functools.{node.attr}'
                )
            if node.value.id in typing_modules and node.attr == 'Callable':
                errors.append(f'line {node.lineno}: {callable_hint}')
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in FORBIDDEN_CALLS:
            errors.append(
                f'line {node.lineno}: {FORBIDDEN_CALLS[node.func.id]}'
            )
    return errors


def _targets(node: ast.AST) -> list[str]:
    """Names bound by an assignment target."""
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [n for e in node.elts for n in _targets(e)]
    if isinstance(node, ast.Starred):
        return _targets(node.value)
    return []


def _module_level(statements: list[ast.stmt]) -> Iterator[ast.stmt]:
    """Module statements, entering if/for/while/with/try blocks but not
    def/class."""
    for node in statements:
        yield node
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            continue
        for field in ('body', 'orelse', 'finalbody'):
            yield from _module_level(getattr(node, field, []) or [])
        for handler in getattr(node, 'handlers', []) or []:
            yield from _module_level(handler.body)
        for case in getattr(node, 'cases', []) or []:
            yield from _module_level(case.body)


def global_errors(tree: ast.Module) -> list[str]:
    """Maintainer decision (2026-11-30, option A): every module-level variable
    is a global variable, UPPER_CASE constants and __main__-block data
    included."""
    names: list[str] = []
    node: Any
    for node in _module_level(tree.body):
        if isinstance(node, ast.Assign):
            names += [n for t in node.targets for n in _targets(t)]
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            names += _targets(node.target)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            names += _targets(node.target)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            names += [n for item in node.items if item.optional_vars
                      for n in _targets(item.optional_vars)]
        elif isinstance(node, ast.Try) or type(node).__name__ == 'TryStar':
            names += [h.name for h in node.handlers if h.name]
        elif type(node).__name__ == 'Match':
            names += [
                n
                for case in node.cases
                for w in ast.walk(case.pattern)
                for n in (getattr(w, 'name', None), getattr(w, 'rest', None))
                if n
            ]
        if not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            parts = [
                getattr(node, field, None)
                for field in ('test', 'iter', 'value', 'subject')
            ]
            parts += [
                item.context_expr for item in getattr(node, 'items', []) or []
            ]
            parts += [case.guard for case in getattr(node, 'cases', []) or []]
            for part in parts:
                if isinstance(part, ast.AST):
                    names += [w.target.id for w in ast.walk(part)
                              if isinstance(w, ast.NamedExpr)]
    errors = [
        f'global variable {name} (global variables are forbidden; keep data'
        ' inside a function)'
        for name in dict.fromkeys(names)
    ]
    if any(isinstance(node, ast.Global) for node in ast.walk(tree)):
        errors.append('a global statement (global variables are forbidden; '
                      'a closure uses nonlocal)')
    return errors


def _calls_with_lambda(function: ast.AST, builtin: str) -> bool:
    """Whether a function calls a builtin with a lambda."""
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == builtin:
            arguments = list(node.args) + [k.value for k in node.keywords]
            # max(map(lambda ...)) also uses a lambda with max().
            if any(
                isinstance(w, ast.Lambda)
                for a in arguments
                for w in ast.walk(a)
            ):
                return True
    return False


def _module_uses(tree: ast.AST, function: ast.AST, module: str,
                 name: Optional[str] = None) -> bool:
    """function refers to module (or to module.name when name is given),
    through `import module [as m]` or `from module import x [as y]`."""
    modules, objects = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {
                a.asname or a.name for a in node.names if a.name == module
            }
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module == module
            and not node.level
        ):
            objects |= {a.asname or a.name for a in node.names
                        if name is None or a.name == name}
    for node in ast.walk(function):
        if isinstance(node, ast.Name) and node.id in objects:
            return True
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in modules
            and (name is None or node.attr == name)
        ):
            return True
    return False


def _decorator_name(decorator: ast.AST) -> str:
    """Return the name of a decorator."""
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return ''


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Type hints, the subject's functions, no globals, ex0 lambdas, ex4 guild.
    The demonstration may live in any function: the subject names none."""
    name = Path(path).as_posix()
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [f'{name}: {exc}']
    index = entry_of(path)
    errors = list(hint_errors(tree))
    top = {node.name: node for node in tree.body
           if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    for function in FUNCTIONS[index]:
        if not isinstance(top.get(function), ast.FunctionDef):
            errors.append(f'function {function} is required')
    errors += global_errors(tree)
    if index == 0:
        for function, builtins in LAMBDA_CALLS.items():
            node = top.get(function)
            if not isinstance(node, ast.FunctionDef):
                continue
            for builtin in builtins:
                if not _calls_with_lambda(node, builtin):
                    errors.append(
                        f'{function} must call {builtin} with a lambda'
                    )
            if any(
                isinstance(
                    inner,
                    (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
                )
                for inner in ast.walk(node)
                if inner is not node
            ):
                errors.append(
                    f'{function} defines a nested function: use lambda '
                    'expressions for these transformations'
                )
    reducer = top.get('spell_reducer')
    if index == 3 and isinstance(reducer, ast.FunctionDef):
        # "Use functools.reduce" and "Use operator module functions".
        if not _module_uses(tree, reducer, 'functools', 'reduce'):
            errors.append('spell_reducer must use functools.reduce')
        if not _module_uses(tree, reducer, 'operator'):
            errors.append('spell_reducer must use operator module functions')
    if index == 4:
        guild = top.get('MageGuild')
        if not isinstance(guild, ast.ClassDef):
            errors.append('class MageGuild is required')
        else:
            members = {
                n.name: n for n in guild.body if isinstance(n, ast.FunctionDef)
            }
            for method in ('validate_mage_name', 'cast_spell'):
                if method not in members:
                    errors.append(f'MageGuild.{method} is required')
            cast = members.get('cast_spell')
            if cast is not None and not any(
                _decorator_name(d) == 'power_validator'
                for d in cast.decorator_list
            ):
                errors.append(
                    'cast_spell must be decorated with power_validator '
                    '(min_power=10)'
                )
    return [f'{name}: {e}' for e in errors]


def root_errors(root: Union[str, Path] = '.') -> list[str]:
    """The repository holds the five exercise directories only."""
    allowed = {'.git'} | {key for _, key, _ in ENTRIES}
    try:
        names = sorted(p.name for p in Path(root).iterdir())
    except OSError as exc:
        return [str(exc)]
    return [f'unexpected file or directory at the repository root: {name}'
            for name in names if name not in allowed]


def run_tree_tool(module: str, files: list[str],
                  root: Union[str, Path] = '.') -> tuple[bool, str]:
    """Run flake8 or mypy on files over the module's tree."""
    return shared_tree_tool(module, files, TREE, root)


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    # The mapping key is the exercise directory; the checks run on its file.
    files = list(ENTRIES[entry_of(paths[0])][2])
    return run_prechecks(files, forbidden_errors, skip_norm, skip_fn)
