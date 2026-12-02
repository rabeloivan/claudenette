"""Static checks and flake8/mypy wrappers shared by the Python modules."""
import ast
import builtins as _builtins
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize

from utils.ui import print_check_result, print_command_execution

# Third-party packages mypy may see: only what Claudenette itself installs for the
# subjects (python-dotenv). Libraries installed on the grading machine (system or
# user site-packages) must not change a verdict.
TYPED = ('dotenv',)
# Pydantic and the typed packages it imports, from .deps/student/ (Module 09). Their
# own sources are type-checked silently: mypy would otherwise report Pydantic's
# internal errors as the student's. typing_extensions stays out: mypy ships its own.
PYDANTIC_TYPED = ('pydantic', 'pydantic_core', 'annotated_types', 'typing_inspection')


def mypy_isolation(directory, student_typed=()):
    """Flags and environment for a mypy run blind to the machine's site-packages.
    student_typed names packages of .deps/student/ mypy may read; they come with a
    generated configuration (last --config-file wins) that silences their errors."""
    from tests.python_libraries import STUDENT
    typed = Path(directory) / 'typed-packages'
    typed.mkdir(exist_ok=True)
    deps = Path(__file__).resolve().parents[1] / '.deps'
    sources = [(deps / name) for name in TYPED] + [(STUDENT / name) for name in student_typed]
    for source in sources:
        if source.is_dir() and not (typed / source.name).exists():
            (typed / source.name).symlink_to(source, target_is_directory=True)
    flags = ['--no-site-packages']
    if student_typed:
        config = Path(directory) / 'claudenette-mypy.ini'
        config.write_text('[mypy]\n\n[mypy-' + ','.join(f'{name}.*' for name in student_typed)
                          + ']\nfollow_imports = silent\n', encoding='utf-8')
        flags += ['--config-file', str(config)]
    return flags, {'MYPYPATH': str(typed), 'PYTHONNOUSERSITE': '1'}


def empty_mypy_config(directory):
    """An explicit configuration with only the [mypy] section: it overrides any
    submission config like os.devnull would, without mypy's "No [mypy] section in
    config file" note in every diagnostic."""
    config = Path(directory) / 'claudenette-mypy-empty.ini'
    config.write_text('[mypy]\n', encoding='utf-8')
    return str(config)


def run_tool(module, paths):
    """Ignore submission config and keep caches and generated files off its tree."""
    with tempfile.TemporaryDirectory(prefix='claudenette-python-check-') as directory:
        root = Path(directory)
        copied = []
        for path in paths:
            target = root / Path(path).name
            shutil.copyfile(path, target)
            copied.append(str(target))
        if module == 'flake8':
            flags = ['--isolated', '--jobs', '1']
        else:
            isolation, extra = mypy_isolation(root)
            flags = ['--config-file', empty_mypy_config(root), '--no-incremental',
                     '--cache-dir', str(root / 'cache'), '--python-version', '3.10',
                     '--follow-imports', 'error', *isolation]
        result = subprocess.run([sys.executable, '-m', module, *flags, *copied],
                                cwd=root, capture_output=True, text=True, timeout=30,
                                env={**os.environ, 'PYTHONPATH': os.pathsep.join(
                                    os.path.abspath(p) for p in sys.path if p),
                                    **(extra if module == 'mypy' else {})})
        return result.returncode == 0, (result.stdout + result.stderr).replace(str(root) + os.sep, '')


CLASS_NAME = re.compile(r'_?[A-Z][A-Za-z0-9]*\Z')
SNAKE = re.compile(r'(_{0,2}[a-z][a-z0-9_]*|_)\Z')
DUNDER = re.compile(r'__[a-z][a-z0-9_]*__\Z')
EXCEPTIONS = {name for name, value in vars(_builtins).items()
              if isinstance(value, type) and issubclass(value, BaseException)}


def read_tree(path):
    with tokenize.open(path) as source:
        return ast.parse(source.read(), filename=str(path))


def is_main_guard(node):
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    test = node.test
    if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
        return False
    sides = [test.left, test.comparators[0]]
    return (any(isinstance(s, ast.Name) and s.id == '__name__' for s in sides)
            and any(isinstance(s, ast.Constant) and s.value == '__main__' for s in sides))


