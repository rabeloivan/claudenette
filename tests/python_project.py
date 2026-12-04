"""Shared pieces of the Python projects of the common core (fly-in, A-Maze-ing).

Their subjects share the same "Common Instructions": flake8, mypy with the same
lint flags, docstrings, and a Makefile with install, run, debug, clean and lint.
"""
import ast
from pathlib import Path
import re
import shutil
import signal
import subprocess

from tests.python_tools import read_tree

# Caches, virtual environments and build output are not turn-in files (EXTRA FILES).
IGNORED = {'__pycache__', '.mypy_cache', '.pytest_cache', '.ruff_cache', '.venv', 'venv',
           'env', '.tox', '.eggs', 'build', 'dist'}
MYPY_FLAGS = ['--warn-return-any', '--warn-unused-ignores', '--ignore-missing-imports',
              '--disallow-untyped-defs', '--check-untyped-defs']
RULES = ('install', 'run', 'debug', 'clean', 'lint')


def ignored_part(part):
    return part in IGNORED or part == '.git' or part.endswith('.egg-info')


# Signals that end a program by crashing. A direct child killed by one has a negative exit
# code; behind a shell or launcher (uv run, xvfb-run) the same death arrives as 128 + N.
CRASH_SIGNALS = (signal.SIGSEGV, signal.SIGABRT, signal.SIGBUS, signal.SIGILL,
                 signal.SIGFPE, signal.SIGKILL)


def crash_signal(code):
    """The signal's name when an exit code means the program was killed, else ''."""
    if code is None:
        return ''
    if code < 0:
        number = -code
    elif code - 128 in [int(s) for s in CRASH_SIGNALS]:
        number = code - 128
    else:
        return ''
    try:
        return signal.Signals(number).name
    except ValueError:
        return f'signal {number}'


def python_files(root):
    root = Path(root)
    return [path.relative_to(root) for path in sorted(root.rglob('*.py'))
            if not any(ignored_part(part) for part in path.relative_to(root).parts)]


def tree_paths(root='.'):
    """Every path of the submission except caches, virtual environments and .pyc files."""
    paths = []
    for path in sorted(Path(root).rglob('*')):
        if any(ignored_part(part) for part in path.parts) or path.suffix == '.pyc':
            continue
        paths.append(path.as_posix())
    return paths


def copy_tree(root, destination):
    shutil.copytree(root, destination,
                    ignore=lambda directory, names: [n for n in names if ignored_part(n)])
    return destination


def docstring_errors(root):
    """PEP 257: a docstring on every function and class."""
    errors = []
    for relative in python_files(root):
        try:
            tree = read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError) as exc:
            errors.append(f'{relative}: {exc}')
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                    and ast.get_docstring(node) is None:
                kind = 'class' if isinstance(node, ast.ClassDef) else 'function'
                errors.append(f'{relative}:{node.lineno}: {kind} {node.name} has no docstring')
    return errors


def makefile_errors(root):
    errors = []
    if not (Path(root) / 'Makefile').is_file():
        return ['no Makefile at the repository root']
    for rule in RULES:
        result = subprocess.run(['make', '-n', rule], cwd=root, capture_output=True, text=True,
                                timeout=30)
        if result.returncode != 0:
            errors.append(f'rule {rule}: {(result.stderr or result.stdout).strip()[:200]}')
        elif rule == 'lint':
            commands = result.stdout
            if not re.search(r'\bflake8\b', commands):
                errors.append('rule lint does not run flake8')
            mypy_lines = [line for line in commands.splitlines() if re.search(r'\bmypy\b', line)]
            if not mypy_lines:
                errors.append('rule lint does not run mypy')
            elif not any(all(flag in line for flag in MYPY_FLAGS) for line in mypy_lines):
                missing = [flag for flag in MYPY_FLAGS if flag not in ' '.join(mypy_lines)]
                errors.append('rule lint runs mypy without ' + ', '.join(missing))
    return errors


def readme_notes():
    notes = []
    if not Path('.gitignore').is_file():
        notes.append('.gitignore is missing; the subject asks for one to exclude Python '
                     'artifacts.')
    # The README rules are the common "Readme Requirements" chapter: one check for all.
    from tests.libft import get_advisories as readme_advisories
    return notes + readme_advisories()
