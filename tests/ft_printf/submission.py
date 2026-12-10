"""ft_printf's submission checks before any case runs: norminette, the
Makefile, the archive's external calls, the header and file-scope variables;
and the generated cases.h."""
from pathlib import Path
import subprocess
from typing import Any, Callable, Optional

from tests.libft.build_utils import archive_is_ar, run_make
from utils.norminette import already_checked
from utils.reporting import grouped_norm_report
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_section,
    print_test_stage,
)
from .build import NAME, check_archive_symbols, check_makefile, find_header
from .cases import Case, c_string, oracle_call


def norm(root: Path, part: str, norm_check: Optional[Callable[[str], Any]],
         blank_before: bool) -> bool:
    """Run norminette on the sources; return whether a stage was
    shown."""
    norm_stage = part == 'mandatory'
    if norm_check is not None:
        norm_sources = [
            source
            for source in root.rglob('*')
            if source.suffix in ('.c', '.h') and '.git' not in source.parts
        ]
        header_source = find_header(root)
        if header_source not in norm_sources:
            norm_sources.append(header_source)
        # A bonus group reuses the verdicts already shown for the same
        # files.
        norm_stage = norm_stage or not all(
            already_checked(str(source)) for source in norm_sources
        )
        if norm_stage:
            print_test_stage(
                blank_before=blank_before, reset_index=False
            )
        with grouped_norm_report(root):
            for source in norm_sources:
                norm_check(str(source))
    return norm_stage


def makefile(project: Path, part: str, check: Callable[..., bool],
             norm_stage: bool) -> Path:
    """The Makefile checks; return the archive path."""
    print_test_section('Makefile checks', separate=norm_stage)
    if part == 'mandatory':
        return check_makefile(project, check)
    output, code = run_make(str(project), ['bonus'])
    archive = project / NAME
    check(code == 0 and archive_is_ar(str(archive)),
          'make bonus builds libftprintf.a', output[-1200:])
    return archive


def symbols(archive: Path, check: Callable[..., bool]) -> None:
    """The archive's external calls against the allowed functions."""
    print_test_stage(blank_before=True, reset_index=False)
    print_command_execution(
        'nm -g libftprintf.a (checking allowed functions: malloc,'
        ' free, write, va_start, va_arg, va_copy, va_end)'
    )
    symbols_ok, diagnostic = check_archive_symbols(archive)
    check(
        symbols_ok,
        'archive external calls use the allowed functions or supplied'
        ' Libft',
        diagnostic,
        presentation=CasePresentation(
            'External calls',
            'use permitted functions',
            expected='permitted external functions',
            actual=diagnostic,
        ),
    )


def header(temp: Path, project: Path, check: Callable[..., bool]) -> None:
    """ft_printf.h compiles alone and declares ft_printf."""
    print_test_stage(blank_before=True, reset_index=False)
    print_command_execution('checking ft_printf.h')
    probe = temp / 'header.c'
    header_path = find_header(project)
    probe.write_text('#include "ft_printf.h"\n'
                     'int (*prototype)(const char *, ...) = ft_printf;\n')
    include_dirs = sorted({path.parent for path in project.rglob('*.h')})
    includes = [
        flag for path in include_dirs for flag in ('-I', str(path))
    ]
    header = subprocess.run(
        [
            'cc',
            '-Wall',
            '-Wextra',
            '-Werror',
            '-I',
            str(header_path.parent),
            '-I',
            str(project),
            *includes,
            '-c',
            str(probe),
            '-o',
            str(temp / 'header.o'),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    print_test_section('Header validation')
    check(
        header.returncode == 0,
        'ft_printf.h compiles independently and declares int'
        ' ft_printf(const char *, ...)',
        header.stderr,
        presentation=CasePresentation(
            'Standalone compilation and ft_printf prototype',
            expected='int ft_printf(const char *, ...)',
            actual=header.stderr or None,
        ),
    )


def file_scope_variables(project: Path, part: str,
                         check: Callable[..., bool]) -> None:
    """The sources declare no global variable."""
    print_test_section('Source requirements')
    # Imported here: tests.source_globals imports tests.libft.build_utils.
    from tests.source_globals import globals_check
    try:
        no_globals, count = globals_check(project, part != 'mandatory')
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        no_globals, count = (
            False,
            f'could not verify global variables: {exc}',
        )
    check(
        no_globals,
        'the sources declare no global variables',
        count,
        presentation=CasePresentation(
            'File-scope variables',
            'none',
            expected='no global variables',
            actual=count,
        ),
    )


def write_cases(temp: Path, cases: list[Case]) -> None:
    """Write cases.h: each case's string protection and its call."""
    lines = [
        'static void prepare_case(int index)',
        '{',
        '    switch (index)',
        '    {',
    ]
    for index, case in enumerate(cases):
        if case.string_size is not None:
            lines.append(
                f'    case {index}: protect_string({case.string_size},'
                f' {int(case.terminated)}); break;'
            )
    lines += [
        '    default: break;',
        '    }',
        '}',
        'static int invoke_case(int index)',
        '{',
        '    switch (index)',
        '    {',
    ]
    for index, case in enumerate(cases):
        arguments = ', '.join((c_string(case.format), *case.arguments))
        reference_format, reference_arguments = oracle_call(case)
        if (reference_format, reference_arguments) != (
            case.format,
            case.arguments,
        ):
            reference = ', '.join(
                (c_string(reference_format), *reference_arguments)
            )
            lines.append(
                f'    case {index}: if (g_h_call == reference_printf) '
                f'return g_h_call({reference}); '
                f'return g_h_call({arguments});'
            )
            continue
        lines.append(f'    case {index}: return g_h_call({arguments});')
    lines += ['    default: exit(90);', '    }', '}']
    (temp / 'cases.h').write_text('\n'.join(lines) + '\n')
