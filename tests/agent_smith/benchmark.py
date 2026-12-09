"""The benchmark report entry: the group's recorded runs, every solution well
formed, the same task set across at least five models and two hosts."""
import itertools
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from tests.case_kit import Cases
from utils.ui import print_command_execution, print_test_section

from . import checks
from .agent_cases import solution_errors


def grade_benchmark(root: Path) -> Any:
    """Grade the benchmark report and the solution files backing it."""
    cases = Cases()
    print_command_execution(
        'BENCHMARK_REPORT.md and the solution.json files backing it'
    )
    models: set[str] = set()
    hosts: set[str] = set()
    tasks: set[Any] = set()
    files = 0
    ran: dict[str, dict[Any, int]] = {}  # model -> {task: number of runs}
    model_hosts: dict[str, set[str]] = (
        {}
    )  # model -> hosts it was reached through
    for relative in checks.files(root):
        if not relative.endswith('.json'):
            continue
        try:
            data = json.loads((root / relative).read_text(errors='replace'))
        except (ValueError, OSError):
            continue
        if not isinstance(data, dict) or data.get('benchmark') != 'swebench' \
                or solution_errors(data, 'swebench'):
            continue
        files += 1
        tasks.add(data['task_id'])
        for model in {
            str(s['model_name']) for s in data['steps'] if s.get('model_name')
        }:
            ran.setdefault(model, {})
            ran[model][data['task_id']] = (
                ran[model].get(data['task_id'], 0) + 1
            )
        for step in data['steps']:
            if step.get('model_name'):
                models.add(step['model_name'])
            host = urlparse(str(step.get('api_url', ''))).hostname
            if host:
                hosts.add(host)
                if step.get('model_name'):
                    model_hosts.setdefault(str(step['model_name']), set()).add(
                        host
                    )
    print_test_section('Backing data')
    cases.check(
        files > 0,
        'SWE-bench solution.json files are in the repository',
        'valid SolutionOutput files',
        'none found',
        title='solution.json files',
        value=f'{files} file(s)',
    )
    for count, need, what, title in (
        (len(models), 5, 'models', 'models'),
        (len(hosts), 2, 'providers (api_url hosts)', 'providers'),
        (len(tasks), 3, 'SWE-bench tasks', 'tasks'),
    ):
        cases.check(
            count >= need,
            f'at least {need} {what}',
            f'{need} or more',
            str(count),
            title=title,
            value=str(count),
        )
    found = same_task_set(ran, model_hosts)
    best = max((sum(1 for m in ran if t in ran[m]) for t in tasks), default=0)
    cases.check(
        found is not None,
        'at least 5 models from 2 providers ran the same 3 tasks',
        '3 tasks, each run by the same 5+ models (2+ hosts)',
        f'no such set; the most models on one task is {best}',
        title='same tasks',
        value=(
            f'{len(found[1])} models on {", ".join(found[0])}' if found else ''
        ),
    )
    if not any(count >= 2 for runs in ran.values() for count in runs.values()):
        cases.advise(
            'No model ran the same task twice: the ablation study\'s'
            ' before/after runs are not among the solution.json files.'
        )
    return cases


def same_task_set(
    ran: Any,
    model_hosts: Any,
    need_tasks: Any = 3,
    need_models: Any = 5,
    need_hosts: Any = 2,
) -> Any:
    """(tasks, models) where every model ran every task, with enough models and
    hosts; or None. The subject: "at least 5 models across at least 2 providers
    on the same set of at least 3 SWE-bench tasks"."""
    every = sorted({task for runs in ran.values() for task in runs})[:60]
    for chosen in itertools.combinations(every, need_tasks):
        models = sorted(
            m for m, runs in ran.items() if all(t in runs for t in chosen)
        )
        hosts = (
            set().union(*(model_hosts.get(m, set()) for m in models))
            if models
            else set()
        )
        if len(models) >= need_models and len(hosts) >= need_hosts:
            return list(chosen), models
    return None
