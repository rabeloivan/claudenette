"""Runs a Cosmic Data file as __main__ (`python3 -S spy.py <file>
<record.json>`) and records, from the models the run builds through Pydantic,
the IDs of the valid ones and the messages of every ValidationError raised, so
the grader can tell that the output shows the program's own valid instance and
the error it caused itself."""
import builtins
import _sitebuiltins
import json
import os
import runpy
import sys
from typing import Any

import pydantic

# python3 -S skips site, which defines exit() and quit().
builtins.exit = _sitebuiltins.Quitter('exit', 'Ctrl-D (i.e. EOF)')
builtins.quit = _sitebuiltins.Quitter('quit', 'Ctrl-D (i.e. EOF)')
SCRIPT, RECORD = sys.argv[1], sys.argv[2]
IDS = ('station_id', 'contact_id', 'mission_id')
record: dict[str, list] = {'ids': [], 'messages': []}


def built(instance: Any) -> None:
    """Record the ids of a model the script built."""
    for field in IDS:
        value = instance.__dict__.get(field)
        if isinstance(value, str):
            record['ids'].append(value)


def failed(error: Any) -> None:
    """Record the messages of a validation error."""
    for detail in error.errors():
        message = str(detail.get('msg', ''))
        record['messages'] += [message, message.removeprefix('Value error, ')]


real_init = pydantic.BaseModel.__init__


def __init__(self: Any, /, **data: Any) -> None:
    """Build the model through pydantic and record what happened."""
    try:
        real_init(self, **data)
    except pydantic.ValidationError as error:
        failed(error)
        raise
    built(self)


pydantic.BaseModel.__init__ = __init__
for name in (
    'model_validate',
    'model_validate_json',
    'model_validate_strings',
):
    real = getattr(pydantic.BaseModel, name).__func__

    def validate(
        cls: Any, *args: Any, _real: Any = real, **kwargs: Any
    ) -> Any:
        """Validate through pydantic and record what happened."""
        try:
            instance = _real(cls, *args, **kwargs)
        except pydantic.ValidationError as error:
            failed(error)
            raise
        built(instance)
        return instance

    setattr(pydantic.BaseModel, name, classmethod(validate))
sys.argv = [SCRIPT]
sys.path[0] = os.path.dirname(os.path.abspath(SCRIPT))
try:
    runpy.run_path(SCRIPT, run_name='__main__')
finally:
    with open(RECORD, 'w', encoding='utf-8') as out:
        json.dump(record, out)
