"""Build the submitted program in a scratch copy and inspect it."""
import os
from pathlib import Path
import shutil
import subprocess
from typing import Callable, Union

from tests.libft.build_utils import makefile_wildcards, run_make
from utils.functions import COMPILER_ARTIFACTS, SYMBOL_ALIASES

NAME = 'codexion'
ALLOWED = {
    'pthread_create',
    'pthread_join',
    'pthread_mutex_init',
    'pthread_mutex_lock',
    'pthread_mutex_unlock',
    'pthread_mutex_destroy',
    'pthread_cond_init',
    'pthread_cond_wait',
    'pthread_cond_timedwait',
    'pthread_cond_signal',
    'pthread_cond_broadcast',
    'pthread_cond_destroy',
    'gettimeofday',
    'clock_gettime',
    'usleep',
    'write',
    'malloc',
    'free',
    'printf',
    'fprintf',
    'strcmp',
    'strlen',
    'atoi',
    'memset',
}
# What the compiler or the C library turns an allowed call into:
# printf("...\n") becomes puts, fprintf(stderr, "...") fwrite, fortified builds
# add _chk variants; fprintf(stderr, ...) also references the stream itself.
REWRITES = {
    'puts': 'printf',
    'putchar': 'printf',
    'printf_chk': 'printf',
    'fwrite': 'fprintf',
    'fputs': 'fprintf',
    'fputc': 'fprintf',
    'fprintf_chk': 'fprintf',
    'memset_chk': 'memset',
    'stderrp': 'fprintf',
    'stderr': 'fprintf',
    'stdoutp': 'printf',
    'stdout': 'printf',
}


def copy_project(root: Union[str, Path], destination: Path) -> Path:
    """Copy a project, without .git, caches and build products, to
    destination.
    """
    def ignored(directory: str, names: list[str]) -> list[str]:
        """Return the names copytree skips in a directory."""
        return [name for name in names if name in ('.git', '__pycache__')
                or (Path(directory, name).is_file()
                    and (name.endswith(('.o', '.a')) or name == NAME))]
    shutil.copytree(root, destination, ignore=ignored)
    return destination


def check_build(project: Path, check: Callable[..., bool]) -> Path:
    """Check the Makefile builds codexion; return the binary's path."""
    binary = project / NAME
    dry, dry_code = run_make(str(project), ['-n'])
    output, code = run_make(str(project), [])
    check(code == 0 and binary.is_file() and os.access(binary, os.X_OK),
          'make builds executable codexion', output[-1500:])
    flags = set(dry.split())
    check(
        dry_code == 0 and {'-Wall', '-Wextra', '-Werror', '-pthread'} <= flags,
        'compile commands use -Wall, -Wextra, -Werror and -pthread',
        dry[-1000:],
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
    )
    before = binary.stat().st_mtime_ns if binary.is_file() else None
    output, code = run_make(str(project), [])
    check(code == 0 and before is not None and binary.is_file()
          and binary.stat().st_mtime_ns == before,
          'a second make does not relink codexion', output[-1000:])
    output, code = run_make(str(project), ['clean'])
    check(
        code == 0 and not list(project.rglob('*.o')),
        'make clean removes object files',
        output[-1000:],
    )
    check(binary.is_file(), 'make clean preserves codexion')
    output, code = run_make(str(project), ['fclean'])
    check(
        code == 0 and not binary.exists(),
        'make fclean removes codexion',
        output[-1000:],
    )
    for rule in ('re', 'all', NAME):
        run_make(str(project), ['fclean'])
        output, code = run_make(str(project), [rule])
        check(
            code == 0 and binary.is_file(),
            f'make {rule} builds codexion',
            output[-1000:],
        )
    return binary


def external_calls(binary: Path) -> tuple[bool, str]:
    """List a binary's undefined symbols; return success and the output."""
    result = subprocess.run(
        ['nm', '-u', str(binary)], capture_output=True, text=True, timeout=30
    )
    if result.returncode:
        return False, result.stderr or 'nm could not inspect the executable'
    names: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if not parts or (len(parts) >= 2 and parts[-2] in ('w', 'v')):
            continue
        name = parts[-1].split('@')[0].lstrip('_')
        name = SYMBOL_ALIASES.get(name, name)
        names.add(REWRITES.get(name, name))
    artifacts = COMPILER_ARTIFACTS | {
        'libc_start_main',
        'gmon_start__',
        'dyld_stub_binder',
    }
    forbidden = names - ALLOWED - artifacts
    return not forbidden, 'forbidden external calls: ' + ', '.join(
        sorted(forbidden)
    )
