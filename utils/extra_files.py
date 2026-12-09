import fnmatch
import os
from typing import Iterable, Optional

from rich.console import Console

from utils.ui import print_command_execution

console = Console()

_CHECKED: dict[tuple, bool] = {}


def check_no_extra_files(
    directory: str,
    allowed: Iterable[str],
    turn_in_files: Optional[Iterable[str]] = None,
    recursive: bool = False,
) -> bool:
    """Report files in a directory that neither the allowlist nor the
    turn-in list names.
    """
    # allowed: exact filenames and/or glob patterns (e.g. "*.c"). Every
    # entry actually a subject's own "you must not leave any additional
    # files" rule (present in every C0X/rush/bsq/shell subject's own
    # Instructions chapter, checked ahead of norm/compile) - this
    # was never enforced anywhere in the pipeline before.
    if not os.path.isdir(directory):
        return True
    # The .git directory comes with the clone of the turn-in repository: it is
    # always accepted and never listed, so no module's line names it.
    allowed = ['.git'] + [name for name in allowed if name != '.git']
    shown = [
        name
        for name in (turn_in_files if turn_in_files is not None else allowed)
        if name != '.git'
    ]

    # Every Piscine key checks its own exercise directory, so each check is
    # distinct and prints once. libft's 45 keys all share the repository root
    # AND the same allowed list, which meant running - and printing - the
    # identical 9-entry check 45 times per run. Cached on (directory, allowed)
    # so it reports once and every later key reuses the verdict; the cache is
    # per-process, so a fresh run always re-checks. Recursive and shallow
    # checks are distinct: an accepted source directory can contain unexpected
    # files.
    cache_key = (os.path.abspath(directory), tuple(allowed), recursive)
    if cache_key in _CHECKED:
        return _CHECKED[cache_key]

    if recursive:
        entries: list[str] = []
        for current, dirs, files in os.walk(directory):
            entries.extend(
                os.path.relpath(os.path.join(current, name), directory)
                for name in dirs + files
            )
            if os.path.abspath(current) == os.path.abspath(directory):
                dirs[:] = [name for name in dirs if name != '.git']
        entries.sort()
    else:
        entries = sorted(os.listdir(directory))
    label = 'turn-in' if turn_in_files is not None else 'allowed'
    allowed_display = ", ".join(shown)
    print_command_execution(
        f"checking for extra files ({label}: {allowed_display})"
    )

    extra = [
        name
        for name in entries
        if not any(fnmatch.fnmatch(name, pattern) for pattern in allowed)
    ]

    if extra:
        console.print("[deep_pink2]Error![/deep_pink2]")
        for name in extra:
            console.print(
                "[deep_pink2]Error: unexpected file or directory:"
                f" {name}[/deep_pink2]",
                highlight=False,
            )
        print()
        _CHECKED[cache_key] = False
        return False

    console.print("[sea_green2]OK![/sea_green2]")
    print()
    _CHECKED[cache_key] = True
    return True
