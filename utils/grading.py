"""Grade the selected entries in order and print the summary: the run itself.

utils/cli.py decides what runs (options, filters, refusals, preflight); this
module walks the entries - each one's checks live in utils/entry_checks.py -
and folds their statuses into the score and status.
"""
import os
import time
from types import ModuleType
from typing import NamedTuple, Optional

from rich.console import Console

from tests import python_verdicts
from tests.piscine_presentation import PiscinePresentation
from utils.compiler import set_linked_sources
from utils.entry_checks import RunnerChecks, Verdicts, entry_status, run_tests
from utils.entry_types import Entry
from utils.prechecks import extra_files_verdict, run_prechecks
from utils.projects import output_layout
from utils.reporting import (
    exercise_report,
    finish_compact_report,
    start_compact_report,
)
from utils.spec import TestMap, entry_options, source_module_of
from utils.summary import Summary, print_final_summary
from utils.ui import BANNER_WIDTH

console = Console(width=BANNER_WIDTH)

# Printed after the trailer: the preview line only for a module whose package
# sets PREVIEW = True, the report line for every module.
PREVIEW_NOTICE = (
    "Preview module: not yet checked against a real submission, so a KO may be"
    " our mistake."
)
REPORT_LINE = (
    "Wrong result? Report it: github.com/rabeloivan/claudenette/issues"
)
TRAILER = (
    "Claudenette is a test automation tool. Its score is not an official"
    " Moulinette grade."
)


class GradeResult(NamedTuple):
    """What a run concluded: the Status word and what the summary listed."""
    status: str
    entries: list   # (display name, status, is bonus), in grading order
    advisories: list
    notes: list
    summary: Summary    # the score block, for --format json


class RunOptions(NamedTuple):
    """The command-line choices grading reads (utils/cli.py parses them)."""
    compact: bool = False
    skip_norm: bool = False
    skip_fn: bool = False
    skip_flake8: bool = False
    skip_mypy: bool = False
    skip_extra: bool = False


def grade(
    test_map: TestMap,
    test_module: ModuleType,
    dir_name: str,
    display_name: str,
    sorted_paths: list[str],
    root_turn_in: Optional[list[str]],
    piscine: bool,
    piscine_module: str,
    run_options: RunOptions,
) -> GradeResult:
    """Grade sorted_paths of test_map and print the summary; returns a
    GradeResult."""
    console.print(
        f"[sea_green2]"
        f"{'Generating test for ' + display_name + '...':^{BANNER_WIDTH}s}"
        f"[/sea_green2]",
        highlight=False,
    )
    print()
    start_time = time.time()
    run = GradingRun(
        test_map, test_module, dir_name, root_turn_in, piscine, run_options
    )
    run.grade_entries(sorted_paths, piscine_module)
    advisories = run.print_advisories()
    run.print_bypass_warning()
    shown = run.final_summary()
    print_trailer(
        time.time() - start_time, getattr(test_module, "PREVIEW", False)
    )
    return GradeResult(
        shown.status,
        run.listed_entries(),
        list(advisories),
        list(run.inconclusive_notes),
        shown,
    )


def print_trailer(elapsed: float, preview: bool) -> None:
    """Print the elapsed time, the trailer and, for a Preview, its notice."""
    console.print(
        "\n[bright_black]Test completed. Total elapsed time:"
        f" {elapsed:.2f}s.[/bright_black]",
        highlight=False,
    )
    console.print(
        f"\n[orange3]{TRAILER:^{BANNER_WIDTH}s}[/orange3]", highlight=False
    )
    for line in (PREVIEW_NOTICE, REPORT_LINE) if preview else (REPORT_LINE,):
        console.print(
            f"[orange3]{line:^{BANNER_WIDTH}s}[/orange3]", highlight=False
        )


