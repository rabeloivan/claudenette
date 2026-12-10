"""Replay a codexion log against the subject's rules.

The log is the only window into the threads, so every rule here is one the log
can prove. Problems come in two kinds: 'rule' (an ordering or format the
program can never produce when correct) and 'timing' (a duration or a burnout
outside its tolerance, which scheduling noise can cause; the runner repeats
those).
"""
from dataclasses import dataclass, field
import re
from typing import Optional

LINE = re.compile(r'^(\d+) (\d+) (has taken a dongle|is compiling|is debugging'
                  r'|is refactoring|burned out)$')
# Grader margins in milliseconds. The subject allows 10 ms for the burnout log.
BURNOUT_LATE = 10
MARGIN = 5
EARLY = 1  # timestamps are truncated to the millisecond on both sides
OVERLAP = 10  # a neighbour's release logged this late is scheduling noise


@dataclass(frozen=True)
class Rules:
    """The rules of a simulation, as passed on the command line."""

    coders: int
    burnout: int
    compile: int
    debug: int
    refactor: int
    required: int
    cooldown: int
    scheduler: str

    def argv(self) -> list[str]:
        """Return the rules as command-line arguments."""
        return [
            str(v)
            for v in (
                self.coders,
                self.burnout,
                self.compile,
                self.debug,
                self.refactor,
                self.required,
                self.cooldown,
            )
        ] + [self.scheduler]


@dataclass
class Coder:
    """The state of one coder during a replay."""

    state: str = 'idle'
    taken: int = 0
    compile_at: int = 0
    debug_at: int = -1
    refactor_at: int = -1
    last_start: int = 0
    compiles: int = 0  # finished (logged "is debugging")
    started: int = 0


@dataclass
class Replay:
    """The outcome of replaying a log: problems and any burnout."""

    # (kind, message)
    problems: list[tuple[str, str]] = field(default_factory=list)
    burned: Optional[tuple[int, int]] = None  # (coder, timestamp)
    compiles: dict[int, int] = field(default_factory=dict)
    lines: int = 0
    # when every coder reached the required compiles
    done_at: Optional[int] = None

    def fail(self, kind: str, message: str) -> None:
        """Record a problem of the given kind."""
        self.problems.append((kind, message))

    @property
    def rule_problems(self) -> list[str]:
        """Return the rule problems."""
        return [m for k, m in self.problems if k == 'rule']

    @property
    def timing_problems(self) -> list[str]:
        """Return the timing problems."""
        return [m for k, m in self.problems if k == 'timing']


def shortfall(missing: int) -> str:
    """A time logged too early by at most OVERLAP ms can be a late log of an
    earlier event (a release or a compile start logged after it happened):
    timing, retried. A bigger shortfall cannot come from logging delay: a
    rule."""
    return 'timing' if missing <= OVERLAP else 'rule'


def neighbours(coder: int, total: int) -> set[int]:
    """Return the coders sitting next to a coder."""
    if total == 1:
        return set()
    return {(coder - 2) % total + 1, coder % total + 1} - {coder}


