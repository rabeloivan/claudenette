"""Grading one part of get_next_line in a scratch directory, block by block:
one block per BUFFER_SIZE (header, source requirements, file cases, streams
and read errors), then allocation tracking, then a partial read."""
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Optional

from utils.compiler import compile_source
from utils.reporting import (
    concise_cases,
    grouped_norm_report,
    grouped_symbols_report,
)
from utils.runner import run_test_case
from utils.ui import CasePresentation, print_test_section, print_test_stage
from .blocks import STREAM_MODES, announce_block, run_partial
from .cases import file_cases
from .declarations import defined_functions, variable_counts
from .recorder import CaseRecorder

HERE = Path(__file__).resolve().parent
BUFFER_SIZES = (None, 1, 10, 42, 9999, 10000000)
# Allocation campaigns. The tracker's default 1 MiB arena cannot hold a 10 MB
# read buffer, so that build gets an arena sized for a buffer on every call of
# the short campaign input; its slot table keeps the default size.
MEMORY_BUFFER_SIZES = (1, 42, 9999, 10000000)
LARGE_ARENA = ['-DH_ARENA_SIZE=134217728', '-DH_BLOCK_MAX=65536']


class GnlSession(CaseRecorder):
    """One part of get_next_line graded in the scratch directory temp."""

    def grade(self, norm_check: Optional[Callable[[str], object]],
              function_check: Optional[Callable[[], object]]) -> None:
        """Every block, in order."""
        self.prepare()
        # The sources are checked before any build, so a submission that does
        # not compile (an empty get_next_line_bonus.c) still shows its
        # prechecks first.
        if norm_check is not None:
            # the bonus unit opens right after the mandatory delimiter
            if not self.bonus:
                print_test_stage(reset_index=False)
            with grouped_norm_report(self.root):
                for source in [self.header, *self.sources]:
                    norm_check(source)
        if function_check is not None:
            print_test_stage(blank_before=True, reset_index=False)
            with grouped_symbols_report(self.name):
                function_check()
        for buffer_size in BUFFER_SIZES:
            if not self.test_block(buffer_size):
                break
        # The tracker has a finite arena. Short inputs keep injection within
        # its capacity; the 10 MB build gets a larger one
        # (MEMORY_BUFFER_SIZES).
        for buffer_size in MEMORY_BUFFER_SIZES if self.default_built else ():
            self.memory_block(buffer_size)
        if self.default_built:
            run_partial(
                self.temp,
                self.build_root,
                self.name,
                self.build_sources,
                self.bonus,
                self.report,
                self.inconclusive,
                self.build_failed,
            )

    def prepare(self) -> None:
        """Copy the part's files alone and write the header probe."""
        # Each part builds from a copy holding only its own three files, as the
        # subject turns them in: a bonus source that includes the mandatory
        # header must fail here, not find it in the submission root through -I.
        build_root = self.build_root
        build_root.mkdir()
        for path in [self.header, *self.sources]:
            if Path(path).is_file():
                shutil.copy2(path, build_root / Path(path).name)
        self.build_sources = [str(build_root / Path(path).name)
                              for path in self.sources]
        self.build_header = str(build_root / Path(self.header).name)
        self.probe.write_text(f'#include "{Path(self.header).name}"\n'
                              'char *(*gnl_prototype)(int) = get_next_line;\n')

    def test_block(self, buffer_size: Optional[int]) -> bool:
        """One BUFFER_SIZE block; return False when the default build fails,
        which ends the blocks."""
        label = self.label = (
            'default BUFFER_SIZE'
            if buffer_size is None
            else f'BUFFER_SIZE={buffer_size}'
        )
        flags = ['-Wall', '-Wextra', '-Werror', '-I', str(self.build_root)]
        if buffer_size is not None:
            flags.append(f'-D BUFFER_SIZE={buffer_size}')
        binary = self.temp / 'get_next_line_test'
        if buffer_size is None:
            # Opened before the build, so a compiler diagnostic gets its
            # own stage instead of running on from the nm block; the first
            # test block reuses it.
            print_test_stage(blank_before=True, reset_index=False)
        if not compile_source(
            self.build_sources + [str(HERE / 'harness.c')],
            str(binary),
            flags + ['-Dread=gnl_read'],
            announce=not concise_cases(),
            quiet_failure=buffer_size is not None,
            display_root=str(self.build_root),
        ):
            if buffer_size is None:
                # The default build failing fails every other one the same
                # way: one compiler diagnostic, not one per BUFFER_SIZE.
                self.builds_ok = False
                return False
            self.build_failed('test', buffer_size)
            return True
        self.default_built = True
        announce_block(
            f'{self.name}_test ({label})', stage_open=buffer_size is None
        )
        self.header_check(label, flags)
        self.source_requirements(label, flags)
        self.streams(label, binary, buffer_size)
        return True

    def header_check(self, label: str, flags: list[str]) -> None:
        """The header compiles alone and declares get_next_line."""
        print_test_section('Header validation — ' + label)
        header_result = subprocess.run(
            ['cc', *flags, '-c', str(self.probe),
             '-o', str(self.temp / 'header.o')],
            capture_output=True, text=True, timeout=30)
        self.report(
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

    def source_requirements(self, label: str, flags: list[str]) -> None:
        """No global variable, one static at most for the bonus, and
        get_next_line alone in the main file."""
        report = self.report
        print_test_section('Source requirements — ' + label)
        try:
            globals_count, static_count = variable_counts(
                self.build_sources + [self.build_header], flags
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
            if self.bonus:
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
        # The subject puts every helper in the utils file, but whether the
        # main file may also hold static helpers is not read the same way
        # everywhere (maintainer, 2026-12-10): extra functions are UNKNOWN,
        # not KO. Norminette caps the utils file at five.
        main_file = Path(self.sources[0]).name
        utils_file = Path(self.sources[1]).name
        try:
            defined = defined_functions(
                self.build_sources[0], [self.build_header], flags
            )
            found = ', '.join(defined) or 'no function'
            description = (
                f'{label}, {main_file} defines only get_next_line, helpers'
                ' in the utils file'
            )
            presentation = CasePresentation(
                f'Functions in {main_file}',
                'get_next_line only',
                expected=f'get_next_line only; helpers in {utils_file}',
                actual=found,
                details=(('Buffer', label),),
            )
            if defined == ['get_next_line']:
                report(description, True, '', presentation)
            else:
                self.inconclusive(
                    description,
                    presentation,
                    f'{main_file} defines {found}. The subject says "Add all'
                    f' the helper functions you need in {utils_file}", but'
                    ' whether the main file may also hold helpers is not'
                    ' read the same way everywhere, so the result is'
                    ' UNKNOWN, not KO.',
                )
        except Exception as exc:
            report(f'{label} function definitions can be checked', False,
                   f'{type(exc).__name__}: {exc}')

    def streams(self, label: str, binary: Path,
                buffer_size: Optional[int]) -> None:
        """The file cases, streams and read errors, and the bonus's
        descriptors."""
        execute = self.execute
        print_test_section('Input and returned lines — ' + label)
        for description, data in file_cases(buffer_size):
            execute(binary, 'file', [data], f'{label}, {description}')
        small = b'first\n\nlast line'
        print_test_section('Streams and read errors — ' + label)
        for mode, description in STREAM_MODES:
            data = small
            if mode == 'read_error':
                data = b'abcdefghijklmnop\nlast\n'
            elif mode in ('pending_error', 'next_call_error'):
                data = b'a\nbcdefghijklmnop\nlast\n'
            execute(binary, mode, [data], f'{label}, {description}')
        if self.bonus:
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

    def memory_block(self, buffer_size: int) -> None:
        """One BUFFER_SIZE under the allocation tracker: ownership and EOF
        cleanup, every allocation failure, then boundaries and cleanup."""
        execute = self.execute
        label = self.label = f'BUFFER_SIZE={buffer_size}'
        flags = [
            '-Wall',
            '-Wextra',
            '-Werror',
            '-I',
            str(self.build_root),
            '-Dread=gnl_read',
            '-DGNL_TRACK_MEMORY',
            f'-D BUFFER_SIZE={buffer_size}',
        ]
        if buffer_size > 1024 * 1024:
            flags += LARGE_ARENA
        binary = self.temp / 'get_next_line_memory'
        if not compile_source(
            self.build_sources
            + [
                str(HERE / 'harness.c'),
                str(HERE.parent / 'free_tracker.c'),
            ],
            str(binary),
            flags,
            announce=not concise_cases(),
            quiet_failure=True,
        ):
            self.build_failed('memory', buffer_size)
            return
        data = b'alpha\n\nbeta\nlast'
        memory_input = self.temp / 'memory-input'
        memory_input.write_bytes(data)
        output, error, code = run_test_case(
            str(binary), args=['measure', str(memory_input)], timeout=5
        )
        measured = code == 0 and not error and output.strip().isdigit()
        announce_block(f'{self.name}_memory ({label})')
        print_test_section('Allocation tracking — ' + label)
        self.report(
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
        self.memory_cleanup(binary, buffer_size)

    def memory_cleanup(self, binary: Path, buffer_size: int) -> None:
        """Heap boundaries and the cleanup of each error path."""
        execute = self.execute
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
        if self.bonus:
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
