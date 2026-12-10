"""Build, symbol, argument, simulation, memory and data-race checks for
codexion."""
from pathlib import Path
import tempfile
from typing import Callable, Optional

from utils.reporting import function_report
from utils.runner import TestInconclusive, TestUnavailable
from utils.result_lines import print_exercise_result
from .build import NAME
from .session import CodexionSession


def _run(root: Path, check_symbols: bool,
         norm_check: Optional[Callable[[str], object]] = None) -> bool:
    """Grade codexion: build, simulations, sanitizers and timing."""
    with tempfile.TemporaryDirectory(
        prefix='claudenette-codexion-'
    ) as directory:
        session = CodexionSession(root, Path(directory))
        if not session.grade(check_symbols, norm_check):
            print_exercise_result(NAME, session.counter[0],
                                  session.counter[1])
            return False
    passed, total = session.counter
    noisy = session.noisy
    print_exercise_result(NAME, passed, total, inconclusive=bool(noisy))
    if passed == total and session.unavailable:
        raise TestUnavailable('; '.join(session.unavailable))
    if passed == total and noisy:
        raise TestInconclusive(
            'codexion: the timing of '
            + ', '.join(noisy)
            + ' could not be judged: the machine was too busy (a reference'
            ' program sleeping the same times was late too). Rerun on an'
            ' idle machine.'
        )
    return passed == total and total > 0


def run_codexion(
    path: str,
    check_symbols: bool = True,
    norm_check: Optional[Callable[[str], object]] = None,
) -> bool:
    """Grade the codexion entry."""
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    with function_report(NAME) as group:
        success = _run(root, check_symbols, norm_check)
        if group is not None:
            group.success = success
        return success
