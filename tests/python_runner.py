"""Shared runner for Python modules: structure, mypy, a clean run, then a
probe."""
from functools import partial
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable, Optional, Sequence, Union

from utils.runner import run_test_case
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_fail,
    print_test_pass,
    print_test_section,
)
from utils.result_lines import print_exercise_result
from tests.python_result import ProbeResult
from tests.python_tools import run_tool
from tests.python_verdicts import record_mypy, skip_mypy
from utils.spec import TestMap

TIMEOUT = 5


def _child(directory: str, args: list[str], input_data: str = '',
           timeout: float = TIMEOUT) -> tuple[str, str, int]:
    """Run Python in a directory with UTF-8 text in and out."""
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}
    # The shared runner preserves bytes as latin-1; bridge UTF-8 text both
    # ways.
    output, error, code = run_test_case(
        sys.executable,
        args=['-I', '-B', '-X', 'utf8', *args],
        input_data=input_data.encode('utf-8').decode('latin-1'),
        cwd=directory,
        env=env,
        timeout=timeout,
    )

    def decode(text: str) -> str:
        """Decode the runner's latin-1 text back from UTF-8."""
        return text.encode('latin-1').decode(
            'utf-8', errors='backslashreplace'
        )
    return decode(output), decode(error), code


def _title(description: str) -> str:
    """Capitalise a case description unless it starts with a code name."""
    # Code names such as set_height(25) keep their own spelling.
    first = description.split(' ', 1)[0]
    if '_' in first or '(' in first:
        return description
    return description[:1].upper() + description[1:]


def run_entry(
    path: Union[str, Path],
    label: str,
    exercise: Any,
    structure_errors: Callable[[Path], list[str]],
    probe: Any,
    *,
    mypy_verdict: Optional[
        Callable[[bool, str, Path], tuple[bool, str]]] = None,
    structure_title: str = 'Structure, type hints and naming',
    fatal: Callable[[list[str]], bool] = lambda errors: False,
    behavior_title: str = 'Classes and behavior',
    run_case: tuple = ([], ''),
    probe_timeout: float = TIMEOUT,
) -> bool:
    """mypy_verdict(ok, diagnostic, path) may accept errors a subject asks to
    keep."""
    total = passed = 0

    def check(
        ok: bool,
        description: str,
        expected: Any = None,
        actual: Any = None,
        title: Optional[str] = None,
        value: str = '',
    ) -> None:
        """Count and print one case of the entry."""
        nonlocal total, passed
        total += 1
        presentation = CasePresentation(
            title or description[:1].upper() + description[1:],
            value or str(expected),
            expected=str(expected),
            actual=None if ok else str(actual),
        )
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
    path = Path(path).resolve()
    print_test_section('Program structure')
    errors = structure_errors(path)
    check(
        not errors,
        f'{path.stem}: requested'
        f' {structure_title[:1].lower() + structure_title[1:]}',
        expected='the structure the subject requests',
        actual='; '.join(errors),
        title=structure_title,
        value='match subject',
    )
    print_command_execution('mypy ' + path.name)
    print_test_section('Type checking')
    if not skip_mypy():
        try:
            ok, diagnostic = run_tool('mypy', [path])
        except subprocess.TimeoutExpired:
            ok, diagnostic = False, 'mypy timed out'
        if mypy_verdict is not None:
            ok, diagnostic = mypy_verdict(ok, diagnostic, path)
        record_mypy(ok)
        check(
            ok,
            f'{path.stem}: passes mypy',
            expected='mypy reports no issue',
            actual=diagnostic,
            title='Type annotations',
            value='mypy passed',
        )
    with tempfile.TemporaryDirectory(
        prefix='claudenette-python-case-'
    ) as directory:
        source = Path(directory) / path.name
        shutil.copyfile(path, source)
        # (arguments, stdin) or (arguments, stdin, {file name: content})
        # written beside the program, so the plain run can be the subject's own
        # command line.
        arguments, stdin, *extra = run_case
        for name, content in (extra[0] if extra else {}).items():
            (Path(directory) / name).write_text(content, encoding='utf-8')
        print_command_execution(' '.join(['python3', path.name, *arguments]))
        print_test_section('Program execution')
        output, error, code = _child(
            directory, [source.name, *arguments], stdin
        )
        ran = code == 0 and not error and bool(output.strip())
        check(ran, f'{path.stem}: runs without errors and displays its output',
              expected='exit 0, no error output, non-empty output',
              actual=f'exit {code}' + (f': {error.strip()}' if error else '')
              + ('' if output.strip() else ', no output'),
              title='Runs without errors', value='exit 0 with output')
        if fatal(errors):
            print_exercise_result(label, passed, total)
            return False
        print_test_section(behavior_title)
        meta = Path(directory) / 'result.json'
        _, perror, pcode = _child(
            directory,
            [str(probe), str(source), str(exercise), str(meta)],
            timeout=probe_timeout,
        )
        try:
            metadata = json.loads(meta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            metadata = {}
        if metadata.get('completed') is not True:
            check(
                False,
                f'{path.stem}: program can be inspected',
                expected='a completed run',
                actual=f'exit {pcode}: {perror.strip()[-400:]}',
                title='Program inspection',
            )
        for record in metadata.get('results', []):
            result = ProbeResult.from_dict(record)
            check(
                result.ok,
                f'{path.stem}: {result.description}',
                expected=result.expected,
                actual=result.actual,
                title=_title(result.description),
            )
    print_exercise_result(label, passed, total)
    return total > 0 and passed == total


def exercise_mapping(
    files: Sequence[str], run_files: Callable[[list[str], str], bool]
) -> TestMap:
    """The mapping of a module whose exercise N is one file, exN/<name>.py
    (Python Modules 01-05): files lists the names in subject order, run_files
    grades a file."""
    mapping: TestMap = {}
    for index, name in enumerate(files):
        path = f'ex{index}/{name}.py'
        label = f'ex{index} {name}'
        mapping[path] = (
            label,
            partial(
                _run_exercise, run_files=run_files, paths=[path], label=label
            ),
            [],
            {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': [path],
                'allowed_files': [name + '.py'],
                'requires_python_modules': ['flake8', 'mypy'],
            },
        )
    return mapping


def _run_exercise(path: str, *, run_files: Callable[[list[str], str], bool],
                  paths: list[str], label: str) -> bool:
    """Run an exercise's files under its label."""
    return run_files(paths, label)
