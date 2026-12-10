"""Static checks for call me maybe: no model needed.

flake8 (FLAKE8 ERR) and forbidden packages (FORBIDDEN FN) run as prechecks on
src/; pydantic classes, docstrings, private llm_sdk access, the dependencies,
the provided SDK left unchanged, the Makefile and the constrained-decoding
evidence are cases.
"""
import ast
import hashlib
from pathlib import Path
import subprocess
from typing import Dict, List, Tuple, Union

from tests.fly_in.checks import makefile_errors
from tests.python_tools import expression_base, read_tree
from tests.python_tree import run_tree_tool
from utils.ui import print_command_execution
from utils.result_lines import print_check_result

IGNORED = {
    '__pycache__',
    '.mypy_cache',
    '.pytest_cache',
    '.ruff_cache',
    '.venv',
    'venv',
    'env',
    '.tox',
    '.eggs',
    'build',
    'dist',
}
# "dspy (or any similar package) is completely forbidden including pytorch,
# huggingface package, transformers, outlines, etc." Constrained-decoding and
# inference libraries.
FORBIDDEN = {
    'dspy',
    'torch',
    'transformers',
    'huggingface_hub',
    'tokenizers',
    'safetensors',
    'accelerate',
    'outlines',
    'guidance',
    'lmql',
    'jsonformer',
    'vllm',
    'llama_cpp',
    'xgrammar',
    'lmformatenforcer',
    'lm_format_enforcer',
    'sglang',
    'instructor',
    'langchain',
    'llama_index',
    'openai',
    'anthropic',
    'tiktoken',
    'sentencepiece',
}
SDK_PUBLIC = {
    'encode',
    'decode',
    'get_logits_from_input_ids',
    'get_path_to_vocab_file',
    'get_path_to_merges_file',
    'get_path_to_tokenizer_file',
}
SDK_PRIVATE = {'_tokenizer', '_device', '_dtype', '_model_name'}
SDK_INIT_SHA256 = (
    '1638cfe1b23c7166a026e668aecb5be21b79a4d3c18bbf1e40dc09d2a36f2311'
)
PYDANTIC_BASES = {'BaseModel', 'RootModel', 'BaseSettings'}


def source_files(root: Union[str, Path]) -> List[Path]:
    """Python files under src/, relative to the root."""
    root = Path(root)
    base = root / 'src'
    if not base.is_dir():
        return []
    return [
        path.relative_to(root)
        for path in sorted(base.rglob('*.py'))
        if not any(part in IGNORED for part in path.relative_to(root).parts)
    ]


def _imported(node: ast.AST) -> List[str]:
    """Return the module names an import statement names."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and not node.level:
        return [node.module]
    return []


def forbidden_errors(path: Union[str, Path]) -> List[str]:
    """Return the forbidden imports and calls of a file."""
    try:
        tree = read_tree(path)
    except (SyntaxError, UnicodeError, OSError):
        return []
    errors = []
    for node in ast.walk(tree):
        for name in _imported(node):
            top = name.split('.')[0]
            if top in FORBIDDEN:
                errors.append(
                    f'{path}:{getattr(node, "lineno", 0)}: {name} is forbidden'
                    ' (inference or constrained-decoding package)'
                )
                break
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == '__import__' and node.args \
                and isinstance(node.args[0], ast.Constant) \
                and str(node.args[0].value).split('.')[0] in FORBIDDEN:
            errors.append(
                f'{path}:{node.lineno}: __import__({node.args[0].value!r}) is '
                'forbidden'
            )
    return errors


def check_prechecks(paths: List[str], skip_norm: bool = False,
                    skip_fn: bool = False) -> Tuple[bool, bool]:
    """flake8 on src/ (FLAKE8 ERR) and forbidden packages (FORBIDDEN FN)."""
    files = [str(p) for p in source_files(Path('.'))]
    norm_ok = calls_ok = True
    if not skip_norm:
        print_command_execution(
            'flake8 src (every Python file of src/, default configuration)'
        )
        if not files:
            norm_ok, diagnostic = False, 'src/ holds no Python file'
        else:
            try:
                norm_ok, diagnostic = run_tree_tool('flake8', files, files)
            except subprocess.TimeoutExpired:
                norm_ok, diagnostic = False, 'flake8 timed out'
        print_check_result('flake8: OK!' if norm_ok else diagnostic, norm_ok)
        print()
    if not skip_fn:
        print_command_execution('checking src/ imports for forbidden packages')
        errors = [error for path in files for error in forbidden_errors(path)]
        calls_ok = not errors
        print_check_result(
            '\n'.join(errors) if errors else 'imports: OK!', not errors
        )
        print()
    return norm_ok, calls_ok


def _is_exception(cls: ast.ClassDef,
                  classes: Dict[str, ast.ClassDef]) -> bool:
    """Whether a class derives from an exception, directly or not."""
    for base in cls.bases:
        name = expression_base(base)
        if name.endswith(('Error', 'Exception')) or name in (
            'BaseException',
            'Warning',
        ):
            return True
        if name in classes and _is_exception(classes[name], classes):
            return True
    return False


def _is_pydantic(cls: ast.ClassDef, classes: Dict[str, ast.ClassDef],
                 seen: Tuple[str, ...] = ()) -> bool:
    """Whether a class is a pydantic model or dataclass, directly or not."""
    for decorator in cls.decorator_list:
        target = (
            decorator.func if isinstance(decorator, ast.Call) else decorator
        )
        if 'dataclass' in ast.unparse(target) and 'pydantic' in ast.unparse(
            target
        ):
            return True
    for base in cls.bases:
        name = expression_base(base)
        if name in PYDANTIC_BASES:
            return True
        if name in classes and name not in seen and \
                _is_pydantic(classes[name], classes, seen + (name,)):
            return True
    return False


def structure_errors(root: Union[str, Path]) -> List[str]:
    """Pydantic classes, docstrings, no private llm_sdk access."""
    root = Path(root)
    trees = {}
    errors = []
    for relative in source_files(root):
        try:
            trees[relative] = read_tree(root / relative)
        except (SyntaxError, UnicodeError, OSError) as exc:
            errors.append(f'{relative}: {exc}')
    classes = {
        node.name: node
        for tree in trees.values()
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
    }
    # pydantic dataclasses imported by name: from pydantic.dataclasses import
    # dataclass
    for relative, tree in trees.items():
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ClassDef)
                and not _is_pydantic(node, classes)
                and not _is_exception(node, classes)
                and not any(
                    isinstance(d, (ast.Name, ast.Call))
                    and 'dataclass' in ast.unparse(d)
                    and _pydantic_dataclass(tree)
                    for d in node.decorator_list
                )
            ):
                errors.append(
                    f'{relative}:{node.lineno}: class {node.name} does not use'
                    ' pydantic ("All classes must use pydantic for'
                    ' validation")'
                )
            if (
                isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                )
                and ast.get_docstring(node) is None
            ):
                kind = (
                    'class' if isinstance(node, ast.ClassDef) else 'function'
                )
                errors.append(
                    f'{relative}:{node.lineno}: {kind} {node.name} has no'
                    ' docstring'
                )
            line = getattr(node, 'lineno', 0)
            errors += [
                f'{relative}:{line}: {message}' for message in _private(node)
            ]
    return errors


def _pydantic_dataclass(tree: ast.AST) -> bool:
    """Whether a tree imports pydantic's dataclass."""
    return any(
        isinstance(n, ast.ImportFrom)
        and n.module == 'pydantic.dataclasses'
        and any(a.name == 'dataclass' for a in n.names)
        for n in ast.walk(tree)
    )