def methods(tree):
    """Function definitions placed directly in a class body."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield item


def hint_errors(tree):
    in_class = set(methods(tree))
    errors = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        args = node.args
        positional = args.posonlyargs + args.args
        static = any(isinstance(d, ast.Name) and d.id == 'staticmethod'
                     for d in node.decorator_list)
        # A static method has no bound first parameter: even one named self needs a hint.
        if node in in_class and not static and positional \
                and positional[0].arg in ('self', 'cls'):
            positional = positional[1:]
        params = positional + args.kwonlyargs + [a for a in (args.vararg, args.kwarg) if a]
        missing = [a.arg for a in params if a.annotation is None]
        if missing:
            errors.append(f'line {node.lineno}: {node.name} lacks type hints for '
                          + ', '.join(missing))
        if node.returns is None:
            errors.append(f'line {node.lineno}: {node.name} lacks a return type hint')
    return errors


def naming_errors(tree):
    errors = []

    def name_ok(name):
        return bool(SNAKE.match(name) or DUNDER.match(name))

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and not CLASS_NAME.match(node.name):
            errors.append(f'line {node.lineno}: class {node.name} is not PascalCase')
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not name_ok(node.name):
                errors.append(f'line {node.lineno}: function {node.name} is not snake_case')
        elif isinstance(node, ast.arg) and not name_ok(node.arg):
            errors.append(f'line {node.lineno}: parameter {node.arg} is not snake_case')
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and not name_ok(node.id):
            errors.append(f'line {node.lineno}: variable {node.id} is not snake_case')
        elif (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
              and not name_ok(node.attr)):
            errors.append(f'line {node.lineno}: attribute {node.attr} is not snake_case')
    return list(dict.fromkeys(errors))


def call_errors(tree, builtins, extra_methods=(), allow_exceptions=False):
    """Calls outside the authorized builtins, the file's own definitions and extra_methods."""
    defined = {n.name for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    allowed = set(builtins) | defined
    if allow_exceptions:
        # Built-in exception types may be raised although no exercise lists them.
        allowed |= EXCEPTIONS
    # self(...)/cls(...) construct the file's own classes from inside methods.
    allowed |= {m.args.args[0].arg for m in methods(tree) if m.args.args}
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value, ast.Name):
                    aliases.setdefault(target.id, set()).add(node.value.id)
        elif (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
              and isinstance(node.value, ast.Name)):
            aliases.setdefault(node.target.id, set()).add(node.value.id)
        elif (isinstance(node, ast.For) and isinstance(node.target, ast.Name)
              and isinstance(node.iter, (ast.Tuple, ast.List))
              and all(isinstance(e, ast.Name) for e in node.iter.elts)):
            # for check in (check_plant, check_water): check()
            aliases.setdefault(node.target.id, set()).update(e.id for e in node.iter.elts)
    for _ in range(len(aliases)):
        allowed.update(alias for alias, values in aliases.items() if values <= allowed)
    # Class attributes bound by assignment (older = staticmethod(check)) are methods too.
    bound = {target.id for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
             for item in node.body if isinstance(item, (ast.Assign, ast.AnnAssign))
             for target in (item.targets if isinstance(item, ast.Assign) else [item.target])
             if isinstance(target, ast.Name)}
    # x.name() is a method call: it is authorized when name is a method (or a nested
    # class, Plant._Stats()) of a class the file defines, not merely any function of the file ('abc'.upper() stays a call
    # to str.upper even when the file defines a function upper()).
    class_methods = {item.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
                     for item in node.body
                     if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef,
                                          ast.ClassDef))}
    allowed_methods = class_methods | bound | set(extra_methods)
    errors = []

    def check_callable(func, line, decorator=False):
        if isinstance(func, ast.Name):
            valid = func.id in allowed
        elif isinstance(func, ast.Attribute):
            valid = func.attr in allowed_methods
        else:
            valid = False
        if not valid:
            shown = '@' + ast.unparse(func) if decorator else ast.unparse(func) + '()'
            errors.append(f'line {line}: unauthorized call {shown}')

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            errors.append(f'line {node.lineno}: imports are not authorized')
        elif isinstance(node, ast.Call):
            check_callable(node.func, node.lineno)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                if not isinstance(decorator, ast.Call):
                    check_callable(target, decorator.lineno, decorator=True)
    return errors


def module_call_errors(tree, builtins, modules, methods):
    """Calls and module members outside the authorized builtins, modules and methods.

    modules maps an importable name to the members usable from it ('*' for all).
    """
    errors = []
    aliases = {}            # local name -> module
    imported = set()        # names bound by "from module import name"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in modules:
                    aliases[alias.asname or alias.name] = alias.name
                else:
                    errors.append(f'line {node.lineno}: import {alias.name} is not authorized')
        elif isinstance(node, ast.ImportFrom):
            allowed = modules.get(node.module or '')
            for alias in node.names:
                if allowed is None or (allowed != '*' and alias.name not in allowed):
                    errors.append(f'line {node.lineno}: from {node.module} import '
                                  f'{alias.name} is not authorized')
                else:
                    imported.add(alias.asname or alias.name)
    defined = {n.name for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    names = set(builtins) | EXCEPTIONS | defined | imported
    methods = set(methods) | defined
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                and node.value.id in aliases:
            allowed = modules[aliases[node.value.id]]
            if allowed != '*' and node.attr not in allowed:
                errors.append(f'line {node.lineno}: {node.value.id}.{node.attr} '
                              'is not authorized')
            continue
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            valid = func.id in names
        elif isinstance(func, ast.Attribute):
            if isinstance(func.value, ast.Name) and func.value.id in aliases:
                continue  # Module members were judged above.
            valid = func.attr in methods
        else:
            valid = False
        if not valid:
            errors.append(f'line {node.lineno}: unauthorized call {ast.unparse(func)}()')
    return list(dict.fromkeys(errors))


def run_prechecks(paths, forbidden_errors, skip_norm=False, skip_fn=False):
    """flake8 (NORM ERR) and authorized calls (FORBIDDEN FN) for a Python entry."""
    norm_ok = calls_ok = True
    if not skip_norm:
        print_command_execution('flake8 ' + ' '.join(paths))
        try:
            norm_ok, diagnostic = run_tool('flake8', paths)
        except subprocess.TimeoutExpired:
            norm_ok, diagnostic = False, 'flake8 timed out'
        print_check_result('flake8: OK!' if norm_ok else diagnostic, norm_ok)
        print()
    if not skip_fn:
        print_command_execution('checking Python authorized calls')
        for path in paths:
            errors = forbidden_errors(path)
            calls_ok = calls_ok and not errors
            print_check_result('\n'.join(errors) if errors else f'{Path(path).name}: OK!', not errors)
        print()
    return norm_ok, calls_ok
