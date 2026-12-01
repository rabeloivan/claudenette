"""Static checks for Code Cultivation: authorized calls, hints, naming, structure."""
import ast
from pathlib import Path

from tests.python_tools import (call_errors, hint_errors, is_main_guard, naming_errors,
                                read_tree, run_prechecks, run_tool)

__all__ = ['run_tool', 'structure_errors', 'forbidden_errors', 'check_prechecks',
           'AUTHORIZED', 'exercise_of']

FILES = ('ft_garden_intro', 'ft_garden_data', 'ft_plant_growth', 'ft_plant_factory',
         'ft_garden_security', 'ft_plant_types', 'ft_garden_analytics')
_GROWTH = {'print', 'range', 'round'}
AUTHORIZED = (
    {'print'}, {'print'}, _GROWTH, _GROWTH, _GROWTH, _GROWTH | {'super'},
    _GROWTH | {'super', 'staticmethod', 'classmethod'},
)
# The general instructions allow capitalize() although no exercise lists it.
ALLOWED_METHODS = {'capitalize'}
SUBCLASSES = {5: ('Flower', 'Tree', 'Vegetable'), 6: ('Flower', 'Tree', 'Vegetable', 'Seed')}


def exercise_of(path):
    return FILES.index(Path(path).stem)


def _mangled(name):
    return name.startswith('__') and not name.endswith('__')


def _mangling_errors(tree):
    errors = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Attribute):
            names = [node.attr]
        elif isinstance(node, ast.Name):
            names = [node.id]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        for name in names:
            if _mangled(name):
                errors.append(f'line {node.lineno}: {name} uses name mangling; '
                              'the subject requires the protected single underscore')
    return list(dict.fromkeys(errors))


def _super_errors(tree, exercise):
    errors = []
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    for name in SUBCLASSES.get(exercise, ()):
        node = classes.get(name)
        if node is None:
            continue  # Absence is reported by the behavioral checks.
        uses_super = any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                         and call.func.id == 'super' for call in ast.walk(node))
        if not uses_super:
            errors.append(f'line {node.lineno}: {name} never calls its parent through super()')
    return errors


def structure_errors(path):
    """Subject structure that is visible in the source itself."""
    exercise = exercise_of(path)
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError) as exc:
        return [str(exc)]
    errors = []
    if exercise == 0 and not any(is_main_guard(node) for node in tree.body):
        errors.append('ex0 must use the if __name__ == "__main__": pattern')
    if exercise >= 1 and not any(isinstance(n, ast.ClassDef) and n.name == 'Plant'
                                 for n in tree.body):
        errors.append('the file must define a Plant class')
    if exercise == 6 and not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                                 for n in tree.body):
        errors.append('ex6 needs a statistics function outside every class')
    errors += hint_errors(tree)
    errors += naming_errors(tree)
    if exercise >= 4:
        errors += _mangling_errors(tree)
    errors += _super_errors(tree, exercise)
    return errors


def forbidden_errors(path):
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []  # Syntax is diagnosed by the structural/flake8 checks.
    return call_errors(tree, AUTHORIZED[exercise_of(path)], ALLOWED_METHODS)


def check_prechecks(paths, skip_norm=False, skip_fn=False):
    return run_prechecks(paths, forbidden_errors, skip_norm, skip_fn)
