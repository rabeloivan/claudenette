"""Static checks for Data Quest: imports, introduced structures, hints, required syntax."""
import ast
from pathlib import Path

from tests.python_tools import (hint_errors, module_call_errors, read_tree, run_prechecks,
                                run_tool)

__all__ = ['run_tool', 'structure_errors', 'forbidden_errors', 'check_prechecks',
           'FILES', 'exercise_of', 'RUNS']

FILES = ('ft_command_quest', 'ft_score_analytics', 'ft_coordinate_system',
         'ft_achievement_tracker', 'ft_inventory_system', 'ft_data_stream',
         'ft_data_alchemist')
# "The following standard types are allowed, along with all their associated
# methods and constructors: str, int, float."
ALWAYS = {'str', 'int', 'float'}
BUILTINS = (
    {'len', 'print'}, {'len', 'sum', 'max', 'min', 'print'}, {'input', 'round', 'print'},
    {'len', 'print', 'set'}, {'len', 'print', 'sum', 'list', 'round'},
    {'next', 'range', 'len', 'print'}, {'print', 'len', 'sum', 'round'},
)
# Authorized modules and the names usable from each ('*' = all of random.*).
MODULES = (
    {'sys': {'argv'}}, {'sys': {'argv'}}, {'math': {'sqrt'}}, {'random': '*'},
    {'sys': {'argv'}}, {'random': '*', 'typing': {'Generator'}}, {'random': '*'},
)


def _public(kind):
    return {name for name in dir(kind) if not name.startswith('_')}


# Each structure and all its methods once an exercise introduces it: lists in
# ex0, tuples in ex2, sets in ex3, dictionaries in ex4, generators in ex5.
_INTRODUCED = ((0, list), (2, tuple), (3, set), (4, dict))
_GENERATOR = {'send', 'throw', 'close'}


def allowed_methods(exercise):
    names = _public(str) | _public(int) | _public(float)
    for start, kind in _INTRODUCED:
        if exercise >= start:
            names |= _public(kind)
    if exercise >= 5:
        names |= _GENERATOR
    return names


# Program runs (argv, stdin) for the plain no-crash execution of each exercise.
RUNS: tuple[tuple[list[str], str], ...] = (
    ([], ''), (['1500', '2300', '1800', '2100', '1950'], ''), ([], '1,2,3\n4,5,6\n'),
    ([], ''), (['sword:1', 'potion:5', 'shield:2', 'armor:3', 'helmet:1', 'sword:2',
                'hello', 'key:value'], ''), ([], ''), ([], ''),
)


def exercise_of(path):
    return FILES.index(Path(path).stem)


def forbidden_errors(path):
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []  # Syntax is diagnosed by the structural/flake8 checks.
    exercise = exercise_of(path)
    return module_call_errors(tree, BUILTINS[exercise] | ALWAYS, MODULES[exercise],
                              allowed_methods(exercise))


def _uses(tree, method, operator):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in (method, method + '_update'):
            return True
        if isinstance(node, (ast.BinOp, ast.AugAssign)) and isinstance(node.op, operator):
            return True
    return False


def _single_line_errors(tree, source_lines):
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp)) \
                and node.end_lineno != node.lineno:
            # "Each comprehension should be on a single line (unless it
            # exceeds the line size)": flake8's 79 columns.
            indent = len(source_lines[node.lineno - 1]) - len(source_lines[node.lineno - 1].lstrip())
            if indent + len(ast.unparse(node)) <= 79:
                errors.append(f'line {node.lineno}: a comprehension that fits in 79 columns '
                              'must be on a single line')
    return errors


def structure_errors(path):
    exercise = exercise_of(path)
    try:
        tree = read_tree(path)
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [str(exc)]
    errors = []
    functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    required = {2: ('get_player_pos',), 3: ('gen_player_achievements',),
                5: ('gen_event', 'consume_event')}.get(exercise, ())
    errors += [f'the file must define {name}()' for name in required if name not in functions]
    if exercise == 1 and not any(isinstance(n, ast.Try) and n.handlers for n in ast.walk(tree)):
        errors.append('ex1 must handle invalid scores with try/except')
    if exercise == 3:
        for label, method, operator in (('union', 'union', ast.BitOr),
                                        ('intersection', 'intersection', ast.BitAnd),
                                        ('difference', 'difference', ast.Sub)):
            if not _uses(tree, method, operator):
                errors.append(f'ex3 must use a set {label}')
    if exercise == 4 and not any(isinstance(n, (ast.Dict, ast.DictComp)) for n in ast.walk(tree)):
        errors.append('ex4 must store the inventory in a dictionary')
    if exercise == 5:
        generators = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                      and any(isinstance(y, (ast.Yield, ast.YieldFrom)) for y in ast.walk(n))}
        errors += [f'{name}() must be a generator using yield' for name in required
                   if name in functions and name not in generators]
        if not any(isinstance(n, ast.For) and isinstance(n.iter, ast.Call)
                   and isinstance(n.iter.func, ast.Name) and n.iter.func.id == 'consume_event'
                   for n in ast.walk(tree)):
            errors.append('consume_event() must be used directly in a for .. in loop')
    if exercise == 6:
        lists = sum(isinstance(n, ast.ListComp) for n in ast.walk(tree))
        dicts = sum(isinstance(n, ast.DictComp) for n in ast.walk(tree))
        if lists < 2:
            errors.append(f'ex6 needs two list comprehensions, found {lists}')
        if dicts < 2:
            errors.append(f'ex6 needs two dictionary comprehensions, found {dicts}')
        errors += _single_line_errors(tree, lines)
    errors += hint_errors(tree)
    return errors


def check_prechecks(paths, skip_norm=False, skip_fn=False):
    return run_prechecks(paths, forbidden_errors, skip_norm, skip_fn)
