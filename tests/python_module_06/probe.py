"""Private child-process driver for The Codex 2.0: each scenario runs in a
fresh interpreter inside a scratch copy of the submitted tree, from its root,
as the subject runs the scripts."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Optional, Sequence

# Claudenette's shared result type; the probe directory stays sys.path[0].
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
from tests.python_raised import WRAPPER, split  # noqa: E402
from utils.runner import run_capped  # noqa: E402
del sys.path[0]

TIMEOUT = 20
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


class Run:
    """One run of a script: exit code, stdout and stderr."""

    def __init__(self, code: Optional[int], output: str, errors: str) -> None:
        """Keep a script's exit code and output."""
        self.code, self.output, self.errors = code, output, errors

    def describe(self) -> str:
        """Describe the exit code and the end of both outputs."""
        return (f'exit {self.code}; stdout ends {self.output[-300:]!r}; '
                f'stderr ends {self.errors[-300:]!r}')


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, index: int, submission: str) -> None:
        """Copy the submission for the probes of entry index."""
        self.index = index
        self.results: list[ProbeResult] = []
        self.scratch = Path(tempfile.mkdtemp(prefix='claudenette-codex-run-'))
        self.root = self.scratch / 'repo'
        shutil.copytree(submission, self.root, ignore=shutil.ignore_patterns(
            '.git', '__pycache__', '.mypy_cache'))

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def env(self, extra: Optional[dict[str, str]] = None,
            path: Optional[Sequence[str]] = None) -> dict[str, str]:
        """Return a clean environment for a script, with extra and a
        PYTHONPATH.
        """
        clean = {k: v for k, v in os.environ.items()
                 if k not in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP')}
        clean.update(
            {'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}
        )
        if path:
            clean['PYTHONPATH'] = os.pathsep.join(path)
        clean.update(extra or {})
        return clean

    def run(self, args: Sequence[str], python: Optional[str] = None,
            extra: Optional[dict[str, str]] = None,
            path: Optional[Sequence[str]] = None,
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

    def part0(self) -> None:
        """Check part 0: the four element functions and their messages."""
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
        for script, text in (('ft_alembic_0.py', 'Fire element created'),
                             ('ft_alembic_1.py', 'Water element created'),
                             ('ft_alembic_2.py', 'Earth element created'),
                             ('ft_alembic_3.py', 'Air element created'),
                             ('ft_alembic_5.py', 'Air element created')):
            run = self.run([script])
            self.add(
                f'{script} shows {text!r}',
                self.clean(run) and text in run.output,
                text,
                run.describe(),
            )
        run, raised = self.raising('ft_alembic_4.py')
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
            'ft_alembic_4.py creates air, then cannot reach create_earth',
            'Air element created' in run.output and failed_right,
            'Air element created, then only an AttributeError on create_earth',
            run.describe(),
        )

    def part1(self) -> None:
        """Check part 1: the potions and the elements they use."""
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
            '[__import__("alchemy").heal() if hasattr('
            '__import__("alchemy"), "heal") else None, '
            'getattr(__import__("alchemy"), "heal", None) is '
            '__import__("alchemy.potions", fromlist=["x"])'
            '.healing_potion]'
        )
        self.add(
            'alchemy.heal is the package alias of healing_potion',
            value == [HEALING, True],
            'alchemy.heal is alchemy.potions.healing_potion',
            error
            or (
                'no alchemy.heal'
                if value[0] is None
                else 'a different function'
            ),
        )
        value, error = self.evaluate('__import__("alchemy").strength_potion()')
        self.add(
            'alchemy exposes strength_potion',
            value == STRENGTH,
            repr(STRENGTH),
            error or repr(value),
        )
        run = self.run(['ft_distillation_0.py'])
        self.add(
            'ft_distillation_0.py brews both potions',
            self.clean(run)
            and STRENGTH in run.output
            and HEALING in run.output,
            'both potions',
            run.describe(),
        )
        run = self.run(['ft_distillation_1.py'])
        self.add(
            'ft_distillation_1.py brews strength and heal',
            self.clean(run)
            and STRENGTH in run.output
            and HEALING in run.output,
            'both potions',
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

    def part2(self) -> None:
        """Check part 2: the potions and the transmutation recipe."""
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
        run = self.run(['ft_transmutation_0.py'])
        self.add(
            'ft_transmutation_0.py transmutes lead into gold',
            self.clean(run) and GOLD in run.output,
            'the recipe',
            run.describe(),
        )
        value, error = self.evaluate(
            '__import__("alchemy.transmutation", fromlist=["x"])'
            '.lead_to_gold()'
        )
        self.add(
            'the transmutation package exposes lead_to_gold',
            value == GOLD,
            repr(GOLD),
            error or repr(value),
        )
        for script, label in (
            ('ft_transmutation_1.py', 'through the transmutation module'),
            ('ft_transmutation_2.py', 'importing the alchemy module only'),
        ):
            run = self.run([script])
            self.add(
                f'{script} transmutes lead into gold {label}',
                self.clean(run) and GOLD in run.output,
                'the recipe',
                run.describe(),
            )

    def part3(self) -> None:
        """Check part 3: the grimoire imports without a circular error."""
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
            getattr(self, f'part{self.index}')()
        finally:
            shutil.rmtree(self.scratch, ignore_errors=True)
        return self.results


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    submission, index, metadata = sys.argv[1:]
    results = Checks(int(index), submission).check()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
