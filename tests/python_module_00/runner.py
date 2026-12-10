"""Run Growing Code submissions in disposable child processes, using real
stdin."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Optional

from utils.runner import run_test_case
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_fail,
    print_test_pass,
    print_test_section,
)
from utils.result_lines import print_exercise_result
from tests.python_verdicts import record_mypy, skip_mypy
from .cases import cases
from .checks import structure_errors, run_tool

PROBE = Path(__file__).with_name('probe.py')


def run_files(paths: list[str], label: str) -> bool:
    """Grade the files of an entry: prechecks, then each case."""
    total = passed = 0

    def check(ok: bool, description: str, expected: Any = None,
              actual: Any = None,
              presentation: Optional[CasePresentation] = None) -> None:
        """Count and print one case of the entry."""
        nonlocal total, passed
        total += 1
        if ok:
            passed += 1
            print_test_pass(total, description, presentation=presentation)
        else:
            print_test_fail(
                total,
                description,
                expected=expected,
                actual=actual,
                presentation=presentation,
            )

    print_command_execution(f'Python tests for {label}')
    for turned_in in paths:
        path = Path(turned_in).resolve()
        name = path.stem
        # An exercise with several files names the file in each title (ex6).
        suffix = ' — ' + name if len(paths) > 1 else ''
        print_test_section('Function structure' + suffix)
        errors = structure_errors(path)
        check(
            not errors,
            f'{name}: requested function and file structure',
            actual='; '.join(errors) if errors else None,
            presentation=CasePresentation(
                'Function and file structure',
                'matches subject',
                expected=(
                    f'one requested {name} function and valid file structure'
                ),
                actual='; '.join(errors) if errors else None,
            ),
        )
        if errors:
            continue
        if name == 'ft_seed_inventory':
            print_command_execution('mypy ' + path.name)
            print_test_section('Type annotations')
            if not skip_mypy():
                try:
                    ok, diagnostic = run_tool('mypy', [path])
                except subprocess.TimeoutExpired:
                    ok, diagnostic = False, 'mypy timed out'
                record_mypy(ok)
                check(
                    ok,
                    'seed inventory type annotations pass mypy',
                    actual=diagnostic,
                    presentation=CasePresentation(
                        'Type annotations and function body',
                        'mypy passed',
                        expected='valid annotations and a type-correct body',
                        actual=diagnostic,
                    ),
                )
        print_test_section('Output and return values' + suffix)
        for case in cases(name):
            with tempfile.TemporaryDirectory(
                prefix='claudenette-python-case-'
            ) as directory:
                source = Path(directory) / path.name
                shutil.copyfile(path, source)
                meta_path = Path(directory) / 'result.json'
                env = {
                    **os.environ,
                    'PYTHONIOENCODING': 'utf-8',
                    'PYTHONUTF8': '1',
                }
                # Shared runner preserves bytes using latin-1; explicitly
                # bridge UTF-8 for Python's text protocol, without newline
                # translation.
                output, error, code = run_test_case(
                    sys.executable,
                    args=[
                        '-I',
                        '-B',
                        '-X',
                        'utf8',
                        str(PROBE),
                        str(source),
                        name,
                        json.dumps(case.arguments),
                        str(meta_path),
                    ],
                    input_data=case.stdin.encode('utf-8').decode('latin-1'),
                    cwd=directory,
                    env=env,
                    timeout=3,
                )
                output = output.encode('latin-1').decode(
                    'utf-8', errors='backslashreplace'
                )
                error = error.encode('latin-1').decode(
                    'utf-8', errors='backslashreplace'
                )
                try:
                    metadata = json.loads(
                        meta_path.read_text(encoding='utf-8')
                    )
                except (OSError, ValueError):
                    metadata = {}
                ok = (
                    code == 0
                    and not error
                    and output == case.output
                    and metadata.get('completed') is True
                )
                if name == 'ft_seed_inventory':
                    ok = ok and metadata.get('returned_none') is True
                description = f'{name}: {case.description}'
                actual = (
                    output
                    if code == 0 and not error
                    else f'{output}\nexit {code}: {error}'
                )
                if not metadata.get('completed'):
                    actual += '\nfunction did not complete normally'
                if (
                    name == 'ft_seed_inventory'
                    and metadata.get('returned_none') is False
                ):
                    actual += '\nexpected a None return'
                output_size = len(case.output.encode('utf-8'))
                value = (
                    f'output {case.output!r}'
                    if output_size <= 38
                    else f'{output_size} bytes match'
                )
                call = name + '(' + ', '.join(map(repr, case.arguments)) + ')'
                expected = f'output {case.output!r}'
                if name == 'ft_seed_inventory':
                    expected += ', return None'
                check(
                    ok,
                    description,
                    expected=case.output,
                    actual=actual,
                    presentation=CasePresentation(
                        case.description[:1].upper() + case.description[1:],
                        value,
                        call=call,
                        expected=expected,
                        actual=repr(actual),
                        details=(
                            (('Input', repr(case.stdin)),)
                            if case.stdin
                            else ()
                        ),
                    ),
                )
                if (
                    name.startswith('ft_count_harvest_')
                    and case.stdin == '5\n'
                ):
                    want_recursive = name.endswith('_recursive')
                    check(
                        metadata.get('completed') is True
                        and metadata.get('recursive') is want_recursive,
                        f'{name}: uses '
                        + (
                            'recursive calls'
                            if want_recursive
                            else 'iteration without recursion'
                        ),
                        expected=want_recursive,
                        actual=metadata.get('recursive'),
                        presentation=CasePresentation(
                            'Recursion strategy',
                            (
                                'recursive calls'
                                if want_recursive
                                else 'iteration without recursion'
                            ),
                            call=call,
                            expected=f'recursive calls {want_recursive}',
                            actual=str(metadata.get('recursive')),
                        ),
                    )
    print_exercise_result(label, passed, total)
    return total > 0 and passed == total
