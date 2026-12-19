"""Private child-process driver for The Codex: every scenario runs in a scratch
copy of the submitted tree, as the subject runs it (python3 ex0/construct.py
from the repository root, a fresh venv, an activated or plain environment).

pandas and numpy are the real libraries install.py puts in .deps/student/; each
scenario sees only the ones it selects (tests/python_libraries.py), so a
missing library has neither module nor metadata. python-dotenv is Claudenette's
own pinned dependency.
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
from tests.python_raised import WRAPPER, split  # noqa: E402
from tests.python_libraries import (  # noqa: E402
    gitignore_ignores, installed_version, scenario_path, script_runner)
from utils.runner import run_capped  # noqa: E402

TIMEOUT = 20
CONFIG = (
    'MATRIX_MODE',
    'DATABASE_URL',
    'API_KEY',
    'LOG_LEVEL',
    'ZION_ENDPOINT',
)
LIBRARIES = ('pandas', 'numpy')
LIGHT = ['earth', 'air', 'fire', 'water']
STRENGTH = (
    "Strength potion brewed with 'Fire element created' and 'Water element"
    " created'"
)
HEALING = (
    "Healing potion brewed with 'Earth element created' and 'Air element"
    " created'"
)
GOLD = ("Recipe transmuting Lead to Gold: brew 'Air element created' and "
        f"'{STRENGTH}' mixed with 'Fire element created'")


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
        self.scratch = Path(tempfile.mkdtemp(prefix='claudenette-codex-run-'))
        self.root = self.scratch / 'repo'
        shutil.copytree(submission, self.root, ignore=shutil.ignore_patterns(
            '.git', '__pycache__', '.env', '.mypy_cache', 'lab_env', '*venv*'))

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
            {'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}
        )
        if path:
            clean['PYTHONPATH'] = os.pathsep.join(path)
        clean.update(extra or {})
        return clean

    def run(self, args: Sequence[str], python: Optional[str] = None,
            extra: Optional[dict[str, str]] = None,
            path: Optional[Iterable[str]] = None,
            flags: Sequence[str] = ()) -> Run:
        """Run a script of the copy; return its run."""
        try:
            done = run_capped(
                [python or sys.executable, *flags, *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
                env=self.env(extra, path),
            )
        except subprocess.TimeoutExpired:
            return Run(None, '', f'no result within {TIMEOUT} seconds')
        return Run(done.returncode, done.stdout, done.stderr)

    def clean(self, run: Run) -> bool:
        """Whether a run exited 0 without a traceback."""
        return run.code == 0 and 'Traceback' not in run.errors

    def raising(self, script: str) -> tuple[Run, list[str]]:
        """Run a root script, with the exceptions raised inside it (caught or
        not)."""
        run = self.run(['-c', WRAPPER, script])
        run.errors, raised = split(run.errors)
        return run, raised

    @staticmethod
    def graceful(run: Run) -> bool:
        """A report, not a crash: any exit status, but no traceback or signal.
        The subject asks to handle missing reagents and configuration, not for
        0."""
        return (
            run.code is not None
            and run.code >= 0
            and 'Traceback' not in run.errors
        )

    def evaluate(
        self, expression: str, path: Optional[Sequence[str]] = None
    ) -> tuple[Any, Any]:
        """Value of an expression on the submitted package, in a fresh
        interpreter."""
        script = ('import json, sys\n'
                  f'sys.stdout.write(json.dumps({expression}))\n')
        run = self.run(['-c', script], path=path)
        if run.code != 0:
            return None, run.errors.strip().splitlines()[-1:] or ['no result']
        try:
            return json.loads(run.output), None
        except ValueError:
            return None, [run.output[-200:]]

    def imports(self, statement: str) -> Optional[str]:
        """The exception class name a fresh import raises, or None."""
        run = self.run(['-c', statement])
        if run.code == 0:
            return None
        lines = run.errors.strip().splitlines()
        return lines[-1].split(':', 1)[0] if lines else 'no error message'

    # -- ex0 ------------------------------------------------------------------
    def loading(self, present: set[str]) -> Run:
        """Run ex0/loading.py with only the given packages installed."""
        # -S keeps any real site-packages (and their metadata) out of the
        # picture. -S skips site, so a wrapper gives exit() and quit() back
        # before the script.
        wrapper = self.scratch / 'run_loading.py'
        wrapper.write_text(script_runner('ex0/loading.py'), encoding='utf-8')
        return self.run(
            [str(wrapper)],
            path=[str(scenario_path(present, self.scratch))],
            flags=['-S'],
        )

    def ex0(self) -> None:
        """Check exercise 0: construct.py inside and outside a virtual
        environment.
        """
        outside = self.run(['ex0/construct.py'], python=base_python())
        self.add(
            'outside a virtual environment construct.py runs and explains how'
            ' to create one',
            self.clean(outside) and 'venv' in outside.output,
            'exit 0 and venv instructions',
            outside.describe(),
        )
        venv = self.scratch / 'lab_env'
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
                'python3 -m venv lab_env',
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
            ['ex0/construct.py'],
            python=str(python),
            extra={
                'VIRTUAL_ENV': str(venv),
                'PATH': f'{venv / "bin"}{os.pathsep}{os.environ["PATH"]}',
            },
        )
        self.add(
            'inside lab_env construct.py names the environment and its path',
            self.clean(inside)
            and 'lab_env' in inside.output
            and str(venv) in inside.output,
            f'lab_env and {venv}',
            inside.describe(),
        )
        self.add(
            'inside lab_env it shows the environment package location',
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
                and 'lab_env' not in t
            ]
        self.add(
            'the output differs inside and outside a virtual environment,'
            ' beyond paths',
            self.clean(inside)
            and words(inside.output) != words(outside.output),
            'different messages in each case',
            'the same messages with other paths',
        )
        versions: dict[str, Any] = {
            name: installed_version(name) for name in LIBRARIES
        }
        both = self.loading(set(LIBRARIES))
        self.add(
            'with both reagents installed loading.py reports their versions',
            self.clean(both)
            and all(v in both.output for v in versions.values()),
            f"pandas {versions['pandas']} and numpy {versions['numpy']}",
            both.describe(),
        )
        none = self.loading(set())
        lowered = none.output.lower()
        self.add(
            'without the reagents loading.py names them and gives pip and'
            ' Poetry commands',
            self.graceful(none)
            and 'pandas' in lowered
            and 'numpy' in lowered
            and 'pip' in lowered
            and 'poetry' in lowered,
            'no crash, both names, pip and poetry install commands',
            none.describe(),
        )
        half = self.loading({'numpy'})
        self.add(
            'with only numpy it reports numpy and asks to install pandas',
            self.graceful(half)
            and versions['numpy'] in half.output
            and 'pandas' in half.output.lower(),
            f"numpy {versions['numpy']} and a pandas hint",
            half.describe(),
        )
        self.declarations()

    def declarations(self) -> None:
        """Check that requirements.txt and pyproject.toml declare the
        same packages.
        """
        def names(text: str) -> set[str]:
            """Return the package names a requirements text declares."""
            found = set()
            for line in text.splitlines():
                line = line.split('#', 1)[0].strip()
                if line and not line.startswith('-'):
                    found.add(
                        line.split(';')[0]
                        .split('[')[0]
                        .strip()
                        .split('=')[0]
                        .split('<')[0]
                        .split('>')[0]
                        .split('~')[0]
                        .split('!')[0]
                        .strip()
                        .lower()
                    )
            return found
        try:
            required = names((self.root / 'ex0/requirements.txt').read_text())
            project = (self.root / 'ex0/pyproject.toml').read_text().lower()
        except OSError as exc:
            self.add(
                'the reagent declarations can be read',
                False,
                'both files',
                exc,
            )
            return
        self.add(
            'requirements.txt declares pandas and numpy',
            {'pandas', 'numpy'} <= required,
            'pandas and numpy',
            sorted(required),
        )
        declared = [
            n for n in ('pandas', 'numpy') if re.search(rf'\b{n}\b', project)
        ]
        self.add(
            'pyproject.toml declares the same reagents for Poetry',
            len(declared) == 2
            and ('[tool.poetry' in project or '[project]' in project),
            'pandas and numpy in the Poetry/project dependencies',
            declared,
        )

    # -- ex1 ------------------------------------------------------------------
    def oracle(self, extra: Optional[dict[str, str]] = None,
               env_file: Optional[str] = None) -> Run:
        """Run the ex1 oracle with an environment and an optional .env file."""
        target = self.root / 'ex1' / '.env'
        if env_file is None:
            target.unlink(missing_ok=True)
        else:
            target.write_text(env_file)
        try:
            return self.run(['ex1/oracle.py'], extra=extra, path=[self.deps])
        finally:
            target.unlink(missing_ok=True)

    def ex1(self) -> None:
        """Check exercise 1: configuration from the environment and .env."""
        try:
            example = (self.root / 'ex1/.env.example').read_text()
            ignore = (self.root / 'ex1/.gitignore').read_text()
            requirements = (
                (self.root / 'ex1/requirements.txt').read_text().lower()
            )
        except OSError as exc:
            self.add(
                'the configuration files can be read', False, 'all files', exc
            )
            return
        keys = {
            line.split('=', 1)[0].strip().removeprefix('export ').strip()
            for line in example.splitlines()
            if '=' in line and not line.lstrip().startswith('#')
        }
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
        self.add('environment variables take precedence over the .env file',
                 self.clean(override) and 'production' in override.output,
                 'production from the environment despite a development .env',
                 override.describe())

    # -- ex2 ------------------------------------------------------------------
    def ex2(self) -> None:
        """Check exercise 2: the four element functions and their messages."""
        for module, function, text in (
            ('elements', 'create_fire', 'Fire element created'),
            ('elements', 'create_water', 'Water element created'),
            ('alchemy.elements', 'create_earth', 'Earth element created'),
            ('alchemy.elements', 'create_air', 'Air element created'),
        ):
            value, error = self.evaluate(
                f'__import__("{module}", fromlist=["x"]).{function}()'
            )
            self.add(
                f'{module}.{function}() returns {text!r}',
                value == text,
                repr(text),
                error or repr(value),
            )
        value, error = self.evaluate(
            '[hasattr(__import__("alchemy"), n) for n in '
            '("create_air", "create_earth")]'
        )
        self.add(
            'the alchemy package exposes create_air but not create_earth',
            value == [True, False],
            'create_air reachable, create_earth not',
            (
                error or f'create_air {value[0]}, create_earth {value[1]}'
                if value
                else error
            ),
        )
        run = self.run(['ft_alembic_0.py'])
        self.add(
            'ft_alembic_0.py creates fire',
            self.clean(run) and 'Fire element created' in run.output,
            'Fire element created',
            run.describe(),
        )
        run, raised = self.raising('ft_alembic_1.py')
        caught = any(
            r.startswith('AttributeError') and 'create_earth' in r
            for r in raised
        )
        failed_right = (
            run.code == 0 and 'Traceback' not in run.errors and caught
        ) or (
            'AttributeError' in run.errors
            and 'create_earth' in run.errors
            and run.errors.strip()
            .splitlines()[-1]
            .startswith('AttributeError')
        )
        self.add(
            'ft_alembic_1.py creates air, then cannot reach create_earth',
            'Air element created' in run.output and failed_right,
            'Air element created, then only an AttributeError on create_earth',
            run.describe(),
        )

    def follows_elements(self) -> None:
        """potions.py and recipes.py reach the four elements, two of which are
        defined outside the package: with each create_* swapped for a stand-in
        (its __code__, so every reference sees it) their strings must change
        with it."""
        stand_ins = {'elements': ('create_fire', 'create_water'),
                     'alchemy.elements': ('create_earth', 'create_air')}
        swaps = ', '.join(
            f'(__import__("{module}", fromlist=["x"]).{name}, '
            f'lambda: "probe {name[7:]}")'
            for module, names in stand_ins.items()
            for name in names
        )
        value, error = self.evaluate(
            f'[setattr(f, "__code__", s.__code__) for f, s in ({swaps},)] and'
            ' None or [__import__("alchemy.potions",'
            ' fromlist=["x"]).healing_potion(), __import__("alchemy.potions",'
            ' fromlist=["x"]).strength_potion(),'
            ' __import__("alchemy.transmutation.recipes",'
            ' fromlist=["x"]).lead_to_gold()]'
        )

        def probed(text: str) -> str:
            """Replace each element's message by its stand-in's."""
            for element in ('Fire', 'Water', 'Earth', 'Air'):
                text = text.replace(
                    f'{element} element created', f'probe {element.lower()}'
                )
            return text
        wanted = [probed(HEALING), probed(STRENGTH), probed(GOLD)]
        self.add(
            'the potions and the recipe get their elements from both elements'
            ' modules',
            value == wanted,
            'the same strings built from the create_* functions',
            error or f'with stand-in elements: {value!r}',
        )

    # -- ex3 ------------------------------------------------------------------
    def ex3(self) -> None:
        """Check exercise 3: the potions and the elements they use."""
        for function, text in (
            ('healing_potion', HEALING),
            ('strength_potion', STRENGTH),
        ):
            value, error = self.evaluate(
                f'__import__("alchemy.potions", fromlist=["x"])'
                f'.{function}()'
            )
            self.add(
                f'{function}() returns the subject string',
                value == text,
                repr(text),
                error or repr(value),
            )
        value, error = self.evaluate(
            '__import__("alchemy.transmutation.recipes", '
            'fromlist=["x"]).lead_to_gold()'
        )
        self.add(
            'lead_to_gold() returns the subject string',
            value == GOLD,
            repr(GOLD),
            error or repr(value),
        )
        self.follows_elements()
        run = self.run(['ft_distillation_0.py'])
        self.add(
            'ft_distillation_0.py brews both potions',
            self.clean(run)
            and STRENGTH in run.output
            and HEALING in run.output,
            'both potions',
            run.describe(),
        )
        run = self.run(['ft_transmutation_0.py'])
        self.add(
            'ft_transmutation_0.py transmutes lead into gold',
            self.clean(run) and GOLD in run.output,
            'the recipe',
            run.describe(),
        )

    # -- ex4 ------------------------------------------------------------------
    def ex4(self) -> None:
        """Check exercise 4: the grimoire imports without a circular error."""
        for statement in (
            'import alchemy.grimoire.light_spellbook',
            'import alchemy.grimoire.light_validator',
            'import alchemy.grimoire',
        ):
            error = self.imports(statement)
            self.add(
                f'"{statement}" works on its own',
                error is None,
                'no exception',
                error,
            )
        book = '__import__("alchemy.grimoire.light_spellbook", fromlist=["x"])'
        checker = (
            '__import__("alchemy.grimoire.light_validator", fromlist=["x"])'
        )
        value, error = self.evaluate(
            f'{book}.light_spell_allowed_ingredients()'
        )
        self.add(
            'light_spell_allowed_ingredients() lists earth, air, fire, water',
            value == LIGHT,
            repr(LIGHT),
            error or repr(value),
        )
        for ingredients, valid in (
            ('Earth, wind and fire', True),
            ('AIR', True),
            ('bats and frogs', False),
            ('', False),
        ):
            value, error = self.evaluate(
                f'{checker}.validate_ingredients({ingredients!r})'
            )
            good = (isinstance(value, str) and ingredients in value
                    and (('INVALID' not in value and 'VALID' in value) if valid
                         else 'INVALID' in value))
            self.add(f'validate_ingredients({ingredients!r}) says '
                     f'{"VALID" if valid else "INVALID"}', good,
                     f'the ingredients and {"VALID" if valid else "INVALID"}',
                     error or repr(value))
        for ingredients, word in (('Earth, wind and fire', 'recorded'),
                                  ('bats and frogs', 'rejected')):
            value, error = self.evaluate(
                f'{book}.light_spell_record("Fantasy", {ingredients!r})'
            )
            self.add(
                f'light_spell_record with {ingredients!r} is {word}',
                isinstance(value, str)
                and word in value.lower()
                and 'Fantasy' in value,
                f'Fantasy {word}',
                error or repr(value),
            )
        # The two files depend on each other: swap one side's body for a
        # stand-in (its __code__, so every reference sees it) and the other
        # side must follow.
        swap = ('[setattr(f, "__code__", s.__code__) for f, s in '
                '(({target}, {stand_in}),)] and None or ')
        value, error = self.evaluate(
            swap.format(
                target=f'{book}.light_spell_allowed_ingredients',
                stand_in='lambda: ["probe"]',
            )
            + f'[{checker}.validate_ingredients(i) for i in ("probe",'
            ' "earth")]'
        )
        self.add(
            'validate_ingredients() takes the allowed list from the spellbook',
            isinstance(value, list)
            and len(value) == 2
            and all(isinstance(v, str) for v in value)
            and 'INVALID' not in value[0]
            and 'VALID' in value[0]
            and 'INVALID' in value[1],
            'VALID for "probe", INVALID for "earth" once the spellbook only'
            ' allows "probe"',
            error or repr(value),
        )
        value, error = self.evaluate(
            swap.format(
                target=f'{checker}.validate_ingredients',
                stand_in='lambda ingredients: ingredients + " - INVALID"',
            )
            + f'{book}.light_spell_record("Fantasy", "Earth, wind and fire")'
        )
        self.add(
            'light_spell_record() takes its decision from the validator',
            isinstance(value, str) and 'rejected' in value.lower(),
            'rejected once the validator says INVALID',
            error or repr(value),
        )
        for statement in ('import alchemy.grimoire.dark_spellbook',
                          'import alchemy.grimoire.dark_validator'):
            run = self.run(['-c', statement])
            last = (
                run.errors.strip().splitlines()[-1]
                if run.errors.strip()
                else ''
            )
            # A circular import explodes as ImportError, or as AttributeError
            # on the partially initialized module; both messages name the
            # circular import.
            self.add(
                f'"{statement}" explodes with a circular import',
                run.code != 0
                and last.startswith(('ImportError', 'AttributeError'))
                and 'circular import' in last,
                'an ImportError/AttributeError caused by the circular import',
                last or 'imported fine',
            )
        run = self.run(['ft_kaboom_0.py'])
        self.add(
            'ft_kaboom_0.py records a light spell',
            self.clean(run) and 'recorded' in run.output.lower(),
            'a recorded spell',
            run.describe(),
        )
        run, raised = self.raising('ft_kaboom_1.py')
        last_lines = (
            run.errors.strip().splitlines()[-1:] if run.errors.strip() else []
        )
        caught = any(
            r.startswith(('ImportError', 'AttributeError'))
            and 'circular import' in r
            for r in raised
        )
        self.add(
            'ft_kaboom_1.py fails on the dark import cycle',
            (run.code == 0 and not run.errors.strip() and caught)
            or (
                last_lines
                and last_lines[0].startswith(('ImportError', 'AttributeError'))
                and 'circular import' in last_lines[0]
            ),
            'only the circular-import exception (caught or not)',
            run.describe(),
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
