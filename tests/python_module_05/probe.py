"""Private child-process driver: run a Code Nexus program, then drive its
classes.

Fresh instances come from Class() or, when the constructor needs arguments,
from the arguments the program itself passed. Processors are fed the subject's
own data; ranks, values, FIFO order, routing, statistics and exports are
checked through the public interface the subject fixes.
"""
import collections
import contextlib
import csv
import inspect
import io
import json
from pathlib import Path
import re
import signal
import sys
import traceback
from typing import Any, Callable, Iterable, Optional

# Claudenette's shared result type; the probe directory stays sys.path[0].
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
del sys.path[0]

RUN_SECONDS = 5
NOTICE = {'log_level': 'NOTICE', 'log_message': 'Connection to server'}
ERROR = {'log_level': 'ERROR', 'log_message': 'Unauthorized access!!'}
BATCH = [
    'Hello world',
    [3.14, -1, 2.71],
    [
        {
            'log_level': 'WARNING',
            'log_message': 'Telnet access! Use ssh instead',
        },
        {'log_level': 'INFO', 'log_message': 'User wil is connected'},
    ],
    42,
    ['Hi', 'five'],
]
SECOND = [
    21,
    ['I love AI', 'LLMs are wonderful', 'Stay healthy'],
    [
        {'log_level': 'ERROR', 'log_message': '500 server crash'},
        {
            'log_level': 'NOTICE',
            'log_message': 'Certificate expires in 10 days',
        },
    ],
    [32, 42, 64, 84, 128, 168],
    'World hello',
]


class Timeout(Exception):
    """A probe ran past its time limit."""


def _alarm(signum: int, frame: Any) -> None:
    """Stop a probe that ran past its time limit."""
    raise Timeout(f'no result within {RUN_SECONDS} seconds')


def call(function: Callable[..., Any],
         *args: Any) -> tuple[Any, str, Optional[str]]:
    """(value, output, error)."""
    stream = io.StringIO()
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_SECONDS)
    try:
        with contextlib.redirect_stdout(stream):
            return function(*args), stream.getvalue(), None
    except BaseException as exc:
        return None, stream.getvalue(), f'{type(exc).__name__}: {exc}'
    finally:
        signal.alarm(0)


class Recorder:
    """process_output() stand-in: an export plugin that keeps what it
    receives."""

    def __init__(self) -> None:
        """Start with nothing received."""
        self.received: list[list[Any]] = []

    def process_output(self, data: Iterable[Any]) -> None:
        """Record the data an export plugin receives."""
        self.received.append(list(data))


def shows_numbers(text: str, wanted: Iterable[int]) -> bool:
    """Every wanted number appears as a whole number in the text, as many times
    as wanted (wording is free; a digit inside another number does not
    count)."""
    found = collections.Counter(
        int(n) for n in re.findall(r'(?<![\d.])\d+(?![\d.])', text)
    )
    return not collections.Counter(wanted) - found


