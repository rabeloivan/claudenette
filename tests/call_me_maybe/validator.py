"""Check a function_calls.json against the subject's schema and Claudenette's
answers.

Validity (V.4.2) is all-or-nothing: valid JSON, one object per prompt in order,
exactly the keys prompt/name/parameters, a defined function, exactly its
parameters with the declared JSON types. Correctness (V.5, 90%) compares each
call with an expected answer: the function name, then every argument. An
expected argument is either a value (numbers compared as floats, strings
exactly) or a Check callable, used where several answers are right (a regex is
judged by what re.sub produces, not by its spelling).
"""
from dataclasses import dataclass
import json
import math
import re
from typing import Any, Callable, Dict, List, Tuple, Union

KEYS = ('prompt', 'name', 'parameters')
Check = Callable[[Dict[str, Any]], bool]


@dataclass(frozen=True)
class Expected:
    """An expected call: the function name and its parameters or their
    check.
    """

    name: str
    parameters: Union[Dict[str, Any], Check]


def type_ok(declared: str, value: Any) -> bool:
    """Whether a value has a declared JSON type."""
    if declared == 'number':
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        )
    if declared == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if declared == 'string':
        return isinstance(value, str)
    if declared == 'boolean':
        return isinstance(value, bool)
    if declared == 'array':
        return isinstance(value, list)
    if declared == 'object':
        return isinstance(value, dict)
    if declared == 'null':
        return value is None
    return True  # a type the subject never lists: not judged


def validity_problems(text: str, prompts: List[str],
                      functions: List[Dict[str, Any]]) -> List[str]:
    """Return what makes an output file invalid for these prompts and
    functions.
    """
    try:
        data = json.loads(text)
    except ValueError as exc:
        return [f'the output is not valid JSON: {exc}']
    if not isinstance(data, list):
        return [f'the output is a JSON {type(data).__name__}, not an array']
    problems = []
    if len(data) != len(prompts):
        problems.append(f'{len(data)} objects for {len(prompts)} prompts')
    defined = {f['name']: f.get('parameters', {}) for f in functions}
    for index, item in enumerate(data):
        where = f'object {index + 1}'
        if not isinstance(item, dict):
            problems.append(f'{where} is not an object')
            continue
        if tuple(sorted(item)) != tuple(sorted(KEYS)):
            problems.append(
                f'{where} has keys {sorted(item)}; exactly {list(KEYS)} are '
                'allowed'
            )
        if index < len(prompts) and item.get('prompt') != prompts[index]:
            problems.append(
                f'{where}: prompt {item.get("prompt")!r} is not input prompt '
                f'{index + 1} {prompts[index]!r}'
            )
        name = item.get('name')
        if name not in defined:
            problems.append(f'{where}: {name!r} is not a defined function')
            continue
        parameters = item.get('parameters')
        if not isinstance(parameters, dict):
            problems.append(f'{where}: parameters is not an object')
            continue
        wanted = defined[name]
        if set(parameters) != set(wanted):
            problems.append(
                f'{where}: {name} takes {sorted(wanted)}, got'
                f' {sorted(parameters)}'
            )
        for key, spec in wanted.items():
            if key in parameters and not type_ok(
                spec.get('type', ''), parameters[key]
            ):
                problems.append(
                    f'{where}: {name}.{key} must be a JSON {spec.get("type")},'
                    f' got {parameters[key]!r}'
                )
        if len(problems) > 12:
            break
    return problems


def _same(expected: Any, got: Any) -> bool:
    """Whether two values are equal, booleans compared by identity."""
    if isinstance(expected, bool) or isinstance(got, bool):
        return expected is got
    if isinstance(expected, (int, float)) and isinstance(got, (int, float)):
        return math.isclose(
            float(expected), float(got), rel_tol=1e-9, abs_tol=1e-9
        )
    return bool(expected == got)


def correct(item: Dict[str, Any], expected: Expected) -> Tuple[bool, str]:
    """Whether an output item is the expected call; return why not."""
    if item.get('name') != expected.name:
        return False, f'{item.get("name")!r} instead of {expected.name}'
    parameters = item.get('parameters')
    if not isinstance(parameters, dict):
        return False, 'no parameters object'
    if callable(expected.parameters):
        try:
            ok = bool(expected.parameters(parameters))
        except (re.error, TypeError, KeyError, ValueError):
            ok = False
        return ok, (
            ''
            if ok
            else f'arguments {json.dumps(parameters)} give the wrong result'
        )
    for key, value in expected.parameters.items():
        if not _same(value, parameters.get(key)):
            return False, f'{key}={parameters.get(key)!r} instead of {value!r}'
    return True, ''


def accuracy(
    text: str, cases: List[Tuple[str, Expected]]
) -> Tuple[int, List[str]]:
    """(number of correct calls, one message per wrong call); text must be
    valid."""
    data = json.loads(text)
    right, wrong = 0, []
    for (prompt, expected), item in zip(cases, data):
        ok, why = correct(item, expected)
        if ok:
            right += 1
        else:
            wrong.append(f'{prompt!r}: {why}')
    return right, wrong


def substitutes(source: str, result: str) -> Check:
    """Correct when re.sub(regex, replacement, source_string) gives result."""
    def check(parameters: Dict[str, Any]) -> bool:
        """Whether the parameters substitute the expected strings."""
        return bool(
            parameters.get('source_string') == source
            and re.sub(
                parameters['regex'],
                parameters['replacement'],
                parameters['source_string'],
            )
            == result
        )
    return check
