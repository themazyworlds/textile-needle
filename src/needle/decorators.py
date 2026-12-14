"""
needle.decorators - Declarative @strand decorator for capability-based execution.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any


def strand(
    fn: Callable[..., Any] | None = None,
    *,
    read: Sequence[Any] | None = None,
    write: Sequence[Any] | None = None,
    net: bool = False,
    confirm: bool = False,
    timeout: float = 30.0,
    name: str | None = None,
    description: str | None = None,
    capability: str | None = None,
    reason: str | None = None,
    fallback: Any = None,
) -> Any:
    """Mark method as a callable Strand with explicit path capabilities.

    Usage:
        @strand
        def hello_world(self) -> str: ...

        @strand(read=[devices.system.cpu, hwmon, proc.stat])
        def get_freqs(self) -> list[dict]: ...

        @strand(read=[socket.hypr], write=[socket.hypr], confirm=True)
        def switch_workspace(self, id: int) -> None: ...
    """

    def decorator(func: Any) -> Any:
        fn_name = getattr(func, "__name__", "")
        fn_doc = getattr(func, "__doc__", "")

        func._is_strand = True
        func._strand_name = name or fn_name
        func._strand_description = description or (fn_doc.strip().splitlines()[0] if fn_doc else "")
        func._strand_read = tuple(str(x) for x in (read or ()))
        func._strand_write = tuple(str(x) for x in (write or ()))
        func._strand_net = net
        func._strand_confirm = confirm
        func._strand_timeout = timeout
        func._strand_capability = capability
        func._strand_reason = reason
        func._strand_fallback = fallback
        return func

    return decorator(fn) if fn is not None else decorator


MIN_CORD_SCHEDULE_SECONDS: float = 1.0
_DURATION_MULTIPLIERS: dict[str, float] = {
    "s": 1.0,
    "m": 60.0,
    "h": 3600.0,
    "d": 86400.0,
}


def parse_duration_seconds(value: str | float | int) -> float:
    """Parse a duration string ('30s', '5m', '1h') or numeric seconds into float seconds."""
    if isinstance(value, bool):
        raise ValueError(f"Invalid duration: {value!r}")
    if isinstance(value, (int, float)):
        seconds = float(value)
    elif isinstance(value, str):
        raw = value.strip().lower()
        if not raw:
            raise ValueError("Duration string cannot be empty")
        unit = raw[-1]
        seconds = float(raw[:-1].strip()) * _DURATION_MULTIPLIERS[unit] if unit in _DURATION_MULTIPLIERS else float(raw)
    else:
        raise TypeError(f"Duration must be str, int, or float, got {type(value).__name__}")

    if seconds <= 0.0:
        raise ValueError(f"Duration must be positive, got {value!r}")
    return seconds


def cord(
    fn: Callable[..., Any] | None = None,
    *,
    schedule: str | float | int = "30s",
    cooldown: str | float | int | None = None,
    read: Sequence[Any] | None = None,
    write: Sequence[Any] | None = None,
    net: bool = False,
    timeout: float = 10.0,
    name: str | None = None,
    description: str | None = None,
) -> Any:
    """Mark method as a scheduled Cord for periodic background checks and stream emission."""
    schedule_seconds = parse_duration_seconds(schedule)
    if schedule_seconds < MIN_CORD_SCHEDULE_SECONDS:
        raise ValueError(
            f"Cord schedule must be at least {MIN_CORD_SCHEDULE_SECONDS}s, got {schedule!r}"
        )
    cooldown_seconds = parse_duration_seconds(cooldown) if cooldown is not None else None

    def decorator(func: Any) -> Any:
        fn_name = getattr(func, "__name__", "")
        fn_doc = getattr(func, "__doc__", "")

        func._is_cord = True
        func._cord_name = name or fn_name
        func._cord_description = description or (fn_doc.strip().splitlines()[0] if fn_doc else "")
        func._cord_schedule = schedule_seconds
        func._cord_cooldown = cooldown_seconds
        func._cord_read = tuple(str(x) for x in (read or ()))
        func._cord_write = tuple(str(x) for x in (write or ()))
        func._cord_net = net
        func._cord_timeout = timeout
        return func

    return decorator(fn) if fn is not None else decorator


__all__ = ["MIN_CORD_SCHEDULE_SECONDS", "cord", "parse_duration_seconds", "strand"]
