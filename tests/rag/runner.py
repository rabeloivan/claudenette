"""The three RAG entries: static checks, retrieval (no model), answers (the
model)."""
import ast
import atexit
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from typing import Any, Callable, Optional, Sequence, Union

from tests.case_kit import check_factory, report_counts
from tests.call_me_maybe.runner import environment, model_snapshot
from tests.python_project import MYPY_FLAGS, crash_signal, ignored_part
from tests.python_tools import read_tree
from tests.python_tree import run_tree_tool
from tests.python_verdicts import record_mypy, skip_mypy
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, print_test_section, running
from . import data
from .checks import (local_product, model_errors, project_errors, python_files)
from .validator import load_questions, load_truth, problems, recall_at
from utils.runner import run_capped

MODEL = 'Qwen/Qwen3-0.6B'
RUN = ['uv', 'run', '--offline', '--frozen', 'python', '-m', 'src']
SHOWN = 'uv run python -m src'
SYNC_TIMEOUT = 900
# "Indexing time: at most 5 minutes for the whole corpus"
INDEX_LIMIT = 300
# "at most 90 seconds for 200 questions" (both sets: 199)
SEARCH_LIMIT = 90
ERROR_TIMEOUT = 120
ANSWER_LIMIT = 600           # the subject sets no time for answers
ANSWER_SUBSET = 5            # questions answered: generation is slow on a CPU
K = 10
THRESHOLDS = {'docs': 0.80, 'code': 0.50}
SAVE = 'data/output/search_results/UnansweredQuestions'
QUESTION = (
    'What HTTP endpoint is used to dynamically load a LoRA adapter in vLLM?'
)


def _traceback(text: str) -> bool:
    """Whether text holds a traceback."""
    return 'Traceback (most recent call last)' in text


def _failure(text: str, code: Optional[int], seconds: Optional[float] = None,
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


def _shown(arguments: Sequence[str]) -> str:
    """Return the command line shown for arguments."""
    return SHOWN + (' ' + shlex.join(arguments) if arguments else '')


class Workspace:
    """A scratch copy of the submission with the subject's data, built once per
    run."""

    def __init__(self, root: Union[str, Path]) -> None:
        """Prepare a scratch directory for the project at root."""
        self.root = Path(root)
        self.temp = Path(tempfile.mkdtemp(prefix='claudenette-rag-'))
        atexit.register(shutil.rmtree, self.temp, True)
        self.project = self.temp / 'project'
        # None: index not run yet; else whether it succeeded
        self.indexed: Any = None

    def copy(self) -> None:
        """Copy the project into the scratch directory."""
        def ignored(directory: str, names: list[str]) -> list[str]:
            """Return the names copytree skips in a directory."""
            here = (
                Path(directory)
                .resolve()
                .relative_to(self.root.resolve())
                .parts
            )
            return [n for n in names if n == '.git' or ignored_part(n)
                    or local_product(here + (n,))]
        shutil.copytree(self.root, self.project, ignore=ignored)
        self.raw, self.datasets = data.install(self.root, self.project)
        self.corpus = data.corpus_paths(self.raw)

    def sync(self) -> None:
        """Install the locked dependencies offline in the scratch copy."""
        print_command_execution(
            'uv sync --offline --frozen (in a scratch copy, with the '
            "subject's corpus in data/raw and datasets in data/datasets)"
        )
        try:
            with running('Building your environment from the uv cache'):
                done = subprocess.run(
                    ['uv', 'sync', '--offline', '--frozen'],
                    cwd=self.project,
                    env=environment(),
                    capture_output=True,
                    text=True,
                    errors='replace',
                    timeout=SYNC_TIMEOUT,
                )
        except subprocess.TimeoutExpired:
            raise TestUnavailable('uv sync took more than 15 minutes')
        if done.returncode != 0:
            raise TestUnavailable(
                'uv sync --offline could not build the environment from '
                'the local uv cache (run uv sync once with internet): '
                + done.stderr.strip()[-300:]
            )

    def run(
        self,
        arguments: Sequence[str],
        timeout: float,
        message: str = 'Running your program',
        limit: Optional[int] = None,
    ) -> tuple[str, Optional[int], float]:
        """(output text, exit code or None on timeout, seconds)."""
        start = time.monotonic()
        try:
            with running(message, limit):
                done = run_capped(
                    [*RUN, *arguments],
                    cwd=self.project,
                    env=environment(),
                    capture_output=True,
                    text=True,
                    errors='replace',
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                )
            text = (done.stdout + '\n' + done.stderr).strip()
            return text, done.returncode, time.monotonic() - start
        except subprocess.TimeoutExpired as exc:
            out = (
                exc.stdout.decode(errors='replace')
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or '')
            )
            return out.strip(), None, time.monotonic() - start


