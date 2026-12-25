import locale
import os
import selectors
import signal
import subprocess
import resource
import time
from typing import IO, Any, Optional, Sequence, Union, cast

from utils.build_dir import built_path

# Expected crash probes must not leave `core` files in the graded directory.
# Lower only this process's soft limit; children (including cc) inherit it.
_, core_hard_limit = resource.getrlimit(resource.RLIMIT_CORE)
resource.setrlimit(resource.RLIMIT_CORE, (0, core_hard_limit))
RUNTIME_ISSUES = []
# Opens the line a crash adds to the program's output.
CRASH_MARKER = '[crashed: '
SIGNAL_NAMES = {
    signal.SIGILL: 'illegal instruction',
    signal.SIGTRAP: 'trap',
    signal.SIGABRT: 'abort',
    signal.SIGBUS: 'bus error',
    signal.SIGFPE: 'floating point exception',
    signal.SIGKILL: 'killed',
    signal.SIGSEGV: 'segmentation fault',
    signal.SIGPIPE: 'broken pipe',
    signal.SIGTERM: 'terminated',
}


def signal_text(number: int) -> str:
    """Name a signal as a shell does: 'segmentation fault (signal 11)'."""
    names = {int(key): name for key, name in SIGNAL_NAMES.items()}
    if number in names:
        return f'{names[number]} (signal {number})'
    return f'signal {number}'


class TestUnavailable(RuntimeError):
    """A required test cannot establish a verdict in the current
    environment."""


class TestInconclusive(TestUnavailable):
    """A check ran, but its finding has no established verdict: never a
    failure.

    The entry becomes UNKNOWN and the message is printed after the status, so
    the student sees why. Raised after every other case of the entry has
    passed."""


# Make the allocator hand back DIRTY memory to whatever we run.
#
# tests/free_tracker.c poisons malloc for harness-built binaries, but the
# whole-program projects (bsq, rush01, rush02, the C10 Makefile exercises)
# build their own binary through make, so nothing links the tracker and their
# malloc returns the freshly-zeroed pages the OS supplies. That silently hides
# a whole class of bug: a mutation probe over bsq found `ft_memset(&map, 0,
# sizeof(t_map))`, two '\0' terminators and a zeroed length could all be
# deleted while the tests still passed, purely because the memory happened to
# already be zero.
#
# Both libcs can do this natively, so it costs nothing and needs no cooperation
# from the student's Makefile. Each variable is simply ignored by the other
# platform:
#   MALLOC_PERTURB_ (glibc)  - allocated bytes become (byte)(v ^ 0xff); 85
#                              gives 0xAA, matching free_tracker's poison.
#   MallocScribble  (macOS)  - allocated memory filled with 0xAA, freed 0x55.
#
# This is not a trick: malloc has never promised zeroed memory, so correct code
# already initialises what it allocates.
DIRTY_ALLOC_ENV = {
    "MALLOC_PERTURB_": "85",
    "MallocScribble": "1",
}

# What a graded program may write before it is stopped. communicate() kept
# every byte: a loop missing its i++ pushed the grader past 250 MB, and a
# program writing 64 KiB blocks forever to 4.9 GB inside its 2 s timeout. No
# expected output comes near this; a program that reaches it has failed the
# case whatever it printed.
OUTPUT_LIMIT = 16 * 1024 * 1024
OUTPUT_LIMIT_MARKER = f"[output exceeded {OUTPUT_LIMIT // (1024 * 1024)} MiB]"
# what a pipe reported writable accepts without blocking (POSIX PIPE_BUF)
_PIPE_CHUNK = 512
PS_TIMEOUT = 5


class OutputLimitExceeded(subprocess.TimeoutExpired):
    """The program wrote more than OUTPUT_LIMIT bytes and was stopped.

    A TimeoutExpired, so every caller that already turns a hang into a failed
    case (rather than a grader CRASH) handles a runaway writer the same way."""

    def __str__(self) -> str:
        """Describe the command and the output cap it exceeded."""
        return (
            f"Command '{self.cmd}' wrote more than"
            f" {OUTPUT_LIMIT // (1024 * 1024)} MiB of output"
        )