def replay(output: str, rules: Rules) -> Replay:
    """Replay a simulation log against its rules."""
    result = Replay()
    coders = {i: Coder() for i in range(1, rules.coders + 1)}
    compiling: set[int] = set()
    # (coder, neighbour, timestamp): compiled before the neighbour logged its
    # release
    pending: list[tuple[int, int, int]] = []
    last = 0
    deadline_checked = 0
    for number, raw in enumerate(output.splitlines(), 1):
        result.lines = number
        match = LINE.match(raw)
        if not match:
            result.fail(
                'rule', f'line {number} is not a state message: {raw[:80]!r}'
            )
            return result
        stamp, who, action = int(match[1]), int(match[2]), match[3]
        if who not in coders:
            result.fail(
                'rule',
                f'line {number}: coder {who} does not exist'
                f' (1..{rules.coders})',
            )
            return result
        if stamp < last:
            result.fail(
                'rule',
                f'line {number}: timestamp {stamp} goes back from {last}',
            )
        last = max(last, stamp)
        if result.burned:
            result.fail(
                'rule', f'line {number}: {raw!r} logged after "burned out"'
            )
            return result
        # A coder past its deadline (plus the subject's 10 ms) must already be
        # burned out.
        if action != 'burned out' and stamp > deadline_checked:
            deadline_checked = stamp
            for other, state in coders.items():
                due = state.last_start + rules.burnout
                if stamp > due + BURNOUT_LATE + MARGIN:
                    result.fail(
                        'timing',
                        f'coder {other} had to burn out at {due} ms '
                        f'(last compile at {state.last_start}); the log '
                        f'goes on to {stamp} ms without "burned out"',
                    )
                    return result
        coder = coders[who]
        if action == 'has taken a dongle':
            if coder.state in ('compiling', 'debugging'):
                result.fail(
                    'rule',
                    f'line {number}: coder {who} takes a dongle while'
                    f' {coder.state}',
                )
            limit = 1 if rules.coders == 1 else 2
            if coder.taken >= limit:
                result.fail(
                    'rule',
                    f'line {number}: coder {who} takes dongle number '
                    f'{coder.taken + 1}; only {limit} '
                    f'{"exists" if limit == 1 else "can be held"}',
                )
            if (
                coder.state == 'refactoring'
                and stamp < coder.refactor_at + rules.refactor - EARLY
            ):
                result.fail(
                    shortfall(coder.refactor_at + rules.refactor - stamp),
                    f'line {number}: coder {who} stops refactoring after '
                    f'{stamp - coder.refactor_at} ms; time_to_refactor is '
                    f'{rules.refactor}',
                )
            coder.taken += 1
            coder.state = 'waiting'
        elif action == 'is compiling':
            if rules.coders == 1:
                result.fail(
                    'rule',
                    f'line {number}: a single coder has one dongle and can'
                    ' never compile',
                )
            elif coder.taken != 2:
                result.fail(
                    'rule',
                    f'line {number}: coder {who} compiles holding'
                    f' {coder.taken} logged dongles; compiling needs two "has'
                    ' taken a dongle"',
                )
            released = max(
                [
                    coders[n].debug_at
                    for n in neighbours(who, rules.coders) | {who}
                    if coders[n].debug_at >= 0
                ],
                default=None,
            )
            if (
                released is not None
                and rules.cooldown
                and stamp < released + rules.cooldown - EARLY
            ):
                result.fail(
                    shortfall(released + rules.cooldown - stamp),
                    f'line {number}: coder {who} compiles at {stamp} ms,'
                    f' {stamp - released} ms after a shared dongle was'
                    f' released at {released}; dongle_cooldown is'
                    f' {rules.cooldown}',
                )
            for other in neighbours(who, rules.coders) & compiling:
                pending.append((who, other, stamp))
            if (
                stamp
                > coder.last_start + rules.burnout + BURNOUT_LATE + MARGIN
            ):
                result.fail(
                    'timing',
                    f'line {number}: coder {who} compiles at {stamp} ms, past '
                    f'its burnout at {coder.last_start + rules.burnout}',
                )
            coder.state, coder.taken, coder.compile_at = 'compiling', 0, stamp
            coder.last_start = stamp
            coder.started += 1
            compiling.add(who)
        elif action == 'is debugging':
            if coder.state != 'compiling':
                result.fail(
                    'rule',
                    f'line {number}: coder {who} debugs without compiling'
                    ' first',
                )
            else:
                spent = stamp - coder.compile_at
                if spent < rules.compile - EARLY:
                    result.fail(
                        shortfall(rules.compile - spent),
                        f'line {number}: coder {who} compiles for {spent} ms; '
                        f'time_to_compile is {rules.compile}',
                    )
                elif spent > rules.compile + MARGIN:
                    result.fail(
                        'timing',
                        f'line {number}: coder {who} compiles for {spent} ms; '
                        f'time_to_compile is {rules.compile}',
                    )
                coder.compiles += 1
            compiling.discard(who)
            for item in [p for p in pending if p[1] == who]:
                pending.remove(item)
                if stamp > item[2] + EARLY:
                    # A correct coder releases, then logs "is debugging": on a
                    # loaded machine the log can trail the release by a few
                    # milliseconds.
                    kind = 'timing' if stamp - item[2] <= OVERLAP else 'rule'
                    result.fail(
                        kind,
                        f'coders {item[0]} and {who} are neighbours and'
                        f' compile at the same time ({item[2]} ms to {stamp}'
                        ' ms): they share a dongle',
                    )
            coder.state, coder.debug_at = 'debugging', stamp
            if result.done_at is None and all(
                c.compiles >= rules.required for c in coders.values()
            ):
                result.done_at = stamp
        elif action == 'is refactoring':
            if coder.state != 'debugging':
                result.fail(
                    'rule',
                    f'line {number}: coder {who} refactors without debugging'
                    ' first',
                )
            else:
                spent = stamp - coder.debug_at
                if spent < rules.debug - EARLY:
                    result.fail(
                        shortfall(rules.debug - spent),
                        f'line {number}: coder {who} debugs for {spent} ms; '
                        f'time_to_debug is {rules.debug}',
                    )
                elif spent > rules.debug + MARGIN:
                    result.fail(
                        'timing',
                        f'line {number}: coder {who} debugs for {spent} ms; '
                        f'time_to_debug is {rules.debug}',
                    )
            coder.state, coder.refactor_at = 'refactoring', stamp
        else:
            result.burned = (who, stamp)
            due = coder.last_start + rules.burnout
            if stamp < due - EARLY:
                result.fail(
                    shortfall(due - stamp),
                    f'line {number}: coder {who} burns out at {stamp} ms,'
                    f' before its deadline {due} (last compile at'
                    f' {coder.last_start})',
                )
            elif stamp > due + BURNOUT_LATE + MARGIN:
                result.fail(
                    'timing',
                    f'line {number}: "burned out" at {stamp} ms, {stamp - due}'
                    f' ms after the burnout at {due}; the subject allows'
                    ' 10 ms',
                )
        if (
            result.done_at is not None
            and not result.burned
            and stamp > result.done_at + BURNOUT_LATE + MARGIN
        ):
            # Seeing that every coder is done is the monitor's job, late on a
            # busy machine; a program that never stops runs into the timeout
            # instead.
            result.fail(
                'timing',
                f'line {number}: the log goes on at {stamp} ms, after every'
                f' coder compiled {rules.required} times at'
                f' {result.done_at} ms',
            )
            return result
    for who, other, stamp in pending:
        # The stop can swallow the neighbour's "is debugging" right after its
        # release.
        kind = 'timing' if last - stamp <= OVERLAP else 'rule'
        result.fail(
            kind,
            f'coders {who} and {other} are neighbours and compile at the same '
            f'time from {stamp} ms: they share a dongle',
        )
    # Each coder compiles at least N times: a compile counts once it started,
    # so a program that stops at the Nth start is complete too.
    result.compiles = {who: state.started for who, state in coders.items()}
    return result
