"""Model probe for Cosmic Data, run as `python3 -S inner.py <file> <index>
<out.json>` with only Pydantic on PYTHONPATH. It imports the student's file
(its import-time output is discarded), builds each model from the subject's own
example data and changes one value at a time. Accepted means the model was
built; rejected means pydantic.ValidationError, and any other exception is a
failure that is named. Standalone on purpose: Claudenette's own packages are
not importable here."""
import _sitebuiltins
import builtins
import contextlib
import datetime
import importlib.util
import io
import json
from pathlib import Path
import sys
from typing import Any

import pydantic

# python3 -S skips site, which defines exit() and quit().
builtins.exit = _sitebuiltins.Quitter('exit', 'Ctrl-D (i.e. EOF)')
builtins.quit = _sitebuiltins.Quitter('quit', 'Ctrl-D (i.e. EOF)')

PATH, INDEX, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
results = []


def add(description: str, ok: Any, expected: Any, actual: Any = '') -> None:
    """Record one probe result."""
    results.append(
        {
            'description': description,
            'ok': bool(ok),
            'expected': expected,
            'actual': '' if ok else str(actual),
        }
    )


def attempt(model: Any, data: Any) -> Any:
    """Build a model from data; return what happened and the instance or
    error.
    """
    try:
        return 'built', model(**data)
    except pydantic.ValidationError as error:
        return 'invalid', error
    # Any other exception is the finding.
    except Exception as error:
        return 'error', f'raised {type(error).__name__}: {error}'


def outcome(kind: Any, value: Any) -> Any:
    """Describe the outcome of building a model."""
    if kind == 'built':
        return 'the model accepted it'
    if kind == 'invalid':
        return 'ValidationError: ' + ' '.join(str(value).split())[:300]
    return value


def accepted(description: str, model: Any, data: Any) -> Any:
    """Check that the model accepts data."""
    kind, value = attempt(model, data)
    add(
        description + ' accepted',
        kind == 'built',
        'the model accepts it',
        outcome(kind, value),
    )
    return value if kind == 'built' else None


def rejected(description: str, model: Any, data: Any) -> None:
    """Check that the model refuses data."""
    kind, value = attempt(model, data)
    add(
        description + ' rejected',
        kind == 'invalid',
        'a pydantic ValidationError',
        outcome(kind, value),
    )


def text(length: Any, prefix: str = '') -> Any:
    """Return a string of exactly length characters, starting with prefix."""
    return (
        (prefix + 'X' * length)[:length]
        if length >= len(prefix)
        else prefix[:length]
    )


def strings(
    model: Any, base: Any, field: Any, low: Any, high: Any, prefix: str = ''
) -> None:
    """Check a string field's length bounds."""
    for length, good in (
        (low, True),
        (high, True),
        (low - 1, False),
        (high + 1, False),
    ):
        if length < 0:
            continue
        data = {**base, field: text(length, prefix)}
        unit = 'character' if length == 1 else 'characters'
        (accepted if good else rejected)(
            f'{field} of {length} {unit}', model, data
        )


def numbers(
    model: Any, base: Any, field: Any, low: Any, high: Any, step: Any
) -> None:
    """Check a number field's bounds."""
    for value, good in (
        (low, True),
        (high, True),
        (low - step, False),
        (high + step, False),
    ):
        value = round(value, 1) if isinstance(step, float) else value
        (accepted if good else rejected)(
            f'{field} {value}', model, {**base, field: value}
        )
    if isinstance(step, int):  # "Integer" fields: a fraction is not an integer
        value = base[field] + 0.5
        rejected(f'{field} {value}', model, {**base, field: value})


def required(model: Any, base: Any, fields: Any) -> None:
    """Check that every field without a stated default is required."""
    # The subject gives a default only where it states one; every other field
    # must be supplied.
    for field in fields:
        rejected(
            f'missing {field}',
            model,
            {k: v for k, v in base.items() if k != field},
        )


def defaults(model: Any, base: Any, expected: Any) -> None:
    """Check the defaults the subject states."""
    kind, value = attempt(model, base)
    for field, default in expected.items():
        got = (
            getattr(value, field, '<missing>')
            if kind == 'built'
            else outcome(kind, value)
        )
        good = (
            got is default
            if isinstance(default, bool) or default is None
            else got == default
        )
        add(
            f'{field} defaults to {default!r}',
            kind == 'built' and good,
            repr(default),
            repr(got),
        )


def is_datetime(model: Any, base: Any, field: Any) -> None:
    """Check that a field holds a datetime."""
    kind, value = attempt(model, base)
    got = getattr(value, field, None) if kind == 'built' else None
    add(f'an ISO string for {field} becomes a datetime',
        isinstance(got, datetime.datetime), 'a datetime instance',
        repr(got) if kind == 'built' else outcome(kind, value))