class GradingRun:
    """One run's state across its entries: the statuses so far and what the
    summary needs."""

    def __init__(
        self,
        test_map: TestMap,
        test_module: ModuleType,
        dir_name: str,
        root_turn_in: Optional[list[str]],
        piscine: bool,
        run_options: RunOptions,
    ) -> None:
        """Hold one grading run: its mapping, module, options and results."""
        self.test_map = test_map
        self.test_module = test_module
        self.dir_name = dir_name
        self.root_turn_in = root_turn_in
        self.piscine = piscine
        self.options = run_options
        self.results: list[tuple[str, str]] = []
        # Display names of any separately evaluated entries, kept out of the
        # mandatory score streak. Libft 19.3 has no such entries.
        self.bonus_names: set = set()
        self.inconclusive_entries: set = set()
        self.inconclusive_notes: list[str] = []
        self.bonus_blocked = False
        # What rush00 was told - see rush00_printed_own_summary below.
        self.rush00_precheck_ok = False
        self.last_was_grouped = False
        # Whether the last unit's output already ends with a blank line (a
        # PASS/FAIL summary, Missing file, not implemented): the notes then add
        # no second one.
        self.last_block_gap = False
        self.display_names: dict = {}

    @property
    def is_rush00(self) -> bool:
        """Whether the submission directory is rush00."""
        return self.dir_name.lower() == "rush00"

    # --- the entries
    # ---------------------------------------------------------------

    def grade_entries(
        self, sorted_paths: list[str], piscine_module: str
    ) -> None:
        """Grade every selected mapping entry in order and record each
        status.
        """
        # Reloaded entries present themselves as the Piscine module their test
        # comes from.
        presenters = (
            {
                path: PiscinePresentation(
                    source_module_of(self.test_map[path], piscine_module),
                    path,
                    entry_options(self.test_map[path]).get(
                        'presentation_name'
                    ),
                )
                for path in sorted_paths
            }
            if self.piscine
            else {}
        )
        self.display_names = {self.test_map[path][0]: presenter.name
                              for path, presenter in presenters.items()}
        if self.options.compact:
            start_compact_report(
                [
                    self.display_names.get(
                        self.test_map[path][0], self.test_map[path][0]
                    )
                    for path in sorted_paths
                ]
            )
        for path in sorted_paths:
            with exercise_report(
                lambda: self.results[-1],
                compact=self.options.compact,
                concise=True,
                presenter=presenters.get(path),
                stages=output_layout(self.test_module.__name__),
            ):
                self.grade_entry(path)
        if self.options.compact:
            finish_compact_report()

    def grade_entry(self, path: str) -> None:
        """Grade one mapping entry and record its status."""
        entry = Entry.of(
            path, self.test_map[path], self.test_module.__name__.split(".")[-1]
        )
        set_linked_sources(entry.options.get("link_sources", ()))
        if entry.options.get("bonus", False):
            self.bonus_names.add(entry.name)
        if self.bonus_blocked_by_mandatory(entry):
            return
        # TODO is checked BEFORE the file-exists test on purpose. An exercise
        # claudenette has no test for can't be graded whether the student
        # turned it in or not, and checking existence first would report the
        # grader's own gap as "Missing file: ..." - blaming the student for
        # something they may well have done. TODO is the honest status, and
        # it's the only way that branch is reachable at all for an exercise
        # whose deliverable isn't present.
        if entry.run_func is None:
            self.record_without_running(
                entry.name,
                "TODO",
                f"[yellow]Test for {path} not implemented yet.[/yellow]",
            )
            return
        nothing_message = self.nothing_turned_in(entry)
        if nothing_message:
            self.record_without_running(entry.name, "ABSENT", nothing_message)
            return
        self.last_was_grouped = False
        console.print("-" * BANNER_WIDTH, style="bright_black")
        print()
        self.results.append((entry.name, self.check_and_run(entry)))

    def bonus_blocked_by_mandatory(self, entry: Entry) -> bool:
        """A bonus that requires a complete mandatory pass, without one: KO or
        UNKNOWN."""
        # SKIPPED counts as complete here: every check that ran passed, and
        # the user chose --skip-norm/--skip-fn knowing the risk. The bonus
        # is still graded but awards no points (see print_final_summary).
        mandatory = [
            status
            for name, status in self.results
            if name not in self.bonus_names
        ]
        # An entry UNKNOWN only by an inconclusive check passed every graded
        # case.
        if not entry.options.get("requires_mandatory") or not any(
            status not in ("OK", "SKIPPED")
            and name not in self.inconclusive_entries
            for name, status in self.results
            if name not in self.bonus_names
        ):
            return False
        if not self.bonus_blocked:
            console.print(
                "[bright_black]Bonus requires a complete mandatory"
                " pass.[/bright_black]"
            )
        self.bonus_blocked = True
        # A mandatory part that could not be checked (UNKNOWN) says
        # nothing against the bonus: it is unknown too, not KO.
        unchecked = all(
            status in ("OK", "SKIPPED", "UNKNOWN") for status in mandatory
        )
        self.results.append((entry.name, "UNKNOWN" if unchecked else "KO"))
        self.last_block_gap = False
        return True

    @staticmethod
    def nothing_turned_in(entry: Entry) -> str:
        """The message for an entry with nothing to grade, or "" when it has
        files."""
        missing_paths = [
            path for path in entry.required_paths if not os.path.exists(path)
        ]
        if missing_paths:
            return (
                "[deep_pink2]Missing file:"
                f" {', '.join(missing_paths)}[/deep_pink2]"
            )
        # A directory key holding nothing but .git (an empty repository root,
        # say) turned nothing in: ABSENT, not the linter's verdict on no files.
        if os.path.isdir(entry.path) and not [
            name for name in os.listdir(entry.path) if name != ".git"
        ]:
            shown = (
                os.path.basename(os.getcwd())
                if entry.path == "."
                else entry.path
            )
            return (
                f"[deep_pink2]Nothing turned in: {shown} is empty[/deep_pink2]"
            )
        return ""

    def record_without_running(
        self, name: str, status: str, message: str
    ) -> None:
        """TODO and ABSENT: one line, grouped with the units around it."""
        if not self.last_was_grouped:
            console.print("-" * BANNER_WIDTH, style="bright_black")
            print()
        console.print(message)
        self.results.append((name, status))
        print()
        self.last_was_grouped = True
        self.last_block_gap = True

    def check_and_run(self, entry: Entry) -> str:
        """Extra files, prechecks, then the runner: the entry's status."""
        options = self.options
        files_passed, extra_bypassed = extra_files_verdict(
            entry, self.root_turn_in, options.skip_extra
        )
        prechecks = run_prechecks(
            entry, self.test_module, self.test_map, options
        )
        rush00_precheck_ok = (
            files_passed
            and prechecks.norm_passed
            and prechecks.fns_passed
            and not prechecks.bypassed
            and not extra_bypassed
        )
        if self.is_rush00:
            self.rush00_precheck_ok = rush00_precheck_ok
        runner_checks = RunnerChecks(entry)
        outcome = run_tests(entry, self.dir_name, self.piscine, runner_checks,
                            rush00_precheck_ok, options)
        self.last_block_gap = outcome.summary_printed
        if outcome.inconclusive:
            self.inconclusive_entries.add(entry.name)
            self.inconclusive_notes.append(outcome.note)
        norm_passed, fns_passed = runner_checks.settle(
            prechecks, options.skip_norm, options.skip_fn
        )
        # A check skipped by --skip-extra or --skip-mypy where this entry had
        # it.
        bypassed = (
            prechecks.bypassed
            or extra_bypassed
            or python_verdicts.mypy_skipped()
        )
        verdicts = Verdicts(
            files_passed,
            norm_passed,
            fns_passed,
            python_verdicts.mypy_failed(),
            bypassed,
            bool(entry.options.get("python_precheck")),
        )
        return entry_status(
            verdicts, outcome, entry.name in self.inconclusive_entries
        )

    # --- the summary
    # ---------------------------------------------------------------

    def print_advisories(self) -> list:
        """Print the module's advisories above the score, which they
        never change.
        """
        # Advisories: requirements a module can check but that don't decide the
        # grade - a program cannot judge what libft's README.md says.
        # They print right above the score, in the same yellow as the warnings
        # below, and never touch it. A module opts in with get_advisories(),
        # which runs with the student's directory as cwd, like get_mapping().
        get_advisories = getattr(self.test_module, "get_advisories", None)
        advisories = get_advisories() if callable(get_advisories) else []
        if advisories:
            if self.options.compact or not self.last_block_gap:
                print()
            for line in advisories:
                console.print(
                    f"[yellow]Note: {line}[/yellow]", highlight=False
                )
        return advisories

    def print_bypass_warning(self) -> None:
        """Warn above the score which checks the run bypassed."""
        # Right above the score, where it can't be missed - the whole point of
        # SKIPPED is that the student knows this run doesn't predict the real
        # moulinette.
        options = self.options
        bypassed = [f"{what} ({flag})" for flag, what, given in (
            ("--skip-norm", "norminette", options.skip_norm),
            ("--skip-flake8", "flake8", options.skip_flake8),
            ("--skip-mypy", "mypy", options.skip_mypy),
            ("--skip-fn", "allowed functions", options.skip_fn),
            ("--skip-extra", "extra files", options.skip_extra)) if given]
        if not bypassed:
            return
        print()
        console.print(
            f"[yellow]Warning: did not check {', '.join(bypassed)}.[/yellow]"
        )
        console.print(
            "[yellow]Exercises marked SKIPPED passed the checks that ran, but"
            " this score does not[/yellow]"
        )
        console.print("[yellow]predict the real moulinette.[/yellow]")

    def rush00_printed_own_summary(self) -> bool:
        """Whether rush00 printed its own multi-variant summary."""
        # rush00 prints its own multi-variant Result/Final score/Status block
        # inline (see run_C_rush00) since its real grading - a per-team random
        # draw across 5 variants with a >100% bonus mechanic - doesn't fit the
        # generic one-name-per-mapping-key summary below.
        #
        # It prints that block exactly when it was handed a clean precheck and
        # ran to the end - so this asks what it was told rather than reading it
        # back from the status. The status alone was wrong once: with a check
        # bypassed and a variant failing, KO outranks SKIPPED, rush00 had been
        # told to stay quiet, and neither summary printed - no Result, no
        # Status. ABSENT and TODO never call run_func, and CRASH raised before
        # the block; EXTRA FILES / NORM ERR / FORBIDDEN FN / SKIPPED all mean
        # it was told to stay quiet, so the generic summary reports the real
        # verdict instead of a misleading "125% PASSED".
        return bool(self.is_rush00 and self.rush00_precheck_ok and self.results
                    and self.results[0][1] in ("OK", "KO"))

    def final_summary(self) -> Summary:
        """Print the summary (unless rush00 printed its own) and return what it
        showed."""
        if self.rush00_printed_own_summary():
            # run_C_rush00 returns score > 0, the same test its Status uses.
            status = "PASSED" if self.results[0][1] == "OK" else "FAILED"
            get_summary = getattr(self.test_module, "get_summary", None)
            own = get_summary() if callable(get_summary) else None
            return Summary(status, own.score if own is not None else None, "%")
        visible_results = [
            (self.display_names.get(name, name), result)
            for name, result in self.results
        ]
        shown = print_final_summary(
            visible_results,
            bonus_names=self.bonus_names,
            compact=self.options.compact,
            score_unit='%' if self.is_rush00 else '/100',
            inconclusive_entries=frozenset(self.inconclusive_entries),
        )
        if self.inconclusive_notes:
            print()
        for note in self.inconclusive_notes:
            console.print(f"[yellow]Note: {note}[/yellow]", highlight=False)
        return shown

    def listed_entries(self) -> list:
        """(display name, status, is bonus) per graded entry, for --format
        json."""
        return [
            (
                self.display_names.get(name, name),
                result,
                name in self.bonus_names,
            )
            for name, result in self.results
        ]
