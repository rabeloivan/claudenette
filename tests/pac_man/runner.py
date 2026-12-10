"""The two Pac-Man entries: static checks, then the program's command line and
configuration.

The game is started, never played: each run either must end with a clear
message (command-line errors) or must still be running after a few seconds
(configurations). A display the machine cannot provide makes the entry UNKNOWN,
never KO.
"""
import json
from pathlib import Path, PurePosixPath
import shlex
import subprocess
from typing import Any, Callable, Collection, Optional, Union

from tests.case_kit import check_factory
from tests.python_project import (
    MYPY_FLAGS,
    docstring_errors,
    makefile_errors,
    python_files,
)
from tests.python_tree import run_tree_tool
from tests.python_verdicts import record_mypy, skip_mypy
from utils.reporting import function_report
from utils.runner import TestInconclusive
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_section,
    print_test_unknown,
    running,
)
from utils.result_lines import print_exercise_result

from .checks import (
    LAUNCHER,
    maze_package,
    management_directory,
    packaging_files,
)
from .config import (
    find_config,
    mutate_numbers,
    redirect_scores,
    with_comments,
    without_comments,
)
from .program import ALIVE, END_LIMIT, Program, Run, shows_traceback

SHOWN = 'python3 ' + LAUNCHER


# Configuration helpers
# --------------------------------------------------------------


# Entries
# -----------------------------------------------------------------------------

