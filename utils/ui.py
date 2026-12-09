import contextlib
import os
import re
import time
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any, Iterator, Optional, Union

from rich.console import Console
from rich.live import Live
from rich.markup import escape
from rich.spinner import Spinner
from rich.text import Text

from utils import __version__
from utils.reporting import (
    concise_cases,
    current_group,
    current_presenter,
    present_case,
    record_case,
    record_summary,
    staged_report,
)

# CLAUDENETTE_ART prints at 92 columns wide - used as the fixed delimiter for
# every centered/wrapped line in this file, so output looks the same
# regardless of the real terminal's width.
BANNER_WIDTH = 92

console = Console(width=BANNER_WIDTH)

# The approved banner, byte for byte: its trailing spaces and its width.
CLAUDENETTE_ART = r"""
 ▄████▄   ██▓    ▄▄▄       █    ██ ▓█████▄ ▓█████  ███▄    █ ▓█████▄▄▄█████▓▄▄▄█████▓▓█████ 
▒██▀ ▀█  ▓██▒   ▒████▄     ██  ▓██▒▒██▀ ██▌▓█   ▀  ██ ▀█   █ ▓█   ▀▓  ██▒ ▓▒▓  ██▒ ▓▒▓█   ▀ 
▒▓█    ▄ ▒██░   ▒██  ▀█▄  ▓██  ▒██░░██   █▌▒███   ▓██  ▀█ ██▒▒███  ▒ ▓██░ ▒░▒ ▓██░ ▒░▒███   
▒▓▓▄ ▄██▒▒██░   ░██▄▄▄▄██ ▓▓█  ░██░░▓█▄   ▌▒▓█  ▄ ▓██▒  ▐▌██▒▒▓█  ▄░ ▓██▓ ░ ░ ▓██▓ ░ ▒▓█  ▄ 
▒ ▓███▀ ░░██████▒▓█   ▓██▒▒▒█████▓ ░▒████▓ ░▒████▒▒██░   ▓██░░▒████▒ ▒██▒ ░   ▒██▒ ░ ░▒████▒
░ ░▒ ▒  ░░ ▒░▓  ░▒▒   ▓▒█░░▒▓▒ ▒ ▒  ▒▒▓  ▒ ░░ ▒░ ░░ ▒░   ▒ ▒ ░░ ▒░ ░ ▒ ░░     ▒ ░░   ░░ ▒░ ░
  ░  ▒   ░ ░ ▒  ░ ▒   ▒▒ ░░░▒░ ░ ░  ░ ▒  ▒  ░ ░  ░░ ░░   ░ ▒░ ░ ░  ░   ░        ░     ░ ░  ░
░          ░ ░    ░   ▒    ░░░ ░ ░  ░ ░  ░    ░      ░   ░ ░    ░    ░        ░         ░   
░ ░          ░  ░     ░  ░   ░        ░       ░  ░         ░    ░  ░                    ░  ░
░                                   ░                                                       
"""  # noqa: W291,E501


def print_header() -> None:
    """Print the banner and the version line."""
    lines = CLAUDENETTE_ART.strip("\n").split("\n")
    for line in lines:
        console.print(Text(line, style="orange3"))

    print()
    msg = f"Claudenette version {__version__}"
    console.print(Text(f"{msg:^{BANNER_WIDTH}s}", style="italic bright_black"))
    print()
    console.print(Text("-" * BANNER_WIDTH, style="bright_black"))
    print()


def home_path(path: Union[str, os.PathLike[str]]) -> str:
    """A path as the student types it: under the home directory it starts with
    ~."""
    text, home = str(path), os.path.expanduser('~')
    if text == home or text.startswith(home + os.sep):
        return '~' + text[len(home):]
    return text


class _Running:
    """A spinner with the elapsed time, redrawn by Live on every refresh."""

    def __init__(self, message: str, limit: Optional[int]) -> None:
        """Start the spinner for a message, with an optional time limit."""
        self.message, self.limit, self.start = message, limit, time.monotonic()
        self.spinner = Spinner('dots', style='bright_black')

    def __rich__(self) -> Spinner:
        """Render the spinner with the elapsed time and the limit."""
        elapsed = int(time.monotonic() - self.start)
        text = f'{self.message}… {elapsed // 60}:{elapsed % 60:02d} elapsed'
        if self.limit:
            text += f' (limit {self.limit // 60}:{self.limit % 60:02d})'
        self.spinner.update(text=Text(text, style='bright_black'))
        return self.spinner


@contextlib.contextmanager
def running(message: str, limit: Optional[int] = None) -> Iterator[None]:
    """Show that a long step is still running: a spinner line that disappears
    when the step ends, so the output is the same as without it. Only on a
    terminal; a redirected or --compact run prints nothing extra."""
    if not console.is_terminal:
        yield
        return
    with Live(_Running(message, limit), console=console, refresh_per_second=8,
              transient=True):
        yield


