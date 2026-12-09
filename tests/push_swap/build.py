"""Build the submitted programs in isolation, keeping every original file
intact."""
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Callable

from tests.libft.build_utils import makefile_wildcards, run_make
# Re-exported for the runner.
from tests.source_globals import globals_check  # noqa: F401 (re-exported)
from utils.functions import COMPILER_ARTIFACTS, SYMBOL_ALIASES

ALLOWED = {'read', 'write', 'malloc', 'free', 'exit'}


def copy_project(root: Path, destination: Path) -> Path:
    """Copy a project, without .git and build products, to destination."""
    def ignored(directory: str, names: list[str]) -> list[str]:
        """Return the names copytree skips in a directory."""
        return [
            name
            for name in names
            if name in ('.git', '__pycache__')
            or (
                Path(directory, name).is_file()
                and (
                    name.endswith(('.o', '.a'))
                    or name
                    in (
                        'push_swap',
                        'checker',
                        'checker_Mac',
                        'checker_linux',
                        'fedora_checker',
                    )
                )
            )
        ]
    shutil.copytree(root, destination, ignore=ignored)
    return destination


def check_build(project: Path, check: Callable[..., bool],
                bonus: bool = False) -> Path:
    """Check the Makefile builds the program; return the binary's path."""
    name = 'checker' if bonus else 'push_swap'
    binary = project / name
    target = ['bonus'] if bonus else []
    dry, dry_code = run_make(str(project), ['-n', *target])
    output, code = run_make(str(project), target)
    check(
        code == 0 and binary.is_file() and os.access(binary, os.X_OK),
        f'make {"bonus " if bonus else ""}builds executable {name}',
        output[-1500:],
    )
    check(
        dry_code == 0 and {'-Wall', '-Wextra', '-Werror'} <= set(dry.split()),
        'compile commands use -Wall, -Wextra and -Werror',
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
    output, code = run_make(str(project), target)
    check(
        (
            code == 0
            and before is not None
            and binary.stat().st_mtime_ns == before
            if binary.is_file()
            else False
        ),
        f'a second make does not relink {name}',
        output[-1000:],
    )
    output, code = run_make(str(project), ['clean'])
    check(code == 0 and not list(project.rglob('*.o')),
          'make clean removes object files', output[-1000:])
    check(binary.is_file(), f'make clean preserves {name}')
    output, code = run_make(str(project), ['fclean'])
    check(
        code == 0 and not binary.exists(),
        f'make fclean removes {name}',
        output[-1000:],
    )
    if bonus:
        output, code = run_make(str(project), ['bonus'])
        check(
            code == 0 and binary.is_file(),
            'make bonus rebuilds checker',
            output[-1000:],
        )
    else:
        for rule in ('re', 'all', 'push_swap'):
            run_make(str(project), ['fclean'])
            output, code = run_make(str(project), [rule])
            check(
                code == 0 and binary.is_file(),
                f'make {rule} builds push_swap',
                output[-1000:],
            )
    return binary


# A recursive make into libft, as printed by `make -Bn`: `make -C libft`,
# `$(MAKE) -C ./libft/ all` or `cd libft && make`.
LIBFT_MAKE = re.compile(
    r'(?m)^\s*(?:\S*make\b[^\n]*\s-C\s*(?:\./)?libft/?(?:\s|$)'
    r'|cd\s+(?:\./)?libft/?\s*(?:&&|;)\s*\S*make\b)'
)


def check_libft(project: Path, check: Callable[..., bool],
                bonus: bool = False) -> None:
    """Common instructions: a used libft lives in libft/ with its own Makefile,
    and the project's Makefile compiles it through that Makefile."""
    libft = project / 'libft'
    if not libft.is_dir():
        return
    check((libft / 'Makefile').is_file(), 'libft/ has its own Makefile')
    target = ['bonus'] if bonus else []
    # -B: print every rule, even when an archive from the build above exists.
    dry, code = run_make(str(project), ['-Bn', *target])
    check(code == 0 and bool(LIBFT_MAKE.search(dry)),
          'the Makefile builds libft through its own Makefile', dry[-1000:])


def external_calls(binary: Path) -> tuple[bool, str]:
    """List a binary's undefined symbols; return success and the output."""
    result = subprocess.run(['nm', '-u', str(binary)], capture_output=True,
                            text=True, timeout=30)
    if result.returncode:
        return False, result.stderr or 'nm could not inspect the executable'
    names = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        # ELF weak references to runtime registration are compiler artifacts.
        if len(parts) >= 2 and parts[-2] in ('w', 'v'):
            continue
        name = parts[-1].split('@')[0].lstrip('_')
        names.add(SYMBOL_ALIASES.get(name, name))
    artifacts = COMPILER_ARTIFACTS | {
        'libc_start_main',
        'gmon_start__',
        'dyld_stub_binder',
    }
    forbidden = names - ALLOWED - artifacts
    return not forbidden, 'forbidden external calls: ' + ', '.join(
        sorted(forbidden)
    )
