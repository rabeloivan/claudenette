"""Scratch copies of the submission, the Makefile rules and the shared
build."""
import atexit
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
from typing import Any, Union

from utils.runner import TestUnavailable
from utils.runner import run_capped

MAKE_TIMEOUT = 900          # gtest and Go builds are slow on emulated machines
QUERY_TIMEOUT = 60          # make asked what it would do, building nothing
EXECUTABLES = ('server', 'client')
CXX_SOURCES = ('.cpp', '.cc', '.cxx', '.hpp', '.hh', '.hxx', '.h')
# -std values older than C++17, the minimum standard.
OLD_STANDARDS = {'98', '03', '0x', '11', '14', '1y'}
STD_RE = re.compile(r'-std=(?:c|gnu)\+\+(\w+)')
_scratch: list[Path] = []


def _cleanup() -> None:
    """Remove the scratch directories made during the run."""
    for path in _scratch:
        shutil.rmtree(path, ignore_errors=True)


atexit.register(_cleanup)


def language(root: Path) -> Any:
    """'go', 'c++' or None, from the files the submission holds."""
    root = Path(root)
    if (root / 'go.mod').is_file():
        return 'go'
    for directory, names, files in os.walk(root):
        names[:] = [n for n in names if not n.startswith('.')]
        if any(name.endswith(CXX_SOURCES[:3]) for name in files):
            return 'c++'
    return None


def tracked_files(root: Union[str, Path]) -> list[str]:
    """What a fresh clone holds: tracked and untracked-but-not-ignored files.

    Without git, everything but the build products named by the subject."""
    root = Path(root)
    if (root / '.git').exists():
        result = subprocess.run(
            [
                'git',
                '-C',
                str(root),
                'ls-files',
                '-z',
                '--cached',
                '--others',
                '--exclude-standard',
            ],
            capture_output=True,
            check=False,
            timeout=60,
        )
        if result.returncode == 0:
            return sorted(
                p
                for p in result.stdout.decode(
                    'utf-8', 'surrogateescape'
                ).split('\0')
                if p and (root / p).is_file()
            )
    files = []
    for directory, names, entries in os.walk(root):
        names[:] = [n for n in names if n != '.git']
        for name in entries:
            relative = (Path(directory) / name).relative_to(root).as_posix()
            if relative not in EXECUTABLES:
                files.append(relative)
    return sorted(files)


def scratch_copy(root: Path) -> Any:
    """Copy the tracked files of a repository into a scratch directory."""
    target = Path(tempfile.mkdtemp(prefix='claudenette-treenity-'))
    _scratch.append(target)
    for relative in tracked_files(root):
        source = Path(root) / relative
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination, follow_symlinks=False)
    return target


def make(directory: Path, *targets: Any) -> Any:
    """(exit code or None on timeout, combined output)."""
    try:
        result = run_capped(['make', '-C', str(directory), *targets],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=MAKE_TIMEOUT, check=False)
    except subprocess.TimeoutExpired as exc:
        return None, (exc.stdout or b'').decode('utf-8', 'replace')
    return result.returncode, result.stdout.decode('utf-8', 'replace')


def executables(directory: Path) -> Any:
    """The subject's two executables that exist and can run, by name."""
    return [name for name in EXECUTABLES
            if (Path(directory) / name).is_file()
            and os.access(Path(directory) / name, os.X_OK)]


def files_of(directory: Path) -> Any:
    """Return the files under a directory, relative and in POSIX form."""
    out = set()
    for current, names, entries in os.walk(directory):
        for name in entries:
            out.add((Path(current) / name).relative_to(directory).as_posix())
    return out


def tail(output: str, lines: int = 6) -> Any:
    """Return the last non-empty lines of output on one line."""
    kept = [line for line in output.strip().splitlines() if line.strip()]
    return ' | '.join(kept[-lines:]) if kept else '(no output)'


def require_toolchain(lang: str) -> None:
    """Make the test unavailable when the toolchain of a language is
    missing.
    """
    tool = {'go': 'go', 'c++': None}[lang]
    if tool and shutil.which(tool) is None:
        raise TestUnavailable(
            f'{tool} is not installed here, and your Makefile needs it.'
        )
    if lang == 'c++' and not any(
        shutil.which(name) for name in ('c++', 'g++', 'clang++')
    ):
        raise TestUnavailable('no C++ compiler is installed here.')


def foreign_failure(output: str) -> Any:
    """A reason this build cannot work on a non-Linux system, or ''."""
    if platform.system() == 'Linux':
        return ''
    return (
        f'the build fails on {platform.system()}; the subject targets Linux'
        ' (its IPC and the provided binaries are Linux ones). Run Claudenette'
        f' there. make said: {tail(output, 3)}'
    )


def missing_test_framework(lang: str, output: str) -> Any:
    """Return the test framework a failed build is missing, if that is the
    cause.
    """
    lowered = output.lower()
    if (
        lang == 'c++'
        and 'gtest' in lowered
        and (
            'no such file' in lowered
            or 'not found' in lowered
            or 'cannot find -lgtest' in lowered
        )
    ):
        return (
            'Google Test is not installed here (gtest headers or library not'
            ' found).'
        )
    return ''


def cxx_standards(directory: Path) -> Any:
    """The -std values of the compile commands `make -n -B` prints, or None."""
    try:
        result = run_capped(['make', '-C', str(directory), '-n', '-B'],
                            capture_output=True, timeout=QUERY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None
    lines = [
        line
        for line in result.stdout.decode('utf-8', 'replace').splitlines()
        if re.search(r'\.(cpp|cc|cxx)\b', line)
    ]
    if not lines:
        return None
    return [STD_RE.findall(line) for line in lines]


_build = {}


def shared_build(root: Path) -> Any:
    """A scratch copy built with `make`, reused by every entry that runs the
    programs.

    Raises TestUnavailable when the build cannot be judged here; returns
    (directory, None) or (None, reason) when it fails."""
    key = str(Path(root).resolve())
    if key not in _build:
        try:
            _build[key] = _make_shared(root)
        except TestUnavailable as exc:
            _build[key] = exc
    if isinstance(_build[key], TestUnavailable):
        raise _build[key]
    return _build[key]


def _make_shared(root: Path) -> Any:
    """Build the submission once in a scratch copy; return its binaries or
    why not.
    """
    lang = language(root)
    if lang is None:
        return (
            None,
            "no C++ sources and no go.mod: neither of the subject's languages",
        )
    require_toolchain(lang)
    directory = scratch_copy(root)
    code, output = make(directory)
    if code == 0 and len(executables(directory)) == 2:
        return directory, None
    reason = foreign_failure(output)
    if reason:
        raise TestUnavailable(reason)
    return None, f'make did not build ./server and ./client: {tail(output)}'
