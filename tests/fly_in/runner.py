"""Structure, mypy, parser, simulation and performance checks for fly-in."""
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from tests.python_tree import run_tree_tool
from tests.python_verdicts import record_mypy
from utils.reporting import function_report
from utils.runner import TestUnavailable, run_test_case
from utils.ui import (CasePresentation, home_path, print_command_execution, print_exercise_result,
                      print_test_fail, print_test_pass, print_test_section)
from .cases import BENCH, INVALID, SOLVABLE, UNSOLVABLE
from tests.python_project import copy_tree

from .checks import IGNORED, MYPY_FLAGS, makefile_errors, python_files, structure_errors
from .model import MAP_SHA256, OPTIMA, parse_map, replay, turn_lines

HERE = Path(__file__).resolve().parent
MAPS = HERE / 'maps'
SLACK = 1.25  # "a solution within 25% of the optimum is acceptable" (performance)
TIMEOUT = 60
# The subject asks for visual feedback; a window must not block a grading run.
HEADLESS = {'SDL_VIDEODRIVER': 'dummy', 'MPLBACKEND': 'Agg', 'PYTHONDONTWRITEBYTECODE': '1',
            'NO_COLOR': '1', 'TERM': 'dumb'}
ENTRY_POINTS = ('main.py', 'fly_in.py', 'fly-in.py', 'flyin.py', 'app.py', 'run.py')


def subject_map(name, root):
    """The subject map's text: Claudenette's copy, else an identical one in root."""
    want = MAP_SHA256[name]
    candidates = [MAPS / name] + sorted(
        p for p in Path(root).rglob(Path(name).name)
        if not any(part in IGNORED or part == '.git' for part in p.parts))
    for path in candidates:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if hashlib.sha256(data).hexdigest() == want:
            return data.decode('utf-8')
    return None


def subject_maps(root, names):
    """{name: text} for every map, or TestUnavailable naming the missing ones."""
    found = {name: subject_map(name, root) for name in names}
    missing = [name for name, text in found.items() if text is None]
    if missing:
        raise TestUnavailable(
            "Claudenette needs the subject's maps to grade performance. Keep the subject's "
            f'maps folder, with its file names and unchanged contents, in your repository '
            f'(any folder), or copy it to {home_path(MAPS)}. Missing: ' + ', '.join(missing))
    return found


def entry_point(root):
    """The command that runs the program: python3 <main> <map> (ruling 1)."""
    for name in ENTRY_POINTS:
        if (root / name).is_file():
            return [name]
    for package in sorted(p.parent for p in root.glob('*/__main__.py')):
        if package.name not in IGNORED:
            return ['-m', package.name]
    for name in ENTRY_POINTS:
        found = sorted(p for p in root.glob(f'*/{name}') if p.parent.name not in IGNORED)
        if found:
            return [found[0].relative_to(root).as_posix()]
    return None


class Program:
    def __init__(self, project, command, maps):
        self.project, self.command, self.maps = project, command, maps
        self.env = {**os.environ, **HEADLESS}
        self.env.pop('DISPLAY', None)

    def run(self, name, text):
        path = self.maps / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        output, error, code = run_test_case(sys.executable, args=['-B', *self.command, str(path)],
                                           cwd=self.project, env=self.env, timeout=TIMEOUT)
        return output, error, code

    def call(self, name):
        return shlex.join(['python3', *self.command, name])


def crashed(output, error, code):
    if code < 0:
        return 'timed out' if error == 'TIMEOUT' else f'killed by signal {-code}'
    if 'Traceback (most recent call last)' in output + error:
        return 'a Python traceback instead of an error message'
    return ''


def solve(program, name, text, best=None):
    """(ok, detail, turns) for one solvable map."""
    output, error, code = program.run(name, text)
    problem = crashed(output, error, code)
    if problem:
        return False, problem + (': ' + error.strip()[-300:] if error.strip() else ''), None
    network = parse_map(text)
    result = replay(network, output)
    problems = list(result.problems)
    if result.delivered != network.drones:
        problems.append(f'{result.delivered} of {network.drones} drones reached the end')
    if problems:
        return False, '; '.join(problems[:3]), result.turns
    detail = f'{result.turns} turns, every drone delivered'
    if best is not None:
        limit = int(best * SLACK)
        detail = f'{result.turns} turns (optimum {best}, limit {limit})'
        if result.turns > limit:
            return False, detail, result.turns
    return True, detail, result.turns


def _check_factory(counter):
    def check(ok, description, expected, actual, call=None, title=None, value=''):
        counter[1] += 1
        view = CasePresentation(title or description, value if ok else '', call=call,
                                expected=expected, actual=None if ok else actual)
        if ok:
            counter[0] += 1
            print_test_pass(counter[1], description, presentation=view)
        else:
            print_test_fail(counter[1], description, expected=expected, actual=actual,
                            presentation=view)
        return ok
    return check


