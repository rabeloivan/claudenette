"""Codexion inputs: invalid command lines and simulations with a known
outcome."""
from dataclasses import dataclass

from .model import Rules

GOOD = ['4', '800', '200', '100', '100', '3', '10', 'edf']

# "All arguments are mandatory. Reject invalid inputs such as negative numbers,
# non-integers, or a scheduler other than fifo or edf."
INVALID = [
    ('no arguments', []),
    ('seven arguments', GOOD[:7]),
    ('nine arguments', GOOD + ['1']),
    ('a negative number of coders', ['-4'] + GOOD[1:]),
    ('a negative time_to_burnout', GOOD[:1] + ['-800'] + GOOD[2:]),
    ('a negative dongle_cooldown', GOOD[:6] + ['-10', 'edf']),
    ('a non-integer time (12a)', GOOD[:2] + ['12a'] + GOOD[3:]),
    ('a decimal time (1.5)', GOOD[:3] + ['1.5'] + GOOD[4:]),
    ('an empty argument', GOOD[:4] + [''] + GOOD[5:]),
    ('a word as number_of_compiles_required', GOOD[:5] + ['three'] + GOOD[6:]),
    ('the scheduler FIFO (case matters)', GOOD[:7] + ['FIFO']),
    ('an unknown scheduler (rr)', GOOD[:7] + ['rr']),
    ('an empty scheduler', GOOD[:7] + ['']),
]


@dataclass(frozen=True)
class Simulation:
    """One simulation: its rules and what the run must show."""

    description: str
    rules: Rules
    # 'complete': no burnout; 'burnout': one coder burns out; 'either'
    outcome: str
    burners: frozenset = frozenset()  # coders that may burn out, when known
    timeout: float = 30


def _rules(coders: int, burnout: int, compile_ms: int, debug: int,
           refactor: int, required: int, cooldown: int,
           scheduler: str) -> Rules:
    """Return simulation rules from their command-line values."""
    return Rules(coders, burnout, compile_ms, debug, refactor, required,
                 cooldown, scheduler)


SIMULATIONS = [
    # The subject's liveness promise: edf with feasible parameters never burns
    # out.
    Simulation(
        'edf, 5 coders, feasible',
        _rules(5, 800, 200, 200, 200, 3, 0, 'edf'),
        'complete',
    ),
    Simulation(
        'edf, 4 coders, cooldown 20',
        _rules(4, 700, 200, 100, 100, 4, 20, 'edf'),
        'complete',
    ),
    Simulation(
        'edf, 3 coders (odd), cooldown 50',
        _rules(3, 1000, 200, 100, 100, 3, 50, 'edf'),
        'complete',
    ),
    Simulation(
        'edf, 2 coders sharing both dongles',
        _rules(2, 600, 100, 100, 100, 5, 20, 'edf'),
        'complete',
    ),
    Simulation(
        'edf, 7 coders',
        _rules(7, 1200, 200, 100, 100, 2, 10, 'edf'),
        'complete',
    ),
    Simulation(
        'edf, 40 coders',
        _rules(40, 1000, 100, 100, 100, 2, 0, 'edf'),
        'complete',
    ),
    # fifo has no liveness promise: its runs must follow every rule and end.
    Simulation(
        'fifo, 5 coders', _rules(5, 800, 200, 200, 200, 3, 0, 'fifo'), 'either'
    ),
    Simulation(
        'fifo, 4 coders, cooldown 20',
        _rules(4, 700, 200, 100, 100, 4, 20, 'fifo'),
        'either',
    ),
    Simulation(
        'fifo, 3 coders, cooldown 50',
        _rules(3, 1000, 200, 100, 100, 3, 50, 'fifo'),
        'either',
    ),
    # Runs that must end in a burnout.
    Simulation(
        'one coder: one dongle, burns out at 800 ms',
        _rules(1, 800, 200, 200, 200, 5, 0, 'fifo'),
        'burnout',
        frozenset({1}),
    ),
    Simulation(
        'compiling outlasts time_to_burnout (edf)',
        _rules(2, 150, 300, 50, 50, 3, 0, 'edf'),
        'burnout',
    ),
    Simulation(
        '4 coders cannot keep up (fifo)',
        _rules(4, 310, 200, 100, 100, 10, 0, 'fifo'),
        'burnout',
    ),
    Simulation(
        '4 coders cannot keep up (edf)',
        _rules(4, 310, 200, 100, 100, 10, 0, 'edf'),
        'burnout',
    ),
    Simulation(
        'long cooldown starves a coder (edf)',
        _rules(3, 400, 100, 50, 50, 5, 350, 'edf'),
        'burnout',
    ),
]

# A short complete run and a burnout, for the memory and data-race builds.
INSTRUMENTED = [
    Simulation(
        'edf, 4 coders, cooldown 20',
        _rules(4, 700, 200, 100, 100, 2, 20, 'edf'),
        'complete',
    ),
    Simulation(
        'fifo, 4 coders cannot keep up',
        _rules(4, 310, 200, 100, 100, 10, 0, 'fifo'),
        'burnout',
    ),
    Simulation(
        'one coder burns out',
        _rules(1, 400, 200, 200, 200, 5, 0, 'fifo'),
        'burnout',
    ),
]
