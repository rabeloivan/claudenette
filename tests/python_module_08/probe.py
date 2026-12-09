"""Private child-process driver for The Matrix: every scenario runs in a
scratch copy of the submitted tree, from the exercise directory, as the subject
runs it (python3 construct.py, python3 loading.py, python3 oracle.py).

numpy, pandas, matplotlib and requests are the real libraries install.py puts
in .deps/student/; each scenario sees only the ones it selects
(tests/python_libraries.py), so a missing library has neither module nor
metadata. python-dotenv is Claudenette's own pinned dependency. Wording is
never compared.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Iterable, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
from tests.python_libraries import (  # noqa: E402
    SITE_BUILTINS, gitignore_ignores, installed_version, scenario_path)
from utils.runner import run_capped  # noqa: E402

TIMEOUT = 60
CONFIG = (
    'MATRIX_MODE',
    'DATABASE_URL',
    'API_KEY',
    'LOG_LEVEL',
    'ZION_ENDPOINT',
)
LIBRARIES = ('pandas', 'numpy', 'matplotlib')
PNG = b'\x89PNG\r\n\x1a\n'
# Runs loading.py as __main__ and records the numpy calls the student's own
# files make, to learn whether the dataset comes from numpy: numpy.random
# functions (default_rng, normal, rand, seed...) and numpy's array builders
# (BUILDERS) are wrapped, and Generator/RandomState are replaced by recording
# subclasses whose metaclass keeps isinstance() true for the real objects, so
# numpy and pandas internals behave. Results are the real objects.
# The record is written even on exit.
SPY = SITE_BUILTINS + r'''
import json, os, runpy, sys
calls = []
here = os.getcwd() + os.sep


def from_student():
    return sys._getframe(2).f_code.co_filename.startswith(here)


try:
    import numpy
    import numpy.random as random
except ImportError:
    numpy = random = None
# numpy building the values itself (maintainer ruling, 2026-11-29).
# array/asarray/fromiter are left out: wrapping a hand-written list or
# range() still hardcodes it.
BUILDERS = ('arange', 'linspace', 'logspace', 'geomspace', 'meshgrid',
            'zeros', 'ones', 'full', 'empty', 'eye', 'identity', 'indices',
            'fromfunction', 'tri')


class Watch(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, cls.__real__)

    def __subclasscheck__(cls, sub):
        return issubclass(sub, cls.__real__)


if random is not None:
    for name in dir(random):
        value = getattr(random, name)
        if (name.startswith('_') or not callable(value)
                or isinstance(value, type)):
            continue

        def wrapper(*args, _real=value, _name=name, **kwargs):
            if from_student():
                calls.append(_name)
            return _real(*args, **kwargs)
        setattr(random, name, wrapper)
    for name in BUILDERS:
        value = getattr(numpy, name, None)
        if value is None:
            continue

        def builder(*args, _real=value, _name=name, **kwargs):
            if from_student():
                calls.append(_name)
            return _real(*args, **kwargs)
        setattr(numpy, name, builder)
    for name in ('Generator', 'RandomState'):
        real = getattr(random, name)

        def __init__(self, *args, _name=name, _real=real, **kwargs):
            if from_student():
                calls.append(_name)
            _real.__init__(self, *args, **kwargs)
        setattr(random, name, Watch(name, (real,), {
            '__real__': real, '__init__': __init__,
            '__module__': real.__module__}))
sys.argv = ['loading.py']
sys.path[0] = os.getcwd()
try:
    runpy.run_path(os.path.join(os.getcwd(), 'loading.py'),
                   run_name='__main__')
finally:
    with open(os.environ['CLAUDENETTE_SPY'], 'w') as record:
        json.dump(calls, record)
'''


def base_python() -> str:
    """An interpreter outside any virtual environment, even if Claudenette runs
    in one."""
    candidate = getattr(sys, '_base_executable', None) or sys.executable
    return candidate if Path(candidate).exists() else sys.executable


class Run:
    """One run of a script: exit code, stdout and stderr."""

    def __init__(self, code: Optional[int], output: str,
                 errors: str) -> None:
        """Keep a script's exit code and output."""
        self.code, self.output, self.errors = code, output, errors

    def describe(self) -> str:
        """Describe the exit code and the end of both outputs."""
        return (f'exit {self.code}; stdout ends {self.output[-300:]!r}; '
                f'stderr ends {self.errors[-300:]!r}')


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, index: int, submission: str, deps: str) -> None:
        """Copy the submission for the probes of entry index."""
        self.index = index
        self.deps = deps
        self.results: list[ProbeResult] = []
        self.scratch = Path(tempfile.mkdtemp(prefix='claudenette-matrix-run-'))
        self.root = self.scratch / 'repo'
        shutil.copytree(
            submission,
            self.root,
            ignore=shutil.ignore_patterns(
                '.git',
                '__pycache__',
                '.env',
                '.mypy_cache',
                'matrix_env',
                '*venv*',
            ),
        )
        self.mpl = self.scratch / 'matplotlib'

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def env(self, extra: Optional[dict[str, str]] = None,
            path: Optional[Iterable[str]] = None) -> dict[str, str]:
        """Return a clean environment for a script, with extra and a
        PYTHONPATH.
        """
        clean = {
            k: v
            for k, v in os.environ.items()
            if k not in CONFIG
            and k
            not in (
                'VIRTUAL_ENV',
                'PYTHONPATH',
                'PYTHONHOME',
                'PYTHONSTARTUP',
                'CONDA_PREFIX',
            )
        }
        clean.update(
            {
                'PYTHONDONTWRITEBYTECODE': '1',
                'PYTHONIOENCODING': 'utf-8',
                'MPLBACKEND': 'Agg',
                'MPLCONFIGDIR': str(self.mpl),
            }
        )
        if path:
            clean['PYTHONPATH'] = os.pathsep.join(path)
        clean.update(extra or {})
        return clean

    def run(self, args: Sequence[str], cwd: Path, python: Optional[str] = None,
            extra: Optional[dict[str, str]] = None,
            path: Optional[Iterable[str]] = None,
            flags: Sequence[str] = ()) -> Run:
        """Run a script of the copy in cwd; return its run."""
        try:
            done = run_capped(
                [python or sys.executable, *flags, *args],
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
                env=self.env(extra, path),
            )
        except subprocess.TimeoutExpired:
            return Run(None, '', f'no result within {TIMEOUT} seconds')
        return Run(done.returncode, done.stdout, done.stderr)

    @staticmethod
    def clean(run: Run) -> bool:
        """Whether a run exited 0 without a traceback."""
        return run.code == 0 and 'Traceback' not in run.errors

    @staticmethod
    def graceful(run: Run) -> bool:
        """A report, not a crash: any exit status, but no traceback or signal.
        The subject asks to handle missing dependencies and configuration, not
        for 0."""
        return (
            run.code is not None
            and run.code >= 0
            and 'Traceback' not in run.errors
        )

    # -- ex0 ------------------------------------------------------------------
    def ex0(self) -> None:
        """Check exercise 0: construct.py inside and outside a virtual
        environment.
        """
        cwd = self.root / 'ex0'
        outside = self.run(['construct.py'], cwd, python=base_python())
        self.add(
            'outside a virtual environment construct.py runs and explains how'
            ' to create one',
            self.clean(outside) and 'venv' in outside.output,
            'exit 0 and venv instructions',
            outside.describe(),
        )
        venv = self.scratch / 'matrix_env'
        made = subprocess.run(
            [base_python(), '-m', 'venv', '--without-pip', str(venv)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        python = venv / 'bin' / 'python'
        if made.returncode != 0 or not python.exists():
            self.add(
                'a virtual environment can be created for the test',
                False,
                'python3 -m venv matrix_env',
                made.stderr[-300:],
            )
            return
        site = subprocess.run(
            [
                str(python),
                '-c',
                'import site; print(site.getsitepackages()[0])',
            ],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        ).stdout.strip()
        inside = self.run(
            ['construct.py'],
            cwd,
            python=str(python),
            extra={
                'VIRTUAL_ENV': str(venv),
                'PATH': f'{venv / "bin"}{os.pathsep}{os.environ["PATH"]}',
            },
        )
        self.add(
            'inside matrix_env construct.py names the environment and its'
            ' path',
            self.clean(inside)
            and 'matrix_env' in inside.output
            and str(venv) in inside.output,
            f'matrix_env and {venv}',
            inside.describe(),
        )
        self.add(
            'inside matrix_env it shows the environment package location',
            self.clean(inside) and site in inside.output,
            site,
            inside.describe(),
        )

        def words(text: str) -> list[str]:
            """Return the words of an output, for comparing two of them."""
            # Paths and interpreter names differ anyway; detection must change
            # the text.
            return [
                t
                for t in text.split()
                if os.sep not in t
                and 'python' not in t.lower()
                and 'matrix_env' not in t
            ]
        self.add(
            'the output differs inside and outside a virtual environment,'
            ' beyond paths',
            self.clean(inside)
            and words(inside.output) != words(outside.output),
            'different messages in each case',
            'the same messages with other paths',
        )

    # -- ex1 ------------------------------------------------------------------
    @staticmethod
    def pictures(cwd: Path) -> dict[str, int]:
        """PNG files under cwd with their modification stamp."""
        found: dict[str, int] = {}
        for path in cwd.rglob('*'):
            try:
                if path.is_file() and path.read_bytes()[:8] == PNG:
                    found[path.relative_to(cwd).as_posix()] = (
                        path.stat().st_mtime_ns
                    )
            except OSError:
                continue
        return found

    def loading(self, present: set[str]) -> tuple[Run, Any, set[str]]:
        """Run ex1/loading.py with only the given libraries installed."""
        cwd = self.root / 'ex1'
        record = self.scratch / 'numpy-calls.json'
        record.unlink(missing_ok=True)
        spy = self.scratch / 'spy.py'
        spy.write_text(SPY, encoding='utf-8')
        before = self.pictures(cwd)
        # -S keeps every real site-packages, and its metadata, out of the
        # picture.
        run = self.run(
            [str(spy)],
            cwd,
            path=[str(scenario_path(present, self.scratch))],
            flags=['-S'],
            extra={'CLAUDENETTE_SPY': str(record)},
        )
        try:
            calls = json.loads(record.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            calls = []
        # A written PNG is new or rewritten: a committed image must not count.
        new = {
            name
            for name, stamp in self.pictures(cwd).items()
            if before.get(name) != stamp
        }
        for name in new:
            (cwd / name).unlink(missing_ok=True)
        return run, calls, new

    def ex1(self) -> None:
        """Check exercise 1: loading.py with and without its libraries."""
        everything = set(LIBRARIES) | {'requests'}
        # matplotlib builds its font cache once; keep that out of the graded
        # runs.
        self.run(
            ['-c', 'import matplotlib.pyplot'],
            self.scratch,
            flags=['-S'],
            path=[str(scenario_path(everything, self.scratch))],
        )
        versions: dict[str, Any] = {
            name: installed_version(name) for name in LIBRARIES
        }
        full, calls, pictures = self.loading(everything)
        self.add('with every library installed loading.py runs the analysis',
                 self.clean(full), 'exit 0, no traceback', full.describe())
        shown = [
            f'{n} {v}' for n, v in versions.items() if v not in full.output
        ]
        self.add(
            'it reports the installed pandas, numpy and matplotlib versions',
            self.clean(full) and not shown,
            ', '.join(f'{n} {v}' for n, v in versions.items()),
            'missing ' + ', '.join(shown),
        )
        self.add(
            'its data comes from numpy',
            bool(calls),
            'an array numpy builds (numpy.random, linspace, arange...), not a '
            'hand-written list or range()',
            'no array built by numpy',
        )
        self.add(
            'it saves the visualization as a PNG image',
            bool(pictures),
            'a new PNG file in ex1/',
            'no PNG written (plt.show() does not save)',
        )
        none, _, _ = self.loading(set())
        # The report may go to stdout or stderr: the subject names no stream.
        lowered = (none.output + none.errors).lower()
        named = [n for n in LIBRARIES if n not in lowered]
        self.add(
            'without the libraries loading.py names them with pip and Poetry '
            'instructions',
            self.graceful(none)
            and not named
            and 'pip' in lowered
            and 'poetry' in lowered,
            'no crash, each library, pip and poetry',
            none.describe(),
        )
        half, _, half_pictures = self.loading({'numpy'})
        lowered = (half.output + half.errors).lower()
        self.add(
            'with only numpy it reports numpy and names pandas and matplotlib'
            ' as missing',
            self.graceful(half)
            and versions['numpy'] in lowered
            and 'pandas' in lowered
            and 'matplotlib' in lowered
            and not half_pictures,
            f"numpy {versions['numpy']}, pandas and matplotlib named, no"
            " chart",
            half.describe(),
        )
        self.declarations()

    def declarations(self) -> None:
        """Check that requirements.txt and pyproject.toml declare the
        same packages.
        """
        def names(text: str) -> set[str]:
            """Return the package names a requirements text declares."""
            found: set[str] = set()
            for line in text.splitlines():
                line = line.split('#', 1)[0].strip()
                if line and not line.startswith('-'):
                    found.add(
                        re.split(r'[\s;\[=<>~!]', line, maxsplit=1)[0].lower()
                    )
            return found
        try:
            required = names((self.root / 'ex1/requirements.txt').read_text())
            project = (self.root / 'ex1/pyproject.toml').read_text().lower()
        except OSError as exc:
            self.add(
                'the dependency files can be read', False, 'both files', exc
            )
            return
        self.add(
            'requirements.txt declares pandas, numpy and matplotlib',
            set(LIBRARIES) <= required,
            'pandas, numpy and matplotlib',
            sorted(required),
        )
        declared = [n for n in LIBRARIES if re.search(rf'\b{n}\b', project)]
        self.add(
            'pyproject.toml declares the same libraries for Poetry',
            len(declared) == 3
            and ('[tool.poetry' in project or '[project]' in project),
            'pandas, numpy and matplotlib in the Poetry/project dependencies',
            declared,
        )

    # -- ex2 ------------------------------------------------------------------
    def oracle(self, extra: Optional[dict[str, str]] = None,
               env_file: Optional[str] = None) -> Run:
        """Run the ex2 oracle with an environment and an optional .env file."""
        cwd = self.root / 'ex2'
        target = cwd / '.env'
        if env_file is None:
            target.unlink(missing_ok=True)
        else:
            target.write_text(env_file)
        try:
            return self.run(['oracle.py'], cwd, extra=extra, path=[self.deps])
        finally:
            target.unlink(missing_ok=True)

    def ex2(self) -> None:
        """Check exercise 2: configuration from the environment and .env."""
        try:
            example = (self.root / 'ex2/.env.example').read_text()
            ignore = (self.root / 'ex2/.gitignore').read_text()
            requirements = (
                (self.root / 'ex2/requirements.txt').read_text().lower()
            )
        except OSError as exc:
            self.add(
                'the configuration files can be read', False, 'all files', exc
            )
            return
        keys = {line.split('=', 1)[0].strip().removeprefix('export ').strip()
                for line in example.splitlines()
                if '=' in line and not line.lstrip().startswith('#')}
        missing = [k for k in CONFIG if k not in keys]
        self.add(
            '.env.example lists the five configuration variables',
            not missing,
            ', '.join(CONFIG),
            'missing ' + ', '.join(missing),
        )
        self.add('.gitignore ignores .env', gitignore_ignores(ignore, '.env'),
                 'a pattern git applies to .env', repr(ignore.strip()))
        self.add(
            'requirements.txt declares python-dotenv',
            'python-dotenv' in requirements,
            'python-dotenv',
            requirements.strip(),
        )
        bare = self.oracle()
        self.add(
            'without any configuration oracle.py does not crash',
            self.graceful(bare) and (bare.output + bare.errors).strip(),
            'a report, no traceback',
            bare.describe(),
        )
        development = (
            'MATRIX_MODE=development\nDATABASE_URL=sqlite:///probe.db\n'
            'API_KEY=probe-key\nLOG_LEVEL=DEBUG\n'
            'ZION_ENDPOINT=http://probe:1\n'
        )
        loaded = self.oracle(env_file=development)
        self.add(
            'a .env file next to oracle.py is loaded',
            self.clean(loaded)
            and 'development' in loaded.output
            and loaded.output != bare.output,
            'development configuration shown, different from no configuration',
            loaded.describe(),
        )
        production = development.replace('development', 'production')
        from_file = self.oracle(env_file=production)
        self.add(
            'a production .env behaves differently',
            self.clean(from_file)
            and 'production' in from_file.output
            and from_file.output != loaded.output,
            'production output different from development',
            from_file.describe(),
        )
        override = self.oracle(
            {'MATRIX_MODE': 'production', 'API_KEY': 'secret123'},
            env_file=development,
        )
        self.add(
            'environment variables take precedence over the .env file',
            self.clean(override)
            and 'production' in override.output
            and override.output != loaded.output,
            'production from MATRIX_MODE, though the .env says development',
            override.describe(),
        )

    def check(self) -> list[ProbeResult]:
        """Run the probes of the exercise and return their results."""
        try:
            getattr(self, f'ex{self.index}')()
        finally:
            shutil.rmtree(self.scratch, ignore_errors=True)
        return self.results


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    submission, index, deps, metadata = sys.argv[1:]
    results = Checks(int(index), submission, deps).check()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
