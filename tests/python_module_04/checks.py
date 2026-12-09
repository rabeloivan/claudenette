"""Static checks for Data Archivist: imports, file methods, the with statement,
hints."""
import ast
from pathlib import Path
from typing import Union

from tests.python_tools import (
    hint_errors,
    module_call_errors,
    read_tree,
    run_prechecks,
    run_tool,
)

__all__ = [
    'run_tool',
    'structure_errors',
    'forbidden_errors',
    'check_prechecks',
    'FILES',
    'exercise_of',
    'RUNS',
]

FILES = ('ft_ancient_text', 'ft_archive_creation', 'ft_stream_management',
         'ft_vault_security')
# "str, int, float, list, dict, set, tuple" with all their methods and
# constructors.
TYPES = (str, int, float, list, dict, set, tuple)
ALWAYS = {kind.__name__ for kind in TYPES}
TYPE_METHODS = {
    name for kind in TYPES for name in dir(kind) if not name.startswith('_')
}
BUILTINS = ({'len', 'open', 'print'}, {'len', 'open', 'print', 'input'},
            {'len', 'open', 'print'}, {'open', 'print'})
MODULES: tuple[dict[str, set[str]], ...] = (
    {'sys': {'argv'}, 'typing': {'IO'}}, {'sys': {'argv'}, 'typing': {'IO'}},
    {'sys': {'argv', 'stdin', 'stdout', 'stderr'}, 'typing': {'IO'}}, {},
)
# The io.*() methods each exercise lists for file objects and streams.
FILE_METHODS = (
    {'read', 'close'},
    {'read', 'write', 'close'},
    {'read', 'readline', 'write', 'flush', 'close'},
    {'read', 'write'},
)
# The plain run is the subject's example command: ex0-ex2 read
# ancient_fragment.txt (ex1/ex2 then get an empty file name: "Not saving
# data"); ex3 takes no argument. Running ex0-ex2 without an argument would make
# a usage message on stderr fail.
FRAGMENT = ('[FRAGMENT 001] Digital preservation protocols established 2087\n'
            '[FRAGMENT 002] Knowledge must survive the entropy wars\n'
            '[FRAGMENT 003] Every byte saved is a victory against oblivion\n')
_READ = (['ancient_fragment.txt'], '\n', {'ancient_fragment.txt': FRAGMENT})
RUNS: tuple[tuple, ...] = (_READ, _READ, _READ, ([], ''))


def exercise_of(path: Union[str, Path]) -> int:
    """Return the exercise number of a file."""
    return FILES.index(Path(path).stem)


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Return the forbidden constructs of a file."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []  # Syntax is diagnosed by the structural/flake8 checks.
    exercise = exercise_of(path)
    errors = module_call_errors(
        tree,
        BUILTINS[exercise] | ALWAYS,
        MODULES[exercise],
        TYPE_METHODS | FILE_METHODS[exercise],
    )
    if exercise < 3:
        # "The use of the with statement will be introduced in exercise 3.
        # You must not use it before then."
        errors += [
            f'line {node.lineno}: the with statement is not authorized'
            ' before ex3'
            for node in ast.walk(tree)
            if isinstance(node, (ast.With, ast.AsyncWith))
        ]
    return errors


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Return what the subject requires of the file's structure but is
    missing.
    """
    exercise = exercise_of(path)
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [str(exc)]
    errors = []
    if exercise == 3:
        archive = next((n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == 'secure_archive'), None)
        if archive is None:
            errors.append('the file must define secure_archive()')
        else:
            args = archive.args
            positional = args.posonlyargs + args.args
            # The two optional parameters may be positional or keyword-only:
            # "optional" does not fix their kind (maintainer, 2026-12-01).
            defaults = len(args.defaults) + sum(
                d is not None for d in args.kw_defaults
            )
            if not positional or len(positional) + len(args.kwonlyargs) != 3 \
                    or defaults != 2 or args.vararg or args.kwarg:
                errors.append(
                    'secure_archive takes a mandatory file name and two'
                    ' optional parameters (action, content)'
                )
            managed = {id(item.context_expr) for n in ast.walk(archive)
                       if isinstance(n, ast.With) for item in n.items}
            opens = [n for n in ast.walk(archive) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id == 'open']
            if not opens or any(id(n) not in managed for n in opens):
                errors.append(
                    'secure_archive must open every file in a with statement'
                )
    errors += hint_errors(tree)
    return errors


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    return run_prechecks(paths, forbidden_errors, skip_norm, skip_fn)
