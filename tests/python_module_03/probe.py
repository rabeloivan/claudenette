"""Private child-process driver: run a Data Quest program with chosen argv and
stdin.

Each run executes the source in a fresh namespace with sys.argv and sys.stdin
replaced and stdout captured, under a per-run alarm. Values the subject fixes
(counts, totals, distances, percentages, collections) must appear in the
output; wording is never compared.
"""
import ast
import contextlib
import inspect
import io
from pathlib import Path
import random
import re
import signal
import sys
import traceback
from typing import Any, Callable, Iterable, Optional

# Claudenette's shared result type; the probe directory stays sys.path[0].
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
del sys.path[0]

RUN_SECONDS = 3


class Timeout(Exception):
    """A probe ran past its time limit."""


def _alarm(signum: int, frame: Any) -> None:
    """Stop a probe that ran past its time limit."""
    raise Timeout(f'no result within {RUN_SECONDS} seconds')


class Tracer:
    """Counts calls (generator resumptions included) and keeps returned
    values/locals."""

    def __init__(self, source: str) -> None:
        """Trace the calls, returns and locals of functions in source."""
        self.source = source
        self.calls: dict[str, int] = {}
        self.returns: dict[str, list[Any]] = {}
        self.locals: list[dict[str, Any]] = []

    def __call__(self, frame: Any, event: str, arg: Any) -> Any:
        """Count a call made in the student's source and trace its return."""
        if event != 'call' or frame.f_code.co_filename != self.source:
            return None
        name = frame.f_code.co_name
        self.calls[name] = self.calls.get(name, 0) + 1

        def local(frame: Any, event: str, arg: Any) -> Any:
            """Record a traced function's return values and locals."""
            if event == 'return':
                if len(self.returns.setdefault(name, [])) < 200:
                    self.returns[name].append(arg)
                if len(self.locals) < 200:
                    self.locals.append(dict(frame.f_locals))
            return local
        return local


class Run:
    """One run of the program: output, error, namespace and trace."""

    def __init__(self, output: str, error: Optional[str],
                 namespace: dict[str, Any], tracer: Optional[Tracer]) -> None:
        """Keep what one run of the program produced."""
        self.trace: Any
        self.output, self.error, self.ns, self.trace = (
            output,
            error,
            namespace,
            tracer,
        )

    def describe(self) -> str:
        """Describe the run's error and the end of its output."""
        tail = self.output[-300:]
        return (f'{self.error}; output ends {tail!r}' if self.error
                else f'output ends {tail!r}')


def run_program(source: str, argv: Iterable[str] = (), stdin: str = '',
                seed: Optional[int] = None, trace: bool = False) -> Run:
    """Run the program as __main__ with argv, stdin and seed; return the
    run.
    """
    namespace = {'__name__': '__main__', '__file__': source,
                 '__builtins__': __builtins__}
    tracer = Tracer(source) if trace else None
    stream = io.StringIO()
    saved = sys.argv, sys.stdin
    sys.argv = [Path(source).name, *argv]
    sys.stdin = io.StringIO(stdin)
    if seed is not None:
        random.seed(seed)
    error = None
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_SECONDS)
    try:
        code = compile(Path(source).read_bytes(), source, 'exec')
        if tracer:
            sys.settrace(tracer)
        with contextlib.redirect_stdout(stream):
            exec(code, namespace)
    except SystemExit as exc:
        if exc.code not in (None, 0):
            error = f'exit status {exc.code}'
    except Timeout as exc:
        error = str(exc)
    except BaseException as exc:
        error = ''.join(
            traceback.format_exception_only(type(exc), exc)
        ).strip()
    finally:
        sys.settrace(None)
        signal.alarm(0)
        sys.argv, sys.stdin = saved
    return Run(stream.getvalue(), error, namespace, tracer)


def call(function: Callable[..., Any], *args: Any,
         stdin: str = '') -> tuple[Any, str, Optional[str]]:
    """(value, output, error) of one call with its own stdin and alarm."""
    stream = io.StringIO()
    saved = sys.stdin
    sys.stdin = io.StringIO(stdin)
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_SECONDS)
    try:
        with contextlib.redirect_stdout(stream):
            return function(*args), stream.getvalue(), None
    except BaseException as exc:
        return None, stream.getvalue(), f'{type(exc).__name__}: {exc}'
    finally:
        signal.alarm(0)
        sys.stdin = saved


