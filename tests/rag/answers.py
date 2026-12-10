"""The RAG answers entry: answer_dataset and answer run with the model in the
scratch copy."""
import json
from pathlib import Path
from typing import Union

from tests.case_kit import check_factory, report_counts
from tests.call_me_maybe.runner import model_snapshot
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, print_test_section

from .validator import problems
from .workspace import workspace
from .runner import (
    ERROR_TIMEOUT,
    QUESTION,
    SEARCH_LIMIT,
    SHOWN,
    ends_with_message,
    failure_reason,
    index_once,
    shown_command,
)


MODEL = 'Qwen/Qwen3-0.6B'


ANSWER_LIMIT = 600           # the subject sets no time for answers
ANSWER_SUBSET = 5            # questions answered: generation is slow on a CPU


def _answers(root: Union[str, Path]) -> list[int]:
    """Grade answers: answer_dataset and answer with the model."""
    print_command_execution(
        f'{SHOWN} answer_dataset and answer with {MODEL} (in the '
        'scratch copy)'
    )
    if model_snapshot() is None:
        raise TestUnavailable(
            f'the {MODEL} model is not in the Hugging Face cache (run '
            'your program once with internet)'
        )
    space = workspace(root)
    if space.indexed is None:
        index_once(space)
    if not space.indexed:
        raise TestUnavailable(
            'the index command failed (see the retrieval entry): '
            'answers need an index'
        )
    counter = [0, 0]
    check = check_factory(counter)

    print_test_section(f'answer_dataset ({ANSWER_SUBSET} docs questions)')
    source = (
        space.datasets / 'UnansweredQuestions' / 'dataset_docs_public.json'
    )
    subset = json.loads(source.read_text(encoding='utf-8'))
    subset['rag_questions'] = subset['rag_questions'][:ANSWER_SUBSET]
    folder = space.temp / 'answers'
    folder.mkdir(exist_ok=True)
    (folder / 'subset.json').write_text(json.dumps(subset), encoding='utf-8')
    text, code, _ = space.run(
        [
            'search_dataset',
            '--dataset_path',
            str(folder / 'subset.json'),
            '--k',
            '5',
            '--save_directory',
            str(folder / 'search'),
        ],
        SEARCH_LIMIT * 2,
    )
    results = folder / 'search' / 'subset.json'
    if failure_reason(text, code, success=True) or not results.is_file():
        raise TestUnavailable(
            'search_dataset wrote no results to answer (see the retrieval '
            'entry)'
        )
    arguments = [
        'answer_dataset',
        '--student_search_results_path',
        str(results),
        '--save_directory',
        str(folder / 'answers'),
    ]
    text, code, seconds = space.run(arguments, ANSWER_LIMIT + 60,
                                    'Answering with the LLM', ANSWER_LIMIT)
    call = shown_command(
        [
            'answer_dataset',
            '--student_search_results_path',
            'search/subset.json',
            '--save_directory',
            'answers',
        ]
    )
    output = folder / 'answers' / 'subset.json'
    problem = failure_reason(text, code, seconds, success=True)
    if problem or not output.is_file():
        actual = (
            problem or f'exit {code}, no answers/subset.json: {text[-300:]}'
        )
        check(
            False,
            'writes the answers file in --save_directory',
            'answers/subset.json '
            f'within {ANSWER_LIMIT} s, no traceback, exit 0',
            actual,
            call=call,
            title='answer_dataset',
        )
    else:
        questions = [
            (q['question_id'], q['question']) for q in subset['rag_questions']
        ]
        found = problems(
            output.read_text(encoding='utf-8', errors='replace'),
            questions,
            5,
            space.corpus,
            answers=True,
        )
        check(
            not found,
            (
                f'valid StudentSearchResultsAndAnswer ({seconds:.0f} s)'
                if not found
                else 'valid StudentSearchResultsAndAnswer'
            ),
            'every question kept in order, its sources, a non-empty answer',
            '; '.join(found[:4]),
            call=call,
            title='answer_dataset',
            value=f'{ANSWER_SUBSET} answers',
        )

    print_test_section('Single question')
    arguments = ['answer', QUESTION, '--k', '3']
    text, code, _ = space.run(
        arguments, ANSWER_LIMIT, 'Answering with the LLM'
    )
    problem = failure_reason(text, code, success=True) or \
        ('no answer printed' if not text.strip() else '')
    check(
        not problem,
        'answer prints an answer',
        'an answer printed, no traceback, exit 0',
        problem,
        call=shown_command(arguments),
        title='Single answer',
        value='answer printed',
    )
    arguments = ['answer', '', '--k', '3']
    text, code, _ = space.run(arguments, ERROR_TIMEOUT * 3)
    ends_with_message(
        check,
        text,
        code,
        shown_command(arguments),
        'answer handles an empty query',
        'Handles an empty query',
    )
    arguments = [
        'answer_dataset',
        '--student_search_results_path',
        'missing.json',
        '--save_directory',
        str(folder / 'none'),
    ]
    text, code, _ = space.run(arguments, ERROR_TIMEOUT * 3)
    ends_with_message(
        check,
        text,
        code,
        shown_command(arguments[:3] + ['--save_directory', 'out']),
        'answer_dataset handles a missing file',
        'Handles a missing file',
    )
    return counter


def run_answers(path: str) -> bool:
    """Grade the answers entry."""
    return report_counts('rag answers', _answers, path)
