"""Build the student's sources directly, without reference implementations."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from utils.compiler import LAST_BUILD_ERROR, compile_source
from utils.reporting import (
    concise_cases,
    current_group,
    function_report,
    grouped_norm_report,
    grouped_symbols_report,
)
from utils.runner import TestInconclusive, run_test_case
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_exercise_result,
    print_test_fail,
    print_test_pass,
    print_test_section,
    print_test_stage,
    print_test_unknown,
)
from .cases import file_cases
from .declarations import defined_functions, variable_counts

HERE = Path(__file__).resolve().parent
BUFFER_SIZES = (None, 1, 10, 42, 9999, 10000000)
# Allocation campaigns. The tracker's default 1 MiB arena cannot hold a 10 MB
# read buffer, so that build gets an arena sized for a buffer on every call of
# the short campaign input; its slot table keeps the default size.
MEMORY_BUFFER_SIZES = (1, 42, 9999, 10000000)
LARGE_ARENA = ['-DH_ARENA_SIZE=134217728', '-DH_BLOCK_MAX=65536']
PARTIAL_BUFFER_SIZE = 42


def run_mandatory(
    student_file: str,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade the mandatory part."""
    return run_project(student_file, bonus=False, norm_check=norm_check,
                       function_check=function_check)


def run_bonus(
    student_file: str,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade the bonus."""
    return run_project(student_file, bonus=True, norm_check=norm_check,
                       function_check=function_check)


def run_project(
    student_file: str,
    bonus: bool = False,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade get_next_line, mandatory part or bonus, from a turned-in file."""
    name = 'get_next_line_bonus' if bonus else 'get_next_line'
    with function_report(name) as group:
        success = _run(Path(student_file).resolve().parent, bonus, name,
                       norm_check, function_check)
        if group is not None:
            group.success = success
        return success


def _compiler_errors(stderr: str, root: Path, limit: int = 8) -> str:
    """A failed build's diagnostic without the linker's section layout dump
    (ld64 prints ~40 lines of addresses after an out-of-range fixup), at most
    limit lines."""
    lines: list[str] = []
    first: dict[str, int] = {}
    repeats: dict[str, int] = {}
    for line in stderr.splitlines():
        line = line.replace(str(root) + '/', '').strip()
        if not line or re.search(r'final section layout:|\baddr=0x', line):
            continue
        # GNU ld repeats "relocation truncated to fit" once per reference, only
        # the offsets differing: one of each, with the count of the others.
        shape = re.sub(r'0x[0-9a-fA-F]+', '', line)
        if shape in first:
            repeats[shape] = repeats.get(shape, 0) + 1
            continue
        first[shape] = len(lines)
        lines.append(line)
    for shape, count in repeats.items():
        lines[first[shape]] += f' (and {count} more like it)'
    if len(lines) > limit:
        lines = lines[:limit] + [f'... ({len(lines) - limit} more lines)']
    return '\n'.join(lines) or 'the compiler gave no diagnostic'


def _announce_block(command: str, stage_open: bool = False) -> None:
    """Each BUFFER_SIZE block names its own run; the group would show only the
    first. stage_open: the delimiter is already printed (before the default
    build)."""
    group = current_group()
    if group is not None:
        group.announced = False
    if not stage_open:
        print_test_stage(blank_before=True, reset_index=False)
    print_command_execution(command)


def _run_partial(
    temp: Path,
    root: Path,
    name: str,
    sources: list[str],
    bonus: bool,
    report: Callable[..., bool],
    inconclusive: Callable[[str, CasePresentation, str], None],
    build_failed: Callable[[str, int], None],
) -> None:
    """The caller stops after one line (one per descriptor for the bonus) and
    closes the descriptors. Memory still allocated then is what valgrind calls
    "still reachable": the subject does not rule on it, so it is inconclusive,
    never KO."""
    label = f'BUFFER_SIZE={PARTIAL_BUFFER_SIZE}'
    binary = temp / 'get_next_line_partial'
    flags = ['-Wall', '-Wextra', '-Werror', '-I', str(root), '-Dread=gnl_read',
             '-DGNL_TRACK_MEMORY', f'-D BUFFER_SIZE={PARTIAL_BUFFER_SIZE}']
    if not compile_source(
        sources
        + [str(HERE / 'harness.c'), str(HERE.parent / 'free_tracker.c')],
        str(binary),
        flags,
        announce=not concise_cases(),
        quiet_failure=True,
    ):
        build_failed('partial', PARTIAL_BUFFER_SIZE)
        return
    _announce_block(f'{name}_partial')
    print_test_section('Memory after a partial read — ' + label)
    mode, inputs = (
        ('partial_multi', [b'a1\na2\n', b'b1\nb2\n', b'c1\nc2\n'])
        if bonus
        else ('partial', [b'first\nsecond\nthird\n'])
    )
    paths = []
    for index, data in enumerate(inputs):
        path = temp / f'partial-{index}'
        path.write_bytes(data)
        paths.append(str(path))
    output, error, code = run_test_case(
        str(binary), args=[mode, *paths], timeout=5
    )
    scenario = (
        'one line read from each of three descriptors, then all closed'
        if bonus
        else 'one line read, then the descriptor closed'
    )
    description = f'{label}, memory once the caller stops before EOF'
    expected = 'no memory left allocated'
    details = (('Buffer', label), ('Scenario', scenario))
    if code != 0 or error or not output.strip().isdigit():
        diagnostic = error or output or f'exit status {code}'
        report(
            description,
            False,
            diagnostic,
            CasePresentation(
                'Memory after a partial read',
                expected,
                call=f'{name}(fd)',
                expected=expected,
                actual=diagnostic,
                details=details,
            ),
        )
        return
    blocks = int(output.strip())
    if blocks == 0:
        report(
            description,
            True,
            '',
            CasePresentation(
                'Memory after a partial read',
                expected,
                call=f'{name}(fd)',
                details=details,
            ),
        )
        return
    found = (
        f'{blocks} block{"s" if blocks > 1 else ""} still allocated (valgrind:'
        ' still reachable)'
    )
    inconclusive(
        description,
        CasePresentation(
            'Memory after a partial read',
            found,
            call=f'{name}(fd)',
            expected=expected,
            actual=found,
            details=details,
        ),
        f'{name} keeps {blocks} block{"s" if blocks > 1 else ""} allocated'
        ' when the caller stops before EOF (valgrind: still reachable);'
        f' reading until NULL releases {"them" if blocks > 1 else "it"}. The'
        ' subject does not say whether this is a leak, so the result is'
        ' UNKNOWN, not KO.',
    )


def _run(
    root: Path,
    bonus: bool,
    name: str,
    norm_check: Optional[Callable[[str], object]] = None,
    function_check: Optional[Callable[[], object]] = None,
) -> bool:
    """Grade the project: builds, file cases, descriptors and memory."""
    suffix = '_bonus' if bonus else ''
    sources = [str(root / f'get_next_line{suffix}.c'),
               str(root / f'get_next_line_utils{suffix}.c')]
    header = str(root / f'get_next_line{suffix}.h')
    passed = total = 0
    builds_ok = True
    default_built = False

    def report(description: str, success: bool, diagnostic: str = '',
               presentation: Optional[CasePresentation] = None) -> bool:
        """Count and print one case."""
        nonlocal passed, total
        total += 1
        if success:
            passed += 1
            print_test_pass(total, description, presentation=presentation)
        else:
            print_test_fail(
                total,
                description,
                actual=diagnostic or 'check failed',
                presentation=presentation,
            )
        return success

    inconclusive_note: Optional[str] = None

    def inconclusive(description: str, presentation: CasePresentation,
                     note: str) -> None:
        """Print a case with no verdict and keep its note."""
        nonlocal inconclusive_note
        # Neither passed nor failed: numbered after the last case, outside the
        # count; the note below turns the entry UNKNOWN.
        print_test_unknown(total + 1, description, presentation=presentation)
        inconclusive_note = note

    def build_failed(kind: str, buffer_size: Optional[int]) -> None:
        """Record a build that failed for one BUFFER_SIZE as a failed case."""
        # A build that fails for one BUFFER_SIZE only (a static array too large
        # to link) is a failed case of its own block, with the compiler's error
        # lines.
        label = f'BUFFER_SIZE={buffer_size}'
        _announce_block(f'{name}_{kind} ({label})')
        print_test_section('Build — ' + label)
        error = _compiler_errors(LAST_BUILD_ERROR[0], build_root)
        expected = 'compiles and links'
        report(
            f'{label}, build',
            False,
            error,
            CasePresentation(
                f'Build with {label}',
                expected,
                call=f'cc -Wall -Wextra -Werror -D BUFFER_SIZE={buffer_size} '
                f'{Path(sources[0]).name}',
                expected=expected,
                actual=error,
                details=(
                    ('Buffer', label),
                    (
                        'Scenario',
                        'the program must compile with any '
                        'BUFFER_SIZE the subject allows',
                    ),
                ),
            ),
        )

    def execute(binary: Path, mode: str, inputs: Iterable[bytes],
                description: str,
                extra: Sequence[str] = ()) -> tuple[str, str, int]:
        """Run a harness binary on inputs; return its output, errors
        and exit code.
        """
        buffer = label
        paths = []
        for index, data in enumerate(inputs):
            path = Path(binary).parent / f'input-{index}'
            path.write_bytes(data)
            paths.append(str(path))
        output, error, code = run_test_case(
            str(binary), args=[mode, *paths, *extra], timeout=5)
        diagnostic = error or output or f'exit status {code}'
        scenario = description.removeprefix(buffer + ', ')
        titles = {
            'stdin': 'Standard input',
            'pipe': 'Ready pipe lines',
            'short': 'Short reads',
            'negative': 'Negative descriptor',
            'huge_fd': 'Descriptor INT_MAX',
            'closed': 'Closed descriptor',
            'write_only': 'Write-only descriptor',
            'directory': 'Directory read error',
            'read_error': 'Read error after partial input',
            'pending_error': 'Read error with pending input',
            'next_call_error': 'Read error at the start of the next call',
            'multi': 'Interleaved descriptors',
            'multi_error': 'Read error on one descriptor',
        }
        results = {
            'file': 'lines and EOF match',
            'stdin': 'ready lines returned before EOF',
            'pipe': 'ready lines returned before EOF',
            'short': 'lines and EOF match',
            'negative': 'returns NULL',
            'huge_fd': 'returns NULL',
            'closed': 'returns NULL',
            'write_only': 'returns NULL',
            'directory': 'returns NULL',
            'read_error': 'returns NULL and clears partial input',
            'pending_error': 'returns NULL and clears pending input',
            'next_call_error': 'returns NULL and clears pending input',
            'multi': 'independent lines and EOF',
            'multi_error': 'other descriptors remain readable',
            'allocation_failure': 'returns NULL and frees pending memory',
        }
        title = titles.get(mode, scenario[:1].upper() + scenario[1:])
        if mode == 'allocation_failure':
            title = f'Allocation failure {int(extra[0]) + 1}'
        report(
            description,
            code == 0 and not output and not error,
            diagnostic,
            CasePresentation(
                title,
                results[mode],
                call=f'{name}(fd)',
                expected=results[mode],
                actual=diagnostic,
                details=(('Buffer', buffer), ('Scenario', scenario)),
            ),
        )
        return output, error, code

    with tempfile.TemporaryDirectory(prefix='claudenette-gnl-') as directory:
        temp = Path(directory)
        # Each part builds from a copy holding only its own three files, as the
        # subject turns them in: a bonus source that includes the mandatory
        # header must fail here, not find it in the submission root through -I.
        build_root = temp / 'src'
        build_root.mkdir()
        for path in [header, *sources]:
            if Path(path).is_file():
                shutil.copy2(path, build_root / Path(path).name)
        build_sources = [str(build_root / Path(path).name) for path in sources]
        build_header = str(build_root / Path(header).name)
        probe = temp / 'header.c'
        probe.write_text(f'#include "{Path(header).name}"\n'
                         'char *(*gnl_prototype)(int) = get_next_line;\n')
        # The sources are checked before any build, so a submission that does
        # not compile (an empty get_next_line_bonus.c) still shows its
        # prechecks first.
        if norm_check is not None:
            # the bonus unit opens right after the mandatory delimiter
            if not bonus:
                print_test_stage(reset_index=False)
            with grouped_norm_report(root):
                for source in [header, *sources]:
                    norm_check(source)
        if function_check is not None:
            print_test_stage(blank_before=True, reset_index=False)
            with grouped_symbols_report(name):
                function_check()
        for buffer_size in BUFFER_SIZES:
            label = (
                'default BUFFER_SIZE'
                if buffer_size is None
                else f'BUFFER_SIZE={buffer_size}'
            )
            flags = ['-Wall', '-Wextra', '-Werror', '-I', str(build_root)]
            if buffer_size is not None:
                flags.append(f'-D BUFFER_SIZE={buffer_size}')
            binary = temp / 'get_next_line_test'
            if buffer_size is None:
                # Opened before the build, so a compiler diagnostic gets its
                # own stage instead of running on from the nm block; the first
                # test block reuses it.
                print_test_stage(blank_before=True, reset_index=False)
            if not compile_source(
                build_sources + [str(HERE / 'harness.c')],
                str(binary),
                flags + ['-Dread=gnl_read'],
                announce=not concise_cases(),
                quiet_failure=buffer_size is not None,
                display_root=str(build_root),
            ):
                if buffer_size is None:
                    # The default build failing fails every other one the same
                    # way: one compiler diagnostic, not one per BUFFER_SIZE.
                    builds_ok = False
                    break
                build_failed('test', buffer_size)
                continue
            default_built = True
            _announce_block(
                f'{name}_test ({label})', stage_open=buffer_size is None
            )
            print_test_section('Header validation — ' + label)
            header_result = subprocess.run(
                ['cc', *flags, '-c', str(probe), '-o', str(temp / 'header.o')],
                capture_output=True, text=True, timeout=30)
            report(
                f'{label}, header compiles independently and declares char'
                ' *get_next_line(int)',
                header_result.returncode == 0,
                header_result.stderr,
                CasePresentation(
                    'Standalone compilation and prototype',
                    'char *get_next_line(int)',
                    expected='char *get_next_line(int)',
                    actual=header_result.stderr,
                    details=(('Buffer', label),),
                ),
            )
            print_test_section('Source requirements — ' + label)
            try:
                globals_count, static_count = variable_counts(
                    build_sources + [build_header], flags
                )
                report(
                    f'{label} uses no global variables',
                    globals_count == 0,
                    f'{globals_count} global variable declarations',
                    CasePresentation(
                        'File-scope variables',
                        'none',
                        expected='no global variables',
                        actual=f'{globals_count} declarations',
                        details=(('Buffer', label),),
                    ),
                )
                if bonus:
                    report(
                        f'{label} uses at most one static variable',
                        static_count <= 1,
                        f'{static_count} static variable declarations',
                        CasePresentation(
                            'Static variables',
                            f'{static_count} declarations',
                            expected='at most one static variable',
                            actual=f'{static_count} declarations',
                            details=(('Buffer', label),),
                        ),
                    )
            except Exception as exc:
                report(f'{label} variable declarations can be checked', False,
                       f'{type(exc).__name__}: {exc}')
            # The subject puts every helper in the utils file, so the main file
            # defines get_next_line alone; Norminette caps the utils file at
            # five.
            main_file = Path(sources[0]).name
            try:
                defined = defined_functions(
                    build_sources[0], [build_header], flags
                )
                found = ', '.join(defined) or 'no function'
                report(
                    f'{label}, {main_file} defines only get_next_line, helpers'
                    ' in the utils file',
                    defined == ['get_next_line'],
                    f'{main_file} defines {found}',
                    CasePresentation(
                        f'Functions in {main_file}',
                        'get_next_line only',
                        expected='get_next_line only; helpers in '
                        + Path(sources[1]).name,
                        actual=found,
                        details=(('Buffer', label),),
                    ),
                )
            except Exception as exc:
                report(f'{label} function definitions can be checked', False,
                       f'{type(exc).__name__}: {exc}')
            print_test_section('Input and returned lines — ' + label)
            for description, data in file_cases(buffer_size):
                execute(binary, 'file', [data], f'{label}, {description}')
            small = b'first\n\nlast line'
            print_test_section('Streams and read errors — ' + label)
            for mode, description in [
                ('stdin', 'returns each ready stdin line before EOF'),
                (
                    'pipe',
                    (
                        'returns consecutive ready lines while the pipe writer'
                        ' stays open'
                    ),
                ),
                (
                    'short',
                    'handles reads that return fewer bytes than requested',
                ),
                ('negative', 'negative descriptor returns NULL'),
                ('huge_fd', 'descriptor INT_MAX returns NULL'),
                ('closed', 'closed descriptor returns NULL'),
                ('write_only', 'write-only descriptor returns NULL'),
                ('directory', 'directory read error returns NULL'),
                ('read_error', 'read error after partial input returns NULL'),
                (
                    'pending_error',
                    'read error after a returned line clears pending input',
                ),
                (
                    'next_call_error',
                    (
                        'read error at the start of the next call clears'
                        ' pending input'
                    ),
                ),
            ]:
                data = small
                if mode == 'read_error':
                    data = b'abcdefghijklmnop\nlast\n'
                elif mode in ('pending_error', 'next_call_error'):
                    data = b'a\nbcdefghijklmnop\nlast\n'
                execute(binary, mode, [data], f'{label}, {description}')
            if bonus:
                print_test_section('Multiple descriptors — ' + label)
                execute(
                    binary,
                    'multi',
                    [b'a\n\nlast-A', b'B' * 85 + b'\nlast-B\n', b'\nC\n'],
                    f'{label}, three interleaved descriptors retain'
                    ' independent lines',
                )
                execute(
                    binary,
                    'multi_error',
                    [
                        b'abcdefghijklmnop\n',
                        b'b\nbbb\nlast-B',
                        b'c\ncccc\nlast-C',
                    ],
                    f'{label}, a read error leaves other descriptors readable',
                )
        # The tracker has a finite arena. Short inputs keep injection within
        # its capacity; the 10 MB build gets a larger one
        # (MEMORY_BUFFER_SIZES).
        for buffer_size in MEMORY_BUFFER_SIZES if default_built else ():
            label = f'BUFFER_SIZE={buffer_size}'
            flags = [
                '-Wall',
                '-Wextra',
                '-Werror',
                '-I',
                str(build_root),
                '-Dread=gnl_read',
                '-DGNL_TRACK_MEMORY',
                f'-D BUFFER_SIZE={buffer_size}',
            ]
            if buffer_size > 1024 * 1024:
                flags += LARGE_ARENA
            binary = temp / 'get_next_line_memory'
            if not compile_source(
                build_sources
                + [
                    str(HERE / 'harness.c'),
                    str(HERE.parent / 'free_tracker.c'),
                ],
                str(binary),
                flags,
                announce=not concise_cases(),
                quiet_failure=True,
            ):
                build_failed('memory', buffer_size)
                continue
            data = b'alpha\n\nbeta\nlast'
            memory_input = temp / 'memory-input'
            memory_input.write_bytes(data)
            output, error, code = run_test_case(
                str(binary), args=['measure', str(memory_input)], timeout=5
            )
            measured = code == 0 and not error and output.strip().isdigit()
            _announce_block(f'{name}_memory ({label})')
            print_test_section('Allocation tracking — ' + label)
            report(
                f'BUFFER_SIZE={buffer_size}, lines are freeable and EOF'
                ' releases retained memory',
                measured,
                error or output,
                CasePresentation(
                    'Returned-line ownership and EOF cleanup',
                    'freeable results and no retained memory',
                    expected='freeable results and no retained memory',
                    actual=error or output,
                    details=(('Buffer', label),),
                ),
            )
            if measured:
                attempts = int(output.strip())
                if attempts:
                    print_test_section('Allocation failures — ' + label)
                # A new process per position also resets the student's static
                # state.
                for failure in range(attempts):
                    execute(
                        binary,
                        'allocation_failure',
                        [data],
                        f'BUFFER_SIZE={buffer_size}, allocation failure'
                        f' {failure + 1} returns NULL and frees pending'
                        ' memory',
                        [str(failure)],
                    )
            print_test_section('Memory boundaries and cleanup — ' + label)
            execute(
                binary,
                'file',
                [b'x' * 257 + b'\n\nlast'],
                f'BUFFER_SIZE={buffer_size}, a longer line preserves heap'
                ' boundaries and releases memory at EOF',
            )
            execute(
                binary,
                'read_error',
                [b'abcdefghijklmnop\n'],
                f'BUFFER_SIZE={buffer_size}, read error frees partially built'
                ' input',
            )
            execute(
                binary,
                'pending_error',
                [b'a\nbcdefghijklmnop\n'],
                f'BUFFER_SIZE={buffer_size}, read error frees pending state'
                ' after a returned line',
            )
            execute(
                binary,
                'next_call_error',
                [b'a\nbcdefghijklmnop\n'],
                f'BUFFER_SIZE={buffer_size}, read error at the start of the'
                ' next call frees pending state',
            )
            if bonus:
                execute(
                    binary,
                    'multi',
                    [b'a\nlast-A', b'B\n\nlast-B', b'\nC\n'],
                    f'BUFFER_SIZE={buffer_size}, interleaved descriptors'
                    ' release all memory at EOF',
                )
                execute(
                    binary,
                    'multi_error',
                    [
                        b'abcdefghijklmnop\n',
                        b'b\nbbb\nlast-B',
                        b'c\ncccc\nlast-C',
                    ],
                    f'BUFFER_SIZE={buffer_size}, descriptor error frees only'
                    ' its own pending memory',
                )
        if default_built:
            _run_partial(
                temp,
                build_root,
                name,
                build_sources,
                bonus,
                report,
                inconclusive,
                build_failed,
            )
    print_exercise_result(name, passed, total, failed=not builds_ok)
    success = passed == total and total > 0 and builds_ok
    if success and inconclusive_note:
        raise TestInconclusive(inconclusive_note)
    return success
