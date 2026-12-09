"""Starting the student's Pac-Man: a scratch copy with its own virtual
environment, the display it needs (a real one, or xvfb-run on Linux), and one
run that either ends or is stopped after a few seconds."""
import atexit
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import tempfile
import time
from typing import Optional, Sequence, Union

from tests.python_project import copy_tree, crash_signal
from utils.runner import TestUnavailable, run_capped
from utils.ui import running

from .checks import LAUNCHER, graphics_library


ALIVE = 5            # seconds a configuration must keep the game running


END_LIMIT = 20       # seconds a command-line error has to end the program


CAPTURE = 200_000    # bytes of output kept per run


TRACEBACK = 'Traceback (most recent call last)'


def shows_traceback(text: str) -> bool:
    """Whether text holds a traceback."""
    return TRACEBACK in text


class Run:
    """One run of pac-man.py."""

    def __init__(self, output: str, code: Optional[int], seconds: float,
                 alive: bool) -> None:
        """Keep what one run produced."""
        self.output, self.code, self.seconds, self.alive = (
            output,
            code,
            seconds,
            alive,
        )

    @property
    def lines(self) -> list[str]:
        """Return the output's non-empty lines."""
        return [
            line.strip() for line in self.output.splitlines() if line.strip()
        ]

    def tail(self, size: int = 300) -> str:
        """Return the end of the output."""
        return self.output.strip()[-size:]

    @property
    def killed(self) -> str:
        """The crash signal's name (a direct child, or 128 + N behind
        xvfb-run), or ''."""
        return crash_signal(self.code)

    def ending(self) -> str:
        """How the program ended, for a 'got' line."""
        if self.killed:
            return (
                f'killed by {self.killed} after {self.seconds:.1f} s (exit'
                f' {self.code})'
            )
        return f'ended after {self.seconds:.1f} s (exit {self.code})'


