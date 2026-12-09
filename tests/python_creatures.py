"""Shared child-process probe for the Creature / factory / strategy exercises.

Used by Code Nexus 1.0 (06-bis ex3/ex4) and DataDeck (07 ex0-ex2). The
submitted tree is copied to a scratch directory and imported from its root, as
the subject runs the scripts. Abstract classes are taken by their subject names
from the modules the student's own code loaded; entities, factories and
strategies are found by inheritance. Spies wrap the student's objects to see
which methods a script calls, and creature classes the student never saw tell a
capability check apart from a check on the concrete family. Wording is never
compared. Each module subclasses Checks with its part<N> methods and runs
main(its_class).
"""
import contextlib
import importlib
import importlib.util
import inspect
import io
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import traceback
from tests.python_result import ProbeResult, write_results
from typing import Any
from utils.runner import run_capped

RUN_SECONDS = 5
SCRIPT_SECONDS = 20


class Timeout(Exception):
    """A probe ran past its time limit."""


def _alarm(signum: int, frame: Any) -> None:
    """Stop a probe that ran past its time limit."""
    raise Timeout(f'no result within {RUN_SECONDS} seconds')


def call(function: Any, *args: Any) -> Any:
    """(value, output, error, exception)."""
    stream = io.StringIO()
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_SECONDS)
    try:
        with contextlib.redirect_stdout(stream):
            return function(*args), stream.getvalue(), None, None
    except BaseException as exc:
        return None, stream.getvalue(), f'{type(exc).__name__}: {exc}', exc
    finally:
        signal.alarm(0)


def not_found(candidates: Any, script: str, shape: Any) -> Any:
    """Why no function qualified: candidates are found through their type
    hints."""
    if not candidates:
        return (
            f'no function of {script} with {shape} in its type hints (the'
            ' function is found through its parameter annotations)'
        )
    return ('tried ' + ', '.join(f.__name__ for f in candidates)
            + ': none did what the scenario needs')


def annotation_text(annotation: Any) -> Any:
    """Return an annotation as text."""
    if isinstance(annotation, str):
        return annotation
    # Python 3.10 reports list[...] as a class too; generics keep their
    # arguments.
    if (
        inspect.isclass(annotation)
        and getattr(annotation, '__origin__', None) is None
    ):
        return annotation.__name__
    return str(annotation)


def strings(creature: Any) -> Any:
    """Return a creature's non-empty string attributes."""
    return [v for v in vars(creature).values() if isinstance(v, str) and v]


def spy(creature: Any, log: Any, tag: Any) -> Any:
    """Record (tag, method, result) for each observed method called on this
    object."""
    for method in ('describe', 'attack', 'transform', 'revert', 'heal'):
        original = getattr(creature, method, None)
        if original is None:
            continue

        def wrapper(
            *args: Any,
            _original: Any = original,
            _method: Any = method,
            **kwargs: Any,
        ) -> Any:
            """Call the original method and log its result."""
            result = _original(*args, **kwargs)
            log.append((tag, _method, result))
            return result

        setattr(creature, method, wrapper)
    return creature


