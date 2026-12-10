"""The RAG retrieval entry (no model) and the run helpers the answers entry
shares; the static entry is in static.py, the answers in answers.py, the
scratch copy in workspace.py."""
import json
from pathlib import Path
import re
import shlex
from typing import Callable, Optional, Sequence, Union

from tests.case_kit import check_factory, report_counts
from tests.python_project import crash_signal
from utils.ui import print_command_execution, print_test_section
from . import data
from .validator import load_questions, load_truth, problems, recall_at
from .workspace import Workspace, workspace

SHOWN = 'uv run python -m src'
# "Indexing time: at most 5 minutes for the whole corpus"
INDEX_LIMIT = 300
# "at most 90 seconds for 200 questions" (both sets: 199)
SEARCH_LIMIT = 90
ERROR_TIMEOUT = 120
K = 10
THRESHOLDS = {'docs': 0.80, 'code': 0.50}
SAVE = 'data/output/search_results/UnansweredQuestions'
QUESTION = (
    'What HTTP endpoint is used to dynamically load a LoRA adapter in vLLM?'
)


def _traceback(text: str) -> bool:
    """Whether text holds a traceback."""
    return 'Traceback (most recent call last)' in text


def failure_reason(text: str, code: Optional[int],
                   seconds: Optional[float] = None,
                   success: bool = False) -> str:
    """Why a run did not end cleanly, or ''. success: it must also exit 0."""
    if code is None:
        return 'still running after ' + (
            f'{seconds:.0f} s' if seconds is not None else 'the time limit'
        )
    killed = crash_signal(code)
    if killed:
        return f'killed by {killed} (exit {code}): {text[-300:]!r}'
    if _traceback(text):
        return 'a Python traceback: ' + text[-400:]
    if success and code != 0:
        return f'exit {code}: {text[-300:]!r}'
    return ''


def shown_command(arguments: Sequence[str]) -> str:
    """Return the command line shown for arguments."""
    return SHOWN + (' ' + shlex.join(arguments) if arguments else '')


def ends_with_message(check: Callable[..., bool], text: str,
                      code: Optional[int], call: str, description: str,
                      title: str, value: str = 'clear message') -> bool:
    """A command that must end with output: a clear message, no traceback, no
    crash."""
    problem = failure_reason(text, code) or (
        'no message at all' if not text else ''
    )
    check(
        not problem,
        description,
        'a clear message, no traceback, the run ends',
        problem,
        call=call,
        title=title,
        value=value,
    )
    return not problem


def index_once(space: Workspace) -> tuple[str, float]:
    """Run index once: (why it failed or '', seconds); records
    space.indexed."""
    arguments = ['index', '--max_chunk_size', '2000']
    text, code, seconds = space.run(
        arguments, INDEX_LIMIT + 60, 'Indexing the corpus', INDEX_LIMIT
    )
    processed = space.project / 'data' / 'processed'
    written = processed.is_dir() and any(
        p.is_file() for p in processed.rglob('*')
    )
    problem = (
        failure_reason(text, code, seconds, success=True)
        or ('nothing written under data/processed/' if not written else '')
        or (f'{seconds:.0f} s' if seconds > INDEX_LIMIT else '')
    )
    space.indexed = not problem
    return problem, seconds