class Program:
    """The student's interpreter, a scratch copy and the display it needs."""

    def __init__(self, root: Union[str, Path]) -> None:
        """Prepare to run the project at root with its interpreter."""
        self.root = Path(root).resolve()
        self.library = graphics_library(self.root)
        self.temp = Path(tempfile.mkdtemp(prefix='claudenette-pac-man-'))
        atexit.register(shutil.rmtree, self.temp, True)
        self.project = copy_tree(self.root, self.temp / 'project')
        home = self.temp / 'home'
        home.mkdir()
        self.env = {
            **os.environ,
            'HOME': str(home),
            'XDG_DATA_HOME': str(home / 'data'),
            'XDG_CONFIG_HOME': str(home / 'config'),
            'SDL_VIDEODRIVER': 'dummy',
            'SDL_AUDIODRIVER': 'dummy',
            'PYGAME_HIDE_SUPPORT_PROMPT': '1',
            'PYTHONDONTWRITEBYTECODE': '1',
            'PYTHONUNBUFFERED': '1',
            'NO_COLOR': '1',
            'TERM': 'dumb',
        }
        self.env.pop('VIRTUAL_ENV', None)
        self.python = self._interpreter()
        self.wrapper: list[str] = []
        self.shown_python = 'python3'

    def _interpreter(self) -> str:
        """The project's virtual environment, else the python3 on PATH."""
        for name in ('.venv', 'venv'):
            candidate = self.root / name / 'bin' / 'python'
            if candidate.exists() or candidate.is_symlink():
                return str(candidate)
        return shutil.which('python3') or 'python3'

    def _probe(self, code: str,
               limit: float = 60) -> tuple[Optional[int], str]:
        """Run Python code in the project's environment; return its
        exit code and output.
        """
        try:
            done = run_capped(
                [*self.wrapper, self.python, '-c', code],
                cwd=self.project,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=limit,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        except subprocess.TimeoutExpired:
            return None, 'no answer within a minute'
        except OSError as exc:
            return None, str(exc)
        lines = (done.stdout + done.stderr).strip().splitlines()
        return done.returncode, lines[-1] if lines else ''

    def prepare(self) -> None:
        """Raise TestUnavailable when this machine cannot run the game at
        all."""
        where = Path(self.python)
        if where.is_symlink() and not where.exists():
            raise TestUnavailable(
                f'{where.relative_to(self.root)} points to a Python that '
                'does not exist on this machine (the environment was '
                'built elsewhere): run your Makefile\'s install rule here'
            )
        code, last = self._probe('import sys; print(sys.version_info[:2])')
        if code != 0:
            raise TestUnavailable(f'{self.python} cannot run here ({last})')
        if self.library == 'mlx':
            if platform.system() != 'Linux':
                raise TestUnavailable(
                    'your game uses the MiniLibX, which runs only on Linux '
                    '(its libmlx.so is built for Linux x86-64)'
                )
            if not os.environ.get('DISPLAY'):
                if shutil.which('xvfb-run') is None:
                    raise TestUnavailable(
                        'your game uses the MiniLibX, which needs a display: '
                        'no DISPLAY is set and xvfb-run is not installed'
                    )
                self.wrapper = [
                    'xvfb-run',
                    '-a',
                    '-s',
                    '-screen 0 1280x1024x24',
                ]
            code, last = self._probe(
                'from mlx import Mlx\nm = Mlx()\np = m.mlx_init()\nassert p,'
                ' "mlx_init failed"\nw = m.mlx_new_window(p, 16, 16,'
                ' "probe")\nassert w, "no window"\nm.mlx_destroy_window(p,'
                ' w)\n'
            )
            if code != 0:
                reason = (
                    'a segmentation fault'
                    if code in (-11, 139)
                    else last or f'exit {code}'
                )
                raise TestUnavailable(
                    'the MiniLibX could not open a window here: ' + reason
                )
        elif self.library == 'pygame':
            code, last = self._probe(
                'import'
                ' pygame\npygame.display.init()\npygame.display.set_mode((16,'
                ' 16))\npygame.quit()\n'
            )
            if code != 0:
                raise TestUnavailable(
                    'pygame could not open a window here, with the '
                    f'interpreter {self._name()}: {last} (run your '
                    'Makefile\'s install rule first)'
                )
        elif platform.system() == 'Linux' and not os.environ.get('DISPLAY'):
            # Neither MiniLibX nor pygame (whose dummy video driver needs no
            # display): a library this grader cannot drive headless runs under
            # a virtual display.
            if shutil.which('xvfb-run') is None:
                raise TestUnavailable(
                    'your game uses neither the MiniLibX nor pygame, and '
                    'this machine has no display: no DISPLAY is set and '
                    'xvfb-run is not installed'
                )
            self.wrapper = ['xvfb-run', '-a', '-s', '-screen 0 1280x1024x24']

    def _name(self) -> str:
        """Return the interpreter's path relative to the project."""
        try:
            return str(Path(self.python).relative_to(self.root))
        except ValueError:
            return self.python

    def run(self, arguments: Sequence[str], until_end: bool) -> Run:
        """Run pac-man.py; until_end: wait for it to end, else stop it after
        ALIVE s."""
        out_path = self.temp / 'output.txt'
        limit = END_LIMIT if until_end else ALIVE
        start = time.monotonic()
        with open(out_path, 'wb') as out:
            try:
                process = subprocess.Popen(
                    [*self.wrapper, self.python, LAUNCHER, *arguments],
                    cwd=self.project,
                    env=self.env,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            except OSError as exc:
                raise TestUnavailable(
                    f'{self.python} cannot be started: {exc}'
                )
            alive = True
            with running(
                'Running your game'
                if not until_end
                else 'Running your program'
            ):
                while time.monotonic() - start < limit:
                    if process.poll() is not None:
                        alive = False
                        break
                    time.sleep(0.05)
            seconds = time.monotonic() - start
            if alive:
                _stop(process)
        output = out_path.read_bytes()[:CAPTURE].decode('utf-8', 'replace')
        return Run(
            output, None if alive else process.returncode, seconds, alive
        )


def _stop(process: subprocess.Popen) -> None:
    """Terminate a process group, then kill it if needed."""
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
