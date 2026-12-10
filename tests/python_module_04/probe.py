"""Private child-process driver: run a Data Archivist program in scratch
directories.

Each run gets its own temporary directory holding a readable fragment, an
unreadable file and a directory, with sys.argv, stdin, stdout and stderr
replaced. open() is wrapped to record every file object and its mode, so files
left open and the files a call writes are known without imposing wording.
"""
import builtins
import contextlib
import inspect
import io
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import traceback
from typing import Any, Callable, Iterable, Iterator, Optional

# Claudenette's shared result type; the probe directory stays sys.path[0].
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.python_result import ProbeResult, write_results  # noqa: E402
del sys.path[0]

RUN_SECONDS = 3
FRAGMENT = ('[FRAGMENT 001] Digital preservation protocols established 2087\n'
            '[FRAGMENT 002] Knowledge must survive the entropy wars\n'
            '[FRAGMENT 003] Every byte saved is a victory against oblivion\n')
TRANSFORMED = ''.join(line + '#\n' for line in FRAGMENT.splitlines())


class Timeout(Exception):
    """A probe ran past its time limit."""


def _alarm(signum: int, frame: Any) -> None:
    """Stop a probe that ran past its time limit."""
    raise Timeout(f'no result within {RUN_SECONDS} seconds')


def expected_saves(text: str) -> set[str]:
    """'#' at the end of each line, with or without the source's final
    newline."""
    lines = text.splitlines()
    marked = '\n'.join(line + '#' for line in lines)
    return {marked, marked + '\n'}


class Workspace:
    """A scratch directory holding the files an exercise reads."""

    def __init__(self, files: Optional[dict[str, str]] = None) -> None:
        """Create the workspace with the subject's files, or the given ones."""
        self.root = Path(tempfile.mkdtemp(prefix='claudenette-archive-'))
        (self.root / 'ancient_fragment.txt').write_text(
            FRAGMENT, encoding='utf-8'
        )
        (self.root / 'folder').mkdir()
        locked = self.root / 'locked.txt'
        locked.write_text('secret\n', encoding='utf-8')
        locked.chmod(0)
        for name, content in (files or {}).items():
            (self.root / name).write_text(content, encoding='utf-8')
        self.before = self.listing()

    def listing(self) -> set[str]:
        """Return the names of the files in the workspace."""
        return {p.name for p in self.root.iterdir()}

    def read(self, name: str) -> Optional[str]:
        """Return a workspace file's text, or None."""
        try:
            return (self.root / name).read_text(encoding='utf-8')
        except OSError:
            return None

    def cleanup(self) -> None:
        """Remove the workspace."""
        (self.root / 'locked.txt').chmod(0o600)
        shutil.rmtree(self.root, ignore_errors=True)


class Run:
    """One run of the program: output, errors and the files it opened."""

    def __init__(self) -> None:
        """Start with no output and no opened file."""
        self.output = self.errors = ''
        self.error: Optional[str] = None
        self.opened: list[tuple[Any, str]] = []        # (file object, mode)
        self.namespace: dict[str, Any] = {}
        # secure_archive: (arguments, opened before, opened after)
        self.calls: list[Any] = []

    def unclosed(self) -> list[str]:
        """Return the names of the files left open."""
        return [
            getattr(f, 'name', '?') for f, _ in self.opened if not f.closed
        ]

    def describe(self) -> str:
        """Describe the run's error and the end of its output."""
        text = f'{self.error}; ' if self.error else ''
        return (
            text
            + f'stdout ends {self.output[-200:]!r}, stderr'
            f' {self.errors[-200:]!r}'
        )


@contextlib.contextmanager
def recording(run: Run) -> Iterator[None]:
    """Record every file the program opens during the block."""
    original = builtins.open

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        """Open a file and record it with its mode."""
        handle = original(*args, **kwargs)
        mode = args[1] if len(args) > 1 else kwargs.get('mode', 'r')
        run.opened.append((handle, mode))
        return handle
    builtins.open = wrapped
    try:
        yield
    finally:
        builtins.open = original


