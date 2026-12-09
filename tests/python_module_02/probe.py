"""Private child-process driver: run a submission as __main__, then probe its
functions.

A trace hook records, per invocation of the submission's functions, the
arguments, the exceptions raised and the lines executed, so that what the
subject fixes about the program's own run (inputs tested, error stopping the
test, cleanup) is checked without imposing messages or helper names.
"""
import ast
import contextlib
import inspect
import io
from pathlib import Path
import sys
from typing import Any, Callable

# Claudenette's shared result type; the probe directory stays sys.path[0].
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
del sys.path[0]

LIMIT = 50000


class Tracer:
    """Trace the calls of the student's source: arguments, lines and
    exceptions.
    """

    def __init__(self, source: str) -> None:
        """Trace calls made in source."""
        self.source = source
        # dicts: name, args, parent, raised, lines, escaped
        self.invocations: list[dict[str, Any]] = []
        self._frames: dict[int, int] = {}

    def __call__(self, frame: Any, event: str, arg: Any) -> Any:
        """Record a call made in the student's source and trace its lines."""
        if event != 'call' or frame.f_code.co_filename != self.source:
            return None
        if len(self.invocations) > LIMIT:
            return None
        code = frame.f_code
        names = code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]
        parent = self._frames.get(id(frame.f_back)) if frame.f_back else None
        record = {
            'name': code.co_name,
            'args': [frame.f_locals.get(n) for n in names],
            'parent': parent,
            'raised': [],
            'lines': [],
            'escaped': None,
            'index': len(self.invocations),
        }
        self.invocations.append(record)
        self._frames[id(frame)] = record['index']

        def local(frame: Any, event: str, arg: Any) -> Any:
            """Record the lines a call runs and the exceptions it raises."""
            if event == 'line':
                record['lines'].append(frame.f_lineno)
            elif event == 'exception':
                record['raised'].append(
                    (arg[0], frame.f_lineno, len(record['lines']))
                )
            elif event == 'return':
                # A return after an exception event with no line in between
                # lets it escape.
                last = record['raised'][-1] if record['raised'] else None
                record['escaped'] = (
                    last[0]
                    if last and last[2] == len(record['lines'])
                    else None
                )
                self._frames.pop(id(frame), None)
            return local
        return local

    def calls(self, name: str) -> list[dict[str, Any]]:
        """Return the recorded calls of a function."""
        return [r for r in self.invocations if r['name'] == name]


def quiet(function: Callable[..., Any], *args: Any) -> tuple[Any, str]:
    """Call function with stdout captured; return its value and output."""
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        value = function(*args)
    return value, stream.getvalue()


def outcome(function: Callable[..., Any],
            *args: Any) -> tuple[str, Any, str]:
    """('return', value, output) or ('raise', exception, output)."""
    stream = io.StringIO()
    try:
        with contextlib.redirect_stdout(stream):
            value = function(*args)
    except Exception as exc:
        return 'raise', exc, stream.getvalue()
    return 'return', value, stream.getvalue()