_WORKSPACES: dict[str, Any] = {}


def workspace(root: Union[str, Path]) -> Workspace:
    """The run's workspace, synced; TestUnavailable when it cannot be built
    here."""
    key = str(Path(root).resolve())
    if key in _WORKSPACES:
        if isinstance(_WORKSPACES[key], TestUnavailable):
            raise _WORKSPACES[key]
        known: Workspace = _WORKSPACES[key]
        return known
    try:
        missing = []
        if shutil.which('uv') is None:
            missing.append('uv is not installed')
        material = data.missing_material(root)
        if material:
            missing.append(material)
        if missing:
            raise TestUnavailable(
                'your pipeline cannot run here: ' + '; '.join(missing)
            )
        space = Workspace(root)
        space.copy()
        space.sync()
    except TestUnavailable as exc:
        _WORKSPACES[key] = exc
        raise
    _WORKSPACES[key] = space
    return space


def _docstring_errors(root: Union[str, Path]) -> list[str]:
    """Return the functions and classes that lack a docstring."""
    errors = []
    for relative in python_files(root):
        try:
            tree = read_tree(Path(root) / relative)
        except (SyntaxError, UnicodeError, OSError) as exc:
            errors.append(f'{relative}: {exc}')
            continue
        for node in ast.walk(tree):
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
                    f'{relative}:{node.lineno}: {kind} {node.name} has no '
                    'docstring'
                )
    return errors


def _static(root: Union[str, Path]) -> list[int]:
    """Grade the static part: structure, models, docstrings and the
    Makefile.
    """
    counter = [0, 0]
    check = check_factory(counter)
    print_command_execution(
        'Python tests for RAG against the machine (nothing runs)'
    )
    files = [str(p) for p in python_files(root)]

    print_test_section("Type checking (the subject's lint flags)")
    print_command_execution(
        'mypy ' + ' '.join(MYPY_FLAGS) + ' . (data/ and .venv excluded)'
    )
    if not skip_mypy():
        if files:
            try:
                ok, diagnostic = run_tree_tool(
                    'mypy',
                    files,
                    files,
                    root=str(root),
                    extra_flags=MYPY_FLAGS,
                )
            except subprocess.TimeoutExpired:
                ok, diagnostic = False, 'mypy timed out'
        else:
            ok, diagnostic = False, 'no Python file in the repository'
        record_mypy(ok)
        check(
            ok,
            "passes mypy with the subject's flags",
            'no mypy error',
            diagnostic,
            title='Type annotations',
            value='mypy passed',
        )

    print_test_section('Structure')
    errors = model_errors(root)
    check(
        not errors,
        "the subject's pydantic models",
        'MinimalSource, UnansweredQuestion, AnsweredQuestion, RagDataset,'
        ' MinimalSearchResults, MinimalAnswer, StudentSearchResults and'
        ' StudentSearchResultsAndAnswer, pydantic, with their fields',
        '; '.join(errors[:6]),
        title='Data models',
        value='all eight',
    )
    errors = _docstring_errors(root)
    check(
        not errors,
        'a docstring on every function and class',
        'PEP 257 docstrings',
        '; '.join(errors[:5]),
        title='Docstrings',
        value='everywhere',
    )
    errors = project_errors(root)
    check(
        not errors,
        'project layout, Fire, tqdm, Makefile',
        'src/__main__.py, pyproject.toml and uv.lock; fire and tqdm imported'
        ' and listed; the five Makefile rules',
        '; '.join(errors[:6]),
        title='Project',
        value='complete',
    )
    return counter


