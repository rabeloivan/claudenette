"""Static checks for RAG against the machine: nothing runs, no model needed."""
import ast
from pathlib import Path
import re
import subprocess
from typing import Any, Iterator, List, Union

from tests.python_project import (
    ignored_part,
    makefile_errors,
    missing_readme_sections,
)
from tests.python_tools import expression_base, read_tree
from tests.python_tree import run_tree_tool
from utils.ui import print_command_execution
from utils.result_lines import print_check_result

# Written by the pipeline or provided by the subject: never the student's code,
# and allowed in the working tree ("Do not include large data files, model
# weights, or generated outputs" is about the git repository, which Claudenette
# cannot see).
LOCAL_DATA = ('raw', 'processed', 'output', 'datasets')
MOULINETTE = ('moulinette', 'moulinette-ubuntu', 'moulinette-fedora')
# The subject's models: name -> (base, fields). Extra fields and models are
# allowed.
MODELS = {
    'MinimalSource': (
        'BaseModel',
        ('file_path', 'first_character_index', 'last_character_index'),
    ),
    'UnansweredQuestion': ('BaseModel', ('question_id', 'question')),
    'AnsweredQuestion': ('UnansweredQuestion', ('sources', 'answer')),
    'RagDataset': ('BaseModel', ('rag_questions',)),
    'MinimalSearchResults': (
        'BaseModel',
        ('question_id', 'question', 'retrieved_sources'),
    ),
    'MinimalAnswer': ('MinimalSearchResults', ('answer',)),
    'StudentSearchResults': ('BaseModel', ('search_results', 'k')),
    'StudentSearchResultsAndAnswer': ('BaseModel', ('search_results', 'k')),
}
PYDANTIC_BASES = {'BaseModel', 'RootModel'}


def local_product(parts: tuple[str, ...]) -> bool:
    """A path inside .venv, data/{raw,processed,output,datasets} or a root
    moulinette."""
    if not parts:
        return False
    if parts[0] == '.venv' or (len(parts) == 1 and parts[0] in MOULINETTE):
        return True
    return parts[0] == 'data' and len(parts) > 1 and parts[1] in LOCAL_DATA


def _walk(root: Union[str, Path]) -> Iterator[tuple[Path, tuple[str, ...]]]:
    """Every path below root, pruning .git, caches and the local products."""
    root = Path(root)
    stack = [root]
    while stack:
        directory = stack.pop()
        for path in sorted(directory.iterdir()):
            parts = path.relative_to(root).parts
            if parts[0] == '.git' or local_product(parts):
                continue
            yield path, parts
            if (
                path.is_dir()
                and not path.is_symlink()
                and not ignored_part(path.name)
            ):
                stack.append(path)


def python_files(root: Union[str, Path] = '.') -> List[Path]:
    """The student's Python files: everything outside caches and local
    products."""
    return sorted(path.relative_to(root) for path, parts in _walk(root)
                  if path.suffix == '.py' and path.is_file()
                  and not any(ignored_part(part) for part in parts))


def source_files(root: Union[str, Path] = '.') -> List[Path]:
    """Return the Python files under src/."""
    return [path for path in python_files(root) if path.parts[0] == 'src']


def tree_paths(root: Union[str, Path] = '.') -> List[str]:
    """Turn-in paths for the extra-file check (caches excluded: EXTRA
    FILES)."""
    return [
        path.relative_to(root).as_posix()
        for path, parts in _walk(root)
        if not any(ignored_part(part) for part in parts)
        and path.suffix != '.pyc'
    ]


LAUNCHERS = {
    'run',
    'call',
    'check_call',
    'check_output',
    'Popen',
    'system',
    'popen',
    'getoutput',
    'getstatusoutput',
    'create_subprocess_exec',
    'create_subprocess_shell',
    'execv',
    'execvp',
    'execl',
    'execlp',
    'spawnv',
    'spawnl',
    'startfile',
}
MOULINETTE_WORD = re.compile(r'(^|[/\s])moulinette(-ubuntu|-fedora)?(\s|$)')


