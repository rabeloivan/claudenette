"""Static checks: project files, the subject's models, forbidden libraries, API
keys."""
import ast
import json
from pathlib import Path
import re
from typing import Any, Union

from tests.python_project import ignored_part
from tests.treenity.build import tracked_files

# The subject prints these five models; every field listed must be there.
MODELS = {
    'StepMetrics': (
        'step',
        'input_tokens',
        'output_tokens',
        'request_time_ms',
        'timestamp',
        'api_url',
        'model_name',
        'llm_output',
        'sandbox_input',
        'sandbox_output',
        'retries',
    ),
    'SolutionOutput': (
        'task_id',
        'benchmark',
        'success',
        'solution',
        'iterations',
        'total_requests',
        'total_input_tokens',
        'total_output_tokens',
        'total_time_seconds',
        'steps',
        'system_prompt',
        'error',
        'timestamp',
    ),
    'SandboxConfig': (
        'authorized_imports',
        'allowed_directories',
        'max_execution_time_seconds',
        'max_memory_mb',
    ),
    'MBPPTaskInput': (
        'task_id',
        'task_definition',
        'function_definition',
        'test_imports',
        'test_list',
    ),
    'SWEBenchTaskInput': (
        'instance_id',
        'problem_statement',
        'docker_image',
        'eval_script',
        'hints_text',
        'repo',
    ),
}
# "You must not use any library that re-implements agent orchestration logic
# (e.g., llama-index, smolagents, langgraph, crewai, autogen)"; "No external
# packages like RestrictedPython are allowed".
FORBIDDEN_IMPORTS = {
    'llama_index': 'llama-index',
    'smolagents': 'smolagents',
    'langgraph': 'langgraph',
    'crewai': 'crewai',
    'autogen': 'autogen',
    'autogen_agentchat': 'autogen',
    'autogen_core': 'autogen',
    'RestrictedPython': 'RestrictedPython',
}
FORBIDDEN_PACKAGES = {
    'llama-index': 'llama-index',
    'llama_index': 'llama-index',
    'smolagents': 'smolagents',
    'langgraph': 'langgraph',
    'crewai': 'crewai',
    'autogen': 'autogen',
    'pyautogen': 'autogen',
    'autogen-agentchat': 'autogen',
    'ag2': 'autogen',
    'restrictedpython': 'RestrictedPython',
}
# Distinctive prefixes of the listed providers' keys, followed by a key-length
# body.
KEY_PATTERNS = (
    ('OpenRouter', r'sk-or-v1-[0-9a-f]{40,}'),
    ('Anthropic', r'sk-ant-[A-Za-z0-9_\-]{30,}'),
    ('OpenAI', r'sk-proj-[A-Za-z0-9_\-]{30,}'),
    ('Groq', r'gsk_[A-Za-z0-9]{40,}'),
    ('Google AI Studio', r'AIza[0-9A-Za-z_\-]{35}'),
    ('Hugging Face', r'hf_[A-Za-z0-9]{30,}'),
    ('Perplexity', r'pplx-[A-Za-z0-9]{40,}'),
    ('Fireworks', r'fw_[A-Za-z0-9]{20,}'),
)
KEY_RE = re.compile(
    '|'.join(f'(?P<k{i}>{p})' for i, (_, p) in enumerate(KEY_PATTERNS))
)
REQUIRED_FILES = (
    'pyproject.toml',
    'uv.lock',
    'mcp_tools_mbpp.py',
    'mcp_tools_swebench.py',
)
README_SECTIONS = ('System architecture', 'Agent loop', 'Sandbox design',
                   'Tool implementation', 'Benchmark results')


def files(root: Union[str, Path]) -> Any:
    """The repository's files, without virtual environments and caches."""
    out = []
    for relative in tracked_files(root):
        parts = Path(relative).parts
        if any(
            ignored_part(p) or p in ('.venv', 'node_modules') for p in parts
        ):
            continue
        out.append(relative)
    return out


def python_files(root: Union[str, Path]) -> Any:
    """Return the Python files of the project."""
    return [f for f in files(root) if f.endswith('.py')]


def _parse(path: Path) -> Any:
    """Parse a Python file; return None when it does not parse."""
    try:
        return ast.parse(
            Path(path).read_text(encoding='utf-8', errors='replace')
        )
    except (SyntaxError, ValueError, OSError):
        return None


def model_fields(root: Union[str, Path]) -> Any:
    """{model name: set of field names} for every class named like a subject
    model."""
    found: dict[str, Any] = {}
    for relative in python_files(root):
        tree = _parse(Path(root) / relative)
        for node in ast.walk(tree) if tree else ():
            if isinstance(node, ast.ClassDef) and node.name in MODELS:
                names = {
                    item.target.id
                    for item in node.body
                    if isinstance(item, ast.AnnAssign)
                    and isinstance(item.target, ast.Name)
                }
                found.setdefault(node.name, set()).update(names)
    return found


def model_errors(root: Union[str, Path]) -> Any:
    """Return the subject's models that are missing or lack a field."""
    found = model_fields(root)
    errors = []
    for name, fields in MODELS.items():
        if name not in found:
            errors.append(f'no class {name}')
            continue
        missing = [f for f in fields if f not in found[name]]
        if missing:
            errors.append(f'{name} lacks {", ".join(missing)}')
    return errors


