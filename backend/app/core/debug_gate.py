"""PERF-A: гейт print-зондов. SSOT флага — core/config.py: settings.debug_prints."""

from __future__ import annotations


def debug_print(
    *args: object,
    sep: str | None = None,
    end: str | None = None,
    flush: bool = False,
) -> None:
    """Drop-in замена print(): принимает sep/end/flush и передаёт их как есть.
    Печатает только при debug_prints=True (default off)."""
    from app.core.config import settings

    if getattr(settings, "debug_prints", False):
        print(*args, sep=sep, end=end, flush=flush)
