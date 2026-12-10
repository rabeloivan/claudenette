"""Grading codexion in a scratch directory, stage by stage: the build and
source checks, invalid arguments, simulations replayed against the rules,
allocation tracking and ThreadSanitizer."""
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from typing import Callable, Optional

from tests.case_kit import view_check_factory
from tests.source_globals import globals_check
from utils.reporting import current_group, grouped_norm_report
from utils.runner import run_test_case
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_section,
    print_test_stage,
    print_test_unknown,
)
from .build import ALLOWED, check_build, copy_project, external_calls
from .cases import INSTRUMENTED, INVALID, SIMULATIONS, Simulation
from .latency import Latency, settle
from .model import LINE
from .execution import (
    emulated,
    instrumented_build,
    judge,
    simulate,
    summary,
    tsan_simulate,
)

HERE = Path(__file__).resolve().parent
BUILD_VIEWS = {
    'make builds executable codexion': (
        'Default target',
        'codexion created',
    ),
    'compile commands use -Wall, -Wextra, -Werror and -pthread': (
        'Compilation flags',
        '-Wall -Wextra -Werror -pthread',
    ),
    'the Makefile lists sources without wildcards': (
        'Source list',
        'no wildcard',
    ),
    'a second make does not relink codexion': (
        'Repeated make',
        'no unnecessary relinking',
    ),
    'make clean removes object files': ('clean — object files', 'removed'),
    'make clean preserves codexion': ('clean — executable', 'preserved'),
    'make fclean removes codexion': ('fclean', 'executable removed'),
    'make re builds codexion': ('re', 'codexion rebuilt'),
    'make all builds codexion': ('all', 'codexion created'),
    'make codexion builds codexion': (
        'Executable target',
        'codexion created',
    ),
    'executable external calls are authorized': (
        'External calls',
        'use permitted functions',
    ),
    'no global variables in the sources': ('Global variables', 'none'),
}


