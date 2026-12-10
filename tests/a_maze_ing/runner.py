"""Project, configuration, generation and reproducibility checks for
A-Maze-ing."""
import ast
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
from typing import Any, Callable, Optional
import zipfile

from tests.case_kit import check_factory, report_counts
from tests.python_project import (
    MYPY_FLAGS,
    copy_tree,
    docstring_errors,
    makefile_errors,
    python_files,
)
from tests.python_tree import run_tree_tool
from tests.python_verdicts import record_mypy, skip_mypy
from utils.ui import print_command_execution, print_test_section

from .cases import (BONUS, INVALID, OUTPUT, PERFECT, PLAYABLE, SEEDED,
                    Generation)
from .model import FormatError, check, parse, real_dead_ends
from .program import MAIN, Program, Run, TIMEOUT, crash


def default_config(root: Path) -> Optional[str]:
    """A configuration file of the repository (subject: a default one must be
    there)."""
    for path in sorted(Path(root).iterdir()):
        if (
            path.is_file()
            and path.suffix in ('.txt', '.cfg', '.conf', '.ini', '')
            and path.name != OUTPUT
        ):
            try:
                text = path.read_text(errors='replace')
            except OSError:
                continue
            keys = {
                line.split('=', 1)[0].strip()
                for line in text.splitlines()
                if '=' in line
            }
            if {
                'WIDTH',
                'HEIGHT',
                'ENTRY',
                'EXIT',
                'OUTPUT_FILE',
                'PERFECT',
            } <= keys:
                return path.name
    return None


def seed_key(root: Path) -> Optional[str]:
    """The seed key of the default configuration file: a key whose name
    contains "seed"."""
    found = default_config(root)
    if found is None:
        return None
    for line in (Path(root) / found).read_text(errors='replace').splitlines():
        key = line.split('=', 1)[0].strip()
        if '=' in line and not key.startswith('#') and 'SEED' in key.upper():
            return key
    return None


def _archive_sources(path: Path) -> dict[str, str]:
    """{name: text} of the Python files inside a wheel or an sdist."""
    sources = {}
    if path.name.endswith('.whl'):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith('.py'):
                    sources[name] = archive.read(name).decode(
                        'utf-8', 'replace'
                    )
    else:
        with tarfile.open(path, 'r:gz') as archive:
            for member in archive.getmembers():
                if member.isfile() and member.name.endswith('.py'):
                    data = archive.extractfile(member)
                    if data is not None:
                        sources[member.name] = io.TextIOWrapper(
                            data, 'utf-8', 'replace'
                        ).read()
    return sources


def package_problems(root: Path) -> list[str]:
    """The reusable module (subject VI), checked without installing it (ruling
    5)."""
    root = Path(root)
    archives = sorted(
        p
        for p in root.iterdir()
        if p.is_file()
        and p.name.startswith('mazegen-')
        and (p.name.endswith('.whl') or p.name.endswith('.tar.gz'))
    )
    if not archives:
        return ['no mazegen-*.whl or mazegen-*.tar.gz at the repository root']
    problems = []
    for archive in archives:
        try:
            sources = _archive_sources(archive)
        except (
            OSError,
            zipfile.BadZipFile,
            tarfile.TarError,
            EOFError,
        ) as exc:
            problems.append(f'{archive.name} cannot be opened: {exc}')
            continue
        classes = []
        for name, text in sources.items():
            if Path(name).name == 'setup.py':
                continue
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            classes += [
                node.name
                for node in ast.walk(tree)
                if isinstance(node, ast.ClassDef)
            ]
        if not classes:
            problems.append(
                f'{archive.name} holds no Python class (the generator must be'
                ' a class)'
            )
    if not any(
        (root / name).is_file()
        for name in ('pyproject.toml', 'setup.py', 'setup.cfg')
    ):
        problems.append(
            'nothing to rebuild the package from (pyproject.toml, setup.py or '
            'setup.cfg)'
        )
    return problems


