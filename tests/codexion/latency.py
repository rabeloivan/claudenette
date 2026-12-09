"""Telling a late program from a late machine.

A timing miss (a duration or a burnout outside its tolerance) can come from the
program or from a busy machine, whose load comes and goes. After a first miss,
every repeat runs probe.c alongside the simulation: one thread per coder
sleeping the same durations the way a common correct solution does (short
usleep steps, a stop flag read under a shared mutex). When the probe was itself
late by more than a millisecond during that run, the run's miss is the
machine's and is not held against the program. The first run has no probe, so
its miss only starts the repeats: two misses beside an on-time probe fail. A
simulation whose every repeat was excused ends inconclusive, never passed.
"""
from dataclasses import dataclass, field
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable, List, Optional, Tuple

from .model import Rules


TRIES = 3       # a first miss, then 2 more beside an on-time probe, fail
MOST_TRIES = 6  # runs at most, when the machine itself was late on some
# The probe is 0 ms late on an idle machine (macOS and Linux, measured
# 2026-12-09): beyond this it saw the machine late, and the run's miss is not
# the program's.
PROBE_ON_TIME = 1


class Latency:
    """The probe, built on first use in a scratch directory."""

    def __init__(self, source: Path, directory: Path) -> None:
        """Prepare the latency probe built from source in directory."""
        self.source, self.directory = source, directory
        self.binary: Optional[Path] = None
        self.broken = False

    def _build(self) -> Optional[Path]:
        """Build the latency probe once; return it, or None when it fails."""
        if self.binary is None and not self.broken:
            binary = self.directory / 'latency-probe'
            built = subprocess.run(
                [
                    shutil.which('cc') or 'cc',
                    '-O2',
                    '-pthread',
                    str(self.source),
                    '-o',
                    str(binary),
                ],
                capture_output=True,
                timeout=60,
            )
            self.binary, self.broken = (
                (binary, False) if built.returncode == 0 else (None, True)
            )
        return self.binary

    def alongside(
        self, run: Callable[[], Any], rules: Rules
    ) -> Tuple[Any, Optional[int]]:
        """(run(), the probe's worst lateness in ms during it, or None without
        a probe)."""
        binary = self._build()
        if binary is None:
            return run(), None
        probe = subprocess.Popen(
            [
                str(binary),
                str(rules.coders),
                str(rules.compile),
                str(rules.debug),
                str(rules.refactor),
                '0',
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            result = run()
        finally:
            probe.kill()
            output = probe.communicate(timeout=10)[0]
        samples = [
            line.split()
            for line in output.decode('ascii', 'replace').splitlines()
        ]
        late = [int(fields[1]) for fields in samples
                if len(fields) == 2 and fields[1].lstrip('-').isdigit()]
        return result, (max(late) if late else None)


@dataclass
class Settled:
    """The outcome of a simulation after its repeats: 'ok', 'ko' or 'noisy'."""
    verdict: str
    problems: List[str] = field(default_factory=list)
    output: str = ''
    attempts: int = 0
    misses: int = 0         # runs with a timing miss, the machine's included
    machine_late: int = 0   # the probe's worst lateness on an excused run


def settle(run: Callable[[], Tuple[List[str], List[str], str]],
           latency: Latency, rules: Rules) -> Settled:
    """Runs a simulation until its verdict holds. run() gives (rule problems,
    timing problems, output) for one run. The first run goes alone; after a
    timing miss each repeat runs alongside the probe, and its miss counts only
    when the probe was on time (or could not be built). The first run's miss
    never counts: nothing showed whether the machine was on time."""
    settled, failures, excused = Settled('noisy'), 0, 0
    late: Optional[int] = None
    while settled.attempts < min(TRIES + excused, MOST_TRIES):
        probed = settled.misses > 0
        if probed:
            (rules_broken, timings, settled.output), late = latency.alongside(
                run, rules
            )
        else:
            rules_broken, timings, settled.output = run()
        settled.attempts += 1
        if rules_broken:
            settled.verdict, settled.problems = 'ko', rules_broken
            return settled
        if not timings:
            settled.verdict = 'ok'
            return settled
        settled.misses += 1
        settled.problems = timings
        if not probed:
            continue
        if late is not None and late > PROBE_ON_TIME:
            excused += 1
            settled.machine_late = max(settled.machine_late, late)
            continue
        failures += 1
        if failures >= 2:
            settled.verdict = 'ko'
            return settled
    return settled
