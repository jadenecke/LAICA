"""Available memory, for the number of photos described at once while idle (feature 010)."""

from __future__ import annotations

from laica.platform import memory


def test_meminfo_gives_mem_available_in_bytes() -> None:
    text = "MemTotal:       16000000 kB\nMemFree:         1000000 kB\nMemAvailable:    6000000 kB\n"
    assert memory.parse_meminfo(text) == 6_000_000 * 1024
    assert memory.parse_meminfo("MemTotal: 1 kB\n") is None


def test_this_computer_reports_a_plausible_amount() -> None:
    free = memory.available_bytes()
    assert free is None or 0 < free < 1 << 50