def _private(node: ast.AST) -> List[str]:
    """Return the private SDK names a node uses."""
    if isinstance(node, ast.Attribute):
        if node.attr in SDK_PRIVATE:
            return [f'{node.attr} is a private attribute of llm_sdk']
        inner = node.value
        if (
            isinstance(inner, ast.Attribute)
            and inner.attr == '_model'
            and node.attr not in SDK_PUBLIC
            and not node.attr.startswith('__')
        ):
            return [
                f'_model.{node.attr} reaches inside llm_sdk (only its public'
                ' methods are allowed)'
            ]
    if (
        isinstance(node, ast.ImportFrom)
        and node.module
        and node.module.startswith('llm_sdk')
    ):
        return [f'{alias.name} is private to llm_sdk' for alias in node.names
                if alias.name.startswith('_')]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in ('getattr', 'setattr')
        and len(node.args) > 1
        and isinstance(node.args[1], ast.Constant)
        and isinstance(node.args[1].value, str)
        and node.args[1].value.startswith('_')
        and not node.args[1].value.startswith('__')
    ):
        return [
            f'{node.func.id}(..., {node.args[1].value!r}) reaches a private'
            ' attribute'
        ]
    return []


def decoding_errors(root: Union[str, Path]) -> List[str]:
    """Static evidence of constrained decoding: the vocabulary and the logits
    are used."""
    text = ' '.join(
        (Path(root) / p).read_text(errors='replace')
        for p in source_files(root)
    )
    errors = []
    if 'get_logits_from_input_ids' not in text:
        errors.append(
            'src/ never calls get_logits_from_input_ids: tokens must be chosen'
            ' from the logits'
        )
    if (
        'get_path_to_vocab_file' not in text
        and 'get_path_to_tokenizer_file' not in text
    ):
        errors.append(
            'src/ never reads the vocabulary (get_path_to_vocab_file):'
            ' constrained decoding needs the token strings'
        )
    return errors


def project_errors(root: Union[str, Path]) -> List[str]:
    """Files the subject requires, dependencies, the provided SDK unchanged,
    Makefile."""
    root = Path(root)
    errors = []
    # README.md and .gitignore are advisory notes, as in every other project.
    for required in ('src/__main__.py', 'pyproject.toml', 'uv.lock'):
        if not (root / required).is_file():
            errors.append(f'{required} is missing')
    project = root / 'pyproject.toml'
    if project.is_file():
        content = project.read_text(errors='replace').lower()
        for package in ('pydantic', 'numpy'):
            if package not in content:
                errors.append(
                    f'pyproject.toml does not list {package} ("install the'
                    ' packages numpy and pydantic using uv")'
                )
    sdks = [p for p in root.rglob('llm_sdk/__init__.py')
            if not any(part in IGNORED for part in p.relative_to(root).parts)]
    if not sdks:
        errors.append(
            'llm_sdk/ is missing ("copy it in the same directory as the one'
            ' src is in")'
        )
    for sdk in sdks:
        if hashlib.sha256(sdk.read_bytes()).hexdigest() != SDK_INIT_SHA256:
            errors.append(
                f'{sdk.relative_to(root)} differs from the provided llm_sdk'
            )
    errors += makefile_errors(root)
    return errors
