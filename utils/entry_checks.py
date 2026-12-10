"""One mapping entry's checks after its prechecks (utils/prechecks.py): the
test runner with the shared contracts, then the status ladder that folds every
check into one status. utils/grading.py calls them per entry.
"""
import os
import traceback
from typing import TYPE_CHECKING, NamedTuple, Optional

from rich.console import Console

from tests import python_verdicts
from tests.libft.harness_runner import check_student_definition
from tests.memory_contracts import run_memory_contracts
from tests.null_contracts import run_null_contracts
from tests.piscine_boundaries import run_boundary_contracts
from utils import result_lines
from utils.entry_types import Entry, Prechecks, TestOutcome
from utils.functions import check_allowed_functions
from utils.norminette import check_norminette
from utils.reporting import Group, function_report, record_problem
from utils.runner import RUNTIME_ISSUES, TestInconclusive, TestUnavailable
from utils.ui import BANNER_WIDTH, take_fail_gap

if TYPE_CHECKING:  # grading imports this module; the type only, for mypy
    from utils.grading import RunOptions

console = Console(width=BANNER_WIDTH)


class RunnerChecks:
    """Norm and allowed-function checks a runner makes at its own stage
    (runner_checks_norm, runner_checks_functions); their verdicts replace the
    precheck's."""

    def __init__(self, entry: Entry) -> None:
        """Start with no norm or function results for the entry."""
        self.entry = entry
        self.norm_results: dict = {}
        self.function_results: list = []

    def check_norm(self, source: str) -> None:
        """Run norminette on one source and keep its verdict."""
        self.norm_results[os.path.abspath(source)] = check_norminette(
            source, extra_rules=self.entry.options.get("norm_rules"),
        )

    def check_functions(self) -> None:
        """Check the allowed functions of every source in every compile
        variant.
        """
        for variant_index, flags in enumerate(self.entry.compile_variants()):
            for source in self.entry.sources():
                self.function_results.append(check_allowed_functions(
                    source, self.entry.allowed_fns, extra_flags=flags,
                    strict_symbols=self.entry.options.get("strict_symbols"),
                    announce=variant_index == 0,
                ))

    def settle(
        self, prechecks: Prechecks, skip_norm: bool, skip_fn: bool
    ) -> tuple[bool, bool]:
        """(norm passed, functions passed) once the runner is done."""
        norm_passed, fns_passed = prechecks.norm_passed, prechecks.fns_passed
        # Complete source prechecks even if an unavailable/crashed runner
        # stopped before reaching its header or runtime presentation stage.
        if self.entry.options.get("runner_checks_norm") and not skip_norm:
            for source in self.entry.sources():
                if os.path.abspath(source) not in self.norm_results:
                    self.check_norm(source)
            norm_passed = all(self.norm_results.values())
        if self.entry.options.get("runner_checks_functions") and not skip_fn:
            if not self.function_results:
                self.check_functions()
            fns_passed = all(self.function_results)
        return norm_passed, fns_passed


# --- the test runner
# ---------------------------------------------------------------


def run_tests(
    entry: Entry,
    dir_name: str,
    piscine: bool,
    runner_checks: RunnerChecks,
    rush00_precheck_ok: bool,
    run_options: "RunOptions",
) -> TestOutcome:
    """Run entry's runner and the shared contracts; a raised exception becomes
    CRASH."""
    # run_func is student-controlled code and test code alike - either
    # side can raise (a harness that isn't defensive about malformed
    # program output, e.g. tests/C12/ex15, or a genuine bug in the test
    # itself). Uncaught, that exception used to kill the whole process,
    # silently leaving every later exercise ungraded with no indication
    # why. Catch it, report it plainly, and let the existing priority
    # ladder below fold it in like any other failure.
    crashed = unavailable = inconclusive = False
    note = ''
    tests_passed = False
    python_verdicts.reset()
    summaries_before = result_lines.SUMMARIES_PRINTED
    unit = os.path.splitext(os.path.basename(entry.path))[0]
    with function_report(
        unit,
        enabled=entry.path.endswith(".c") and dir_name.lower() != "rush00",
    ) as group:
        try:
            implementation_available = (
                dir_name.lower() != "libft"
                or not entry.path.endswith(".c")
                or check_student_definition(entry.path, unit)
            )
            if implementation_available:
                runner_passed = _run_runner(
                    entry,
                    dir_name,
                    runner_checks,
                    rush00_precheck_ok,
                    run_options,
                )
                # The contracts run even after a failed runner: their cases are
                # shown.
                contracts_passed = _run_contracts(entry)
                tests_passed = runner_passed and contracts_passed
            if group is not None:
                group.success = tests_passed
        except TestInconclusive as exc:
            unavailable = inconclusive = tests_passed = True
            note = str(exc)
            _report_inconclusive(exc, group)
        except TestUnavailable as exc:
            unavailable = True
            _report_unavailable(exc, group)
        except Exception as exc:
            crashed, tests_passed = True, False
            _report_crash(exc, group)

    # A header, Makefile or script whose harness did not build returns
    # before printing its summary (only .c units have a grouped one):
    # close the block as any other unit does.
    if (
        piscine
        and group is None
        and dir_name.lower() != "rush00"
        and not tests_passed
        and not unavailable
        and not crashed
        and result_lines.SUMMARIES_PRINTED == summaries_before
    ):
        result_lines.print_exercise_result(entry.path, 0, 0)
    return TestOutcome(
        tests_passed, crashed, unavailable, inconclusive,
        result_lines.SUMMARIES_PRINTED != summaries_before, note,
    )


