"""Static checks for The Matrix: per-exercise imports, structure, hints, mypy."""
import ast
from pathlib import Path
import re
import subprocess

from tests.python_tools import hint_errors, read_tree
from tests.python_tree import run_tree_tool as shared_tree_tool
from utils.ui import print_check_result, print_command_execution

__all__ = ['ENTRIES', 'TREE', 'check_prechecks', 'forbidden_errors', 'structure_errors',
           'run_tree_tool', 'mypy_verdict', 'flake8_verdict', 'entry_of', 'root_errors']

# (label, key, turn-in files) in subject order.
ENTRIES = (
    ('ex0 construct', 'ex0', ('ex0/construct.py',)),
    ('ex1 loading', 'ex1', ('ex1/loading.py', 'ex1/requirements.txt', 'ex1/pyproject.toml')),
    ('ex2 oracle', 'ex2', ('ex2/oracle.py', 'ex2/requirements.txt', 'ex2/.env.example',
                           'ex2/.gitignore')),
)
TREE = tuple(path for _, _, files in ENTRIES for path in files)
# "Authorized:" of each exercise. All built-in functions are authorized in this
# module, so eval/exec are not forbidden, and nothing forbids changing sys.path.
AUTHORIZED = ({'sys', 'os', 'site'},
              {'pandas', 'requests', 'matplotlib', 'numpy', 'sys', 'importlib'},
              {'os', 'sys', 'dotenv'})
LIBRARIES = r'(numpy|pandas|matplotlib|requests)'
MYPY_ERROR = re.compile(r'^([^:]+):(\d+): error: (.*)\[([a-z-]+)\]$')


def entry_of(path):
    name = Path(path).as_posix()
    for index, (_, key, files) in enumerate(ENTRIES):
        if name == key or name in files:
            return index
    raise ValueError(path)


def _top(name):
    return (name or '').split('.')[0]


def forbidden_errors(path):
    """Imports outside the exercise's authorized list."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    allowed = AUTHORIZED[entry_of(path)]
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            errors += [f'line {node.lineno}: import {a.name} is not authorized'
                       for a in node.names if _top(a.name) not in allowed]
        elif isinstance(node, ast.ImportFrom) and node.level:
            errors.append(f'line {node.lineno}: relative imports are not authorized here')
        elif isinstance(node, ast.ImportFrom) and _top(node.module) not in allowed:
            errors.append(f'line {node.lineno}: from {node.module} import is not authorized')
    return errors


def structure_errors(path):
    """Type hints on every function of a turn-in Python file."""
    name = Path(path).as_posix()
    if not name.endswith('.py'):
        return []
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [f'{name}: {exc}']
    return [f'{name}: {e}' for e in hint_errors(tree)]


def root_errors(root='.'):
    """The repository root holds the three exercise directories only: each entry's
    extra-file check covers its own directory, and "do not submit your virtual
    environment in your repository" covers the root too."""
    allowed = {'.git'} | {key for _, key, _ in ENTRIES}
    try:
        names = sorted(p.name for p in Path(root).iterdir())
    except OSError as exc:
        return [str(exc)]
    return [f'unexpected file or directory at the repository root: {name}'
            for name in names if name not in allowed]


def run_tree_tool(module, files, root='.'):
    """Run flake8 or mypy on files inside a copy of the turn-in tree."""
    return shared_tree_tool(module, files, TREE, root)


def mypy_verdict(ok, diagnostic, index, root='.'):
    """ex1 may report its third-party libraries as not found or untyped ("flake8 and
    mypy errors are allowed for this exercise, only for import errors"); mypy never
    sees those libraries. Every other error stays a failure."""
    if ok:
        return ok, diagnostic
    errors = [MYPY_ERROR.match(line) for line in diagnostic.splitlines() if ': error: ' in line]

    def expected(match):
        if match is None or index != 1:
            return False
        _, _, message, code = match.groups()
        return code in ('import-not-found', 'import-untyped') and bool(
            re.search(rf'"{LIBRARIES}(\.[\w.]+)?"', message))
    if errors and all(expected(m) for m in errors):
        return True, ''
    return False, diagnostic


FLAKE8_LINE = re.compile(r'^(.+?):(\d+):\d+: (\w+) (.*)$')
LIBRARY_IMPORT = re.compile(rf'^(?:import|from)\s+{LIBRARIES}\b')


def flake8_verdict(ok, diagnostic, index, root='.'):
    """ex1 may keep flake8's import errors ("flake8 and mypy errors are allowed for this
    exercise, only for import errors"). flake8 never reports a missing library, so the
    sentence can only mean its import codes: F401 (unused import, as in a try/except
    availability check) and E402 (import after code, as after matplotlib.use()), and
    only on an import of the exercise's libraries. Every other error stays a failure."""
    if ok:
        return True, diagnostic
    lines = [line for line in diagnostic.splitlines() if line.strip()]

    def expected(line):
        match = FLAKE8_LINE.match(line)
        if match is None or index != 1:
            return False
        path, number, code, message = match.groups()
        if code == 'F401':
            return bool(re.match(rf"'{LIBRARIES}(\.[\w.]+)?( as \w+)?'", message))
        if code == 'E402':
            try:
                source = (Path(root) / path).read_text(encoding='utf-8').splitlines()
                return bool(LIBRARY_IMPORT.match(source[int(number) - 1].strip()))
            except (OSError, IndexError, UnicodeDecodeError):
                return False
        return False
    if lines and all(expected(line) for line in lines):
        return True, diagnostic
    return False, diagnostic


def check_prechecks(paths, skip_norm=False, skip_fn=False):
    index = entry_of(paths[0])
    files = [f for f in ENTRIES[index][2] if f.endswith('.py')]
    norm_ok = calls_ok = True
    if not skip_norm:
        print_command_execution('flake8 ' + ' '.join(files))
        try:
            norm_ok, diagnostic = flake8_verdict(*run_tree_tool('flake8', files), index)
        except subprocess.TimeoutExpired:
            norm_ok, diagnostic = False, 'flake8 timed out'
        if norm_ok and diagnostic:
            diagnostic += '\nAccepted: import errors are allowed in ex1 by the subject.'
        print_check_result(diagnostic if diagnostic else 'flake8: OK!', not diagnostic)
        print()
    if not skip_fn:
        print_command_execution('checking Python authorized imports')
        for path in files:
            errors = forbidden_errors(path)
            calls_ok = calls_ok and not errors
            print_check_result('\n'.join(f'{path}: {e}' for e in errors) if errors
                          else f'{path}: OK!', not errors)
        print()
    return norm_ok, calls_ok
