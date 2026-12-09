"""Static checks for Garden Guardian: authorized calls, hints, exception
structure."""
import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Optional, Union

from tests.python_tools import (
    call_errors,
    hint_errors,
    read_tree,
    run_prechecks,
    run_tool,
)
from utils.runner import run_capped

__all__ = [
    'run_tool',
    'structure_errors',
    'forbidden_errors',
    'check_prechecks',
    'FILES',
    'exercise_of',
    'mypy_verdict',
]

FILES = ('ft_first_exception', 'ft_raise_exception', 'ft_different_errors',
         'ft_custom_errors', 'ft_finally_block')
# ex3/ex4 also allow super(): creating exception subclasses is the subject, and
# calling the parent constructor is part of it (maintainer, 2026-12-01).
AUTHORIZED = ({'int', 'print'}, {'int', 'print'}, {'print', 'open', 'int'},
              {'print', 'super'}, {'print', 'super'})
# ex4 lists str.capitalize(); no other exercise authorizes a method.
METHODS = ((), (), (), (), ('capitalize',))
FUNCTIONS = (
    ('input_temperature', 'test_temperature'),
    ('input_temperature', 'test_temperature'),
    ('garden_operations', 'test_error_types'),
    (),
    ('water_plant', 'test_watering_system'),
)
MYPY_ERROR = re.compile(r'^[^:]+:(\d+): error: .*\[([a-z-]+)\]$')


def exercise_of(path: Union[str, Path]) -> int:
    """Return the exercise number of a file."""
    return FILES.index(Path(path).stem)


def _functions(tree: ast.Module) -> dict[str, ast.AST]:
    """Return the top-level functions of a module by name."""
    return {node.name: node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _handler_names(handler: ast.ExceptHandler) -> list[str]:
    """Return the exception names an except clause catches."""
    if handler.type is None:
        return []
    types = (
        handler.type.elts
        if isinstance(handler.type, ast.Tuple)
        else [handler.type]
    )
    return [ast.unparse(t) for t in types]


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
    tries = [node for node in ast.walk(tree) if isinstance(node, ast.Try)]
    if not any(node.handlers for node in tries):
        errors.append('every exercise must handle errors with try/except')
    functions = _functions(tree)
    for name in FUNCTIONS[exercise]:
        if name not in functions:
            errors.append(f'the file must define {name}()')
    if exercise == 2 and not any(
        len(t.handlers) > 1
        or any(isinstance(h.type, ast.Tuple) for h in t.handlers)
        for t in tries
    ):
        errors.append('ex2 must catch several error types with one try block')
    operations = functions.get('garden_operations') if exercise == 2 else None
    if operations and any(
        isinstance(n, ast.Raise) for n in ast.walk(operations)
    ):
        # "contains faulty code … a different piece of faulty code will raise":
        # the errors come from the faulty code itself, not from a raise
        # statement.
        errors.append(
            'garden_operations() must raise through faulty code, not a raise '
            'statement'
        )
    if exercise == 3 and not any(
        isinstance(h, ast.ExceptHandler) and 'GardenError' in _handler_names(h)
        for h in ast.walk(tree)
    ):
        errors.append(
            'ex3 must catch GardenError to show it catches every garden error'
        )
    if exercise == 4:
        watering = functions.get('test_watering_system')
        if watering and not any(
            isinstance(n, ast.Try) and n.handlers and n.finalbody
            for n in ast.walk(watering)
        ):
            errors.append('test_watering_system must use try/except/finally')
    errors += hint_errors(tree)
    return errors


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Return the forbidden constructs of a file."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []  # Syntax is diagnosed by the structural/flake8 checks.
    exercise = exercise_of(path)
    return call_errors(
        tree, AUTHORIZED[exercise], METHODS[exercise], allow_exceptions=True
    )


# Imports the submission (not as __main__) in a child process, calls
# garden_operations(3) and prints the line of the submission where the
# TypeError was raised: the deepest traceback frame inside that file.
TYPEERROR_LINE = """import json, runpy, sys, traceback
path = sys.argv[1]
namespace = runpy.run_path(path, run_name="claudenette_ex2")
try:
    namespace["garden_operations"](3)
except TypeError as error:
    lines = [f.lineno for f in traceback.extract_tb(error.__traceback__)
             if f.filename == path]
    print(json.dumps(lines[-1] if lines else None))
else:
    print("null")
"""


def typeerror_line(path: Union[str, Path]) -> Optional[int]:
    """The line garden_operations(3) raises its TypeError on, or None."""
    with tempfile.TemporaryDirectory(
        prefix='claudenette-python-ex2-'
    ) as directory:
        copy = Path(directory) / Path(path).name
        copy.write_bytes(Path(path).read_bytes())
        try:
            done = run_capped(
                [sys.executable, '-I', '-c', TYPEERROR_LINE, str(copy)],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=10,
                stdin=subprocess.DEVNULL,
            )
            value = json.loads(done.stdout.strip().splitlines()[-1])
        except (subprocess.TimeoutExpired, ValueError, IndexError):
            return None
    return value if isinstance(value, int) else None


def mypy_verdict(ok: bool, diagnostic: str,
                 path: Union[str, Path]) -> tuple[bool, str]:
    """ex2 keeps the error mypy reports on the faulty code that raises the
    TypeError ("mypy will display an error for the faulty code that raises the
    TypeError"): errors are accepted only on the statement garden_operations(3)
    really raises from, whatever their mypy code. Any other mypy error stays a
    failure."""
    if ok or exercise_of(path) != 2:
        return ok, diagnostic
    try:
        operations = _functions(read_tree(path)).get('garden_operations')
    except (SyntaxError, UnicodeError, OSError):
        return ok, diagnostic
    raised = typeerror_line(path)
    if operations is None or raised is None:
        return ok, diagnostic
    statement = min(
        (
            n
            for n in ast.walk(operations)
            if isinstance(n, ast.stmt)
            and not isinstance(
                n,
                (
                    ast.If,
                    ast.For,
                    ast.While,
                    ast.With,
                    ast.Try,
                    ast.FunctionDef,
                ),
            )
            and n.lineno <= raised <= (n.end_lineno or n.lineno)
        ),
        key=lambda n: (n.end_lineno or n.lineno) - n.lineno,
        default=None,
    )
    lines = (
        range(statement.lineno, (statement.end_lineno or statement.lineno) + 1)
        if statement
        else range(raised, raised + 1)
    )
    errors = [
        MYPY_ERROR.match(line)
        for line in diagnostic.splitlines()
        if ': error: ' in line
    ]
    unexpected = [
        m for m in errors if m is None or int(m.group(1)) not in lines
    ]
    if errors and not unexpected:
        return True, ''
    return False, diagnostic


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    return run_prechecks(paths, forbidden_errors, skip_norm, skip_fn)
