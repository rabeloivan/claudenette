"""Running the student's a_maze_ing.py: headless (no display reached), with a
time limit and captured output; Program keeps the configuration file and the
runs, crash() tells a crash or a timeout from an ordinary exit."""
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import time
from typing import Optional, Union

from .cases import OUTPUT


MAIN = 'a_maze_ing.py'
TIMEOUT = 30          # seconds for one run to write its maze
SETTLE = 0.5          # the output file must stop changing for this long
CAPTURE = 200_000     # bytes of stdout/stderr kept per run
# The program is interactive after it writes the maze (ruling 4): Claudenette
# closes stdin, keeps any display off the screen where it can, and stops the
# program once the maze file is complete.
HEADLESS = {
    'SDL_VIDEODRIVER': 'dummy',
    'MPLBACKEND': 'Agg',
    'PYTHONDONTWRITEBYTECODE': '1',
    'NO_COLOR': '1',
    'TERM': 'dumb',
    'PYTHONUNBUFFERED': '1',
}
# Matched against the exception line only (the last line of a traceback), never
# against the student's own code in the frames above it.
DISPLAY_ERROR = re.compile(
    r'TclError|_curses\.error|cannot open display|no display|\bDISPLAY\b|'
    r'X11|Xlib|\bmlx\b|pygame\.error|video system',
    re.IGNORECASE,
)
MISSING_MODULE = re.compile(r"ModuleNotFoundError: No module named '([\w.]+)'")


class Run:
    """One run of the student's program on one configuration file."""

    def __init__(self, output: str, error: str, code: Optional[int],
                 timed_out: bool, maze_bytes: Optional[bytes]) -> None:
        """Keep what one run produced."""
        self.output, self.error, self.code = output, error, code
        self.timed_out, self.maze_bytes = timed_out, maze_bytes

    @property
    def text(self) -> str:
        """Return stdout and stderr together."""
        return (self.output + self.error).strip()

    @property
    def traceback(self) -> bool:
        """Whether the run printed a traceback."""
        return 'Traceback (most recent call last)' in self.output + self.error

    @property
    def exception(self) -> str:
        """The last line of the traceback: the exception and its message."""
        text = self.error if 'Traceback' in self.error else self.output
        lines = [
            line.strip() for line in text.strip().splitlines() if line.strip()
        ]
        return lines[-1] if lines else ''

    @property
    def display_failure(self) -> bool:
        """Whether the run failed for want of a display."""
        return self.traceback and bool(DISPLAY_ERROR.search(self.exception))


class Program:
    """The student's program, run on configurations in a scratch directory."""

    def __init__(self, project: Union[str, Path],
                 scratch: Union[str, Path]) -> None:
        """Run the project from its scratch copy."""
        self.project, self.scratch = Path(project), Path(scratch)
        self.env = {**os.environ, **HEADLESS}
        # Modules the submission itself provides: a missing one is the
        # student's bug.
        self.local = {p.stem for p in self.project.rglob('*.py')} | {
            p.parent.name for p in self.project.rglob('__init__.py')}
        self.count = 0
        self.last = ''

    def call(self) -> str:
        """The command line of the last run, with the configuration Claudenette
        wrote."""
        return shlex.join(['python3', MAIN, self.last])

    def run(self, text: Optional[str], name: Optional[str] = None) -> Run:
        """Write the configuration (None = a missing file), run, return a
        Run."""
        self.count += 1
        name = name or f'claudenette_config_{self.count:02}.txt'
        config = self.scratch / name
        self.last = name
        if text is not None:
            config.write_text(text, encoding='utf-8')
        target = self.project / OUTPUT
        target.unlink(missing_ok=True)
        out_path, err_path = (
            self.scratch / 'stdout.txt',
            self.scratch / 'stderr.txt',
        )
        with open(out_path, 'wb') as out, open(err_path, 'wb') as err:
            process = subprocess.Popen(
                [sys.executable, '-B', MAIN, str(config)],
                cwd=self.project,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                start_new_session=True,
            )
            timed_out = self._wait(process, target)
        output = out_path.read_bytes()[:CAPTURE].decode('utf-8', 'replace')
        error = err_path.read_bytes()[:CAPTURE].decode('utf-8', 'replace')
        maze = target.read_bytes() if target.is_file() else None
        return Run(output, error, process.returncode, timed_out, maze)

    def _wait(self, process: subprocess.Popen, target: Path) -> bool:
        """Wait for the program to exit or settle on target; return
        whether it timed out.
        """
        deadline = time.monotonic() + TIMEOUT
        last: Optional[int] = None
        stable_since = 0.0
        while time.monotonic() < deadline:
            if process.poll() is not None:
                return False
            if target.is_file():
                size = target.stat().st_size
                if size and size == last:
                    if time.monotonic() - stable_since >= SETTLE:
                        self._stop(process)
                        return False
                else:
                    last, stable_since = size, time.monotonic()
            time.sleep(0.05)
        self._stop(process)
        return True

    @staticmethod
    def _stop(process: subprocess.Popen) -> None:
        """Terminate a process group, then kill it if needed."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                process.wait(timeout=2)
                return
            except subprocess.TimeoutExpired:
                continue

    def unavailable(self, run: Run) -> str:
        """Why this run says nothing about the submission, or ''."""
        match = MISSING_MODULE.search(run.error + run.output)
        if match and match.group(1).split('.')[0] not in self.local:
            return (
                f'the program needs the module {match.group(1)}, which is not'
                ' installed for this Python (run your Makefile\'s install'
                ' rule first)'
            )
        if run.maze_bytes is None and run.display_failure:
            return (
                'the program\'s display could not start here, before the maze'
                ' was written'
            )
        return ''


def crash(run: Run) -> str:
    """Describe how a run failed: timeout, traceback or exit code."""
    if run.timed_out and run.maze_bytes is None:
        return f'no maze was written within {TIMEOUT} s'
    # A display that cannot start after a complete maze was written is this
    # machine's limit, not a crash of the generator (ruling 4).
    if run.traceback and not (
        run.maze_bytes is not None and run.display_failure
    ):
        return 'a Python traceback' + (
            f' ({run.exception[:120]})' if run.exception else ''
        )
    return ''
