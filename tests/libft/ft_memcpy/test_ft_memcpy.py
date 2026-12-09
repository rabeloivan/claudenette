from typing import Any

from ..harness_runner import run_harness_cases

FUNCTION = "ft_memcpy"

SRC = list(range(16))


def _dump(byte_values: Any) -> Any:
    """Return bytes as a lowercase hexadecimal string."""
    return "".join(f"{b:02x}" for b in byte_values)


def _after(dst_start: Any, src_start: Any, n: Any) -> Any:
    """Return the expected buffer and return value after a memcpy."""
    buf = [0xAA] * 16
    for i in range(n):
        buf[dst_start + i] = SRC[src_start + i]
    return _dump(buf) + "|R1"


def run_libft_ft_memcpy(student_file: str) -> bool:
    """Grade ft_memcpy through its harness cases."""
    cases = [
        (
            ["0"],
            None,
            _after(0, 0, 16),
            "copying 16 bytes, including the NUL at src[0]",
        ),
        (
            ["1"],
            None,
            _after(4, 8, 4),
            "copying a 4-byte slice into the middle of dst",
        ),
        (["2"], None, _dump([0xAA] * 16) + "|R1", "n of 0 copies nothing"),
        (
            ["3"],
            None,
            _dump([0xAA] * 16) + "|R1",
            "n of 0 with a NULL src returns dst",
        ),
        (
            ["4"],
            None,
            _dump([0xAA] * 16) + "|R1",
            "n of 0 with a NULL dst returns NULL",
        ),
    ]
    return run_harness_cases(student_file, FUNCTION, FUNCTION, cases)