def print_check_result(text: str, ok: bool) -> None:
    """A precheck's answer under its Executing line: green when it passed, pink
    when it did not, as the C prechecks (norminette, allowed functions) print
    theirs."""
    console.print(
        text,
        style='sea_green2' if ok else 'deep_pink2',
        markup=False,
        highlight=False,
    )


def print_command_execution(command: str, failed_build: bool = False) -> None:
    """Print a command the grader runs, in the current layout."""
    presenter = current_presenter()
    if presenter is not None:
        command = presenter.command(command)
        if command is None:
            return
    staged = staged_report()
    kind = _stage_kind(command) if staged is not None else None
    # A successful harness build is an internal step; a failed one is shown.
    if kind == 'build' and not failed_build:
        return
    group = current_group()
    if (
        group is not None
        and group.symbols_name
        and command.startswith('nm -u ')
    ):
        command = re.sub(
            r'^nm -u \S+ \(', f'nm -u {group.symbols_name} sources (', command
        )
    if (
        group is not None
        and group.norm_root is not None
        and command.startswith(('norminette ', 'python -m norminette '))
    ):
        if group.norm_announced:
            return
        group.norm_announced = True
        command = command.rsplit(' ', 1)[0] + ' .'
    # File prechecks have their own cache; different paths may share a
    # basename.
    if command.startswith(
        ('norminette ', 'python -m norminette ', 'checking ')
    ):
        group = None
    if group is not None:
        if command in group.commands:
            return
        group.commands.add(command)
    if group is not None and not command.startswith(('cc ', 'nm ')):
        if group.announced:
            return
        group.announced = True
    if staged is not None:
        if staged.stage == kind and kind in ('norm', 'symbols'):
            return
        begin_stage(kind)
        staged.stage_fresh = False
    gap = _take_fail_gap()
    # A command after cases of the same stage (mypy between two Python
    # sections) stands apart from them; a failed case already ended with that
    # gap.
    if staged is not None and staged.case_open:
        if not gap:
            console.print()
        staged.case_open = False
    _print_wrapped(
        'Executing: ', Text(command, style='bright_black'), 'bright_black'
    )


def _stage_kind(command: str) -> str:
    """Return the stage a command belongs to in a staged report."""
    if command.startswith('checking for extra files (turn-in:'):
        return 'project-delivery'
    if command.startswith('checking for extra files'):
        return 'delivery'
    if command.startswith(('norminette ', 'python -m norminette ')):
        return 'norm'
    if command.startswith('nm '):
        return 'symbols'
    if command.startswith('cc '):
        return 'build'
    if command == 'make' or command.startswith(
        ('make ', 'sh libft_creator.sh')
    ):
        return 'make'
    if command.startswith('checking '):
        return 'header'
    return 'runtime'


def begin_stage(kind: Optional[str], after_silent_stage: bool = False) -> None:
    """Separate one stage of a unit from the previous stage, as ft_printf
    does."""
    staged = staged_report()
    if staged is None or staged.stage == kind:
        return
    gap_needed = (
        staged.case_open
        or staged.blank_pending
        or (
            # Delivery checks print their own gap; other announcements may
            # print nothing.
            after_silent_stage
            and staged.stage not in (None, 'delivery', 'project-delivery')
        )
    )
    # A project-wide turn-in check stands apart from the first function's
    # block.
    if staged.stage is not None and (
        staged.stages == 'delimited' or staged.stage == 'project-delivery'
    ):
        print_test_stage(blank_before=gap_needed, reset_index=False)
        staged.stage_fresh = True
    elif gap_needed:
        console.print()
        staged.stage_fresh = True  # the next section title reuses this gap
    staged.stage = kind
    staged.case_open = staged.blank_pending = False


def print_test_stage(
    blank_before: bool = False, reset_index: bool = True
) -> None:
    """Separate project stages, optionally restarting their displayed
    numbering."""
    group = current_group()
    if group is not None and reset_index:
        group.index = 0
    # A failed case already ends with its blank line: reuse it (never two).
    if blank_before and not _take_fail_gap():
        console.print()
    console.print(Text('-' * BANNER_WIDTH, style='bright_black'))
    console.print()


@dataclass(frozen=True)
class CasePresentation:
    """How one case is shown: title, result, call and values."""

    title: str
    result: str = ''
    call: str | None = ''
    expected: str | None = None
    actual: str | None = None
    details: tuple = ()


# A failed case ends with its own blank line; the next section, stage or
# summary reuses that gap instead of adding a second one (no triple line
# breaks).
_GAP_AFTER_FAIL = False


