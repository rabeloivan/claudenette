"""One run of the ft_printf harness and its verdict: the bytes and return
count of ft_printf against printf, live allocations, write errors and
allocation failures."""
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from utils.runner import TestUnavailable, run_test_case
from utils.ui import display_str


@dataclass(frozen=True)
class HarnessRun:
    """What the harness reported for one call of ft_printf and of printf."""
    actual: bytes
    expected: bytes
    expected_return: int
    actual_return: int
    attempts: int
    live: int
    clean_exit: bool


def run_harness(binary: Path, temp: Path, case_id: int, mode: str,
                failure: int, repeats: int
                ) -> tuple[Optional[HarnessRun], str, str]:
    """Run one case of the harness: its report (None when the harness did
    not print one), its stderr and the diagnostic of an unreadable run."""
    actual_path = temp / 'actual'
    expected_path = temp / 'expected'
    actual_path.unlink(missing_ok=True)
    expected_path.unlink(missing_ok=True)
    output, error, code = run_test_case(
        str(binary),
        timeout=5,
        args=[
            str(case_id),
            str(actual_path),
            str(expected_path),
            mode,
            str(failure),
            str(repeats),
        ],
    )
    marker = 'CLAUDENETTE_TEST_UNAVAILABLE: '
    if code == 90 and error.startswith(marker):
        raise TestUnavailable(error[len(marker):].strip())
    actual = (
        actual_path.read_bytes() if actual_path.exists() else b''
    )
    expected = (
        expected_path.read_bytes()
        if expected_path.exists()
        else b''
    )
    try:
        expected_return, actual_return, attempts, live = map(
            int, output.split()
        )
    except ValueError:
        diagnostic = (
            error
            or output
            or actual.decode('latin-1')[-500:]
            or f'exit status {code}'
        )
        return None, error, diagnostic
    run = HarnessRun(actual, expected, expected_return, actual_return,
                     attempts, live, code == 0 and not error)
    return run, error, ''


def judge(run: HarnessRun, mode: str, failure: int
          ) -> tuple[bool, list[str], str]:
    """The verdict of one run in its mode, the problems found and the
    diagnostic."""
    actual, expected = run.actual, run.expected
    actual_return, expected_return = run.actual_return, run.expected_return
    attempts, live = run.attempts, run.live
    valid = run.clean_exit
    recovered = (
        actual_return == expected_return and actual == expected
    )
    if mode == 'late_write_error':
        valid = (
            valid
            and expected_return > 1
            and actual_return < 0
            and actual == expected[:1]
            and live == 0
        )
    elif mode == 'write_error':
        valid = valid and actual_return < 0 and live == 0
    elif failure >= 0:
        valid = (
            valid
            and attempts > failure
            and live == 0
            and (actual_return < 0 or recovered)
        )
    else:
        valid = (
            valid
            and actual == expected
            and actual_return == expected_return
            and live == 0
        )
    diagnostic = (
        'expected output'
        f' {display_str(expected.decode("latin-1"), 100)} (return'
        f' {expected_return}), got'
        f' {display_str(actual.decode("latin-1"), 100)} (return'
        f' {actual_return}, live allocations {live})'
    )
    problems: list[str] = []
    if mode in ('write_error', 'late_write_error'):
        problems, diagnostic = _write_error_problems(run, mode)
    elif failure >= 0:
        if not (actual_return < 0 or recovered):
            problems.append(
                'return/output error: allocation failure was'
                ' neither reported nor recovered'
            )
        if attempts <= failure:
            problems.append(
                'allocation error: the requested failure position'
                ' was not reached'
            )
        diagnostic = (
            'expected a negative return (partial output'
            ' permitted) or complete recovery; normal output'
            f' {display_str(expected.decode("latin-1"), 100)}'
            f' (normal return {expected_return}); got output'
            f' {display_str(actual.decode("latin-1"), 100)}'
            f' (return {actual_return}, live allocations {live})'
        )
    else:
        if actual != expected:
            problems.append(
                'output error: bytes differ from the normal output'
            )
        if actual_return != expected_return:
            problems.append(
                'return count error: count differs from the normal'
                ' return'
            )
    if live > 0:
        problems.append(
            f'memory leak: live allocations {live} (expected 0)'
        )
    if problems:
        diagnostic = '; '.join(problems) + '; ' + diagnostic
    if valid and mode == 'normal' and failure < 0:
        diagnostic = (
            f'output {display_str(actual.decode("latin-1"), 60)}'
            f' (return {actual_return})'
        )
    return valid, problems, diagnostic


def _write_error_problems(run: HarnessRun, mode: str
                          ) -> tuple[list[str], str]:
    """The problems and diagnostic of a run whose stdout fails."""
    actual, expected = run.actual, run.expected
    problems = []
    late = mode == 'late_write_error'
    failure_output = expected[:1] if late else b''
    context = (
        'after partial output'
        if late
        else 'stdout is closed'
    )
    if run.actual_return >= 0:
        problems.append(
            'return error: write failure was not reported with'
            ' a negative value'
        )
    if late and actual != failure_output:
        problems.append(
            'output error: incorrect bytes before the write'
            ' failure'
        )
    during = display_str(failure_output.decode('latin-1'), 100)
    diagnostic = (
        f'expected return < 0 ({context}); expected output'
        f' during failure {during};'
        ' got output'
        f' {display_str(actual.decode("latin-1"), 100)}'
        f' (return {run.actual_return}, live allocations {run.live});'
        ' normal output'
        f' {display_str(expected.decode("latin-1"), 100)}'
        f' (normal return {run.expected_return})'
    )
    return problems, diagnostic
