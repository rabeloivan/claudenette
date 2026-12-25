"""Agent Smith: a code agent (LLM loop, sandbox, MCP tools) in Python 3.10 with
uv."""

from tests.libft import get_advisories as readme_advisories
from tests.case_kit import take_advice
from utils.spec import TestMap

from . import checks
from .runner import run_agent, run_benchmark, run_mcp, run_project, run_sandbox

__all__ = ['get_mapping', 'get_advisories']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the Agent Smith mapping: project, MCP tools, sandbox, agent,
    benchmark.
    """
    # The student chooses the layout of the repository: no extra-file check.
    # Entries reading the whole repository use '.', './' and
    # './.' as distinct keys.
    common = {'skip_precheck': True}
    anything = {'allowed_files': ['*', '.*']}
    uv = {**common, 'requires_tools': ['uv']}
    return {
        '.': ('project', run_project, [], common),
        'mcp_tools_swebench.py': (
            'MCP tools',
            run_mcp,
            [],
            {**uv, **anything, 'requires_tools': ['uv', 'git']},
        ),
        './': ('sandbox', run_sandbox, [], uv),
        './.': ('MBPP agent', run_agent, [], uv),
        'BENCHMARK_REPORT.md': (
            'benchmark report',
            run_benchmark,
            [],
            {**common, **anything},
        ),
    }


def get_advisories() -> list[str]:
    """Return the README notes and the remarks gathered."""
    notes = readme_advisories() + take_advice()
    missing = checks.readme_missing_sections('.')
    if missing:
        notes.append('README.md has no ' + ', '.join(f'"{s}"' for s in missing)
                     + ' section; the subject asks for one.')
    return notes


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