def _search_set(check: Callable[..., bool], space: Workspace,
                scope: str) -> tuple[float, bool]:
    """search_dataset on one public set: file name, validity, recall@5.

    Returns (seconds, whether the run ended cleanly and wrote its file).
    """
    name = f'dataset_{scope}_public.json'
    arguments = ['search_dataset', '--dataset_path',
                 f'data/datasets/UnansweredQuestions/{name}', '--k', str(K),
                 '--save_directory', SAVE]
    output = space.project / SAVE / name
    if output.exists():
        output.unlink()
    text, code, seconds = space.run(
        arguments,
        SEARCH_LIMIT * 2,
        f'Searching the {scope} ' 'questions',
        SEARCH_LIMIT,
    )
    call = shown_command(arguments)
    label = f'{scope} questions'
    problem = failure_reason(text, code, seconds, success=True)
    if problem or not output.is_file():
        others = (
            sorted(
                p.relative_to(space.project).as_posix()
                for p in (space.project / 'data' / 'output').rglob('*.json')
            )
            if (space.project / 'data' / 'output').is_dir()
            else []
        )
        actual = problem or (
            f'exit {code}, no {SAVE}/{name}'
            + (f' (found: {", ".join(others[:3])})' if others else '')
            + f': {text[-200:]}'
        )
        check(
            False,
            f'{label}: writes {name} in --save_directory',
            f'{SAVE}/{name}, no traceback, exit 0',
            actual,
            call=call,
            title=label,
        )
        return seconds, False
    content = output.read_text(encoding='utf-8', errors='replace')
    questions = load_questions(space.datasets / 'UnansweredQuestions' / name)
    found = problems(content, questions, K, space.corpus)
    check(
        not found,
        f'{label}: valid StudentSearchResults',
        'every question once, at '
        f'most {K} corpus sources each, integer ranges at most 2000 wide',
        '; '.join(found[:4]),
        call=call,
        title=f'{label} — validity',
        value=f'{len(questions)} results valid',
    )
    if not found:
        truth = load_truth(space.datasets / 'AnsweredQuestions' / name)
        value = recall_at(content, truth, 5)
        need = THRESHOLDS[scope]
        detail = f'recall@5 {value:.3f}'
        check(
            value >= need,
            f'{label}: {detail}' if value >= need else f'{label}: recall@5',
            f'recall@5 at least {need:.2f}',
            detail,
            call=call,
            title=f'{label} — recall@5',
            value=detail,
        )
    return seconds, True