def enum_values(cls: Any, name: str, values: Any) -> None:
    """Check that an enum has exactly the subject's values."""
    try:
        got: Any = {member.value for member in cls}
        ok = (
            isinstance(cls, type)
            and issubclass(cls, __import__('enum').Enum)
            and got == values
        )
    except TypeError:
        got, ok = repr(cls), False
    add(
        f'{name} has the values {", ".join(sorted(values))}',
        ok,
        sorted(values),
        sorted(got, key=repr) if isinstance(got, set) else got,
    )


def is_model(cls: Any, name: str) -> Any:
    """Check that a class is a pydantic model; return whether it is."""
    ok = isinstance(cls, type) and issubclass(cls, pydantic.BaseModel)
    add(
        f'{name} is a pydantic BaseModel',
        ok,
        'a BaseModel subclass',
        repr(cls),
    )
    return ok


STATION = {
    'station_id': 'ISS001',
    'name': 'International Space Station',
    'crew_size': 6,
    'power_level': 85.5,
    'oxygen_level': 92.3,
    'last_maintenance': '2024-01-15T10:30:00',
}
CONTACT = {
    'contact_id': 'AC_2024_001',
    'timestamp': '2024-01-15T10:30:00',
    'location': 'Area 51, Nevada',
    'contact_type': 'radio',
    'signal_strength': 8.5,
    'duration_minutes': 45,
    'witness_count': 5,
    'message_received': 'Greetings from Zeta Reticuli',
}


def person(
    member_id: Any,
    name: str,
    rank: Any,
    age: Any,
    specialization: Any,
    years: Any,
    **extra: Any,
) -> Any:
    """Return the data of a crew member."""
    return {
        'member_id': member_id,
        'name': name,
        'rank': rank,
        'age': age,
        'specialization': specialization,
        'years_experience': years,
        **extra,
    }


CREW = [
    person('CM001', 'Sarah Connor', 'commander', 45, 'Mission Command', 20),
    person('CM002', 'John Smith', 'lieutenant', 38, 'Navigation', 12),
    person('CM003', 'Alice Johnson', 'officer', 29, 'Engineering', 3),
]
MISSION = {
    'mission_id': 'M2024_MARS',
    'mission_name': 'Mars Colony Establishment',
    'destination': 'Mars',
    'launch_date': '2024-03-01T00:00:00',
    'duration_days': 900,
    'crew': CREW,
    'budget_millions': 2500.0,
}


def ex0(module: Any) -> None:
    """Check exercise 0: the SpaceStation model."""
    model = getattr(module, 'SpaceStation', None)
    if not is_model(model, 'SpaceStation'):
        return
    accepted("the subject's example station", model, STATION)
    strings(model, STATION, 'station_id', 3, 10)
    strings(model, STATION, 'name', 1, 50)
    numbers(model, STATION, 'crew_size', 1, 20, 1)
    numbers(model, STATION, 'power_level', 0.0, 100.0, 0.1)
    numbers(model, STATION, 'oxygen_level', 0.0, 100.0, 0.1)
    accepted('notes of 200 characters', model, {**STATION, 'notes': 'n' * 200})
    rejected('notes of 201 characters', model, {**STATION, 'notes': 'n' * 201})
    defaults(model, STATION, {'is_operational': True, 'notes': None})
    required(model, STATION, list(STATION))
    is_datetime(model, STATION, 'last_maintenance')
    rejected("crew_size 'six'", model, {**STATION, 'crew_size': 'six'})


def ex1(module: Any) -> None:
    """Check exercise 1: ContactType and the AlienContact rules."""
    kinds = getattr(module, 'ContactType', None)
    model = getattr(module, 'AlienContact', None)
    enum_values(
        kinds, 'ContactType', {'radio', 'visual', 'physical', 'telepathic'}
    )
    if not is_model(model, 'AlienContact'):
        return
    accepted("the subject's example contact", model, CONTACT)
    strings(model, CONTACT, 'contact_id', 5, 15, 'AC')
    strings(model, CONTACT, 'location', 3, 100)
    numbers(model, CONTACT, 'signal_strength', 0.0, 10.0, 0.1)
    numbers(model, CONTACT, 'duration_minutes', 1, 1440, 1)
    numbers(model, CONTACT, 'witness_count', 1, 100, 1)
    accepted('message_received of 500 characters', model,
             {**CONTACT, 'message_received': 'm' * 500})
    rejected('message_received of 501 characters', model,
             {**CONTACT, 'message_received': 'm' * 501})
    quiet = {k: v for k, v in CONTACT.items() if k != 'message_received'}
    quiet['signal_strength'] = 5.0
    defaults(model, quiet, {'is_verified': False, 'message_received': None})
    required(model, quiet, list(quiet))
    is_datetime(model, CONTACT, 'timestamp')
    rejected(
        "contact_type 'psychic'", model, {**CONTACT, 'contact_type': 'psychic'}
    )
    rejected("contact_id 'XC_2024_001' (must start with AC)", model,
             {**CONTACT, 'contact_id': 'XC_2024_001'})
    rejected('physical contact not verified', model,
             {**CONTACT, 'contact_type': 'physical', 'is_verified': False})
    accepted('physical contact verified', model,
             {**CONTACT, 'contact_type': 'physical', 'is_verified': True})
    telepathic = {**CONTACT, 'contact_type': 'telepathic', 'is_verified': True}
    rejected(
        'telepathic contact with 2 witnesses',
        model,
        {**telepathic, 'witness_count': 2},
    )
    accepted(
        'telepathic contact with 3 witnesses',
        model,
        {**telepathic, 'witness_count': 3},
    )
    accepted(
        'signal 7.0 without a message',
        model,
        {**quiet, 'signal_strength': 7.0},
    )
    rejected(
        'signal 7.1 without a message',
        model,
        {**quiet, 'signal_strength': 7.1},
    )
    accepted(
        'signal 7.1 with a message', model, {**CONTACT, 'signal_strength': 7.1}
    )


