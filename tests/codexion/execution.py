"""Running a codexion build: the ThreadSanitizer build (unavailable or emulated
cases told apart), one simulation with its output and exit code, and the log
judged against the rules and the timing."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
from typing import Iterable, Optional

from utils.runner import run_capped, run_test_case, signal_text

from .build import NAME, copy_project
from .cases import Simulation
from .model import replay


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


def emulated() -> bool:
    """amd64 emulated on Apple Silicon (Docker): thread timing is meaningless
    there."""
    try:
        info = Path('/proc/cpuinfo').read_text(errors='replace')
    except OSError:
        return False
    return 'VirtualApple' in info or 'QEMU' in info


def instrumented_build(
    root: Path,
    temp: Path,
    label: str,
    flags: Iterable[str],
    compile_flags: Iterable[str] = (),
    objects: Iterable[str] = (),
) -> tuple[Optional[Path], str]:
    """Build a scratch copy through a cc wrapper that adds flags and link
    objects."""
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
        source = re.sub(
            r'(?<![\w/])/(?:usr/bin|opt/homebrew/bin)'
            r'/(?:cc|clang|gcc)(?=\s|$)',
            lambda _: command,
            source,
        )
        makefile.write_text(source)
    env = {
        **os.environ,
        'PATH': str(bin_dir) + os.pathsep + os.environ.get('PATH', ''),
    }
    result = run_capped(['make', 'CC=' + command], cwd=project, env=env,
                        capture_output=True, text=True, timeout=120)
    binary = project / NAME
    if result.returncode or not binary.is_file():
        return None, (result.stdout + result.stderr)[-1500:]
    return binary, ''


def simulate(
    binary: Path,
    simulation: Simulation,
    env: Optional[dict[str, str]] = None,
    no_aslr: bool = False,
) -> tuple[str, str, int]:
    """Run one simulation; no_aslr runs it under setarch -R (see
    tsan_simulate)."""
    executable, args = str(binary), simulation.rules.argv()
    if no_aslr:
        executable, args = shutil.which('setarch') or 'setarch', [
            os.uname().machine,
            '-R',
            str(binary),
            *args,
        ]
    output, error, code = run_test_case(
        executable,
        args=args,
        cwd=binary.parent,
        timeout=simulation.timeout,
        env=env,
    )
    return output, error, code


# GCC 11's ThreadSanitizer (Ubuntu 22.04) is unreliable on newer kernels that
# randomize the address space with more bits: it aborts ("unexpected memory
# mapping") or crashes before main. With randomization off (setarch -R) it runs
# and still reports races, so on Linux every TSan run starts that way; where a
# container forbids it, the plain run is used.
TSAN_MAPPING = 'unexpected memory mapping'
BLOCKED = 'failed to set personality'


def tsan_simulate(binary: Path, simulation: Simulation,
                  env: dict[str, str]) -> tuple[str, str, int]:
    """Run a simulation under ThreadSanitizer, without ASLR where possible."""
    if sys.platform.startswith('linux') and shutil.which('setarch'):
        output, error, code = simulate(binary, simulation, env, no_aslr=True)
        if BLOCKED not in error:
            return output, error, code
    output, error, code = simulate(binary, simulation, env)
    if TSAN_MAPPING in error and sys.platform.startswith('linux'):
        error += (
            '\nsetarch -R is not permitted here (a container may block it), so'
            ' address randomization cannot be turned off for ThreadSanitizer'
        )
    return output, error, code


def judge(simulation: Simulation, output: str, error: str, code: int,
          timing: bool) -> tuple[list[str], list[str]]:
    """(rule problems, timing problems) for one run of a simulation."""
    if code < 0:
        reason = (
            'timed out'
            if error == 'TIMEOUT'
            else f'crashed: {signal_text(-code)}'
        )
        return [
            f'the program {reason}'
            + (
                f'; last line {output.splitlines()[-1]!r}'
                if output.strip()
                else ''
            )
        ], []
    result = replay(output, simulation.rules)
    rules, timings = list(result.rule_problems), list(result.timing_problems)
    if simulation.outcome == 'complete':
        if result.burned:
            # A late machine also shows elsewhere in the log. With every
            # other event on time the coder was starved, which depends on the
            # order the threads reach the queues: a cleaner repeat would not
            # disprove it.
            starved = timing and not timings
            (rules if starved else timings).append(
                f'coder {result.burned[0]} burned out at {result.burned[1]}'
                ' ms; with edf and these parameters no coder may burn out'
            )
        else:
            short = {who: n for who, n in result.compiles.items()
                     if n < simulation.rules.required}
            if short:
                rules.append(
                    'the simulation stopped before every coder compiled '
                    f'{simulation.rules.required} times: {short}'
                )
    elif simulation.outcome == 'burnout':
        if not result.burned:
            rules.append(
                'no coder burned out; these parameters cannot be sustained'
            )
        elif simulation.burners and result.burned[0] not in simulation.burners:
            rules.append(
                f'coder {result.burned[0]} burned out; expected one of '
                f'{sorted(simulation.burners)}'
            )
    elif not result.burned:
        short = {
            who: n
            for who, n in result.compiles.items()
            if n < simulation.rules.required
        }
        if short:
            rules.append(
                'the run ended with no burnout before every coder compiled '
                f'{simulation.rules.required} times: {short}'
            )
    if not timing:
        timings = []
    return rules, timings


def summary(simulation: Simulation, output: str) -> str:
    """Summarise a simulation's outcome in one line."""
    result = replay(output, simulation.rules)
    if result.burned:
        return f'coder {result.burned[0]} burned out at {result.burned[1]} ms'
    return (
        f'{len(output.splitlines())} log lines, every coder compiled ≥'
        f' {simulation.rules.required}'
    )