def _ends(check: Callable[..., bool], text: str, code: Optional[int],
          call: str, description: str, title: str,
          value: str = 'clear message') -> bool:
    """A command that must end with output: a clear message, no traceback, no
    crash."""
    problem = _failure(text, code) or ('no message at all' if not text else '')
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


def _index(space: Workspace) -> tuple[str, float]:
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
        _failure(text, code, seconds, success=True)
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
    call = _shown(arguments)
    label = f'{scope} questions'
    problem = _failure(text, code, seconds, success=True)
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
    _ends(check, text, code, _shown(arguments), 'search with no index yet',
          'Search before index')

    print_test_section('Indexing the corpus')
    problem, seconds = _index(space)
    check(
        not problem,
        f'index: {seconds:.0f} s' if not problem else 'index',
        'the index '
        f'under data/processed/, within {INDEX_LIMIT} s, no traceback, exit 0',
        problem,
        call=_shown(['index', '--max_chunk_size', '2000']),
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
        problem = _failure(text, code, success=True) or \
            ('no figure printed' if not figures else '')
        value = figures[0][:80] if figures else ''
    check(
        not problem,
        'evaluate reports recall',
        'recall figures printed, no traceback, ' 'exit 0',
        problem,
        call=_shown(arguments),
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
    problem = _failure(text, code, success=True)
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
        call=_shown(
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
    problem = _failure(text, code, success=True) or (
        'no corpus path in the output: ' + repr(text[-200:])
        if f'{data.CORPUS}/' not in text else '')
    check(
        not problem,
        'search answers one question',
        'ranked sources, each with its '
        f'data/raw/{data.CORPUS}/... path, exit 0',
        problem,
        call=_shown(arguments),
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
        shown = _shown([a.replace(str(broken) + '/', '') for a in arguments])
        _ends(check, text, code, shown, f'handles {description}',
              f'Handles {description}')
    return counter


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
        _index(space)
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
    if _failure(text, code, success=True) or not results.is_file():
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
    call = _shown(
        [
            'answer_dataset',
            '--student_search_results_path',
            'search/subset.json',
            '--save_directory',
            'answers',
        ]
    )
    output = folder / 'answers' / 'subset.json'
    problem = _failure(text, code, seconds, success=True)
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
    problem = _failure(text, code, success=True) or \
        ('no answer printed' if not text.strip() else '')
    check(
        not problem,
        'answer prints an answer',
        'an answer printed, no traceback, exit 0',
        problem,
        call=_shown(arguments),
        title='Single answer',
        value='answer printed',
    )
    arguments = ['answer', '', '--k', '3']
    text, code, _ = space.run(arguments, ERROR_TIMEOUT * 3)
    _ends(
        check,
        text,
        code,
        _shown(arguments),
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
    _ends(
        check,
        text,
        code,
        _shown(arguments[:3] + ['--save_directory', 'out']),
        'answer_dataset handles a missing file',
        'Handles a missing file',
    )
    return counter


def run_static(path: str) -> bool:
    """Grade the static entry."""
    return report_counts('rag', _static, path)


def run_retrieval(path: str) -> bool:
    """Grade the retrieval entry."""
    return report_counts('rag retrieval', _retrieval, path)


def run_answers(path: str) -> bool:
    """Grade the answers entry."""
    return report_counts('rag answers', _answers, path)
