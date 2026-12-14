"""
needle.models - Lightweight data models for Strands and Yarns.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Strand:
    """Represents a single callable tool/strand exposed by a Yarn."""

    name: str
    description: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    required: list[str] = field(default_factory=list)
    handler: Callable[..., Any] | None = None
    capability: str | None = None
    args_schema: Any = None
    read: tuple[str, ...] = ()
    write: tuple[str, ...] = ()
    net: bool = False
    confirm: bool = False
    timeout: float = 30.0
    reason: str | None = None
    fallback: Any = None

    def __post_init__(self) -> None:
        if self.args_schema is not None and not self.parameters and hasattr(self.args_schema, "model_json_schema"):
            schema = self.args_schema.model_json_schema()
            self.parameters = dict(schema.get("properties", {}))
            self.required = list(schema.get("required", []))


@dataclass(slots=True)
class Cord:
    """Represents a periodic scheduled check exposed by a Yarn."""

    name: str
    description: str = ""
    schedule: float = 30.0
    cooldown: float | None = None
    handler: Callable[..., Any] | None = None
    read: tuple[str, ...] = ()
    write: tuple[str, ...] = ()
    net: bool = False
    timeout: float = 10.0


__all__ = [
    "Cord",
    "Strand",
]
