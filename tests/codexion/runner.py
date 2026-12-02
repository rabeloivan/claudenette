"""Build, symbol, argument, simulation, memory and data-race checks for codexion."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from tests.source_globals import globals_check
from utils.reporting import current_group, function_report, grouped_norm_report
from utils.runner import TestUnavailable, run_test_case
from utils.ui import (CasePresentation, print_command_execution, print_exercise_result,
                      print_test_fail, print_test_pass, print_test_section, print_test_stage)
from .build import ALLOWED, NAME, check_build, copy_project, external_calls
from .cases import INSTRUMENTED, INVALID, SIMULATIONS
from .model import LINE, replay

HERE = Path(__file__).resolve().parent
TRIES = 3  # a timing miss fails only when it repeats: 2 of 3 runs

WRAPPER = '''import json, subprocess, sys
from pathlib import Path
config = json.loads(Path(__file__).with_name('compiler.json').read_text())
args = sys.argv[1:]
args += config['flags']
if any(arg.endswith('.c') for arg in sys.argv[1:]):
    args += config['compile']
if not any(flag in args for flag in ('-c', '-E', '-S')) and '-o' in args:
    args += config['objects']
sys.exit(subprocess.call([config['compiler'], *args]))
'''


def emulated():
    """amd64 emulated on Apple Silicon (Docker): thread timing is meaningless there."""
    try:
        info = Path('/proc/cpuinfo').read_text(errors='replace')
    except OSError:
        return False
    return 'VirtualApple' in info or 'QEMU' in info


def instrumented_build(root, temp, label, flags, compile_flags=(), objects=()):
    """Build a scratch copy through a cc wrapper that adds flags and link objects."""
    project = copy_project(root, temp / f'{label}-project')
    cc = shutil.which('cc')
    bin_dir = temp / f'{label}-bin'
    bin_dir.mkdir()
    (bin_dir / 'compiler.json').write_text(json.dumps(
        {'compiler': cc, 'flags': list(flags), 'compile': list(compile_flags),
         'objects': list(objects)}))
    for name in ('cc', 'clang', 'gcc'):
        wrapper = bin_dir / name
        wrapper.write_text('#!' + sys.executable + '\n' + WRAPPER)
        wrapper.chmod(0o755)
    command = shlex.quote(str(bin_dir / 'cc'))
    for makefile in project.rglob('Makefile'):
        source = makefile.read_text()
        source = re.sub(r'(?<![\w/])/(?:usr/bin|opt/homebrew/bin)/(?:cc|clang|gcc)(?=\s|$)',
                        lambda _: command, source)
        makefile.write_text(source)
    env = {**os.environ, 'PATH': str(bin_dir) + os.pathsep + os.environ.get('PATH', '')}
    result = subprocess.run(['make', 'CC=' + command], cwd=project, env=env,
                            capture_output=True, text=True, timeout=120)
    binary = project / NAME
    if result.returncode or not binary.is_file():
        return None, (result.stdout + result.stderr)[-1500:]
    return binary, ''


def simulate(binary, simulation, env=None, no_aslr=False):
    """Run one simulation; no_aslr runs it under setarch -R (see tsan_simulate)."""
    executable, args = str(binary), simulation.rules.argv()
    if no_aslr:
        executable, args = shutil.which('setarch') or 'setarch', [os.uname().machine, '-R',
                                                                  str(binary), *args]
    output, error, code = run_test_case(executable, args=args, cwd=binary.parent,
                                        timeout=simulation.timeout, env=env)
    return output, error, code


# GCC 11's ThreadSanitizer (Ubuntu 22.04) is unreliable on newer kernels that
# randomize the address space with more bits: it aborts ("unexpected memory
# mapping") or crashes before main. With randomization off (setarch -R) it runs
# and still reports races, so on Linux every TSan run starts that way; where a
# container forbids it, the plain run is used.
TSAN_MAPPING = 'unexpected memory mapping'
BLOCKED = 'failed to set personality'


def tsan_simulate(binary, simulation, env):
    if sys.platform.startswith('linux') and shutil.which('setarch'):
        output, error, code = simulate(binary, simulation, env, no_aslr=True)
        if BLOCKED not in error:
            return output, error, code
    output, error, code = simulate(binary, simulation, env)
    if TSAN_MAPPING in error and sys.platform.startswith('linux'):
        error += ('\nsetarch -R is not permitted here (a container may block it), so '
                  'address randomization cannot be turned off for ThreadSanitizer')
    return output, error, code


def judge(simulation, output, error, code, timing):
    """(rule problems, timing problems) for one run of a simulation."""
    if code < 0:
        reason = 'timed out' if error == 'TIMEOUT' else f'was killed by signal {-code}'
        return [f'the program {reason}' + (f'; last line {output.splitlines()[-1]!r}'
                                           if output.strip() else '')], []
    result = replay(output, simulation.rules)
    rules, timings = list(result.rule_problems), list(result.timing_problems)
    if simulation.outcome == 'complete':
        if result.burned:
            timings.append(f'coder {result.burned[0]} burned out at {result.burned[1]} ms; '
                           'with edf and these parameters no coder may burn out')
        else:
            short = {who: n for who, n in result.compiles.items()
                     if n < simulation.rules.required}
            if short:
                rules.append('the simulation stopped before every coder compiled '
                             f'{simulation.rules.required} times: {short}')
    elif simulation.outcome == 'burnout':
        if not result.burned:
            rules.append('no coder burned out; these parameters cannot be sustained')
        elif simulation.burners and result.burned[0] not in simulation.burners:
            rules.append(f'coder {result.burned[0]} burned out; expected one of '
                         f'{sorted(simulation.burners)}')
    elif not result.burned:
        short = {who: n for who, n in result.compiles.items() if n < simulation.rules.required}
        if short:
            rules.append('the run ended with no burnout before every coder compiled '
                         f'{simulation.rules.required} times: {short}')
    if not timing:
        timings = []
    return rules, timings


def summary(simulation, output):
    result = replay(output, simulation.rules)
    if result.burned:
        return f'coder {result.burned[0]} burned out at {result.burned[1]} ms'
    return f'{len(output.splitlines())} log lines, every coder compiled ≥ {simulation.rules.required}'


def _run(root, check_symbols, norm_check=None):
    passed = total = 0
    unavailable = []
    timing = not emulated()
    if not timing:
        unavailable.append('thread timing cannot be measured under CPU emulation')
    build_views = {
        'make builds executable codexion': ('Default target', 'codexion created'),
        'compile commands use -Wall, -Wextra, -Werror and -pthread':
            ('Compilation flags', '-Wall -Wextra -Werror -pthread'),
        'the Makefile lists sources without wildcards': ('Source list', 'no wildcard'),
        'a second make does not relink codexion': ('Repeated make', 'no unnecessary relinking'),
        'make clean removes object files': ('clean — object files', 'removed'),
        'make clean preserves codexion': ('clean — executable', 'preserved'),
        'make fclean removes codexion': ('fclean', 'executable removed'),
        'make re builds codexion': ('re', 'codexion rebuilt'),
        'make all builds codexion': ('all', 'codexion created'),
        'make codexion builds codexion': ('Executable target', 'codexion created'),
        'executable external calls are authorized': ('External calls', 'use permitted functions'),
        'no global variables in the sources': ('Global variables', 'none'),
    }

    def check(ok, description, actual='', presentation=None):
        nonlocal passed, total
        total += 1
        title, result = build_views.get(description, (description, ''))
        view = presentation or CasePresentation(title, result, expected=result or None,
                                                 actual=actual or None)
        if ok:
            passed += 1
            print_test_pass(total, description, presentation=view)
        else:
            print_test_fail(total, description, actual=actual or 'check failed', presentation=view)
        return ok

    with tempfile.TemporaryDirectory(prefix='claudenette-codexion-') as directory:
        temp = Path(directory)
        project = copy_project(root, temp / 'project')
        norm_stage = False
        if norm_check is not None:
            sources = [source for pattern in ('*.h', '*.c') for source in sorted(root.rglob(pattern))
                       if '.git' not in source.parts]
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
        binary = check_build(project, check)
        if not binary.is_file():
            print_exercise_result(NAME, passed, total)
            return False
        if check_symbols:
            print_test_stage(blank_before=True, reset_index=False)
            print_command_execution('nm -u codexion (checking allowed functions: '
                                    + ', '.join(sorted(ALLOWED)) + ')')
            ok, message = external_calls(binary)
            check(ok, 'executable external calls are authorized', message)
        print_test_stage(blank_before=True, reset_index=False)
        group = current_group()
        if group is not None:
            group.announced = False
        print_command_execution('codexion_test')
        print_test_section('Source requirements')
        try:
            ok, message = globals_check(project)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            ok, message = False, f'could not verify global variables: {exc}'
        check(ok, 'no global variables in the sources', message)

        print_test_section('Invalid arguments')
        for description, arguments in INVALID:
            output, error, code = run_test_case(str(binary), args=arguments, cwd=project,
                                               timeout=3)
            states = [line for line in output.splitlines() if LINE.match(line)]
            ok = code >= 0 and not states and (code != 0 or bool((output + error).strip()))
            got = f'exit {code}, stdout {output[:200]!r}, stderr {error[:200]!r}'
            check(ok, f'rejects {description}', got,
                  presentation=CasePresentation(f'Rejects {description}',
                      'rejected without a simulation', call=shlex.join(['./codexion', *arguments]),
                      expected='an error (non-zero exit or a message) and no state line',
                      actual=got))

        print_test_section('Simulations (log replayed against the rules)')
        for simulation in SIMULATIONS:
            failures, attempts, problems, output = 0, 0, [], ''
            while attempts < TRIES:
                attempts += 1
                output, error, code = simulate(binary, simulation)
                rules, timings = judge(simulation, output, error, code, timing)
                if rules:
                    problems, failures = rules, TRIES
                    break
                if not timings:
                    break
                failures += 1
                problems = timings
                if failures >= 2:
                    break
            ok = failures < 2
            call = shlex.join(['./codexion', *simulation.rules.argv()])
            detail = summary(simulation, output) if ok else '; '.join(problems[:3])
            if ok and problems:
                detail += f' (a timing miss on one run of {attempts} was not repeated)'
            check(ok, simulation.description + (f' — {detail}' if ok else ''), detail,
                  presentation=CasePresentation(simulation.description, detail if ok else '',
                      call=call, expected={'complete': 'every coder compiles the required times, '
                                                       'no burnout, every rule kept',
                                           'burnout': 'one coder burns out on time, every rule '
                                                      'kept',
                                           'either': 'every rule kept, the run ends'}
                      [simulation.outcome], actual=detail))

        print_test_section('Memory (allocation tracking build)')
        tracker = temp / 'tracker.o'
        built = subprocess.run([shutil.which('cc'), '-c', str(HERE / 'tracker.c'), '-o',
                                str(tracker), '-pthread'], capture_output=True, text=True,
                               timeout=60)
        binary_mem, message = (None, built.stderr) if built.returncode else instrumented_build(
            root, temp, 'memory', [], ['-Dmalloc=h_cx_malloc', '-Dfree=h_cx_free',
                                       '-Dmain=h_student_main', '-fno-builtin'], [str(tracker)])
        if check(binary_mem is not None, 'allocation tracking build', message):
            report = temp / 'memory-report.txt'
            for simulation in INSTRUMENTED:
                report.unlink(missing_ok=True)
                env = {**os.environ, 'CLAUDENETTE_CX_REPORT': str(report)}
                output, error, code = simulate(binary_mem, simulation, env)
                try:
                    live, made = map(int, report.read_text().split())
                except (OSError, ValueError):
                    live = made = None
                ok = code >= 0 and live == 0
                got = (f'exit {code}' if live is None else
                       f'{live} of {made} allocations still live at exit')
                check(ok, f'no leak: {simulation.description}', got,
                      presentation=CasePresentation(f'No leak — {simulation.description}',
                          'every allocation freed',
                          call=shlex.join(['./codexion', *simulation.rules.argv()]),
                          expected='0 live allocations when main returns', actual=got))

        print_test_section('Data races (ThreadSanitizer build)')
        binary_tsan, message = instrumented_build(root, temp, 'tsan', ['-fsanitize=thread', '-g'])
        if binary_tsan is None:
            unavailable.append('ThreadSanitizer is not available here: ' + message[-300:])
        else:
            for simulation in INSTRUMENTED:
                env = {**os.environ, 'TSAN_OPTIONS': 'halt_on_error=0 exitcode=0'}
                output, error, code = tsan_simulate(binary_tsan, simulation, env)
                # exitcode=0 hides a runtime that aborts at startup: a run that never
                # logged a state line proves nothing, so it cannot approve.
                if 'FATAL: ThreadSanitizer' in error or not any(
                        LINE.match(line) for line in output.splitlines()):
                    unavailable.append('ThreadSanitizer could not run the program: '
                                       + (error.strip()[-300:] or f'exit {code}, no log'))
                    break
                races = error.count('WARNING: ThreadSanitizer')
                first = re.search(r'WARNING: ThreadSanitizer: [^\n]*(?:\n[^\n]*){0,8}', error)
                got = (f'{races} report(s): {first.group(0)}' if races else
                       f'exit {code}' if code < 0 else 'no report')
                check(code >= 0 and not races, f'no data race: {simulation.description}', got,
                      presentation=CasePresentation(f'No data race — {simulation.description}',
                          'ThreadSanitizer reports nothing',
                          call=shlex.join(['./codexion', *simulation.rules.argv()]),
                          expected='no ThreadSanitizer warning', actual=got))
    print_exercise_result(NAME, passed, total)
    if passed == total and unavailable:
        raise TestUnavailable('; '.join(unavailable))
    return passed == total and total > 0


def run_codexion(path, check_symbols=True, norm_check=None):
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    with function_report(NAME) as group:
        success = _run(root, check_symbols, norm_check)
        if group is not None:
            group.success = success
        return success
