"""Behaviour probe for Functional Programming, run as
`python3 -I inner.py <file> <index> <out.json>` from the exercise directory. It
imports the student's file (its import-time output is discarded), calls the
functions the subject names with Claudenette's own data and recording spells,
and writes the results. Values the subject fixes are compared exactly;
demonstration wording never is. Standalone on purpose: Claudenette's own
packages are not importable here."""
import contextlib
import functools
import importlib.util
import inspect
import io
import json
from pathlib import Path
import re
import sys
from typing import Any

PATH, INDEX, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
results = []


def add(description: str, ok: Any, expected: Any, actual: Any = '') -> None:
    """Record one probe result."""
    results.append(
        {
            'description': description,
            'ok': bool(ok),
            'expected': str(expected),
            'actual': '' if ok else str(actual),
        }
    )


def attempt(action: Any) -> Any:
    """('value', result) or ('raised', 'Type: message'), stdout captured."""
    stream = io.StringIO()
    try:
        with contextlib.redirect_stdout(stream):
            value = action()
    except Exception as error:  # reported, never raised
        return 'raised', f'{type(error).__name__}: {error}', stream.getvalue()
    return 'value', value, stream.getvalue()


def equals(description: str, action: Any, expected: Any) -> None:
    """Check that an action returns a value of the expected type and value."""
    kind, value, _ = attempt(action)
    ok = (
        kind == 'value' and type(value) is type(expected) and value == expected
    )
    add(
        description,
        ok,
        repr(expected),
        repr(value) if kind == 'value' else value,
    )


def holds(description: str, action: Any, expected: Any) -> None:
    """action returns (ok, shown) or raises."""
    kind, value, _ = attempt(action)
    if kind == 'raised':
        add(description, False, expected, value)
    else:
        add(description, value[0], expected, value[1])


def missing(module: Any, names: Any) -> Any:
    """Record the functions a module lacks and return their names."""
    absent = [
        name for name in names if not callable(getattr(module, name, None))
    ]
    for name in absent:
        add(f'{name} is defined', False, 'a function', 'missing')
    return absent


def closure_without_attributes(function: Any) -> Any:
    """Whether a function keeps state in closure cells, not attributes."""
    cells = getattr(function, '__closure__', None)
    return (
        bool(cells) and not vars(function),
        (
            f'closure cells {len(cells or ())}, function attributes'
            f' {sorted(vars(function))}'
        ),
    )


# -- ex0
# ---------------------------------------------------------------------------------
def ex0(m: Any) -> None:
    """Check exercise 0: the lambda functions."""
    if missing(
        m,
        ('artifact_sorter', 'power_filter', 'spell_transformer', 'mage_stats'),
    ):
        return
    artifacts = [{'name': 'Crystal Orb', 'power': 85, 'type': 'orb'},
                 {'name': 'Rune', 'power': 40, 'type': 'stone'},
                 {'name': 'Fire Staff', 'power': 92, 'type': 'staff'}]
    equals(
        'artifact_sorter sorts by power, highest first',
        lambda: [
            a['name'] for a in m.artifact_sorter([dict(a) for a in artifacts])
        ],
        ['Fire Staff', 'Crystal Orb', 'Rune'],
    )
    holds(
        'artifact_sorter returns a list',
        lambda: (
            isinstance(m.artifact_sorter(list(artifacts)), list),
            type(m.artifact_sorter(list(artifacts))).__name__,
        ),
        'a list',
    )
    mages = [{'name': 'Ana', 'power': 70, 'element': 'fire'},
             {'name': 'Bo', 'power': 50, 'element': 'air'},
             {'name': 'Rui', 'power': 41, 'element': 'water'}]
    equals(
        'power_filter keeps power >= min_power (50 kept at 50)',
        lambda: [g['name'] for g in m.power_filter(list(mages), 50)],
        ['Ana', 'Bo'],
    )
    holds('power_filter returns a list',
          lambda: (isinstance(m.power_filter(list(mages), 0), list),
                   type(m.power_filter(list(mages), 0)).__name__), 'a list')
    equals(
        'power_filter with nobody strong enough',
        lambda: m.power_filter(list(mages), 99),
        [],
    )
    equals('spell_transformer frames each spell as "* name *"',
           lambda: m.spell_transformer(['fireball', 'heal', 'shield']),
           ['* fireball *', '* heal *', '* shield *'])
    stats = attempt(lambda: m.mage_stats(list(mages)))
    for key, expected in (
        ('max_power', 70),
        ('min_power', 41),
        ('avg_power', 53.67),
    ):
        kind, value, _ = stats
        got = (
            value.get(key, '<missing>')
            if kind == 'value' and isinstance(value, dict)
            else value
        )
        ok = (
            kind == 'value' and type(got) is type(expected) and got == expected
        )
        add(
            f'mage_stats {key}'
            + (' (rounded to 2 decimals)' if key == 'avg_power' else ''),
            ok,
            repr(expected),
            repr(got),
        )


