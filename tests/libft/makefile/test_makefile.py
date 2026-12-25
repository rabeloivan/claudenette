import os
import shutil
from typing import Any, Optional

from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_section,
    print_test_fail,
    print_test_pass,
)
from utils.result_lines import print_exercise_result

from ..build_utils import (
    archive_defines,
    archive_is_ar,
    makefile_wildcards,
    mentions_libtool,
    run_make,
    seeded_copy,
)

NAME = "libft.a"


def _turned_in(student_dir: Any) -> Any:
    """Every ft_*.c file belongs in the normal library build (subject 19.3)."""
    return [
        name[:-2] for name in sorted(os.listdir(student_dir))
        if name.startswith("ft_") and name.endswith(".c")
    ]


def exit_status(target: str, code: int) -> str:
    """Say how a make command ended."""
    command = f"`make {target}`" if target else "`make`"
    if code < 0:
        return f"{command} did not finish"
    return f"{command} exited with status {code}"


def presence(path: str) -> str:
    """Say whether a file is there after a rule ran."""
    name = os.path.basename(path)
    return f"{name} exists" if os.path.exists(path) else f"{name} is missing"


def run_libft_makefile(student_file: str) -> bool:
    """Grade the Makefile: its rules, flags, relinking and the archive it
    builds.
    """
    student_dir = os.path.dirname(os.path.abspath(student_file)) or "."
    build_dir = seeded_copy(student_dir)
    lib_path = os.path.join(build_dir, NAME)

    passed_count = 0
    total_count = 0

    def check(
        condition: Any,
        description: str,
        detail: Any = None,
        title: Optional[str] = None,
        result: Any = '',
    ) -> None:
        """Count and print one Makefile case."""
        nonlocal passed_count, total_count
        total_count += 1
        if condition:
            print_test_pass(
                total_count,
                description,
                presentation=CasePresentation(title or description, result),
            )
            passed_count += 1
        else:
            print_test_fail(
                total_count,
                description,
                actual=detail,
                presentation=CasePresentation(
                    title or description,
                    expected=description,
                    actual=detail or 'check failed',
                ),
            )

    try:
        print_command_execution("make (in a scratch copy of the sources)")
        print_test_section("Makefile checks")

        # The flags are read from `make -n` on the untouched tree, which lists
        # every command the build would run - @-silenced recipes included - and
        # compared token by token, so -Walloc-zero is not taken for -Wall. The
        # subject asks for "-Wall, -Wextra, and -Werror, using cc", nothing
        # more: printing the commands and that exact order are C09 ex01's own
        # rules ("in that order"), and holding libft to them graded a silent
        # Makefile, or `-Werror -Wall -Wextra`, KO.
        dry_output, _ = run_make(build_dir, ["-n"])
        dry_tokens = set(dry_output.split())

        # 1. bare `make` - the default target must build the library
        output, code = run_make(build_dir)
        check(
            code == 0,
            "bare `make` exits successfully",
            detail=output.strip()[-300:] or exit_status("", code),
            title='Default target',
            result='build succeeded',
        )
        check(
            os.path.exists(lib_path),
            f"bare `make` produces {NAME} at the root",
            detail=presence(lib_path),
            title='Library output',
            result=NAME + ' created',
        )
        check(
            {"-Wall", "-Wextra", "-Werror"} <= dry_tokens,
            "compile commands use -Wall, -Wextra and -Werror",
            detail=dry_output.strip()[:300] or "`make -n` printed no command",
            title='Compilation flags', result='-Wall -Wextra -Werror',
        )
        # Compiling with -std=c99 is forbidden.
        check(
            "-std=c99" not in dry_tokens,
            "compile commands do not use -std=c99, which the subject forbids",
            detail=dry_output.strip()[:300] or "`make -n` printed no command",
            title='Language flags', result='-std=c99 absent',
        )

        # Sources listed by name: a wildcard in the Makefile fails.
        wildcards = makefile_wildcards(os.path.join(build_dir, "Makefile"))
        check(
            not wildcards,
            "the Makefile lists sources without wildcards",
            detail="; ".join(wildcards) or None,
            title='Source list', result='no wildcard',
        )

        # 2. the library is an ar archive, not a libtool one
        check(
            archive_is_ar(lib_path),
            f"{NAME} is an ar archive whose members can be listed",
            detail=(
                "ar cannot list it" if os.path.exists(lib_path)
                else presence(lib_path)
            ),
            title='Archive format', result='readable ar archive',
        )
        check(
            not mentions_libtool(os.path.join(build_dir, "Makefile")),
            "the Makefile does not invoke libtool, which the subject forbids",
            detail="the Makefile names libtool",
            title='Archive tool', result='libtool absent',
        )
        missing = sorted(
            set(_turned_in(student_dir)) - archive_defines(lib_path)
        )
        check(
            not missing,
            f"{NAME} defines every mandatory function turned in",
            detail=(
                "missing from the archive: " + ", ".join(missing)
                if missing
                else None
            ),
            title='Archive symbols',
            result='submitted functions defined',
        )

        # 3. no unnecessary relinking - a second
        #    `make` on an unchanged tree must not rebuild the archive.
        before = os.path.getmtime(lib_path) if os.path.exists(lib_path) else 0
        second_output, _ = run_make(build_dir)
        after = os.path.getmtime(lib_path) if os.path.exists(lib_path) else 0
        check(
            before == after,
            "a second `make` on an unchanged tree does not relink",
            detail=(second_output.strip()[:300]
                    or f"{NAME} was rebuilt"),
            title='Repeated make', result='no unnecessary relinking',
        )

        # 4. the four rules the subject names, checked by behaviour
        _, code = run_make(build_dir, ["clean"])
        objects = [n for n in os.listdir(build_dir) if n.endswith(".o")]
        check(
            code == 0,
            "`make clean` exits successfully",
            detail=exit_status("clean", code),
            title='clean',
            result='command succeeded',
        )
        check(
            not objects,
            "`make clean` removes the .o files",
            detail="still there: " + ", ".join(sorted(objects)),
            title='clean — object files',
            result='removed',
        )
        check(os.path.exists(lib_path), f"`make clean` leaves {NAME} in place",
              detail=presence(lib_path), title='clean — library',
              result='preserved')

        _, code = run_make(build_dir, ["fclean"])
        check(
            code == 0,
            "`make fclean` exits successfully",
            detail=exit_status("fclean", code),
            title='fclean',
            result='command succeeded',
        )
        check(
            not os.path.exists(lib_path),
            f"`make fclean` also removes {NAME}",
            detail=presence(lib_path),
            title='fclean — library',
            result='removed',
        )

        output, code = run_make(build_dir, ["re"])
        check(
            code == 0,
            "`make re` exits successfully from a clean tree",
            detail=exit_status("re", code),
            title='re',
            result='command succeeded',
        )
        check(
            os.path.exists(lib_path),
            f"`make re` rebuilds {NAME}",
            detail=presence(lib_path),
            title='re — library',
            result='rebuilt',
        )

        run_make(build_dir, ["fclean"])
        _, code = run_make(build_dir, ["all"])
        check(
            code == 0,
            "`make all` exits successfully",
            detail=exit_status("all", code),
            title='all',
            result='command succeeded',
        )
        check(
            os.path.exists(lib_path),
            f"explicit `make all` also builds {NAME}",
            detail=presence(lib_path),
            title='all — library',
            result=NAME + ' created',
        )

        # Of the five required rules, $(NAME) is the one nothing above
        # invokes.
        run_make(build_dir, ["fclean"])
        _, code = run_make(build_dir, [NAME])
        check(
            code == 0 and os.path.exists(lib_path),
            f"`make {NAME}` (the $(NAME) rule) builds the library",
            detail=f"{exit_status(NAME, code)}; {presence(lib_path)}",
            title='Library target', result=NAME + ' created',
        )

        # Libft (subject 19.3): global variables are forbidden.
        # Imported here to avoid a cycle: tests.source_globals imports
        # tests.libft.build_utils.
        from tests.source_globals import globals_check
        from pathlib import Path
        run_make(build_dir, ["fclean"])
        no_globals, count = globals_check(Path(build_dir))
        check(no_globals, "the sources declare no global variables",
              detail=count, title='Global variables', result='none declared')

        print_exercise_result("Makefile", passed_count, total_count)
        return passed_count == total_count

    finally:
        shutil.rmtree(build_dir, ignore_errors=True)