def _retrieval(root: Union[str, Path]) -> list[int]:
    """Grade retrieval: index, search_dataset, evaluate and search."""
    print_command_execution(
        f'{SHOWN} index, search_dataset, evaluate and search (in a '
        'scratch copy, no model needed)'
    )
    space = workspace(root)
    counter = [0, 0]
    check = check_factory(counter)

    print_test_section('Before indexing')
    arguments = ['search', QUESTION, '--k', '5']
    text, code, _ = space.run(arguments, ERROR_TIMEOUT)
    ends_with_message(check, text, code, shown_command(arguments),
                      'search with no index yet', 'Search before index')

    print_test_section('Indexing the corpus')
    problem, seconds = index_once(space)
    check(
        not problem,
        f'index: {seconds:.0f} s' if not problem else 'index',
        'the index '
        f'under data/processed/, within {INDEX_LIMIT} s, no traceback, exit 0',
        problem,
        call=shown_command(['index', '--max_chunk_size', '2000']),
        title='Index',
        value=f'{seconds:.0f} s',
    )

    print_test_section(
        'Public datasets (recall@5 computed as the moulinette does)'
    )
    runs = [_search_set(check, space, scope) for scope in ('docs', 'code')]
    total = sum(seconds for seconds, _ in runs)
    if all(done for _, done in runs):
        check(
            total <= SEARCH_LIMIT,
            (
                f'both datasets: {total:.0f} s'
                if total <= SEARCH_LIMIT
                else 'speed'
            ),
            f'199 questions within {SEARCH_LIMIT} s',
            f'{total:.0f} s',
            title='Retrieval throughput',
            value=f'{total:.0f} s',
        )
    else:
        check(
            False,
            'speed',
            f'199 questions within {SEARCH_LIMIT} s',
            'not measured: a dataset search did not complete',
            title='Retrieval throughput',
        )

    print_test_section('Own evaluation')
    arguments = ['evaluate', '--student_search_results_path',
                 f'{SAVE}/dataset_docs_public.json', '--dataset_path',
                 'data/datasets/AnsweredQuestions/dataset_docs_public.json']
    if not runs[0][1]:
        problem, value = 'not run: the docs search wrote no results', ''
    else:
        text, code, _ = space.run(arguments, ERROR_TIMEOUT)
        figures = [
            line.strip()
            for line in text.splitlines()
            if re.search(r'\d', line)
        ]
        problem = failure_reason(text, code, success=True) or \
            ('no figure printed' if not figures else '')
        value = figures[0][:80] if figures else ''
    check(
        not problem,
        'evaluate reports recall',
        'recall figures printed, no traceback, ' 'exit 0',
        problem,
        call=shown_command(arguments),
        title='Evaluate',
        value=value,
    )

    print_test_section('Configurable paths (never hard-coded)')
    custom = space.temp / 'custom'
    custom.mkdir(exist_ok=True)
    subset = json.loads(
        (
            space.datasets / 'UnansweredQuestions' / 'dataset_docs_public.json'
        ).read_text(encoding='utf-8')
    )
    subset['rag_questions'] = subset['rag_questions'][:3]
    (custom / 'my_set.json').write_text(json.dumps(subset), encoding='utf-8')
    target = custom / 'results' / 'nested'
    arguments = [
        'search_dataset',
        '--dataset_path',
        str(custom / 'my_set.json'),
        '--k',
        '3',
        '--save_directory',
        str(target),
    ]
    text, code, _ = space.run(arguments, SEARCH_LIMIT * 2)
    written = target / 'my_set.json'
    questions = [
        (q['question_id'], q['question']) for q in subset['rag_questions']
    ]
    problem = failure_reason(text, code, success=True)
    found = (
        [problem]
        if problem
        else (
            [f'no my_set.json in --save_directory: {text[-200:]}']
            if not written.is_file()
            else problems(
                written.read_text(encoding='utf-8', errors='replace'),
                questions,
                3,
                space.corpus,
            )
        )
    )
    check(
        not found,
        'search_dataset follows --dataset_path and --save_directory',
        'results/nested/my_set.json with the 3 questions of my_set.json',
        '; '.join(found[:3]),
        call=shown_command(
            [
                'search_dataset',
                '--dataset_path',
                'my_set.json',
                '--k',
                '3',
                '--save_directory',
                'results/nested',
            ]
        ),
        title='Other dataset and output folder',
        value='my_set.json written',
    )

    print_test_section('Single query')
    arguments = ['search', QUESTION, '--k', '5']
    text, code, _ = space.run(arguments, ERROR_TIMEOUT)
    problem = failure_reason(text, code, success=True) or (
        'no corpus path in the output: ' + repr(text[-200:])
        if f'{data.CORPUS}/' not in text else '')
    check(
        not problem,
        'search answers one question',
        'ranked sources, each with its '
        f'data/raw/{data.CORPUS}/... path, exit 0',
        problem,
        call=shown_command(arguments),
        title='Single search',
        value='sources printed',
    )

    print_test_section(
        'Degenerate inputs (a clear message, never a traceback)'
    )
    broken = space.temp / 'broken'
    broken.mkdir(exist_ok=True)
    (broken / 'malformed.json').write_text(
        '{"rag_questions": [', encoding='utf-8'
    )
    (broken / 'not_a_dataset.json').write_text(
        '{"questions": 3}', encoding='utf-8'
    )
    out = str(broken / 'out')
    cases = [
        ('an empty query', ['search', '', '--k', '5']),
        ('a nonsensical query', ['search', 'qzxv blorp wug zzkt', '--k', '5']),
        ('k = 0', ['search', QUESTION, '--k', '0']),
        (
            'a missing dataset',
            [
                'search_dataset',
                '--dataset_path',
                str(broken / 'missing.json'),
                '--k',
                '5',
                '--save_directory',
                out,
            ],
        ),
        (
            'malformed JSON',
            [
                'search_dataset',
                '--dataset_path',
                str(broken / 'malformed.json'),
                '--k',
                '5',
                '--save_directory',
                out,
            ],
        ),
        (
            'a JSON file that is not a dataset',
            [
                'search_dataset',
                '--dataset_path',
                str(broken / 'not_a_dataset.json'),
                '--k',
                '5',
                '--save_directory',
                out,
            ],
        ),
        (
            'missing files in evaluate',
            [
                'evaluate',
                '--student_search_results_path',
                str(broken / 'missing.json'),
                '--dataset_path',
                str(broken / 'missing.json'),
            ],
        ),
    ]
    for description, arguments in cases:
        text, code, _ = space.run(arguments, ERROR_TIMEOUT)
        shown = shown_command(
            [a.replace(str(broken) + '/', '') for a in arguments]
        )
        ends_with_message(check, text, code, shown, f'handles {description}',
                          f'Handles {description}')
    return counter


def run_retrieval(path: str) -> bool:
    """Grade the retrieval entry."""
    return report_counts('rag retrieval', _retrieval, path)