def forbidden_imports(root: Union[str, Path]) -> list[str]:
    """Return the imports of libraries the subject forbids."""
    hits: list[str] = []
    for relative in python_files(root):
        tree = _parse(Path(root) / relative)
        node: Any
        for node in ast.walk(tree) if tree else ():
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and not node.level
            ):
                names = [node.module]
            for name in names:
                top = name.split('.')[0]
                if top in FORBIDDEN_IMPORTS:
                    hits.append(f'{relative}:{node.lineno} imports {name} '
                                f'({FORBIDDEN_IMPORTS[top]})')
    return hits


def _declared(text: str) -> Any:
    """Package names written as dependency strings in pyproject.toml."""
    return {
        re.split(r'[\s\[<>=!~;@]', m)[0].lower().replace('_', '-')
        for m in re.findall(
            r'["\']\s*([A-Za-z0-9][A-Za-z0-9._\-]*[^"\']*)["\']', text
        )
    }


def forbidden_dependencies(root: Union[str, Path]) -> Any:
    """Return the forbidden libraries pyproject.toml declares."""
    project = Path(root) / 'pyproject.toml'
    if not project.is_file():
        return []
    declared = _declared(project.read_text(errors='replace'))
    return sorted(
        {FORBIDDEN_PACKAGES[d] for d in declared if d in FORBIDDEN_PACKAGES}
    )


def locked_forbidden(root: Union[str, Path]) -> Any:
    """Return the forbidden libraries uv.lock pins."""
    lock = Path(root) / 'uv.lock'
    if not lock.is_file():
        return []
    names = {
        n.lower().replace('_', '-')
        for n in re.findall(
            r'^name\s*=\s*"([^"]+)"', lock.read_text(errors='replace'), re.M
        )
    }
    return sorted(
        {FORBIDDEN_PACKAGES[n] for n in names if n in FORBIDDEN_PACKAGES}
    )


def _satisfies(version: tuple[int, ...], clause: str) -> bool:
    """Whether a version satisfies one specifier clause."""
    match = re.match(r'(~=|===|==|!=|<=|>=|<|>)\s*([\d.*]+)', clause)
    if not match:
        return True
    op, raw = match.groups()
    digits = [int(d) for d in re.findall(r'\d+', raw)]
    if raw.endswith('*'):
        same = list(version[:len(digits)]) == digits
        return (
            same if op in ('==', '===') else (not same if op == '!=' else True)
        )
    bound = tuple(digits + [0] * (3 - len(digits)))[:3]
    if op in ('==', '==='):
        return version[:len(digits)] == tuple(digits)
    if op == '~=':
        return version >= bound and version[: len(digits) - 1] == tuple(
            digits[:-1]
        )
    return {
        '!=': version != bound,
        '<=': version <= bound,
        '>=': version >= bound,
        '<': version < bound,
        '>': version > bound,
    }[op]


def admits_310(spec: str) -> bool:
    """Whether some Python 3.10.x satisfies a requires-python specifier set."""
    clauses = [c.strip() for c in spec.split(',') if c.strip()]
    return any(
        all(_satisfies((3, 10, patch), c) for c in clauses)
        for patch in range(30)
    )


def requires_python(root: Union[str, Path]) -> Any:
    """Return the requires-python specifier of pyproject.toml, if any."""
    project = Path(root) / 'pyproject.toml'
    if not project.is_file():
        return None
    match = re.search(r'^\s*requires-python\s*=\s*["\']([^"\']+)["\']',
                      project.read_text(errors='replace'), re.M)
    return match.group(1) if match else ''


def api_keys(root: Union[str, Path]) -> Any:
    """[(provider, masked key, file, line)] for every key-shaped string in the
    repository."""
    hits = []
    for relative in files(root):
        path = Path(root) / relative
        try:
            if path.stat().st_size > 2_000_000:
                continue
            text = path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for match in KEY_RE.finditer(line):
                index = int((match.lastgroup or '')[1:])
                key = match.group(0)
                hits.append(
                    (
                        KEY_PATTERNS[index][0],
                        key[:8] + '…' + f'({len(key)} chars)',
                        relative,
                        number,
                    )
                )
    return hits


def readme_missing_sections(root: Union[str, Path]) -> Any:
    """Return the README sections the subject asks for that are missing."""
    readme = Path(root) / 'README.md'
    if not readme.is_file():
        return None
    text = readme.read_text(errors='replace').lower()
    headings = ' '.join(re.findall(r'^\s*#+\s*(.+)$', text, re.M))
    return [s for s in README_SECTIONS if s.lower() not in headings]


SANDBOX_FIELDS: dict[str, Union[type, tuple[type, ...]]] = {
    'authorized_imports': list,
    'allowed_directories': list,
    'max_execution_time_seconds': (int, float),
    'max_memory_mb': (int, float),
}


def sandbox_configs(root: Union[str, Path]) -> Any:
    """Tracked JSON files that are a SandboxConfig ("Configuration files for
    sandbox and models"): an object with at least one of its fields, each of
    the right type."""
    found = []
    for relative in files(root):
        if not relative.endswith('.json'):
            continue
        try:
            data = json.loads(
                (Path(root) / relative).read_text(errors='replace')
            )
        except (ValueError, OSError):
            continue
        if not isinstance(data, dict):
            continue
        present = [k for k in SANDBOX_FIELDS if k in data]
        if (
            present
            and all(
                isinstance(data[k], SANDBOX_FIELDS[k])
                and not isinstance(data[k], bool)
                for k in present
            )
            and all(
                isinstance(x, str)
                for k in ('authorized_imports', 'allowed_directories')
                if k in data
                for x in data[k]
            )
        ):
            found.append(relative)
    return found
