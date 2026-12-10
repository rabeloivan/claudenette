"""The records an entry's checks pass along: the entry as read from the
mapping (Entry), the prechecks' outcome (Prechecks) and the test runner's
(TestOutcome)."""
from typing import Callable, NamedTuple, Optional

from utils.spec import MappingEntry, TestSpec, source_module_of


class Entry(NamedTuple):
    """A mapping entry ready to grade: its key, its TestSpec fields and what it
    needs."""
    # the mapping key: a submission-relative file or directory
    path: str
    name: str
    run_func: Optional[Callable[..., bool]]
    allowed_fns: list
    options: dict
    contract_module: str        # the module whose shared contracts apply
    required_paths: list        # the key, then its source_files

    @classmethod
    def of(
        cls, path: str, mapping_entry: MappingEntry, module_name: str
    ) -> "Entry":
        """Build an Entry from a mapping key and its mapping entry."""
        name, run_func, allowed_fns, options = TestSpec.of(mapping_entry)
        required = list(
            dict.fromkeys([path] + options.get("source_files", []))
        )
        return cls(path, name, run_func, allowed_fns, options,
                   source_module_of(mapping_entry, module_name), required)

    def sources(self) -> list:
        """Return the source files the entry checks, its key by default."""
        sources: list = self.options.get("source_files", [self.path])
        return sources

    def compile_variants(self) -> list:
        """Return the flag sets the entry is compiled with, one per variant."""
        variants: list = self.options.get(
            "compile_variants", [self.options.get("compile_flags")]
        )
        return variants


class Prechecks(NamedTuple):
    """The style and allowed-function verdicts before the runner; bypassed when
    a --skip-* option left one of them out."""
    norm_passed: bool
    fns_passed: bool
    bypassed: bool


class TestOutcome(NamedTuple):
    """What the runner and the shared contracts concluded for one entry."""
    passed: bool
    crashed: bool
    unavailable: bool
    # unavailable only by a check with no established verdict
    inconclusive: bool
    # its output already ends with a PASS/FAIL block
    summary_printed: bool
    # why an inconclusive entry has no verdict (shown after the status)
    note: str = ''
