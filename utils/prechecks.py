"""An entry's checks before its test runner: the extra-file verdict and the
prechecks (norminette or flake8, allowed functions), in grading order."""
import fnmatch
import glob
import os
from types import ModuleType
from typing import TYPE_CHECKING, Optional

from utils.entry_types import Entry, Prechecks
from utils.extra_files import check_no_extra_files
from utils.functions import check_allowed_functions
from utils.norminette import check_norminette
from utils.spec import TestMap, turned_in_headers

if TYPE_CHECKING:  # grading imports this module; the type only, for mypy
    from utils.grading import RunOptions

# --- extra files
# -------------------------------------------------------------------


def extra_files_verdict(
    entry: Entry, root_turn_in: Optional[list[str]], skip_extra: bool
) -> tuple[bool, bool]:
    """(files passed, bypassed): the turn-in check of entry, or its
    --skip-extra bypass."""
    check_dir, allowed_set = _extra_files_scope(entry)
    # --skip-extra: the entry had this check, so it cannot be vouched for.
    bypassed = skip_extra and bool(root_turn_in or allowed_set)
    if skip_extra:
        return True, bypassed
    root_passed = check_no_extra_files(
        '.', root_turn_in, turn_in_files=[f'{top}/' for top in root_turn_in],
    ) if root_turn_in else True
    files_passed = (
        check_no_extra_files(
            check_dir,
            allowed_set,
            turn_in_files=entry.options.get('turn_in_files'),
            recursive=entry.options.get('recursive_extra_files', False),
        )
        if allowed_set
        else True
    )
    return root_passed and files_passed, bypassed


def _extra_files_scope(entry: Entry) -> tuple[str, Optional[list]]:
    """(directory checked, allowed patterns) for entry's extra-file check."""
    # "You must not leave any additional files..." applies regardless
    # of whether this exercise is C at all, so this check is entirely
    # independent of skip_precheck. Directory-keyed mappings (rush01's
    # "ex00", bsq's ".") have no single "the primary file" to default
    # to, so they rely entirely on an explicit allowed_files pattern
    # list; a file-keyed mapping always at least allows itself.
    extra_allowed_files = entry.options.get("allowed_files")
    if os.path.isdir(entry.path):
        return entry.path, extra_allowed_files
    check_dir = os.path.dirname(entry.path) or "."
    explicit = list(extra_allowed_files or [])
    own_name = os.path.basename(entry.path)
    # A file key implicitly allows itself, which is what makes the
    # check work for a Piscine exercise that declares no list at all.
    # Skip the prefix when the explicit list already matches the file:
    # libft's shared list covers every key through "ft_*.c", so
    # prepending added nothing except a different first entry per key -
    # which printed "allowed: Makefile, Makefile, ..." and, worse, made
    # 45 identical checks look distinct so none could be cached.
    if any(fnmatch.fnmatch(own_name, pattern) for pattern in explicit):
        return check_dir, explicit
    return check_dir, [own_name] + explicit


# --- prechecks
# ---------------------------------------------------------------------


def run_prechecks(entry: Entry, test_module: ModuleType, test_map: TestMap,
                  run_options: "RunOptions") -> Prechecks:
    """Norm (flake8 for Python) and allowed functions, as the entry's kind
    asks."""
    if entry.options.get("python_precheck"):
        # flake8 is the Python style check: --skip-flake8, not --skip-norm.
        norm_passed, fns_passed = test_module.check_prechecks(
            entry.required_paths,
            skip_norm=run_options.skip_flake8,
            skip_fn=run_options.skip_fn,
        )
        return Prechecks(
            norm_passed,
            fns_passed,
            run_options.skip_flake8 or run_options.skip_fn,
        )
    if entry.options.get("skip_precheck", False):
        # Norminette and "allowed functions" are C-specific concepts
        # (style rules, nm -u on a compiled object) - for an exercise
        # whose deliverable isn't C at all (a shell one-liner, a
        # filesystem artifact), running them isn't just unnecessary,
        # it's a category error, even though they happen to no-op
        # harmlessly rather than misfire. Neither check means anything
        # for these exercises, so skip both entirely instead of relying
        # on the no-op.
        return Prechecks(True, True, False)
    return _c_prechecks(
        entry, test_map, run_options.skip_norm, run_options.skip_fn
    )


