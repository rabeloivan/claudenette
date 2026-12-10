"""Shared helpers for Python modules graded as one tree at the repository
root."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable, Iterable, Optional, Union

from tests.python_result import ProbeResult
from tests.python_tools import empty_mypy_config, mypy_isolation
from tests.python_verdicts import record_mypy, skip_mypy
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_fail,
    print_test_pass,
    print_test_section,
)
from utils.result_lines import print_exercise_result
from utils.runner import run_capped


def run_tree_tool(
    module: str,
    files: Iterable[str],
    tree: Iterable[str],
    root: Union[str, Path] = '.',
    student_typed: Iterable[str] = (),
    extra_flags: Iterable[str] = (),
) -> tuple[bool, str]:
    """Run flake8 or mypy on files inside a copy of the whole turn-in tree."""
    with tempfile.TemporaryDirectory(prefix='claudenette-codex-') as directory:
        copy = Path(directory)
        for path in tree:
            source = Path(root) / path
            if source.is_file():
                (copy / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, copy / path)
        targets = [f for f in files if (copy / f).is_file()]
        if module == 'flake8':
            flags = ['--isolated', '--jobs', '1']
        else:
            isolation, extra = mypy_isolation(directory, student_typed)
            flags = [
                '--config-file',
                empty_mypy_config(directory),
                '--no-incremental',
                '--cache-dir',
                str(copy / '.cache'),
                '--python-version',
                '3.10',
                *isolation,
            ]
        flags += list(extra_flags)
        result = subprocess.run(
            [sys.executable, '-m', module, *flags, *targets],
            cwd=copy,
            capture_output=True,
            text=True,
            timeout=120,
            env={
                **os.environ,
                'PYTHONPATH': os.pathsep.join(
                    os.path.abspath(p) for p in sys.path if p
                ),
                **(extra if module == 'mypy' else {}),
            },
        )
        return result.returncode == 0, (result.stdout + result.stderr).replace(
            str(copy) + os.sep, '')


def _title(description: str) -> str:
    """Capitalise a case description unless it starts with a code name."""
    first = description.split(' ', 1)[0]
    if '_' in first or '.' in first or '"' in first:
        return description
    return description[:1].upper() + description[1:]


def run_tree_entry(
    index: int,
    label: str,
    files: Iterable[str],
    structure_errors: Callable[[str], list[str]],
    run_tool: Callable[[str, list[str]], tuple[bool, str]],
    mypy_verdict: Optional[Callable[[bool, str, int], tuple[bool, str]]],
    probe: Any,
    probe_args: Iterable[Any] = (),
) -> bool:
    """Structure, mypy on the tree, then the probe's scenarios for one
    entry."""
    total = passed = 0

    def check(ok: bool, description: str, expected: Any, actual: Any = '',
              title: Optional[str] = None, value: str = '') -> None:
        """Count and print one case of the entry."""
        nonlocal total, passed
        total += 1
        presentation = CasePresentation(
            title or _title(description),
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

    python = [f for f in files if f.endswith('.py')]
    print_command_execution(f'Python tests for {label}')
    print_test_section('Structure and type hints')
    errors = [e for path in python for e in structure_errors(path)]
    check(not errors, f'{label}: requested structure and type hints',
          'the structure the subject requests', '; '.join(errors),
          title='Structure and type hints', value='match subject')
    # None: the subject asks for hints, not for mypy
    if mypy_verdict is not None:
        print_command_execution('mypy ' + ' '.join(python))
        print_test_section('Type checking')
        if not skip_mypy():
            try:
                ok, diagnostic = run_tool('mypy', python)
            except subprocess.TimeoutExpired:
                ok, diagnostic = False, 'mypy timed out'
            ok, diagnostic = mypy_verdict(ok, diagnostic, index)
            record_mypy(ok)
            check(
                ok,
                f'{label}: passes mypy',
                'mypy reports no issue beyond those the ' 'subject expects',
                diagnostic,
                title='Type annotations',
                value='mypy passed',
            )
    print_test_section('Scenarios')
    with tempfile.TemporaryDirectory(
        prefix='claudenette-codex-meta-'
    ) as directory:
        meta = Path(directory) / 'result.json'
        try:
            done = run_capped(
                [
                    sys.executable,
                    '-B',
                    str(probe),
                    str(Path.cwd()),
                    str(index),
                    *map(str, probe_args),
                    str(meta),
                ],
                capture_output=True,
                text=True,
                timeout=600,
            )
            problem = done.stderr.strip()[-400:]
        except subprocess.TimeoutExpired:
            problem = 'the scenarios took more than 10 minutes'
        try:
            results = json.loads(meta.read_text(encoding='utf-8'))['results']
        except (OSError, ValueError, KeyError):
            results = None
        if results is None:
            check(
                False,
                f'{label}: scenarios can run',
                'a completed run',
                problem,
                title='Scenario run',
            )
        for result in map(ProbeResult.from_dict, results or []):
            check(result.ok, f'{label}: {result.description}', result.expected,
                  result.actual, title=_title(result.description))
    print_exercise_result(label, passed, total)
    return total > 0 and passed == total