def _rejected(run: Run) -> str:
    """'' when an invalid configuration was refused cleanly, else what went
    wrong."""
    problem = crash(run)
    if problem:
        return problem
    if run.timed_out:
        return f'the program was still running after {TIMEOUT} s'
    if run.maze_bytes is not None:
        return 'a maze was written from an invalid configuration'
    if not run.text:
        return 'no error message'
    return ''


def _generate(
    check_case: Callable[..., bool],
    program: Program,
    case: Generation,
    seed: Optional[int] = None,
    bonus: bool = False,
    *,
    unavailable: list[str],
) -> Optional[bytes]:
    """Check one generation case: the output file and the maze it describes."""
    run = program.run(case.text(seed))
    reason = program.unavailable(run)
    if reason:
        unavailable.append(reason)
        return None
    problem = crash(run)
    if not problem and run.maze_bytes is None:
        problem = 'no maze file was written' + (
            f': {run.text[-200:]!r}' if run.text else ''
        )
    maze = None
    problems = [problem] if problem else []
    if not problems and run.maze_bytes is not None:
        try:
            maze = parse(run.maze_bytes)
        except FormatError as exc:
            problems = [f'output file: {exc}']
    if maze is not None:
        problems = check(maze, case.config, case.perfect, case.pattern)
        if bonus and not problems:
            dead = real_dead_ends(maze, maze.region(maze.entry))
            if dead:
                problems = [
                    f'{len(dead)} dead end(s) (first:'
                    f' {dead[0][0]},{dead[0][1]})'
                ]
    mode = 'PERFECT=True' if case.perfect else 'PERFECT=False'
    expected = (
        'a perfect maze: one path, no loop'
        if case.perfect
        else (
            'a playable board: corners and centre open, 2+ loops, at most 2'
            ' dead ends'
        )
    )
    if bonus:
        expected = 'a playable board with no dead end at all'
    detail = (
        f'{case.width}x{case.height}, valid'
        if not problems
        else '; '.join(problems[:3])
    )
    check_case(not problems, f'{mode}, {case.description}', expected, detail,
               call=program.call(), title=f'{mode} — {case.description}',
               value=detail)
    return run.maze_bytes if not problems else None


