"""Count variables using the pinned C parser, after conditional
preprocessing."""
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Iterable


def _marker_path(value: str) -> Path:
    """Return the file a #line marker names."""
    # Clang escapes UTF-8 bytes, quotes and backslashes in #line filenames.
    # Decode the C escapes as bytes before applying the filesystem encoding.
    def unescape(match: re.Match[bytes]) -> bytes:
        """Decode one C escape of a #line filename."""
        escape = match[1]
        return bytes([int(escape, 8)]) if escape[:1].isdigit() else escape

    return Path(os.fsdecode(re.sub(rb'\\([0-7]{1,3}|["\\])', unescape,
                                   os.fsencode(value)))).resolve()


def _own_text(source: str, own_files: set[Path], flags: list[str]) -> str:
    """The preprocessed text of `source` that comes from the student's own
    files."""
    result = subprocess.run(['cc', '-E', *flags, source], capture_output=True,
                            text=True, timeout=30)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    active = False
    lines: list[str] = []
    for line in result.stdout.splitlines(keepends=True):
        marker = re.match(r'^#\s+\d+\s+"((?:\\.|[^"\\])*)"', line)
        if marker:
            active = _marker_path(marker[1]) in own_files
        elif active:
            lines.append(line)
    return ''.join(lines)


def _parse(
    sources: list[str], flags: list[str]
) -> dict[str, tuple[int, int, list[str]]]:
    """Per translation unit: (global variables, static variables, defined
    function names)."""
    # System headers contain their own globals. Line markers retain only the
    # student's translation units and headers after the compiler expands
    # macros.
    from norminette.context import Context
    from norminette.file import File
    from norminette.lexer import Lexer
    from norminette.registry import Registry
    from norminette.scope import GlobalScope

    class Declarations(Registry):
        """A norminette registry that counts global and static declarations."""

        def __init__(self) -> None:
            """Start with no declaration counted."""
            super().__init__()
            self.globals = 0
            self.statics = 0
            self.functions: list[str] = []

        def run_rules(self, context: Any, rule: Any) -> Any:
            """Count a variable declaration, then run the rule."""
            if (rule.__name__ == 'CheckIdentifierName' and context.history
                    and context.history[-1].name == 'IsVarDeclaration'):
                count = len(context.scope.vars_name)
                tokens = context.tokens[:context.tkn_scope]
                if context.scope.name == 'GlobalScope':
                    self.globals += count
                if any(token.type == 'STATIC' for token in tokens):
                    self.statics += count
            scope = context.scope
            if (
                rule.__name__ == 'IsFuncDeclaration'
                and type(scope) is GlobalScope
            ):
                # Prototypes do not count: only a definition increments the
                # scope.
                before = scope.functions
                result = super().run_rules(context, rule)
                if scope.functions > before:
                    self.functions.append(scope.fnames[-1])
                return result
            return super().run_rules(context, rule)

    own_files = {Path(path).resolve() for path in sources}
    units: dict[str, tuple[int, int, list[str]]] = {}
    for source in sources:
        if not source.endswith('.c'):
            continue
        file = File(source, _own_text(source, own_files, flags))
        declarations = Declarations()
        declarations.run(Context(file, list(Lexer(file)), 0, None))
        units[source] = (
            declarations.globals,
            declarations.statics,
            declarations.functions,
        )
    return units


def variable_counts(sources: list[str], flags: list[str]) -> tuple[int, int]:
    """Return the number of global and static variables the sources declare."""
    units = _parse(sources, flags).values()
    return sum(unit[0] for unit in units), sum(unit[1] for unit in units)


def defined_functions(source: str, headers: Iterable[str],
                      flags: list[str]) -> list[str]:
    """Names of the functions `source` defines, including any its own headers
    define."""
    return _parse([source, *headers], flags)[source][2]
