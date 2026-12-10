"""Build the student's sources directly, without reference implementations."""
import tempfile
from pathlib import Path
from typing import Callable, Optional

from utils.reporting import function_report
from utils.runner import TestInconclusive
from utils.result_lines import print_exercise_result
from .session import GnlSession


def run_mandatory(
    student_file: str,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade the mandatory part."""
    return run_project(student_file, bonus=False, norm_check=norm_check,
                       function_check=function_check)


def run_bonus(
    student_file: str,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade the bonus."""
    return run_project(student_file, bonus=True, norm_check=norm_check,
                       function_check=function_check)


def run_project(
    student_file: str,
    bonus: bool = False,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade get_next_line, mandatory part or bonus, from a turned-in file."""
    name = 'get_next_line_bonus' if bonus else 'get_next_line'
    with function_report(name) as group:
        success = _run(Path(student_file).resolve().parent, bonus, name,
                       norm_check, function_check)
        if group is not None:
            group.success = success
        return success


def _run(
    root: Path,
    bonus: bool,
    name: str,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade the project: builds, file cases, descriptors and memory."""
    with tempfile.TemporaryDirectory(prefix='claudenette-gnl-') as directory:
        session = GnlSession(root, bonus, name, Path(directory))
        session.grade(norm_check, function_check)
    passed, total = session.passed, session.total
    print_exercise_result(name, passed, total, failed=not session.builds_ok)
    success = passed == total and total > 0 and session.builds_ok
    if success and session.inconclusive_notes:
        raise TestInconclusive(' '.join(session.inconclusive_notes))
    return success
