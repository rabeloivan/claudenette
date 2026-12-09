"""The two call-me-maybe entries: static checks, then the program run with the
model."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import time
from typing import Any, Callable, Optional, Union

from tests.case_kit import check_factory, report_counts
from tests.python_tree import run_tree_tool
from tests.python_verdicts import record_mypy, skip_mypy
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, running, print_test_section
from .cases import (ACCURACY, BROKEN, OWN, SETS, SUBJECT, TIME_LIMIT,
                    PromptSet)
from .checks import (IGNORED, decoding_errors, project_errors, source_files,
                     structure_errors)
from .validator import accuracy, validity_problems
from utils.runner import run_capped

MYPY_FLAGS = [
    '--warn-return-any',
    '--warn-unused-ignores',
    '--ignore-missing-imports',
    '--disallow-untyped-defs',
    '--check-untyped-defs',
]
MODEL = 'Qwen/Qwen3-0.6B'
RUN = ['uv', 'run', '--offline', '--frozen', 'python', '-m', 'src']
SYNC_TIMEOUT = 900
ERROR_TIMEOUT = 180


def copy_tree(root: Union[str, Path], destination: Path) -> Path:
    """Copy a project, without caches, environments and outputs, to
    destination.
    """
    def ignored(directory: str, names: list[str]) -> list[str]:
        """Return the names copytree skips in a directory."""
        skip = [
            n
            for n in names
            if n in IGNORED or n == '.git' or n.endswith('.egg-info')
        ]
        if Path(directory).resolve() == (Path(root) / 'data').resolve():
            skip.append('output')
        return skip
    shutil.copytree(root, destination, ignore=ignored)
    return destination


def _static(root: Path) -> list[int]:
    """Grade the static part: structure, imports, models and the Makefile."""
    counter = [0, 0]
    check = check_factory(counter)
    print_command_execution('Python tests for call me maybe (no model needed)')
    files = [str(p) for p in source_files(root)]

    print_test_section('Type checking (the subject\'s lint flags, on src/)')
    print_command_execution('mypy ' + ' '.join(MYPY_FLAGS) + ' src')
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
            ok, diagnostic = False, 'src/ holds no Python file'
        record_mypy(ok)
        check(
            ok,
            'passes mypy with the subject\'s flags',
            'no mypy error',
            diagnostic,
            title='Type annotations',
            value='mypy passed',
        )

    print_test_section('Structure')
    errors = structure_errors(root)
    check(
        not errors,
        'pydantic classes, docstrings, public llm_sdk only',
        'every class a pydantic model, a docstring on every function and'
        ' class, no private llm_sdk member',
        '; '.join(errors[:5]),
        title='Structure',
        value='as the subject requires',
    )
    errors = decoding_errors(root)
    check(
        not errors,
        'constrained decoding reads the vocabulary and the logits',
        'calls to get_path_to_vocab_file and get_logits_from_input_ids',
        '; '.join(errors),
        title='Constrained decoding',
        value='vocabulary and logits used',
    )
    with tempfile.TemporaryDirectory(
        prefix='claudenette-cmm-static-'
    ) as directory:
        project = copy_tree(root, Path(directory) / 'project')
        errors = project_errors(project)
    check(
        not errors,
        'project files, dependencies, llm_sdk unchanged, Makefile',
        'src/__main__.py, pyproject.toml with pydantic and numpy, uv.lock, the'
        ' provided llm_sdk, the five Makefile rules',
        '; '.join(errors[:6]),
        title='Project',
        value='complete',
    )
    return counter


def model_snapshot() -> Optional[Path]:
    """The cached Qwen/Qwen3-0.6B snapshot, or None."""
    hub = os.environ.get('HF_HUB_CACHE') or os.path.join(
        os.environ.get('HF_HOME')
        or os.path.expanduser('~/.cache/huggingface'),
        'hub',
    )
    snapshots = (
        Path(hub) / ('models--' + MODEL.replace('/', '--')) / 'snapshots'
    )
    for snapshot in sorted(snapshots.glob('*')) if snapshots.is_dir() else []:
        if (snapshot / 'config.json').exists() and any(
            snapshot.glob('*.safetensors')
        ):
            return snapshot
    return None


def environment() -> dict[str, str]:
    """Return the environment of the program's runs."""
    env = {
        **os.environ,
        'HF_HUB_OFFLINE': '1',
        'TRANSFORMERS_OFFLINE': '1',
        'PYTHONDONTWRITEBYTECODE': '1',
        'UV_NO_PROGRESS': '1',
        'NO_COLOR': '1',
    }
    env.pop('VIRTUAL_ENV', None)
    return env


