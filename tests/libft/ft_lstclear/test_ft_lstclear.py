from typing import Any

from ..harness_runner import run_harness_cases

FUNCTION = "ft_lstclear"


def run_libft_ft_lstclear(student_file: str) -> bool:
    """Grade ft_lstclear through its harness cases."""
    cases: list[tuple[Any, ...]] = [
        ([], None, "3|0|HEADNULL",
         "del runs on all three contents, nothing is leaked, "
         "and the head pointer is set to NULL"),
    ]
    return run_harness_cases(
        student_file, FUNCTION, FUNCTION, cases, with_free_tracker=True
    )
