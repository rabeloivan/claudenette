import glob
import os
import shutil
import tempfile
from typing import Any

from utils.functions import check_allowed_functions
from utils.norminette import check_norminette
from utils.runner import run_test_case
from utils.ui import (
    display_str,
    print_command_execution,
    print_test_fail,
    print_test_pass,
)
from utils.result_lines import print_exercise_result

from ...make_utils import check_makefile_rules, run_make, scratch_exercise
from ..numbers import (
    default_dictionary,
    dictionary_to_file_content,
    expected_line,
    placeholder_dictionary,
)

# "Error\n"/"Dict Error\n" are fixed sentinels a check's own description
# already names ("reports Error"/"reports Dict Error") - showing the
# literal string back would just repeat the description, not add data.
_BOILERPLATE_VALUES = ("Error\n", "Dict Error\n")

BINARY = "rush-02"
ALLOWED_FNS = ["write", "malloc", "free", "open", "read", "close"]

# Numbers spanning every scale the default dictionary covers, plus the
# subject's own worked examples (42, 0, 100000). 4294967295/4294967296
# straddle UINT_MAX (4294967295) specifically, since the subject requires
# "numbers beyond the range of unsigned int" - a plain unsigned int
# accumulator would silently wrap exactly at that boundary.
NUMBER_CASES = [
    0, 1, 9, 13, 19, 20, 42, 99, 100, 300, 142, 999,
    1000, 2500, 100000, 999999,
    1000000, 4294967295, 4294967296,
    5000000000, 123456789012, 1000000000000,
]

# Each must produce exactly "Error\n" - no partial output, no other text.
ERROR_CASES = [
    ("negative number", "-5"),
    ("decimal (subject's own example)", "10.4"),
    ("non-numeric", "abc"),
    ("empty string", ""),
]


def _write_dict(path: str, dictionary: dict[int, str]) -> None:
    """Write a dictionary file."""
    with open(path, "w") as f:
        f.write(dictionary_to_file_content(dictionary))


def run_rush02_ex00(student_file: str) -> bool:
    """Grade ex00: the rush-02 program its Makefile builds."""
    # Build in a copy of the exercise, as Libft and ft_printf do.
    with scratch_exercise(student_file) as copied:
        return _run_rush02_ex00(copied)


