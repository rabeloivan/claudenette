"""The two Pac-Man entries: static checks, then the program's command line and configuration.

The game is started, never played: each run either must end with a clear message
(command-line errors) or must still be running after a few seconds (configurations).
A display the machine cannot provide makes the entry UNKNOWN, never KO.
"""
import atexit
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shlex
import shutil
import signal
import subprocess
import tempfile
import time

from tests.call_me_maybe.runner import _check_factory
from tests.python_project import MYPY_FLAGS, copy_tree, crash_signal, docstring_errors, \
    makefile_errors, python_files
from tests.python_tree import run_tree_tool
from tests.python_verdicts import record_mypy
from utils.reporting import function_report
from utils.runner import TestInconclusive, TestUnavailable
from utils.ui import (CasePresentation, print_command_execution, print_exercise_result,
                      print_test_section, print_test_unknown, running)
from .checks import (LAUNCHER, graphics_library, maze_package, management_directory,
                     packaging_files)

ALIVE = 5            # seconds a configuration must keep the game running
END_LIMIT = 20       # seconds a command-line error has to end the program
CAPTURE = 200_000    # bytes of output kept per run
TRACEBACK = 'Traceback (most recent call last)'
SHOWN = 'python3 ' + LAUNCHER


def _traceback(text):
    return TRACEBACK in text


class Run:
    """One run of pac-man.py."""

    def __init__(self, output, code, seconds, alive):
        self.output, self.code, self.seconds, self.alive = output, code, seconds, alive

    @property
    def lines(self):
        return [line.strip() for line in self.output.splitlines() if line.strip()]

    def tail(self, size=300):
        return self.output.strip()[-size:]

    @property
    def killed(self):
        """The crash signal's name (a direct child, or 128 + N behind xvfb-run), or ''."""
        return crash_signal(self.code)

    def ending(self):
        """How the program ended, for a 'got' line."""
        if self.killed:
            return f'killed by {self.killed} after {self.seconds:.1f} s (exit {self.code})'
        return f'ended after {self.seconds:.1f} s (exit {self.code})'