# -- ex1
# ---------------------------------------------------------------------------------
def recording(tag: Any, calls: Any = None) -> Any:
    """Return a spell that records its calls."""
    def spell(target: Any, power: Any) -> Any:
        """Record a call and return its tag, target and power as text."""
        if calls is not None:
            calls.append((tag, target, power))
        return f'{tag}:{target}:{power}'
    return spell


def ex1(m: Any) -> None:
    """Check exercise 1: the higher-order functions."""
    if missing(m, ('spell_combiner', 'power_amplifier', 'conditional_caster',
                   'spell_sequence')):
        return
    a, b = recording('A'), recording('B')
    equals(
        'spell_combiner returns a tuple of both results',
        lambda: m.spell_combiner(a, b)('Dragon', 10),
        ('A:Dragon:10', 'B:Dragon:10'),
    )
    equals('power_amplifier multiplies power before casting',
           lambda: m.power_amplifier(a, 3)('Dragon', 10), 'A:Dragon:30')
    equals('power_amplifier keeps the spell signature (keyword call)',
           lambda: m.power_amplifier(a, 2)(target='Imp', power=7), 'A:Imp:14')
    equals(
        'conditional_caster casts when the condition holds',
        lambda: m.conditional_caster(lambda t, p: p > 5, a)('Orc', 9),
        'A:Orc:9',
    )
    equals(
        'conditional_caster returns "Spell fizzled" when it fails',
        lambda: m.conditional_caster(lambda t, p: p > 5, a)('Orc', 2),
        'Spell fizzled',
    )
    cast: list[Any] = []
    holds(
        'conditional_caster does not cast when the condition fails',
        lambda: (
            m.conditional_caster(lambda t, p: False, recording('A', cast))(
                'Orc', 2
            )
            is not None
            and not cast,
            f'the spell was cast {len(cast)} time(s)',
        ),
        'no cast',
    )
    seen = []

    def condition(target: Any, power: Any) -> Any:
        """Record the arguments and allow the cast."""
        seen.append((target, power))
        return True
    holds('conditional_caster gives the condition the same arguments',
          lambda: (m.conditional_caster(condition, a)('Elf', 4) == 'A:Elf:4'
                   and seen == [('Elf', 4)], f'condition saw {seen}'),
          "condition('Elf', 4)")
    calls: list[Any] = []
    equals(
        'spell_sequence returns every result in order',
        lambda: m.spell_sequence(
            [
                recording('A', calls),
                recording('B', calls),
                recording('C', calls),
            ]
        )('Troll', 5),
        ['A:Troll:5', 'B:Troll:5', 'C:Troll:5'],
    )
    equals('spell_sequence of no spells returns an empty list',
           lambda: m.spell_sequence([])('Troll', 5), [])
    holds(
        'each builder returns a callable spell',
        lambda: (
            all(
                callable(f)
                for f in (
                    m.spell_combiner(a, b),
                    m.power_amplifier(a, 2),
                    m.conditional_caster(lambda t, p: True, a),
                    m.spell_sequence([a]),
                )
            ),
            'a non-callable',
        ),
        'callables',
    )