def _run_rush02_ex00(student_file: str) -> bool:
    """Grade ex00 from the student's directory: build, numbers,
    dictionaries.
    """
    # student_file is "ex00/Makefile" - "Files to turn in: Makefile and all
    # the necessary files" gives no fixed name for the .c/.h sources, only
    # the Makefile and the resulting binary name (rush-02) are pinned down
    # by the subject - the same shape as C11's do-op, inlined directly here
    # since (like do-op) this is the only own-Makefile exercise in this
    # project, not a whole day repeating the pattern.
    student_dir = os.path.dirname(student_file)

    c_files = sorted(glob.glob(os.path.join(student_dir, "*.c")))
    # Every source through norminette, then every source through nm, so each
    # command is shown once with all its files (as bsq and C10 do), and no
    # failing file hides the ones after it.
    norm_ok = all([check_norminette(path) for path in c_files])
    fns_ok = all(
        [check_allowed_functions(path, ALLOWED_FNS) for path in c_files]
    )
    checks_ok = bool(c_files) and norm_ok and fns_ok

    print_command_execution("make fclean && make")
    run_make(student_dir, "fclean")
    build_result = run_make(student_dir)

    binary_path = os.path.abspath(os.path.join(student_dir, BINARY))
    if not os.path.exists(binary_path):
        stderr = build_result.stderr
        print_test_fail(
            1,
            f"`make` did not produce {BINARY} (stderr: {display_str(stderr)})",
        )
        print_exercise_result("ex00/Makefile", 0, 1)
        return False

    print_command_execution(f"{binary_path} <dict> <number>")

    passed_count = 0
    total_count = 0

    def check(condition: bool, description: str, expected: Any = None,
              actual: Any = None) -> None:
        """Count and print one case."""
        nonlocal passed_count, total_count
        total_count += 1
        if condition:
            if expected is not None and expected not in _BOILERPLATE_VALUES:
                print_test_pass(
                    total_count,
                    f"{description} {display_str(expected)} as expected",
                )
            else:
                print_test_pass(total_count, f"{description} as expected")
            passed_count += 1
        else:
            print_test_fail(
                total_count,
                f"{description} not as expected",
                expected=expected,
                actual=actual,
            )

    fixture_dir = tempfile.mkdtemp(prefix="claudenette_rush02_")
    try:
        base_dict = default_dictionary()
        default_dict_path = os.path.join(fixture_dir, "default.dict")
        _write_dict(default_dict_path, base_dict)

        override_dict = dict(base_dict)
        override_dict[20] = "hey everybody !"
        override_dict_path = os.path.join(fixture_dir, "override.dict")
        _write_dict(override_dict_path, override_dict)

        missing_million_dict = dict(base_dict)
        del missing_million_dict[1000000]
        missing_million_path = os.path.join(
            fixture_dir, "missing_million.dict"
        )
        _write_dict(missing_million_path, missing_million_dict)

        malformed_path = os.path.join(fixture_dir, "malformed.dict")
        with open(malformed_path, "w") as f:
            f.write("0 : zero\nNOTANUMBER : oops\n1 : one\n")

        # Same entries as the default dictionary, but reordered and with
        # blank lines interspersed - both explicitly allowed by the
        # subject ("entries can be stored in any order", "there can be
        # empty lines"), so a parser that assumes a fixed layout must
        # still get this right.
        shuffled_items = list(base_dict.items())
        shuffled_items = shuffled_items[1::2] + shuffled_items[0::2]
        shuffled_lines = []
        for i, (k, v) in enumerate(shuffled_items):
            shuffled_lines.append(f"{k} : {v}")
            if i % 4 == 0:
                shuffled_lines.append("")
        shuffled_path = os.path.join(fixture_dir, "shuffled.dict")
        with open(shuffled_path, "w") as f:
            f.write("\n".join(shuffled_lines) + "\n")

        # Deliberately over-padded whitespace around one value, mirroring
        # the subject's own worked example exactly ("20   :      hey
        # everybody ! " in the dict -> "hey everybody !" in the output,
        # both the internal double-space before "hey" and the single
        # trailing space after "!" trimmed) - "You will trim the spaces
        # before and after the values" is a stated requirement, not just
        # a side effect of this test's other, cleanly-formatted fixtures.
        whitespace_dict_path = os.path.join(fixture_dir, "whitespace.dict")
        with open(whitespace_dict_path, "w") as f:
            f.write("20   :      hey everybody ! \n")

        # --- functional: 2-argument form (own dictionary, own numbers) ---
        # The real reference dictionary students are handed isn't available
        # here, so exact-output assertions are only possible against a
        # dictionary this test fully controls - the subject explicitly
        # supports this invocation ("if there are two arguments, the
        # first argument is the new reference dictionary"). The 1-argument
        # form is covered further down, from a numbers.dict written here.
        for n in NUMBER_CASES:
            expected = expected_line(n, base_dict)
            actual, err, code = run_test_case(
                binary_path, args=[default_dict_path, str(n)]
            )
            check(
                actual == expected,
                f"rush-02 <dict> {n}: output",
                expected=expected,
                actual=actual,
            )

        for label, num_str in ERROR_CASES:
            # Always the full 2-argument form, even for the empty-string
            # case - num_str="" is falsy in Python, and a conditional here
            # to "fall back" to a 1-argument call for it would silently
            # test argv=[dict_path] instead (the dict path itself parsed
            # as if it were the number, an unrelated invalid string that
            # happens to also produce "Error"), not the actual empty-string
            # case this is supposed to cover.
            actual, err, code = run_test_case(
                binary_path, args=[default_dict_path, num_str]
            )
            check(
                actual == "Error\n",
                f"rush-02 with {label}: reports Error",
                expected="Error\n",
                actual=actual,
            )

        actual, err, code = run_test_case(binary_path, args=[])
        check(
            actual == "Error\n",
            "rush-02 with no arguments: reports Error",
            expected="Error\n",
            actual=actual,
        )

        # --- dictionary override (subject's own "20 -> hey everybody !") ---
        actual, err, code = run_test_case(
            binary_path, args=[override_dict_path, "20"]
        )
        check(
            actual == "hey everybody !\n",
            "rush-02 <dict with 20 overridden> 20: uses the dictionary's"
            " value",
            expected="hey everybody !\n",
            actual=actual,
        )

        # --- dictionary whitespace trimming (subject's exact worked example)
        # ---
        actual, err, code = run_test_case(
            binary_path, args=[whitespace_dict_path, "20"]
        )
        check(
            actual == "hey everybody !\n",
            "rush-02 <dict value padded with extra spaces> 20: value trimmed",
            expected="hey everybody !\n",
            actual=actual,
        )

        # --- Dict Error: malformed dictionary line ---
        actual, err, code = run_test_case(
            binary_path, args=[malformed_path, "1"]
        )
        check(
            actual == "Dict Error\n",
            "rush-02 <malformed dict> 1: reports Dict Error",
            expected="Dict Error\n",
            actual=actual,
        )

        # --- Dict Error: dictionary can't perform this specific conversion ---
        # Exact-match against "Dict Error\n" (not a substring/prefix check)
        # also catches a real bug found while building this test's own
        # reference: printing words incrementally as each group is
        # composed, only discovering the missing "million" key partway
        # through, left "two" already on stdout ahead of "Dict Error".
        actual, err, code = run_test_case(
            binary_path, args=[missing_million_path, "2500000"]
        )
        check(
            actual == "Dict Error\n",
            "rush-02 <dict missing 'million'> 2500000 (needs it): reports Dict"
            " Error",
            expected="Dict Error\n",
            actual=actual,
        )
        # The same missing-key dictionary must still work for a number
        # that never needs that particular key - confirms the check is
        # "can this specific conversion be done", not "is the dictionary
        # smaller than the reference one".
        expected = expected_line(42, missing_million_dict)
        actual, err, code = run_test_case(
            binary_path, args=[missing_million_path, "42"]
        )
        check(
            actual == expected,
            "rush-02 <dict missing 'million'> 42 (does not need it): still"
            " converts",
            expected=expected,
            actual=actual,
        )

        # --- dictionary parsing robustness: order and blank lines ---
        expected = expected_line(142, base_dict)
        actual, err, code = run_test_case(
            binary_path, args=[shuffled_path, "142"]
        )
        check(
            actual == expected,
            "rush-02 <reordered dict with blank lines> 142: still converts",
            expected=expected,
            actual=actual,
        )

        # --- 1-argument form ---
        # "Your program must parse the dictionary given as a resource to the
        # project" - numbers.dict, which the subject's own example edits and
        # then reads back through the 1-argument form:
        #     $> grep "20" numbers.dict | cat -e
        #     20    :     hey everybody ! $
        #     $> ./rush-02 20 | cat -e
        #     hey everybody !$
        # so the program opens numbers.dict in the directory it runs from.
        # Run from a directory holding a copy edited the same way, the
        # edited value shows the program read that file - not one bundled
        # under another name, nor a dictionary compiled in. It used to be
        # checked only for not crashing, and the known-good fixture, which
        # opened default.dict, printed "Error" for `./rush-02 42`.
        run_dir = os.path.join(fixture_dir, "run")
        os.mkdir(run_dir)
        _write_dict(os.path.join(run_dir, "numbers.dict"), override_dict)
        for n in (20, 42):
            expected = expected_line(n, override_dict)
            actual, err, code = run_test_case(
                binary_path, args=[str(n)], cwd=run_dir, timeout=5
            )
            check(
                actual == expected,
                f"rush-02 {n} (1-argument form, reading ./numbers.dict)",
                expected=expected,
                actual=actual,
            )

    finally:
        shutil.rmtree(fixture_dir, ignore_errors=True)

    # "You must submit a Makefile, which will compile your project using the
    # rules $NAME, clean and fclean." Everything above only ran `make fclean`
    # (ignoring its result) and `make`, so a Makefile missing any of the three
    # passed. Last, because it ends on fclean.
    for rule_ok, rule_desc, rule_exp, rule_act in check_makefile_rules(
        student_dir, BINARY, build_rule=BINARY
    ):
        check(rule_ok, rule_desc, expected=rule_exp, actual=rule_act)

    print_exercise_result("ex00/Makefile", passed_count, total_count)

    run_make(student_dir, "fclean")
    if os.path.exists(binary_path):
        os.remove(binary_path)
    for name in os.listdir(student_dir):
        if name.endswith(".o"):
            os.remove(os.path.join(student_dir, name))

    return passed_count == total_count and checks_ok


