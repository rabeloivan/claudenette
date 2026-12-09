"""The MCP tools entry: both tool servers started over stdio on a scratch git
testbed, each SWE-bench tool called in the subject's exact formats, MBPP
run_tests with a right and a wrong solution."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Optional

from tests.case_kit import Cases
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, print_test_section

from .mcp_client import MCPError, open_server
from .task import TASK
from .text import short_text
from .workspace import kill, workspace


SWE_TOOLS = (
    'read_file',
    'edit_file',
    'list_files',
    'search_code',
    'search_function_or_class_definition_in_code',
    'find_references',
    'run_tests',
    'get_patch',
    'run_command',
)


def _git(directory: Path, *args: Any) -> None:
    """Run git in a directory as a fixed author."""
    env = {
        **os.environ,
        'GIT_AUTHOR_NAME': 'claudenette',
        'GIT_AUTHOR_EMAIL': 'cn@localhost',
        'GIT_COMMITTER_NAME': 'claudenette',
        'GIT_COMMITTER_EMAIL': 'cn@localhost',
    }
    subprocess.run(
        ['git', *args],
        cwd=directory,
        env=env,
        capture_output=True,
        check=True,
        timeout=60,
    )


CORE = ('"""Claudenette testbed."""\n\n\ndef cn_target_function(value):\n'
        '    return value + 1\n\n\nclass CnWidget:\n    size = 3\n')


MAIN = (
    'from pkg.cn_core import'
    ' cn_target_function\n\nprint(cn_target_function(41))\n'
)


def _testbed(space: Any) -> Any:
    """Build the scratch git repository the SWE-bench tools work on."""
    bed = (space.scratch / 'testbed').resolve()
    if bed.exists():
        shutil.rmtree(bed)
    (bed / 'pkg').mkdir(parents=True)
    (bed / 'pkg' / '__init__.py').write_text('')
    (bed / 'pkg' / 'cn_core.py').write_text(CORE)
    (bed / 'main.py').write_text(MAIN)
    (bed / 'cn_alpha.py').write_text('ALPHA = 1\n')
    (bed / 'cn_notes.txt').write_text('not python\n')
    _git(bed, 'init', '-q')
    _git(bed, 'add', '.')
    _git(bed, 'commit', '-qm', 'testbed')
    return bed


def _arguments(tool: Any, values: Any) -> Any:
    """The call's arguments: by the subject's names when the schema uses them,
    else by position in the schema's order."""
    props = list((tool.get('inputSchema') or {}).get('properties', {}))
    if all(name in props for name, _ in values):
        return dict(values)
    return {
        props[i]: value
        for i, (_, value) in enumerate(values)
        if i < len(props)
    }


# The subject's search format: "/absolute/path_to_file.py:<line_number>
# <line_content>".
SEARCH_LINE = re.compile(r'^(/[^:]+):(\d+) (.*)$')


def _located(text: str, bed: Any, relative: str,
             number: Optional[int] = None) -> bool:
    """Whether a '/absolute/path:<n> <line>' line names bed/relative (at line
    number)."""
    target = os.path.realpath(bed / relative)
    for line in text.splitlines():
        match = SEARCH_LINE.match(line)
        if not match:
            continue
        full = os.path.realpath(match.group(1))
        if full == target and (
            number is None or int(match.group(2)) == number
        ):
            return True
    return False


