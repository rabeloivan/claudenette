"""A get_next_line part's paths and counters, and how one case is recorded:
counted and printed, a failed build, a run of the harness binary."""
from pathlib import Path
from typing import Iterable, Optional, Sequence

from utils.compiler import LAST_BUILD_ERROR
from utils.runner import run_test_case
from utils.ui import (
    CasePresentation,
    print_test_fail,
    print_test_pass,
    print_test_section,
    print_test_unknown,
)
from .blocks import MODE_RESULTS, MODE_TITLES, announce_block, compiler_errors


class CaseRecorder:
    """A part's files, its scratch paths and its case counters; the stages
    live in GnlSession."""

    def __init__(self, root: Path, bonus: bool, name: str,
                 temp: Path) -> None:
        """Name the part's three files; nothing is graded yet."""
        suffix = '_bonus' if bonus else ''
        self.root = root
        self.bonus = bonus
        self.name = name
        self.temp = temp
        self.sources = [str(root / f'get_next_line{suffix}.c'),
                        str(root / f'get_next_line_utils{suffix}.c')]
        self.header = str(root / f'get_next_line{suffix}.h')
        self.passed = self.total = 0
        self.builds_ok = True
        self.default_built = False
        self.inconclusive_notes: list[str] = []
        # The BUFFER_SIZE block being graded, as its cases name it.
        self.label = ''
        self.build_root = temp / 'src'
        self.build_sources: list[str] = []
        self.build_header = ''
        self.probe = temp / 'header.c'

    def report(self, description: str, success: bool, diagnostic: str = '',
               presentation: Optional[CasePresentation] = None) -> bool:
        """Count and print one case."""
        self.total += 1
        if success:
            self.passed += 1
            print_test_pass(self.total, description,
                            presentation=presentation)
        else:
            print_test_fail(
                self.total,
                description,
                actual=diagnostic or 'check failed',
                presentation=presentation,
            )
        return success

    def inconclusive(self, description: str, presentation: CasePresentation,
                     note: str) -> None:
        """Print a case with no verdict and keep its note."""
        # Neither passed nor failed: numbered after the last case, outside the
        # count; the note below turns the entry UNKNOWN.
        print_test_unknown(self.total + 1, description,
                           presentation=presentation)
        if note not in self.inconclusive_notes:
            self.inconclusive_notes.append(note)

    def build_failed(self, kind: str, buffer_size: Optional[int]) -> None:
        """Record a build that failed for one BUFFER_SIZE as a failed case."""
        # A build that fails for one BUFFER_SIZE only (a static array too large
        # to link) is a failed case of its own block, with the compiler's error
        # lines.
        label = f'BUFFER_SIZE={buffer_size}'
        announce_block(f'{self.name}_{kind} ({label})')
        print_test_section('Build — ' + label)
        error = compiler_errors(LAST_BUILD_ERROR[0], self.build_root)
        expected = 'compiles and links'
        self.report(
            f'{label}, build',
            False,
            error,
            CasePresentation(
                f'Build with {label}',
                expected,
                call=f'cc -Wall -Wextra -Werror -D BUFFER_SIZE={buffer_size} '
                f'{Path(self.sources[0]).name}',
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

    def execute(self, binary: Path, mode: str, inputs: Iterable[bytes],
                description: str,
                extra: Sequence[str] = ()) -> tuple[str, str, int]:
        """Run a harness binary on inputs; return its output, errors
        and exit code.
        """
        buffer = self.label
        paths = []
        for index, data in enumerate(inputs):
            path = Path(binary).parent / f'input-{index}'
            path.write_bytes(data)
            paths.append(str(path))
        output, error, code = run_test_case(
            str(binary), args=[mode, *paths, *extra], timeout=5)
        diagnostic = error or output or f'exit status {code}'
        scenario = description.removeprefix(buffer + ', ')
        title = MODE_TITLES.get(mode, scenario[:1].upper() + scenario[1:])
        if mode == 'allocation_failure':
            title = f'Allocation failure {int(extra[0]) + 1}'
        self.report(
            description,
            code == 0 and not output and not error,
            diagnostic,
            CasePresentation(
                title,
                MODE_RESULTS[mode],
                call=f'{self.name}(fd)',
                expected=MODE_RESULTS[mode],
                actual=diagnostic,
                details=(('Buffer', buffer), ('Scenario', scenario)),
            ),
        )
        return output, error, code
