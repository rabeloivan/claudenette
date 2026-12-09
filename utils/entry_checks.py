"""One mapping entry's checks, in grading order: extra files, the prechecks
(norm or flake8, allowed functions), the test runner with the shared contracts,
then the status ladder that folds them into one status. utils/grading.py calls
them per entry.
"""
import fnmatch
import glob
import os
import traceback
from types import ModuleType
from typing import TYPE_CHECKING, Callable, NamedTuple, Optional

from rich.console import Console

from tests import python_verdicts
from tests.libft.harness_runner import check_student_definition
from tests.memory_contracts import run_memory_contracts
from tests.null_contracts import run_null_contracts
from tests.piscine_boundaries import run_boundary_contracts
from utils import ui
from utils.extra_files import check_no_extra_files
from utils.functions import check_allowed_functions
from utils.norminette import check_norminette
from utils.reporting import Group, function_report, record_problem
from utils.runner import RUNTIME_ISSUES, TestInconclusive, TestUnavailable
from utils.spec import (
    MappingEntry,
    TestMap,
    TestSpec,
    source_module_of,
    turned_in_headers,
)
from utils.ui import BANNER_WIDTH

if TYPE_CHECKING:  # grading imports this module; the type only, for mypy
    from utils.grading import RunOptions

console = Console(width=BANNER_WIDTH)


class Entry(NamedTuple):
    """A mapping entry ready to grade: its key, its TestSpec fields and what it
    needs."""
    # the mapping key: a submission-relative file or directory
    path: str
    name: str
    run_func: Optional[Callable[..., bool]]
    allowed_fns: list
    options: dict
    contract_module: str        # the module whose shared contracts apply
    required_paths: list        # the key, then its source_files

    @classmethod
    def of(
        cls, path: str, mapping_entry: MappingEntry, module_name: str
    ) -> "Entry":
        """Build an Entry from a mapping key and its mapping entry."""
        name, run_func, allowed_fns, options = TestSpec.of(mapping_entry)
        required = list(
            dict.fromkeys([path] + options.get("source_files", []))
        )
        return cls(path, name, run_func, allowed_fns, options,
                   source_module_of(mapping_entry, module_name), required)

    def sources(self) -> list:
        """Return the source files the entry checks, its key by default."""
        sources: list = self.options.get("source_files", [self.path])
        return sources

    def compile_variants(self) -> list:
        """Return the flag sets the entry is compiled with, one per variant."""
        variants: list = self.options.get(
            "compile_variants", [self.options.get("compile_flags")]
        )
        return variants


class Prechecks(NamedTuple):
    """The style and allowed-function verdicts before the runner; bypassed when
    a --skip-* option left one of them out."""
    norm_passed: bool
    fns_passed: bool
    bypassed: bool


class TestOutcome(NamedTuple):
    """What the runner and the shared contracts concluded for one entry."""
    passed: bool
    crashed: bool
    unavailable: bool
    # unavailable only by a check with no established verdict
    inconclusive: bool
    # its output already ends with a PASS/FAIL block
    summary_printed: bool
    # why an inconclusive entry has no verdict (shown after the status)
    note: str = ''


# --- extra files
# -------------------------------------------------------------------


def extra_files_verdict(
    entry: Entry, root_turn_in: Optional[list[str]], skip_extra: bool
) -> tuple[bool, bool]:
    """(files passed, bypassed): the turn-in check of entry, or its
    --skip-extra bypass."""
    check_dir, allowed_set = _extra_files_scope(entry)
    # --skip-extra: the entry had this check, so it cannot be vouched for.
    bypassed = skip_extra and bool(root_turn_in or allowed_set)
    if skip_extra:
        return True, bypassed
    root_passed = check_no_extra_files(
        '.', root_turn_in, turn_in_files=[f'{top}/' for top in root_turn_in],
    ) if root_turn_in else True
    files_passed = (
        check_no_extra_files(
            check_dir,
            allowed_set,
            turn_in_files=entry.options.get('turn_in_files'),
            recursive=entry.options.get('recursive_extra_files', False),
        )
        if allowed_set
        else True
    )
    return root_passed and files_passed, bypassed


def _extra_files_scope(entry: Entry) -> tuple[str, Optional[list]]:
    """(directory checked, allowed patterns) for entry's extra-file check."""
    # "You must not leave any additional files..." applies regardless
    # of whether this exercise is C at all, so this check is entirely
    # independent of skip_precheck. Directory-keyed mappings (rush01's
    # "ex00", bsq's ".") have no single "the primary file" to default
    # to, so they rely entirely on an explicit allowed_files pattern
    # list; a file-keyed mapping always at least allows itself.
    extra_allowed_files = entry.options.get("allowed_files")
    if os.path.isdir(entry.path):
        return entry.path, extra_allowed_files
    check_dir = os.path.dirname(entry.path) or "."
    explicit = list(extra_allowed_files or [])
    own_name = os.path.basename(entry.path)
    # A file key implicitly allows itself, which is what makes the
    # check work for a Piscine exercise that declares no list at all.
    # Skip the prefix when the explicit list already matches the file:
    # libft's shared list covers every key through "ft_*.c", so
    # prepending added nothing except a different first entry per key -
    # which printed "allowed: Makefile, Makefile, ..." and, worse, made
    # 45 identical checks look distinct so none could be cached.
    if any(fnmatch.fnmatch(own_name, pattern) for pattern in explicit):
        return check_dir, explicit
    return check_dir, [own_name] + explicit


