"""Scratch Makefile builds and checks against the archive actually
submitted."""
from pathlib import Path
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from typing import Callable

from tests.libft.build_utils import (
    archive_defines,
    archive_is_ar,
    makefile_wildcards,
    mentions_libtool,
    run_make,
)
from utils.functions import COMPILER_ARTIFACTS, SYMBOL_ALIASES
from utils.runner import TestUnavailable
from utils.ui import CasePresentation
from utils.runner import run_capped


NAME = 'libftprintf.a'
VA_TRACKER = Path(__file__).resolve().parent / 'va_tracker.h'


def find_header(root: Path) -> Path:
    """Return the path of ft_printf.h in the project."""
    headers = [
        path for path in root.rglob('ft_printf.h') if '.git' not in path.parts
    ]
    return (
        min(headers, key=lambda path: (len(path.parts), str(path)))
        if headers
        else root / 'ft_printf.h'
    )


def copy_project(root: Path, destination: Path) -> Path:
    """Copy a project, without .git, to destination."""
    shutil.copytree(
        root,
        destination,
        ignore=shutil.ignore_patterns('.git', '*.o', '*.a', '__pycache__'),
    )
    return destination


def has_bonus_rule(root: Path) -> bool:
    """Whether the Makefile has a bonus rule."""
    if not (root / 'Makefile').is_file() or not shutil.which('make'):
        return False
    # Let make expand target variables and conditionals. Even query mode can
    # evaluate shell expressions/remake includes, so discovery uses a copy too.
    with tempfile.TemporaryDirectory(
        prefix='claudenette-printf-targets-'
    ) as directory:
        project = copy_project(root, Path(directory) / 'project')
        try:
            result = subprocess.run(['make', '-qp', 'bonus'], cwd=project,
                                    capture_output=True, text=True, timeout=10,
                                    env={**os.environ, 'LC_ALL': 'C'})
        except subprocess.TimeoutExpired:
            return False
    # Recursive make prints child databases first. Only the final root database
    # decides whether this project offers a bonus, including MAKECMDGOALS
    # rules.
    database = result.stdout.rsplit('# Make data base,', 1)[-1]
    lines = database.split('\n# Files\n', 1)[-1].splitlines()
    return any(re.match(r'^bonus\s*:(?!=)', line)
               and (index == 0 or lines[index - 1] != '# Not a target:')
               for index, line in enumerate(lines))


def check_makefile(project: Path, check: Callable[..., bool]) -> Path:
    """Check the Makefile builds libftprintf.a; return the archive's path."""
    archive = project / NAME
    dry, dry_code = run_make(str(project), ['-n'])
    output, code = run_make(str(project))
    check(
        code == 0,
        'bare make completes successfully',
        output[-1200:],
        presentation=CasePresentation(
            'Default target', 'build succeeded', actual=output[-1200:]
        ),
    )
    check(
        archive.exists(),
        'make creates libftprintf.a at the repository root',
        presentation=CasePresentation(
            'Library output',
            'libftprintf.a created',
            expected='libftprintf.a at the repository root',
            actual='archive missing',
        ),
    )
    check(
        dry_code == 0 and {'-Wall', '-Wextra', '-Werror'} <= set(dry.split()),
        'compile commands use -Wall, -Wextra and -Werror',
        dry[-1200:],
        presentation=CasePresentation(
            'Compilation flags',
            '-Wall -Wextra -Werror',
            expected='-Wall -Wextra -Werror',
            actual=dry[-1200:],
        ),
    )
    wildcards = [
        f'{path.relative_to(project)} {line}'
        for path in sorted(project.rglob('Makefile'))
        if '.git' not in path.parts
        for line in makefile_wildcards(str(path))
    ]
    check(
        not wildcards,
        'the Makefile lists sources without wildcards',
        '; '.join(wildcards),
        presentation=CasePresentation(
            'Source list',
            'no wildcard',
            expected='sources listed by name',
            actual='; '.join(wildcards),
        ),
    )
    check(
        all(
            not mentions_libtool(str(path))
            for path in project.rglob('Makefile')
        ),
        'Makefile follows the subject restriction on libtool',
        presentation=CasePresentation(
            'Archive tool', 'libtool absent', actual='libtool invoked'
        ),
    )
    check(
        archive_is_ar(str(archive)),
        'libftprintf.a is a readable ar archive',
        presentation=CasePresentation(
            'Archive format', 'readable ar archive', actual='invalid archive'
        ),
    )
    check(
        'ft_printf' in archive_defines(str(archive)),
        'the archive defines ft_printf',
        presentation=CasePresentation(
            'Archive symbols', 'ft_printf defined', actual='ft_printf missing'
        ),
    )
    before = archive.stat().st_mtime_ns if archive.exists() else None
    output, code = run_make(str(project))
    after = archive.stat().st_mtime_ns if archive.exists() else None
    check(
        code == 0 and before == after and before is not None,
        'a second make succeeds without rebuilding the archive',
        output[-1200:],
        presentation=CasePresentation(
            'Repeated make', 'no unnecessary relinking', actual=output[-1200:]
        ),
    )
    output, code = run_make(str(project), ['clean'])
    check(
        code == 0 and not list(project.rglob('*.o')),
        'make clean removes object files, including nested objects',
        output[-1200:],
        presentation=CasePresentation(
            'clean — object files',
            'removed, including subdirectories',
            actual=output[-1200:] or 'clean failed or object files remain',
        ),
    )
    check(
        archive.exists(),
        'make clean preserves libftprintf.a',
        presentation=CasePresentation(
            'clean — library', 'preserved', actual='libftprintf.a missing'
        ),
    )
    output, code = run_make(str(project), ['fclean'])
    check(
        code == 0 and not archive.exists(),
        'make fclean removes libftprintf.a',
        output[-1200:],
        presentation=CasePresentation(
            'fclean',
            'library removed',
            actual=output[-1200:] or 'fclean failed or archive remains',
        ),
    )
    output, code = run_make(str(project), ['re'])
    check(
        code == 0 and archive_is_ar(str(archive)),
        'make re rebuilds libftprintf.a',
        output[-1200:],
        presentation=CasePresentation(
            're', 'library rebuilt', actual=output[-1200:] or 'invalid archive'
        ),
    )
    for target in ('all', NAME):
        run_make(str(project), ['fclean'])
        output, code = run_make(str(project), [target])
        check(
            code == 0 and archive_is_ar(str(archive)),
            f'make {target} builds the archive',
            output[-1200:],
            presentation=CasePresentation(
                'all' if target == 'all' else 'Library target',
                'libftprintf.a created',
                actual=output[-1200:] or 'invalid archive',
            ),
        )
    # Reuse these generic archive helpers, without Libft's 43-function or c99
    # rules.
    return archive


