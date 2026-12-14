"""
needle.yarn - Base class and lifecycle contract for Textile Yarns.
"""

from __future__ import annotations

import contextlib
import inspect
from functools import cached_property
from pathlib import Path
from typing import Any

from needle.errors import SAFE_EXCEPTIONS
from needle.models import Cord, Strand
from needle.reflector import reflect_cords
from needle.schema import python_type_to_schema
from needle.settings import SettingsObject, resolve_yarn_settings

DEFAULT_LAYER: int = 50


class Yarn:
    """Base class for all Textile capability plugins (Yarns)."""

    settings_schema: Any = None
    host_execution: bool = False

    def __init__(
        self,
        name: str | None = None,
        layer: int | None = None,
        **kwargs: Any,
    ) -> None:
        if name:
            self.name = name
        if layer is not None:
            self.layer = layer
        if "description" in kwargs:
            self.description = kwargs["description"]
        if "version" in kwargs:
            self.version = kwargs["version"]
        if "tailor" in kwargs:
            self.tailor = kwargs["tailor"]
        if "host_execution" in kwargs:
            self.host_execution = bool(kwargs["host_execution"])
        if "location" in kwargs and kwargs["location"] is not None:
            self.location = Path(kwargs["location"]).resolve()
        elif not getattr(self, "location", None):
            with contextlib.suppress(TypeError, OSError):
                fp = inspect.getfile(self.__class__)
                if fp and Path(fp).exists():
                    self.location = Path(fp).resolve()
                else:
                    self.location = None
        else:
            self.location = getattr(self, "location", None)

        self._user_settings: dict[str, Any] = {}
        self._settings: Any = None

    @property
    def name(self) -> str:
        return getattr(self, "_name", None) or self.__class__.__name__.lower().removesuffix("yarn")

    @name.setter
    def name(self, val: str) -> None:
        self._name = val

    @property
    def layer(self) -> int:
        return getattr(self, "_layer", DEFAULT_LAYER)

    @layer.setter
    def layer(self, val: int) -> None:
        self._layer = val

    @property
    def description(self) -> str:
        if hasattr(self, "_description"):
            return self._description
        doc = (self.__doc__ or "").strip()
        return doc.splitlines()[0].strip() if doc else ""

    @description.setter
    def description(self, val: str) -> None:
        self._description = val

    @property
    def version(self) -> str:
        return getattr(self, "_version", "1.0.0")

    @version.setter
    def version(self, val: str) -> None:
        self._version = val

    @property
    def tailor(self) -> str:
        return getattr(self, "_tailor", "textile")

    @tailor.setter
    def tailor(self, val: str) -> None:
        self._tailor = val

    def get_location(self) -> Path | None:
        """Resolve file path location of this Yarn."""
        return self.location

    def set_user_settings(self, settings: dict[str, Any]) -> None:
        """Inject user configuration overrides for this yarn."""
        self._user_settings = settings.copy()
        self._settings = None

    @property
    def settings(self) -> Any:
        """Returns validated settings based on pyproject.toml defaults and user overrides."""
        if self._settings is not None:
            return self._settings

        self._settings = resolve_yarn_settings(
            user_config=getattr(self, "_user_settings", {}),
            default_config=getattr(self, "_default_settings", {}),
            schema=self.settings_schema,
            package_anchor=self.__class__.__module__,
        )
        return self._settings

    def get_dependencies(self) -> list[str]:
        """Return system dependencies declared for this yarn."""
        return list(getattr(self, "dependencies", []))

    def is_available(self) -> bool:
        """Check whether runtime dependencies and environment are met."""
        return True

    def on_load(self) -> None:
        """Lifecycle hook invoked when this Yarn is loaded into the active runtime."""

    def on_unload(self) -> None:
        """Lifecycle hook invoked when this Yarn is unloaded."""

    @cached_property
    def strands(self) -> list[Strand]:
        """Automatically discovers all @strand decorated methods on the class once."""
        return self.get_strands()

    def get_strands(self) -> list[Strand]:
        """Discover all strands exposed by this Yarn (from decorators or explicit declarations)."""
        discovered: list[Strand] = []
        for m_name in dir(self.__class__):
            if m_name.startswith("__"):
                continue
            class_attr = getattr(self.__class__, m_name, None)
            if isinstance(class_attr, (property, cached_property)):
                continue
            method = getattr(self, m_name, None)
            if not callable(method) or not getattr(method, "_is_strand", False):
                continue
            s_name = getattr(method, "_strand_name", method.__name__)
            s_desc = getattr(method, "_strand_description", method.__doc__ or s_name)
            s_cap = getattr(method, "_strand_capability", None)
            s_timeout = float(getattr(method, "_strand_timeout", 30.0))
            s_read = tuple(getattr(method, "_strand_read", ()))
            s_write = tuple(getattr(method, "_strand_write", ()))
            s_net = bool(getattr(method, "_strand_net", False))
            s_confirm = bool(getattr(method, "_strand_confirm", False))
            s_reason = getattr(method, "_strand_reason", None)
            s_fallback = getattr(method, "_strand_fallback", None)

            try:
                type_hints = inspect.get_annotations(method, eval_str=True)
            except (NameError, *SAFE_EXCEPTIONS):
                type_hints = {}

            sig = inspect.signature(method)
            params: dict[str, Any] = {}
            req: list[str] = []

            for p_name, p in sig.parameters.items():
                if p_name in {"self", "cls"} or p.kind in (
                    inspect.Parameter.VAR_POSITIONAL,
                    inspect.Parameter.VAR_KEYWORD,
                ):
                    continue
                annotation = type_hints.get(p_name, p.annotation)
                prop: dict[str, Any] = python_type_to_schema(annotation)
                if p.default is not inspect.Parameter.empty:
                    prop["default"] = p.default
                else:
                    req.append(p_name)
                params[p_name] = prop

            discovered.append(
                Strand(
                    name=s_name,
                    description=s_desc,
                    handler=method,
                    capability=s_cap,
                    read=s_read,
                    write=s_write,
                    net=s_net,
                    confirm=s_confirm,
                    parameters=params,
                    required=req,
                    timeout=s_timeout,
                    reason=s_reason,
                    fallback=s_fallback,
                )
            )
        return discovered

    @cached_property
    def cords(self) -> list[Cord]:
        """Automatically discovers all @cord decorated methods on the class once."""
        return self.get_cords()

    def get_cords(self) -> list[Cord]:
        """Discover all scheduled cords exposed by this Yarn."""
        return reflect_cords(self)

    def export_manifest(self) -> dict[str, Any]:
        """Export standardized yarn schema manifest and its capability strands and cords."""
        return {
            "name": self.name,
            "class_name": self.__class__.__name__,
            "description": self.description,
            "layer": self.layer,
            "tailor": self.tailor,
            "version": self.version,
            "strands": [
                {
                    "name": s.name,
                    "description": s.description,
                    "read": list(s.read),
                    "write": list(s.write),
                    "net": s.net,
                    "confirm": s.confirm,
                    "parameters": s.parameters,
                    "required": s.required,
                    "timeout": s.timeout,
                    "capability": s.capability,
                    "reason": s.reason,
                    "fallback": s.fallback,
                }
                for s in self.strands
            ],
            "cords": [
                {
                    "name": c.name,
                    "description": c.description,
                    "schedule": c.schedule,
                    "cooldown": c.cooldown,
                    "read": list(c.read),
                    "write": list(c.write),
                    "net": c.net,
                    "timeout": c.timeout,
                }
                for c in self.cords
            ],
        }


__all__ = ["SettingsObject", "Yarn"]