def run_program(
    project: Union[str, Path],
    arguments: list[str],
    timeout: float,
    limit: Optional[int] = None,
) -> tuple[str, str, Optional[int], float]:
    """(stdout, stderr, exit code or None on timeout, seconds)."""
    start = time.monotonic()
    try:
        with running('Running your program with the LLM', limit):
            done = run_capped(
                [*RUN, *arguments],
                cwd=project,
                env=environment(),
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        return (
            done.stdout,
            done.stderr,
            done.returncode,
            time.monotonic() - start,
        )
    except subprocess.TimeoutExpired as exc:
        out = (
            exc.stdout.decode(errors='replace')
            if isinstance(exc.stdout, bytes)
            else ''
        )
        return out, '', None, time.monotonic() - start


def _traceback(text: str) -> bool:
    """Whether text holds a traceback."""
    return 'Traceback (most recent call last)' in text


def _write_inputs(folder: Path, prompt_set: PromptSet) -> tuple[Path, Path]:
    """Write a prompt set's input files; return their paths."""
    folder.mkdir(parents=True, exist_ok=True)
    functions = folder / 'functions_definition.json'
    prompts = folder / 'function_calling_tests.json'
    functions.write_text(
        json.dumps(prompt_set.functions, indent=2), encoding='utf-8'
    )
    prompts.write_text(
        json.dumps(prompt_set.input_json(), indent=2), encoding='utf-8'
    )
    return functions, prompts


def _judge(
    check: Callable[..., bool],
    prompt_set: PromptSet,
    output: Path,
    stdout: str,
    stderr: str,
    code: Optional[int],
    seconds: float,
    call: str,
    label: str,
) -> None:
    """Check the program's output file against a prompt set."""
    if code is None:
        check(
            False,
            f'{label}: finishes',
            f'under {TIME_LIMIT} s',
            f'still running after ' f'{seconds:.0f} s',
            call=call,
            title=label,
        )
        return
    if _traceback(stdout + stderr) or not output.is_file():
        actual = (
            'a Python traceback: ' + (stderr or stdout).strip()[-400:]
            if _traceback(stdout + stderr)
            else f'exit {code}, no {output.name}: '
            + (stderr or stdout).strip()[-300:]
        )
        check(
            False,
            f'{label}: writes the output file',
            f'{output.name}, no traceback',
            actual,
            call=call,
            title=label,
        )
        return
    text = output.read_text(encoding='utf-8', errors='replace')
    problems = validity_problems(
        text, prompt_set.prompts, prompt_set.functions
    )
    check(not problems, f'{label}: 100% valid JSON, schema respected',
          'exactly prompt/name/parameters per prompt, declared types',
          '; '.join(problems[:4]), call=call, title=f'{label} — validity',
          value=f'{len(prompt_set.prompts)} calls valid')
    if not problems:
        right, wrong = accuracy(text, prompt_set.cases)
        total = len(prompt_set.cases)
        detail = f'{right}/{total} correct'
        check(
            right >= ACCURACY * total,
            (
                f'{label}: {detail}'
                if right >= ACCURACY * total
                else f'{label}: accuracy'
            ),
            f'at least {ACCURACY:.0%} correct function and ' 'arguments',
            detail + ': ' + '; '.join(wrong[:4]),
            call=call,
            title=f'{label} — accuracy',
            value=detail,
        )
    check(
        seconds <= TIME_LIMIT,
        (
            f'{label}: {seconds:.0f} s'
            if seconds <= TIME_LIMIT
            else f'{label}: speed'
        ),
        f'all prompts in under {TIME_LIMIT} s',
        f'{seconds:.0f} s',
        call=call,
        title=f'{label} — speed',
        value=f'{seconds:.0f} s',
    )


def _behaviour(root: Path) -> list[Any]:
    """Grade the run: the program on each prompt set with the real model."""
    missing = []
    if shutil.which('uv') is None:
        missing.append('uv is not installed')
    if model_snapshot() is None:
        missing.append(
            f'the {MODEL} model is not in the Hugging Face cache (run the '
            'program once with internet)'
        )
    if missing:
        raise TestUnavailable(
            'the program cannot run here: ' + '; '.join(missing)
        )
    counter = [0, 0]
    check = check_factory(counter)
    with tempfile.TemporaryDirectory(prefix='claudenette-cmm-') as directory:
        temp = Path(directory)
        project = copy_tree(root, temp / 'project')
        print_command_execution(
            'uv sync --offline --frozen (in a scratch copy)'
        )
        try:
            with running('Building your environment from the uv cache'):
                synced = subprocess.run(
                    ['uv', 'sync', '--offline', '--frozen'],
                    cwd=project,
                    env=environment(),
                    capture_output=True,
                    text=True,
                    timeout=SYNC_TIMEOUT,
                )
        except subprocess.TimeoutExpired:
            raise TestUnavailable('uv sync took more than 15 minutes')
        if synced.returncode != 0:
            raise TestUnavailable(
                'uv sync --offline could not build the environment from '
                'the local cache (run uv sync once with internet): '
                + synced.stderr.strip()[-300:]
            )

        print_command_execution(
            'uv run python -m src (default paths, the subject\'s inputs)'
        )
        print_test_section('Default paths: data/input to data/output')
        _write_inputs(project / 'data' / 'input', SUBJECT)
        output = project / 'data' / 'output' / 'function_calls.json'
        stdout, stderr, code, seconds = run_program(
            project, [], TIME_LIMIT + 60, TIME_LIMIT
        )
        _judge(check, SUBJECT, output, stdout, stderr, code, seconds,
               shlex.join(RUN[:2] + RUN[4:]), 'subject inputs')

        print_test_section(
            'Other prompts and functions (--functions_definition, --input, '
            '--output)'
        )
        for prompt_set in SETS:
            if prompt_set is SUBJECT:
                continue
            functions, prompts = _write_inputs(
                temp / 'inputs' / 'own', prompt_set
            )
            output = temp / 'outputs' / 'own_calls.json'
            output.parent.mkdir(parents=True, exist_ok=True)
            arguments = [
                '--functions_definition',
                str(functions),
                '--input',
                str(prompts),
                '--output',
                str(output),
            ]
            stdout, stderr, code, seconds = run_program(
                project, arguments, TIME_LIMIT + 60, TIME_LIMIT
            )
            call = shlex.join(
                RUN[:2]
                + RUN[4:]
                + [
                    '--functions_definition',
                    'functions.json',
                    '--input',
                    'prompts.json',
                    '--output',
                    'calls.json',
                ]
            )
            _judge(
                check,
                prompt_set,
                output,
                stdout,
                stderr,
                code,
                seconds,
                call,
                prompt_set.label,
            )

        print_test_section('Broken inputs (a clear error, never a traceback)')
        for index, (description, which, content) in enumerate(BROKEN):
            folder = temp / 'broken' / str(index)
            functions, prompts = _write_inputs(folder, OWN)
            target = prompts if which == 'input' else functions
            if content is None:
                target.unlink()
            else:
                target.write_text(content, encoding='utf-8')
            output = folder / 'calls.json'
            arguments = [
                '--functions_definition',
                str(functions),
                '--input',
                str(prompts),
                '--output',
                str(output),
            ]
            stdout, stderr, code, seconds = run_program(
                project, arguments, ERROR_TIMEOUT
            )
            text = (stdout + stderr).strip()
            problem = (
                'still running after the time limit'
                if code is None
                else (
                    'a Python traceback'
                    if _traceback(text)
                    else 'no message at all' if not text else ''
                )
            )
            check(
                not problem,
                f'handles {description}',
                'a clear error message, no ' 'traceback, the run ends',
                f'{problem}: {text[-300:]!r}',
                title=f'Handles {description}',
                value='clear error',
            )
    return counter


def run_static(path: str) -> bool:
    """Grade the static entry."""
    return report_counts('call-me-maybe', _static, path)


def run_behaviour(path: str) -> bool:
    """Grade the run entry."""
    return report_counts('call-me-maybe run', _behaviour, path)