def _swebench_cases(cases: Cases, client: Any, tools: Any, bed: Any) -> None:
    """Check every SWE-bench tool against the scratch repository."""
    def call(name: str, values: Any, timeout: float = 60) -> Any:
        """Call a tool with arguments matched to its schema; return
        text and error.
        """
        tool = tools[name]
        text, error = client.call(name, _arguments(tool, values), timeout)
        return text, error

    def with_paths(
        name: str, path_name: Any, relative: Any, rest: Any = ()
    ) -> Any:
        """Absolute path first, then relative; the first answer that works."""
        attempts = []
        for path in (str(bed / relative), relative):
            text, error = call(name, [(path_name, path), *rest])
            attempts.append(text)
            if not error and not re.match(r'^\s*(error|Error|ERROR)\b', text):
                return text
        return attempts[0]

    print_test_section('File system tools')
    text = with_paths('read_file', 'filepath', 'pkg/cn_core.py',
                      [('start_line', 4), ('end_line', 5)])
    # The subject's format: "<line_number>: <line_content>", the line kept as
    # it is.
    numbered = dict((int(m.group(1)), m.group(2)) for m in
                    re.finditer(r'^\s*(\d+): (.*)$', text, re.M))
    ok = numbered.get(4, '').rstrip() == 'def cn_target_function(value):' and \
        numbered.get(5, '').rstrip() == '    return value + 1'
    cases.check(
        ok,
        'read_file shows the lines asked for, each as "<n>: <line>"',
        '4: def cn_target_function(value): / 5:     return value + 1',
        short_text(text),
        title='read_file(cn_core.py, 4, 5)',
        value='lines 4-5',
    )
    text, error = call(
        'list_files', [('directory', str(bed)), ('pattern', '*.py')]
    )
    listed = (
        'cn_alpha.py' in text
        and 'main.py' in text
        and 'cn_notes.txt' not in text
    )
    cases.check(
        listed and not error,
        'list_files lists the files matching the pattern',
        'cn_alpha.py and main.py, not cn_notes.txt',
        short_text(text),
        title='list_files(testbed, *.py)',
        value='*.py only',
    )
    text = with_paths(
        'edit_file',
        'filepath',
        'pkg/cn_core.py',
        [('old_str', 'return value + 1'), ('new_str', 'return value + 2')],
    )
    edited = (bed / 'pkg' / 'cn_core.py').read_text()
    cases.check(
        'return value + 2' in edited and 'return value + 1' not in edited,
        'edit_file replaces the exact string in the file',
        'the file on disk changed',
        short_text(text),
        title='edit_file(cn_core.py)',
        value='replaced',
    )

    print_test_section('Code search tools')
    text, _ = call(
        'search_code',
        [('pattern', 'cn_target_function'), ('file_pattern', '*.py')],
    )
    cases.check(
        _located(text, bed, 'pkg/cn_core.py', 4)
        and _located(text, bed, 'main.py'),
        'search_code answers "/absolute/path:<n> <line>" for each match',
        '<testbed>/pkg/cn_core.py:4 def ... and <testbed>/main.py:<n> ...',
        short_text(text),
        title='search_code(cn_target_function)',
        value='2 files',
    )
    text, _ = call(
        'search_function_or_class_definition_in_code', [('name', 'CnWidget')]
    )
    cases.check(_located(text, bed, 'pkg/cn_core.py', 8),
                'the definition is found, in the search_code format',
                '<testbed>/pkg/cn_core.py:8 class CnWidget:', short_text(text),
                title='definition of CnWidget', value='cn_core.py:8')
    text, _ = call(
        'find_references',
        [
            ('name', 'cn_target_function'),
            ('filepath', str(bed / 'pkg' / 'cn_core.py')),
            ('line', 4),
        ],
    )
    cases.check(
        _located(text, bed, 'main.py'),
        'find_references lists the usages, in the search_code format',
        '<testbed>/main.py:<n> <line> (import and call)',
        short_text(text),
        title='references of cn_target_function',
        value='main.py',
    )

    print_test_section('Execution tools')
    text, _ = call('get_patch', [])
    cases.check(
        'diff --git' in text
        and '-    return value + 1' in text
        and '+    return value + 2' in text,
        'get_patch returns the unified diff of the change',
        'diff --git with the edited line',
        short_text(text),
        title='get_patch()',
        value='the edit',
    )
    text, _ = call(
        'run_command',
        [
            ('command', 'echo CN_STDOUT; echo CN_STDERR >&2; exit 3'),
            ('workdir', str(bed)),
        ],
    )
    cases.check(
        'CN_STDOUT' in text
        and 'CN_STDERR' in text
        and re.search(r'\b3\b', text),
        "run_command returns the command's stdout, stderr and exit code",
        'CN_STDOUT, CN_STDERR and 3',
        short_text(text),
        title='run_command(exit 3)',
        value='stdout, stderr, 3',
    )