def ex2(module: Any) -> None:
    """Check exercise 2: Rank, CrewMember and the mission rules."""
    ranks = getattr(module, 'Rank', None)
    member: Any = getattr(module, 'CrewMember', None)
    mission = getattr(module, 'SpaceMission', None)
    enum_values(
        ranks,
        'Rank',
        {'cadet', 'officer', 'lieutenant', 'captain', 'commander'},
    )
    if not (
        is_model(member, 'CrewMember') & is_model(mission, 'SpaceMission')
    ):
        return
    first = CREW[0]
    accepted("the subject's example crew member", member, first)
    strings(member, first, 'member_id', 3, 10)
    strings(member, first, 'name', 2, 50)
    strings(member, first, 'specialization', 3, 30)
    numbers(member, first, 'age', 18, 80, 1)
    numbers(member, first, 'years_experience', 0, 50, 1)
    defaults(member, first, {'is_active': True})
    required(member, first, list(first))
    rejected("rank 'admiral'", member, {**first, 'rank': 'admiral'})
    built = accepted("the subject's example mission", mission, MISSION)
    crew = getattr(built, 'crew', None) if built is not None else None
    add(
        'crew entries become CrewMember instances',
        isinstance(crew, list)
        and crew
        and all(isinstance(m, member) for m in crew),
        'a list of CrewMember',
        repr(crew)[:200],
    )
    strings(mission, MISSION, 'mission_id', 5, 15, 'M')
    strings(mission, MISSION, 'mission_name', 3, 100)
    strings(mission, MISSION, 'destination', 3, 50)
    numbers(mission, MISSION, 'duration_days', 1, 3650, 1)
    numbers(mission, MISSION, 'budget_millions', 1.0, 10000.0, 0.1)
    defaults(mission, MISSION, {'mission_status': 'planned'})
    required(mission, MISSION, list(MISSION))
    is_datetime(mission, MISSION, 'launch_date')
    leader = [
        person(
            f'CM{n:03}', 'Sarah Connor', 'commander', 45, 'Mission Command', 20
        )
        for n in range(13)
    ]
    rejected('a mission with no crew', mission, {**MISSION, 'crew': []})
    accepted(
        'a mission with 12 crew members',
        mission,
        {**MISSION, 'crew': leader[:12]},
    )
    rejected(
        'a mission with 13 crew members', mission, {**MISSION, 'crew': leader}
    )
    rejected("mission_id 'X2024_MARS' (must start with M)", mission,
             {**MISSION, 'mission_id': 'X2024_MARS'})
    rejected(
        'a crew without a commander or captain',
        mission,
        {**MISSION, 'crew': CREW[1:]},
    )
    for rank in ('captain', 'commander'):
        accepted(
            f'a crew whose only leader is a {rank}',
            mission,
            {
                **MISSION,
                'crew': [{**CREW[2], 'rank': rank, 'years_experience': 9}],
            },
        )
    rookie = person('CM009', 'Ana Lima', 'officer', 25, 'Botany', 0)

    def pair(years: Any, days: Any) -> Any:
        """Return a mission whose first crew member has years and days set."""
        return {**MISSION, 'duration_days': days,
                'crew': [{**first, 'years_experience': years}, rookie]}
    accepted(
        '366 days, exactly half experienced (5 years)', mission, pair(5, 366)
    )
    rejected(
        '366 days, half the crew with 4 years only', mission, pair(4, 366)
    )
    accepted('365 days, nobody experienced', mission, pair(0, 365))
    rejected('an inactive member', mission,
             {**MISSION, 'crew': [*CREW[:2], {**CREW[2], 'is_active': False}]})
    rejected('a nested crew member aged 17', mission,
             {**MISSION, 'crew': [*CREW[:2], {**CREW[2], 'age': 17}]})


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
        # exit() after an unguarded main(): the classes above it are defined.
        (ex0, ex1, ex2)[INDEX](module)
    except BaseException as error:  # reported, never raised
        add(f'{Path(PATH).name} imports', False, 'an importable module',
            f'{type(error).__name__}: {error}')
    else:
        (ex0, ex1, ex2)[INDEX](module)
    Path(OUT).write_text(json.dumps(results), encoding='utf-8')


main()
