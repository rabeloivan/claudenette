"""Private child-process driver for Cosmic Data: every exercise runs in a
scratch copy of the submitted tree, from its directory, with only Pydantic
(from .deps/student/) on the path and python3 -S, as `python3 space_station.py`
would run it. inner.py grades the models; spy.py runs main() and records what
Pydantic built and rejected. Wording is never compared."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
from tests.python_libraries import scenario_path  # noqa: E402
from utils.runner import run_capped  # noqa: E402

HERE = Path(__file__).resolve().parent
TIMEOUT = 60
FILES = ('ex0/space_station.py', 'ex1/alien_contact.py', 'ex2/space_crew.py')


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, index: int, submission: str) -> None:
        """Copy the submission for the probes of entry index."""
        self.index = index
        self.results: list[ProbeResult] = []
        self.scratch = Path(tempfile.mkdtemp(prefix='claudenette-cosmic-run-'))
        self.root = self.scratch / 'repo'
        shutil.copytree(submission, self.root, ignore=shutil.ignore_patterns(
            '.git', '__pycache__', '.mypy_cache', '*venv*'))
        self.path = scenario_path(['pydantic'], self.scratch)

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def run(self, args: list[str],
            cwd: Path) -> tuple[Optional[int], str, str]:
        """Run a script in cwd; return its exit code, stdout and stderr."""
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in ('VIRTUAL_ENV', 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP')
        }
        env.update(
            {
                'PYTHONPATH': str(self.path),
                'PYTHONDONTWRITEBYTECODE': '1',
                'PYTHONIOENCODING': 'utf-8',
                'PYTHONNOUSERSITE': '1',
            }
        )
        try:
            done = run_capped(
                [sys.executable, '-S', *args],
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return None, '', f'no result within {TIMEOUT} seconds'
        return done.returncode, done.stdout, done.stderr

    def check(self) -> list[ProbeResult]:
        """Run the probes of the exercise and return their results."""
        try:
            script = self.root / FILES[self.index]
            if not script.is_file():
                self.add(
                    f'{script.name} is present',
                    False,
                    FILES[self.index],
                    'missing',
                )
                return self.results
            self.models(script)
            self.demonstration(script)
        finally:
            shutil.rmtree(self.scratch, ignore_errors=True)
        return self.results

    def models(self, script: Path) -> None:
        """Check the models through the inner probe."""
        out = self.scratch / 'models.json'
        code, _, errors = self.run(
            [str(HERE / 'inner.py'), str(script), str(self.index), str(out)],
            script.parent,
        )
        try:
            self.results += [ProbeResult.from_dict(record) for record
                             in json.loads(out.read_text(encoding='utf-8'))]
        except (OSError, ValueError):
            self.add('the models can be probed', False, 'a completed probe',
                     f'exit {code}; {errors[-400:]}')

    def demonstration(self, script: Path) -> None:
        """Check the script's own demonstration against what its models did."""
        record_path = self.scratch / 'main.json'
        code, output, errors = self.run(
            [str(HERE / 'spy.py'), str(script), str(record_path)],
            script.parent,
        )
        clean = code == 0 and 'Traceback' not in errors
        self.add(
            f'{script.name} runs as a script without a traceback',
            clean,
            'exit 0, no traceback',
            f'exit {code}; stderr ends {errors[-300:]!r}',
        )
        try:
            record = json.loads(record_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            record = {'ids': [], 'messages': []}
        ids = [i for i in record['ids'] if i]
        shown = [i for i in ids if i in output]
        self.add(
            'its output shows the valid instance it built',
            clean and bool(shown),
            'the ID of a model main() built',
            (
                f'built {ids[:3]}; stdout ends ' f'{output[-200:]!r}'
                if ids
                else 'main() built no valid model'
            ),
        )
        messages = [m for m in record['messages'] if m.strip()]
        caught = [m for m in messages if m in output]
        self.add(
            'its output shows the validation error it caught',
            clean and bool(caught),
            'the message of a ValidationError main() raised',
            (
                f'raised {messages[:2]}; stdout ends {output[-200:]!r}'
                if messages
                else 'main() raised no ValidationError'
            ),
        )


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    submission, index, deps, metadata = sys.argv[1:]
    results = Checks(int(index), submission).check()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
