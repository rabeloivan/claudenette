"""The MBPP-format task every Agent Smith entry drives: the MCP run_tests tool
and the scripted agent both solve it."""

from typing import Any


TASK: dict[str, Any] = {
    'task_id': 9001,
    'task_definition': (
        'Write a function cn_add(a, b) that returns the sum of a and b.'
    ),
    'function_definition': 'def cn_add(a, b):',
    'test_imports': [],
    'test_list': ['assert cn_add(2, 3) == 5', 'assert cn_add(-1, 1) == 0'],
}
