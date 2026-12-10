"""Exercise the student's archive against the native Linux/glibc target
profile."""
from pathlib import Path
import struct
import sys
import tempfile
from typing import Any, Callable, Optional

from utils.reporting import function_report
from utils.runner import TestUnavailable
from utils.ui import print_command_execution
from utils.result_lines import print_exercise_result
from .session import PrintfSession


def profile_unavailable_reason() -> str:
    """Return why this platform cannot run the cases, or an empty string."""
    if (
        sys.platform not in ('darwin', 'linux')
        or struct.calcsize('i') != 4
        or any(struct.calcsize(kind) != 8 for kind in ('l', 'P'))
    ):
        return (
            'ft_printf Linux/glibc target requires a Linux/macOS LP64 host;'
            ' verify on campus Linux'
        )
    return ''


def run_mandatory(path: str, check_symbols: bool = True,
                  norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade the mandatory part."""
    return run_project(path, 'mandatory', check_symbols, norm_check)


def run_width_bonus(path: str, check_symbols: bool = True,
                    norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade the width and precision bonus."""
    return run_project(path, 'width', check_symbols, norm_check)


def run_sign_bonus(path: str, check_symbols: bool = True,
                   norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade the sign flags bonus."""
    return run_project(path, 'signs', check_symbols, norm_check)


def run_project(path: str, part: str, check_symbols: bool = True,
                norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade one part of ft_printf from the project directory."""
    unavailable = profile_unavailable_reason()
    if unavailable:
        raise TestUnavailable(unavailable)
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    name = 'ft_printf' if part == 'mandatory' else f'ft_printf_bonus_{part}'
    command = 'make' if part == 'mandatory' else 'make bonus'
    if part != 'mandatory':
        print_command_execution(
            command + ' (in a scratch copy of the sources)'
        )
    with function_report(name, concise=True) as group:
        success = _run(root, part, check_symbols, name, norm_check)
        if group is not None:
            group.success = success
        return success


def _run(root: Path, part: str, check_symbols: bool, name: str,
         norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade a part: build, cases against printf, va_list and allocations."""
    with tempfile.TemporaryDirectory(
        prefix='claudenette-printf-'
    ) as directory:
        session = PrintfSession(root, part, Path(directory))
        built = session.grade(check_symbols, name, norm_check)
        passed, total = session.passed, session.total
        print_exercise_result(name, passed, total, failed=not built)
        return built and passed == total and total > 0
