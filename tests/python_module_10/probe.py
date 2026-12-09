"""Private child-process driver for Functional Programming: each exercise runs
in a scratch copy of the submitted tree, from its directory, with python3 -I
(standard library only). inner.py calls the subject's functions; the script
itself must run as `python3 <file>` does, without a traceback. Wording is never
compared."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Optional

# Claudenette's shared result type; the probe directory stays sys.path[0].
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
from utils.runner import run_capped  # noqa: E402
del sys.path[0]

HERE = Path(__file__).resolve().parent
TIMEOUT = 60
FILES = (
    'ex0/lambda_spells.py',
    'ex1/higher_magic.py',
    'ex2/scope_mysteries.py',
    'ex3/functools_artifacts.py',
    'ex4/decorator_mastery.py',
)


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, index: int, submission: str) -> None:
        """Copy the submission for the probes of entry index."""
        self.index = index
        self.results: list[ProbeResult] = []
        self.scratch = Path(
            tempfile.mkdtemp(prefix='claudenette-grimoire-run-')
        )
        self.root = self.scratch / 'repo'
        shutil.copytree(submission, self.root, ignore=shutil.ignore_patterns(
            '.git', '__pycache__', '.mypy_cache', '*venv*'))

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
            {'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}
        )
        try:
            done = run_capped(
                [sys.executable, '-I', *args],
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
            self.functions(script)
            self.demonstration(script)
        finally:
            shutil.rmtree(self.scratch, ignore_errors=True)
        return self.results

    def functions(self, script: Path) -> None:
        """Check the functions through the inner probe."""
        out = self.scratch / 'functions.json'
        code, _, errors = self.run(
            [str(HERE / 'inner.py'), str(script), str(self.index), str(out)],
            script.parent,
        )
        try:
            self.results += [ProbeResult.from_dict(record) for record
                             in json.loads(out.read_text(encoding='utf-8'))]
        except (OSError, ValueError):
            self.add('the functions can be probed', False, 'a completed probe',
                     f'exit {code}; {errors[-400:]}')

    def demonstration(self, script: Path) -> None:
        """Check that the script's own demonstration runs cleanly."""
        code, output, errors = self.run([script.name], script.parent)
        clean = code == 0 and 'Traceback' not in errors
        self.add(
            f'{script.name} runs as a script without a traceback',
            clean,
            'exit 0, no traceback',
            f'exit {code}; stderr ends {errors[-300:]!r}',
        )
        self.add(
            'its demonstration prints its results',
            clean and bool(output.strip()),
            'some output',
            'no output',
        )


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    submission, index, metadata = sys.argv[1:]
    results = Checks(int(index), submission).check()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