def run_rush02_bonus(student_file: str) -> bool:
    """Bonus entry, graded only after a complete mandatory part (+25)."""
    with scratch_exercise(student_file) as copied:
        return _run_rush02_bonus(copied)


def _run_rush02_bonus(student_file: str) -> bool:
    """Grade the bonus."""
    student_dir = os.path.dirname(student_file)
    run_make(student_dir, "fclean")
    run_make(student_dir)
    binary_path = os.path.join(student_dir, BINARY)
    if not os.path.exists(binary_path):
        print_test_fail(1, f"`make` did not produce {BINARY}")
        print_exercise_result("ex00/Makefile [bonus]", 0, 1)
        return False
    print_command_execution(f"{binary_path} <dict> <number or ->")
    fixture_dir = tempfile.mkdtemp(prefix="claudenette_rush02_bonus_")
    try:
        base_dict = default_dictionary()
        default_dict_path = os.path.join(fixture_dir, "default.dict")
        _write_dict(default_dict_path, base_dict)
        # A separate entry: "if a bonus works but the mandatory one fails the
        # tests, you will receive a score of 0", so main.py runs it only after
        # a complete mandatory part, and a failed bonus never costs that part.
        #
        # Only 2 of the 3 stated bonuses are testable. "Using '-', ',',
        # 'and' to be closer to the correct written syntax" has neither an
        # invocation convention (no argument/flag distinguishes "give me
        # the refined format" from the mandatory plain one - and the
        # mandatory format must still be reachable, since a program that
        # always emits refined syntax would fail the mandatory tests
        # outright) nor an exact punctuation convention (English usage
        # genuinely disagrees on hyphen/comma/"and" placement, e.g.
        # American vs. British "one hundred (and) one"), and the subject
        # gives no worked example for it. Same class of genuine spec gap
        # as shell01's add_chelou.sh or shell00's diff - flagged here
        # rather than guessed at, not tested.
        bonus_passed = 0
        bonus_total = 0
        bj = 0

        def bonus_check(condition: bool, description: str,
                        expected: Any = None, actual: Any = None) -> None:
            """Count and print one bonus case."""
            nonlocal bonus_passed, bonus_total, bj
            bonus_total += 1
            bj += 1
            if condition:
                if (
                    expected is not None
                    and expected not in _BOILERPLATE_VALUES
                ):
                    print_test_pass(
                        bj,
                        f"[BONUS] {description} {display_str(expected)} as"
                        " expected",
                    )
                else:
                    print_test_pass(bj, f"[BONUS] {description} as expected")
                bonus_passed += 1
            else:
                print_test_fail(
                    bj,
                    f"[BONUS] {description} not as expected",
                    expected=expected,
                    actual=actual,
                )

        # Bonus: "doing the same exercise in a different language, using
        # another dictionary which will contain the translated entries."
        # Already well-supported by the mandatory design as long as it's
        # genuinely dictionary-driven - this exercises every building
        # block via a full placeholder vocabulary (see numbers.py for why
        # it's a placeholder, not a real language), not just the single
        # overridden key the mandatory-section override test already
        # covers, so a program with some hardcoded-English fallback logic
        # beyond that one key would still be caught.
        placeholder_dict = placeholder_dictionary()
        placeholder_path = os.path.join(fixture_dir, "placeholder.dict")
        _write_dict(placeholder_path, placeholder_dict)
        for n in (0, 42, 142, 100000):
            expected = expected_line(n, placeholder_dict)
            actual, err, code = run_test_case(
                binary_path, args=[placeholder_path, str(n)]
            )
            bonus_check(
                actual == expected,
                f"rush-02 <placeholder-language dict> {n}: translated output",
                expected=expected,
                actual=actual,
            )

        # Bonus: "Using read to read numbers from the standard input (one
        # per line) when the command line argument for the number is '-'."
        # Precisely specified, with a worked example - unlike the syntax
        # bonus above, this is fully testable. Each line is checked
        # independently (an invalid line prints its own "Error" without
        # aborting the remaining lines), matching how the mandatory
        # single-shot invocation already handles one number at a time -
        # "one per line" is the natural extension of that, not a new
        # all-or-nothing contract the subject never actually states.
        stdin_cases = [42, 0, 100000]
        stdin_input = "".join(f"{n}\n" for n in stdin_cases)
        stdin_expected = "".join(
            expected_line(n, base_dict) for n in stdin_cases
        )
        actual, err, code = run_test_case(
            binary_path, args=[default_dict_path, "-"], input_data=stdin_input
        )
        bonus_check(
            actual == stdin_expected,
            "rush-02 <dict> - (stdin, all valid lines): converts each in"
            " order",
            expected=stdin_expected,
            actual=actual,
        )

        mixed_input = "42\n10.4\n7\n"
        mixed_expected = "forty two\nError\nseven\n"
        actual, err, code = run_test_case(
            binary_path, args=[default_dict_path, "-"], input_data=mixed_input
        )
        bonus_check(
            actual == mixed_expected,
            "rush-02 <dict> - (stdin, one invalid line among valid ones): "
            "reports Error for just that line",
            expected=mixed_expected,
            actual=actual,
        )

        print_exercise_result(
            "ex00/Makefile [bonus: translation, stdin]",
            bonus_passed,
            bonus_total,
        )
        return bonus_total > 0 and bonus_passed == bonus_total
    finally:
        shutil.rmtree(fixture_dir, ignore_errors=True)
        run_make(student_dir, "fclean")
