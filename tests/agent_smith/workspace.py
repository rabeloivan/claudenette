"""A scratch copy of the submission with its uv environment, built once per
run."""
import atexit
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
from typing import Any, Optional

from tests.python_project import ignored_part
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, running

SYNC_TIMEOUT = 900
UV = ['uv', 'run', '--offline', '--frozen']
# Placeholder keys: an agent that refuses to start without its provider's
# variable gets one; nothing leaves the machine, the provider URL is
# Claudenette's own server.
DUMMY_KEYS = (
    'OPENAI_API_KEY',
    'OPENROUTER_API_KEY',
    'GROQ_API_KEY',
    'TOGETHER_API_KEY',
    'GEMINI_API_KEY',
    'GOOGLE_API_KEY',
    'MISTRAL_API_KEY',
    'CEREBRAS_API_KEY',
    'COHERE_API_KEY',
    'FIREWORKS_API_KEY',
    'DEEPSEEK_API_KEY',
    'LLM_API_KEY',
    'API_KEY',
    'HF_TOKEN',
)
LOCAL_PRODUCTS = {'.venv', 'cache', 'evaluations', '.env'}


def environment(extra: Any = None) -> Any:
    """Return the environment of student commands: no virtualenv or proxy,
    plus extra.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in (
            'VIRTUAL_ENV',
            'HTTP_PROXY',
            'HTTPS_PROXY',
            'http_proxy',
            'https_proxy',
            'ALL_PROXY',
            'all_proxy',
        )
    }
    env.update(
        {
            'PYTHONDONTWRITEBYTECODE': '1',
            'UV_NO_PROGRESS': '1',
            'NO_COLOR': '1',
            'NO_PROXY': '127.0.0.1,localhost',
            'no_proxy': '127.0.0.1,localhost',
            'HF_HUB_OFFLINE': '1',
            'UV_OFFLINE': '1',
        }
    )
    for name in DUMMY_KEYS:
        env.setdefault(name, 'claudenette-local-placeholder')
    env.update(extra or {})
    return env


class Workspace:
    """A scratch copy of the project where uv commands run."""

    def __init__(self, root: Path) -> None:
        """Prepare a scratch directory for the project at root."""
        self.root = Path(root).resolve()
        self.temp = Path(
            tempfile.mkdtemp(prefix='claudenette-agent-')
        ).resolve()
        atexit.register(shutil.rmtree, self.temp, True)
        self.project = self.temp / 'project'
        self.scratch = self.temp / 'scratch'
        self.scratch.mkdir()

    def copy(self) -> None:
        """Copy the project into the scratch directory."""
        def ignored(directory: str, names: list[str]) -> list[str]:
            """Return the names copytree skips in a directory."""
            here = Path(directory).resolve()
            top = here == self.root
            return [n for n in names if n == '.git' or ignored_part(n)
                    or (top and n in LOCAL_PRODUCTS)]
        shutil.copytree(self.root, self.project, ignore=ignored, symlinks=True)

    def sync(self) -> None:
        """Install the locked dependencies offline in the scratch copy."""
        print_command_execution(
            'uv sync --offline --frozen (in a scratch copy)'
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

    def popen(
        self,
        argv: Any,
        extra_env: Optional[dict[str, str]] = None,
        **kwargs: Any,
    ) -> Any:
        """A process of the project's environment, in its own session (killed
        with killpg)."""
        # --project: probes may run from another directory (the sandbox's own
        # files).
        return subprocess.Popen(
            [*UV, '--project', str(self.project), *argv],
            cwd=kwargs.pop('cwd', self.project),
            env=environment(extra_env),
            start_new_session=True,
            **kwargs,
        )

    def run(
        self,
        argv: Any,
        timeout: float,
        stdin_text: Optional[str] = None,
        extra_env: Optional[dict[str, str]] = None,
        cwd: Any = None,
    ) -> Any:
        """(stdout, stderr, exit code or None on timeout)."""
        process = self.popen(argv, extra_env, cwd=cwd, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = process.communicate(
                stdin_text.encode() if stdin_text else None, timeout=timeout
            )
            code = process.returncode
        except subprocess.TimeoutExpired:
            kill(process)
            out, err = process.communicate()
            code = None
        kill(process)
        return (
            out.decode('utf-8', 'replace'),
            err.decode('utf-8', 'replace'),
            code,
        )


def kill(process: Any) -> None:
    """Kill a process and its whole group."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


_WORKSPACES: dict[str, Any] = {}


def workspace(root: Path) -> Any:
    """The run's workspace, synced; TestUnavailable when it cannot be built
    here."""
    key = str(Path(root).resolve())
    cached = _WORKSPACES.get(key)
    if isinstance(cached, TestUnavailable):
        raise cached
    if cached is not None:
        return cached
    try:
        if shutil.which('uv') is None:
            raise TestUnavailable(
                'uv is not installed here; the subject builds the project '
                'with uv.'
            )
        space = Workspace(root)
        space.copy()
        space.sync()
    except TestUnavailable as exc:
        _WORKSPACES[key] = exc
        raise
    _WORKSPACES[key] = space
    return space