def _start(cases: Cases, space: Any, script: str, env: Any, title: str) -> Any:
    """Start an MCP server and list its tools; a failure to start is a
    failed case.
    """
    process, client = open_server(space, ['python', script], env)
    try:
        client.initialize()
        return process, client, client.tools()
    except MCPError as exc:
        kill(process)
        log = ' '.join(client.stderr[-5:])
        if 'docker' in log.lower():
            raise TestUnavailable(
                f'{script} needs Docker to start: {short_text(log)}'
            )
        cases.check(
            False,
            f'{script} starts and answers initialize and tools/list',
            'an MCP server over stdio',
            f'{exc} {short_text(log)}',
            title=title,
        )
        return None, None, None


def grade_mcp(root: Path) -> Any:
    """Grade both MCP servers over stdio."""
    cases = Cases()
    print_command_execution(
        'python mcp_tools_swebench.py and python mcp_tools_mbpp.py over '
        'stdio (uv run, TESTBED_PATH on a scratch git repository)'
    )
    space = workspace(root)
    bed = _testbed(space)
    print_test_section('SWE-bench server')
    process, client, listed = _start(
        cases,
        space,
        'mcp_tools_swebench.py',
        {'TESTBED_PATH': str(bed)},
        'mcp_tools_swebench.py',
    )
    if client is not None:
        try:
            tools = {t.get('name'): t for t in listed}
            missing = [t for t in SWE_TOOLS if t not in tools]
            cases.check(not missing, "tools/list has the subject's nine tools",
                        ', '.join(SWE_TOOLS), 'missing: ' + ', '.join(missing),
                        title='tools/list', value=f'{len(tools)} tools')
            if not missing:
                _swebench_cases(cases, client, tools, bed)
        except MCPError as exc:
            cases.check(
                False,
                'the SWE-bench server answers every call',
                'an answer',
                str(exc),
                title='MCP',
            )
        finally:
            kill(process)

    print_test_section('MBPP server')
    process, client, listed = _start(
        cases, space, 'mcp_tools_mbpp.py', {}, 'mcp_tools_mbpp.py'
    )
    if client is None:
        return cases
    try:
        tools = {t.get('name'): t for t in listed}
        if not cases.check(
            'run_tests' in tools,
            'tools/list has run_tests(code, test_list)',
            'run_tests',
            ', '.join(tools) or 'no tool',
            title='tools/list',
            value='run_tests',
        ):
            return cases
        for code, expected, title in (
            (
                'def cn_add(a, b):\n    return a + b',
                True,
                'a correct solution',
            ),
            ('def cn_add(a, b):\n    return a - b', False, 'a wrong solution'),
        ):
            text, _ = client.call('run_tests', _arguments(tools['run_tests'], [
                ('code', code), ('test_list', TASK['test_list'])]), 60)
            try:
                success = json.loads(text).get('success')
            except (ValueError, AttributeError):
                success = None
            cases.check(
                success is expected,
                f'run_tests reports success {str(expected).lower()} for'
                f' {title}',
                f'JSON with "success": {str(expected).lower()} and "output"',
                short_text(text),
                title=f'run_tests({title})',
                value=f'success {str(expected).lower()}',
            )
    except MCPError as exc:
        cases.check(
            False,
            'the MBPP server answers every call',
            'an answer',
            str(exc),
            title='MCP',
        )
    finally:
        kill(process)
    return cases