def describe(result: tuple[str, Any, str]) -> str:
    """Describe a call's outcome: what it returned or raised."""
    kind, value, _ = result
    if kind == 'raise':
        return f'raised {type(value).__name__}: {value}'
    return f'returned {value!r}'


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, exercise: int, source: str,
                 namespace: dict[str, Any], tracer: Tracer) -> None:
        """Start the probes of one exercise on the student's namespace."""
        self.exercise = exercise
        self.source = source
        self.ns = namespace
        self.trace = tracer
        self.results: list[ProbeResult] = []

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def function(self, name: str) -> Any:
        """Return a function the program defines, or None."""
        value = self.ns.get(name)
        if inspect.isfunction(value) and value.__module__ == '__main__':
            return value
        self.add(
            f'{name}() is defined', False, f'a {name} function', 'missing'
        )
        return None

    def cls(self, name: str) -> Any:
        """Return a class the program defines, or None."""
        value = self.ns.get(name)
        if inspect.isclass(value) and value.__module__ == '__main__':
            return value
        return None

    # -- ex0/ex1 --------------------------------------------------------------
    def temperatures(self) -> None:
        """Check exercises 0 and 1: input_temperature on valid and
        invalid input.
        """
        convert = self.function('input_temperature')
        tester = self.function('test_temperature')
        if convert is None:
            return
        valid = [('25', 25)] + (
            [('0', 0), ('40', 40)] if self.exercise == 1 else []
        )
        for text, value in valid:
            result = outcome(convert, text)
            self.add(
                f'input_temperature({text!r}) returns {value}',
                result[0] == 'return'
                and type(result[1]) is int
                and result[1] == value,
                f'the integer {value}',
                describe(result),
            )
        invalid = ['abc'] + (
            ['41', '-1', '100', '-50'] if self.exercise == 1 else []
        )
        for text in invalid:
            result = outcome(convert, text)
            reason = 'not a number' if text == 'abc' else 'outside 0 to 40°C'
            self.add(f'input_temperature({text!r}) raises an error ({reason})',
                     result[0] == 'raise', 'an exception', describe(result))
        if tester is None:
            return
        self.add(
            'the program runs test_temperature()',
            self.trace.calls('test_temperature'),
            'test_temperature() called',
            'never called',
        )
        tested = {
            r['args'][0]
            for r in self.trace.calls('input_temperature')
            if r['args']
        }
        wanted = ['25', 'abc'] + (['100', '-50'] if self.exercise == 1 else [])
        missing = [w for w in wanted if w not in tested]
        self.add(
            'test_temperature() tries ' + ', '.join(map(repr, wanted)),
            not missing,
            'input_temperature() called with each subject input',
            'never tried ' + ', '.join(map(repr, missing)),
        )
        result = outcome(tester)
        self.add('test_temperature() handles the errors and completes',
                 result[0] == 'return' and result[2].strip(),
                 'no exception escapes, output printed', describe(result)
                 if result[0] == 'raise' else 'no output')

    # -- ex2 ------------------------------------------------------------------
    def operations(self) -> None:
        """Check exercise 2: garden_operations raises each error type
        it handles.
        """
        operate = self.function('garden_operations')
        tester = self.function('test_error_types')
        if operate is not None:
            expected = (
                ValueError,
                ZeroDivisionError,
                FileNotFoundError,
                TypeError,
            )
            for number, error in enumerate(expected):
                result = outcome(operate, number)
                self.add(
                    f'garden_operations({number}) raises {error.__name__}',
                    result[0] == 'raise' and isinstance(result[1], error),
                    error.__name__,
                    describe(result),
                )
            for number in (4, 5, -1, 100):
                result = outcome(operate, number)
                self.add(
                    f'garden_operations({number}) simply returns',
                    result[0] == 'return',
                    'no exception',
                    describe(result),
                )
        if tester is None:
            return
        self.add(
            'the program runs test_error_types()',
            self.trace.calls('test_error_types'),
            'test_error_types() called',
            'never called',
        )
        shown = {
            r['args'][0]
            for r in self.trace.calls('garden_operations')
            if r['args']
        }
        missing = [n for n in range(4) if n not in shown]
        self.add(
            'test_error_types() shows each error type happening',
            not missing,
            'garden_operations() called with 0, 1, 2 and 3',
            'never called with ' + ', '.join(map(str, missing)),
        )
        result = outcome(tester)
        self.add('test_error_types() catches every error and completes',
                 result[0] == 'return' and result[2].strip(),
                 'no exception escapes, output printed', describe(result)
                 if result[0] == 'raise' else 'no output')

    # -- ex3 ------------------------------------------------------------------
    def custom(self) -> None:
        """Check exercise 3: the custom error classes and their hierarchy."""
        garden, plant, water = (
            self.cls(n) for n in ('GardenError', 'PlantError', 'WaterError')
        )
        parents = (
            ('GardenError', garden, Exception),
            ('PlantError', plant, garden),
            ('WaterError', water, garden),
        )
        ok = True
        for name, kind, parent in parents:
            good = (
                kind is not None
                and parent is not None
                and issubclass(kind, parent)
            )
            ok = ok and good
            self.add(
                f'{name} inherits from'
                f' {"Exception" if parent is Exception else "GardenError"}',
                good,
                f'class {name}('
                f'{"Exception" if parent is Exception else "GardenError"})',
                'missing' if kind is None else 'wrong parent',
            )
        if not ok:
            return
        defaults = {}
        for name, kind, _ in parents:
            result = outcome(kind)
            message = str(result[1]) if result[0] == 'return' else ''
            defaults[name] = message
            self.add(f'{name}() has a default message', message.strip(),
                     'a non-empty message when none is given', describe(result)
                     if result[0] == 'raise' else repr(message))
            result = outcome(kind, 'probe message')
            given = str(result[1]) if result[0] == 'return' else ''
            self.add(
                f'{name}(message) keeps the given message',
                'probe message' in given,
                "'probe message'",
                repr(given) if result[0] == 'return' else describe(result),
            )
        self.add(
            'each error type has its own default message',
            len(set(defaults.values())) == 3,
            'three different defaults',
            repr(defaults),
        )
        raised = {
            r[0] for record in self.trace.invocations for r in record['raised']
        }
        for name, kind in (('PlantError', plant), ('WaterError', water)):
            self.add(
                f'the program raises {name}',
                any(issubclass(t, kind) for t in raised),
                f'a {name} raised during the run',
                'never raised',
            )

    # -- ex4 ------------------------------------------------------------------
    def watering(self) -> None:
        """Check exercise 4: watering that cleans up in a finally block."""
        plant_error = self.cls('PlantError')
        self.add(
            'PlantError is defined as an exception',
            plant_error is not None and issubclass(plant_error, Exception),
            'class PlantError(...Exception)',
            'missing',
        )
        water = self.function('water_plant')
        tester = self.function('test_watering_system')
        if water is None or plant_error is None:
            return
        for name in ('Tomato', 'Carrots'):
            result = outcome(water, name)
            self.add(
                f'water_plant({name!r}) succeeds and prints',
                result[0] == 'return' and result[2].strip(),
                'a success message',
                describe(result) if result[0] == 'raise' else 'no output',
            )
        for name in ('lettuce', 'TOMATO', 'tomato plant'):
            result = outcome(water, name)
            self.add(
                f'water_plant({name!r}) raises PlantError (not capitalized)',
                result[0] == 'raise' and isinstance(result[1], plant_error),
                'PlantError',
                describe(result),
            )
        if tester is None:
            return
        tests = self.trace.calls('test_watering_system')
        waters = self.trace.calls('water_plant')

        def watered(test: dict[str, Any]) -> list[dict[str, Any]]:
            """Return the waterings made under a test call."""
            return [w for w in waters if w['parent'] == test['index']
                    or self.descends(w, test['index'])]
        several = [
            t
            for t in tests
            if len([w for w in watered(t) if not w['escaped']]) >= 2
        ]
        self.add(
            'the program waters several plants in one test',
            several,
            'a test_watering_system() run watering 2+ plants successfully',
            'not found',
        )
        failing = [
            t
            for t in tests
            if any(
                w['escaped'] and issubclass(w['escaped'], plant_error)
                for w in watered(t)
            )
        ]
        self.add(
            'the program tests an invalid plant name',
            failing,
            'a test_watering_system() run where water_plant() raises'
            ' PlantError',
            'not found',
        )
        if not failing:
            return
        test = failing[0]
        calls = watered(test)
        first = next(i for i, w in enumerate(calls) if w['escaped'])
        self.add(
            'the test stops at the invalid plant',
            first == len(calls) - 1,
            'no plant watered after the error',
            f'{len(calls) - first - 1} more water_plant() call(s)',
        )
        self.add(
            'the error does not escape test_watering_system()',
            test['escaped'] is None,
            'handled inside the test, back to main',
            f'{test["escaped"]} escaped',
        )
        final = self.finally_lines()
        # Lines executed in that run after the error reached it.
        reached = next(
            (r[2] for r in test['raised'] if issubclass(r[0], plant_error)),
            len(test['lines']),
        )
        self.add(
            'the finally block runs after the error',
            final & set(test['lines'][reached:]),
            'cleanup lines executed after the error',
            'no finally line ran after it',
        )

    def descends(self, record: dict[str, Any], ancestor: int) -> bool:
        """Whether a recorded call descends from the call at index ancestor."""
        parent = record['parent']
        while parent is not None:
            if parent == ancestor:
                return True
            parent = self.trace.invocations[parent]['parent']
        return False

    def finally_lines(self) -> set[int]:
        """Return the line numbers inside finally blocks of the source."""
        tree = ast.parse(Path(self.source).read_text(encoding='utf-8'))
        lines: set[int] = set()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.FunctionDef)
                and node.name == 'test_watering_system'
            ):
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Try):
                        for statement in inner.finalbody:
                            lines.update(
                                range(
                                    statement.lineno,
                                    (statement.end_lineno or statement.lineno)
                                    + 1,
                                )
                            )
        return lines

    def run(self) -> list[ProbeResult]:
        """Run the probes of the exercise and return their results."""
        {0: self.temperatures, 1: self.temperatures, 2: self.operations,
         3: self.custom, 4: self.watering}[self.exercise]()
        return self.results


def execute(source: str, name: str) -> dict[str, Any]:
    """Run the program like runpy, but keep its namespace when it raises.

    The crash itself is graded by the plain run; the probe still inspects
    whatever the program defined before it failed.
    """
    namespace = {
        '__name__': name,
        '__file__': source,
        '__builtins__': __builtins__,
    }
    code = compile(Path(source).read_bytes(), source, 'exec')
    try:
        exec(code, namespace)
    except BaseException:
        pass
    return namespace


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    source, exercise, metadata = sys.argv[1:]
    tracer = Tracer(source)
    program = io.StringIO()
    sys.settrace(tracer)
    try:
        with contextlib.redirect_stdout(program):
            namespace = execute(source, '__main__')
    finally:
        sys.settrace(None)
    results = Checks(int(exercise), source, namespace, tracer).run()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