def kill_group(process: subprocess.Popen) -> None:
    """SIGKILL the program's whole process group, which it leads
    (start_new_session).

    A program that forks and exits used to leave its child running after the
    run, holding the output pipe open until the timeout blamed the program for
    a hang."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def descendants(pid: int) -> list[int]:
    """Return every process started below pid, none when ps cannot tell."""
    try:
        listed = subprocess.run(
            ["ps", "-A", "-o", "pid=,ppid="],
            capture_output=True, text=True, timeout=PS_TIMEOUT,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    children: dict[int, list[int]] = {}
    for row in listed.splitlines():
        child, parent = map(int, row.split())
        children.setdefault(parent, []).append(child)
    found = [pid]
    for parent in found:
        found.extend(children.get(parent, []))
    return found[1:]


def kill_running(process: subprocess.Popen) -> None:
    """SIGKILL a program that has not ended, with all it started.

    A child in a session of its own is outside the group: a sandbox worker in
    an endless loop kept a core busy after the grading. It is found through
    its parents, so before any of them dies."""
    below = descendants(process.pid) if process.poll() is None else []
    _kill_started(process, below)


def _kill_started(process: subprocess.Popen, below: list[int]) -> None:
    """SIGKILL a program's group and the descendants listed before it was
    asked to stop."""
    kill_group(process)
    for pid in below:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def _exists(pid: int) -> bool:
    """Whether a process of this user has that number."""
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def stop_running(process: subprocess.Popen, grace: float) -> None:
    """Ask a program to end, then SIGKILL what is left of all it started.

    The list comes first: a program that obeys leaves its children without a
    parent."""
    below = descendants(process.pid) if process.poll() is None else []
    end_started(process, below, grace)


def end_started(
    process: subprocess.Popen, below: list[int], grace: float
) -> None:
    """SIGTERM a program's group, then SIGKILL it and the listed descendants
    after grace seconds.

    The descendants get that time too: a virtual display then removes its lock
    file."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and (
        process.poll() is None or any(map(_exists, below))
    ):
        time.sleep(0.02)
    _kill_started(process, below)
    try:
        process.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        pass


def _exchange(
    process: subprocess.Popen,
    input_bytes: Optional[bytes],
    timeout: Optional[float],
    limit: Optional[int],
) -> tuple[tuple[Optional[bytes], Optional[bytes]], Optional[str]]:
    """Feed stdin and read stdout/stderr together, as communicate() does, but
    stop at the deadline or at `limit` bytes. Once the program itself exits,
    its group is killed, so a descendant holding a pipe open cannot keep the
    read waiting. A program that closes its outputs is still running: the
    deadline holds until it exits.

    Returns (stdout, stderr, why) where why is None, 'timeout' or 'limit'."""
    chunks: dict[IO[bytes], list[bytes]] = {}
    total = 0
    deadline = None if timeout is None else time.monotonic() + timeout
    group_killed = False
    with selectors.DefaultSelector() as selector:
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                chunks[stream] = []
                selector.register(stream, selectors.EVENT_READ)
        if process.stdin is not None:
            if input_bytes:
                selector.register(process.stdin, selectors.EVENT_WRITE)
            else:
                process.stdin.close()
        view, offset = memoryview(input_bytes or b""), 0
        while selector.get_map():
            if not group_killed and process.poll() is not None:
                kill_group(process)
                group_killed = True
            wait = 0.05
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return _joined(chunks, process), "timeout"
                wait = min(wait, remaining)
            for key, _ in selector.select(wait):
                stream = cast(IO[bytes], key.fileobj)
                if stream is process.stdin:
                    try:
                        offset += os.write(
                            stream.fileno(),
                            view[offset:offset + _PIPE_CHUNK],
                        )
                    except BrokenPipeError:
                        offset = len(view)
                    if offset >= len(view):
                        selector.unregister(stream)
                        stream.close()
                    continue
                data = os.read(stream.fileno(), 65536)
                if not data:
                    selector.unregister(stream)
                    stream.close()
                    continue
                chunks[stream].append(data)
                total += len(data)
                if limit is not None and total > limit:
                    return _joined(chunks, process), "limit"
    why = None if _exits_by(process, deadline) else "timeout"
    if not group_killed:
        kill_group(process)
    return _joined(chunks, process), why