# -- ex2
# ---------------------------------------------------------------------------------
def ex2(m: Any) -> None:
    """Check exercise 2: the closures and their state."""
    if missing(m, ('mage_counter', 'spell_accumulator', 'enchantment_factory',
                   'memory_vault')):
        return

    def counters() -> Any:
        """Return the counts of two independent mage counters."""
        first, second = m.mage_counter(), m.mage_counter()
        return [first(), first(), first(), second()]
    equals(
        'mage_counter counts from 1; a second counter is independent',
        counters,
        [1, 2, 3, 1],
    )
    holds('mage_counter returns a closure (state in enclosed variables)',
          lambda: closure_without_attributes(m.mage_counter()), 'a closure')

    def accumulators() -> Any:
        """Return the totals of two independent accumulators."""
        grow, other = m.spell_accumulator(100), m.spell_accumulator(10)
        return [grow(20), grow(30), other(5)]
    equals('spell_accumulator adds to its total; accumulators are independent',
           accumulators, [120, 150, 15])
    holds(
        'spell_accumulator returns a closure',
        lambda: closure_without_attributes(m.spell_accumulator(1)),
        'a closure',
    )
    equals('enchantment_factory("Flaming")("Sword")',
           lambda: m.enchantment_factory('Flaming')('Sword'), 'Flaming Sword')
    equals('enchantment_factory("Frozen")("Shield")',
           lambda: m.enchantment_factory('Frozen')('Shield'), 'Frozen Shield')

    def vault_values() -> Any:
        """Return what two independent vaults store and recall."""
        vault, other = m.memory_vault(), m.memory_vault()
        vault['store']('secret', 42)
        vault['store']('rune', 'ansuz')
        return [vault['recall']('secret'), vault['recall']('rune'),
                vault['recall']('unknown'), other['recall']('secret')]
    equals(
        'memory_vault stores and recalls; "Memory not found" otherwise; vaults'
        ' are independent',
        vault_values,
        [42, 'ansuz', 'Memory not found', 'Memory not found'],
    )
    holds(
        'memory_vault keeps its memory in a closure',
        lambda: (
            lambda vault: (
                isinstance(vault, dict)
                and {'store', 'recall'} <= set(vault)
                and all(
                    closure_without_attributes(vault[k])[0]
                    for k in ('store', 'recall')
                ),
                f'returned {vault!r}',
            )
        )(m.memory_vault()),
        "a dict with 'store' and 'recall' closures",
    )


# -- ex3
# ---------------------------------------------------------------------------------
def ex3(m: Any) -> None:
    """Check exercise 3: the functools tools."""
    if missing(m, ('spell_reducer', 'partial_enchanter', 'memoized_fibonacci',
                   'spell_dispatcher')):
        return
    powers = [10, 20, 30, 40]
    for operation, expected in (
        ('add', 100),
        ('multiply', 240000),
        ('max', 40),
        ('min', 10),
    ):
        equals(
            f'spell_reducer {operation}',
            lambda op=operation: m.spell_reducer(list(powers), op),
            expected,
        )
    equals(
        'spell_reducer of no spells returns 0',
        lambda: m.spell_reducer([], 'add'),
        0,
    )
    kind, value, _ = attempt(lambda: m.spell_reducer(list(powers), 'divide'))
    add(
        'spell_reducer handles an unknown operation (ValueError or a result)',
        kind == 'value' or value.startswith('ValueError'),
        'a ValueError or a value',
        value,
    )

    calls = []

    def base(power: Any, element: Any, target: Any) -> Any:
        """Record a call and return its arguments as text."""
        calls.append((power, element, target))
        return f'{element}:{power}:{target}'
    kind, enchanters, _ = attempt(lambda: m.partial_enchanter(base))
    valid = kind == 'value' and isinstance(enchanters, dict)
    add('partial_enchanter returns 3 functools.partial objects',
        valid and len(enchanters) == 3
        and all(isinstance(f, functools.partial) for f in enchanters.values()),
        'a dict of 3 functools.partial', repr(enchanters))
    if valid:
        for function in enchanters.values():
            attempt(lambda f=function: f(target='Sword'))
    add('each enchantment pre-fills power=50 and passes the target',
        len(calls) == 3 and all(c[0] == 50 and c[2] == 'Sword' for c in calls),
        "base(power=50, element=..., target='Sword') three times", repr(calls))
    add(
        'the 3 enchantments have distinct elements',
        len({c[1] for c in calls}) == 3,
        'three different elements',
        repr([c[1] for c in calls]),
    )

    for n, expected in ((0, 0), (1, 1), (10, 55), (15, 610)):
        equals(
            f'memoized_fibonacci({n})',
            lambda n=n: m.memoized_fibonacci(n),
            expected,
        )
    fib = m.memoized_fibonacci
    holds(
        'memoized_fibonacci is cached with lru_cache (cache_info)',
        lambda: (
            callable(getattr(fib, 'cache_info', None)),
            'no cache_info()',
        ),
        'memoized_fibonacci.cache_info()',
    )

    def hit() -> Any:
        """Whether a cached call counts as a hit."""
        before = fib.cache_info().hits
        fib(15)
        return fib.cache_info().hits > before, 'no new cache hit'
    holds(
        'a repeated memoized_fibonacci call is a cache hit',
        hit,
        'one more hit',
    )

    kind, dispatch, _ = attempt(m.spell_dispatcher)
    try:
        registry = (
            dict(getattr(dispatch, 'registry', {})) if kind == 'value' else {}
        )
    # An unusual registry is reported as missing.
    except Exception:
        registry = {}
    add(
        'spell_dispatcher returns a functools.singledispatch function',
        kind == 'value'
        and callable(getattr(dispatch, 'register', None))
        and bool(registry),
        'a singledispatch function',
        repr(dispatch),
    )
    for label, sample, shown in (
        ('an int', 42, '42'),
        ('a str', 'fireball', 'fireball'),
        ('a list', ['a', 'b', 'c'], '3'),
    ):
        kind_, value, _ = (
            attempt(lambda s=sample: dispatch(s))
            if kind == 'value'
            else ('raised', 'no dispatcher', '')
        )
        add(
            f'spell_dispatcher handles {label} ({type(sample).__name__}'
            f' registered, result names {shown})',
            type(sample) in registry
            and kind_ == 'value'
            and isinstance(value, str)
            and shown in value,
            f'a str naming {shown}',
            repr(value),
        )
    kind_, value, _ = attempt(lambda: dispatch(3.5)) if kind == 'value' \
        else ('raised', 'no dispatcher', '')
    add('spell_dispatcher handles an unknown type (3.5) without raising',
        kind_ == 'value' and isinstance(value, str), 'a str', repr(value))


