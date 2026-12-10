"""A scratch copy of the student's project for one entry: synced once with uv
(offline, frozen), commands run in it with a time limit, removed at exit; the
entries share one Workspace per project."""
import atexit
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any, Optional, Sequence, Union

from tests.call_me_maybe.runner import environment
from tests.python_project import ignored_part
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, running
from utils.runner import run_capped

from . import data
from .checks import local_product


RUN = ['uv', 'run', '--offline', '--frozen', 'python', '-m', 'src']


SYNC_TIMEOUT = 900


class Workspace:
    """A scratch copy of the submission with the subject's data, built once per
    run."""

    def __init__(self, root: Union[str, Path]) -> None:
        """Prepare a scratch directory for the project at root."""
        self.root = Path(root)
        self.temp = Path(tempfile.mkdtemp(prefix='claudenette-rag-'))
        atexit.register(shutil.rmtree, self.temp, True)
        self.project = self.temp / 'project'
        # None: index not run yet; else whether it succeeded
        self.indexed: Any = None

    def copy(self) -> None:
        """Copy the project into the scratch directory."""
        def ignored(directory: str, names: list[str]) -> list[str]:
            """Return the names copytree skips in a directory."""
            here = (
                Path(directory)
                .resolve()
                .relative_to(self.root.resolve())
                .parts
            )
            return [n for n in names if n == '.git' or ignored_part(n)
                    or local_product(here + (n,))]
        shutil.copytree(self.root, self.project, ignore=ignored)
        self.raw, self.datasets = data.install(self.root, self.project)
        self.corpus = data.corpus_paths(self.raw)

    def sync(self) -> None:
        """Install the locked dependencies offline in the scratch copy."""
        print_command_execution(
            'uv sync --offline --frozen (in a scratch copy, with the '
            "subject's corpus in data/raw and datasets in data/datasets)"
        )
        try:
            with running('Building your environment from the uv cache'):
                done = subprocess.run(
                    ['uv', 'sync', '--offline', '--frozen'],
                    cwd=self.project,
                    env=environment(),
                    capture_output=True,
                    text=True,
                    errors='replace',
                    timeout=SYNC_TIMEOUT,
                )
        except subprocess.TimeoutExpired:
            raise TestUnavailable('uv sync took more than 15 minutes')
        if done.returncode != 0:
            raise TestUnavailable(
                'uv sync --offline could not build the environment from '
                'the local uv cache (run uv sync once with internet): '
                + done.stderr.strip()[-300:]
            )

    def run(
        self,
        arguments: Sequence[str],
        timeout: float,
        message: str = 'Running your program',
        limit: Optional[int] = None,
    ) -> tuple[str, Optional[int], float]:
        """(output text, exit code or None on timeout, seconds)."""
        start = time.monotonic()
        try:
            with running(message, limit):
                done = run_capped(
                    [*RUN, *arguments],
                    cwd=self.project,
                    env=environment(),
                    capture_output=True,
                    text=True,
                    errors='replace',
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                )
            text = (done.stdout + '\n' + done.stderr).strip()
            return text, done.returncode, time.monotonic() - start
        except subprocess.TimeoutExpired as exc:
            out = (
                exc.stdout.decode(errors='replace')
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or '')
            )
            return out.strip(), None, time.monotonic() - start


_WORKSPACES: dict[str, Any] = {}


def workspace(root: Union[str, Path]) -> Workspace:
    """The run's workspace, synced; TestUnavailable when it cannot be built
    here."""
    key = str(Path(root).resolve())
    if key in _WORKSPACES:
        if isinstance(_WORKSPACES[key], TestUnavailable):
            raise _WORKSPACES[key]
        known: Workspace = _WORKSPACES[key]
        return known
    try:
        missing = []
        if shutil.which('uv') is None:
            missing.append('uv is not installed')
        material = data.missing_material(root)
        if material:
            missing.append(material)
        if missing:
            raise TestUnavailable(
                'your pipeline cannot run here: ' + '; '.join(missing)
            )
        space = Workspace(root)
        space.copy()
        space.sync()
    except TestUnavailable as exc:
        _WORKSPACES[key] = exc
        raise
    _WORKSPACES[key] = space
    return space