def literals(text: str, opener: str, closer: str) -> list[Any]:
    """Python literals of one kind printed in the output, e.g. dicts or
    lists."""
    found: list[Any] = []
    for match in re.finditer(
        re.escape(opener) + r'[^\n]*?' + re.escape(closer), text
    ):
        try:
            found.append(ast.literal_eval(match.group(0)))
        except (ValueError, SyntaxError):
            continue
    return found


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, exercise: int, source: str) -> None:
        """Start the probes of one exercise of source."""
        self.exercise = exercise
        self.source = source
        self.results: list[ProbeResult] = []

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def run(self, argv: Iterable[str] = (), stdin: str = '',
            **options: Any) -> Run:
        """Run the program with these arguments and options."""
        return run_program(self.source, argv, stdin, **options)

    def clean(self, description: str, run: Run,
              expected: str = 'no exception, some output') -> Any:
        """Check that a run raised nothing and printed something."""
        ok = run.error is None and run.output.strip()
        self.add(description, ok, expected, run.describe() if not ok else '')
        return ok

    def contains(self, description: str, run: Run, wanted: Iterable[str],
                 expected: Optional[str] = None) -> None:
        """Check that a run's output contains every wanted text."""
        missing = [w for w in wanted if w not in run.output]
        self.add(
            description,
            run.error is None and not missing,
            expected or 'output shows ' + ', '.join(wanted),
            run.describe() if run.error else 'missing ' + ', '.join(missing),
        )

    def function(self, namespace: dict[str, Any], name: str) -> Any:
        """Return a function the program defines, or None."""
        value = namespace.get(name)
        if inspect.isfunction(value):
            return value
        self.add(
            f'{name}() is defined', False, f'a {name} function', 'missing'
        )
        return None

    # -- ex0 ------------------------------------------------------------------
    def ex0(self) -> None:
        """Check exercise 0, ft_command_quest: the arguments it reports."""
        name = Path(self.source).name
        empty = self.run()
        if self.clean('without arguments it reports none', empty):
            self.contains(
                'without arguments it shows the program name and a total of 1',
                empty,
                [name, '1'],
            )
        words = ['alpha', 'beta', 'gamma', 'delta', 'epsilon', 'zeta', 'eta']
        run = self.run(words)
        self.contains(
            'it shows each of 7 arguments and the counts 7 and 8',
            run,
            words + ['7', '8'],
        )
        self.add(
            'the program name is not shown again among the arguments',
            run.error is None and run.output.count(name) == 1,
            f'{name} printed once',
            f'printed {run.output.count(name)} times',
        )
        spaced = self.run(['Data Quest'])
        self.contains('an argument with a space stays one argument', spaced,
                      ['Data Quest', '1', '2'])

    # -- ex1 ------------------------------------------------------------------
    def ex1(self) -> None:
        """Check exercise 1, ft_score_analytics: the statistics of the
        scores.
        """
        run = self.run(['1500', '2300', '1800', '2100', '1950'])
        self.contains(
            'subject scores: list, count, total, average, high, low, range',
            run,
            [
                '[1500, 2300, 1800, 2100, 1950]',
                '5',
                '9650',
                '1930',
                '2300',
                '1500',
                '800',
            ],
        )
        mixed = self.run(['100', 'x', '300', 'y2'])
        self.contains('invalid scores are reported and discarded', mixed,
                      ['x', 'y2', '[100, 300]', '400', '200'])
        # Whether a negative score is valid is left open by the subject
        # (maintainer, 2026-12-01): either choice passes, a crash does not.
        self.clean(
            'a negative score does not crash it (accepting or rejecting is'
            ' free)',
            self.run(['-50', '50']),
        )
        self.clean('without arguments it explains the usage', self.run())
        invalid = self.run(['ab', 'ac'])
        self.contains(
            'with only invalid scores it reports each one',
            invalid,
            ['ab', 'ac'],
        )

    # -- ex2 ------------------------------------------------------------------
    def ex2(self) -> None:
        """Check exercise 2, ft_coordinate_system: positions and distances."""
        namespace = self.run(stdin='1,2,3\n4,5,6\n').ns
        position = self.function(namespace, 'get_player_pos')
        if position is not None:
            cases = (
                ('1.0 , 2.5, 3.0\n', (1.0, 2.5, 3.0), 'spaces around values'),
                (
                    'hello world\n1,2,3\n',
                    (1.0, 2.0, 3.0),
                    'retries after bad syntax',
                ),
                (
                    '4,abc,5\n4,5,6\n',
                    (4.0, 5.0, 6.0),
                    'retries after a bad number',
                ),
                (
                    '1,2\n1,2,3,4\n-1.5,0,2e1\n',
                    (-1.5, 0.0, 20.0),
                    'retries after 2 and 4 values',
                ),
            )
            for stdin, wanted, label in cases:
                value, _, error = call(position, stdin=stdin)
                ok = (
                    error is None
                    and type(value) is tuple
                    and value == wanted
                    and all(type(v) is float for v in value)
                )
                self.add(
                    f'get_player_pos() {label}',
                    ok,
                    f'the float tuple {wanted}',
                    error or f'returned {value!r}',
                )
        run = self.run(stdin='1.0 , 2.5, 3.0\n4,5,6\n')
        self.contains(
            'it shows the tuple, each coordinate and both distances',
            run,
            ['(1.0, 2.5, 3.0)', '1.0', '2.5', '3.0', '4.03', '4.92'],
        )
        retry = self.run(stdin='hello world\n1.0,2.5,3.0\n4,abc,5\n4,5,6\n')
        self.contains('invalid input is retried within the program', retry,
                      ['abc', '4.03', '4.92'])

    # -- ex3 ------------------------------------------------------------------
    def ex3(self) -> None:
        """Check exercise 3, ft_achievement_tracker: the set operations."""
        run = self.run(seed=42, trace=True)
        self.clean('the program runs', run)
        generate = self.function(run.ns, 'gen_player_achievements')
        if generate is None:
            return
        made = run.trace.returns.get('gen_player_achievements', [])
        self.add(
            'the program generates sets for at least four players',
            len(made) >= 4,
            'four or more gen_player_achievements() calls',
            f'{len(made)} calls',
        )
        samples = []
        for seed in range(30):
            random.seed(seed)
            value, _, error = call(generate)
            if error:
                self.add(
                    'gen_player_achievements() returns a set',
                    False,
                    'a set',
                    error,
                )
                return
            samples.append(value)
        self.add(
            'gen_player_achievements() returns sets of achievements',
            all(
                type(s) is set and all(type(a) is str for a in s)
                for s in samples
            ),
            'a set of strings',
            repr(samples[0]),
        )
        self.add(
            'the sets are randomly chosen',
            len({frozenset(s) for s in samples}) > 1,
            'different sets across calls',
            'always the same set',
        )
        if not made or not all(type(s) is set for s in made):
            return
        shown = [
            v for v in literals(run.output, '{', '}') if isinstance(v, set)
        ]
        players = [p for p in made if p]
        self.add("each player's achievements are displayed",
                 players and all(p in shown for p in players),
                 'every generated set printed', f'printed sets: {shown!r}')
        union = set().union(*made)
        self.add(
            'all distinct achievements are displayed',
            union in shown,
            repr(union),
            f'printed sets: {shown!r}',
        )
        common = set(made[0]).intersection(*made[1:])
        self.add(
            'achievements shared by all players are displayed',
            common in shown if common else 'set()' in run.output,
            repr(common) if common else 'set()',
            f'printed sets: {shown!r}',
        )
        # "For each player, spot the achievements no one else has": exact sets;
        # an empty one prints as set(), so empty ones are counted instead.
        only = [p - set().union(*(o for j, o in enumerate(players) if j != i))
                for i, p in enumerate(players)]
        empties = sum(1 for s in only if not s) + (0 if common else 1)
        self.add(
            'the achievements only one player has are displayed for each'
            ' player',
            all(s in shown for s in only if s)
            and run.output.count('set()') >= empties,
            'one set per player: '
            + ', '.join(repr(s) if s else 'set()' for s in only),
            f'printed sets: {shown!r}, set() printed'
            f' {run.output.count("set()")} times',
        )
        # "For each player, list the missing achievements to have them all":
        # against the full fixed list (the example) or every achievement handed
        # out; either way the set holds everything other players have and
        # nothing the player has.
        missing_ok = all(any(s.isdisjoint(p) and s >= union - p for s in shown)
                         for p in players if union - p)
        self.add(
            'the missing achievements are displayed for each player',
            missing_ok,
            'one set per player without its achievements, with all the others',
            f'printed sets: {shown!r}',
        )

    # -- ex4 ------------------------------------------------------------------
    def ex4(self) -> None:
        """Check exercise 4, ft_inventory_system: the inventory dictionary."""
        arguments = [
            'sword:1',
            'potion:5',
            'shield:2',
            'armor:3',
            'helmet:1',
            'sword:2',
            'hello',
            'key:value',
        ]
        run = self.run(arguments)
        inventory = {
            'sword': 1,
            'potion': 5,
            'shield': 2,
            'armor': 3,
            'helmet': 1,
        }
        dicts = [
            d for d in literals(run.output, '{', '}') if isinstance(d, dict)
        ]
        self.add(
            'the inventory keeps the first sword and drops invalid parameters',
            run.error is None and inventory in dicts,
            repr(inventory),
            run.describe() if run.error else f'dictionaries shown: {dicts!r}',
        )
        self.contains('invalid and redundant parameters are reported', run,
                      ['hello', 'key', 'sword'])
        self.contains(
            'item list, total and percentages',
            run,
            [repr(list(inventory)), '12', '8.3', '41.7', '16.7', '25'],
        )
        grown = [d for d in dicts if len(d) == len(inventory) + 1
                 and all(d.get(k) == v for k, v in inventory.items())]
        self.add(
            'a new item is added and the inventory shown again',
            grown,
            'the inventory plus one item',
            f'dictionaries shown: {dicts!r}',
        )
        tie = self.run(['alpha:2', 'beta:2', 'gamma:1', 'delta:1'])
        lines = tie.output.lower().splitlines()
        most = [line for line in lines if 'most' in line]
        least = [line for line in lines if 'least' in line]
        self.add(
            'ties go to the first item on the command line',
            tie.error is None
            and any('alpha' in m and 'beta' not in m for m in most)
            and any('gamma' in m and 'delta' not in m for m in least),
            'most abundant alpha, least abundant gamma',
            (
                tie.describe()
                if tie.error
                else f'most: {most!r}, least: {least!r}'
            ),
        )
        for argv, label in (
            ([], 'an empty inventory'),
            (['a:', ':3', 'a:b:c', 'apple:x'], 'only invalid parameters'),
        ):
            self.clean(f'{label} does not crash', self.run(argv))

    # -- ex5 ------------------------------------------------------------------
    def ex5(self) -> None:
        """Check exercise 5, ft_data_stream: the event generator."""
        run = self.run(seed=7, trace=True)
        self.clean('the program runs', run)
        events = self.function(run.ns, 'gen_event')
        consume = self.function(run.ns, 'consume_event')
        resumed = run.trace.calls.get('gen_event', 0)
        self.add(
            'the program takes 1000 events and then 10 more from gen_event()',
            resumed >= 1010,
            '1010 or more next() calls',
            f'{resumed} calls',
        )
        self.add(
            'the program displays the 1000 events',
            len(run.output.splitlines()) >= 1000,
            '1000 or more lines',
            f'{len(run.output.splitlines())} lines',
        )
        if events is not None:
            stream, _, error = call(events)
            ok = error is None and inspect.isgenerator(stream)
            self.add('gen_event() is a generator', ok, 'a generator object',
                     error or repr(stream))
            if ok:
                drawn, _, error = call(
                    lambda: [next(stream) for _ in range(2000)]
                )
                good = error is None and all(
                    type(e) is tuple
                    and len(e) == 2
                    and all(type(p) is str for p in e)
                    for e in drawn
                )
                self.add(
                    'gen_event() is endless and yields (name, action) tuples',
                    good,
                    '2000 tuples of two strings',
                    error or repr(drawn[:3]),
                )
                if good:
                    self.add(
                        'events are random',
                        len(set(drawn)) > 1,
                        'different events',
                        'always the same event',
                    )
        if consume is not None:
            source = [(f'player{i}', 'run') for i in range(10)]
            items = list(source)
            generator, _, error = call(consume, items)
            if error or not inspect.isgenerator(generator):
                self.add(
                    'consume_event() is a generator',
                    False,
                    'a generator object',
                    error or repr(generator),
                )
                return
            seen: list[Any] = []
            sizes: list[int] = []

            def drain() -> None:
                """Consume the generator, noting each event and
                the items held.
                """
                for event in generator:
                    seen.append(event)
                    sizes.append(len(items))

            value, _, error = call(drain)
            self.add(
                'consume_event() yields each event once and empties the list',
                error is None
                and sorted(seen) == sorted(source)
                and items == [],
                'all 10 events, list empty at the end',
                error or f'yielded {seen!r}, left {items!r}',
            )
            self.add(
                'each yielded event is removed from the list',
                sizes == list(range(9, -1, -1)),
                'list sizes 9, 8, ..., 0',
                repr(sizes),
            )
            orders = []
            for seed in range(5):
                random.seed(seed)
                items = list(source)
                drawn, _, _ = call(lambda: list(consume(items)))
                orders.append(drawn)
            self.add(
                'events are picked at random from the list',
                any(order != source for order in orders),
                'a non-sequential order',
                'always in list order',
            )

    # -- ex6 ------------------------------------------------------------------
    def ex6(self) -> None:
        """Check exercise 6, ft_data_alchemist: the comprehensions."""
        run = self.run(seed=3, trace=True)
        if not self.clean('the program runs', run):
            return
        values = [run.ns] + run.trace.locals
        lists = [
            v
            for scope in values
            for v in scope.values()
            if isinstance(v, list) and v and all(type(n) is str for n in v)
        ]
        dicts = [
            v
            for scope in values
            for v in scope.values()
            if isinstance(v, dict)
            and v
            and all(type(k) is str for k in v)
            and all(type(s) in (int, float) for s in v.values())
        ]
        initial = [
            lst
            for lst in lists
            if any(n != n.capitalize() for n in lst)
            and any(n == n.capitalize() for n in lst)
        ]
        self.add(
            'the initial list mixes capitalized and other names',
            initial,
            'a list of player names, some capitalized',
            f'lists: {lists!r}',
        )
        if not initial:
            return
        names = initial[0]
        upper = [n.capitalize() for n in names]
        only = [n for n in names if n == n.capitalize()]
        self.add(
            'a list with every name capitalized',
            upper in lists,
            repr(upper),
            f'lists: {lists!r}',
        )
        self.add(
            'a list with only the capitalized names',
            only in lists,
            repr(only),
            f'lists: {lists!r}',
        )
        scores = [d for d in dicts if list(d) == upper or set(d) == set(upper)]
        self.add('a score dictionary keyed by the capitalized names', scores,
                 'keys ' + repr(upper), f'dictionaries: {dicts!r}')
        if not scores:
            return
        score = scores[0]
        average = sum(score.values()) / len(score)
        high = {k: v for k, v in score.items() if v > average}
        self.add('a dictionary of the scores above the average', high in dicts,
                 repr(high), f'dictionaries: {dicts!r}')
        seeded = [run_program(self.source, seed=s).output for s in (1, 2)]
        self.add(
            'scores are random',
            seeded[0] != seeded[1],
            'different runs differ',
            'identical output for different seeds',
        )

    def check(self) -> list[ProbeResult]:
        """Run the probes of the exercise and return their results."""
        getattr(self, f'ex{self.exercise}')()
        return self.results


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    source, exercise, metadata = sys.argv[1:]
    results = Checks(int(exercise), source).check()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
