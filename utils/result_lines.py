"""Result lines: a precheck's answer under its Executing line, and an
exercise's result line (counted in SUMMARIES_PRINTED, which entry_checks reads
to tell whether a runner printed its own)."""
from rich.markup import escape

from utils.reporting import (
    concise_cases,
    current_presenter,
    record_summary,
    staged_report,
)
from utils.ui import console, take_fail_gap


def print_check_result(text: str, ok: bool) -> None:
    """A precheck's answer under its Executing line: green when it passed, pink
    when it did not, as the C prechecks (norminette, allowed functions) print
    theirs."""
    console.print(
        text,
        style='sea_green2' if ok else 'deep_pink2',
        markup=False,
        highlight=False,
    )


# Messages of TestInconclusive entries, printed after the status (main.py).
SUMMARIES_PRINTED = 0


def print_exercise_result(
    exercise_name: str,
    passed: int,
    total: int,
    failed: bool = False,
    inconclusive: bool = False,
) -> None:
    """Print an exercise's result line, unless a group sums it."""
    global SUMMARIES_PRINTED
    if record_summary(exercise_name, passed, total):
        return
    SUMMARIES_PRINTED += 1
    presenter = current_presenter()
    if presenter is not None:
        exercise_name = presenter.summary_name(exercise_name)
    staged = staged_report()
    if staged is not None:
        # The summary already ends with the gap the next block needs.
        staged.blank_pending = staged.case_open = False
        staged.stage_fresh = True
    if not take_fail_gap() and concise_cases():
        console.print()
    exercise_name = escape(exercise_name)
    if total == 0:
        console.print(
            "[bold black on deep_pink2] FAIL [/bold black on deep_pink2]"
            f" {exercise_name} (0 tests executed)\n"
        )
        return

    percent = (passed / total) * 100

    if percent == 100 and not failed and inconclusive:
        console.print(
            "[bold black on yellow] UNKNOWN [/bold black on yellow]"
            f" {exercise_name} ({passed}/{total}) — one check inconclusive\n"
        )
    elif percent == 100 and not failed:
        console.print(
            "[bold black on sea_green2] PASS [/bold black on sea_green2]"
            f" {exercise_name} ({passed}/{total})\n"
        )
    else:
        note = " — additional checks failed" if passed == total else ""
        console.print(
            "[bold black on deep_pink2] FAIL [/bold black on deep_pink2]"
            f" {exercise_name} ({passed}/{total}){note}\n"
        )