def moulinette_errors(path: Union[str, Path]) -> List[str]:
    """'Your solution must never import or call the moulinette'.

    An import of a moulinette module, or the moulinette named in the arguments
    of a process launcher (subprocess, os.system, os.exec*, asyncio
    subprocesses).
    """
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    errors: List[str] = []
    node: Any
    for node in ast.walk(tree):
        names: List[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        if any(name.split('.')[0] == 'moulinette' for name in names):
            errors.append(f'{path}:{node.lineno}: imports the moulinette')
        if (
            isinstance(node, ast.Call)
            and expression_base(node.func) in LAUNCHERS
        ):
            texts = [
                n.value
                for argument in node.args
                for n in ast.walk(argument)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            ]
            if any(MOULINETTE_WORD.search(text) for text in texts):
                errors.append(f'{path}:{node.lineno}: runs the moulinette')
    return errors


def check_prechecks(paths: list[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> tuple[bool, bool]:
    """flake8 on every Python file (FLAKE8 ERR); the moulinette never used
    (FORBIDDEN FN)."""
    files = [str(p) for p in python_files(Path('.'))]
    norm_ok = calls_ok = True
    if not skip_norm:
        print_command_execution(
            'flake8 . (every Python file except data/ and .venv, '
            'default configuration)'
        )
        if not files:
            norm_ok, diagnostic = False, 'no Python file in the repository'
        else:
            try:
                norm_ok, diagnostic = run_tree_tool('flake8', files, files)
            except subprocess.TimeoutExpired:
                norm_ok, diagnostic = False, 'flake8 timed out'
        print_check_result('flake8: OK!' if norm_ok else diagnostic, norm_ok)
        print()
    if not skip_fn:
        print_command_execution(
            'checking that no Python file imports or runs the moulinette'
        )
        errors = [error for path in files for error in moulinette_errors(path)]
        calls_ok = not errors
        print_check_result(
            '\n'.join(errors) if errors else 'moulinette never used: OK!',
            not errors,
        )
        print()
    return norm_ok, calls_ok


def _fields(cls: ast.ClassDef) -> set[str]:
    """Return the field names a class body declares."""
    names = set()
    for statement in cls.body:
        if isinstance(statement, ast.AnnAssign) and isinstance(
            statement.target, ast.Name
        ):
            names.add(statement.target.id)
    return names


def model_errors(root: Union[str, Path]) -> List[str]:
    """The subject's eight pydantic models, with their fields and
    inheritance."""
    classes: dict[str, ast.ClassDef] = {}
    for relative in python_files(root):
        try:
            tree = read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes.setdefault(node.name, node)

    def pydantic(name: str, seen: tuple[str, ...] = ()) -> bool:
        """Whether a class is a pydantic model, directly or not."""
        cls = classes.get(name)
        if cls is None:
            return False
        for base in cls.bases:
            base_name = expression_base(base)
            if base_name in PYDANTIC_BASES or (
                base_name not in seen and pydantic(base_name, seen + (name,))
            ):
                return True
        return False

    def all_fields(name: str, seen: tuple[str, ...] = ()) -> set[str]:
        """Return a class's fields, inherited ones included."""
        cls = classes.get(name)
        if cls is None:
            return set()
        names = _fields(cls)
        for base in cls.bases:
            base_name = expression_base(base)
            if base_name not in seen:
                names |= all_fields(base_name, seen + (name,))
        return names

    errors = []
    for name, (parent, fields) in MODELS.items():
        if name not in classes:
            errors.append(f'no {name} model')
            continue
        if not pydantic(name):
            errors.append(f'{name} is not a pydantic model')
        if parent != 'BaseModel' and parent not in {
            expression_base(b) for b in classes[name].bases
        }:
            errors.append(f'{name} does not extend {parent}')
        absent = [field for field in fields if field not in all_fields(name)]
        if absent:
            errors.append(f'{name} lacks ' + ', '.join(absent))
    return errors


def _imports(root: Union[str, Path], files: list[Path]) -> set[str]:
    """Return the top-level modules the files import."""
    names = set()
    for relative in files:
        try:
            tree = read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {alias.name.split('.')[0] for alias in node.names}
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and not node.level
            ):
                names.add(node.module.split('.')[0])
    return names


def project_errors(root: Union[str, Path]) -> List[str]:
    """Layout, Fire and tqdm used and declared, the Makefile rules."""
    root = Path(root)
    errors = []
    for required in ('src/__main__.py', 'pyproject.toml', 'uv.lock'):
        if not (root / required).is_file():
            errors.append(f'{required} is missing')
    imported = _imports(root, source_files(root))
    project = root / 'pyproject.toml'
    declared = (
        project.read_text(errors='replace').lower()
        if project.is_file()
        else ''
    )
    for package, why in (('fire', 'a CLI built with Python Fire'),
                         ('tqdm', 'progress bars (tqdm)')):
        if package not in imported:
            errors.append(f'src/ never imports {package} ({why})')
        if not re.search(rf'["\']{package}\b', declared):
            errors.append(f'pyproject.toml does not list {package}')
    errors += makefile_errors(root)
    return errors


README_SECTIONS = (
    'System architecture',
    'Chunking strategy',
    'Retrieval method',
    'Performance analysis',
    'Design decisions',
    'Challenges faced',
    'Example usage',
)


def readme_section_notes(root: Union[str, Path] = '.') -> List[str]:
    """The project's extra README sections (advisory, like every README
    rule)."""
    return missing_readme_sections(README_SECTIONS, root)
