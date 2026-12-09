"""Static checks for Code Nexus: imports, the class architecture and its
signatures."""
import ast
from pathlib import Path
import re
from typing import Any, Collection, Optional, Sequence, Union

from tests.python_tools import hint_errors, read_tree, run_prechecks, run_tool

__all__ = [
    'run_tool',
    'structure_errors',
    'forbidden_errors',
    'check_prechecks',
    'FILES',
    'exercise_of',
    'mypy_verdict',
]

FILES = ('data_processor', 'data_stream', 'data_pipeline')
# "Authorized imports: abc and typing"; every builtin and standard type is
# allowed.
IMPORTS = {'abc', 'typing'}
SUBCLASSES = {'NumericProcessor': {'int', 'float', 'list'},
              'TextProcessor': {'str', 'list'},
              'LogProcessor': {'dict', 'str', 'list'}}
ANY = {'Any', 'typing.Any'}
MYPY_ERROR = re.compile(r'^[^:]+:(\d+): error: .*\[([a-z-]+)\]$')


def exercise_of(path: Union[str, Path]) -> int:
    """Return the exercise number of a file."""
    return FILES.index(Path(path).stem)


def forbidden_errors(path: Union[str, Path]) -> list[str]:
    """Return the forbidden constructs of a file."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []  # Syntax is diagnosed by the structural/flake8 checks.
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            errors += [f'line {node.lineno}: import {a.name} is not authorized'
                       for a in node.names if a.name not in IMPORTS]
        elif isinstance(node, ast.ImportFrom) and node.module not in IMPORTS:
            errors.append(
                f'line {node.lineno}: from {node.module} import is not'
                ' authorized'
            )
    return errors


def _text(node: Optional[ast.AST]) -> str:
    """Return a node as compact source, without typing prefixes."""
    return (
        ast.unparse(node).replace('typing.', '').replace(' ', '')
        if node
        else ''
    )


def _aliases(tree: ast.AST) -> dict[str, str]:
    """Type aliases the file defines (module or class level): name ->
    annotation text. `Accepted = int | float`, `Accepted: TypeAlias = ...` and
    `type Accepted = ...`."""
    aliases: dict[str, str] = {}
    node: Any
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            aliases[node.targets[0].id] = _text(node.value)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
            and _text(node.annotation).endswith('TypeAlias')
        ):
            aliases[node.target.id] = _text(node.value)
        elif type(node).__name__ == 'TypeAlias':  # Python 3.12 `type X = ...`
            aliases[node.name.id] = _text(node.value)
    return aliases


def _resolved(annotation: str, aliases: dict[str, str]) -> str:
    """The annotation with aliases (dotted, quoted or not) replaced by what
    they name."""
    text = annotation.strip('\'"')
    for _ in range(5):
        expanded = re.sub(
            r'[A-Za-z_][A-Za-z0-9_.]*',
            lambda m: aliases.get(m.group(0).split('.')[-1], m.group(0)),
            text,
        )
        if expanded == text:
            break
        text = expanded.replace("'", '').replace('"', '')
    return text


def _method(cls: ast.ClassDef, name: str) -> Optional[ast.FunctionDef]:
    """Return a method of a class, or None."""
    return next(
        (
            n
            for n in cls.body
            if isinstance(n, ast.FunctionDef) and n.name == name
        ),
        None,
    )


def _signature(
    method: ast.FunctionDef,
    params: Sequence[tuple[str, Optional[Collection[str]]]],
    returns: Any,
) -> bool:
    """params: [(name, allowed annotation texts or None for any)] after
    self."""
    args = method.args.posonlyargs + method.args.args
    actual = args[1:]
    if [a.arg for a in actual] != [p for p, _ in params]:
        return False
    for argument, (_, allowed) in zip(actual, params):
        if allowed is not None and _text(argument.annotation) not in allowed:
            return False
    return _text(method.returns) in returns


def structure_errors(path: Union[str, Path]) -> list[str]:
    """Return what the subject requires of the file's structure but is
    missing.
    """
    exercise = exercise_of(path)
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [str(exc)]
    errors = []
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    base = classes.get('DataProcessor')
    if base is None:
        return ['the file must define DataProcessor'] + hint_errors(tree)
    if not any(_text(b) in ('ABC', 'abc.ABC') for b in base.bases):
        errors.append('DataProcessor must inherit from ABC')
    expected = {'validate': ([('data', ANY)], {'bool'}),
                'ingest': ([('data', ANY)], {'None'}),
                'output': ([], {'tuple[int,str]', 'Tuple[int,str]'})}
    for name, (params, returns) in expected.items():
        method = _method(base, name)
        if method is None or not _signature(method, params, returns):
            shown = {'validate': 'validate(self, data: Any) -> bool',
                     'ingest': 'ingest(self, data: Any) -> None',
                     'output': 'output(self) -> tuple[int, str]'}[name]
            errors.append(f'DataProcessor must define {shown}')
    for name, types in SUBCLASSES.items():
        cls = classes.get(name)
        if cls is None:
            errors.append(f'the file must define {name}(DataProcessor)')
            continue
        if not any(_text(b) == 'DataProcessor' for b in cls.bases):
            errors.append(f'{name} must inherit from DataProcessor')
        validate = _method(cls, 'validate')
        if validate is None or not _signature(
            validate, [('data', ANY)], {'bool'}
        ):
            errors.append(
                f'{name} must override validate(self, data: Any) -> bool'
            )
        ingest = _method(cls, 'ingest')
        if ingest is None or len(ingest.args.args) != 2:
            errors.append(f'{name} must override ingest(self, data)')
        else:
            annotation = _resolved(
                _text(ingest.args.args[1].annotation), _aliases(tree)
            )
            named = set(re.findall(r'[A-Za-z_]+', annotation))
            if (
                annotation in ANY
                or not types <= named
                or _text(ingest.returns) != 'None'
            ):
                errors.append(f'{name}.ingest must declare the accepted types '
                              f'({", ".join(sorted(types))}) and return None')
    if exercise >= 1:
        stream = classes.get('DataStream')
        methods = {
            'register_processor': ([('proc', {'DataProcessor'})], {'None'}),
            'process_stream': (
                [('stream', {'list[Any]', 'List[Any]'})],
                {'None'},
            ),
            'print_processors_stats': ([], {'None'}),
        }
        if exercise == 2:
            methods['output_pipeline'] = (
                [('nb', {'int'}), ('plugin', {'ExportPlugin'})],
                {'None'},
            )
        if stream is None:
            errors.append('the file must define DataStream')
        else:
            for name, (params, returns) in methods.items():
                method = _method(stream, name)
                if method is None or not _signature(method, params, returns):
                    errors.append(
                        f'DataStream must define {name} with the subject'
                        ' signature'
                    )
    if exercise == 2:
        plugin = classes.get('ExportPlugin')
        if plugin is None or not any(
            _text(b) == 'Protocol' for b in plugin.bases
        ):
            errors.append('ExportPlugin must inherit from Protocol')
        else:
            method = _method(plugin, 'process_output')
            if method is None or not _signature(
                method, [('data', {'list[tuple[int,str]]'})], {'None'}
            ):
                errors.append(
                    'ExportPlugin must define '
                    'process_output(self, data: list[tuple[int, str]]) -> None'
                )
        exporters = [n for n, c in classes.items() if n != 'ExportPlugin'
                     and _method(c, 'process_output')]
        if len(exporters) < 2:
            errors.append('ex2 needs at least a CSV and a JSON export plugin')
    return errors + hint_errors(tree)


def mypy_verdict(ok: bool, diagnostic: str,
                 path: Union[str, Path]) -> tuple[bool, str]:
    """The deliberate invalid ingest() call leaves an [arg-type] error, and
    only that."""
    if ok:
        return ok, diagnostic
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except OSError:
        return ok, diagnostic
    errors = [
        MYPY_ERROR.match(line)
        for line in diagnostic.splitlines()
        if ': error: ' in line
    ]
    unexpected = [m for m in errors if m is None or m.group(2) != 'arg-type'
                  or '.ingest(' not in lines[int(m.group(1)) - 1]]
    if errors and not unexpected:
        return True, ''
    return False, diagnostic


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """Run flake8 and the forbidden-construct check on the files."""
    return run_prechecks(paths, forbidden_errors, skip_norm, skip_fn)
