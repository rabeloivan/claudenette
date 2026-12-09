"""Private child-process driver for DataDeck (Python Module 07) exercises 0 to
2.

The shared probe (tests/python_creatures.py) does the work; this file names the
ex0, ex1 and ex2 packages and the scenarios of each exercise. Unlike Code Nexus
1.0, the subject says capability methods return strings "just like the attack
method".
"""
import importlib
import inspect
from pathlib import Path
import sys
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_creatures import (  # noqa: E402
    Checks as CreatureChecks, call, main, spy, strings)

STEPS = {
    'HealCapability': ('heal',),
    'TransformCapability': ('transform', 'revert'),
}


class Checks(CreatureChecks):
    """Probes of one exercise, run in a child process."""

    STRATEGY_PACKAGE = 'ex2'

    # -- shared lookups -----------------------------------------------------
    def foundation(self) -> Any:
        """ex0's Creature and CreatureFactory, or one failed case when ex0 is
        broken."""
        _, _, error, _ = call(importlib.import_module, 'ex0')
        creature = self.abstract('ex0', 'Creature') if error is None else None
        factory = (
            self.abstract('ex0', 'CreatureFactory') if error is None else None
        )
        if creature is None or factory is None:
            self.add('ex0 provides Creature and CreatureFactory', False,
                     'the ex0 abstract classes', error or 'missing')
            return None
        return creature, factory

    def capabilities(self) -> Any:
        """Return the abstract capability classes of ex1 by name."""
        return {name: self.abstract('ex1', name) for name in STEPS}

    # -- ex0 ----------------------------------------------------------------
    def part0(self) -> None:
        """Check exercise 0: the Creature hierarchy and its factories."""
        if self.load('ex0') is None:
            return
        creature = self.abstract_class(
            'ex0', 'Creature', ('attack',), ('describe',)
        )
        factory = self.abstract_class('ex0', 'CreatureFactory',
                                      ('create_base', 'create_evolved'))
        if None in (creature, factory):
            return
        made = self.factories(
            'ex0',
            creature,
            {},
            factory,
            (None, None),
            (
                'the ex0 package provides two Creature families',
                'two factories, each with a base and an evolved Creature',
            ),
        )
        self.battle_script(factory, made)
        self.run_script('battle.py')

    # -- ex1 ----------------------------------------------------------------
    def part1(self) -> None:
        """Check exercise 1: the capabilities and the creatures that
        have them.
        """
        found = self.foundation()
        if found is None or self.load('ex1') is None:
            return
        creature, factory = found
        heal = self.abstract_class('ex1', 'HealCapability', ('heal',))
        transform = self.abstract_class(
            'ex1', 'TransformCapability', ('transform', 'revert')
        )
        for name, capability in (
            ('HealCapability', heal),
            ('TransformCapability', transform),
        ):
            if capability is not None:
                self.add(
                    f'{name} does not inherit from Creature',
                    not issubclass(capability, creature),
                    'a separate abstract class',
                    f'{name} is a Creature',
                )
        if None in (heal, transform):
            return
        self.builds_on_ex0(creature, factory)
        made = self.factories(
            'ex1',
            creature,
            self.capabilities(),
            factory,
            tuple(STEPS),
            (
                'the ex1 package provides a healing and a transforming family',
                'a HealCapability family and a TransformCapability family',
            ),
        )
        self.capability_returns(made)
        self.transforms(made)
        self.capacitor_order(made, self.run_script('capacitor.py'))

    def builds_on_ex0(self, creature: Any, factory: Any) -> None:
        """Every entity and factory class ex1 defines extends ex0's exact
        classes."""
        wrong = []
        for module_name, module in sorted(sys.modules.items()):
            if module_name != 'ex1' and not module_name.startswith('ex1.'):
                continue
            for name, value in sorted(vars(module).items()):
                if (
                    not inspect.isclass(value)
                    or value.__module__ != module_name
                ):
                    continue
                if name in ('Creature', 'CreatureFactory'):
                    wrong.append(f'{name} redefined in {module_name}')
                elif hasattr(value, 'attack') and not issubclass(
                    value, creature
                ):
                    wrong.append(f'{name} is not an ex0 Creature')
                elif hasattr(value, 'create_base') and not issubclass(
                    value, factory
                ):
                    wrong.append(f'{name} is not an ex0 CreatureFactory')
        self.add(
            "the ex1 factories and entities build on ex0's Creature and"
            " CreatureFactory",
            not wrong,
            'subclasses of the classes ex0 defines',
            '; '.join(wrong),
        )

    def capability_returns(self, made: Any) -> None:
        """Check that every capability method of each creature returns
        a message.
        """
        for name, (kind, family) in sorted(made.items()):
            for method in ('create_base', 'create_evolved'):
                creature = getattr(kind(), method)()
                for step in STEPS.get(family, ()):
                    text, _, error, _ = self.capability_call(creature, step)
                    self.add(
                        f'{name}.{method}(): {step}() returns a message',
                        error is None
                        and isinstance(text, str)
                        and text.strip(),
                        'a non-empty str, like attack()',
                        error or repr(text),
                    )

    def capacitor_order(self, made: Any, output: str) -> None:
        """Check the order of the capacitor's output."""
        lines = output.splitlines()

        def after(text: str, start: int) -> Any:
            """Return the first line from start that contains text, or None."""
            return next(
                (i for i in range(start, len(lines)) if text in lines[i]), None
            )
        for family, title, shown in (
                ('HealCapability', 'healing', 'describe, attack, heal'),
                ('TransformCapability', 'transforming',
                 'describe, attack, transform, attack, revert')):
            kinds = [k for _, (k, f) in sorted(made.items()) if f == family]
            reasons = [] if kinds else ['no such family']
            for kind in kinds:
                reason = self.family_order(kind, family, after)
                if reason is None:
                    break
                reasons.append(reason)
            else:
                reason = '; '.join(reasons)
            self.add(
                f'capacitor.py: {title} entities, base then evolved: {shown}',
                reason is None,
                f'each {title} entity: {shown}',
                reason,
            )

    def family_order(self, kind: Any, family: Any, after: Any) -> Any:
        """None when one factory's base, then evolved entity appear in
        order."""
        start = 0
        for method in ('create_base', 'create_evolved'):
            creature = getattr(kind(), method)()
            names = ['describe', 'attack'] + (
                ['heal'] if family == 'HealCapability'
                else ['transform', 'attack', 'revert'])
            for name in names:
                text, _, error, _ = (
                    self.capability_call(creature, name)
                    if name == 'heal'
                    else call(getattr(creature, name))
                )
                if error:
                    return f'{type(creature).__name__}.{name}(): {error}'
                # A heal on another target words its message differently.
                if name == 'heal' and self.heal_target(creature):
                    continue
                found = after(str(text), start)
                if found is None:
                    return (
                        f'{type(creature).__name__}: {text!r} missing or out'
                        ' of order'
                    )
                start = found + 1
        return None

    def heal_target(self, creature: Any) -> Any:
        """Whether heal() takes a target."""
        args, kwargs = self.target_arguments(creature.heal, creature)
        return bool(args or kwargs)

    # -- ex2 ----------------------------------------------------------------
    def newcomers(
        self, creature_cls: Any, capabilities: Any, template: Any
    ) -> Any:
        """A plain, a healing and a transforming family the student never
        saw."""
        def stubs(*classes: Any) -> Any:
            """Return stand-ins for the abstract methods of classes."""
            names = set().union(
                *(getattr(c, '__abstractmethods__', set()) for c in classes)
            )
            return {
                n: (lambda self_, *args, _n=n: f'{_n} probe') for n in names
            }

        def attack(self_: Any) -> Any:
            """Attack as the newcomer creature."""
            return (
                'Probemorph strikes hard!'
                if self_.probe_form
                else 'Probemorph probes.'
            )

        def transform(self_: Any) -> Any:
            """Transform the newcomer creature."""
            self_.probe_form = True
            return 'Probemorph shifts.'

        def revert(self_: Any) -> Any:
            """Revert the newcomer creature."""
            self_.probe_form = False
            return 'Probemorph settles.'
        heal_cls, transform_cls = (capabilities['HealCapability'],
                                   capabilities['TransformCapability'])
        kinds = {
            None: type(
                'Probeling',
                (creature_cls,),
                {
                    **stubs(creature_cls),
                    'attack': lambda self_: 'Probeling probes.',
                },
            ),
            'HealCapability': type(
                'Probeheal',
                (creature_cls, heal_cls),
                {
                    **stubs(creature_cls, heal_cls),
                    'attack': lambda self_: 'Probeheal probes.',
                    'heal': lambda self_, target=None: 'Probeheal heals.',
                },
            ),
            'TransformCapability': type(
                'Probemorph',
                (creature_cls, transform_cls),
                {
                    **stubs(creature_cls, transform_cls),
                    'attack': attack,
                    'transform': transform,
                    'revert': revert,
                },
            ),
        }
        made = {}
        for family, kind in kinds.items():
            value: Any = object.__new__(kind)
            value.__dict__.update(vars(template))
            value.probe_form = False
            made[family] = value
        return made

    def acts(self, strategy: Any, creature: Any) -> Any:
        """Let a strategy act on a spied creature; return the log and
        any error.
        """
        log: list[Any] = []
        _, _, error, exc = call(strategy.act, spy(creature, log, 0))
        return [m for _, m, _ in log if m != 'describe'], error, exc

    def part2(self) -> None:
        """Check exercise 2: the battle strategies and the tournament."""
        if self.load('ex2') is None:
            return
        strategy_cls = self.abstract_class(
            'ex2', 'BattleStrategy', ('act', 'is_valid')
        )
        found = self.foundation()
        call(importlib.import_module, 'ex1')
        capabilities = self.capabilities()
        if found is None or None in capabilities.values():
            if found is not None:
                self.add(
                    'ex1 provides HealCapability and TransformCapability',
                    False,
                    'the ex1 abstract classes',
                    'missing',
                )
            return
        if strategy_cls is None:
            return
        creature_cls, factory_cls = found
        families: dict[Optional[str], Any] = {}
        for package in ('ex0', 'ex1'):
            importlib.import_module(package)
            for kind in self.exposed(package, factory_cls).values():
                sample, _, error, _ = call(lambda: kind().create_base())
                if error is None:
                    families.setdefault(
                        self.family_of(sample, capabilities), kind
                    )
        if set(families) != {None, *STEPS}:
            self.add(
                'ex0 and ex1 provide a plain, a healing and a transforming'
                ' factory',
                False,
                'three factory families',
                ', '.join(
                    f'{k.__name__}: {f or "plain"}'
                    for f, k in families.items()
                )
                or 'none',
            )
            return
        strategies = {}
        for name, kind in sorted(self.exposed('ex2', strategy_cls).items()):
            value, _, error, _ = call(kind)
            if error:
                self.add(
                    f'{name}() can be created', False, 'an instance', error
                )
            else:
                strategies[name] = value
        new = self.newcomers(
            creature_cls, capabilities, families[None]().create_base()
        )
        cases = {
            'plain entity': families[None]().create_base(),
            'healing entity': families['HealCapability']().create_base(),
            'transforming entity': families[
                'TransformCapability'
            ]().create_base(),
            'new plain family': new[None],
            'new healing family': new['HealCapability'],
            'new transforming family': new['TransformCapability'],
        }
        verdicts: dict[str, Any] = {}
        for name, value in strategies.items():
            verdicts[name] = {}
            for label, creature in cases.items():
                result, _, error, _ = call(value.is_valid, creature)
                verdicts[name][label] = (
                    result
                    if error is None and isinstance(result, bool)
                    else error or repr(result)
                )
        shown = (
            '; '.join(f'{n}: {v}' for n, v in verdicts.items())
            or 'no strategy exposed'
        )
        rows = {'every': {label: True for label in cases}}
        for family, word in (('HealCapability', 'healing'),
                             ('TransformCapability', 'transforming')):
            rows[family] = {label: word in label for label in cases}
        chosen = {row: [n for n, v in verdicts.items() if v == wanted]
                  for row, wanted in rows.items()}
        self.add(
            'a strategy is valid for every entity, including a new family',
            chosen['every'],
            'is_valid True for every Creature',
            shown,
        )
        for family in STEPS:
            self.add(
                f'a strategy is valid exactly for {family} entities, including'
                ' a new family (isinstance on the capability)',
                chosen[family],
                f'is_valid True only for {family} entities',
                shown,
            )
        if not all(chosen.values()):
            return
        normal = strategies[chosen['every'][0]]
        defensive = strategies[chosen['HealCapability'][0]]
        aggressive = strategies[chosen['TransformCapability'][0]]
        for label in ('plain entity', 'healing entity', 'transforming entity'):
            creature = {'plain entity': families[None], 'healing entity':
                        families['HealCapability'], 'transforming entity':
                        families['TransformCapability']}[label]().create_base()
            calls, error, _ = self.acts(normal, creature)
            self.add(
                f'{type(normal).__name__}.act() only attacks with a {label}',
                error is None and calls == ['attack'],
                "['attack']",
                error or calls,
            )
        for strategy, family, wanted, word in (
            (
                aggressive,
                'TransformCapability',
                ['transform', 'attack', 'revert'],
                'transforms, attacks, then reverts',
            ),
            (
                defensive,
                'HealCapability',
                ['attack', 'heal'],
                'attacks, then heals',
            ),
        ):
            title = 'healing' if family == 'HealCapability' else 'transforming'
            for label, creature in (
                (f'{title} entity', families[family]().create_base()),
                (f'new {title} family', new[family]),
            ):
                calls, error, _ = self.acts(strategy, creature)
                self.add(
                    f'{type(strategy).__name__}.act() {word} a {label}',
                    error is None and calls == wanted,
                    str(wanted),
                    error or calls,
                )
            for label, creature in (
                ('plain entity', families[None]().create_base()),
                ('new plain family', new[None]),
            ):
                calls, error, exc = self.acts(strategy, creature)
                own = exc is not None and isinstance(exc, Exception) \
                    and type(exc).__module__.split('.')[0] == 'ex2'
                named = exc is not None and any(
                    s in str(exc)
                    for s in strings(creature)
                    if s in str(creature.describe())
                )
                self.add(
                    f'{type(strategy).__name__}.act() on a {label} raises a'
                    ' dedicated exception naming the entity',
                    own and named and not calls,
                    'an Exception subclass defined in ex2, message with the'
                    ' name, no action',
                    (
                        error or 'no exception'
                        if not calls
                        else f'called {calls}'
                    ),
                )
        plain_f, heal_f, transform_f = (
            families[None],
            families['HealCapability'],
            families['TransformCapability'],
        )
        self.tournament(
            factory_cls,
            strategy_cls,
            [
                (plain_f, normal),
                (heal_f, defensive),
                (transform_f, aggressive),
            ],
            [(plain_f, normal), (plain_f, aggressive), (heal_f, defensive)],
        )
        self.run_script('tournament.py')


if __name__ == '__main__':
    main(Checks)
