"""The Agent Smith entries: project, MCP tools, sandbox, MBPP agent, benchmark
report.

Everything runs locally without keys or network: the MCP servers against a
scratch git repository, the sandbox with Claudenette's own configuration, the
agent against a scripted OpenAI-compatible server on 127.0.0.1. Real MBPP and
SWE-bench solving (free-tier LLMs, SWE-bench Docker images) is out of reach and
never graded.
"""
from pathlib import Path
from typing import Any

from tests.case_kit import Cases, report_entry
from utils.ui import print_command_execution, print_test_section

from . import checks
from .agent_cases import grade_agent
from .benchmark import grade_benchmark
from .mcp_cases import grade_mcp
from .sandbox_cases import grade_sandbox


# ---------------------------------------------------------------- project

def _project(root: Path) -> Any:
    """Grade the project files, models, forbidden libraries and API keys."""
    cases = Cases()
    print_command_execution(
        "the project files, the subject's models, forbidden libraries "
        'and API keys'
    )
    print_test_section('Project')
    missing = [f for f in checks.REQUIRED_FILES if not (root / f).is_file()]
    cases.check(
        not missing,
        'pyproject.toml, uv.lock and both MCP tool files at the root',
        ', '.join(checks.REQUIRED_FILES),
        'missing: ' + ', '.join(missing),
        title='Files',
        value='present',
    )
    configs = checks.sandbox_configs(root)
    cases.check(
        bool(configs),
        'a sandbox configuration file (JSON, SandboxConfig fields)',
        'a JSON file with authorized_imports, allowed_directories, ...',
        'no JSON file in the repository is a SandboxConfig',
        title='Sandbox config',
        value=configs[0] if configs else '',
    )
    spec = checks.requires_python(root)
    if spec is not None:
        cases.check(
            bool(spec) and checks.admits_310(spec),
            'requires-python admits Python 3.10 ("You must use Python 3.10")',
            'a requires-python that 3.10 satisfies',
            f'requires-python = "{spec}"' if spec else 'no requires-python',
            title='Python',
            value=spec,
        )

    print_test_section('Models')
    errors = checks.model_errors(root)
    cases.check(
        not errors,
        "the subject's five models with every field it lists",
        ', '.join(checks.MODELS),
        '; '.join(errors),
        title='Models',
        value=f'{len(checks.MODELS)} classes',
    )

    print_test_section('Libraries and keys')
    imported = checks.forbidden_imports(root)
    declared = checks.forbidden_dependencies(root)
    found = imported + [f'pyproject.toml declares {d}' for d in declared]
    cases.check(
        not found,
        'no agent orchestration library and no RestrictedPython',
        'none of llama-index, smolagents, langgraph, crewai, autogen, '
        'RestrictedPython',
        '; '.join(found[:4]),
        title='Forbidden libraries',
        value='none',
    )
    keys = checks.api_keys(root)
    shown = [
        f'{provider} key {key} in {path}:{line}'
        for provider, key, path, line in keys
    ]
    cases.check(
        not keys,
        'no API key in the repository ("a security failure")',
        'keys loaded from the environment or an untracked .env',
        '; '.join(shown[:3]) + (' ...' if len(shown) > 3 else ''),
        title='API keys',
        value='none',
    )
    locked = checks.locked_forbidden(root)
    if locked and not declared:
        cases.advise(
            f'uv.lock pulls in {", ".join(locked)} as a dependency of another '
            'package; nothing imports it.'
        )
    return cases


# ---------------------------------------------------------------- MCP tools


# ---------------------------------------------------------------- sandbox


# ---------------------------------------------------------------- MBPP agent


# ---------------------------------------------------------------- benchmark
# report


# ---------------------------------------------------------------- entries

def run_project(path: Path) -> Any:
    """Grade the project entry."""
    return report_entry('project', _project)


def run_mcp(path: Path) -> Any:
    """Grade the MCP tools entry."""
    return report_entry('MCP tools', grade_mcp)


def run_sandbox(path: Path) -> Any:
    """Grade the sandbox entry."""
    return report_entry('sandbox', grade_sandbox)


def run_agent(path: Path) -> Any:
    """Grade the MBPP agent entry."""
    return report_entry('MBPP agent', grade_agent)


def run_benchmark(path: Path) -> Any:
    """Grade the benchmark report entry."""
    return report_entry('benchmark report', grade_benchmark)
