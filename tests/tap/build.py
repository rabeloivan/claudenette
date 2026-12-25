"""Scratch copies, the language of the sources and the Makefile targets."""
import atexit
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

from tests.treenity.build import QUERY_TIMEOUT, make, tail, tracked_files
from utils.runner import run_capped

# The allowed languages: C, C++, Rust, Go and Zig.
LANGUAGES = {
    '.c': 'C',
    '.h': 'C',
    '.cpp': 'C++',
    '.cc': 'C++',
    '.cxx': 'C++',
    '.hpp': 'C++',
    '.hh': 'C++',
    '.hxx': 'C++',
    '.rs': 'Rust',
    '.go': 'Go',
    '.zig': 'Zig',
}
TOOLCHAINS = {'C': ('cc', 'gcc', 'clang'), 'C++': ('c++', 'g++', 'clang++'),
              'Rust': ('cargo',), 'Go': ('go',), 'Zig': ('zig',)}
# Directories of dependencies or build products, not the group's own sources.
FOREIGN = {
    'vendor',
    'target',
    'node_modules',
    'build',
    'third_party',
    'zig-cache',
    'zig-out',
    '.zig-cache',
    'deps',
    'external',
}
TARGETS = (
    'install',
    'run-server',
    'run-client',
    'run-client-gui',
    'lint',
    'clean',
)
NETWORK = re.compile(
    r'dial tcp|could not resolve host|failed to download|network is '
    r'unreachable|error sending request|temporary failure in name '
    r'resolution|failed to fetch|unable to access',
    re.IGNORECASE,
)
# A port another program holds: C/C++ strerror, Go, Rust (os error 98), Python
# (Errno 98), macOS (errno 48), Java (BindException).
PORT_BUSY = re.compile(
    r'address already in use|eaddrinuse|os error 98|errno 98|errno 48'
    r'|bindexception',
    re.IGNORECASE,
)
_scratch: list[Path] = []


def _cleanup() -> None:
    """Remove the scratch directories made during the run."""
    for path in _scratch:
        shutil.rmtree(path, ignore_errors=True)


atexit.register(_cleanup)


def own_files(root: Path) -> Any:
    """The repository's files outside dependency and build-product
    directories."""
    return [f for f in tracked_files(root)
            if not any(part in FOREIGN for part in Path(f).parts[:-1])]


def languages(root: Path) -> dict[str, int]:
    """{language: number of source files} over the group's own files."""
    found: dict[str, int] = {}
    for relative in own_files(root):
        language = LANGUAGES.get(Path(relative).suffix.lower())
        if language:
            found[language] = found.get(language, 0) + 1
    # A .h with no .c is a C++ header in a C++ project.
    if found.get('C') and 'C++' in found and not any(
            Path(f).suffix == '.c' for f in own_files(root)):
        found['C++'] += found.pop('C')
    return found


def python_files(root: Path) -> Any:
    """Python sources: *.py, *.pyw, or a script whose first line runs
    python."""
    out = []
    for relative in own_files(root):
        path = Path(root) / relative
        if path.suffix.lower() in ('.py', '.pyw', '.pyi'):
            out.append(relative)
            continue
        if path.suffix == '' and path.is_file():
            try:
                with open(path, 'rb') as handle:
                    first = handle.readline(200)
            except OSError:
                continue
            if first.startswith(b'#!') and b'python' in first:
                out.append(relative)
    return out


def missing_toolchain(found: dict[str, int]) -> str:
    """The tool a language needs that is not installed here, or ''."""
    for language in found:
        tools = TOOLCHAINS[language]
        if not any(shutil.which(tool) for tool in tools):
            return f'{tools[0]} (for {language})'
    return ''


def scratch_copy(root: Path) -> Any:
    """Copy the tracked files of a repository into a scratch directory."""
    target = Path(tempfile.mkdtemp(prefix='claudenette-tap-'))
    _scratch.append(target)
    for relative in tracked_files(root):
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(root) / relative, destination, follow_symlinks=False)
    return target


def makefile(root: Path) -> Any:
    """Return the name of the Makefile make would read, if any."""
    for name in ('GNUmakefile', 'makefile', 'Makefile'):
        if (Path(root) / name).is_file():
            return name
    return None


def targets(directory: Path) -> Any:
    """The explicit targets make's database knows in this directory, or
    None."""
    try:
        result = run_capped(['make', '-C', str(directory), '-pRrq', '-f',
                             makefile(directory), ':'],
                            capture_output=True, timeout=QUERY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None
    # A target counts when the Makefile gives it a recipe or prerequisites: a
    # name listed only in .PHONY has neither.
    names: set[str] = set()
    skip, current = False, None
    for line in result.stdout.decode('utf-8', 'replace').splitlines():
        if line.startswith('# Not a target'):
            skip, current = True, None
            continue
        if not line.strip():
            skip, current = False, None
            continue
        if line.startswith('\t') and current:
            names.update(current)
            continue
        match = re.match(r'^([^\s#:=%][^:=]*?):(?![=:])(.*)$', line)
        if match and not skip:
            targets = match.group(1).split()
            prerequisites = match.group(2).split('|')[0].split()
            current = targets
            if prerequisites:
                names.update(targets)
    return names


def network_failure(output: str) -> Any:
    """The build output's line that blames the network, or ''."""
    return _first_line(NETWORK, output)


def port_busy(output: str) -> Any:
    """The server output's line saying its port is already taken, or ''."""
    return _first_line(PORT_BUSY, output)


def _first_line(pattern: Any, output: str) -> Any:
    """Return the first line of output matching pattern, clipped."""
    for line in output.splitlines():
        if pattern.search(line):
            return line.strip()[:160]
    return ''


__all__ = [
    'TARGETS',
    'files_after',
    'languages',
    'make',
    'makefile',
    'missing_toolchain',
    'network_failure',
    'own_files',
    'port_busy',
    'python_files',
    'scratch_copy',
    'tail',
    'targets',
]


def files_after(directory: Path) -> Any:
    """Return the files under a directory, relative and in POSIX form."""
    out = set()
    for current, names, entries in os.walk(directory):
        for name in entries:
            out.add((Path(current) / name).relative_to(directory).as_posix())
    return out