# -- ex4
# ---------------------------------------------------------------------------------
INSUFFICIENT = 'Insufficient power for this spell'


def ex4(m: Any) -> None:
    """Check exercise 4: the decorators."""
    if missing(m, ('spell_timer', 'power_validator', 'retry_spell')):
        return

    def fireball() -> Any:
        """Return a spell's message."""
        return 'Fireball cast!'
    kind, timed, _ = attempt(lambda: m.spell_timer(fireball))
    add('spell_timer keeps the function name (functools.wraps)',
        kind == 'value' and getattr(timed, '__name__', '') == 'fireball',
        'fireball', getattr(timed, '__name__', timed))
    kind, value, printed = (
        attempt(timed) if kind == 'value' else ('raised', timed, '')
    )
    lines = printed.splitlines()
    casting = next(
        (i for i, line in enumerate(lines) if 'Casting fireball...' in line),
        None,
    )
    done = next(
        (
            i
            for i, line in enumerate(lines)
            if re.search(r'Spell completed in \d+\.\d{3} seconds', line)
        ),
        None,
    )
    add(
        'spell_timer prints "Casting fireball..." then "Spell completed in'
        ' X.XXX seconds"',
        casting is not None and done is not None and casting < done,
        'both lines, in that order',
        repr(printed[-200:]),
    )
    add(
        'spell_timer returns the spell result',
        kind == 'value' and value == 'Fireball cast!',
        repr('Fireball cast!'),
        repr(value),
    )

    def blast(spell_name: Any, power: Any) -> Any:
        """Return the spell name and power as text."""
        return f'{spell_name}:{power}'
    kind, guarded, _ = attempt(lambda: m.power_validator(10)(blast))
    for power, expected in (
        (10, 'Bolt:10'),
        (25, 'Bolt:25'),
        (9, INSUFFICIENT),
    ):
        equals(f'power_validator(10) with power {power}',
               lambda p=power: guarded('Bolt', p), expected)
    add(
        'power_validator keeps the function name',
        getattr(guarded, '__name__', '') == 'blast',
        'blast',
        getattr(guarded, '__name__', ''),
    )

    attempts = []

    def unstable() -> None:
        """Count an attempt and fail."""
        attempts.append(1)
        raise RuntimeError('the spell collapses')
    kind, value, printed = attempt(lambda: m.retry_spell(3)(unstable)())
    add('retry_spell(3) gives up with "Spell casting failed after 3 attempts"',
        kind == 'value' and value == 'Spell casting failed after 3 attempts',
        repr('Spell casting failed after 3 attempts'), repr(value))
    add(
        'retry_spell(3) calls a failing spell 3 times',
        len(attempts) == 3,
        3,
        len(attempts),
    )
    del attempts[:]
    kind_, again, _ = attempt(lambda: m.retry_spell(3)(unstable))
    if kind_ == 'value':
        attempt(again)
        attempt(again)
    add(
        'retry_spell(3) gives each call of the same spell its own 3 attempts',
        kind_ == 'value' and len(attempts) == 6,
        '3 attempts per call, 6 in all',
        len(attempts),
    )
    expected_lines = [
        f'Spell failed, retrying... (attempt {n}/3)' for n in (1, 2)
    ]
    retry_lines = [
        line.strip() for line in printed.splitlines() if 'retrying' in line
    ]
    add(
        'retry_spell(3) prints "Spell failed, retrying... (attempt n/3)" for n'
        ' = 1, 2',
        retry_lines in (
            expected_lines,
            expected_lines + ['Spell failed, retrying... (attempt 3/3)'],
        ),
        ' / '.join(expected_lines),
        repr(retry_lines),
    )
    flaky = []

    def once() -> Any:
        """Fail on the first attempt, then succeed."""
        flaky.append(1)
        if len(flaky) == 1:
            raise ValueError('first try fails')
        return 'Bolt lands'
    equals('retry_spell returns the result once an attempt succeeds',
           lambda: m.retry_spell(3)(once)(), 'Bolt lands')
    add(
        'retry_spell stops after the successful attempt',
        len(flaky) == 2,
        2,
        len(flaky),
    )
    steady = []

    def calm() -> Any:
        """Count an attempt and succeed."""
        steady.append(1)
        return 'Calm'
    kind, value, printed = attempt(lambda: m.retry_spell(3)(calm)())
    add(
        'retry_spell calls a working spell once and prints no retry',
        kind == 'value'
        and value == 'Calm'
        and len(steady) == 1
        and 'retrying' not in printed,
        "'Calm', one call",
        f'{value!r}, {len(steady)} calls, printed {printed!r}',
    )

    guild: Any = getattr(m, 'MageGuild', None)
    if not isinstance(guild, type):
        add('class MageGuild is defined', False, 'a class', 'missing')
        return
    add(
        'validate_mage_name is a staticmethod',
        isinstance(
            inspect.getattr_static(guild, 'validate_mage_name', None),
            staticmethod,
        ),
        'staticmethod',
        type(
            inspect.getattr_static(guild, 'validate_mage_name', None)
        ).__name__,
    )
    for name, valid in (
        ('Merlin', True),
        ('Mage Lord', True),
        ('Al', False),
        ('R2D2', False),
        ('', False),
    ):
        equals(f'MageGuild.validate_mage_name({name!r})',
               lambda n=name: getattr(guild, 'validate_mage_name')(n),
               valid)
    for power, expected in ((15, 'Successfully cast Lightning with 15 power'),
                            (10, 'Successfully cast Lightning with 10 power'),
                            (9, INSUFFICIENT), (5, INSUFFICIENT)):
        equals(f'MageGuild().cast_spell("Lightning", {power})',
               lambda p=power: guild().cast_spell('Lightning', p), expected)


def main() -> None:
    """Import the student's module, probe it and write the results."""
    spec = importlib.util.spec_from_file_location(Path(PATH).stem, PATH)
    # A .py path always has a spec with a source loader.
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            spec.loader.exec_module(module)
    except SystemExit:
        pass  # exit() after an unguarded main(): what it defined is graded
    except BaseException as error:  # reported, never raised
        add(f'{Path(PATH).name} imports', False, 'an importable module',
            f'{type(error).__name__}: {error}')
        Path(OUT).write_text(json.dumps(results), encoding='utf-8')
        return
    (ex0, ex1, ex2, ex3, ex4)[INDEX](module)
    Path(OUT).write_text(json.dumps(results), encoding='utf-8')


main()
