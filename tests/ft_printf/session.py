"""Grading one part of ft_printf in a scratch directory, stage by stage:
submission checks, the cases against printf, write errors, allocation
tracking and va_list cleanup."""
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, Callable, Optional

from utils.compiler import compile_source
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_fail,
    print_test_pass,
    print_test_section,
    print_test_stage,
)
from .build import copy_project, source_files_ok
from .cases import Case, describe, mandatory_cases, sign_cases, width_cases
from .execution import judge, run_harness
from .presentation import case_title, result_presentation
from .submission import (
    file_scope_variables,
    header,
    makefile,
    norm,
    symbols,
    write_cases,
)
from .va_cleanup import check_va_cleanup

HERE = Path(__file__).resolve().parent


class PrintfSession:
    """One part of ft_printf graded in the scratch directory temp."""

    def __init__(self, root: Path, part: str, temp: Path) -> None:
        """Copy the project into temp; nothing is graded yet."""
        self.root = root
        self.part = part
        self.temp = temp
        self.total = self.passed = 0
        self.project = copy_project(root, temp / 'project')
        self.cases: list[Case] = []
        self.binary = temp / 'ft_printf_test'
        self.memory_binary = temp / 'ft_printf_memory'
        self.flags = ['-Wall', '-Wextra', '-Werror', '-I', str(temp)]
        self.output_lengths: dict[int, int] = {}
        self.clean_runs: set[tuple[int, str, int]] = set()
        self.selected: list[int] = []
        self.late_cases: list[int] = []
        self.allocation_failures: list[tuple[int, int]] = []

    def check(self, success: bool, description: str, actual: str = '',
              presentation: Optional[CasePresentation] = None) -> bool:
        """Count and print one case."""
        self.total += 1
        if success:
            self.passed += 1
            print_test_pass(self.total, description,
                            presentation=presentation)
        else:
            if presentation is not None:
                presentation = replace(
                    presentation,
                    expected=presentation.expected or description,
                    actual=presentation.actual or actual or 'check failed',
                )
            print_test_fail(
                self.total,
                description,
                actual=actual or 'check failed',
                presentation=presentation,
            )
        return success

    def grade(self, check_symbols: bool, name: str,
              norm_check: Optional[Callable[[str], Any]]) -> bool:
        """Run every stage; return whether the harness binaries built."""
        if self.part == 'mandatory':
            source_files_ok(self.root, partial(
                self.check, presentation=CasePresentation(
                    'Submission files', 'match permitted file types')))
        norm_stage = norm(self.root, self.part, norm_check,
                          self.passed == self.total)
        archive = makefile(self.project, self.part, self.check, norm_stage)
        if check_symbols and archive.is_file():
            symbols(archive, self.check)
        header(self.temp, self.project, self.check)
        file_scope_variables(self.project, self.part, self.check)
        self.cases = {
            'mandatory': mandatory_cases,
            'width': width_cases,
            'signs': sign_cases,
        }[self.part]()
        write_cases(self.temp, self.cases)
        sources = [str(HERE / 'harness.c'), str(archive)]
        print_test_stage(blank_before=True, reset_index=False)
        built = compile_source(sources, str(self.binary), self.flags,
                               announce=False)
        if built:
            print_command_execution(name + '_test')
            self.output_and_errors()
            memory_built = self.allocation_tracking(archive)
            built = built and memory_built
            if built:
                self.va_cleanup()
        return built

    def execute(
        self,
        case_id: int,
        binary: Optional[Path] = None,
        mode: str = 'normal',
        failure: int = -1,
        repeats: int = 1,
    ) -> tuple[bool, int, str, CasePresentation]:
        """Run one case of the harness; return its verdict, length and
        presentation."""
        binary = self.binary if binary is None else binary
        cases = self.cases
        run, error, diagnostic = run_harness(binary, self.temp, case_id,
                                             mode, failure, repeats)
        if run is None:
            return (
                False,
                0,
                diagnostic,
                CasePresentation(
                    case_title(cases[case_id]),
                    call=describe(cases[case_id]),
                    actual=diagnostic,
                ),
            )
        if mode == 'normal' and failure < 0 and run.clean_exit:
            self.output_lengths[case_id] = run.expected_return
        valid, problems, diagnostic = judge(run, mode, failure)
        presentation = result_presentation(
            cases[case_id],
            run.actual,
            run.expected,
            run.actual_return,
            run.expected_return,
            run.live,
            mode,
            failure,
            run.attempts,
            problems,
            tracked=binary.name == 'ft_printf_memory',
        )
        if error:
            presentation = replace(
                presentation,
                details=presentation.details + (('Runtime', error),),
            )
        if valid:
            self.clean_runs.add((case_id, mode, failure))
        return valid, run.attempts, error or diagnostic, presentation

    def output_and_errors(self) -> None:
        """Every case, repeated calls, then write errors."""
        cases, check = self.cases, self.check
        print_test_section('Output and return values')
        for index, case in enumerate(cases):
            valid, _, diagnostic, presentation = self.execute(index)
            description = describe(case) + (
                ' ' + diagnostic
                if valid
                else ' emits the expected bytes and return count'
            )
            check(valid, description, diagnostic, presentation)
        # Repeated calls catch retained parser and count state.
        selected = self.selected = list(
            dict.fromkeys([0, len(cases) // 2, len(cases) - 1])
        )
        print_test_section('Repeated calls')
        for index in selected:
            valid, _, diagnostic, presentation = self.execute(index,
                                                              repeats=3)
            check(
                valid,
                describe(cases[index])
                + ' works on three consecutive calls',
                diagnostic,
                replace(
                    presentation,
                    title=presentation.title
                    + ' — three consecutive calls',
                    result='',
                ),
            )
        print_test_section('Write errors')
        for index in selected:
            if not cases[index].format:
                continue
            valid, _, diagnostic, presentation = self.execute(
                index, mode='write_error'
            )
            check(
                valid,
                describe(cases[index])
                + ' returns a negative value when stdout is closed',
                diagnostic,
                presentation,
            )
        late_cases = [
            index
            for index in range(len(cases))
            if self.output_lengths.get(index, 0) > 1
        ]
        late_cases = self.late_cases = (
            late_cases[::max(1, len(late_cases) // 3)][:3]
        )
        for index in late_cases:
            valid, _, diagnostic, presentation = self.execute(
                index, mode='late_write_error'
            )
            check(
                valid,
                describe(cases[index])
                + ' reports a write error after partial output',
                diagnostic,
                presentation,
            )

    def allocation_tracking(self, archive: Path) -> bool:
        """Small cases under the allocation tracker; return whether its
        binary built."""
        cases = self.cases
        memory_built = compile_source(
            [
                str(HERE / 'harness.c'),
                str(HERE.parent / 'free_tracker.c'),
                str(archive),
            ],
            str(self.memory_binary),
            self.flags + ['-DPF_TRACK_MEMORY'],
            announce=False,
        )
        if memory_built:
            print_test_section('Allocation tracking')
            # Small representative formats leave the finite tracker arena
            # ample room.
            memory_cases = [
                i
                for i, case in enumerate(cases)
                if len(case.format) <= 100
                and (case.string_size or 0) <= 100
                and all(len(arg) <= 100 for arg in case.arguments)
            ]
            stride = max(1, len(memory_cases) // 12)
            memory_cases = list(
                dict.fromkeys(memory_cases[::stride] + self.selected)
            )
            for index in memory_cases:
                if (
                    len(cases[index].format) > 100
                    or (cases[index].string_size or 0) > 100
                ):
                    continue
                self.allocation_failures += self.memory_case(index)
        return memory_built

    def memory_case(self, index: int) -> list[tuple[int, int]]:
        """One case under allocation tracking: output and memory, both
        write errors, then every allocation failure. Returns the (case,
        failure) pairs it ran."""
        cases, check, binary = self.cases, self.check, self.memory_binary
        valid, attempts, diagnostic, presentation = self.execute(
            index, binary=binary
        )
        check(
            valid,
            describe(cases[index])
            + ' checks output, return count and temporary memory',
            diagnostic,
            presentation,
        )
        if cases[index].format:
            error_ok, _, error_detail, presentation = self.execute(
                index, binary=binary, mode='write_error'
            )
            check(
                error_ok,
                describe(cases[index])
                + ' reports a write error when stdout is closed '
                '(allocation tracking enabled)',
                error_detail,
                presentation,
            )
        if self.output_lengths.get(index, 0) > 1:
            error_ok, _, error_detail, presentation = self.execute(
                index, binary=binary, mode='late_write_error'
            )
            check(
                error_ok,
                describe(cases[index])
                + ' reports a write error after partial output '
                '(allocation tracking enabled)',
                error_detail,
                presentation,
            )
        if not valid:
            return []
        failures = []
        for failure in range(attempts):
            failures.append((index, failure))
            valid, _, diagnostic, presentation = self.execute(
                index, binary=binary, failure=failure
            )
            check(
                valid,
                describe(cases[index])
                + f' handles allocation failure {failure + 1} and'
                ' frees temporary memory',
                diagnostic,
                presentation,
            )
        return failures

    def clean(self, mode: str, entries: list[tuple[int, int]]
              ) -> list[tuple[int, int]]:
        """Return the entries whose call ran cleanly in mode."""
        return [
            entry
            for entry in entries
            if (entry[0], mode, entry[1]) in self.clean_runs
        ]

    def va_cleanup(self) -> None:
        """va_list balance on every call that already ran cleanly: a call
        that failed keeps its own diagnosis, not a va_list one."""
        clean, cases = self.clean, self.cases
        check_va_cleanup(
            self.root,
            self.temp,
            self.part,
            self.flags,
            cases,
            [
                (
                    'Normal calls',
                    'normal',
                    clean(
                        'normal',
                        [(index, -1) for index in range(len(cases))],
                    ),
                ),
                (
                    'Closed stdout',
                    'write_error',
                    clean(
                        'write_error',
                        [(index, -1) for index in self.selected],
                    ),
                ),
                (
                    'Failure after partial output',
                    'late_write_error',
                    clean(
                        'late_write_error',
                        [(index, -1) for index in self.late_cases],
                    ),
                ),
                (
                    'Allocation failures',
                    'normal',
                    clean('normal', self.allocation_failures),
                ),
            ],
            self.check,
            self.passed != self.total,
        )