class Checks:
    """Probes of the creature modules' parts, run inside a scratch copy."""

    STRATEGY_PACKAGE = ''

    def __init__(self, index: int, submission: Any) -> None:
        """Copy the submission into a scratch directory for part index."""
        self.index = index
        self.results: list[ProbeResult] = []
        self.scratch = Path(tempfile.mkdtemp(prefix='claudenette-nexus-run-'))
        self.root = self.scratch / 'repo'
        shutil.copytree(submission, self.root, ignore=shutil.ignore_patterns(
            '.git', '__pycache__', '.mypy_cache'))
        sys.dont_write_bytecode = True
        os.chdir(self.root)
        sys.path.insert(0, str(self.root))

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    # -- loading ------------------------------------------------------------
    def load(self, name: str) -> Any:
        """Import a package and record whether it imports."""
        _, _, error, _ = call(importlib.import_module, name)
        self.add(
            f'the {name} package imports', error is None, 'no exception', error
        )
        return sys.modules.get(name) if error is None else None

    def abstract(self, package: str, name: str) -> Any:
        """The class named by the subject, from the modules the package
        loaded."""
        for module_name, module in sorted(sys.modules.items()):
            if module_name == package or module_name.startswith(package + '.'):
                value = getattr(module, name, None)
                if (
                    inspect.isclass(value)
                    and value.__module__.split('.')[0] == package
                ):
                    return value
        return None

    def abstract_class(
        self, package: str, name: str, methods: Any, concrete: Any = ()
    ) -> Any:
        """Check an abstract class and its abstract and concrete methods."""
        cls = self.abstract(package, name)
        if cls is None:
            self.add(
                f'{name} is an abstract class in {package}',
                False,
                'a class',
                'missing',
            )
            return None
        declared = set(getattr(cls, '__abstractmethods__', ()))
        ok = inspect.isabstract(cls) and set(methods) <= declared \
            and not declared & set(concrete)
        shown = ', '.join(methods) + (
            f'; concrete {", ".join(concrete)}' if concrete else ''
        )
        self.add(f'{name} is abstract with {", ".join(methods)}', ok,
                 f'abstract {shown}', f'abstract methods: {sorted(declared)}')
        return cls

    def run_script(self, script: str) -> Any:
        """Run a script of the submission and return its completed process."""
        try:
            done = run_capped(
                [sys.executable, '-B', script],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=SCRIPT_SECONDS,
                env={
                    **{
                        k: v
                        for k, v in os.environ.items()
                        if k not in ('PYTHONPATH', 'PYTHONHOME')
                    },
                    'PYTHONDONTWRITEBYTECODE': '1',
                    'PYTHONIOENCODING': 'utf-8',
                },
            )
        except subprocess.TimeoutExpired:
            self.add(f'{script} runs without errors', False, 'exit 0',
                     f'no result within {SCRIPT_SECONDS} seconds')
            return ''
        ok = (
            done.returncode == 0
            and not done.stderr.strip()
            and done.stdout.strip()
        )
        self.add(f'{script} runs without errors and displays its output', ok,
                 'exit 0, no error output, non-empty output',
                 f'exit {done.returncode}; stderr ends {done.stderr[-300:]!r}')
        return done.stdout

    def functions(self, script: str) -> Any:
        """The script's own functions, imported without running its main
        guard."""
        name = 'claudenette_probe_' + Path(script).stem
        spec = importlib.util.spec_from_file_location(name, self.root / script)
        # A .py path always has a spec with a source loader.
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        _, _, error, _ = call(spec.loader.exec_module, module)
        if error:
            self.add(f'{script} can be imported', False, 'no exception', error)
            return []
        return [f for f in vars(module).values()
                if inspect.isfunction(f) and f.__module__ == name]

    @staticmethod
    def annotations(function: Any) -> Any:
        """Return a function's parameter annotations as text, or None."""
        try:
            params = list(inspect.signature(function).parameters.values())
        except (TypeError, ValueError):
            return None
        return [annotation_text(p.annotation) for p in params]

    # -- ex3 ----------------------------------------------------------------
    def exposed(self, package: str, base: Any) -> Any:
        """Return the public concrete subclasses of base a package exposes."""
        module = sys.modules[package]
        names = set(n for n in dir(module) if not n.startswith('_'))
        names |= set(getattr(module, '__all__', ()) or ())
        values = {n: getattr(module, n, None) for n in names}
        return {
            n: v
            for n, v in values.items()
            if inspect.isclass(v)
            and issubclass(v, base)
            and not inspect.isabstract(v)
        }

    def creature_checks(
        self, label: str, creature: Any, creature_cls: Any
    ) -> Any:
        """Check that a factory made a concrete creature with its
        attributes.
        """
        if not isinstance(creature, creature_cls) or inspect.isabstract(
            type(creature)
        ):
            self.add(
                f'{label} returns a concrete Creature',
                False,
                'a Creature instance',
                repr(creature),
            )
            return False
        kind = type(creature)
        self.add(f'{label}: {kind.__name__} keeps Creature.describe',
                 kind.describe is creature_cls.describe,
                 'describe inherited from Creature, not overridden',
                 f'{kind.__name__} overrides describe')
        text, _, error, _ = call(creature.describe)
        found = [
            s for s in strings(creature) if isinstance(text, str) and s in text
        ]
        self.add(
            f'{label}: describe() returns a message built from the name and'
            ' the type',
            error is None and isinstance(text, str) and len(set(found)) >= 2,
            'a str containing the name and the type attributes',
            error or f'{text!r} from attributes {strings(creature)!r}',
        )
        text, _, error, _ = call(creature.attack)
        self.add(f'{label}: attack() returns a message', error is None
                 and isinstance(text, str) and text.strip(), 'a non-empty str',
                 error or repr(text))
        return True

    @staticmethod
    def family_of(creature: Any, capabilities: Any) -> Any:
        """The first capability name the entity has, None for a plain
        entity."""
        return next(
            (n for n, c in capabilities.items() if isinstance(creature, c)),
            None,
        )

    @staticmethod
    def target_arguments(bound: Any, creature: Any) -> Any:
        """(args, kwargs) giving the entity itself to each required target
        parameter."""
        args: list[Any] = []
        kwargs: dict[str, Any] = {}
        try:
            parameters = inspect.signature(bound).parameters.values()
        except (TypeError, ValueError):
            return args, kwargs
        for p in parameters:
            if p.default is not p.empty:
                continue
            if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD):
                args.append(creature)
            elif p.kind == p.KEYWORD_ONLY:
                kwargs[p.name] = creature
        return args, kwargs

    def capability_call(self, creature: Any, method: str) -> Any:
        """Call a capability method; heal gets the entity itself if it needs a
        target."""
        bound = getattr(creature, method)
        args, kwargs = (
            self.target_arguments(bound, creature)
            if method == 'heal'
            else ([], {})
        )
        return call(lambda: bound(*args, **kwargs))

    def factories(
        self,
        package: str,
        creature_cls: Any,
        capabilities: Any,
        factory_cls: Any,
        required: Any,
        family_case: Any,
    ) -> Any:
        """Check each exposed factory; made maps its name to (class, family).

        required lists the families the package needs (None = plain, repeated
        for several plain families); family_case is the (description, expected)
        shown.
        """
        exposed = self.exposed(package, creature_cls)
        self.add(
            f'the {package} package exposes no concrete entity',
            not exposed,
            f'only factories (and abstract classes) reachable from {package}',
            'exposed: ' + ', '.join(sorted(exposed)),
        )
        kinds = self.exposed(package, factory_cls)
        self.add(
            f'the {package} package exposes at least two concrete factories',
            len(kinds) >= 2,
            'two CreatureFactory subclasses',
            ', '.join(sorted(kinds)) or 'none',
        )
        made = {}
        for name, kind in sorted(kinds.items()):
            factory, _, error, _ = call(kind)
            if error:
                self.add(
                    f'{name}() can be created', False, 'an instance', error
                )
                continue
            base, _, error_base, _ = call(factory.create_base)
            evolved, _, error_evolved, _ = call(factory.create_evolved)
            if error_base or error_evolved:
                self.add(
                    f'{name} creates its base and evolved entities',
                    False,
                    'two entities',
                    error_base or error_evolved,
                )
                continue
            good = self.creature_checks(
                f'{name}.create_base()', base, creature_cls
            )
            good = self.creature_checks(f'{name}.create_evolved()', evolved,
                                        creature_cls) and good
            if not good:
                continue
            self.add(f'{name}: base and evolved are different entities',
                     type(base) is not type(evolved), 'two concrete classes',
                     f'both {type(base).__name__}')
            families = [
                self.family_of(c, capabilities) for c in (base, evolved)
            ]
            self.add(
                f'{name}: both entities share the same capabilities',
                families[0] == families[1],
                'both with or both without the capability',
                f'base {families[0] or "plain"}, evolved'
                f' {families[1] or "plain"}',
            )
            if families[0] == families[1]:
                made[name] = (kind, families[0])
        found = [f for _, f in made.values()]
        missing = [
            f for f in set(required) if found.count(f) < required.count(f)
        ]
        self.add(
            family_case[0],
            not missing,
            family_case[1],
            'families: '
            + (
                ', '.join(
                    f'{n}: {f or "plain"}'
                    for n, (_, f) in sorted(made.items())
                )
                or 'none'
            ),
        )
        return made

    def transforms(self, made: Any) -> None:
        """Check that transform creatures change state and change back."""
        for name, (kind, family) in sorted(made.items()):
            if family != 'TransformCapability':
                continue
            for method in ('create_base', 'create_evolved'):
                creature = getattr(kind(), method)()
                label = f'{name}.{method}()'
                before_state = dict(vars(creature))
                normal, _, error, _ = call(creature.attack)
                _, _, t_error, _ = call(creature.transform)
                changed = dict(vars(creature)) != before_state
                boosted, _, b_error, _ = call(creature.attack)
                _, _, r_error, _ = call(creature.revert)
                again, _, a_error, _ = call(creature.attack)
                problem = error or t_error or b_error or r_error or a_error
                self.add(
                    f'{label}: an attribute keeps the transformed state',
                    problem is None and changed,
                    'transform() changes an attribute',
                    problem or 'no attribute changed',
                )
                self.add(
                    f'{label}: transform() changes what attack returns',
                    problem is None and boosted != normal,
                    'a different attack',
                    problem or f'{normal!r} both times',
                )
                self.add(f'{label}: revert() restores the normal attack',
                         problem is None and again == normal, repr(normal),
                         problem or repr(again))

    def spy_factory(
        self, factory_cls: Any, real: Any, tag: Any, log: Any
    ) -> Any:
        """Return a factory that logs every creature it makes."""
        def make(self_: Any, which: str) -> Any:
            """Log the factory call and return a spied creature."""
            log.append((tag, 'factory', which))
            return spy(getattr(real, which)(), log, tag)
        kind = type('ProbeFactory', (factory_cls,), {
            'create_base': lambda self_: make(self_, 'create_base'),
            'create_evolved': lambda self_: make(self_, 'create_evolved')})
        return object.__new__(kind)

    def battle_script(self, factory_cls: Any, made: Any) -> None:
        """Check that battle.py drives each factory as the subject
        describes.
        """
        plain = next((k for k, f in made.values() if f is None), None)
        able = next(
            (k for k, f in made.values() if f is not None), None
        ) or next(
            (k for k, f in made.values() if f is None and k is not plain), None
        )
        functions = self.functions('battle.py')
        if plain is None or able is None:
            return
        one = [
            f
            for f in functions
            if (a := self.annotations(f))
            and len(a) == 1
            and 'CreatureFactory' in a[0]
            and 'list' not in a[0].lower()
        ]
        two = [
            f
            for f in functions
            if (a := self.annotations(f))
            and len(a) == 2
            and all('CreatureFactory' in t for t in a)
        ]
        # The single-factory function: base then evolved, described and
        # attacking.
        best = None
        for function in one:
            log: list[Any] = []
            _, output, error, _ = call(
                function, self.spy_factory(factory_cls, plain(), 0, log)
            )
            calls = [(m, r) for _, m, r in log]
            made_ = [r for m, r in calls if m == 'factory']
            if 'create_evolved' in made_:
                best = (function, calls, output, error)
                break
        if best is None:
            self.add(
                'battle.py: a function receives one factory and tests it',
                False,
                'f(factory: CreatureFactory) creating the base and the evolved'
                ' entity',
                not_found(
                    one, 'battle.py', 'one parameter naming CreatureFactory'
                ),
            )
        else:
            function, calls, output, error = best
            order = [r for m, r in calls if m == 'factory']
            shown = [r for m, r in calls if m in ('describe', 'attack')]
            described = sum(m == 'describe' for m, _ in calls)
            attacked = sum(m == 'attack' for m, _ in calls)
            self.add(
                f'battle.py: {function.__name__}() creates the base, then the'
                ' evolved entity',
                error is None
                and order[:2] == ['create_base', 'create_evolved'],
                'create_base, then create_evolved',
                error or order,
            )
            self.add(
                f'battle.py: {function.__name__}() describes and attacks with'
                ' each',
                error is None
                and described >= 2
                and attacked >= 2
                and all(str(r) in output for r in shown),
                'two describe() and two attack() results displayed',
                error
                or f'{described} describe, {attacked} attack;'
                f' output {output!r}',
            )
        found = None
        for function in two:
            log = []
            _, output, error, _ = call(
                function,
                self.spy_factory(factory_cls, plain(), 0, log),
                self.spy_factory(factory_cls, able(), 1, log),
            )
            if any(m == 'attack' for _, m, _ in log):
                found = (function, log, output, error)
                break
        if found is None:
            self.add(
                'battle.py: a function makes the base entities of two'
                ' factories fight',
                False,
                'f(a: CreatureFactory, b: CreatureFactory)',
                not_found(
                    two, 'battle.py', 'two parameters naming CreatureFactory'
                ),
            )
            return
        function, log, output, error = found
        bases = {t for t, m, r in log if m == 'factory' and r == 'create_base'}
        attacks = {t for t, m, _ in log if m == 'attack'}
        shown = [r for _, m, r in log if m in ('describe', 'attack')]
        self.add(
            f'battle.py: {function.__name__}() makes both base entities fight',
            error is None
            and bases == {0, 1}
            and attacks == {0, 1}
            and all(str(r) in output for r in shown),
            'both create_base() entities attack, results displayed',
            error
            or f'base from {sorted(bases)}, attacks from {sorted(attacks)}',
        )

    def capacitor(self, made: Any, output: str) -> None:
        """Check the order of the capacitor's output."""
        lines = output.splitlines()

        def position(text: str, start: int) -> Any:
            """Return the first line from start that contains text, or None."""
            return next(
                (i for i in range(start, len(lines)) if text in lines[i]), None
            )
        reasons = []
        for name, (kind, family) in sorted(made.items()):
            if family != 'TransformCapability':
                continue
            start, reason = 0, None
            for method in ('create_base', 'create_evolved'):
                creature = getattr(kind(), method)()
                steps = [creature.describe(), creature.attack()]
                creature.transform()
                steps.append(creature.attack())
                creature.revert()
                for step in steps:
                    found = position(step, start)
                    if found is None:
                        reason = (
                            f'{name}.{method}(): {step!r} missing or out of'
                            ' order'
                        )
                        break
                    start = found + 1
                if reason:
                    break
            if reason is None:
                self.add(
                    'capacitor.py: base, then evolved: describe, attack,'
                    ' transform, attack, revert',
                    True,
                    '',
                )
                return
            reasons.append(reason)
        self.add(
            'capacitor.py: base, then evolved: describe, attack, transform,'
            ' attack, revert',
            False,
            'each transforming entity before and after transform',
            '; '.join(reasons) or 'no transforming factory',
        )

    def spy_strategy(
        self, strategy_cls: Any, real: Any, tag: Any, log: Any
    ) -> Any:
        """Return a strategy that logs its validity checks and actions."""
        def is_valid(self_: Any, *args: Any, **kwargs: Any) -> Any:
            """Check validity through the real strategy and log a refusal."""
            result = real.is_valid(*args, **kwargs)
            if result is False:
                log.append((tag, 'invalid', None))
            return result

        def act(self_: Any, *args: Any, **kwargs: Any) -> Any:
            """Act through the real strategy and log the creature
            it acted on.
            """
            creature = args[0] if args else next(iter(kwargs.values()), None)
            try:
                result = real.act(*args, **kwargs)
            except Exception:
                log.append((tag, 'invalid', None))
                raise
            log.append((tag, 'act', getattr(creature, 'probe_tag', None)))
            return result
        kind = type(
            'ProbeStrategy',
            (strategy_cls,),
            {'is_valid': is_valid, 'act': act},
        )
        return object.__new__(kind)

    def tournament(
        self, factory_cls: Any, strategy_cls: Any, valid: Any, invalid: Any
    ) -> None:
        """valid: 3 (factory class, strategy) pairs; invalid: same, pair 1
        invalid."""
        functions = self.functions('tournament.py')
        candidates = [
            f
            for f in functions
            if (a := self.annotations(f))
            and len(a) == 1
            and 'CreatureFactory' in a[0]
            and 'BattleStrategy' in a[0]
        ]

        def opponents(plan: Any, log: Any) -> Any:
            """Build the spied factories and strategies of a
            tournament plan.
            """
            built = []
            for tag, (factory, strategy) in enumerate(plan):
                spied = self.spy_factory(factory_cls, factory(), tag, log)
                original = spied.create_base, spied.create_evolved

                def tagged(make: Any, _tag: Any = tag) -> Any:
                    """Make a creature and tag it with its opponent's index."""
                    value = make()
                    value.probe_tag = _tag
                    return value
                spied.create_base = lambda _m=original[0], _t=tagged: _t(_m)
                spied.create_evolved = lambda _m=original[1], _t=tagged: _t(_m)
                built.append(
                    (
                        spied,
                        self.spy_strategy(strategy_cls, strategy, tag, log),
                    )
                )
            return built
        chosen = None
        for function in candidates:
            log: list[Any] = []
            _, _, error, _ = call(function, opponents(valid, log))
            if any(m == 'act' for _, m, _ in log):
                chosen = (function, log, error)
                break
        if chosen is None:
            self.add(
                'tournament.py: one battle function takes the list of'
                ' opponents',
                False,
                'f(opponents: list[tuple[CreatureFactory, BattleStrategy]])',
                not_found(
                    candidates,
                    'tournament.py',
                    'one parameter naming CreatureFactory and BattleStrategy',
                ),
            )
            return
        function, log, error = chosen
        acts = [(t, c) for t, m, c in log if m == 'act']
        own = all(t == c for t, c in acts)
        pairs = [
            frozenset(c for _, c in acts[i:i + 2])
            for i in range(0, len(acts), 2)
        ]
        wanted = {frozenset(p) for p in ((0, 1), (0, 2), (1, 2))}
        self.add(
            f'tournament.py: {function.__name__}() makes each of 3 opponents'
            ' face every other one once',
            error is None and own and len(pairs) == 3 and set(pairs) == wanted,
            '3 battles: 0-1, 0-2, 1-2, each entity with its own strategy',
            error or f'acts {acts}',
        )
        log = []
        _, _, error, exc = call(function, opponents(invalid, log))
        stop = next(
            (
                i
                for i, (t, m, _) in enumerate(log)
                if m == 'invalid' and t == 1
            ),
            None,
        )
        later = (
            []
            if stop is None
            else [e for e in log[stop + 1:] if e[1] == 'act']
        )
        escaped_ok = exc is None or (isinstance(exc, Exception) and type(
            exc).__module__.split('.')[0] == self.STRATEGY_PACKAGE)
        self.add(
            f'tournament.py: {function.__name__}() aborts on an invalid'
            ' entity-strategy pair',
            stop is not None and not later and escaped_ok,
            'no battle after the invalid pair (caught, or the dedicated'
            ' exception)',
            (
                error
                if not escaped_ok
                else (
                    'never detected'
                    if stop is None
                    else f'{len(later)} acts after the invalid pair'
                )
            ),
        )

    def check(self) -> list[ProbeResult]:
        """Run this part's probes and return their results."""
        try:
            getattr(self, f'part{self.index}')()
        except BaseException:
            self.add('the scenarios complete', False, 'no probe failure',
                     traceback.format_exc()[-400:])
        finally:
            os.chdir(self.scratch.parent)
            shutil.rmtree(self.scratch, ignore_errors=True)
        return self.results


def main(checks_cls: Any) -> None:
    """Run the probes of one part and write their results."""
    submission, index, metadata = sys.argv[1:]
    results = checks_cls(int(index), submission).check()
    write_results(metadata, results)
