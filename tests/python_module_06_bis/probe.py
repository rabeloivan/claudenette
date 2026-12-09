"""Private child-process driver for Code Nexus 1.0 exercises 3 and 4.

The shared probe (tests/python_creatures.py) does the work; this file names the
ex3 and ex4 packages and the scenarios of each exercise.
"""
import importlib
from pathlib import Path
import sys
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_creatures import (  # noqa: E402
    Checks as CreatureChecks, call, main, spy, strings)


class Checks(CreatureChecks):
    """Probes of one exercise, run in a child process."""

    STRATEGY_PACKAGE = 'ex4'

    def part3(self) -> None:
        """Check part 3: the Creature hierarchy, its factories and
        battle.py.
        """
        if self.load('ex3') is None:
            return
        creature = self.abstract_class(
            'ex3', 'Creature', ('attack',), ('describe',)
        )
        capability = self.abstract_class(
            'ex3', 'TransformCapability', ('transform', 'revert')
        )
        factory = self.abstract_class('ex3', 'CreatureFactory',
                                      ('create_base', 'create_evolved'))
        if capability is not None and creature is not None:
            self.add(
                'TransformCapability does not inherit from Creature',
                not issubclass(capability, creature),
                'a separate abstract class',
                'TransformCapability is a Creature',
            )
        if None in (creature, capability, factory):
            return
        made = self.factories(
            'ex3',
            creature,
            {'TransformCapability': capability},
            factory,
            (None, 'TransformCapability'),
            (
                'one factory makes plain entities, another transforming ones',
                'a plain family and a TransformCapability family',
            ),
        )
        self.transforms(made)
        self.battle_script(factory, made)
        self.run_script('battle.py')
        self.capacitor(made, self.run_script('capacitor.py'))

    # -- ex4 ----------------------------------------------------------------
    def newcomers(self, creature_cls: type, capability: type,
                  template: Any) -> list[Any]:
        """A plain and a transforming family the student never saw."""
        def stubs(*classes: type) -> dict[str, Callable[..., str]]:
            """Return stand-ins for the abstract methods of classes."""
            names = set().union(
                *(getattr(c, '__abstractmethods__', set()) for c in classes)
            )
            return {n: (lambda self_, _n=n: f'{_n} probe') for n in names}
        plain = type(
            'Probeling',
            (creature_cls,),
            {
                **stubs(creature_cls),
                'attack': lambda self_: 'Probeling probes.',
            },
        )

        def attack(self_: Any) -> str:
            """Attack as the newcomer creature."""
            return (
                'Probemorph strikes hard!'
                if self_.probe_form
                else 'Probemorph probes.'
            )

        def transform(self_: Any) -> str:
            """Transform the newcomer creature."""
            self_.probe_form = True
            return 'Probemorph shifts.'

        def revert(self_: Any) -> str:
            """Revert the newcomer creature."""
            self_.probe_form = False
            return 'Probemorph settles.'
        able = type(
            'Probemorph',
            (creature_cls, capability),
            {
                **stubs(creature_cls, capability),
                'attack': attack,
                'transform': transform,
                'revert': revert,
            },
        )
        made: list[Any] = []
        for kind in (plain, able):
            value: Any = object.__new__(kind)
            value.__dict__.update(vars(template))
            value.probe_form = False
            made.append(value)
        return made

    def part4(self) -> None:
        """Check part 4: the battle strategies and the tournament."""
        if self.load('ex4') is None:
            return
        strategy_cls = self.abstract_class(
            'ex4', 'BattleStrategy', ('act', 'is_valid')
        )
        creature_cls = self.abstract('ex3', 'Creature')
        capability = self.abstract('ex3', 'TransformCapability')
        factory_cls = self.abstract('ex3', 'CreatureFactory')
        if None in (strategy_cls, creature_cls, capability, factory_cls):
            self.add(
                'ex3 provides Creature, TransformCapability and'
                ' CreatureFactory',
                False,
                'the ex3 abstract classes',
                'missing',
            )
            return
        importlib.import_module('ex3')
        factories = self.exposed('ex3', factory_cls)
        plain_f = able_f = None
        for kind in factories.values():
            sample = kind().create_base()
            if isinstance(sample, capability):
                able_f = able_f or kind
            else:
                plain_f = plain_f or kind
        if plain_f is None or able_f is None:
            self.add('ex3 provides a plain and a transforming factory', False,
                     'two factory families', ', '.join(factories) or 'none')
            return
        kinds = self.exposed('ex4', strategy_cls)
        strategies = {}
        for name, kind in sorted(kinds.items()):
            value, _, error, _ = call(kind)
            if error:
                self.add(
                    f'{name}() can be created', False, 'an instance', error
                )
            else:
                strategies[name] = value
        new_plain, new_able = self.newcomers(creature_cls, capability,
                                             plain_f().create_base())
        cases = {
            'plain entity': plain_f().create_base(),
            'transforming entity': able_f().create_base(),
            'new plain family': new_plain,
            'new transforming family': new_able,
        }
        verdicts: dict[str, dict[str, Any]] = {}
        for name, value in strategies.items():
            verdicts[name] = {}
            for label, creature in cases.items():
                result, _, error, _ = call(value.is_valid, creature)
                verdicts[name][label] = (
                    result
                    if error is None and isinstance(result, bool)
                    else error or repr(result)
                )
        everyone = {label: True for label in cases}
        capable_only = {
            'plain entity': False,
            'transforming entity': True,
            'new plain family': False,
            'new transforming family': True,
        }
        normal = [n for n, v in verdicts.items() if v == everyone]
        aware = [n for n, v in verdicts.items() if v == capable_only]
        shown = (
            '; '.join(f'{n}: {v}' for n, v in verdicts.items())
            or 'no strategy exposed'
        )
        self.add(
            'a strategy is valid for every entity, including a new family',
            normal,
            'is_valid True for every Creature',
            shown,
        )
        self.add(
            'a strategy is valid exactly for TransformCapability entities, '
            'including a new family (isinstance on the capability)',
            aware,
            'is_valid True only for transforming entities',
            shown,
        )
        if not normal or not aware:
            return
        normal, aware = strategies[normal[0]], strategies[aware[0]]
        for label, factory in (('plain', plain_f), ('transforming', able_f)):
            log: list[Any] = []
            creature = spy(factory().create_base(), log, 0)
            _, _, error, _ = call(normal.act, creature)
            calls = [m for _, m, _ in log if m != 'describe']
            self.add(
                f'{type(normal).__name__}.act() only attacks with a {label}'
                ' entity',
                error is None and calls == ['attack'],
                "['attack']",
                error or calls,
            )
        for label, creature in (
            ('transforming entity', able_f().create_base()),
            ('new transforming family', new_able),
        ):
            log = []
            _, _, error, _ = call(aware.act, spy(creature, log, 0))
            calls = [m for _, m, _ in log if m != 'describe']
            self.add(
                f'{type(aware).__name__}.act() transforms, attacks, then'
                f' reverts a {label}',
                error is None and calls == ['transform', 'attack', 'revert'],
                "['transform', 'attack', 'revert']",
                error or calls,
            )
        for label, creature in (('plain entity', plain_f().create_base()),
                                ('new plain family', new_plain)):
            log = []
            _, _, error, exc = call(aware.act, spy(creature, log, 0))
            own = exc is not None and isinstance(exc, Exception) \
                and type(exc).__module__.split('.')[0] == 'ex4'
            named = exc is not None and any(
                s in str(exc)
                for s in strings(creature)
                if s in str(creature.describe())
            )
            calls = [m for _, m, _ in log if m != 'describe']
            self.add(
                f'{type(aware).__name__}.act() on a {label} raises a dedicated'
                ' exception naming the entity',
                own and named and not calls,
                'an Exception subclass defined in ex4, message with the name, '
                'no attack',
                error or 'no exception' if not calls else f'called {calls}',
            )
        self.tournament(factory_cls, strategy_cls,
                        [(plain_f, normal), (able_f, aware), (able_f, normal)],
                        [(plain_f, normal), (plain_f, aware), (able_f, aware)])
        self.run_script('tournament.py')


if __name__ == '__main__':
    main(Checks)
