"""Private child-process driver: run a submission as __main__, then probe its
classes.

Only the interface the subject fixes is exercised. Attribute names, constructor
signatures of the specialized plants and the demo output stay the student's
own; evidence about them comes from the objects the submission's own program
created.
"""
import contextlib
import copy
import inspect
import io
from pathlib import Path
import sys
from typing import Any, Callable, Sequence

# Claudenette's shared result type; the probe directory stays sys.path[0].
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
del sys.path[0]

LIMIT = 20000


class Recorder:
    """Profile hook: objects initialized, methods called and values
    returned."""

    def __init__(self, source: str) -> None:
        """Trace the calls and objects of the student's source file."""
        self.source = source
        # objects, in __init__ order (outermost first seen)
        self.created: list[Any] = []
        # id -> vars() right after the outermost __init__
        self.snapshots: dict[int, dict[str, Any]] = {}
        self.calls: list[tuple[str, Any, Any]] = (
            []
        )  # (function name, receiver id or None, code)
        self.returns: list[tuple[Any, Any]] = []          # (code, value)
        # (code, argument values) of receiver-less calls
        self.arguments: list[tuple[Any, list[Any]]] = []
        self._seen: set[int] = set()

    def __call__(self, frame: Any, event: str, arg: Any) -> Any:
        """Record a call made in the student's source and the objects
        it creates.
        """
        code = frame.f_code
        if code.co_filename != self.source or len(self.calls) > LIMIT:
            return
        receiver = (
            frame.f_locals.get('self')
            if code.co_varnames[:1] == ('self',)
            else None
        )
        if event == 'call':
            self.calls.append(
                (
                    code.co_name,
                    id(receiver) if receiver is not None else None,
                    code,
                )
            )
            if receiver is None:
                names = code.co_varnames[
                    : code.co_argcount + code.co_kwonlyargcount
                ]
                self.arguments.append(
                    (code, [frame.f_locals.get(n) for n in names])
                )
            # Plants without __init__ (ex1) are known by their first method
            # call.
            if receiver is not None and id(receiver) not in self._seen:
                self._seen.add(id(receiver))
                self.created.append(receiver)
        elif event == 'return':
            self.returns.append((code, arg))
            if code.co_name == '__init__' and receiver is not None:
                try:
                    # The last __init__ to return is the outermost constructor.
                    self.snapshots[id(receiver)] = dict(vars(receiver))
                except TypeError:
                    pass

    def called(self, name: str, receiver: Any = None) -> Any:
        """Whether a method was called, on receiver when one is given."""
        return any(
            n == name and (receiver is None or r == id(receiver))
            for n, r, _ in self.calls
        )


def quiet(function: Callable[..., Any], *args: Any) -> tuple[Any, str]:
    """Call function with stdout captured; return its value and output."""
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        value = function(*args)
    return value, stream.getvalue()


def requires_arguments(method: Any) -> Any:
    """Whether a method needs arguments beyond self."""
    try:
        signature = inspect.signature(method)
    except (TypeError, ValueError):
        return True
    return any(
        p.default is p.empty
        and p.kind
        in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        for p in signature.parameters.values()
    )


def state(obj: Any) -> Any:
    """Return an object's attributes, or an empty dictionary."""
    try:
        return dict(vars(obj))
    except TypeError:
        return {}


def snapshot(value: Any, depth: Any = 3) -> Any:
    """Structural copy: the submission's objects compare by content, not
    identity."""
    if (
        depth
        and getattr(type(value), '__module__', None) == '__main__'
        and hasattr(value, '__dict__')
    ):
        return (
            type(value).__name__,
            {k: snapshot(v, depth - 1) for k, v in vars(value).items()},
        )
    if isinstance(value, (list, tuple)):
        return [snapshot(v, depth) for v in value]
    if isinstance(value, dict):
        return {k: snapshot(v, depth) for k, v in value.items()}
    return copy.deepcopy(value)