def _mandatory(root):
    counter = [0, 0]
    check = _check_factory(counter)
    print_command_execution('Python tests for fly-in')
    files = [str(p) for p in python_files(root)]

    print_test_section('Type checking (the subject\'s lint flags)')
    print_command_execution('mypy ' + ' '.join(MYPY_FLAGS) + ' .')
    try:
        ok, diagnostic = run_tree_tool('mypy', files, files, root=str(root),
                                       extra_flags=MYPY_FLAGS)
    except subprocess.TimeoutExpired:
        ok, diagnostic = False, 'mypy timed out'
    record_mypy(ok)
    check(ok, 'passes mypy with the subject\'s flags', 'no mypy error', diagnostic,
          title='Type annotations', value='mypy passed')

    print_test_section('Structure')
    errors = structure_errors(root)
    check(not errors, 'object-oriented, with docstrings', 'every function in a class except '
          'main(), a docstring on every function and class', '; '.join(errors[:5]),
          title='Structure', value='classes and docstrings')

    with tempfile.TemporaryDirectory(prefix='claudenette-fly-in-') as directory:
        temp = Path(directory)
        project = copy_tree(root, temp / 'project')
        errors = makefile_errors(project)
        check(not errors, 'Makefile has install, run, debug, clean and lint', 'the five rules, '
              'lint with flake8 and the subject\'s mypy flags', '; '.join(errors),
              title='Makefile', value='rules present')
        command = entry_point(project)
        if not check(command is not None, 'an entry point runs the program',
                     'one of ' + ', '.join(ENTRY_POINTS) + ' or a package __main__.py',
                     'none found', title='Entry point', value='found'):
            return counter
        program = Program(project, command, temp / 'claudenette-maps')

        print_test_section('Invalid maps (a clear error naming the line)')
        for index, (description, text, line) in enumerate(INVALID):
            name = f'invalid_{index:02}.txt'
            output, error, code = program.run(name, text)
            problem = crashed(output, error, code)
            message = (output + error).strip()
            if not problem and turn_lines(output):
                problem = 'the program simulated an invalid map'
            if not problem and not any(str(line) == token.strip('.,:;()[]#')
                                       for token in message.replace(':', ' ').split()):
                problem = f'the message does not name line {line}'
            check(not problem, f'rejects {description}', f'an error that names line {line}, '
                  'no traceback, no simulation', f'{problem}; got {message[:200]!r}',
                  call=program.call(name), title=f'Rejects {description}', value=f'line {line}')

        print_test_section('Unsolvable maps (reported, no crash, no endless run)')
        for index, (description, text) in enumerate(UNSOLVABLE):
            name = f'unsolvable_{index:02}.txt'
            output, error, code = program.run(name, text)
            problem = crashed(output, error, code)
            network = parse_map(text)
            if not problem and replay(network, output).delivered:
                problem = 'drones reached an end that cannot be reached'
            if not problem and not (output + error).strip():
                problem = 'nothing was reported'
            check(not problem, f'reports {description}', 'a clear report, no traceback, the '
                  'run ends', f'{problem}; got {(output + error).strip()[:200]!r}',
                  call=program.call(name), title=f'Unsolvable — {description}', value='reported')

        print_test_section('Claudenette maps (every move replayed against the rules)')
        for index, (description, text) in enumerate(SOLVABLE):
            name = f'solvable_{index:02}.txt'
            ok, detail, _ = solve(program, name, text)
            check(ok, f'{description} — {detail}' if ok else description, 'valid moves, every '
                  'drone delivered', detail, call=program.call(name), title=description,
                  value=detail)

        print_test_section(f'Subject maps (valid moves, at most {SLACK:g} × the optimum)')
        try:
            texts = subject_maps(root, [b.name for b in BENCH if b.graded])
        except TestUnavailable as exc:
            counter.append(str(exc))
            texts = {}
        for bench in BENCH:
            if not bench.graded or bench.name not in texts:
                continue
            best = OPTIMA[bench.name]
            ok, detail, _ = solve(program, bench.name, texts[bench.name], best)
            check(ok, f'{bench.name} — {detail}' if ok else bench.name,
                  f'valid moves, at most {int(best * SLACK)} turns', detail,
                  call=program.call(bench.name), title=bench.name, value=detail)
    return counter


def _bonus(root):
    counter = [0, 0]
    check = _check_factory(counter)
    print_command_execution('Python tests for fly-in bonus')
    print_test_section('Optimal routes on every subject map, the challenger included')
    with tempfile.TemporaryDirectory(prefix='claudenette-fly-in-bonus-') as directory:
        temp = Path(directory)
        project = copy_tree(root, temp / 'project')
        command = entry_point(project)
        if not check(command is not None, 'an entry point runs the program', 'an entry point',
                     'none found', title='Entry point'):
            return counter
        program = Program(project, command, temp / 'claudenette-maps')
        try:
            texts = subject_maps(root, [b.name for b in BENCH])
        except TestUnavailable as exc:
            counter.append(str(exc))
            texts = {}
        for bench in [b for b in BENCH if b.name in texts]:
            best = OPTIMA[bench.name]
            ok, detail, turns = solve(program, bench.name, texts[bench.name])
            ok = ok and turns == best
            detail = detail if turns is None else f'{turns} turns (optimum {best})'
            check(ok, f'{bench.name} — {detail}' if ok else bench.name,
                  f'valid moves in exactly {best} turns', detail,
                  call=program.call(bench.name), title=bench.name, value=detail)
    return counter


def _report(name, body, path):
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    with function_report(name) as group:
        passed, total, *unavailable = body(root)
        print_exercise_result(name, passed, total)
        success = total > 0 and passed == total
        if success and unavailable:
            raise TestUnavailable(unavailable[0])
        if group is not None:
            group.success = success
        return success


def run_mandatory(path):
    return _report('fly-in', _mandatory, path)


def run_bonus(path):
    return _report('fly-in bonus', _bonus, path)
