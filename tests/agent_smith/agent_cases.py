"""The MBPP agent entry: the group's agent run against a scripted
OpenAI-compatible model on 127.0.0.1, its solution file checked field by field
and against the task's tests, and the subject's iteration, token and time
limits."""
import json
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Union
from urllib.parse import urlparse

from tests.case_kit import Cases
from utils.runner import TestUnavailable, run_capped
from utils.ui import print_command_execution, print_test_section

from .mock_llm import MockProvider
from .task import TASK
from .text import short_text
from .workspace import workspace


AGENT_TIMEOUT = 120          # MBPP: "Timeout 120 seconds"


MAX_ITERATIONS = 10          # MBPP: "Maximum iterations 10"


MOCK_MODEL = 'claudenette-mock'


SOLVE = (
    "Thought: The function adds its arguments; I submit"
    " it.\nCode:\n```python\nsrc = '''def cn_add(a, b):\n    return a +"
    " b'''\nfinal_answer(src)\n```<end_code>\nObservation: (a model may keep"
    " writing here)"
)


STALL = (
    "Thought: I need to think more.\nCode:\n```python\nprint('still"
    " working')\n```<end_code>"
)


# Field -> the type(s) isinstance() accepts.
FieldTypes = dict[str, Union[type, tuple[type, ...]]]
STEP_FIELDS: FieldTypes = {
    'step': int,
    'input_tokens': int,
    'output_tokens': int,
    'request_time_ms': (int, float),
}


SOLUTION_FIELDS: FieldTypes = {
    'task_id': str,
    'benchmark': str,
    'success': bool,
    'solution': str,
    'iterations': int,
    'total_requests': int,
    'total_input_tokens': int,
    'total_output_tokens': int,
    'total_time_seconds': (int, float),
    'steps': list,
}


OPTIONAL_STRINGS = (
    'timestamp',
    'api_url',
    'model_name',
    'llm_output',
    'sandbox_input',
    'sandbox_output',
)


def solution_errors(data: Any, benchmark: Any) -> Any:
    """What makes data an invalid SolutionOutput (the subject's model), or
    []."""
    if not isinstance(data, dict):
        return ['not a JSON object']
    errors: list[str] = []
    for name, kind in SOLUTION_FIELDS.items():
        if name not in data:
            errors.append(f'no {name}')
        elif not isinstance(data[name], kind) or (
            kind is int and isinstance(data[name], bool)
        ):
            errors.append(f'{name} is {type(data[name]).__name__}')
    if data.get('benchmark') not in (None, benchmark):
        errors.append(f'benchmark is {data.get("benchmark")!r}')
    for index, step in enumerate(data.get('steps') or []):
        if not isinstance(step, dict):
            errors.append(f'steps[{index}] is not an object')
            continue
        for name, kind in STEP_FIELDS.items():
            if not isinstance(step.get(name), kind) or isinstance(
                step.get(name), bool
            ):
                errors.append(f'steps[{index}].{name} missing or not a number')
        for name in OPTIONAL_STRINGS:
            if name in step and not isinstance(step[name], str):
                errors.append(f'steps[{index}].{name} is not a string')
        if 'retries' in step and not isinstance(step['retries'], int):
            errors.append(f'steps[{index}].retries is not an integer')
    return errors[:6]