def _run_runner(entry: Entry, dir_name: str, runner_checks: RunnerChecks,
                rush00_precheck_ok: bool, run_options: "RunOptions") -> bool:
    """Call run_func with what its options say it checks itself."""
    run_func = entry.run_func
    # an entry without a runner is TODO: it never gets here
    assert run_func is not None
    skip_norm, skip_fn = run_options.skip_norm, run_options.skip_fn
    norm_check = None if skip_norm else runner_checks.check_norm
    if dir_name.lower() == "rush00":
        # rush00 prints its own summary block instead of using the
        # generic one, so it's the only run_func that has to be told
        # the precheck verdict - otherwise a norm/forbidden failure
        # here is computed and then discarded. See run_C_rush00.
        #
        # Everything that can stop the status being OK/KO belongs in
        # it. Leaving out the extra-files verdict and the --skip-*
        # bypass printed rush00's own "Status: PASSED" followed by
        # the generic "FAILED" or "UNKNOWN" - two contradicting
        # verdicts, the first of which was the one a reader saw.
        return run_func(entry.path, precheck_ok=rush00_precheck_ok)
    if entry.options.get("runner_checks_functions"):
        return run_func(
            entry.path,
            norm_check=norm_check,
            function_check=None if skip_fn else runner_checks.check_functions,
        )
    if entry.options.get("runner_checks_norm"):
        return run_func(
            entry.path, check_symbols=not skip_fn, norm_check=norm_check
        )
    if entry.options.get("runner_checks_symbols"):
        return run_func(entry.path, check_symbols=not skip_fn)
    return run_func(entry.path)


def _run_contracts(entry: Entry) -> bool:
    """The shared Piscine boundary, NULL and allocation campaigns; a runtime
    issue fails."""
    boundary_passed = run_boundary_contracts(entry.contract_module, entry.path)
    null_passed = run_null_contracts(
        entry.contract_module, entry.path, entry.options
    )
    memory_passed = run_memory_contracts(
        entry.contract_module, entry.path, entry.options
    )
    return (
        boundary_passed
        and null_passed
        and memory_passed
        and not RUNTIME_ISSUES
    )


def _report_inconclusive(
    exc: TestInconclusive, group: Optional[Group]
) -> None:
    """Record an inconclusive finding: every case passed but one had no
    verdict.
    """
    # Every case ran and none failed; one finding has no verdict.
    # Its case is already shown; the explanation follows the status.
    if group is not None:
        group.success = True
        group.inconclusive = True
    record_problem('inconclusive', str(exc))


def _report_unavailable(exc: TestUnavailable, group: Optional[Group]) -> None:
    """Record and print a test the environment could not run."""
    if group is not None:
        group.unavailable = True
    record_problem('environment', str(exc))
    # A failed or undecided case already ends with its own gap.
    if not take_fail_gap():
        print()
    console.print(f'Test unavailable: {exc}', style='yellow', markup=False)


def _report_crash(exc: Exception, group: Optional[Group]) -> None:
    """Mark the group failed and print the grader's own exception."""
    if group is not None:
        group.success = False
    console.print(
        f"[deep_pink2]Error: the test itself crashed "
        f"({type(exc).__name__}: {exc})[/deep_pink2]",
        highlight=False,
    )
    console.print(
        "[deep_pink2]This is a bug in claudenette's test for this "
        "exercise, not necessarily your submission.[/deep_pink2]"
    )
    print()
    traceback.print_exc()


# --- the status ladder
# -------------------------------------------------------------

class Verdicts(NamedTuple):
    """Every check's verdict for one entry, as the status ladder reads them."""
    files_passed: bool
    norm_passed: bool
    fns_passed: bool
    mypy_failed: bool
    # a --skip-* option left out a check this entry has
    bypassed: bool
    python_entry: bool


def entry_status(
    verdicts: Verdicts, outcome: TestOutcome, known_inconclusive: bool
) -> str:
    """The one status of an entry, by the documented priority:
    EXTRA FILES > NORM ERR (FLAKE8 ERR) > FORBIDDEN FN > MYPY ERR > CRASH >
    UNKNOWN > KO > SKIPPED > OK."""
    # Python modules: flake8 is their style check (FLAKE8 ERR, NORM ERR's rank)
    # and mypy, when the subject asks for it, outranks the behavior tests.
    if not verdicts.files_passed:
        return "EXTRA FILES"
    if not verdicts.norm_passed:
        return "FLAKE8 ERR" if verdicts.python_entry else "NORM ERR"
    if not verdicts.fns_passed:
        return "FORBIDDEN FN"
    if verdicts.python_entry and verdicts.mypy_failed:
        return "MYPY ERR"
    if outcome.crashed:
        return "CRASH"
    if outcome.unavailable and not (known_inconclusive and verdicts.bypassed):
        # A skipped check outranks an inconclusive one: SKIPPED, note kept.
        return "UNKNOWN"
    if not outcome.passed:
        return "KO"
    if verdicts.bypassed:
        # Everything that actually ran passed - but a check the student
        # asked to skip might not have. Reporting OK here would recreate
        # exactly the false-PASSED that preflight() exists to prevent,
        # so it gets its own status: not a failure, just not vouched for.
        return "SKIPPED"
    return "OK"