def _exits_by(process: subprocess.Popen, deadline: Optional[float]) -> bool:
    """Wait for the program to exit; whether it did before the deadline."""
    remaining = None
    if deadline is not None:
        remaining = max(0.0, deadline - time.monotonic())
    try:
        process.wait(remaining)
    except subprocess.TimeoutExpired:
        return False
    return True


def _joined(
    chunks: dict[IO[bytes], list[bytes]], process: subprocess.Popen
) -> tuple[Optional[bytes], Optional[bytes]]:
    """Join the captured chunks of a process's stdout and stderr."""
    out, err = (b"".join(chunks[s]) if s in chunks else None
                for s in (process.stdout, process.stderr))
    return out, err


def run_capped(
    args: Sequence[str],
    *,
    input: Union[str, bytes, None] = None,
    timeout: Optional[float] = None,
    check: bool = False,
    limit: Optional[int] = OUTPUT_LIMIT,
    capture_output: bool = False,
    stdin: Any = None,
    stdout: Any = None,
    stderr: Any = None,
    text: Optional[bool] = None,
    encoding: Optional[str] = None,
    errors: Optional[str] = None,
    **popen_kwargs: Any,
) -> subprocess.CompletedProcess:
    """subprocess.run for a command that runs submitted code: the same
    arguments and CompletedProcess, plus an output cap and the whole process
    group killed.

    The program leads a new session, so its descendants die with it, on a
    timeout, at the cap, when it exits, and when the grader itself is
    interrupted. Raises TimeoutExpired on the timeout and OutputLimitExceeded
    (a TimeoutExpired) at the cap, after killing the group."""
    if capture_output:
        stdout = stderr = subprocess.PIPE
    if input is not None:
        stdin = subprocess.PIPE
    decode = text or encoding is not None or errors is not None
    popen_kwargs.pop("start_new_session", None)  # always a new session here
    if decode and isinstance(input, str):
        input = input.encode(
            encoding or locale.getpreferredencoding(False), errors or "strict"
        )
    process = subprocess.Popen(args, stdin=stdin, stdout=stdout, stderr=stderr,
                               start_new_session=True, **popen_kwargs)
    out: Any  # bytes, or str once decoded
    err: Any
    try:
        (out, err), why = _exchange(
            process, cast(Optional[bytes], input), timeout, limit
        )
    except BaseException:
        kill_running(process)
        process.kill()
        process.wait()
        raise
    if why is not None:
        kill_running(process)
        process.kill()
    process.wait()
    for stream in (process.stdin, process.stdout, process.stderr):
        if stream is not None and not stream.closed:
            stream.close()
    if decode:
        # As text mode decodes: the locale's encoding and universal newlines.
        # Output cut short by a kill may end inside a character, so it is never
        # strict.
        lenient = errors or ("replace" if why else "strict")
        out, err = (
            (
                None
                if data is None
                else data.decode(
                    encoding or locale.getpreferredencoding(False), lenient
                )
                .replace("\r\n", "\n")
                .replace("\r", "\n")
            )
            for data in (out, err)
        )
    if why == "timeout":
        raise subprocess.TimeoutExpired(
            args, cast(float, timeout), output=out, stderr=err
        )
    if why == "limit":
        raise OutputLimitExceeded(
            args, cast(float, timeout), output=out, stderr=err
        )
    result = subprocess.CompletedProcess(args, process.returncode, out, err)
    if check:
        result.check_returncode()
    return result