def check_archive_symbols(archive: Path) -> tuple[bool, str]:
    """Check the archive defines ft_printf; return the result and nm's
    output.
    """
    result = subprocess.run(
        ['nm', '-g', str(archive)], capture_output=True, text=True, timeout=30
    )
    if result.returncode:
        return (
            False,
            result.stderr.strip() or 'nm could not inspect the archive',
        )
    defined = set()
    undefined = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-2] == 'U':
            name = parts[-1].lstrip('_')
            undefined.add(SYMBOL_ALIASES.get(name, name))
        elif len(parts) >= 3 and re.fullmatch('[A-Za-z]', parts[-2]):
            defined.add(parts[-1].lstrip('_'))
    forbidden = (
        undefined - defined - {'malloc', 'free', 'write'} - COMPILER_ARTIFACTS
    )
    return not forbidden, 'forbidden external symbols: ' + ', '.join(
        sorted(forbidden)
    )


def _archive_tracks_va(archive: Path) -> bool:
    """Whether the archive's objects use va_start and va_end."""
    result = subprocess.run(
        ['nm', '-g', str(archive)], capture_output=True, text=True, timeout=30
    )
    names = (['U', 'g_h_va_open'], ['U', '_g_h_va_open'])
    return any(line.split()[-2:] in names
               for line in result.stdout.splitlines())


def build_va_archive(root: Path, directory: Path, part: str) -> Path:
    """Build a scratch archive whose va_list macros are counted, or refuse to
    judge it."""
    compilers = directory / 'compilers'
    compilers.mkdir(parents=True)
    for name in ('cc', 'gcc', 'clang'):
        real = shutil.which(name)
        if real:
            wrapper = compilers / name
            wrapper.write_text(
                f'#!/bin/sh\nexec {shlex.quote(real)} '
                f'-include {shlex.quote(str(VA_TRACKER))} "$@"\n'
            )
            wrapper.chmod(0o755)
    environment = {
        **os.environ,
        'PATH': f'{compilers}{os.pathsep}{os.environ.get("PATH", "")}',
    }
    target = [] if part == 'mandatory' else ['bonus']
    # An absolute compiler in a CC assignment is only reachable by overriding
    # it.
    for attempt, override in enumerate(([], ['CC=cc'])):
        project = copy_project(root, directory / f'project{attempt}')
        try:
            run_capped(
                ['make', *override, *target],
                cwd=project,
                env=environment,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            continue
        archive = project / NAME
        if archive_is_ar(str(archive)) and _archive_tracks_va(archive):
            return archive
    raise TestUnavailable(
        'cannot track va_list cleanup: the Makefile did not build '
        'libftprintf.a through cc, gcc or clang found in PATH'
    )


def source_files_ok(root: Path, check: Callable[..., bool]) -> None:
    """Check the project holds only the files the subject allows."""
    unexpected: list[str] = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name != '.git']
        for name in files:
            path = Path(directory) / name
            if (
                name != 'Makefile'
                and path != root / 'README.md'
                and path.suffix not in ('.c', '.h')
            ):
                unexpected.append(str(path.relative_to(root)))
    detail = ', '.join(unexpected)
    if unexpected:
        detail += (
            '; keep local test logs outside the submission tree; review the'
            ' files intended for delivery'
        )
    check(
        not unexpected, 'submission files follow the subject file list', detail
    )