def field(obj: Any, name: str) -> Any:
    """Subject-named attributes may be public or protected (ex4
    encapsulation)."""
    values = state(obj)
    for key in (name, '_' + name):
        if key in values:
            return True, values[key]
    return False, None


class Checks:
    """Probes of a Module 01 exercise, run on the student's namespace."""

    def __init__(
        self,
        exercise: int,
        namespace: Any,
        recorder: Any,
        imported_output: Any,
    ) -> None:
        """Keep the exercise, namespace, recorder and import output to
        probe.
        """
        self.exercise = exercise
        self.ns = namespace
        self.rec = recorder
        self.imported_output = imported_output
        self.results: list[ProbeResult] = []

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def guarded(self, description: str, expected: Any, function: Any) -> Any:
        """Record a probe whose function may raise; an exception fails it."""
        try:
            ok, actual = function()
        except Exception as exc:  # The student's own code raised.
            ok, actual = False, f'{type(exc).__name__}: {exc}'
        self.add(description, ok, expected, actual)
        return ok

    def cls(self, name: str) -> Any:
        """Return a class the program defines, or None."""
        value = self.ns.get(name)
        if inspect.isclass(value) and value.__module__ == '__main__':
            return value
        return None

    def instances(self, cls: Any) -> Any:
        """Return the objects of a class the program created."""
        return [
            o
            for o in self.rec.created
            if cls is not None and isinstance(o, cls)
        ]

    def method(self, cls: Any, name: str) -> Any:
        """Whether a class has a callable attribute of that name."""
        return cls is not None and callable(getattr(cls, name, None))

    # -- ex0 ------------------------------------------------------------------
    def ex0(self) -> None:
        """Check exercise 0: nothing printed on import, and the
        program's output.
        """
        self.add('importing the program prints nothing (main guard)',
                 not self.imported_output, 'no output when imported',
                 repr(self.imported_output))

    # -- Plant across exercises -----------------------------------------------
    def plant(self) -> Any:
        """Check that a Plant class exists and return it."""
        plant = self.cls('Plant')
        self.add(
            'Plant class is defined',
            plant is not None,
            'a Plant class',
            'missing',
        )
        if plant is None:
            return None
        self.add('Plant has a show() method', self.method(plant, 'show'),
                 'Plant.show()', 'missing')
        return plant

    def shows(self, obj: Any) -> Any:
        """Return what show() prints for a copy of an object."""
        return quiet(copy.deepcopy(obj).show)[1]

    def registry(self, plant: Any, minimum: Any) -> None:
        """Check that the program creates enough distinct plants."""
        plants = self.instances(plant)
        self.add(
            f'program creates at least {minimum} plants',
            len(plants) >= minimum,
            f'{minimum} or more Plant instances',
            f'{len(plants)} created',
        )

        def distinct() -> Any:
            """Whether every plant's show() prints, distinctly enough."""
            outputs = [self.shows(p) for p in plants]
            ok = all(outputs) and len(set(outputs)) >= minimum
            return ok, 'show() printed nothing or repeated output: ' + repr(
                outputs[: minimum + 1]
            )
        if len(plants) >= minimum:
            self.guarded(
                f'show() displays each of the {minimum} plants',
                'distinct, non-empty ' 'show() output per plant',
                distinct,
            )

    def growth(self, plant: Any) -> None:
        """Check that grow() and age() change a plant as the subject
        describes.
        """
        for name in ('grow', 'age'):
            article = 'an' if name == 'age' else 'a'
            self.add(
                f'Plant has {article} {name}() method',
                self.method(plant, name),
                f'Plant.{name}()',
                'missing',
            )
        if self.exercise != 2:
            return
        grown = [
            p for p in self.instances(plant) if self.rec.called('grow', p)
        ]
        aged = [p for p in self.instances(plant) if self.rec.called('age', p)]
        self.add(
            'program calls grow() and age() on a plant',
            grown and aged,
            'grow() and age() called during the week',
            f'grow on {len(grown)}, ' f'age on {len(aged)} plants',
        )
        changed = [
            p
            for p in grown
            if state(p) != self.rec.snapshots.get(id(p), state(p))
        ]
        self.add(
            'grow() and age() change the plant state',
            changed and grown,
            'plant data differs after the simulated week',
            'plant data unchanged',
        )

    def constructor(self, plant: Any) -> None:
        """Check that the constructor sets name, height and age."""
        def build() -> Any:
            """Build a plant and check what it shows."""
            created, output = quiet(plant, 'Probe', 10, 5)
            shown = self.shows(created)
            return (
                'Probe' in shown and '10' in shown,
                f'show() printed {shown!r}',
            )
        self.guarded(
            'Plant(name, height, age) is ready to show()',
            "Plant('Probe', 10, 5) " 'shows its name and height',
            build,
        )

    def security(self, plant: Any) -> None:
        """Check the accessors: valid values kept, negative ones refused."""
        accessors = ('set_height', 'set_age', 'get_height', 'get_age')
        missing = [name for name in accessors if not self.method(plant, name)]
        self.add(
            'Plant provides set_height/set_age/get_height/get_age',
            not missing,
            'all four accessors',
            'missing ' + ', '.join(missing),
        )
        if missing:
            return
        for kind, good in (('height', 25), ('age', 30)):
            def accept(kind: Any = kind, good: Any = good) -> Any:
                """Check that a valid value is kept."""
                obj, _ = quiet(plant, 'Probe', 10, 5)
                quiet(getattr(obj, 'set_' + kind), good)
                value, _ = quiet(getattr(obj, 'get_' + kind))
                return value == good, f'get_{kind}() returned {value!r}'

            def reject(kind: Any = kind, good: Any = good) -> Any:
                """Check that a negative value is refused with a message."""
                obj, _ = quiet(plant, 'Probe', 10, 5)
                quiet(getattr(obj, 'set_' + kind), good)
                _, message = quiet(getattr(obj, 'set_' + kind), -5)
                value, _ = quiet(getattr(obj, 'get_' + kind))
                if value != good:
                    return (
                        False,
                        (
                            f'after set_{kind}(-5), get_{kind}() returned'
                            f' {value!r}'
                        ),
                    )
                return bool(message.strip()), 'no error message printed'
            self.guarded(
                f'set_{kind}({good}) is stored',
                f'get_{kind}() == {good}',
                accept,
            )
            self.guarded(
                f'set_{kind}(-5) prints an error and keeps the data',
                f'an error message and get_{kind}() == {good}',
                reject,
            )

        def negative_start() -> Any:
            """Check that negative starting values are not kept."""
            obj, _ = quiet(plant, 'Probe', -5, -3)
            height, _ = quiet(obj.get_height)
            age, _ = quiet(obj.get_age)
            return height >= 0 and age >= 0, f'height {height!r}, age {age!r}'
        self.guarded('a plant created with negative values is not corrupted',
                     'non-negative height and age', negative_start)

        def protected() -> Any:
            """Check that height and age are not public attributes."""
            obj, _ = quiet(plant, 'Probe', 10, 5)
            keys = list(state(obj))
            public = [k for k in keys if not k.startswith('_')]
            mangled = [
                k for k in keys if '__' in k.lstrip('_') or k.startswith('__')
            ]
            if mangled:
                return False, 'mangled attributes ' + ', '.join(mangled)
            return bool(keys) and not public, 'public attributes ' + ', '.join(
                public
            )
        self.guarded(
            'Plant data uses the protected _attribute convention',
            'only _protected instance attributes, no mangling',
            protected,
        )

    # -- ex5/ex6 specialized types --------------------------------------------
    def specialized(self, plant: Any) -> None:
        """Check the specialised plant types and their own attributes."""
        kinds: dict[str, tuple[str, ...]] = {
            'Flower': ('color', 'bloom'),
            'Tree': ('trunk_diameter', 'produce_shade'),
            'Vegetable': ('harvest_season', 'nutritional_value'),
        }
        if self.exercise == 6:
            kinds['Seed'] = ()
        for name, needs in kinds.items():
            kind = self.cls(name)
            parent = self.cls('Flower') if name == 'Seed' else plant
            ok = (
                kind is not None
                and parent is not None
                and issubclass(kind, parent)
            )
            self.add(
                f'{name} inherits from {parent.__name__ if parent else name}',
                ok,
                f'class {name}({"Flower" if name == "Seed" else "Plant"})',
                'missing' if kind is None else 'wrong parent',
            )
            if not ok:
                continue
            made = [o for o in self.instances(kind) if type(o) is kind]
            # "Create at least one instance of each plant type" is ex5's rule;
            # ex6's example creates a Flower, a Tree and a Seed but no
            # Vegetable.
            if not made and self.exercise == 6 and name == 'Vegetable':
                continue
            self.add(
                f'program creates a {name}',
                made,
                f'at least one {name}',
                'none created',
            )
            if not made:
                continue
            obj = made[0]
            if name == 'Flower':
                self.add(
                    'Flower has a color attribute',
                    field(obj, 'color')[0],
                    'color or _color',
                    'missing',
                )
                self.add(
                    'Flower can bloom()',
                    self.method(kind, 'bloom'),
                    'Flower.bloom()',
                    'missing',
                )
            elif name == 'Tree':
                self.add(
                    'Tree has a trunk_diameter attribute',
                    field(obj, 'trunk_diameter')[0],
                    'trunk_diameter or _trunk_diameter',
                    'missing',
                )
                self.add(
                    'Tree can produce_shade()',
                    self.method(kind, 'produce_shade'),
                    'Tree.produce_shade()',
                    'missing',
                )
            elif name == 'Vegetable':
                for attribute in needs:
                    self.add(
                        f'Vegetable has a {attribute} attribute',
                        field(obj, attribute)[0],
                        f'{attribute} or _{attribute}',
                        'missing',
                    )
            base = parent

            def extended(obj: Any = obj, base: Any = base) -> Any:
                """Check that a subtype's show() extends its parent's."""
                own = self.shows(obj)
                inherited = quiet(base.show, copy.deepcopy(obj))[1]
                return (
                    inherited
                    and inherited in own
                    and len(own) > len(inherited),
                    f'{type(obj).__name__}.show() printed {own!r}, '
                    f'{base.__name__}.show() printed {inherited!r}',
                )
            self.guarded(
                f'{name}.show() adds its own details to the {base.__name__}'
                ' output',
                f'{base.__name__} output plus {name} characteristics',
                extended,
            )
        self.flower_bloom()
        self.vegetable_value()

    def flower_bloom(self) -> None:
        """Check that bloom() changes what a flower shows."""
        flower = self.cls('Flower')
        if flower is None or not self.method(flower, 'bloom'):
            return
        flowers = self.instances(flower)
        self.add(
            'program makes a flower bloom()',
            any(self.rec.called('bloom', f) for f in flowers),
            'bloom() called on a flower',
            'never called',
        )
        if not flowers or requires_arguments(copy.deepcopy(flowers[0]).bloom):
            return

        def changes() -> Any:
            """Check that bloom() changes a fresh copy of a flower."""
            # Replay from the state right after construction: the program's own
            # flower has usually bloomed already.
            obj = copy.deepcopy(flowers[0])
            obj.__dict__.update(
                copy.deepcopy(self.rec.snapshots.get(id(flowers[0]), {}))
            )
            before = quiet(copy.deepcopy(obj).show)[1]
            quiet(obj.bloom)
            after = quiet(obj.show)[1]
            return (
                before != after,
                'show() output is identical before and after bloom()',
            )
        self.guarded(
            'show() reflects that the flower bloomed',
            'different show() output ' 'after bloom()',
            changes,
        )

    def vegetable_value(self) -> None:
        """Check that a vegetable's nutritional value grows with it."""
        vegetable = self.cls('Vegetable')
        made = self.instances(vegetable)
        if not made or not field(made[0], 'nutritional_value')[0]:
            return
        obj = next(
            (
                v
                for v in made
                if self.rec.called('grow', v) and self.rec.called('age', v)
            ),
            made[0],
        )
        snapshot = self.rec.snapshots.get(id(obj), {})
        initial = next(
            (
                snapshot[k]
                for k in ('nutritional_value', '_nutritional_value')
                if k in snapshot
            ),
            None,
        )
        final = field(obj, 'nutritional_value')[1]
        self.add(
            'nutritional value starts at 0',
            initial == 0,
            '0 after construction',
            repr(initial),
        )
        grew = self.rec.called('grow', obj) and self.rec.called('age', obj)
        self.add('program makes the vegetable grow() and age()', grew,
                 'grow() and age() called on a vegetable', 'not both called')
        try:
            rose = grew and final > initial
        except TypeError:
            rose = False
        self.add('nutritional value increases with grow() and age()', rose,
                 f'more than {initial!r} at the end', repr(final))

    # -- ex6 analytics --------------------------------------------------------
    def analytics(self, plant: Any) -> None:
        """Check the static and class methods of the analytics exercise."""
        statics = [
            v.__func__
            for v in vars(plant).values()
            if isinstance(v, staticmethod)
        ]
        classes = [
            v.__func__
            for v in vars(plant).values()
            if isinstance(v, classmethod)
        ]
        self.add(
            'Plant has a static method',
            statics,
            'a staticmethod on Plant',
            'missing',
        )

        def year() -> Any:
            """Whether a static method returns False for age 30 and
            True for 400.
            """
            for function in statics:
                try:
                    young, _ = quiet(function, 30)
                    old, _ = quiet(function, 400)
                except Exception:
                    continue
                if young is False and old is True:
                    return True, ''
            return (
                False,
                'no static method returned False for 30 and True for 400',
            )
        if statics:
            self.guarded(
                'static method: 30 days is not older than a year, 400 is',
                'False for 30, True for 400',
                year,
            )
        self.add(
            'Plant has a class method',
            classes,
            'a classmethod on Plant',
            'missing',
        )
        if classes:
            codes = {f.__code__ for f in classes}
            anonymous = [
                v
                for c, v in self.rec.returns
                if c in codes and isinstance(v, plant)
            ]
            self.add(
                'program creates an anonymous plant through the class method',
                anonymous,
                'a Plant returned by the class method',
                'never returned a Plant',
            )
        self.nested_stats(plant)
        self.free_function(plant)

    def stats_of(self, obj: Any, nested: Any) -> Any:
        """Return the name and value of the attribute holding nested
        statistics.
        """
        for key, value in state(obj).items():
            if isinstance(value, nested):
                return key, value
        return None, None

    def nested_stats(self, plant: Any) -> None:
        """Check the nested statistics class and its counters."""
        nested: Sequence[type] = [
            v
            for k, v in vars(plant).items()
            if inspect.isclass(v)
            and v.__qualname__ == f'{plant.__qualname__}.{v.__name__}'
        ]
        self.add(
            'Plant holds a nested statistics class',
            nested,
            'a class defined inside Plant',
            'missing',
        )
        if not nested:
            return
        nested = tuple(nested)
        sample, _ = quiet(plant, 'Probe', 10, 5)
        key, stats = self.stats_of(sample, nested)
        self.add(
            'every plant holds an instance of the nested class',
            stats is not None,
            'a nested-class instance among the plant attributes',
            'not found',
        )
        if stats is None:
            return
        own = [k for k in state(stats)]
        self.add(
            'statistics are encapsulated',
            key.startswith('_')
            and own
            and all(k.startswith('_') and not k.startswith('__') for k in own),
            'protected attribute holding protected counters',
            f'{key}: ' + ', '.join(own),
        )
        self.add(
            'the nested class has a display method',
            any(
                inspect.isfunction(v) and n != '__init__'
                for c in nested
                for n, v in vars(c).items()
            ),
            'a display method',
            'missing',
        )

        plant_keys = set(state(sample))

        def counts(method: str, receiver_class: Any, label: str) -> None:
            """Check that a method increments a counter of the statistics."""
            def run() -> Any:
                """Whether calling the method changes the
                object's statistics.
                """
                obj, _ = (
                    quiet(receiver_class, 'Probe', 10, 5)
                    if receiver_class is plant
                    else (copy.deepcopy(self.instances(receiver_class)[0]), '')
                )

                def own() -> Any:
                    """Return the attributes of obj beyond
                    those every Plant has.
                    """
                    # The subject does not say where the tree's extra counter
                    # lives: its own attributes count too, beyond those every
                    # Plant has.
                    return {
                        k: snapshot(v)
                        for k, v in state(obj).items()
                        if k not in plant_keys
                    }
                before = snapshot(self.stats_of(obj, nested)[1])
                own_before = own()
                quiet(getattr(obj, method))
                changed = before != snapshot(self.stats_of(obj, nested)[1])
                if receiver_class is not plant:
                    changed = changed or own_before != own()
                return changed, f'statistics unchanged after {method}()'
            self.guarded(
                f'statistics count {label}',
                f'counters change after {method}()',
                run,
            )
        for method in ('grow', 'age', 'show'):
            if not requires_arguments(getattr(sample, method)):
                counts(method, plant, f'{method}() calls')
        tree = self.cls('Tree')
        if (
            tree
            and self.instances(tree)
            and self.method(tree, 'produce_shade')
        ):
            if not requires_arguments(
                copy.deepcopy(self.instances(tree)[0]).produce_shade
            ):
                counts(
                    'produce_shade', tree, 'produce_shade() calls for trees'
                )

    def free_function(self, plant: Any) -> None:
        """Check the free function that reports on any plant."""
        functions = [
            v
            for v in self.ns.values()
            if inspect.isfunction(v)
            and v.__module__ == '__main__'
            and v.__qualname__ == v.__name__
        ]
        called = [f for f in functions if any(
            code is f.__code__ and any(isinstance(v, plant) for v in values)
            for code, values in self.rec.arguments)]
        used = bool(called)
        self.add(
            'program displays statistics through a function outside the'
            ' classes',
            used,
            'a module-level function called on plants',
            'never called',
        )
        kinds = [
            k for k in (self.cls(n) for n in ('Flower', 'Tree', 'Seed')) if k
        ]
        samples = [self.instances(k)[0] for k in kinds if self.instances(k)]
        if not used or not samples:
            return

        def any_plant() -> Any:
            """Whether the free function prints something for every
            plant type.
            """
            for function in called:
                try:
                    outputs = [
                        quiet(function, copy.deepcopy(s))[1] for s in samples
                    ]
                except Exception:
                    continue
                if all(outputs):
                    return True, ''
            return (
                False,
                'the function failed or printed nothing for one plant type',
            )
        self.guarded('the statistics function accepts any kind of plant',
                     'output for Flower, Tree and Seed', any_plant)

    def run(self) -> list[ProbeResult]:
        """Run the probes of the exercise and return their results."""
        if self.exercise == 0:
            self.ex0()
            return self.results
        plant = self.plant()
        if plant is None:
            return self.results
        if self.exercise in (1, 3):
            self.registry(plant, 3 if self.exercise == 1 else 5)
        if self.exercise >= 2:
            self.growth(plant)
        if self.exercise >= 3:
            self.constructor(plant)
        if self.exercise >= 4:
            self.security(plant)
        if self.exercise >= 5:
            self.specialized(plant)
        if self.exercise == 6:
            self.analytics(plant)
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
    """Run the student's program, probe the exercise and write the results."""
    source, exercise_arg, metadata = sys.argv[1:]
    exercise = int(exercise_arg)
    imported = io.StringIO()
    if exercise == 0:
        with contextlib.redirect_stdout(imported):
            execute(source, '__claudenette_import__')
    recorder = Recorder(source)
    program = io.StringIO()
    sys.setprofile(recorder)
    try:
        with contextlib.redirect_stdout(program):
            namespace = execute(source, '__main__')
    finally:
        sys.setprofile(None)
    results = Checks(exercise, namespace, recorder, imported.getvalue()).run()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