def run_test_case(
    executable_path: str,
    input_data: Optional[str] = None,
    timeout: float = 2,
    args: Optional[list[str]] = None,
    cwd: Optional[Union[str, os.PathLike[str]]] = None,
    env: Optional[dict[str, str]] = None,
) -> tuple[str, str, int]:
    """Run a graded executable with dirtied allocator memory and capped
    output.
    """
    # A caller passing env= means "exactly this environment", so layer the
    # allocator settings on top of whatever they asked for rather than
    # replacing it; passing nothing keeps the inherited environment.
    if env is None:
        env = {**os.environ, **DIRTY_ALLOC_ENV}
    else:
        env = {**env, **DIRTY_ALLOC_ENV}
    try:
        # The with-block closes the pipes and reaps the child on every way
        # out of it - a timed-out child used to stay a <defunct> zombie, its
        # pipes open, until some later Popen and the garbage collector got
        # to them.
        # The file run is the harness built in the run's private directory;
        # argv[0] stays the name the test gave. Run from that directory (C06
        # ex00), the relative name is executed as it is.
        built = built_path(executable_path)
        executable: Optional[str] = built
        if cwd is not None and os.path.dirname(built) == os.path.abspath(cwd):
            executable = None
        with subprocess.Popen(
            [executable_path] + (args or []),
            executable=executable,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=env,
            # Its own process group: whatever it forks is killed with it - on
            # the timeout, at the output cap and as soon as it exits - instead
            # of holding stdout open (a false TIMEOUT) and outliving the run.
            start_new_session=True,
        ) as process:
            # Binary mode, decoded manually below - Popen's text=True mode
            # always applies universal-newline translation (e.g. a raw 0x0D
            # byte in the program's actual output silently becomes 0x0A) with
            # no way to turn it off, unlike open()'s newline="" - so text mode
            # can't guarantee byte-for-byte round-tripping the way
            # encoding="latin-1" alone implies it does.
            input_bytes = (
                input_data.encode("latin-1")
                if input_data is not None
                else None
            )
            try:
                (stdout_data, stderr_data), why = _exchange(
                    process, input_bytes, timeout, OUTPUT_LIMIT
                )
            except BaseException:
                kill_running(process)
                process.kill()
                raise
            if why is not None:
                kill_running(process)
                process.kill()
            if why == "timeout":
                RUNTIME_ISSUES.append(f"Program timed out after {timeout:g}s")
                return "", "TIMEOUT", -1
            if why == "limit":
                # Fails every comparison, and the "got:" line names the cause
                # instead of printing 16 MiB of it.
                RUNTIME_ISSUES.append(f"Program output exceeded "
                                      f"{OUTPUT_LIMIT // (1024 * 1024)} MiB")
                return OUTPUT_LIMIT_MARKER, "OUTPUT LIMIT", -1
        # Both streams are pipes, so _exchange returns bytes for each.
        assert stdout_data is not None and stderr_data is not None
        stdout_text = stdout_data.decode("latin-1")
        # A process killed by a signal must never compare equal to the output
        # it managed to write first. Most tests compare stdout alone, and a
        # function that prints every digit and then segfaults - a stack
        # smashed on return, a write through a freed pointer - produced
        # exactly the expected bytes and scored OK. Appending the signal here
        # fails every such comparison at once and names the cause in the
        # "got:" line; tests that check `code` themselves are unaffected.
        # stdout only: a marker in stderr would satisfy the checks that only
        # ask whether an error was reported at all.
        if process.returncode < 0:
            RUNTIME_ISSUES.append(
                f"Program crashed: {signal_text(-process.returncode)}"
            )
            stdout_text += (
                f"\n{CRASH_MARKER}{signal_text(-process.returncode)}]"
            )
        return stdout_text, stderr_data.decode("latin-1"), process.returncode

    except Exception as e:
        return "", str(e), -1
