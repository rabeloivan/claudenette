"""Behavior, benchmark, build and memory checks for the actual submitted
binaries."""
from dataclasses import replace
import itertools
import math
from pathlib import Path
import shlex
import subprocess
import tempfile
from typing import Any, Callable, Optional

from tests.case_kit import view_check_factory
from utils.norminette import already_checked
from utils.reporting import current_group, function_report, grouped_norm_report
from utils.runner import run_test_case
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_section,
    print_test_stage,
)
from utils.result_lines import print_exercise_result
from . import bench
from .build import (
    check_build,
    check_libft,
    copy_project,
    external_calls,
    globals_check,
)
from .cases import (INVALID, STRATEGIES, Case, conflicting, shown,
                    sorting_cases, checker_cases)
from . import heuristics
from .memory import check_memory
from .model import replay


def run_mandatory(path: str, check_symbols: bool = True,
                  norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade the mandatory push_swap entry."""
    return run_project(path, False, check_symbols, norm_check)


def run_bonus(path: str, check_symbols: bool = True,
              norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade the checker bonus entry."""
    return run_project(path, True, check_symbols, norm_check)


def sorting_result(binary: Path, case: Case) -> tuple[bool, str]:
    """Run a sorting case and check its operations sort the stack."""
    if case.every_order:
        worst = 0
        for order in itertools.permutations(case.values):
            single = replace(case, values=order, every_order=False)
            ok, diagnostic = sorting_result(binary, single)
            if not ok:
                return False, f'order {shown(order)}: {diagnostic}'
            worst = max(worst, int(diagnostic.split()[0]))
        count = math.factorial(len(case.values))
        return True, f'{count} orders, at most {worst} operations'
    output, error, code = run_test_case(str(binary), args=case.argv(),
                                        cwd=binary.parent, timeout=15)
    if code < 0:
        return False, f'exit {code}: {error or output}'
    try:
        a, b, counts = replay(case.values, output)
    except ValueError as exc:
        return False, str(exc)
    if b or a != sorted(case.values):
        return (
            False,
            f'final A={a[:15]}, B={b[:15]}; expected sorted A and empty B',
        )
    if not case.values and (output or error):
        return False, 'no arguments must produce no output'
    if case.values == tuple(sorted(case.values)) and output:
        return False, 'an already sorted stack needs zero operations'
    if case.bench:
        problems = bench.errors(error, case, counts)
        if problems:
            return (
                False,
                '; '.join(problems)
                + f'; stderr={bench.readable(error)[:600]!r}',
            )
    elif error:
        return (
            False,
            (
                'unexpected stderr without --bench:'
                f' {bench.readable(error)[:500]!r}'
            ),
        )
    count = sum(counts.values())
    if case.limit is not None and count >= case.limit:
        return (
            False,
            f'{count} operations; subject requires fewer than {case.limit}',
        )
    if case.at_most is not None and count > case.at_most:
        return (
            False,
            (
                f'{count} operations; at most {case.at_most} allowed for'
                f' {len(case.values)} values'
            ),
        )
    if case.matches_adaptive:
        adaptive, _, code = run_test_case(
            str(binary),
            args=['--adaptive', *case.argv()],
            cwd=binary.parent,
            timeout=15,
        )
        if code < 0 or adaptive != output:
            return False, (
                f'without a selector the operations differ from --adaptive '
                f'({count} against {len(adaptive.split())} lines)'
            )
    return True, f'{count} operations'


def _run(root: Path, bonus: bool, check_symbols: bool, name: str,
         norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade the program: build, cases and memory, and print the result."""
    counter = [0, 0]
    executable = 'checker' if bonus else 'push_swap'
    if not bonus:
        heuristics.NOTES.clear()
    build_views = {
        f'make {"bonus " if bonus else ""}builds executable {executable}': (
            'Bonus target' if bonus else 'Default target',
            f'{executable} created',
        ),
        'compile commands use -Wall, -Wextra and -Werror': (
            'Compilation flags',
            '-Wall -Wextra -Werror',
        ),
        'the Makefile lists sources without wildcards': (
            'Source list',
            'no wildcard',
        ),
        f'a second make does not relink {executable}': (
            'Repeated make',
            'no unnecessary relinking',
        ),
        'make clean removes object files': ('clean — object files', 'removed'),
        f'make clean preserves {executable}': (
            'clean — executable',
            'preserved',
        ),
        f'make fclean removes {executable}': ('fclean', 'executable removed'),
        'make bonus rebuilds checker': ('Bonus rebuild', 'checker created'),
        'make re builds push_swap': ('re', 'push_swap rebuilt'),
        'make all builds push_swap': ('all', 'push_swap created'),
        'make push_swap builds push_swap': (
            'Executable target',
            'push_swap created',
        ),
        'executable external calls are authorized': (
            'External calls',
            'use permitted functions',
        ),
        'no file-scope variables in student sources/headers': (
            'File-scope variables',
            'none',
        ),
        'memory campaign builds with student allocation tracking': (
            'Allocation tracking build',
            'completed',
        ),
        'libft/ has its own Makefile': ('libft/Makefile', 'present'),
        'the Makefile builds libft through its own Makefile': (
            'libft build',
            'through libft/Makefile',
        ),
    }

    check = view_check_factory(counter, build_views)

    with tempfile.TemporaryDirectory(
        prefix='claudenette-push-swap-'
    ) as directory:
        temp = Path(directory)
        project = copy_project(root, temp / 'project')
        # Norm never depended on the build, so it leads, as in ft_printf.
        norm_stage = False
        if norm_check is not None:
            sources = [
                source
                for pattern in ('*.h', '*.c')
                for source in sorted(root.rglob(pattern))
                if '.git' not in source.parts
            ]
            # A bonus run over sources the mandatory unit already checked
            # prints no Norm results, so it opens no Norm stage (no empty
            # delimited stage).
            norm_stage = bool(sources) and not (
                bonus
                and all(already_checked(str(source)) for source in sources)
            )
            if norm_stage:
                # the bonus unit opens right after the mandatory delimiter
                if not bonus:
                    print_test_stage(reset_index=False)
                with grouped_norm_report(root):
                    for source in sources:
                        norm_check(str(source))
        if norm_stage:
            print_test_stage(blank_before=True, reset_index=False)
        elif not bonus:
            print_test_stage(reset_index=False)
        print_command_execution(
            ('make bonus' if bonus else 'make')
            + ' (in a scratch copy of the sources)'
        )
        print_test_section('Makefile checks')
        binary = check_build(project, check, bonus)
        check_libft(project, check, bonus)
        if binary.is_file():
            if check_symbols:
                print_test_stage(blank_before=True, reset_index=False)
                print_command_execution(
                    f'nm -u {executable} (checking allowed functions: '
                    'read, write, malloc, free, exit)'
                )
                ok, message = external_calls(binary)
                check(ok, 'executable external calls are authorized', message)
            print_test_stage(blank_before=True, reset_index=False)
            group = current_group()
            if group is not None:  # make was this unit's first announcement
                group.announced = False
            print_command_execution(name + '_test')
            print_test_section('Source requirements')
            try:
                ok, message = globals_check(project, bonus)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                ok, message = (
                    False,
                    f'could not verify global variables: {exc}',
                )
            check(
                ok,
                'no file-scope variables in student sources/headers',
                message,
            )
            if bonus:
                print_test_section('Checker output and instructions')
                for (
                    description,
                    values,
                    stdin,
                    expected_out,
                    expected_err,
                ) in checker_cases():
                    output, error, code = run_test_case(
                        str(binary),
                        args=list(map(str, values)),
                        input_data=stdin,
                        cwd=project,
                        timeout=5,
                    )
                    check(
                        code >= 0
                        and output == expected_out
                        and error == expected_err,
                        'checker: ' + description,
                        f'expected stdout {expected_out!r}, stderr'
                        f' {expected_err!r}; got stdout {output[:250]!r},'
                        f' stderr {error[:250]!r}, exit {code}',
                        presentation=CasePresentation(
                            description,
                            (
                                f'stderr {expected_err!r}'
                                if expected_err
                                else f'output {expected_out!r}'
                            ),
                            call=shlex.join([executable, *map(str, values)]),
                            expected=(
                                f'stdout {expected_out!r}, stderr'
                                f' {expected_err!r}'
                            ),
                            actual=(
                                f'stdout {output[:250]!r}, stderr'
                                f' {error[:250]!r}, exit {code}'
                            ),
                            details=(('Input', repr(stdin)),),
                        ),
                    )
            else:
                print_test_section('Sorting and operation counts')
                for case in sorting_cases():
                    ok, diagnostic = sorting_result(binary, case)
                    description = case.description + (
                        f' — {diagnostic}' if ok and case.values else ''
                    )
                    arguments = case.argv()
                    call = shlex.join([executable, *arguments[:12]])
                    if len(arguments) > 12:
                        call += f' ... ({len(arguments)} arguments)'
                    check(
                        ok,
                        description,
                        diagnostic,
                        presentation=CasePresentation(
                            case.description,
                            diagnostic if ok else '',
                            call=call,
                            expected=(
                                'sorted A, empty B and valid operation counts'
                            ),
                            actual=diagnostic,
                        ),
                    )
                heuristics.collect(binary)
            print_test_section('Invalid input')
            for strategy in (('default',) if bonus else STRATEGIES):
                for description, tokens in (
                        INVALID + conflicting(strategy, bonus)):
                    prefix = [] if strategy == 'default' else ['--' + strategy]
                    output, error, code = run_test_case(
                        str(binary),
                        args=prefix + list(tokens),
                        input_data='',
                        cwd=project,
                        timeout=5,
                    )
                    check(
                        code >= 0 and output == '' and error == 'Error\n',
                        f'{strategy}: rejects {description}',
                        'expected only Error\\n on stderr; stdout'
                        f' {output[:250]!r}, stderr {error[:250]!r}, exit'
                        f' {code}',
                        presentation=CasePresentation(
                            f'{strategy} — {description}',
                            "stderr 'Error\\n'",
                            call=shlex.join([executable, *prefix, *tokens]),
                            expected="stdout '', stderr 'Error\\n'",
                            actual=(
                                f'stdout {output[:250]!r}, stderr'
                                f' {error[:250]!r}, exit {code}'
                            ),
                        ),
                    )
            print_test_stage(blank_before=True, reset_index=False)
            if group is not None:
                group.announced = False
            print_command_execution(name + '_memory')
            check_memory(root, temp, check, bonus)
    passed, total = counter
    print_exercise_result(name, passed, total)
    return passed == total and total > 0


def run_project(path: str, bonus: bool, check_symbols: bool,
                norm_check: Optional[Callable[[str], Any]] = None) -> bool:
    """Grade the project from its directory, mandatory part or bonus."""
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    name = 'checker_bonus' if bonus else 'push_swap'
    with function_report(name) as group:
        success = _run(root, bonus, check_symbols, name, norm_check)
        if group is not None:
            group.success = success
        return success