def run_program(source: str, workspace: Workspace, argv: Iterable[str] = (),
                stdin: str = '') -> Run:
    """Run the program as __main__ in a workspace; return the run."""
    run = Run()
    out, err = io.StringIO(), io.StringIO()
    saved = sys.argv, sys.stdin, os.getcwd()
    sys.argv = [Path(source).name, *argv]
    sys.stdin = io.StringIO(stdin)
    os.chdir(workspace.root)
    run.namespace = {'__name__': '__main__', '__file__': source,
                     '__builtins__': builtins}

    def tracer(frame: Any, event: str, arg: Any) -> Any:
        """Trace calls of secure_archive in the student's source."""
        if event != 'call' or frame.f_code.co_filename != source \
                or frame.f_code.co_name != 'secure_archive':
            return None
        code = frame.f_code
        record = [
            [
                frame.f_locals.get(n)
                for n in code.co_varnames[
                    : code.co_argcount + code.co_kwonlyargcount
                ]
            ],
            len(run.opened),
            None,
        ]
        run.calls.append(record)

        def local(frame: Any, event: str, arg: Any) -> Any:
            """Count the files opened when secure_archive returns."""
            if event == 'return':
                record[2] = len(run.opened)
            return local
        return local
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_SECONDS)
    try:
        code = compile(Path(source).read_bytes(), source, 'exec')
        with (
            recording(run),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            sys.settrace(tracer)
            try:
                exec(code, run.namespace)
            finally:
                sys.settrace(None)
    except SystemExit as exc:
        if exc.code not in (None, 0):
            run.error = f'exit status {exc.code}'
    except BaseException as exc:
        run.error = ''.join(
            traceback.format_exception_only(type(exc), exc)
        ).strip()
    finally:
        signal.alarm(0)
        sys.argv, sys.stdin = saved[0], saved[1]
        os.chdir(saved[2])
    run.output, run.errors = out.getvalue(), err.getvalue()
    return run


def by_order(function: Callable[..., Any]) -> Callable[..., Any]:
    """Call secure_archive with its three parameters in declaration order,
    whether the optional ones are positional or keyword-only."""
    parameters = list(inspect.signature(function).parameters.values())

    def invoke(*values: Any) -> Any:
        """Call secure_archive with values in declaration order."""
        args: list[Any] = []
        kwargs: dict[str, Any] = {}
        for parameter, value in zip(parameters, values):
            if parameter.kind is inspect.Parameter.KEYWORD_ONLY:
                kwargs[parameter.name] = value
            else:
                args.append(value)
        return function(*args, **kwargs)
    return invoke


def call(
    function: Callable[..., Any], workspace: Workspace, *args: Any
) -> tuple[Any, str, Optional[str], list[tuple[Any, str]]]:
    """(value, stdout, error, opened) of one call made inside the workspace."""
    run = Run()
    out = io.StringIO()
    previous = os.getcwd()
    os.chdir(workspace.root)
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(RUN_SECONDS)
    try:
        with recording(run), contextlib.redirect_stdout(out):
            value = function(*args)
        return value, out.getvalue(), None, run.opened
    except BaseException as exc:
        return None, out.getvalue(), f'{type(exc).__name__}: {exc}', run.opened
    finally:
        signal.alarm(0)
        os.chdir(previous)


class Checks:
    """Probes of one exercise, run in a child process."""

    def __init__(self, exercise: int, source: str) -> None:
        """Start the probes of one exercise of source."""
        self.exercise = exercise
        self.source = source
        self.results: list[ProbeResult] = []
        self.spaces: list[Workspace] = []

    def add(self, description: str, ok: Any, expected: Any,
            actual: Any = '') -> None:
        """Record one probe result."""
        self.results.append(ProbeResult.of(description, ok, expected, actual))

    def space(self, files: Optional[dict[str, str]] = None) -> Workspace:
        """Return a new workspace, removed when the probes end."""
        workspace = Workspace(files)
        self.spaces.append(workspace)
        return workspace

    def run(self, argv: Iterable[str] = (), stdin: str = '',
            files: Optional[dict[str, str]] = None) -> tuple[Run, Workspace]:
        """Run the program in a new workspace; return the run and the
        workspace.
        """
        workspace = self.space(files)
        return run_program(self.source, workspace, argv, stdin), workspace

    def survives(self, description: str, run: Run,
                 mention: Optional[str] = None) -> None:
        """Check that a run raised nothing and printed something."""
        ok: Any = run.error is None and (run.output + run.errors).strip()
        if ok and mention:
            ok = mention in run.output + run.errors
        self.add(
            description,
            ok,
            'no crash' + (f', mentions {mention!r}' if mention else ''),
            run.describe(),
        )

    def closes(self, description: str, run: Run) -> None:
        """Check that a run closed every file it opened."""
        left = run.unclosed()
        self.add(
            description,
            run.opened and not left,
            'every opened file closed',
            'left open: ' + ', '.join(left) if left else 'no file opened',
        )

    # -- ex0-ex2 shared reading
    # -------------------------------------------------
    def reading(self) -> None:
        """Check exercises 0 to 2: usage without arguments and paths
        that cannot be read.
        """
        run, _ = self.run()
        self.survives('without arguments it prints a usage message', run)
        for name, label in (('missing.txt', 'a nonexistent file'),
                            ('locked.txt', 'an unreadable file'),
                            ('folder', 'a directory')):
            if name == 'locked.txt' and os.geteuid() == 0:
                continue  # root reads anything; the case cannot be built.
            run, _ = self.run([name], '\n')
            self.survives(f'{label} is reported without crashing', run, name)
            if self.exercise == 2:
                self.stderr_only(
                    f'{label}: the error goes to stderr with a prefix', run
                )
        run, _ = self.run(['ancient_fragment.txt'], '\n')
        self.add(
            'a regular file is displayed as cat would',
            run.error is None and FRAGMENT in run.output,
            'the file content, unchanged',
            run.describe(),
        )
        self.closes('the file is closed', run)

    def stderr_only(self, description: str, run: Run) -> None:
        """Check that error lines go to stderr with a prefix, and none
        to stdout.
        """
        lines = [line for line in run.errors.splitlines() if 'Errno' in line]
        prefixed = [
            line for line in lines if line.startswith('[') and ']' in line
        ]
        leaked = [line for line in run.output.splitlines() if 'Errno' in line]
        self.add(description, run.error is None and prefixed and not leaked,
                 'a [PREFIX] line with the error on stderr, none on stdout',
                 f'stderr {run.errors!r}, stdout error lines {leaked!r}')

    # -- ex1/ex2 saving
    # ---------------------------------------------------------
    def saving(self) -> None:
        """Check exercises 1 and 2: saving the archive file."""
        run, space = self.run(['ancient_fragment.txt'], '\n')
        self.add(
            'the transformed content is displayed',
            run.error is None and TRANSFORMED in run.output,
            "each line ending with '#'",
            run.describe(),
        )
        self.add('an empty name saves nothing', run.error is None
                 and space.listing() == space.before, 'no new file',
                 f'new files: {sorted(space.listing() - space.before)}')
        run, space = self.run(['ancient_fragment.txt'], 'saved.txt\n')
        self.add(
            "the saved file has '#' at the end of each line",
            run.error is None
            and space.read('saved.txt') in expected_saves(FRAGMENT),
            repr(TRANSFORMED),
            run.describe() if run.error else repr(space.read('saved.txt')),
        )
        self.closes('every file is closed after saving', run)
        run, space = self.run(
            ['ancient_fragment.txt'],
            'saved.txt\n',
            {
                'saved.txt': 'old content that is much longer than the new\n'
                * 9
            },
        )
        self.add(
            'an existing file is replaced',
            space.read('saved.txt') in expected_saves(FRAGMENT),
            repr(TRANSFORMED),
            repr(space.read('saved.txt')),
        )
        run, space = self.run(
            ['plain.txt'], 'out.txt\n', {'plain.txt': 'first\nsecond'}
        )
        self.add(
            'a last line without newline is marked too',
            space.read('out.txt') in expected_saves('first\nsecond'),
            "'first#\\nsecond#' (final newline optional)",
            repr(space.read('out.txt')),
        )
        run, _ = self.run(['ancient_fragment.txt'], 'missing_dir/out.txt\n')
        self.survives(
            'an unwritable destination is reported without crashing', run
        )
        if self.exercise == 2:
            self.stderr_only(
                'the save error goes to stderr with a prefix', run
            )

    # -- ex3 ------------------------------------------------------------------
    def vault(self) -> None:
        """Check exercise 3: secure_archive's results and errors."""
        run, space = self.run()
        self.survives('the program runs', run)
        archive = run.namespace.get('secure_archive')
        if not inspect.isfunction(archive):
            self.add(
                'secure_archive() is defined', False, 'a function', 'missing'
            )
            return

        def result_ok(value: Any, success: bool) -> bool:
            """Whether a result is a (success, str) tuple with the
            expected success.
            """
            return (
                type(value) is tuple
                and len(value) == 2
                and value[0] is success
                and type(value[1]) is str
            )
        workspace = self.space()
        value, _, error, opened = call(
            archive, workspace, 'ancient_fragment.txt'
        )
        self.add(
            'secure_archive(name) reads the file',
            error is None and value == (True, FRAGMENT),
            repr((True, FRAGMENT)),
            error or repr(value),
        )
        self.add(
            'files are closed by the with statement',
            all(f.closed for f, _ in opened),
            'no file left open',
            'a file was left open',
        )
        for name, label in (
            ('/not/existing/file', 'a nonexistent file'),
            ('locked.txt', 'an unreadable file'),
            ('folder', 'a directory'),
        ):
            if name == 'locked.txt' and os.geteuid() == 0:
                continue
            value, _, error, _ = call(archive, workspace, name)
            self.add(
                f'reading {label} returns (False, message)',
                error is None and result_ok(value, False) and value[1].strip(),
                '(False, <error message>)',
                error or repr(value),
            )
        # The write action is the student's choice: take it from the program's
        # own call that opened a file for writing.
        action = None
        for arguments, start, end in run.calls:
            modes = [
                str(mode)
                for _, mode in run.opened[
                    start:end if end is not None else None
                ]
            ]
            if len(arguments) > 1 and any(
                flag in m for m in modes for flag in 'wax+'
            ):
                action = arguments[1]
                break
        writes = action is not None
        self.add(
            'the program writes a file through secure_archive',
            writes,
            'a secure_archive(name, action, content) call that writes a file',
            'no such call during the run',
        )
        if action is None:
            return
        target = self.space(
            {'out.txt': 'previous content, longer than the new one\n'}
        )
        text = 'line one\nline two\n'
        value, _, error, opened = call(
            by_order(archive), target, 'out.txt', action, text
        )
        self.add(
            'writing returns (True, message) and replaces the file',
            error is None
            and result_ok(value, True)
            and target.read('out.txt') == text,
            f'(True, <message>) and the file equal to {text!r}',
            error or f'{value!r}, file {target.read("out.txt")!r}',
        )
        self.add(
            'the written file is closed',
            all(f.closed for f, _ in opened),
            'no file left open',
            'a file was left open',
        )
        value, _, error, _ = call(
            by_order(archive), target, 'missing_dir/out.txt', action, text
        )
        self.add(
            'a failed write returns (False, message)',
            error is None and result_ok(value, False) and value[1].strip(),
            '(False, <error message>)',
            error or repr(value),
        )

    def check(self) -> list[ProbeResult]:
        """Run the probes of the exercise and return their results."""
        try:
            if self.exercise < 3:
                self.reading()
                if self.exercise > 0:
                    self.saving()
            else:
                self.vault()
        finally:
            for workspace in self.spaces:
                workspace.cleanup()
        return self.results


def main() -> None:
    """Probe one exercise and write the results to the metadata file."""
    source, exercise, metadata = sys.argv[1:]
    source = str(Path(source).resolve())
    results = Checks(int(exercise), source).check()
    write_results(metadata, results)


if __name__ == '__main__':
    main()