class CodexionSession:
    """codexion graded in the scratch directory temp."""

    def __init__(self, root: Path, temp: Path) -> None:
        """Copy the project into temp; nothing is graded yet."""
        self.root = root
        self.temp = temp
        self.counter = [0, 0]
        self.unavailable: list[str] = []
        self.noisy: list[str] = []
        self.timing = not emulated()
        if not self.timing:
            self.unavailable.append(
                'thread timing cannot be measured under CPU emulation'
            )
        self.check = view_check_factory(self.counter, BUILD_VIEWS)
        self.project = copy_project(root, temp / 'project')

    def grade(self, check_symbols: bool,
              norm_check: Optional[Callable[[str], object]]) -> bool:
        """Every stage; return False when codexion did not build."""
        binary = self.build(norm_check)
        if not binary.is_file():
            return False
        if check_symbols:
            print_test_stage(blank_before=True, reset_index=False)
            print_command_execution(
                'nm -u codexion (checking allowed functions: '
                + ', '.join(sorted(ALLOWED))
                + ')'
            )
            ok, message = external_calls(binary)
            self.check(ok, 'executable external calls are authorized',
                       message)
        print_test_stage(blank_before=True, reset_index=False)
        group = current_group()
        if group is not None:
            group.announced = False
        print_command_execution('codexion_test')
        print_test_section('Source requirements')
        try:
            ok, message = globals_check(self.project)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            ok, message = False, f'could not verify global variables: {exc}'
        self.check(ok, 'no global variables in the sources', message)
        self.invalid_arguments(binary)
        self.simulations(binary)
        self.memory()
        self.data_races()
        return True

    def build(self, norm_check: Optional[Callable[[str], object]]) -> Path:
        """Norminette, then the Makefile checks; return the binary's
        path."""
        root = self.root
        norm_stage = False
        if norm_check is not None:
            sources = [
                source
                for pattern in ('*.h', '*.c')
                for source in sorted(root.rglob(pattern))
                if '.git' not in source.parts
            ]
            norm_stage = bool(sources)
            if norm_stage:
                print_test_stage(reset_index=False)
                with grouped_norm_report(root):
                    for source in sources:
                        norm_check(str(source))
        if norm_stage:
            print_test_stage(blank_before=True, reset_index=False)
        else:
            print_test_stage(reset_index=False)
        print_command_execution('make (in a scratch copy of the sources)')
        print_test_section('Makefile checks')
        return check_build(self.project, self.check)

    def invalid_arguments(self, binary: Path) -> None:
        """Each invalid command line is rejected without a simulation."""
        print_test_section('Invalid arguments')
        for description, arguments in INVALID:
            output, error, code = run_test_case(
                str(binary), args=arguments, cwd=self.project, timeout=3
            )
            states = [line for line in output.splitlines() if LINE.match(line)]
            ok = (
                code >= 0
                and not states
                and (code != 0 or bool((output + error).strip()))
            )
            got = (
                f'exit {code}, stdout {output[:200]!r}, stderr {error[:200]!r}'
            )
            self.check(
                ok,
                f'rejects {description}',
                got,
                presentation=CasePresentation(
                    f'Rejects {description}',
                    'rejected without a simulation',
                    call=shlex.join(['./codexion', *arguments]),
                    expected=(
                        'an error (non-zero exit or a message) and no state'
                        ' line'
                    ),
                    actual=got,
                ),
            )

    def simulations(self, binary: Path) -> None:
        """Every simulation, its log replayed against the rules."""
        print_test_section('Simulations (log replayed against the rules)')
        latency = Latency(HERE / 'probe.c', self.temp)
        for simulation in SIMULATIONS:
            self.simulation(binary, simulation, latency)

    def simulation(self, binary: Path, simulation: Simulation,
                   latency: Latency) -> None:
        """One simulation, settled against the machine's own lateness."""
        counter, timing = self.counter, self.timing

        def run_once(
            simulation: Simulation = simulation,
        ) -> tuple[list[str], list[str], str]:
            """Run the simulation once; return its problems and output."""
            output, error, code = simulate(binary, simulation)
            return (
                *judge(simulation, output, error, code, timing),
                output,
            )

        settled = settle(run_once, latency, simulation.rules)
        call = shlex.join(['./codexion', *simulation.rules.argv()])
        expected = {
            'complete': 'every coder compiles the required times, '
            'no burnout, every rule kept',
            'burnout': 'one coder burns out on time, every rule kept',
            'either': 'every rule kept, the run ends',
        }[simulation.outcome]
        if settled.verdict == 'noisy':
            counter[0] += 1
            counter[1] += 1
            got = (
                f'{settled.problems[0]}; a reference program sleeping the'
                f' same times was itself up to {settled.machine_late} ms'
                ' late'
            )
            print_test_unknown(
                counter[1],
                simulation.description,
                presentation=CasePresentation(
                    simulation.description,
                    call=call,
                    expected=expected,
                    actual=got,
                ),
            )
            self.noisy.append(simulation.description)
            return
        ok = settled.verdict == 'ok'
        detail = (summary(simulation, settled.output) if ok
                  else '; '.join(settled.problems[:3]))
        if ok and settled.misses:
            detail += (
                f' (a timing miss on one run of {settled.attempts} was not'
                ' repeated)'
                if settled.misses == 1
                else (
                    f' (timing missed on {settled.misses} of'
                    f' {settled.attempts} runs while the machine itself'
                    ' was late)'
                    if settled.machine_late
                    else f' (timing missed on {settled.misses} of'
                    f' {settled.attempts} runs, then kept time)'
                )
            )
        self.check(
            ok,
            simulation.description + (f' — {detail}' if ok else ''),
            detail,
            presentation=CasePresentation(
                simulation.description,
                detail if ok else '',
                call=call,
                expected=expected,
                actual=detail,
            ),
        )

    def memory(self) -> None:
        """No allocation left live at exit, on an allocation tracking
        build."""
        temp = self.temp
        print_test_section('Memory (allocation tracking build)')
        tracker = temp / 'tracker.o'
        built = subprocess.run(
            [
                shutil.which('cc') or 'cc',
                '-c',
                str(HERE / 'tracker.c'),
                '-o',
                str(tracker),
                '-pthread',
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        binary_mem, message = (
            (None, built.stderr)
            if built.returncode
            else instrumented_build(
                self.root,
                temp,
                'memory',
                [],
                [
                    '-Dmalloc=h_cx_malloc',
                    '-Dfree=h_cx_free',
                    '-Dmain=h_student_main',
                    '-fno-builtin',
                ],
                [str(tracker)],
            )
        )
        if not (
            self.check(binary_mem is not None, 'allocation tracking build',
                       message)
            and binary_mem is not None
        ):
            return
        report = temp / 'memory-report.txt'
        for simulation in INSTRUMENTED:
            report.unlink(missing_ok=True)
            env = {**os.environ, 'CLAUDENETTE_CX_REPORT': str(report)}
            output, error, code = simulate(binary_mem, simulation, env)
            live: Optional[int]
            made: Optional[int]
            try:
                live, made = map(int, report.read_text().split())
            except (OSError, ValueError):
                live = made = None
            ok = code >= 0 and live == 0
            got = (f'exit {code}' if live is None else
                   f'{live} of {made} allocations still live at exit')
            self.check(
                ok,
                f'no leak: {simulation.description}',
                got,
                presentation=CasePresentation(
                    f'No leak — {simulation.description}',
                    'every allocation freed',
                    call=shlex.join(
                        ['./codexion', *simulation.rules.argv()]
                    ),
                    expected='0 live allocations when main returns',
                    actual=got,
                ),
            )

    def data_races(self) -> None:
        """No ThreadSanitizer report on a ThreadSanitizer build."""
        print_test_section('Data races (ThreadSanitizer build)')
        binary_tsan, message = instrumented_build(
            self.root, self.temp, 'tsan', ['-fsanitize=thread', '-g']
        )
        if binary_tsan is None:
            self.unavailable.append(
                'ThreadSanitizer is not available here: ' + message[-300:]
            )
            return
        for simulation in INSTRUMENTED:
            env = {
                **os.environ,
                'TSAN_OPTIONS': 'halt_on_error=0 exitcode=0',
            }
            output, error, code = tsan_simulate(
                binary_tsan, simulation, env
            )
            # exitcode=0 hides a runtime that aborts at startup: a run that
            # never logged a state line proves nothing, so it cannot
            # approve.
            if 'FATAL: ThreadSanitizer' in error or not any(
                    LINE.match(line) for line in output.splitlines()):
                self.unavailable.append(
                    'ThreadSanitizer could not run the program: '
                    + (error.strip()[-300:] or f'exit {code}, no log')
                )
                break
            races = error.count('WARNING: ThreadSanitizer')
            first = re.search(
                r'WARNING: ThreadSanitizer: [^\n]*(?:\n[^\n]*){0,8}', error
            )
            got = (f'{races} report(s): {first[0] if first else ""}'
                   if races else
                   f'exit {code}' if code < 0 else 'no report')
            self.check(
                code >= 0 and not races,
                f'no data race: {simulation.description}',
                got,
                presentation=CasePresentation(
                    f'No data race — {simulation.description}',
                    'ThreadSanitizer reports nothing',
                    call=shlex.join(
                        ['./codexion', *simulation.rules.argv()]
                    ),
                    expected='no ThreadSanitizer warning',
                    actual=got,
                ),
            )
