"""The end of a run: the Result, Bonus, Final score and Status block (rush00's
own five-variant block included). Each returns a Summary: what it showed, for
--format json."""
from typing import Any, NamedTuple, Optional

from rich.markup import escape
from rich.text import Text

from utils.ui import BANNER_WIDTH, console


class Summary(NamedTuple):
    """What a summary block showed: the Status word, the printed score (None
    when it printed none), its unit, and the bonus line's counts when there was
    one."""
    status: str
    score: Optional[int]
    unit: str
    bonus: Optional[dict[str, int]] = None


def _wrap_styled_entries(
    prefix: str, entries: list[tuple[str, str]], width: int
) -> list[str]:
    """Wrap comma-joined summary entries without splitting one across lines."""
    # entries: list of (plain, styled) pairs, e.g. ("ex00: OK",
    # "[sea_green2]ex00: OK[/sea_green2]") - a summary line's entries are
    # comma-joined, and some real status values (e.g. "FORBIDDEN FN",
    # "EXTRA FILES") contain their own internal space, so a generic
    # textwrap.wrap() over the joined text can split *inside* one entry
    # (confirmed empirically - "abaajdbjhfaf:" / "FORBIDDEN FN," landed on
    # two different lines). Wrapping is done here instead, entry-by-entry,
    # so a "name: status" pair can never be split across lines - and on the
    # *plain* text specifically, since rich markup tags would otherwise
    # count toward the measured width and wrap too early.
    if not entries:
        return [prefix.rstrip()]
    indent = " " * len(prefix)
    last = len(entries) - 1
    lines = []
    current_plain = prefix
    current_styled = prefix
    first_on_line = True
    for i, (plain, styled) in enumerate(entries):
        suffix = "," if i < last else ""
        plain_token = plain + suffix
        styled_token = styled + suffix
        add_plain = plain_token if first_on_line else f" {plain_token}"
        add_styled = styled_token if first_on_line else f" {styled_token}"
        if not first_on_line and len(current_plain) + len(add_plain) > width:
            lines.append(current_styled)
            current_plain = indent + plain_token
            current_styled = indent + styled_token
        else:
            current_plain += add_plain
            current_styled += add_styled
        first_on_line = False
    lines.append(current_styled)
    return lines


def print_rush00_summary(variant_results: Any, score: int) -> Summary:
    """Print rush00's per-variant result, final score and status."""
    # rush00's real grading is a per-team random draw across 5 variants
    # with a >100% bonus mechanic - the only project in the codebase with
    # either property - so it gets its own Result/Final score/Status
    # block (mirroring print_final_summary's layout) instead of folding
    # into the generic one-name-per-mapping-key summary, which can only
    # ever show a single hardcoded "rush00" label and a 0-100 score.
    console.print(Text("-" * BANNER_WIDTH, style="bright_black"))
    print()

    prefix = "Result:      "
    if variant_results:
        entries = []
        for variant, passed in variant_results:
            color = "sea_green2" if passed else "deep_pink2"
            status = "OK" if passed else "KO"
            plain = f"rush0{variant}: {status}"
            entries.append((plain, f"[{color}]{plain}[/{color}]"))
        for line in _wrap_styled_entries(prefix, entries, BANNER_WIDTH):
            console.print(line)
    else:
        console.print(f"{prefix}[deep_pink2]rush00: ABSENT[/deep_pink2]")

    color = "sea_green2" if score > 0 else "deep_pink2"
    console.print(f"Final score: [{color}]{score}%[/{color}]", highlight=False)

    status_str = "PASSED" if score > 0 else "FAILED"
    console.print(f"Status:      [{color}]{status_str}[/{color}]")
    return Summary(status_str, score, "%")


def _status_color(status: str) -> str:
    """Return the colour of a status."""
    if status == "OK":
        return "sea_green2"
    if status in ("SKIPPED", "UNKNOWN"):
        return "yellow"
    return "deep_pink2"


