"""Shared child-process probe for the Creature / factory / strategy exercises.

Used by Code Nexus 1.0 (06-bis ex3/ex4) and DataDeck (07 ex0-ex2). The submitted tree
is copied to a scratch directory and imported from its root, as the subject runs the
scripts. Abstract classes are taken by their subject names from the modules the
student's own code loaded; entities, factories and strategies are found by
inheritance. Spies wrap the student's objects to see which methods a script calls,
and creature classes the student never saw tell a capability check apart from a check
on the concrete family. Wording is never compared. Each module subclasses Checks with
its part<N> methods and runs main(its_class).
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

RUN_SECONDS = 5
SCRIPT_SECONDS = 20


class Timeout(Exception):
    pass


def _alarm(signum, frame):
    raise Timeout(f'no result within {RUN_SECONDS} seconds')


def call(function, *args):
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


def not_found(candidates, script, shape):
    """Why no function qualified: candidates are found through their type hints."""
    if not candidates:
        return (f'no function of {script} with {shape} in its type hints (the function '
                'is found through its parameter annotations)')
    return ('tried ' + ', '.join(f.__name__ for f in candidates)
            + ': none did what the scenario needs')


def annotation_text(annotation):
    if isinstance(annotation, str):
        return annotation
    # Python 3.10 reports list[...] as a class too; generics keep their arguments.
    if inspect.isclass(annotation) and getattr(annotation, '__origin__', None) is None:
        return annotation.__name__
    return str(annotation)


def strings(creature):
    return [v for v in vars(creature).values() if isinstance(v, str) and v]


def spy(creature, log, tag):
    """Record (tag, method, result) for each observed method called on this object."""
    for method in ('describe', 'attack', 'transform', 'revert', 'heal'):
        original = getattr(creature, method, None)
        if original is None:
            continue

        def wrapper(*args, _original=original, _method=method, **kwargs):
            result = _original(*args, **kwargs)
            log.append((tag, _method, result))
            return result
        setattr(creature, method, wrapper)
    return creature


class Checks:
    STRATEGY_PACKAGE = ''

    def __init__(self, index, submission):
        self.index = index
        self.results = []
        self.scratch = Path(tempfile.mkdtemp(prefix='claudenette-nexus-run-'))
        self.root = self.scratch / 'repo'
        shutil.copytree(submission, self.root, ignore=shutil.ignore_patterns(
            '.git', '__pycache__', '.mypy_cache'))
        sys.dont_write_bytecode = True
        os.chdir(self.root)
        sys.path.insert(0, str(self.root))

    def add(self, description, ok, expected, actual=''):
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    # -- loading ------------------------------------------------------------
    def load(self, name):
        _, _, error, _ = call(importlib.import_module, name)
        self.add(f'the {name} package imports', error is None, 'no exception', error)
        return sys.modules.get(name) if error is None else None

    def abstract(self, package, name):
        """The class named by the subject, from the modules the package loaded."""
        for module_name, module in sorted(sys.modules.items()):
            if module_name == package or module_name.startswith(package + '.'):
                value = getattr(module, name, None)
                if inspect.isclass(value) and value.__module__.split('.')[0] == package:
                    return value
        return None

    def abstract_class(self, package, name, methods, concrete=()):
        cls = self.abstract(package, name)
        if cls is None:
            self.add(f'{name} is an abstract class in {package}', False, 'a class', 'missing')
            return None
        declared = set(getattr(cls, '__abstractmethods__', ()))
        ok = inspect.isabstract(cls) and set(methods) <= declared \
            and not declared & set(concrete)
        shown = ', '.join(methods) + (f'; concrete {", ".join(concrete)}' if concrete else '')
        self.add(f'{name} is abstract with {", ".join(methods)}', ok,
                 f'abstract {shown}', f'abstract methods: {sorted(declared)}')
        return cls

    def run_script(self, script):
        try:
            done = subprocess.run([sys.executable, '-B', script], cwd=self.root,
                                  capture_output=True, text=True, timeout=SCRIPT_SECONDS,
                                  env={**{k: v for k, v in os.environ.items()
                                          if k not in ('PYTHONPATH', 'PYTHONHOME')},
                                       'PYTHONDONTWRITEBYTECODE': '1',
                                       'PYTHONIOENCODING': 'utf-8'})
        except subprocess.TimeoutExpired:
            self.add(f'{script} runs without errors', False, 'exit 0',
                     f'no result within {SCRIPT_SECONDS} seconds')
            return ''
        ok = done.returncode == 0 and not done.stderr.strip() and done.stdout.strip()
        self.add(f'{script} runs without errors and displays its output', ok,
                 'exit 0, no error output, non-empty output',
                 f'exit {done.returncode}; stderr ends {done.stderr[-300:]!r}')
        return done.stdout

    def functions(self, script):
        """The script's own functions, imported without running its main guard."""
        name = 'claudenette_probe_' + Path(script).stem
        spec = importlib.util.spec_from_file_location(name, self.root / script)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        _, _, error, _ = call(spec.loader.exec_module, module)
        if error:
            self.add(f'{script} can be imported', False, 'no exception', error)
            return []
        return [f for f in vars(module).values()
                if inspect.isfunction(f) and f.__module__ == name]

    @staticmethod
    def annotations(function):
        try:
            params = list(inspect.signature(function).parameters.values())
        except (TypeError, ValueError):
            return None
        return [annotation_text(p.annotation) for p in params]

    # -- ex3 ----------------------------------------------------------------
    def exposed(self, package, base):
        module = sys.modules[package]
        names = set(n for n in dir(module) if not n.startswith('_'))
        names |= set(getattr(module, '__all__', ()) or ())
        values = {n: getattr(module, n, None) for n in names}
        return {n: v for n, v in values.items()
                if inspect.isclass(v) and issubclass(v, base) and not inspect.isabstract(v)}

    def creature_checks(self, label, creature, creature_cls):
        if not isinstance(creature, creature_cls) or inspect.isabstract(type(creature)):
            self.add(f'{label} returns a concrete Creature', False, 'a Creature instance',
                     repr(creature))
            return False
        kind = type(creature)
        self.add(f'{label}: {kind.__name__} keeps Creature.describe',
                 kind.describe is creature_cls.describe,
                 'describe inherited from Creature, not overridden',
                 f'{kind.__name__} overrides describe')
        text, _, error, _ = call(creature.describe)
        found = [s for s in strings(creature) if isinstance(text, str) and s in text]
        self.add(f'{label}: describe() returns a message built from the name and the type',
                 error is None and isinstance(text, str) and len(set(found)) >= 2,
                 'a str containing the name and the type attributes',
                 error or f'{text!r} from attributes {strings(creature)!r}')
        text, _, error, _ = call(creature.attack)
        self.add(f'{label}: attack() returns a message', error is None
                 and isinstance(text, str) and text.strip(), 'a non-empty str',
                 error or repr(text))
        return True

    @staticmethod
    def family_of(creature, capabilities):
        """The first capability name the entity has, None for a plain entity."""
        return next((n for n, c in capabilities.items() if isinstance(creature, c)), None)

    @staticmethod
    def target_arguments(bound, creature):
        """(args, kwargs) giving the entity itself to each required target parameter."""
        args, kwargs = [], {}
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

    def capability_call(self, creature, method):
        """Call a capability method; heal gets the entity itself if it needs a target."""
        bound = getattr(creature, method)
        args, kwargs = self.target_arguments(bound, creature) if method == 'heal' else ([], {})
        return call(lambda: bound(*args, **kwargs))

    def factories(self, package, creature_cls, capabilities, factory_cls, required,
                  family_case):
        """Check each exposed factory; made maps its name to (class, family).

        required lists the families the package needs (None = plain, repeated for
        several plain families); family_case is the (description, expected) shown.
        """
        exposed = self.exposed(package, creature_cls)
        self.add(f'the {package} package exposes no concrete entity', not exposed,
                 f'only factories (and abstract classes) reachable from {package}',
                 'exposed: ' + ', '.join(sorted(exposed)))
        kinds = self.exposed(package, factory_cls)
        self.add(f'the {package} package exposes at least two concrete factories', len(kinds) >= 2,
                 'two CreatureFactory subclasses', ', '.join(sorted(kinds)) or 'none')
        made = {}
        for name, kind in sorted(kinds.items()):
            factory, _, error, _ = call(kind)
            if error:
                self.add(f'{name}() can be created', False, 'an instance', error)
                continue
            base, _, error_base, _ = call(factory.create_base)
            evolved, _, error_evolved, _ = call(factory.create_evolved)
            if error_base or error_evolved:
                self.add(f'{name} creates its base and evolved entities', False,
                         'two entities', error_base or error_evolved)
                continue
            good = self.creature_checks(f'{name}.create_base()', base, creature_cls)
            good = self.creature_checks(f'{name}.create_evolved()', evolved,
                                        creature_cls) and good
            if not good:
                continue
            self.add(f'{name}: base and evolved are different entities',
                     type(base) is not type(evolved), 'two concrete classes',
                     f'both {type(base).__name__}')
            families = [self.family_of(c, capabilities) for c in (base, evolved)]
            self.add(f'{name}: both entities share the same capabilities',
                     families[0] == families[1], 'both with or both without the capability',
                     f'base {families[0] or "plain"}, evolved {families[1] or "plain"}')
            if families[0] == families[1]:
                made[name] = (kind, families[0])
        found = [f for _, f in made.values()]
        missing = [f for f in set(required) if found.count(f) < required.count(f)]
        self.add(family_case[0], not missing, family_case[1],
                 'families: ' + (', '.join(f'{n}: {f or "plain"}'
                                           for n, (_, f) in sorted(made.items())) or 'none'))
        return made

    def transforms(self, made):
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
                self.add(f'{label}: an attribute keeps the transformed state',
                         problem is None and changed, 'transform() changes an attribute',
                         problem or 'no attribute changed')
                self.add(f'{label}: transform() changes what attack returns',
                         problem is None and boosted != normal, 'a different attack',
                         problem or f'{normal!r} both times')
                self.add(f'{label}: revert() restores the normal attack',
                         problem is None and again == normal, repr(normal),
                         problem or repr(again))

    def spy_factory(self, factory_cls, real, tag, log):
        def make(self_, which):
            log.append((tag, 'factory', which))
            return spy(getattr(real, which)(), log, tag)
        kind = type('ProbeFactory', (factory_cls,), {
            'create_base': lambda self_: make(self_, 'create_base'),
            'create_evolved': lambda self_: make(self_, 'create_evolved')})
        return object.__new__(kind)

    def battle_script(self, factory_cls, made):
        plain = next((k for k, f in made.values() if f is None), None)
        able = next((k for k, f in made.values() if f is not None), None) or next(
            (k for k, f in made.values() if f is None and k is not plain), None)
        functions = self.functions('battle.py')
        if plain is None or able is None:
            return
        one = [f for f in functions if (a := self.annotations(f)) and len(a) == 1
               and 'CreatureFactory' in a[0] and 'list' not in a[0].lower()]
        two = [f for f in functions if (a := self.annotations(f)) and len(a) == 2
               and all('CreatureFactory' in t for t in a)]
        # The single-factory function: base then evolved, described and attacking.
        best = None
        for function in one:
            log = []
            _, output, error, _ = call(function, self.spy_factory(factory_cls, plain(), 0, log))
            calls = [(m, r) for _, m, r in log]
            made_ = [r for m, r in calls if m == 'factory']
            if 'create_evolved' in made_:
                best = (function, calls, output, error)
                break
        if best is None:
            self.add('battle.py: a function receives one factory and tests it', False,
                     'f(factory: CreatureFactory) creating the base and the evolved entity',
                     not_found(one, 'battle.py', 'one parameter naming CreatureFactory'))
        else:
            function, calls, output, error = best
            order = [r for m, r in calls if m == 'factory']
            shown = [r for m, r in calls if m in ('describe', 'attack')]
            described = sum(m == 'describe' for m, _ in calls)
            attacked = sum(m == 'attack' for m, _ in calls)
            self.add(f'battle.py: {function.__name__}() creates the base, then the evolved '
                     'entity', error is None and order[:2] == ['create_base', 'create_evolved'],
                     'create_base, then create_evolved', error or order)
            self.add(f'battle.py: {function.__name__}() describes and attacks with each',
                     error is None and described >= 2 and attacked >= 2
                     and all(str(r) in output for r in shown),
                     'two describe() and two attack() results displayed',
                     error or f'{described} describe, {attacked} attack; output {output!r}')
        found = None
        for function in two:
            log = []
            _, output, error, _ = call(function, self.spy_factory(factory_cls, plain(), 0, log),
                                       self.spy_factory(factory_cls, able(), 1, log))
            if any(m == 'attack' for _, m, _ in log):
                found = (function, log, output, error)
                break
        if found is None:
            self.add('battle.py: a function makes the base entities of two factories fight',
                     False, 'f(a: CreatureFactory, b: CreatureFactory)',
                     not_found(two, 'battle.py', 'two parameters naming CreatureFactory'))
            return
        function, log, output, error = found
        bases = {t for t, m, r in log if m == 'factory' and r == 'create_base'}
        attacks = {t for t, m, _ in log if m == 'attack'}
        shown = [r for _, m, r in log if m in ('describe', 'attack')]
        self.add(f'battle.py: {function.__name__}() makes both base entities fight',
                 error is None and bases == {0, 1} and attacks == {0, 1}
                 and all(str(r) in output for r in shown),
                 'both create_base() entities attack, results displayed',
                 error or f'base from {sorted(bases)}, attacks from {sorted(attacks)}')

    def capacitor(self, made, output):
        lines = output.splitlines()

        def position(text, start):
            return next((i for i in range(start, len(lines)) if text in lines[i]), None)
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
                        reason = f'{name}.{method}(): {step!r} missing or out of order'
                        break
                    start = found + 1
                if reason:
                    break
            if reason is None:
                self.add('capacitor.py: base, then evolved: describe, attack, transform, '
                         'attack, revert', True, '')
                return
            reasons.append(reason)
        self.add('capacitor.py: base, then evolved: describe, attack, transform, attack, '
                 'revert', False, 'each transforming entity before and after transform',
                 '; '.join(reasons) or 'no transforming factory')

    def spy_strategy(self, strategy_cls, real, tag, log):
        def is_valid(self_, *args, **kwargs):
            result = real.is_valid(*args, **kwargs)
            if result is False:
                log.append((tag, 'invalid', None))
            return result

        def act(self_, *args, **kwargs):
            creature = args[0] if args else next(iter(kwargs.values()), None)
            try:
                result = real.act(*args, **kwargs)
            except Exception:
                log.append((tag, 'invalid', None))
                raise
            log.append((tag, 'act', getattr(creature, 'probe_tag', None)))
            return result
        kind = type('ProbeStrategy', (strategy_cls,), {'is_valid': is_valid, 'act': act})
        return object.__new__(kind)

    def tournament(self, factory_cls, strategy_cls, valid, invalid):
        """valid: 3 (factory class, strategy) pairs; invalid: same, pair 1 invalid."""
        functions = self.functions('tournament.py')
        candidates = [f for f in functions if (a := self.annotations(f)) and len(a) == 1
                      and 'CreatureFactory' in a[0] and 'BattleStrategy' in a[0]]

        def opponents(plan, log):
            built = []
            for tag, (factory, strategy) in enumerate(plan):
                spied = self.spy_factory(factory_cls, factory(), tag, log)
                original = spied.create_base, spied.create_evolved

                def tagged(make, _tag=tag):
                    value = make()
                    value.probe_tag = _tag
                    return value
                spied.create_base = lambda _m=original[0], _t=tagged: _t(_m)
                spied.create_evolved = lambda _m=original[1], _t=tagged: _t(_m)
                built.append((spied, self.spy_strategy(strategy_cls, strategy, tag, log)))
            return built
        chosen = None
        for function in candidates:
            log = []
            _, _, error, _ = call(function, opponents(valid, log))
            if any(m == 'act' for _, m, _ in log):
                chosen = (function, log, error)
                break
        if chosen is None:
            self.add('tournament.py: one battle function takes the list of opponents', False,
                     'f(opponents: list[tuple[CreatureFactory, BattleStrategy]])',
                     not_found(candidates, 'tournament.py', 'one parameter naming '
                               'CreatureFactory and BattleStrategy'))
            return
        function, log, error = chosen
        acts = [(t, c) for t, m, c in log if m == 'act']
        own = all(t == c for t, c in acts)
        pairs = [frozenset(c for _, c in acts[i:i + 2]) for i in range(0, len(acts), 2)]
        wanted = {frozenset(p) for p in ((0, 1), (0, 2), (1, 2))}
        self.add(f'tournament.py: {function.__name__}() makes each of 3 opponents face every '
                 'other one once', error is None and own and len(pairs) == 3
                 and set(pairs) == wanted, '3 battles: 0-1, 0-2, 1-2, each entity with its '
                 'own strategy', error or f'acts {acts}')
        log = []
        _, _, error, exc = call(function, opponents(invalid, log))
        stop = next((i for i, (t, m, _) in enumerate(log) if m == 'invalid' and t == 1), None)
        later = [] if stop is None else [e for e in log[stop + 1:] if e[1] == 'act']
        escaped_ok = exc is None or (isinstance(exc, Exception) and type(
            exc).__module__.split('.')[0] == self.STRATEGY_PACKAGE)
        self.add(f'tournament.py: {function.__name__}() aborts on an invalid entity-strategy '
                 'pair', stop is not None and not later and escaped_ok,
                 'no battle after the invalid pair (caught, or the dedicated exception)',
                 error if not escaped_ok else 'never detected' if stop is None
                 else f'{len(later)} acts after the invalid pair')

    def check(self):
        try:
            getattr(self, f'part{self.index}')()
        except BaseException:
            self.add('the scenarios complete', False, 'no probe failure',
                     traceback.format_exc()[-400:])
        finally:
            os.chdir(self.scratch.parent)
            shutil.rmtree(self.scratch, ignore_errors=True)
        return self.results


def main(checks_cls):
    submission, index, metadata = sys.argv[1:]
    results = checks_cls(int(index), submission).check()
    write_results(metadata, results)
