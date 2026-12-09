"""File-scope variables in a Makefile project.

Used by subjects that forbid global variables (Libft 19.3, among others). Built
from `make -Bn`, so the build's own -D/-U switches select the active
declarations.
"""
from pathlib import Path
import shlex

from tests.get_next_line.declarations import variable_counts
from tests.libft.build_utils import run_make


def globals_check(root: Path, bonus: bool = False) -> tuple[bool, str]:
    """Check that no source declares a global variable."""
    from norminette.exceptions import CParsingError

    sources = [str(path) for path in sorted(root.rglob('*'))
               if path.suffix in ('.c', '.h') and '.git' not in path.parts
               and (bonus or not path.stem.endswith('_bonus'))]
    includes = sorted({str(Path(source).parent) for source in sources})
    flags = [arg for path in includes for arg in ('-I', path)]
    # Respect the build's -D/-U switches when selecting active declarations.
    # Work on the same scratch project as the build, never invoke make here
    # against the original submission.
    output, code = run_make(str(root), ['-Bn', *(['bonus'] if bonus else [])])
    if code:
        return False, 'could not read compiler flags for the globals check'
    commands = []
    for line in output.splitlines():
        try:
            commands.append(shlex.split(line))
        except ValueError:
            continue
    headers = [source for source in sources if source.endswith('.h')]
    count = 0
    for source in (source for source in sources if source.endswith('.c')):
        defines: list[str] = []
        for command in commands:
            if not any(Path(arg).name == Path(source).name for arg in command):
                continue
            for index, arg in enumerate(command):
                if arg in ('-D', '-U') and index + 1 < len(command):
                    defines.extend((arg, command[index + 1]))
                elif arg.startswith(('-D', '-U')):
                    defines.append(arg)
        try:
            found, _ = variable_counts([source, *headers], [*flags, *defines])
        # norminette reports the same file as an error
        except CParsingError as exc:
            return (
                False,
                (
                    f'could not parse {Path(source).name} for global'
                    f' variables: {exc}'
                ),
            )
        count += found
    return count == 0, f'{count} file-scope variable declarations'