def _take_fail_gap() -> bool:
    """Return whether a failed case left a gap to use, and clear it."""
    global _GAP_AFTER_FAIL
    gap, _GAP_AFTER_FAIL = _GAP_AFTER_FAIL, False
    return gap


def print_test_section(title: str, separate: bool = False) -> None:
    """Print a section title between cases."""
    if concise_cases():
        staged = staged_report()
        fresh = staged is not None and staged.stage_fresh
        if staged is not None:
            staged.stage_fresh = staged.blank_pending = False
        gap = _take_fail_gap()
        if separate:
            print_test_stage(blank_before=not gap, reset_index=False)
        elif not fresh and not gap:
            console.print()
        console.print(Text(title, style='bold'))


def display_str(s: Any, limit: int = 80) -> str:
    """Return a value escaped and truncated for one line of output."""
    truncated = len(s) > limit
    shown = s[:limit] if truncated else s
    # unicode_escape leaves quotes alone; an unescaped ' ended the quoted value
    # early and the case title swallowed its result (C04 base "'~").
    escaped = (
        shown.encode("unicode_escape").decode("utf-8").replace("'", "\\'")
    )
    if truncated:
        return f"'{escaped}...' ({len(s)} chars total)"
    return f"'{escaped}'"


def _print_wrapped(prefix: str, content: Text, style: str) -> None:
    """Align continuation lines with the text following a command/case
    label."""
    for index, line in enumerate(
        content.wrap(console, BANNER_WIDTH - len(prefix), overflow='fold')
    ):
        line.rstrip()
        lead = prefix if index == 0 else ' ' * len(prefix)
        rendered = Text()
        rendered.append(lead, style=style)
        rendered.append_text(line)
        console.print(rendered, soft_wrap=True, highlight=False)


def _case_description(description: Any, passed: bool) -> str:
    """Keep the scenario and diagnostic; give every test one result phrase."""
    text = str(description).rstrip()
    text = re.sub(
        r"(?::?\s+)?(?:not )?as expected(?P<stream> on"
        r" stderr)?(?=[.!]?$|[,;]|\s+[-(])",
        lambda match: match.group("stream") or "",
        text,
    )
    text = text.rstrip(" :.!")
    text = re.sub(r': (?:returned|output) ', ' output ', text)
    return text + (" as expected" if passed else " not as expected")


def _case_printed() -> None:
    """Note that the current stage has printed a case."""
    staged = staged_report()
    if staged is not None:
        staged.case_open = True


def _wrap_title(title: str, width: int) -> list[str]:
    """Wrap a case title at spaces; split a word too long for the column after
    its last '.' (else '(', else '_') that fits - TransformCreatureFactory. /
    create_evolved(): - rather than at whatever character reaches the edge. A
    word with no such point past half the column folds."""
    pieces = []
    for word in title.split(' '):
        first = True
        while len(word) > width:
            # A point that would leave a stub (FT_ / NBR2=...) is worse than
            # the fold.
            cut = next(
                (
                    at
                    for at in (word.rfind(mark, 0, width) for mark in '.(_')
                    if at + 1 >= width // 2
                ),
                width - 1,
            )
            cut += 1
            pieces.append((word[:cut], first))
            word, first = word[cut:], False
        pieces.append((word, first))
    lines, line = [], ''
    for piece, spaced in pieces:
        joined = line + (' ' if spaced and line else '') + piece
        if len(joined) <= width or not line:
            line = joined
        else:
            lines.append(line)
            line = piece
    return lines + [line]


def print_test_pass(
    index: Any,
    description: Any,
    presentation: Optional["CasePresentation"] = None,
) -> None:
    """Record and print a passing case."""
    description = _case_description(description, True)
    index = record_case(index, True, description)
    prefix = f" ✓ [{index}] "
    if concise_cases():
        # The presenter may open a section first; it reuses a failed case's
        # gap.
        presentation = presentation or present_case(description, True)
        _take_fail_gap()
        _case_printed()
        view = presentation or CasePresentation(
            description.removesuffix(' as expected')
        )
        if view.result:
            title_width = 44 - len(prefix)
            titles = _wrap_title(view.title, title_width)
            values = Text(view.result).wrap(
                console, BANNER_WIDTH - 46, overflow='fold'
            )
            for line, (title, value) in enumerate(
                zip_longest(titles, values, fillvalue='')
            ):
                lead = prefix if line == 0 else ' ' * len(prefix)
                text = lead + str(title).ljust(title_width) + '  ' + str(value)
                console.print(
                    Text(text.rstrip(), style='sea_green2'), soft_wrap=True
                )
        else:
            _print_wrapped(
                prefix, Text(view.title, style='sea_green2'), 'sea_green2'
            )
        return
    _take_fail_gap()
    _print_wrapped(prefix, Text(description, style='sea_green2'), 'sea_green2')


