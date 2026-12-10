"""get_next_line's building blocks: compiler diagnostics, block headers,
each harness mode's wording and the partial-read check."""
import re
from pathlib import Path
from typing import Callable

from utils.compiler import compile_source
from utils.reporting import concise_cases, current_group
from utils.runner import run_test_case
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_section,
    print_test_stage,
)

HERE = Path(__file__).resolve().parent
PARTIAL_BUFFER_SIZE = 42
# Each harness mode's case title and expected result.
MODE_TITLES = {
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
MODE_RESULTS = {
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
# The stream and read-error cases of every BUFFER_SIZE block.
STREAM_MODES = [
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
]


def compiler_errors(stderr: str, root: Path, limit: int = 8) -> str:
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


def announce_block(command: str, stage_open: bool = False) -> None:
    """Each BUFFER_SIZE block names its own run; the group would show only the
    first. stage_open: the delimiter is already printed (before the default
    build)."""
    group = current_group()
    if group is not None:
        group.announced = False
    if not stage_open:
        print_test_stage(blank_before=True, reset_index=False)
    print_command_execution(command)


def run_partial(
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
    announce_block(f'{name}_partial')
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