class Program:
    """The student's interpreter, a scratch copy and the display it needs."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.library = graphics_library(self.root)
        self.temp = Path(tempfile.mkdtemp(prefix='claudenette-pac-man-'))
        atexit.register(shutil.rmtree, self.temp, True)
        self.project = copy_tree(self.root, self.temp / 'project')
        home = self.temp / 'home'
        home.mkdir()
        self.env = {**os.environ, 'HOME': str(home), 'XDG_DATA_HOME': str(home / 'data'),
                    'XDG_CONFIG_HOME': str(home / 'config'), 'SDL_VIDEODRIVER': 'dummy',
                    'SDL_AUDIODRIVER': 'dummy', 'PYGAME_HIDE_SUPPORT_PROMPT': '1',
                    'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1',
                    'NO_COLOR': '1', 'TERM': 'dumb'}
        self.env.pop('VIRTUAL_ENV', None)
        self.python = self._interpreter()
        self.wrapper = []
        self.shown_python = 'python3'

    def _interpreter(self):
        """The project's virtual environment, else the python3 on PATH."""
        for name in ('.venv', 'venv'):
            candidate = self.root / name / 'bin' / 'python'
            if candidate.exists() or candidate.is_symlink():
                return str(candidate)
        return shutil.which('python3') or 'python3'

    def _probe(self, code, limit=60):
        try:
            done = subprocess.run([*self.wrapper, self.python, '-c', code], cwd=self.project,
                                  env=self.env, capture_output=True, text=True,
                                  timeout=limit, stdin=subprocess.DEVNULL,
                                  start_new_session=True)
        except subprocess.TimeoutExpired:
            return None, 'no answer within a minute'
        except OSError as exc:
            return None, str(exc)
        lines = (done.stdout + done.stderr).strip().splitlines()
        return done.returncode, lines[-1] if lines else ''

    def prepare(self):
        """Raise TestUnavailable when this machine cannot run the game at all."""
        where = Path(self.python)
        if where.is_symlink() and not where.exists():
            raise TestUnavailable(f'{where.relative_to(self.root)} points to a Python that '
                                  'does not exist on this machine (the environment was '
                                  'built elsewhere): run your Makefile\'s install rule here')
        code, last = self._probe('import sys; print(sys.version_info[:2])')
        if code != 0:
            raise TestUnavailable(f'{self.python} cannot run here ({last})')
        if self.library == 'mlx':
            if platform.system() != 'Linux':
                raise TestUnavailable('your game uses the MiniLibX, which runs only on Linux '
                                      '(its libmlx.so is built for Linux x86-64)')
            if not os.environ.get('DISPLAY'):
                if shutil.which('xvfb-run') is None:
                    raise TestUnavailable('your game uses the MiniLibX, which needs a display: '
                                          'no DISPLAY is set and xvfb-run is not installed')
                self.wrapper = ['xvfb-run', '-a', '-s', '-screen 0 1280x1024x24']
            code, last = self._probe(
                'from mlx import Mlx\n'
                'm = Mlx()\np = m.mlx_init()\nassert p, "mlx_init failed"\n'
                'w = m.mlx_new_window(p, 16, 16, "probe")\nassert w, "no window"\n'
                'm.mlx_destroy_window(p, w)\n')
            if code != 0:
                reason = ('a segmentation fault' if code in (-11, 139) else last or
                          f'exit {code}')
                raise TestUnavailable('the MiniLibX could not open a window here: ' + reason)
        elif self.library == 'pygame':
            code, last = self._probe(
                'import pygame\npygame.display.init()\npygame.display.set_mode((16, 16))\n'
                'pygame.quit()\n')
            if code != 0:
                raise TestUnavailable('pygame could not open a window here, with the '
                                      f'interpreter {self._name()}: {last} (run your '
                                      'Makefile\'s install rule first)')
        elif platform.system() == 'Linux' and not os.environ.get('DISPLAY'):
            # Neither MiniLibX nor pygame (whose dummy video driver needs no display): a
            # library this grader cannot drive headless runs under a virtual display.
            if shutil.which('xvfb-run') is None:
                raise TestUnavailable('your game uses neither the MiniLibX nor pygame, and '
                                      'this machine has no display: no DISPLAY is set and '
                                      'xvfb-run is not installed')
            self.wrapper = ['xvfb-run', '-a', '-s', '-screen 0 1280x1024x24']

    def _name(self):
        try:
            return str(Path(self.python).relative_to(self.root))
        except ValueError:
            return self.python

    def run(self, arguments, until_end):
        """Run pac-man.py; until_end: wait for it to end, else stop it after ALIVE s."""
        out_path = self.temp / 'output.txt'
        limit = END_LIMIT if until_end else ALIVE
        start = time.monotonic()
        with open(out_path, 'wb') as out:
            try:
                process = subprocess.Popen([*self.wrapper, self.python, LAUNCHER, *arguments],
                                           cwd=self.project, env=self.env,
                                           stdin=subprocess.DEVNULL, stdout=out,
                                           stderr=subprocess.STDOUT, start_new_session=True)
            except OSError as exc:
                raise TestUnavailable(f'{self.python} cannot be started: {exc}')
            alive = True
            with running('Running your game' if not until_end else 'Running your program'):
                while time.monotonic() - start < limit:
                    if process.poll() is not None:
                        alive = False
                        break
                    time.sleep(0.05)
            seconds = time.monotonic() - start
            if alive:
                _stop(process)
        output = out_path.read_bytes()[:CAPTURE].decode('utf-8', 'replace')
        return Run(output, None if alive else process.returncode, seconds, alive)


def _stop(process):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            process.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            continue


# Configuration helpers --------------------------------------------------------------

def find_config(root):
    """The configuration the Makefile's run rule passes, else a .json at the root."""
    root = Path(root)
    try:
        done = subprocess.run(['make', '-n', 'run'], cwd=root, capture_output=True,
                              text=True, timeout=30)
        words = shlex.split(done.stdout) if done.returncode == 0 else []
    except (subprocess.TimeoutExpired, OSError, ValueError):
        words = []
    for word in words:
        if word.endswith('.json') and (root / word).is_file():
            return word
    candidates = [p.name for p in sorted(root.glob('*.json'))
                  if p.is_file() and 'score' not in p.name.lower()]
    if 'config.json' in candidates:
        return 'config.json'
    return candidates[0] if candidates else None


