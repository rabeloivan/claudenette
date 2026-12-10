"""The case kit the project entries share: a numbered check that prints each
case, the Cases holder with an undecided '?' state (treenity, TAP, Agent Smith,
Inception), the two ways an entry reports its count, and the advice printed
above the score."""
from pathlib import Path
from typing import Any, Callable, Optional, Sequence, Union

from utils.reporting import function_report
from utils.runner import TestInconclusive, TestUnavailable
from utils.ui import (
    CasePresentation,
    display_str,
    print_test_fail,
    print_test_pass,
    print_test_unknown,
)
from utils.result_lines import print_exercise_result


def check_factory(counter: list[Any]) -> Callable[..., bool]:
    """Return a check function that counts its cases in counter."""

    def check(
        ok: bool,
        description: str,
        expected: Any,
        actual: Any,
        call: Optional[str] = None,
        title: Optional[str] = None,
        value: str = '',
    ) -> bool:
        """Count and print one case; return whether it passed."""
        counter[1] += 1
        view = CasePresentation(
            title or description,
            value if ok else '',
            call=call,
            expected=expected,
            actual=None if ok else actual,
        )
        if ok:
            counter[0] += 1
            print_test_pass(counter[1], description, presentation=view)
        else:
            print_test_fail(
                counter[1],
                description,
                expected=expected,
                actual=actual,
                presentation=view,
            )
        return ok

    return check


def view_check_factory(
    counter: list[int], views: dict[str, tuple[str, str]]
) -> Callable[..., bool]:
    """A check for build and Makefile cases: views maps a description to its
    title and expected result, so a passing case shows what was required."""
    def check(ok: bool, description: str, actual: Any = '',
              presentation: Optional[CasePresentation] = None) -> bool:
        """Count and print one case titled by its view; return whether
        it passed.
        """
        counter[1] += 1
        title, result = views.get(description, (description, ''))
        view = presentation or CasePresentation(
            title, result, expected=result or None, actual=actual or None
        )
        if ok:
            counter[0] += 1
            print_test_pass(counter[1], description, presentation=view)
        else:
            print_test_fail(
                counter[1],
                description,
                actual=actual or 'check failed',
                presentation=view,
            )
        return ok
    return check


def expected_check_factory(
    counter: list[int], quote: bool = False, echo_expected: bool = False
) -> Callable[..., None]:
    """The Piscine shell and C10/C11 check: "as expected" or "not as expected".
    A passing case may show a value: show_value, or the expected value with
    echo_expected; quote shows it through display_str."""
    def check(
        condition: bool,
        description: str,
        expected: Any = None,
        actual: Any = None,
        show_value: Any = None,
    ) -> None:
        """Count and print one case with its expected value."""
        counter[1] += 1
        if condition:
            shown = (
                str(expected)
                if echo_expected and expected is not None
                else show_value
            )
            if shown is not None:
                shown = display_str(shown) if quote else shown
                print_test_pass(
                    counter[1], f"{description} {shown} as expected"
                )
            else:
                print_test_pass(counter[1], f"{description} as expected")
            counter[0] += 1
        else:
            print_test_fail(
                counter[1],
                f"{description} not as expected",
                expected=expected,
                actual=actual,
            )

    return check


def clip(text: str, limit: int) -> str:
    """text cut at limit characters, '...' marking the cut."""
    return text if len(text) <= limit else text[:limit] + '...'


# Informative notes from the cases: printed above the score by the module's
# get_advisories() (take_advice), never part of any entry's verdict.
ADVICE: list[str] = []


def take_advice() -> list[str]:
    """Return the advice gathered so far, without duplicates, and clear it."""
    out = list(dict.fromkeys(ADVICE))
    ADVICE.clear()
    return out


class Cases:
    """Numbered cases of one entry; an undecidable case is shown with '?' and
    noted.

    notes are the undecided cases (they make the entry inconclusive); advise()
    is for information that grades nothing."""

    def __init__(self) -> None:
        """Start with no case counted and no note."""
        self.counter = [0, 0]
        self.check = check_factory(self.counter)
        self.notes: list[str] = []

    @staticmethod
    def advise(text: str) -> None:
        """Add advice printed after the entry's result."""
        ADVICE.append(text)

    def verdict(self, result: tuple[Optional[bool], str], description: str,
                expected: Any, title: str) -> Optional[bool]:
        """Count a case whose check may have no verdict; return that
        verdict.
        """
        ok, detail = result
        if ok is None:
            self.counter[1] += 1
            print_test_unknown(
                self.counter[1],
                description,
                presentation=CasePresentation(
                    title, expected=expected, actual=detail
                ),
            )
            self.notes.append(f'{title}: {detail}.')
            return None
        return self.check(ok, description, expected, detail, title=title,
                          value=detail if ok else '')


def report_entry(name: str, body: Callable[[Path], 'Cases']) -> bool:
    """Run an entry's cases in one function report and print its result."""
    root = Path.cwd()
    with function_report(name) as group:
        cases = body(root)
        passed, total = cases.counter
        decided = total - len(cases.notes)
        if decided == 0 and cases.notes:
            # Nothing could be decided (no git repository, say): UNKNOWN
            # with the reasons, never a KO of "0 tests executed".
            raise TestUnavailable(' '.join(cases.notes))
        print_exercise_result(name, passed, decided)
        success = decided > 0 and passed == decided
        if group is not None:
            group.success = success
        if success and cases.notes:
            raise TestInconclusive(' '.join(cases.notes))
        return success


def report_counts(name: str, body: Callable[[Path], Sequence[Any]],
                  path: Union[str, Path]) -> bool:
    """An entry whose body returns (passed, total), and optionally a reason the
    run could not be completed: a full pass with that reason is UNKNOWN, never
    OK."""
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    with function_report(name) as group:
        passed, total, *unavailable = body(root)
        print_exercise_result(name, passed, total)
        success: bool = total > 0 and passed == total
        if success and unavailable:
            raise TestUnavailable(unavailable[0])
        if group is not None:
            group.success = success
        return success