def _static(root: Path) -> list[int]:
    """Grade the static part: structure, library, README and configuration."""
    counter = [0, 0]
    check = check_factory(counter)
    print_command_execution('Python tests for Pac-Man (nothing runs)')
    files = [str(p) for p in python_files(root)]

    print_test_section("Type checking (the subject's lint flags)")
    print_command_execution(
        'mypy ' + ' '.join(MYPY_FLAGS) + ' . (virtual environments and '
        'build output excluded)'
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

    print_test_section('Project')
    errors = docstring_errors(root)
    check(
        not errors,
        'a docstring on every function and class',
        'PEP 257 docstrings',
        '; '.join(errors[:5]),
        title='Docstrings',
        value='everywhere',
    )
    errors = makefile_errors(root)
    check(
        not errors,
        'Makefile rules',
        'install, run, debug, clean and lint (flake8 and mypy '
        "with the subject's flags)",
        '; '.join(errors[:5]),
        title='Makefile',
        value='five rules',
    )
    launcher = (Path(root) / LAUNCHER).is_file()
    check(
        launcher,
        f'{LAUNCHER} at the repository root',
        f'{LAUNCHER} (the subject runs ' f'"{SHOWN} config.json")',
        f'no {LAUNCHER} at the root',
        title='Launcher',
        value=LAUNCHER,
    )

    print_test_section('Maze, packaging and project management')
    module, how = maze_package(root)
    check(
        module is not None,
        'the maze comes from the assigned package',
        'an imported maze package from outside your repository, shipped as a'
        ' wheel or sdist or declared as a dependency (never your own'
        ' generator)',
        how,
        title='External maze package',
        value=f'{module}, {how}' if module else '',
    )
    found = packaging_files(root)
    check(
        bool(found),
        'a packaging script or spec at the root',
        'a root file that builds the package (a .spec, or a script or Makefile'
        ' running PyInstaller, Nuitka, cx_Freeze, butler...)',
        'no root file names a packaging tool',
        title='Packaging',
        value=', '.join(found),
    )
    directory = management_directory(root)
    check(
        directory is not None,
        'a project-management subdirectory',
        'a subdirectory holding your project-management documents (named for'
        ' them, or linked from the README\'s Project Management section)',
        'no such subdirectory with documents in it',
        title='Project management',
        value=f'{directory}/' if directory else '',
    )
    return counter


def _ended(check: Callable[..., bool], run: Run, description: str,
           call: str, title: str) -> None:
    """A command-line error: the program ends, says why, no traceback."""
    problem = (
        'still running after ' + f'{END_LIMIT} s'
        if run.alive
        else (
            'a Python traceback: ' + run.tail()
            if shows_traceback(run.output)
            else (
                run.ending()
                if run.killed
                else 'no message at all' if not run.lines else ''
            )
        )
    )
    check(
        not problem,
        description,
        'a clear message, no traceback, the program ends',
        problem,
        call=call,
        title=title,
        value='clear message',
    )


def _started(
    check: Callable[..., bool],
    run: Run,
    description: str,
    call: str,
    title: str,
    baseline: Optional[Collection[str]] = None,
    value: str = 'still running',
) -> bool:
    """A configuration: the game is still running after ALIVE s, with no
    traceback; with a baseline, it also printed a message the student's own
    config does not."""
    problem = ''
    if shows_traceback(run.output):
        problem = 'a Python traceback: ' + run.tail()
    elif not run.alive:
        problem = run.ending() + (
            ': ' + run.tail() if run.lines else ', with no message'
        )
    elif baseline is not None:
        new = [line for line in run.lines if line not in baseline]
        if not new:
            problem = (
                f'still running after {ALIVE} s, but no message about the'
                ' faulty values (nothing printed that your own configuration'
                ' does not print)'
            )
        else:
            value = new[0][:80]
    expected = (
        f'still running after {ALIVE} s, no traceback'
        if baseline is None
        else (
            f'a message about the faulty values, still running after {ALIVE}'
            ' s, no traceback'
        )
    )
    check(
        not problem,
        description,
        expected,
        problem,
        call=call,
        title=title,
        value=value,
    )
    return not problem


def _run(root: Path) -> tuple[list[int], list[str]]:
    """Grade the program with faulty command lines and configurations."""
    print_command_execution(
        f'{SHOWN} with faulty command lines and configurations (in a '
        'scratch copy; the game is started, never played)'
    )
    program = Program(root)
    with running('Checking that your game can open a window here'):
        program.prepare()
    project = program.project
    counter = [0, 0]
    check = check_factory(counter)
    notes: list[str] = []

    def unknown(description: str, title: str, call: str, expected: str,
                why: str, note: str) -> None:
        """Count and print a case with no verdict."""
        print_test_unknown(
            counter[1] + 1,
            description,
            presentation=CasePresentation(
                title, call=call, expected=expected, actual=why
            ),
        )
        notes.append(note)

    config = find_config(program.root)

    print_test_section('Command line (a clear message, never a traceback)')
    (project / 'folder.json').mkdir(exist_ok=True)
    (project / 'notes.json').write_text(
        'These are notes, not JSON.\n', encoding='utf-8'
    )
    (project / 'broken.json').write_text(
        '{\n    "lives": 3,\n    "levels": [\n', encoding='utf-8'
    )
    cases = [
        ('no argument', [], 'No argument'),
        ('two arguments', [config or 'config.json'] * 2, 'Two arguments'),
        ('a missing file', ['missing.json'], 'Missing file'),
        ('a directory', ['folder.json'], 'Directory'),
        ('a file that is not JSON', ['notes.json'], 'Not JSON'),
        ('malformed JSON', ['broken.json'], 'Malformed JSON'),
    ]
    for description, arguments, title in cases:
        run = program.run(arguments, until_end=True)
        _ended(
            check,
            run,
            f'handles {description}',
            shlex.join([SHOWN, *arguments]),
            title,
        )

    print_test_section('Your configuration')
    if config is None:
        check(
            False,
            'a configuration file',
            'the .json your Makefile\'s run rule passes, or '
            'one at the root',
            'none found',
            title='Configuration file',
        )
        return counter, notes
    folder = PurePosixPath(config).parent

    def beside(name: str) -> str:
        """The argument for a file placed beside the configuration."""
        return str(folder / name) if str(folder) != '.' else name

    run = program.run([config], until_end=False)
    baseline = set(run.lines)
    _started(
        check,
        run,
        f'{config} starts the game',
        shlex.join([SHOWN, config]),
        'Your configuration',
    )
    text = (program.root / config).read_text(
        encoding='utf-8', errors='replace'
    )
    commented = beside('claudenette_comments.json')
    (project / commented).write_text(with_comments(text), encoding='utf-8')
    run = program.run([commented], until_end=False)
    _started(check, run, 'lines starting with # are ignored',
             f'{SHOWN} {commented}  (# lines added to {config})',
             'Comment lines')

    print_test_section(
        'Faulty configuration (clamp to defaults, log a message, continue)'
    )
    try:
        data = json.loads(without_comments(text))
    except ValueError:
        data = None
    faulty = [
        (
            'an unknown key is ignored',
            'claudenette_unknown_key.json',
            'Unknown key',
            False,
            lambda d: (
                {**d, 'claudenette_unknown_key': [1, 'two']}
                if isinstance(d, dict)
                else d
            ),
        ),
        (
            'every number set to -1',
            'claudenette_negative.json',
            'Negative values',
            True,
            lambda d: mutate_numbers(d, -1),
        ),
        (
            'every number set to "x"',
            'claudenette_text.json',
            'Values of the wrong type',
            True,
            lambda d: mutate_numbers(d, 'x'),
        ),
        (
            'every key missing ({})',
            'claudenette_empty.json',
            'Missing keys',
            True,
            lambda d: {},
        ),
    ]
    for description, name, title, message, change in faulty:
        name = beside(name)
        call = f'{SHOWN} {name}  ({description} in {config})'
        if data is None:
            unknown(
                description,
                title,
                call,
                'the game keeps running',
                f'{config} is not JSON once its comment lines are removed',
                f'{config} could not be read as JSON once its whole-line'
                ' comments were removed, so the faulty configurations could'
                ' not be built from it.',
            )
            continue
        (project / name).write_text(
            json.dumps(change(data), indent=4), encoding='utf-8'
        )
        run = program.run([name], until_end=False)
        _started(
            check, run, description, call, title, baseline if message else None
        )

    title = 'Corrupted highscore file'
    scores_config = beside('claudenette_scores_config.json')
    call = f'{SHOWN} {scores_config}  (its highscore file is not JSON)'
    redirected, targets, why = redirect_scores(data) if data is not None \
        else (None, [], 'is not JSON once its comment lines are removed')
    if not targets:
        unknown(
            'a corrupted highscore file',
            title,
            call,
            'the game keeps running',
            f'{config} {why}',
            f'{config} {why}, so a corrupted highscore file could not be'
            ' set up.',
        )
    else:
        # The game may resolve the path from its working directory or from the
        # configuration's folder: the corrupted file is in both.
        for target in targets:
            for place in {project / target, project / str(folder) / target}:
                place.parent.mkdir(parents=True, exist_ok=True)
                place.write_text(
                    '{"scores": [ this is not json', encoding='utf-8'
                )
        (project / scores_config).write_text(json.dumps(redirected, indent=4),
                                             encoding='utf-8')
        run = program.run([scores_config], until_end=False)
        _started(check, run, 'a corrupted highscore file', call, title)
    return counter, notes


def _report(name: str, body: Callable[[Path], Any],
            path: Union[str, Path]) -> bool:
    """Grade an entry's body and print its result."""
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    with function_report(name) as group:
        result = body(root)
        counter, notes = result if isinstance(result, tuple) else (result, [])
        passed, total = counter
        print_exercise_result(name, passed, total)
        success: bool = total > 0 and passed == total
        if group is not None:
            group.success = success
        if success and notes:
            raise TestInconclusive(' '.join(notes))
        return success


def run_static(path: str) -> bool:
    """Grade the static entry."""
    return _report('pac-man', _static, path)


def run_program(path: str) -> bool:
    """Grade the program entry."""
    return _report('pac-man run', _run, path)