def without_comments(text):
    """The configuration with its whole-line # and // comments removed."""
    return '\n'.join('' if line.lstrip().startswith(('#', '//')) else line
                     for line in text.splitlines())


def with_comments(text):
    """# comment lines at column 0: first line, after the opening brace, last line."""
    lines = text.splitlines()
    opening = next((i for i, line in enumerate(lines) if '{' in line), 0)
    lines.insert(opening + 1, '# claudenette: a comment line inside the object')
    return ('# claudenette: a comment line before the object\n' + '\n'.join(lines)
            + '\n# claudenette: a comment line after the object\n')


def mutate_numbers(value, replacement):
    """Every number (bools excepted), at any depth, replaced."""
    if isinstance(value, dict):
        return {key: mutate_numbers(item, replacement) for key, item in value.items()}
    if isinstance(value, list):
        return [mutate_numbers(item, replacement) for item in value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return replacement
    return value


SCORE_WORDS = ('score', 'high', 'save', 'leader', 'record', 'best')
SCORES_FILE = 'claudenette_scores.json'


def _scores_target(original):
    """The corrupted file's path: the original's folder (inside the copy), our name."""
    path = PurePosixPath(original.strip().replace('\\', '/'))
    if path.is_absolute() or original.strip().startswith('~') or '..' in path.parts:
        return SCORES_FILE
    return str(path.parent / SCORES_FILE) if str(path.parent) != '.' else SCORES_FILE


def redirect_scores(value):
    """(config, targets, why): the highscore file's path renamed to a corrupted copy's.

    The .json strings whose key or value names scores (score, high, save, ...) are the
    highscore file; with none, a single .json string is. Several unnamed ones are
    ambiguous: no target, and why says so (level files must not be broken by us).
    """
    found = []

    def collect(item, key):
        if isinstance(item, dict):
            for name, sub in item.items():
                collect(sub, str(name))
        elif isinstance(item, list):
            for sub in item:
                collect(sub, key)
        elif isinstance(item, str) and item.strip().lower().endswith('.json'):
            found.append((key, item))
    collect(value, '')
    named = [item for key, item in found
             if any(word in (key + ' ' + item).lower() for word in SCORE_WORDS)]
    chosen = set(named) if named else {found[0][1]} if len(found) == 1 else set()
    if not chosen:
        why = ('names no .json file' if not found else
               f'names {len(found)} .json files and none of them for the highscores')
        return value, [], why

    def walk(item):
        if isinstance(item, dict):
            return {key: walk(sub) for key, sub in item.items()}
        if isinstance(item, list):
            return [walk(sub) for sub in item]
        if isinstance(item, str) and item in chosen:
            return _scores_target(item)
        return item
    return walk(value), sorted({_scores_target(item) for item in chosen}), ''


# Entries -----------------------------------------------------------------------------

def _static(root):
    counter = [0, 0]
    check = _check_factory(counter)
    print_command_execution('Python tests for Pac-Man (nothing runs)')
    files = [str(p) for p in python_files(root)]

    print_test_section("Type checking (the subject's lint flags)")
    print_command_execution('mypy ' + ' '.join(MYPY_FLAGS) + ' . (virtual environments and '
                            'build output excluded)')
    if files:
        try:
            ok, diagnostic = run_tree_tool('mypy', files, files, root=str(root),
                                           extra_flags=MYPY_FLAGS)
        except subprocess.TimeoutExpired:
            ok, diagnostic = False, 'mypy timed out'
    else:
        ok, diagnostic = False, 'no Python file in the repository'
    record_mypy(ok)
    check(ok, "passes mypy with the subject's flags", 'no mypy error', diagnostic,
          title='Type annotations', value='mypy passed')

    print_test_section('Project')
    errors = docstring_errors(root)
    check(not errors, 'a docstring on every function and class', 'PEP 257 docstrings',
          '; '.join(errors[:5]), title='Docstrings', value='everywhere')
    errors = makefile_errors(root)
    check(not errors, 'Makefile rules', 'install, run, debug, clean and lint (flake8 and mypy '
          "with the subject's flags)", '; '.join(errors[:5]), title='Makefile',
          value='five rules')
    launcher = (Path(root) / LAUNCHER).is_file()
    check(launcher, f'{LAUNCHER} at the repository root', f'{LAUNCHER} (the subject runs '
          f'"{SHOWN} config.json")', f'no {LAUNCHER} at the root', title='Launcher',
          value=LAUNCHER)

    print_test_section('Maze, packaging and project management')
    module, how = maze_package(root)
    check(module is not None, 'the maze comes from the assigned package',
          'an imported maze package from outside your repository, shipped as a wheel or '
          'sdist or declared as a dependency (never your own generator)', how,
          title='External maze package', value=f'{module}, {how}' if module else '')
    found = packaging_files(root)
    check(bool(found), 'a packaging script or spec at the root',
          'a root file that builds the package (a .spec, or a script or Makefile running '
          'PyInstaller, Nuitka, cx_Freeze, butler...)', 'no root file names a packaging tool',
          title='Packaging', value=', '.join(found))
    directory = management_directory(root)
    check(directory is not None, 'a project-management subdirectory',
          'a subdirectory holding your project-management documents (named for them, or '
          "linked from the README's Project Management section)",
          'no such subdirectory with documents in it', title='Project management',
          value=f'{directory}/' if directory else '')
    return counter


def _ended(check, run, description, call, title):
    """A command-line error: the program ends, says why, no traceback."""
    problem = ('still running after ' + f'{END_LIMIT} s' if run.alive else
               'a Python traceback: ' + run.tail() if _traceback(run.output) else
               run.ending() if run.killed else
               'no message at all' if not run.lines else '')
    check(not problem, description, 'a clear message, no traceback, the program ends',
          problem, call=call, title=title, value='clear message')


def _started(check, run, description, call, title, baseline=None, value='still running'):
    """A configuration: the game is still running after ALIVE s, with no traceback;
    with a baseline, it also printed a message the student's own config does not."""
    problem = ''
    if _traceback(run.output):
        problem = 'a Python traceback: ' + run.tail()
    elif not run.alive:
        problem = run.ending() + (': ' + run.tail() if run.lines else ', with no message')
    elif baseline is not None:
        new = [line for line in run.lines if line not in baseline]
        if not new:
            problem = (f'still running after {ALIVE} s, but no message about the faulty '
                       'values (nothing printed that your own configuration does not print)')
        else:
            value = new[0][:80]
    expected = (f'still running after {ALIVE} s, no traceback' if baseline is None else
                f'a message about the faulty values, still running after {ALIVE} s, '
                'no traceback')
    check(not problem, description, expected, problem, call=call, title=title, value=value)
    return not problem


def _run(root):
    print_command_execution(f'{SHOWN} with faulty command lines and configurations (in a '
                            'scratch copy; the game is started, never played)')
    program = Program(root)
    with running('Checking that your game can open a window here'):
        program.prepare()
    project = program.project
    counter = [0, 0]
    check = _check_factory(counter)
    notes = []

    def unknown(description, title, call, expected, why, note):
        print_test_unknown(counter[1] + 1, description, presentation=CasePresentation(
            title, call=call, expected=expected, actual=why))
        notes.append(note)

    config = find_config(program.root)

    print_test_section('Command line (a clear message, never a traceback)')
    (project / 'folder.json').mkdir(exist_ok=True)
    (project / 'notes.json').write_text('These are notes, not JSON.\n', encoding='utf-8')
    (project / 'broken.json').write_text('{\n    "lives": 3,\n    "levels": [\n',
                                         encoding='utf-8')
    cases = [
        ('no argument', [], 'No argument'),
        ('two arguments', [config or 'config.json'] * 2, 'Two arguments'),
        ('a missing file', ['missing.json'], 'Missing file'),
        ('a directory', ['folder.json'], 'Directory'),
        ('a file that is not JSON', ['notes.json'], 'Not JSON'),
        ('malformed JSON', ['broken.json'], 'Malformed JSON'),
    ]
    for description, arguments, title in cases:
        run = program.run(arguments, until_end=True)
        _ended(check, run, f'handles {description}', shlex.join([SHOWN, *arguments]), title)

    print_test_section('Your configuration')
    if config is None:
        check(False, 'a configuration file', 'the .json your Makefile\'s run rule passes, or '
              'one at the root', 'none found', title='Configuration file')
        return counter, notes
    folder = PurePosixPath(config).parent

    def beside(name):
        """The argument for a file placed beside the configuration."""
        return str(folder / name) if str(folder) != '.' else name

    run = program.run([config], until_end=False)
    baseline = set(run.lines)
    _started(check, run, f'{config} starts the game', shlex.join([SHOWN, config]),
             'Your configuration')
    text = (program.root / config).read_text(encoding='utf-8', errors='replace')
    commented = beside('claudenette_comments.json')
    (project / commented).write_text(with_comments(text), encoding='utf-8')
    run = program.run([commented], until_end=False)
    _started(check, run, 'lines starting with # are ignored',
             f'{SHOWN} {commented}  (# lines added to {config})',
             'Comment lines')

    print_test_section('Faulty configuration (clamp to defaults, log a message, continue)')
    try:
        data = json.loads(without_comments(text))
    except ValueError:
        data = None
    faulty = [
        ('an unknown key is ignored', 'claudenette_unknown_key.json', 'Unknown key', False,
         lambda d: {**d, 'claudenette_unknown_key': [1, 'two']} if isinstance(d, dict) else d),
        ('every number set to -1', 'claudenette_negative.json', 'Negative values', True,
         lambda d: mutate_numbers(d, -1)),
        ('every number set to "x"', 'claudenette_text.json', 'Values of the wrong type', True,
         lambda d: mutate_numbers(d, 'x')),
        ('every key missing ({})', 'claudenette_empty.json', 'Missing keys', True,
         lambda d: {}),
    ]
    for description, name, title, message, change in faulty:
        name = beside(name)
        call = f'{SHOWN} {name}  ({description} in {config})'
        if data is None:
            unknown(description, title, call, 'the game keeps running',
                    f'{config} is not JSON once its comment lines are removed',
                    f'{config} could not be read as JSON once its whole-line comments were '
                    'removed, so the faulty configurations could not be built from it.')
            continue
        (project / name).write_text(json.dumps(change(data), indent=4), encoding='utf-8')
        run = program.run([name], until_end=False)
        _started(check, run, description, call, title, baseline if message else None)

    title = 'Corrupted highscore file'
    scores_config = beside('claudenette_scores_config.json')
    call = f'{SHOWN} {scores_config}  (its highscore file is not JSON)'
    redirected, targets, why = redirect_scores(data) if data is not None \
        else (None, [], 'is not JSON once its comment lines are removed')
    if not targets:
        unknown('a corrupted highscore file', title, call, 'the game keeps running',
                f'{config} {why}',
                f'{config} {why}, so a corrupted highscore file could not be set up.')
    else:
        # The game may resolve the path from its working directory or from the
        # configuration's folder: the corrupted file is in both.
        for target in targets:
            for place in {project / target, project / str(folder) / target}:
                place.parent.mkdir(parents=True, exist_ok=True)
                place.write_text('{"scores": [ this is not json', encoding='utf-8')
        (project / scores_config).write_text(json.dumps(redirected, indent=4),
                                             encoding='utf-8')
        run = program.run([scores_config], until_end=False)
        _started(check, run, 'a corrupted highscore file', call, title)
    return counter, notes


def _report(name, body, path):
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    with function_report(name) as group:
        result = body(root)
        counter, notes = result if isinstance(result, tuple) else (result, [])
        passed, total = counter
        print_exercise_result(name, passed, total)
        success = total > 0 and passed == total
        if group is not None:
            group.success = success
        if success and notes:
            raise TestInconclusive(' '.join(notes))
        return success


def run_static(path):
    return _report('pac-man', _static, path)


def run_program(path):
    return _report('pac-man run', _run, path)
