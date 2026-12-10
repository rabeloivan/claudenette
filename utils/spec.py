"""Mapping entries: the TestSpec view of one entry and what grading it
involves.

A module's get_mapping() returns plain tuples, (display_name, run_func,
allowed_functions) with an optional options dictionary; TestSpec names their
fields once, so nothing else indexes entry[3] or counts its length.
"""
import os
from typing import Any, Callable, NamedTuple, Optional, Union


class TestSpec(NamedTuple):
    """One mapping entry: what is displayed, what grades it and what it may
    use."""
    name: str
    run: Optional[Callable[..., bool]]
    allowed: Any
    options: dict

    @classmethod
    def of(cls, entry: "MappingEntry") -> "TestSpec":
        """Return a mapping entry as a TestSpec, with empty options by
        default.
        """
        if isinstance(entry, cls):
            return entry
        name, run, allowed = entry[:3]
        return cls(name, run, allowed, entry[3] if len(entry) == 4 else {})


# What get_mapping() returns per key: a 3- or 4-tuple (or already a TestSpec).
MappingEntry = Union[TestSpec, tuple]
# A module's mapping: submission-relative file or directory -> entry.
TestMap = dict[str, MappingEntry]


def entry_options(entry: MappingEntry) -> dict:
    """Return the options dictionary of a mapping entry."""
    return TestSpec.of(entry).options


def source_module_of(entry: MappingEntry, module: str) -> str:
    """The Piscine module whose rules an entry reuses (Piscine Reloaded), else
    its own."""
    source: str = entry_options(entry).get("source_module", module)
    return source


def uses_flake8(entry: MappingEntry) -> bool:
    """Whether grading this mapping entry runs flake8 (the Python style
    check)."""
    return bool(entry_options(entry).get("python_precheck"))


def uses_mypy(entry: MappingEntry) -> bool:
    """Whether grading this mapping entry may run mypy (it needs it
    installed)."""
    return "mypy" in entry_options(entry).get("requires_python_modules", [])


def uses_function_check(entry: MappingEntry) -> bool:
    """Whether grading this mapping entry checks allowed functions or calls.

    C entries check them with nm, Python entries their authorized calls;
    skip_precheck entries (shell, Makefile-free stacks, text files) and
    Python subjects that forbid nothing (no_function_check) check none."""
    options = entry_options(entry)
    if options.get("python_precheck"):
        return not options.get("no_function_check")
    return not options.get("skip_precheck", False)


def is_bonus(entry: MappingEntry) -> bool:
    """Whether a mapping entry is a separately evaluated bonus."""
    return bool(entry_options(entry).get("bonus"))


def uses_norminette(entry: MappingEntry) -> bool:
    """Whether grading this mapping entry runs norminette at all."""
    options = entry_options(entry)
    if options.get("runner_checks_norm"):
        return True
    return not options.get("skip_precheck", False) and not options.get(
        "python_precheck"
    )


def root_turn_in_of(test_map: TestMap, piscine: bool) -> Optional[list[str]]:
    """The top-level directories turned in, when nothing else may sit at the
    root.

    The Piscine turns in exNN/ directories: anything else at the repository
    root (an output capture, a stray file) is an extra file for every exercise,
    as bsq's root check already makes it. Built from the whole module, so a
    filtered run does not report the other exercises' directories.
    The same holds for any module whose every entry lives in a subdirectory
    (Python Modules 00-05 and 08-10); modules that already check the whole
    tree recursively need nothing more (None).
    An entry sits in a subdirectory when its key has one (ex0/file.py) or names
    the directory every one of its files lives in (Python Modules 08-10:
    'ex0').
    """
    def entry_top(path: str, entry: MappingEntry) -> Optional[str]:
        """Return the top directory of an entry, or None for a
        root-level file.
        """
        parts = os.path.normpath(path).split(os.sep)
        if len(parts) > 1 or piscine:
            return parts[0]
        files = entry_options(entry).get('source_files') or []
        if files and all(
            os.path.normpath(f).split(os.sep)[0] == path for f in files
        ):
            return path
        return None

    tops = {entry_top(path, entry) for path, entry in test_map.items()}
    recursive = any(
        entry_options(entry).get('recursive_extra_files')
        for entry in test_map.values()
    )
    if None not in tops and '.' not in tops and not recursive:
        # None is not among them
        return sorted(top for top in tops if top is not None)
    return None


def checks_extra_files(
    path: str, entry: MappingEntry, root_turn_in: Optional[list[str]]
) -> bool:
    """Whether grading this entry runs an extra-files check (--skip-extra
    applies).

    A file key always allows at least itself; a directory key only checks with
    an explicit allowed_files list; the root check covers every entry."""
    return (
        bool(root_turn_in)
        or not os.path.isdir(path)
        or bool(entry_options(entry).get("allowed_files"))
    )


def turned_in_headers(key: str, test_map: TestMap) -> list[str]:
    """Headers beside a file key that are not mapping keys themselves.

    ft_list.h (every C12 exercise), ft_btree.h (C13) and the headers of the
    Makefile-built exercises are turned in and must follow the norm, but only
    keys were ever norminetted - a header breaking the norm scored OK, where
    the norm applies to every file. A directory key needs none of this:
    norminette already recurses into it.
    """
    here = os.path.dirname(key) or "."
    keys = {os.path.normpath(k) for k in test_map}
    return [
        os.path.join(here, name)
        for name in sorted(os.listdir(here))
        if name.endswith(".h")
        and os.path.normpath(os.path.join(here, name)) not in keys
    ]
