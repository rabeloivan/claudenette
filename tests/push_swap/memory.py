"""Instrument a scratch build, then check scoped student ownership and OOM
cleanup."""
import json
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import subprocess
import sys
from typing import Callable, Optional, Sequence

from .build import copy_project
from .model import replay
from .bench import errors as bench_errors, readable
from .cases import Case
from utils.runner import run_capped, run_test_case
from utils.ui import CasePresentation, print_test_section

HERE = Path(__file__).resolve().parent
# Small runs fail every allocation; large ones a spread sample of them.
INJECT_ALL = 40
SAMPLE = 24

WRAPPER = '''import json, os, subprocess, sys
from pathlib import Path
config = json.loads(Path(__file__).with_name('compiler.json').read_text())
args = sys.argv[1:]
if any(arg.endswith('.c') for arg in args):
    args += ['-Dmain=h_student_main', '-Dmalloc=h_ps_malloc',
             '-Dfree=h_ps_free', '-Dexit=h_ps_exit', '-fno-builtin']
if not any(flag in args for flag in ('-c', '-E', '-S')) and '-o' in args:
    args += config['objects']
sys.exit(subprocess.call([config['compiler'], *args]))
'''


def instrument(root: Path, temp: Path,
               bonus: bool = False) -> tuple[Optional[Path], str]:
    """Build an instrumented copy of the program; return it or why not."""
    project = copy_project(root, temp / 'memory-project')
    cc = shutil.which('cc') or 'cc'
    objects = [str(temp / 'tracker.o'), str(temp / 'driver.o')]
    commands = [
        [cc, '-c', str(HERE.parent / 'free_tracker.c'), '-o', objects[0],
         '-Dmalloc=h_ps_malloc', '-Dfree=h_ps_raw_free', '-fno-builtin'],
        [cc, '-c', str(HERE / 'memory_driver.c'), '-o', objects[1],
         '-I', str(HERE.parent), '-Wall', '-Wextra', '-Werror'],
    ]
    for command in commands:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=30
        )
        if result.returncode:
            return None, result.stdout + result.stderr
    bin_dir = temp / 'compiler-bin'
    bin_dir.mkdir()
    (bin_dir / 'compiler.json').write_text(
        json.dumps({'compiler': cc, 'objects': objects})
    )
    for name in ('cc', 'clang', 'gcc'):
        wrapper = bin_dir / name
        wrapper.write_text('#!' + sys.executable + '\n' + WRAPPER)
        wrapper.chmod(0o755)
    compiler = shlex.quote(str(bin_dir / 'cc'))
    # Absolute compiler recipes are legal too. Change only the supplemental
    # copy.
    for makefile in project.rglob('Makefile'):
        source = makefile.read_text()
        source = re.sub(
            r'(?<![\w/])/(?:usr/bin|opt/homebrew/bin)'
            r'/(?:cc|clang|gcc)(?=\s|$)',
            lambda _: compiler,
            source,
        )
        makefile.write_text(source)
    env = {
        **os.environ,
        'PATH': str(bin_dir) + os.pathsep + os.environ.get('PATH', ''),
    }
    result = run_capped(
        ['make', 'CC=' + compiler, *(['bonus'] if bonus else [])],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    binary = project / ('checker' if bonus else 'push_swap')
    if result.returncode or not binary.is_file():
        return None, result.stdout + result.stderr
    return binary, ''


def memory_run(
    binary: Path, argv: list[str], stdin: str, temp: Path,
    fail_at: int = -1,
) -> tuple[bool, int, str, str, str]:
    """Run the instrumented binary, failing allocation fail_at; return the
    report.
    """
    report = temp / 'memory-result.txt'
    report.unlink(missing_ok=True)
    env = {**os.environ, 'CLAUDENETTE_PS_REPORT': str(report),
           'CLAUDENETTE_PS_FAIL': str(fail_at)}
    output, error, code = run_test_case(
        str(binary),
        args=argv,
        input_data=stdin,
        cwd=binary.parent,
        env=env,
        timeout=5,
    )
    try:
        attempts, live = map(int, report.read_text().split())
    except (OSError, ValueError):
        return (
            False,
            0,
            output,
            error,
            'the program ended before its memory could be checked',
        )
    ok = code >= 0 and live == 0
    diagnostic = (
        f'{live} live allocations; exit {code}; stdout {output[:160]!r};'
        f' stderr {readable(error)[:160]!r}'
    )
    return ok, attempts, output, error, diagnostic


def failure_points(attempts: int) -> list[int]:
    """Every allocation of a small run; a spread sample of a large one."""
    if attempts <= INJECT_ALL:
        return list(range(attempts))
    spread = {attempts * step // SAMPLE for step in range(SAMPLE)}
    return sorted(spread | set(range(8)) | set(range(attempts - 4, attempts)))


def check_memory(root: Path, temp: Path, check: Callable[..., bool],
                 bonus: bool = False) -> None:
    """Check for leaks and allocation-failure handling."""
    name = 'checker' if bonus else 'push_swap'
    print_test_section('Allocation tracking')
    try:
        binary, diagnostic = instrument(root, temp, bonus)
    except (OSError, subprocess.SubprocessError) as exc:
        binary, diagnostic = None, str(exc)
    if not check(
        binary is not None,
        'memory campaign builds with student allocation tracking',
        diagnostic,
    ) or binary is None:
        return
    # (title, argv, stdin, valid): titles stay distinct when only stdin
    # differs.
    scenarios = [
        ('one value', ['0'], '', True),
        ('three values', ['3', '1', '2'], 'sa\nra\n' if bonus else '', True),
        ('invalid last token', ['3', '1', '2', 'bad'], '', False),
        ('duplicate value', ['3', '1', '3'], '', False),
        ('above INT_MAX', ['2147483648'], '', False),
    ]
    if bonus:
        scenarios += [
            ('b left nonempty', ['2', '1'], 'pb\n', True),
            ('invalid instruction', ['2', '1'], 'sa\ninvalid\n', False),
        ]
    else:
        scenarios += [
            (
                f'--{strategy}, three values',
                ['--' + strategy, '3', '1', '2'],
                '',
                True,
            )
            for strategy in ('simple', 'medium', 'complex', 'adaptive')
        ]
        scenarios += [
            (
                '--bench --simple, three values',
                ['--bench', '--simple', '3', '1', '2'],
                '',
                True,
            )
        ]
        # Chunk, radix and adaptive paths only start beyond a handful of
        # values.
        values = [
            str(value)
            for value in random.Random(4242).sample(range(-5000, 5000), 100)
        ]
        scenarios += [
            (f'--{strategy}, 100 values', ['--' + strategy, *values], '', True)
            for strategy in ('simple', 'medium', 'complex', 'adaptive')
        ]
    failures_found = []
    for title, argv, stdin, valid in scenarios:
        ok, attempts, output, error, diagnostic = memory_run(
            binary, argv, stdin, temp
        )
        if valid:
            if bonus:
                a, b, _ = replay(tuple(map(int, argv)), stdin)
                expected = 'OK\n' if not b and a == sorted(a) else 'KO\n'
                ok = ok and output == expected and not error
            else:
                try:
                    numbers = [
                        int(arg) for arg in argv if not arg.startswith('--')
                    ]
                    a, b, _ = replay(numbers, output)
                    if '--bench' in argv:
                        _, _, counts = replay(numbers, output)
                        case = Case(
                            'memory benchmark',
                            tuple(numbers),
                            'simple',
                            bench=True,
                        )
                        diagnostics = bench_errors(error, case, counts)
                    else:
                        diagnostics = (
                            [f'unexpected stderr {error!r}'] if error else []
                        )
                    if a != sorted(numbers) or b:
                        diagnostics.insert(
                            0, 'the operations do not sort the stack'
                        )
                    ok = ok and not diagnostics
                    # Memory can be clean while the run itself fails: say why.
                    if diagnostics:
                        diagnostic = '; '.join(diagnostics) + '; ' + diagnostic
                except ValueError as exc:
                    ok = False
                    diagnostic = (
                        f'invalid operation output ({exc}); ' + diagnostic
                    )
        else:
            ok = ok and not output and error == 'Error\n'
        check(
            ok,
            f'memory: {title} frees all allocations',
            diagnostic,
            presentation=CasePresentation(
                title,
                'all allocations freed',
                call=call(name, argv),
                expected='no live allocations at exit',
                actual=diagnostic,
                details=(('Input', repr(stdin)),) if bonus else (),
            ),
        )
        if ok and attempts:
            failures_found.append((title, argv, stdin, attempts))
    # Inject at the allocations reached by these runs. No exact OOM exit
    # code/message is invented by the subject; partial results must be freed.
    print_test_section('Allocation failures')
    for title, argv, stdin, attempts in failures_found:
        points = failure_points(attempts)
        failures = []
        for index in points:
            safe, _, out, err, detail = memory_run(
                binary, argv, stdin, temp, index
            )
            if not safe:
                failures.append(f'allocation {index + 1}: {detail}')
        tested = (f'{attempts} failure points' if len(points) == attempts
                  else f'{len(points)} of {attempts} failure points')
        check(
            not failures,
            f'memory: {title}, {tested} clean up safely',
            '; '.join(failures[:3]),
            presentation=CasePresentation(
                title,
                f'{tested} clean up',
                call=call(name, argv),
                expected='safe exit and no live allocations',
                actual='; '.join(failures[:3]),
            ),
        )


def call(name: str, argv: Sequence[str]) -> str:
    """Return a command line, shortened after eight arguments."""
    shown = shlex.join([name, *argv[:8]])
    return shown + (f' ... ({len(argv)} arguments)' if len(argv) > 8 else '')