def _mandatory(root: Path) -> list[Any]:
    """Grade the mandatory part: structure, generation cases and errors."""
    counter: list[Any] = [0, 0]
    check_case = check_factory(counter)
    print_command_execution('Python tests for A-Maze-ing')
    files = [str(p) for p in python_files(root)]

    print_test_section('Type checking (the subject\'s lint flags)')
    print_command_execution('mypy ' + ' '.join(MYPY_FLAGS) + ' .')
    if not skip_mypy():
        try:
            ok, diagnostic = run_tree_tool(
                'mypy', files, files, root=str(root), extra_flags=MYPY_FLAGS
            )
        except subprocess.TimeoutExpired:
            ok, diagnostic = False, 'mypy timed out'
        record_mypy(ok)
        check_case(
            ok,
            'passes mypy with the subject\'s flags',
            'no mypy error',
            diagnostic,
            title='Type annotations',
            value='mypy passed',
        )

    print_test_section('Project')
    errors = docstring_errors(root)
    check_case(
        not errors,
        'a docstring on every function and class',
        'PEP 257 docstrings',
        '; '.join(errors[:5]),
        title='Docstrings',
        value='present',
    )
    check_case(
        (root / MAIN).is_file(),
        f'{MAIN} at the repository root',
        MAIN,
        'missing',
        title='Main program',
        value=MAIN,
    )
    found = default_config(root)
    check_case(
        found is not None,
        'a default configuration file',
        'a file with the six ' 'mandatory keys at the root',
        'none found',
        title='Default configuration',
        value=found or '',
    )
    check_case(
        (root / 'LICENSE.md').is_file(),
        'LICENSE.md at the repository root',
        'LICENSE.md',
        'missing',
        title='License',
        value='LICENSE.md',
    )
    problems = package_problems(root)
    check_case(
        not problems,
        'the reusable mazegen package',
        'mazegen-*.whl or .tar.gz with a ' 'class, and its build files',
        '; '.join(problems),
        title='Package',
        value='mazegen archive',
    )

    unavailable: list[str] = []
    with tempfile.TemporaryDirectory(
        prefix='claudenette-a-maze-ing-'
    ) as directory:
        temp = Path(directory)
        project = copy_tree(root, temp / 'project')
        scratch = temp / 'scratch'
        scratch.mkdir()
        errors = makefile_errors(project)
        check_case(
            not errors,
            'Makefile has install, run, debug, clean and lint',
            'the five '
            'rules, lint with flake8 and the subject\'s mypy flags',
            '; '.join(errors),
            title='Makefile',
            value='rules present',
        )
        if not (project / MAIN).is_file():
            return counter
        program = Program(project, scratch)

        print_test_section(
            'Invalid configurations (a clear message, no traceback, no maze)'
        )
        for description, text in INVALID:
            run = program.run(
                text, name='missing.txt' if text is None else None
            )
            reason = program.unavailable(run)
            if reason:
                unavailable.append(reason)
                break
            problem = _rejected(run)
            check_case(
                not problem,
                f'rejects {description}',
                'an error message, no traceback, '
                'the run ends, no maze file',
                f'{problem}; got {run.text[-200:]!r}',
                call=program.call(),
                title=f'Rejects {description}',
                value='rejected',
            )

        for title, cases in (('Perfect mazes (PERFECT=True)', PERFECT),
                             ('Playable boards (PERFECT=False)', PLAYABLE)):
            print_test_section(title)
            for case in cases:
                if unavailable:
                    break
                _generate(check_case, program, case, unavailable=unavailable)

        if not unavailable:
            # Ruling 1: the subject names no seed key. Use the one of the
            # default configuration file; without one, SEED, and only a hint if
            # it fails.
            declared = seed_key(root)
            key = declared or 'SEED'
            print_test_section(f'Reproducibility ({key}=)')
            first = program.run(SEEDED.text(seed=42, seed_key=key)).maze_bytes
            again = program.run(SEEDED.text(seed=42, seed_key=key)).maze_bytes
            other = program.run(SEEDED.text(seed=43, seed_key=key)).maze_bytes
            problem = ''
            if first is None or again is None or other is None:
                problem = f'no maze written with a {key} key'
            elif first != again:
                problem = 'the same seed gave two different mazes'
            elif first == other:
                problem = 'seeds 42 and 43 gave the same maze'
            if problem and not declared:
                unavailable.append(
                    'reproducibility could not be tested: the default '
                    'configuration file has no seed key (a key whose name '
                    f'contains "seed"), and SEED= did not work ({problem})'
                )
            else:
                check_case(
                    not problem,
                    'the same seed gives the same maze, another seed '
                    'another',
                    f'{key}=42 twice: identical files; {key}=43: a '
                    'different file',
                    problem,
                    call=program.call(),
                    title='Seed',
                    value='reproducible',
                )
    counter.extend(unavailable[:1])
    return counter


def _bonus(root: Path) -> list[Any]:
    """Grade the bonus: playable boards with no dead end."""
    counter: list[Any] = [0, 0]
    check_case = check_factory(counter)
    print_command_execution('Python tests for A-Maze-ing bonus')
    print_test_section('Playable boards with no dead end at all')
    unavailable: list[str] = []
    with tempfile.TemporaryDirectory(
        prefix='claudenette-a-maze-ing-bonus-'
    ) as directory:
        temp = Path(directory)
        project = copy_tree(root, temp / 'project')
        scratch = temp / 'scratch'
        scratch.mkdir()
        program = Program(project, scratch)
        for case in BONUS:
            if unavailable:
                break
            _generate(
                check_case, program, case, bonus=True, unavailable=unavailable
            )
    counter.extend(unavailable[:1])
    return counter


def run_mandatory(path: str) -> bool:
    """Grade the mandatory entry."""
    return report_counts('a-maze-ing', _mandatory, path)


def run_bonus(path: str) -> bool:
    """Grade the bonus entry."""
    return report_counts('a-maze-ing bonus', _bonus, path)