# --- prechecks
# ---------------------------------------------------------------------

def run_prechecks(entry: Entry, test_module: ModuleType, test_map: TestMap,
                  run_options: "RunOptions") -> Prechecks:
    """Norm (flake8 for Python) and allowed functions, as the entry's kind
    asks."""
    if entry.options.get("python_precheck"):
        # flake8 is the Python style check: --skip-flake8, not --skip-norm.
        norm_passed, fns_passed = test_module.check_prechecks(
            entry.required_paths,
            skip_norm=run_options.skip_flake8,
            skip_fn=run_options.skip_fn,
        )
        return Prechecks(
            norm_passed,
            fns_passed,
            run_options.skip_flake8 or run_options.skip_fn,
        )
    if entry.options.get("skip_precheck", False):
        # Norminette and "allowed functions" are C-specific concepts
        # (style rules, nm -u on a compiled object) - for an exercise
        # whose deliverable isn't C at all (a shell one-liner, a
        # filesystem artifact), running them isn't just unnecessary,
        # it's a category error, even though they happen to no-op
        # harmlessly rather than misfire. Neither check means anything
        # for these exercises, so skip both entirely instead of relying
        # on the no-op.
        return Prechecks(True, True, False)
    return _c_prechecks(
        entry, test_map, run_options.skip_norm, run_options.skip_fn
    )


def _c_prechecks(
    entry: Entry, test_map: dict, skip_norm: bool, skip_fn: bool
) -> Prechecks:
    """Run the C prechecks of an entry: norminette and allowed functions."""
    # skip_precheck means "this check doesn't apply here"; --skip-norm
    # / --skip-fn mean "it applies but the student chose not to run
    # it". Only the second is dishonest to report as a plain OK, so
    # only the second sets checks_bypassed - see the ladder below.
    #
    # A key that is neither C source nor a directory of it - the
    # Makefile of C10, C11 ex05 and rush02, C09's libft_creator.sh -
    # has no norm and no symbols of its own; each of those tests runs
    # norminette and nm on the sources itself. Handing the Makefile to
    # norminette only ever worked by accident: every version prints
    # "'Makefile' is not valid C or C header file", 3.3.59 exited 0 on
    # it, and 3.3.60 exits 1 - which made every one of those exercises
    # NORM ERR on a fresh install. skip_precheck would be the wrong
    # fix: it also tells preflight() the module needs no toolchain,
    # and these tests do need norminette, cc and nm for their sources.
    key_is_source = (
        bool(entry.options.get("source_files"))
        or os.path.isdir(entry.path)
        or entry.path.endswith((".c", ".h"))
    )
    # Shown in the same stage; their verdicts count later, where the
    # runner checks them again from the cache.
    display_sources = sorted(
        {
            path
            for pattern in entry.options.get("display_sources", ())
            for path in glob.glob(
                os.path.join(os.path.dirname(entry.path), pattern)
            )
        }
    )
    norm_passed = _norm_precheck(
        entry, test_map, skip_norm, key_is_source, display_sources
    )
    fns_passed = _function_precheck(
        entry, skip_fn, key_is_source, display_sources
    )
    return Prechecks(norm_passed, fns_passed, skip_norm or skip_fn)


def _norm_precheck(
    entry: Entry,
    test_map: TestMap,
    skip_norm: bool,
    key_is_source: bool,
    display_sources: list,
) -> bool:
    """Run norminette on an entry's sources unless skipped or not C."""
    rules = entry.options.get("norm_rules")
    norm_passed = True
    if not (
        skip_norm
        or not key_is_source
        or entry.options.get("runner_checks_norm")
    ):
        for source in entry.sources():
            norm_passed = (
                check_norminette(source, extra_rules=rules) and norm_passed
            )
    if (
        not skip_norm
        and not os.path.isdir(entry.path)
        and not entry.options.get("source_files")
    ):
        for header in turned_in_headers(entry.path, test_map):
            norm_passed = (
                check_norminette(header, extra_rules=rules) and norm_passed
            )
    if not skip_norm and key_is_source:
        for source in display_sources:
            check_norminette(source, extra_rules=rules)
    return norm_passed


def _function_precheck(entry: Entry, skip_fn: bool, key_is_source: bool,
                       display_sources: list) -> bool:
    """Check the functions an entry's sources call against its allowlist."""
    options = entry.options
    if (skip_fn or not key_is_source or options.get("runner_checks_symbols")
            or options.get("runner_checks_functions")):
        return True
    fns_passed = True
    for variant_index, flags in enumerate(entry.compile_variants()):
        for source in entry.sources():
            fns_passed = check_allowed_functions(
                source, entry.allowed_fns, extra_flags=flags,
                strict_symbols=options.get("strict_symbols"),
                announce=variant_index == 0,
            ) and fns_passed
    for source in display_sources:
        check_allowed_functions(source, entry.allowed_fns,
                                strict_symbols=options.get("strict_symbols"))
    return fns_passed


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
    summaries_before = ui.SUMMARIES_PRINTED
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
        and ui.SUMMARIES_PRINTED == summaries_before
    ):
        ui.print_exercise_result(entry.path, 0, 0)
    return TestOutcome(tests_passed, crashed, unavailable, inconclusive,
                       ui.SUMMARIES_PRINTED != summaries_before, note)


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