def print_final_summary(
    results: list[tuple[str, str]],
    bonus_names: Optional[set[str]] = None,
    compact: bool = False,
    score_unit: str = "/100",
    inconclusive_entries: frozenset[str] = frozenset(),
) -> Summary:
    """Print the Result/score/Status block; returns the Summary it showed.

    inconclusive_entries: the entries UNKNOWN only through an inconclusive
    check.

    score_unit: rush00 scores in percent (print_rush00_summary); its NORM ERR,
    FORBIDDEN FN or EXTRA FILES verdict comes through here and keeps that
    unit."""
    console.print(Text("-" * BANNER_WIDTH, style="bright_black"))

    # bonus_names: entries the subject evaluates separately from the mandatory
    # part. They are reported on their own line and can only add to a complete
    # mandatory score - a missing or broken bonus
    # must not reduce a complete mandatory submission, and because mapping
    # keys are scored in sorted order, an interleaved bonus failure would
    # otherwise break the streak partway through the mandatory functions.
    # Empty for every Piscine module, which keeps their output byte-identical.
    bonus_names = bonus_names or set()
    bonus_results = [(n, s) for n, s in results if n in bonus_names]
    results = [(n, s) for n, s in results if n not in bonus_names]

    entries = []
    total_exercises = len(results)
    passed_for_score = 0
    counting_score = True

    # SKIPPED means every check that ran passed, but --skip-norm/--skip-fn
    # meant one didn't run. That's not a failure, so it must not break the
    # score streak the way KO does - the functional result is still real and
    # worth showing. What it does poison is the verdict: we genuinely cannot
    # say whether the moulinette would pass this, so the status becomes
    # UNKNOWN rather than a PASSED we can't stand behind or a FAILED that
    # would wrongly imply the code is broken.
    any_skipped = False

    # An entry UNKNOWN only through an inconclusive check passed every graded
    # case: it scores like SKIPPED, and the status explains the doubt.
    def inconclusive(name: str, status: str) -> bool:
        """Whether an entry is UNKNOWN only through an inconclusive check."""
        return status == 'UNKNOWN' and name in inconclusive_entries
    any_inconclusive = any(
        inconclusive(n, s) for n, s in results + bonus_results
    )
    any_unknown = any(status == 'UNKNOWN' and not inconclusive(name, status)
                      for name, status in results)

    for name, status in results:
        color = _status_color(status)
        plain = f"{name}: {status}"
        entries.append((plain, f"[{color}]{escape(name)}: {status}[/{color}]"))

        if status == "SKIPPED":
            any_skipped = True

        if status in ("OK", "SKIPPED") or inconclusive(name, status):
            if counting_score:
                passed_for_score += 1
        else:
            counting_score = False

    print()
    if entries:
        for line in _wrap_styled_entries(
            "Result:      ", entries, BANNER_WIDTH
        ):
            console.print(line)

    if bonus_results:
        bonus_entries = []
        for name, status in bonus_results:
            color = _status_color(status)
            plain = f"{name}: {status}"
            bonus_entries.append(
                (plain, f"[{color}]{escape(name)}: {status}[/{color}]")
            )
            if status == "SKIPPED":
                any_skipped = True
        for line in _wrap_styled_entries(
            "Bonus:       ", bonus_entries, BANNER_WIDTH
        ):
            console.print(line)

    score = (
        int((passed_for_score / total_exercises) * 100)
        if total_exercises > 0
        else 0
    )
    # 42 awards up to 25 extra points, only on top of a complete mandatory
    # part.
    bonus_ok = sum(
        1
        for n, s in bonus_results
        if s in ("OK", "SKIPPED") or inconclusive(n, s)
    )
    bonus_total = len(bonus_results)
    bonus_points = 0
    if (
        bonus_total
        and results
        and score == 100
        and not any_skipped
        and not any_unknown
        and not any_inconclusive
    ):
        bonus_points = 25 * bonus_ok // bonus_total
    final_score = score + bonus_points

    # What the summary shows, for --format json: the printed score, else None.
    if not results or any_unknown:
        shown = None
    elif any_inconclusive or any_skipped:
        shown = score
    else:
        shown = final_score
    bonus = (
        {"passed": bonus_ok, "total": bonus_total, "awarded": bonus_points}
        if bonus_results
        else None
    )

    # A filter naming only bonus keys grades none
    # of the mandatory part: there is no score to give, and "0/100 FAILED"
    # would read as a verdict on work that was never run.
    if not results:
        status_str = "UNKNOWN"
        console.print(
            "Status:      [yellow]UNKNOWN (mandatory part not graded)[/yellow]"
        )
    elif any_unknown:
        status_str = "UNKNOWN"
        console.print(
            "Status:      [yellow]UNKNOWN (required tests"
            " unavailable)[/yellow]"
        )
    elif any_inconclusive:
        status_str = "UNKNOWN"
        console.print(
            f"Final score: [yellow]{score}{score_unit}[/yellow]",
            highlight=False,
        )
        console.print(
            "Status:      [yellow]UNKNOWN (inconclusive check)[/yellow]"
        )
    elif any_skipped:
        status_str = "UNKNOWN"
        console.print(
            f"Final score: [yellow]{score}{score_unit}[/yellow]",
            highlight=False,
        )
        console.print("Status:      [yellow]UNKNOWN (checks skipped)[/yellow]")
    else:
        color = "sea_green2" if score >= 50 else "deep_pink2"
        console.print(
            f"Final score: [{color}]{final_score}{score_unit}[/{color}]",
            highlight=False,
        )
        status_str = "PASSED" if score >= 50 else "FAILED"
        console.print(f"Status:      [{color}]{status_str}[/{color}]")

    if bonus_results:
        # 42 only awards the bonus when the mandatory part is complete, so the
        # verdict is reported against that rule rather than on its own. It is
        # printed whatever the status above - skipped checks used to return
        # before reaching it, so --skip-norm on libft showed no tally at all.
        if bonus_points:
            bonus_color = "sea_green2" if bonus_ok == bonus_total else "yellow"
            note = f" (awarded: +{bonus_points})"
        elif bonus_ok < bonus_total:
            bonus_color, note = "deep_pink2", ""
        elif not results:
            bonus_color, note = (
                "yellow",
                " (the mandatory part was not graded)",
            )
        elif score < 100:
            bonus_color, note = (
                "yellow",
                " (not awarded: mandatory part incomplete)",
            )
        elif any_skipped:
            bonus_color, note = (
                "yellow",
                " (awarded only if the skipped checks pass)",
            )
        elif any_inconclusive:
            bonus_color, note = (
                "yellow",
                " (not awarded while a check is inconclusive)",
            )
        else:
            bonus_color, note = "deep_pink2", " (not awarded)"
        console.print(
            "Bonus score:"
            f" [{bonus_color}]{bonus_ok}/{bonus_total}{note}[/{bonus_color}]",
            highlight=False,
        )

    return Summary(status_str, shown, score_unit, bonus)