def print_test_fail(
    index: Any,
    description: Any,
    expected: Any = None,
    actual: Any = None,
    presentation: Optional["CasePresentation"] = None,
) -> None:
    """Record and print a failing case with its expected and actual values."""
    description = _case_description(description, False)
    index = record_case(index, False, description, expected, actual)
    if concise_cases():
        presentation = presentation or present_case(
            description, False, expected, actual
        )
        _case_printed()
        view = presentation or CasePresentation(
            description.removesuffix(' not as expected'),
            expected=None if expected is None else str(expected),
            actual=None if actual is None else str(actual),
        )
        _print_wrapped(
            f" ✖ [{index}] ",
            Text(view.title, style='deep_pink2'),
            'deep_pink2',
        )
        indent = ' ' * (len(str(index)) + 6)
        fields = [
            ('Call', view.call or None),
            ('Expected', view.expected),
            ('Got', view.actual if view.actual else actual),
            *view.details,
        ]
        width = max(len(label) for label, _ in fields)
        for label, value in fields:
            if value is not None:
                _print_wrapped(
                    indent + (label + ':').ljust(width + 2),
                    Text(str(value)),
                    'deep_pink2',
                )
        console.print()
        global _GAP_AFTER_FAIL
        _GAP_AFTER_FAIL = True
        staged = staged_report()
        if staged is not None:
            staged.case_open = False  # the gap is already printed
        return
    # Keep the scenario; show expected/actual only when the caller has them.
    _print_wrapped(
        f" ✖ [{index}] ", Text(description, style='deep_pink2'), 'deep_pink2'
    )
    if expected is not None:
        _print_wrapped(
            '       expected: ',
            Text(display_str(str(expected), limit=200)),
            'deep_pink2',
        )
    if actual is not None:
        _print_wrapped(
            '       got:      ',
            Text(display_str(str(actual), limit=200)),
            'deep_pink2',
        )


def print_test_unknown(
    index: Any,
    description: Any,
    expected: Any = None,
    actual: Any = None,
    presentation: Optional["CasePresentation"] = None,
) -> None:
    """A case with no established verdict: shown in yellow with '?', never a
    failure."""
    index = record_case(index, None, description, expected, actual)
    _case_printed()
    view = presentation or CasePresentation(
        description, expected=expected, actual=actual
    )
    _print_wrapped(
        f" ? [{index}] ", Text(view.title, style='yellow'), 'yellow'
    )
    indent = ' ' * (len(str(index)) + 6)
    fields = [
        ('Call', view.call or None),
        ('Expected', view.expected),
        ('Got', view.actual if view.actual else actual),
        *view.details,
    ]
    width = max(len(label) for label, _ in fields)
    for label, value in fields:
        if value is not None:
            _print_wrapped(
                indent + (label + ':').ljust(width + 2),
                Text(str(value)),
                'yellow',
            )
    console.print()
    global _GAP_AFTER_FAIL
    _GAP_AFTER_FAIL = True
    staged = staged_report()
    if staged is not None:
        staged.case_open = False


# Messages of TestInconclusive entries, printed after the status (main.py).
SUMMARIES_PRINTED = 0


def print_exercise_result(
    exercise_name: str,
    passed: int,
    total: int,
    failed: bool = False,
    inconclusive: bool = False,
) -> None:
    """Print an exercise's result line, unless a group sums it."""
    global SUMMARIES_PRINTED
    if record_summary(exercise_name, passed, total):
        return
    SUMMARIES_PRINTED += 1
    presenter = current_presenter()
    if presenter is not None:
        exercise_name = presenter.summary_name(exercise_name)
    staged = staged_report()
    if staged is not None:
        # The summary already ends with the gap the next block needs.
        staged.blank_pending = staged.case_open = False
        staged.stage_fresh = True
    if not _take_fail_gap() and concise_cases():
        console.print()
    exercise_name = escape(exercise_name)
    if total == 0:
        console.print(
            "[bold black on deep_pink2] FAIL [/bold black on deep_pink2]"
            f" {exercise_name} (0 tests executed)\n"
        )
        return

    percent = (passed / total) * 100

    if percent == 100 and not failed and inconclusive:
        console.print(
            "[bold black on yellow] UNKNOWN [/bold black on yellow]"
            f" {exercise_name} ({passed}/{total}) — one check inconclusive\n"
        )
    elif percent == 100 and not failed:
        console.print(
            "[bold black on sea_green2] PASS [/bold black on sea_green2]"
            f" {exercise_name} ({passed}/{total})\n"
        )
    else:
        note = " — additional checks failed" if passed == total else ""
        console.print(
            "[bold black on deep_pink2] FAIL [/bold black on deep_pink2]"
            f" {exercise_name} ({passed}/{total}){note}\n"
        )