def _passes(solution: Any) -> Any:
    """Whether a solution passes the task's tests."""
    program = solution + '\n\n' + '\n'.join(TASK['test_list']) + '\n'
    try:
        done = run_capped(
            [sys.executable, '-I', '-c', program],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return done.returncode == 0, (done.stdout + done.stderr)[-200:]
    except subprocess.TimeoutExpired:
        return False, 'timeout'


def _run_agent(space: Any, replies: Any, name: str) -> Any:
    """Run the agent on the task against scripted replies; return its run."""
    task = space.scratch / f'{name}_task.json'
    output = space.scratch / f'{name}_solution.json'
    task.write_text(json.dumps(TASK))
    if output.exists():
        output.unlink()
    with MockProvider(replies) as mock:
        start = time.monotonic()
        out, err, code = space.run(
            [
                'python',
                '-m',
                'agent_mbpp',
                '--task-file',
                str(task),
                '--output',
                str(output),
                '--model-name',
                MOCK_MODEL,
                '--provider-url',
                mock.url,
            ],
            AGENT_TIMEOUT,
        )
        seconds = time.monotonic() - start
        requests = list(mock.requests)
        usages = list(mock.usages)
    data = None
    if output.is_file():
        try:
            data = json.loads(output.read_text())
        except ValueError:
            data = 'invalid JSON'
    return {
        'out': out + '\n' + err,
        'code': code,
        'seconds': seconds,
        'requests': requests,
        'usages': usages,
        'data': data,
        'url': mock.url,
    }


# The MBPP limits the evaluation checks against solution.json's own figures
# (subject VI.1.1): iterations, cumulative input and output tokens, time.
LIMITS = {
    'iterations': 10,
    'total_input_tokens': 6000,
    'total_output_tokens': 1500,
    'total_time_seconds': 120,
}


def _limit_cases(cases: Cases, data: Any, run: Any) -> None:
    """Check the run's iteration, request and token counts against the
    limits.
    """
    over = [
        f'{field} {data[field]} > {limit}'
        for field, limit in LIMITS.items()
        if not isinstance(data.get(field), (int, float)) or data[field] > limit
    ]
    cases.check(
        not over,
        "solution.json's own metrics are within the MBPP limits",
        '≤ 10 iterations, ≤ 6000 input / ≤ 1500 output tokens, ≤ 120 s',
        '; '.join(over),
        title='MBPP limits',
        value='within limits',
    )
    sent_in = sum(u['prompt_tokens'] for u in run['usages'])
    sent_out = sum(u['completion_tokens'] for u in run['usages'])
    cases.check(
        data['total_input_tokens'] >= sent_in
        and data['total_output_tokens'] >= sent_out,
        'token totals are not below what the provider reported (usage)',
        f'input ≥ {sent_in}, output ≥ {sent_out}',
        f'input {data["total_input_tokens"]}, output'
        f' {data["total_output_tokens"]}',
        title='tokens',
        value=(
            f'{data["total_input_tokens"]} in, '
            f'{data["total_output_tokens"]} out'
        ),
    )


def grade_agent(root: Path) -> Any:
    """Grade the MBPP agent against a local scripted provider."""
    cases = Cases()
    print_command_execution(
        'uv run python -m agent_mbpp --task-file ... --output ... '
        '--model-name ... --provider-url <a local scripted server>'
    )
    space = workspace(root)
    print_test_section('A model that solves the task')
    run = _run_agent(space, [SOLVE], 'solve')
    if not run['requests']:
        reason = short_text(run['out'][-300:]) or f'exit {run["code"]}'
        raise TestUnavailable(
            'the agent sent no request to the OpenAI-compatible URL it was '
            f'given (--provider-url): {reason}'
        )
    data = run['data']
    cases.check(
        run['code'] is not None,
        f'the agent finishes within {AGENT_TIMEOUT} s',
        f'under {AGENT_TIMEOUT} s',
        f'still running after {AGENT_TIMEOUT} s',
        title='time',
        value=f'{run["seconds"]:.1f} s',
    )
    errors = (
        solution_errors(data, 'mbpp')
        if data is not None
        else ['no file written']
    )
    if not cases.check(not errors, 'solution.json is a valid SolutionOutput',
                       "the subject's fields and types", '; '.join(errors),
                       title='solution.json', value='valid'):
        return cases
    cases.check(
        data['task_id'] == str(TASK['task_id']),
        'task_id is the task\'s, as a string',
        '"9001"',
        repr(data['task_id']),
        title='task_id',
        value='"9001"',
    )
    passed, detail = _passes(data['solution'])
    cases.check(data['success'] is True and passed,
                'final_answer ends the run with the function as the solution',
                'success true, the solution passes the tests',
                f'success {data["success"]}, tests: {detail or "failed"}',
                title='final_answer', value='cn_add passes')
    steps = data['steps']
    consistent = (
        data['iterations'] == len(steps)
        and data['total_input_tokens'] == sum(s['input_tokens'] for s in steps)
        and data['total_output_tokens']
        == sum(s['output_tokens'] for s in steps)
        and data['total_requests'] >= len(steps)
    )
    cases.check(
        consistent,
        'iterations, totals and requests agree with the steps',
        'iterations = len(steps), totals = sums',
        f'iterations {data["iterations"]}, {len(steps)} steps, input'
        f' {data["total_input_tokens"]} vs'
        f' {sum(s["input_tokens"] for s in steps)}',
        title='metrics',
        value=f'{len(steps)} step(s)',
    )
    _limit_cases(cases, data, run)
    first = json.dumps(run['requests'][0].get('messages', []))
    if 'run_tests' not in first:
        cases.advise(
            'The first prompt sent to the LLM does not name run_tests: the '
            'sandbox manual should list the connected MCP server\'s tools (or '
            'say how to reach them).'
        )
    system = [m.get('content') for m in run['requests'][0].get('messages', [])
              if m.get('role') == 'system']
    if system:
        cases.check(
            data.get('system_prompt') == system[0],
            'system_prompt is the system prompt the LLM received',
            'the same text',
            'a different text' if data.get('system_prompt') else 'empty',
            title='system_prompt',
            value='the same',
        )
    else:
        cases.verdict(
            (None, 'the agent sent no system message'),
            'system_prompt is the system prompt the LLM received',
            'the same text',
            'system_prompt',
        )
    host = urlparse(run['url']).netloc
    filled = all(
        host in str(s.get('api_url', ''))
        and s.get('model_name') == MOCK_MODEL
        and s.get('llm_output')
        for s in steps
    )
    cases.check(
        bool(steps) and filled,
        'each step records api_url, model_name and llm_output',
        f'{host}, {MOCK_MODEL}, the raw reply',
        short_text(
            json.dumps({k: steps[0].get(k) for k in ('api_url', 'model_name')})
            if steps
            else 'no step'
        ),
        title='steps',
        value='filled',
    )

    print_test_section('A model that never answers')
    run = _run_agent(space, [STALL], 'stall')
    data = run['data']
    cases.check(
        run['code'] is not None and len(run['requests']) <= MAX_ITERATIONS,
        f'the loop stops within max_iterations ({MAX_ITERATIONS})',
        f'at most {MAX_ITERATIONS} requests',
        f'{len(run["requests"])} requests'
        + ('' if run['code'] is not None else ', still running'),
        title='max_iterations',
        value=f'{len(run["requests"])} requests',
    )
    errors = (
        solution_errors(data, 'mbpp')
        if data is not None
        else ['no file written']
    )
    cases.check(
        not errors and data['iterations'] <= MAX_ITERATIONS,
        'solution.json is still written and valid',
        'a valid SolutionOutput',
        '; '.join(errors) or f'iterations {data["iterations"]}',
        title='solution.json',
        value='valid',
    )

    print_test_section('SWE-bench agent')
    out, err, code = space.run(
        [
            'python',
            '-c',
            'import importlib.util, sys; sys.exit(0 if '
            'importlib.util.find_spec("agent_swebench") else 1)',
        ],
        60,
    )
    cases.check(code == 0, 'python -m agent_swebench can be found',
                'a module agent_swebench', short_text(err) or 'not found',
                title='agent_swebench', value='found')
    return cases
