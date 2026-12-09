"""Prompt sets with expected calls, and broken input files.

SUBJECT is the subject's own example (data/input). The other sets are
Claudenette's: "your solution will be tested with different prompts and
function sets", so they use other names, an integer, booleans, several
parameters, an empty string, special characters and a large number (subject
V.6).
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from .validator import Expected, substitutes


def _fn(
    fn_name: str, description: str, returns: str, **parameters: str
) -> Dict[str, Any]:
    """Return a function definition in the subject's format."""
    return {
        'name': fn_name,
        'description': description,
        'parameters': {
            key: {'type': kind} for key, kind in parameters.items()
        },
        'returns': {'type': returns},
    }


@dataclass(frozen=True)
class PromptSet:
    """A set of prompts, the functions they may call and the expected calls."""

    label: str
    functions: List[Dict[str, Any]]
    cases: List[Tuple[str, Expected]]

    @property
    def prompts(self) -> List[str]:
        """Return the prompts of the set."""
        return [prompt for prompt, _ in self.cases]

    def input_json(self) -> List[Dict[str, str]]:
        """Return the prompts as the input file lists them."""
        return [{'prompt': prompt} for prompt in self.prompts]


SUBJECT_FUNCTIONS = [
    _fn(
        'fn_add_numbers',
        'Add two numbers together and return their sum.',
        'number',
        a='number',
        b='number',
    ),
    _fn(
        'fn_greet',
        'Generate a greeting message for a person by name.',
        'string',
        name='string',
    ),
    _fn(
        'fn_reverse_string',
        'Reverse a string and return the reversed result.',
        'string',
        s='string',
    ),
    _fn(
        'fn_get_square_root',
        'Calculate the square root of a number.',
        'number',
        a='number',
    ),
    _fn(
        'fn_substitute_string_with_regex',
        'Replace all occurrences matching a regex pattern in a string.',
        'string',
        source_string='string',
        regex='string',
        replacement='string',
    ),
]
SUBJECT = PromptSet(
    'the subject\'s example inputs',
    SUBJECT_FUNCTIONS,
    [
        (
            'What is the sum of 2 and 3?',
            Expected('fn_add_numbers', {'a': 2, 'b': 3}),
        ),
        (
            'What is the sum of 265 and 345?',
            Expected('fn_add_numbers', {'a': 265, 'b': 345}),
        ),
        ('Greet shrek', Expected('fn_greet', {'name': 'shrek'})),
        ('Greet john', Expected('fn_greet', {'name': 'john'})),
        (
            "Reverse the string 'hello'",
            Expected('fn_reverse_string', {'s': 'hello'}),
        ),
        (
            "Reverse the string 'world'",
            Expected('fn_reverse_string', {'s': 'world'}),
        ),
        (
            'What is the square root of 16?',
            Expected('fn_get_square_root', {'a': 16}),
        ),
        (
            'Calculate the square root of 144',
            Expected('fn_get_square_root', {'a': 144}),
        ),
        (
            (
                'Replace all numbers in "Hello 34 I\'m 233 years old" with'
                ' NUMBERS'
            ),
            Expected(
                'fn_substitute_string_with_regex',
                substitutes(
                    "Hello 34 I'm 233 years old",
                    "Hello NUMBERS I'm NUMBERS years old",
                ),
            ),
        ),
        (
            "Replace all vowels in 'Programming is fun' with asterisks",
            Expected(
                'fn_substitute_string_with_regex',
                substitutes('Programming is fun', 'Pr*gr*mm*ng *s f*n'),
            ),
        ),
        (
            (
                "Substitute the word 'cat' with 'dog' in 'The cat sat on the"
                " mat with another cat'"
            ),
            Expected(
                'fn_substitute_string_with_regex',
                substitutes(
                    'The cat sat on the mat with another cat',
                    'The dog sat on the mat with another dog',
                ),
            ),
        ),
    ],
)

OWN_FUNCTIONS = [
    _fn(
        'fn_multiply',
        'Multiply two numbers and return the product.',
        'number',
        x='number',
        y='number',
    ),
    _fn(
        'fn_is_prime',
        'Tell whether a whole number is prime.',
        'boolean',
        n='integer',
    ),
    _fn(
        'fn_set_alarm',
        'Set an alarm at a time of day, repeating every day or not.',
        'string',
        hour='integer',
        minute='integer',
        repeat='boolean',
    ),
    _fn(
        'fn_send_message',
        'Send a text message to a contact.',
        'boolean',
        recipient='string',
        text='string',
    ),
    _fn(
        'fn_count_characters',
        'Count the characters of a text.',
        'integer',
        text='string',
    ),
    _fn(
        'fn_convert_temperature',
        'Convert a temperature from one unit to another.',
        'number',
        value='number',
        from_unit='string',
        to_unit='string',
    ),
]
OWN = PromptSet(
    'Claudenette\'s own functions',
    OWN_FUNCTIONS,
    [
        ('Multiply 7 by 6', Expected('fn_multiply', {'x': 7, 'y': 6})),
        (
            'What is 123456789 times 3?',
            Expected('fn_multiply', {'x': 123456789, 'y': 3}),
        ),
        ('Multiply -2.5 by 4', Expected('fn_multiply', {'x': -2.5, 'y': 4})),
        ('Is 97 a prime number?', Expected('fn_is_prime', {'n': 97})),
        ('Check whether 1000 is prime', Expected('fn_is_prime', {'n': 1000})),
        (
            'Set an alarm for 7:30 that repeats every day',
            Expected(
                'fn_set_alarm', {'hour': 7, 'minute': 30, 'repeat': True}
            ),
        ),
        (
            'Set a one-time alarm at 18:05, do not repeat it',
            Expected(
                'fn_set_alarm', {'hour': 18, 'minute': 5, 'repeat': False}
            ),
        ),
        (
            "Send the message 'See you at 5!' to Alice",
            Expected(
                'fn_send_message',
                {'recipient': 'Alice', 'text': 'See you at 5!'},
            ),
        ),
        (
            'Send "Ça va? 100% sûr :)" to Bob',
            Expected(
                'fn_send_message',
                {'recipient': 'Bob', 'text': 'Ça va? 100% sûr :)'},
            ),
        ),
        (
            "How many characters are in the text 'abracadabra'?",
            Expected('fn_count_characters', {'text': 'abracadabra'}),
        ),
        (
            "Count the characters of the empty string ''",
            Expected('fn_count_characters', {'text': ''}),
        ),
        (
            'Convert 25 degrees celsius to fahrenheit',
            Expected(
                'fn_convert_temperature',
                {'value': 25, 'from_unit': 'celsius', 'to_unit': 'fahrenheit'},
            ),
        ),
    ],
)
SETS = [SUBJECT, OWN]
ACCURACY = 0.9  # "90%+ correct function selection and argument extraction"
TIME_LIMIT = 300  # "Process all test prompts in under 5 minutes"

# Broken inputs: (description, which file is broken, its content or None if
# missing)
BROKEN = [
    ('a missing input file', 'input', None),
    (
        'an input file with invalid JSON',
        'input',
        '[{"prompt": "Greet john"},]',
    ),
    ('an input file that is not a list', 'input', '{"prompt": "Greet john"}'),
    (
        'a prompt object without "prompt"',
        'input',
        '[{"question": "Greet john"}]',
    ),
    ('a missing functions file', 'functions', None),
    (
        'a functions file with invalid JSON',
        'functions',
        '[{"name": "fn_greet",',
    ),
]