def _c_prechecks(
    entry: Entry, test_map: dict, skip_norm: bool, skip_fn: bool
) -> Prechecks:
    """Run the C prechecks of an entry: norminette and allowed functions."""
    # skip_precheck means "this check doesn't apply here"; --skip-norm
    # / --skip-fn mean "it applies but the student chose not to run
    # it". Only the second is dishonest to report as a plain OK, so
    # only the second sets checks_bypassed - see the ladder below.
    #
    # A key that is neither C source nor a directory of it - the
    # Makefile of C10, C11 ex05 and rush02, C09's libft_creator.sh -
    # has no norm and no symbols of its own; each of those tests runs
    # norminette and nm on the sources itself. Handing the Makefile to
    # norminette only ever worked by accident: every version prints
    # "'Makefile' is not valid C or C header file", 3.3.59 exited 0 on
    # it, and 3.3.60 exits 1 - which made every one of those exercises
    # NORM ERR on a fresh install. skip_precheck would be the wrong
    # fix: it also tells preflight() the module needs no toolchain,
    # and these tests do need norminette, cc and nm for their sources.
    key_is_source = (
        bool(entry.options.get("source_files"))
        or os.path.isdir(entry.path)
        or entry.path.endswith((".c", ".h"))
    )
    # Shown in the same stage; their verdicts count later, where the
    # runner checks them again from the cache.
    display_sources = sorted(
        {
            path
            for pattern in entry.options.get("display_sources", ())
            for path in glob.glob(
                os.path.join(os.path.dirname(entry.path), pattern)
            )
        }
    )
    norm_passed = _norm_precheck(
        entry, test_map, skip_norm, key_is_source, display_sources
    )
    fns_passed = _function_precheck(
        entry, skip_fn, key_is_source, display_sources
    )
    return Prechecks(norm_passed, fns_passed, skip_norm or skip_fn)


def _norm_precheck(
    entry: Entry,
    test_map: TestMap,
    skip_norm: bool,
    key_is_source: bool,
    display_sources: list,
) -> bool:
    """Run norminette on an entry's sources unless skipped or not C."""
    rules = entry.options.get("norm_rules")
    norm_passed = True
    if not (
        skip_norm
        or not key_is_source
        or entry.options.get("runner_checks_norm")
    ):
        for source in entry.sources():
            norm_passed = (
                check_norminette(source, extra_rules=rules) and norm_passed
            )
    if (
        not skip_norm
        and not os.path.isdir(entry.path)
        and not entry.options.get("source_files")
    ):
        for header in turned_in_headers(entry.path, test_map):
            norm_passed = (
                check_norminette(header, extra_rules=rules) and norm_passed
            )
    if not skip_norm and key_is_source:
        for source in display_sources:
            check_norminette(source, extra_rules=rules)
    return norm_passed


def _function_precheck(entry: Entry, skip_fn: bool, key_is_source: bool,
                       display_sources: list) -> bool:
    """Check the functions an entry's sources call against its allowlist."""
    options = entry.options
    if (skip_fn or not key_is_source or options.get("runner_checks_symbols")
            or options.get("runner_checks_functions")):
        return True
    fns_passed = True
    for variant_index, flags in enumerate(entry.compile_variants()):
        for source in entry.sources():
            fns_passed = check_allowed_functions(
                source, entry.allowed_fns, extra_flags=flags,
                strict_symbols=options.get("strict_symbols"),
                announce=variant_index == 0,
            ) and fns_passed
    for source in display_sources:
        check_allowed_functions(source, entry.allowed_fns,
                                strict_symbols=options.get("strict_symbols"))
    return fns_passed