def execute(
    source: str,
) -> tuple[dict[str, Any], dict[str, list[Any]], Optional[str]]:
    """Run the program; return its namespace, constructor arguments and
    error.
    """
    namespace: dict[str, Any] = {'__name__': '__main__', '__file__': source}
    arguments: dict[str, list[Any]] = {}

    def tracer(frame: Any, event: str, arg: Any) -> Any:
        """Record the arguments of every __init__ in the student's source."""
        if event == 'call' and frame.f_code.co_filename == source \
                and frame.f_code.co_name == '__init__':
            code = frame.f_code
            receiver = frame.f_locals.get('self')
            if receiver is not None:
                names = code.co_varnames[1:code.co_argcount]
                arguments.setdefault(type(receiver).__name__,
                                     [frame.f_locals.get(n) for n in names])
        return None
    error = None
    stream = io.StringIO()
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_SECONDS)
    try:
        code = compile(Path(source).read_bytes(), source, 'exec')
        sys.settrace(tracer)
        with contextlib.redirect_stdout(stream):
            exec(code, namespace)
    except BaseException as exc:
        error = ''.join(
            traceback.format_exception_only(type(exc), exc)
        ).strip()
    finally:
        sys.settrace(None)
        signal.alarm(0)
    return namespace, arguments, error


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, exercise: int, source: str) -> None:
        """Run the program and keep what it defined."""
        self.exercise = exercise
        self.ns, self.arguments, self.error = execute(source)
        self.results: list[ProbeResult] = []

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def cls(self, name: str) -> Any:
        """Return a class the program defines, or None."""
        value = self.ns.get(name)
        return (
            value
            if inspect.isclass(value) and value.__module__ == '__main__'
            else None
        )

    def make(self, cls: Any) -> Any:
        """Instantiate a class; return None and record why when it fails."""
        value, _, error = call(cls)
        if error is None:
            return value
        replay = self.arguments.get(cls.__name__)
        if replay is not None:
            value, _, error = call(cls, *replay)
            if error is None:
                return value
        raise RuntimeError(f'cannot create {cls.__name__}: {error}')

    def drain(self, processor: Any,
              count: int) -> tuple[list[Any], Optional[str]]:
        """Take up to count items from a processor; return them and any
        error.
        """
        items: list[Any] = []
        for _ in range(count):
            value, _, error = call(processor.output)
            if error:
                return items, error
            items.append(value)
        return items, None

    # -- ex0 ------------------------------------------------------------------
    def processors(self) -> dict[str, Any]:
        """Check the DataProcessor hierarchy and return its concrete
        processors.
        """
        base = self.cls('DataProcessor')
        if base is None:
            self.add(
                'DataProcessor is defined',
                False,
                'an abstract class',
                'missing',
            )
            return {}
        abstract = set(getattr(base, '__abstractmethods__', ()))
        self.add(
            'validate and ingest are abstract, output is not',
            inspect.isabstract(base)
            and {'validate', 'ingest'} <= abstract
            and 'output' not in abstract,
            'abstract validate/ingest, concrete output',
            f'abstract methods: {sorted(abstract)}',
        )
        made = {}
        for name in ('NumericProcessor', 'TextProcessor', 'LogProcessor'):
            kind = self.cls(name)
            if (
                kind is None
                or not issubclass(kind, base)
                or inspect.isabstract(kind)
            ):
                self.add(
                    f'{name} is a concrete DataProcessor',
                    False,
                    f'class {name}(DataProcessor) implementing both methods',
                    'missing' if kind is None else 'abstract or wrong parent',
                )
                continue
            try:
                made[name] = kind
                self.make(kind)
            except RuntimeError as exc:
                self.add(f'{name} can be created', False, 'an instance', exc)
                made.pop(name)
        return made

    def validation(self, kinds: dict[str, Any]) -> None:
        """Check that each processor accepts its own data and refuses
        the others.
        """
        cases: dict[str, tuple[list[Any], list[Any]]] = {
            'NumericProcessor': (
                [42, 3.14, -7, [1, 2, 3], [1, 2.5, -3]],
                ['Hello', None, ['a'], [1, 'a'], {'k': 'v'}],
            ),
            'TextProcessor': (
                ['Hello', '', ['Hello', 'Nexus'], ['a']],
                [42, 3.14, None, [1], ['a', 2], {'k': 'v'}],
            ),
            'LogProcessor': (
                [NOTICE, {'a': 'b'}, [NOTICE, ERROR]],
                [
                    'Hello',
                    42,
                    None,
                    {'a': 1},
                    [{'a': 1}],
                    ['x'],
                    [NOTICE, 'x'],
                ],
            ),
        }
        for name, kind in kinds.items():
            accepted, refused = cases[name]
            processor = self.make(kind)
            for data, wanted in [(d, True) for d in accepted] + [
                (d, False) for d in refused
            ]:
                value, _, error = call(processor.validate, data)
                self.add(
                    f'{name}.validate({data!r}) is {wanted}',
                    value is wanted,
                    str(wanted),
                    error or repr(value),
                )
            bad = refused[0]
            _, _, error = call(self.make(kind).ingest, bad)
            self.add(f'{name}.ingest({bad!r}) raises without prior validation',
                     error is not None, 'an exception', 'no exception')

    def outputs(self, kinds: dict[str, Any]) -> None:
        """Check what each processor outputs."""
        cases: dict[str, tuple[list[Any], list[str]]] = {
            'NumericProcessor': (
                [[1, 2, 3], 4.5, [-1, 2.71]],
                ['1', '2', '3', '4.5', '-1', '2.71'],
            ),
            'TextProcessor': (
                ['Hello', ['Nexus', 'World']],
                ['Hello', 'Nexus', 'World'],
            ),
            'LogProcessor': (
                [[NOTICE, ERROR], {'log_level': 'INFO', 'log_message': 'ok'}],
                [
                    'NOTICE: Connection to server',
                    'ERROR: Unauthorized access!!',
                    'INFO: ok',
                ],
            ),
        }
        for name, kind in kinds.items():
            batches, values = cases[name]
            processor = self.make(kind)
            error = None
            for batch in batches:
                _, _, error = call(processor.ingest, batch)
                if error:
                    break
            items, error = (self.drain(processor, len(values)) if error is None
                            else ([], error))
            wanted = list(enumerate(values))
            self.add(
                f'{name}: output() returns (rank, text) oldest first',
                items == wanted,
                repr(wanted),
                error or repr(items),
            )
            # Ranks keep counting across outputs and later ingestions.
            more = processor
            _, _, error = call(more.ingest, batches[0])
            first = self.drain(more, 1)[0] if error is None else []
            self.add(
                f'{name}: ranks continue after extraction',
                first == [(len(values), values[0])],
                repr((len(values), values[0])),
                error or repr(first),
            )

    # -- ex1/ex2 --------------------------------------------------------------
    def stream(self, kinds: dict[str, Any]) -> Any:
        """Check the DataStream class and return it."""
        stream_cls = self.cls('DataStream')
        if stream_cls is None or len(kinds) < 3:
            self.add(
                'DataStream is defined',
                stream_cls is not None,
                'a DataStream class',
                'missing',
            )
            return None
        try:
            stream = self.make(stream_cls)
            numeric, text, log = (
                self.make(kinds[n])
                for n in ('NumericProcessor', 'TextProcessor', 'LogProcessor')
            )
        except RuntimeError as exc:
            self.add(
                'DataStream and processors can be created',
                False,
                'instances',
                exc,
            )
            return None
        _, output, error = call(stream.print_processors_stats)
        self.add(
            'statistics without processors do not crash',
            error is None and output.strip(),
            'a statistics message',
            error or 'no output',
        )
        call(stream.register_processor, numeric)
        _, output, error = call(stream.process_stream, BATCH)
        missing = [
            e for e in ('Hello world', 'five', 'Telnet') if e not in output
        ]
        self.add(
            'unhandled elements are reported',
            error is None and not missing,
            'an error message per element no processor accepts',
            error or 'not reported: ' + ', '.join(missing),
        )
        for proc in (text, log):
            call(stream.register_processor, proc)
        _, _, error = call(stream.process_stream, BATCH)
        self.add(
            'every element reaches its processor',
            error is None,
            'no exception',
            error,
        )
        _, stats, error = call(stream.print_processors_stats)
        self.add(
            'statistics show totals 8, 3 and 2, all still on the processors',
            error is None and shows_numbers(stats, (8, 8, 3, 3, 2, 2)),
            'the numbers 8, 3, 2 (processed) and 8, 3, 2 (remaining)',
            stats,
        )
        items, error = self.drain(numeric, 3)
        self.add('the numeric processor received the stream in order',
                 items == [(0, '3.14'), (1, '-1'), (2, '2.71')],
                 "[(0, '3.14'), (1, '-1'), (2, '2.71')]", error or repr(items))
        items, error = self.drain(text, 3)
        self.add(
            'the text processor received the stream in order',
            items == [(0, 'Hello world'), (1, 'Hi'), (2, 'five')],
            "[(0, 'Hello world'), (1, 'Hi'), (2, 'five')]",
            error or repr(items),
        )
        items, error = self.drain(log, 1)
        self.add(
            'the log processor received the stream in order',
            items == [(0, 'WARNING: Telnet access! Use ssh instead')],
            "[(0, 'WARNING: Telnet access! Use ssh instead')]",
            error or repr(items),
        )
        _, stats, error = call(stream.print_processors_stats)
        self.add(
            'statistics show what remains (5, 0 and 1 left)',
            error is None and shows_numbers(stats, (8, 5, 3, 0, 2, 1)),
            'the numbers 8, 3, 2 (processed) and 5, 0, 1 (remaining)',
            stats,
        )
        return stream_cls

    def pipeline(self, kinds: dict[str, Any], stream_cls: Any) -> None:
        """Check that the stream routes data to each processor."""
        stream = self.make(stream_cls)
        for name in ('NumericProcessor', 'TextProcessor', 'LogProcessor'):
            call(stream.register_processor, self.make(kinds[name]))
        call(stream.process_stream, BATCH)
        recorder = Recorder()
        _, _, error = call(stream.output_pipeline, 3, recorder)
        wanted = [[(0, '3.14'), (1, '-1'), (2, '2.71')],
                  [(0, 'Hello world'), (1, 'Hi'), (2, 'five')],
                  [(0, 'WARNING: Telnet access! Use ssh instead'),
                   (1, 'INFO: User wil is connected')]]
        got = [r for r in recorder.received if r]
        self.add(
            'output_pipeline(3, plugin) exports 3 items from each processor',
            error is None and got == wanted,
            repr(wanted),
            error or repr(got),
        )
        call(stream.process_stream, SECOND)
        recorder = Recorder()
        _, _, error = call(stream.output_pipeline, 5, recorder)
        wanted = [
            [(3, '42'), (4, '21'), (5, '32'), (6, '42'), (7, '64')],
            [
                (3, 'I love AI'),
                (4, 'LLMs are wonderful'),
                (5, 'Stay healthy'),
                (6, 'World hello'),
            ],
            [
                (2, 'ERROR: 500 server crash'),
                (3, 'NOTICE: Certificate expires in 10 days'),
            ],
        ]
        got = [r for r in recorder.received if r]
        self.add(
            'a second batch keeps the ranks and exports up to 5 items',
            error is None and got == wanted,
            repr(wanted),
            error or repr(got),
        )
        self.plugins()

    def plugins(self) -> None:
        """Check the ExportPlugin protocol and the exporters that follow it."""
        protocol = self.cls('ExportPlugin')
        exporters = [v for k, v in self.ns.items() if inspect.isclass(v)
                     and v.__module__ == '__main__' and v is not protocol
                     and callable(getattr(v, 'process_output', None))]
        data = [(3, '42'), (4, 'say "hi"'), (5, 'a,b'), (6, 'back\\slash')]
        values = [v for _, v in data]
        json_ok = csv_ok = False
        shown = []
        for kind in exporters:
            try:
                plugin = self.make(kind)
            except RuntimeError:
                continue
            _, output, error = call(plugin.process_output, data)
            if error:
                continue
            shown.append(output)
            for line in output.splitlines():
                try:
                    parsed = json.loads(line)
                except ValueError:
                    parsed = None
                if (
                    isinstance(parsed, dict)
                    and list(parsed.values()) == values
                ):
                    json_ok = True
                try:
                    if next(csv.reader([line])) == values:
                        csv_ok = True
                except (csv.Error, StopIteration):
                    pass
        self.add('a JSON plugin writes valid JSON, escapes included', json_ok,
                 'an object whose values are the exported texts', repr(shown))
        self.add('a CSV plugin writes valid CSV, quoting included', csv_ok,
                 'a row whose fields are the exported texts', repr(shown))

    def check(self) -> list[ProbeResult]:
        """Run the probes of the exercise and return their results."""
        self.add(
            'the program runs', self.error is None, 'no exception', self.error
        )
        kinds = self.processors()
        if self.exercise == 0:
            self.validation(kinds)
            self.outputs(kinds)
        else:
            stream_cls = self.stream(kinds)
            if self.exercise == 2 and stream_cls is not None:
                self.pipeline(kinds, stream_cls)
        return self.results


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    source, exercise, metadata = sys.argv[1:]
    results = Checks(int(exercise), source).check()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
