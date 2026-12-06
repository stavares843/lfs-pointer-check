from __future__ import annotations

import pytest

from lfs_pointer_check.check import format_size


@pytest.mark.parametrize(
    ("size", "text"),
    [
        (1023, "1023 B"),
        (1024, "1.0 KiB"),
        (1024**2 - 52, "1023.9 KiB"),
        (1024**2 - 1, "1.0 MiB"),
        (1024**3 - 1, "1.0 GiB"),
        (5 * 1024**4, "5120.0 GiB"),
    ],
)
def test_the_unit_is_chosen_after_rounding(size: int, text: str) -> None:
    assert format_size(size) == text
