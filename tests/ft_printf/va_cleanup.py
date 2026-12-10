"""ft_printf's va_list cleanup: va_start, va_copy and va_end balance,
measured on a separately instrumented archive."""
from pathlib import Path
from typing import Callable, Optional

from utils.compiler import compile_source
from utils.runner import TestUnavailable, run_test_case
from utils.ui import CasePresentation, print_test_section
from .build import build_va_archive
from .cases import Case, describe

HERE = Path(__file__).resolve().parent


def _va_left_open(binary: Path, temp: Path, case_id: int, mode: str,
                  failure: int) -> tuple[Optional[int], str]:
    """Return the unbalanced va_list count of one call, or a diagnostic if it
    did not finish."""
    output, error, code = run_test_case(
        str(binary),
        timeout=5,
        args=[
            str(case_id),
            str(temp / 'va_actual'),
            str(temp / 'va_expected'),
            mode,
            str(failure),
            '1',
        ],
    )
    marker = 'CLAUDENETTE_TEST_UNAVAILABLE: '
    if code == 90 and error.startswith(marker):
        raise TestUnavailable(error[len(marker):].strip())
    fields = output.split()
    if code or len(fields) != 5:
        return None, error or output or f'exit status {code}'
    return int(fields[4]), ''


def _va_problem(left_open: int) -> str:
    """Describe a va_list left open or closed too often."""
    if left_open > 0:
        return f'{left_open} va_list left open after ft_printf returned'
    return f'va_end called {-left_open} extra time after ft_printf returned'


def check_va_cleanup(
    root: Path,
    temp: Path,
    part: str,
    flags: list[str],
    cases: list[Case],
    scenarios: list[tuple[str, str, list[tuple[int, int]]]],
    check: Callable[..., bool],
    already_failed: bool,
) -> None:
    """Grade va_start/va_copy/va_end balance on a separately instrumented
    archive."""
    directory = temp / 'va_tracking'
    try:
        archive = build_va_archive(root, directory, part)
        binary = directory / 'ft_printf_va'
        memory_binary = directory / 'ft_printf_va_memory'
        sources = [str(HERE / 'harness.c'), str(archive)]
        tracked_flags = flags + ['-DPF_TRACK_VA']
        built = compile_source(
            sources, str(binary), tracked_flags, announce=False
        )
        if built and scenarios[-1][2]:
            built = compile_source(
                [
                    str(HERE / 'harness.c'),
                    str(HERE.parent / 'free_tracker.c'),
                    str(archive),
                ],
                str(memory_binary),
                tracked_flags + ['-DPF_TRACK_MEMORY'],
                announce=False,
            )
        if not built:
            raise TestUnavailable(
                'cannot track va_list cleanup: the tracking harness did not'
                ' compile'
            )
    except TestUnavailable:
        if already_failed:
            return
        raise
    print_test_section('va_list cleanup')
    for title, mode, entries in scenarios:
        if not entries:
            continue
        problem = call = None
        for index, failure in entries:
            target = memory_binary if failure >= 0 else binary
            left_open, diagnostic = _va_left_open(
                target, temp, index, mode, failure
            )
            if left_open != 0:
                problem = (
                    diagnostic if left_open is None
                    else _va_problem(left_open)
                )
                call = describe(cases[index])
                break
        check(
            problem is None,
            f'{title} close every va_list',
            problem or '',
            CasePresentation(
                title,
                'every va_list closed',
                call or '',
                'one va_end for each va_start and va_copy',
                problem,
            ),
        )
