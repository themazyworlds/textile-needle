"""
needle.reflector - Needle Strand Reflection, Factory, and Metadata Extraction.
"""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Any, Protocol, cast, runtime_checkable

from needle.errors import SAFE_EXCEPTIONS
from needle.models import Cord, Strand
from needle.schema import python_type_to_schema

if TYPE_CHECKING:
    from needle.yarn import Yarn


@runtime_checkable
class StrandExtractorProtocol(Protocol):
    """Contract for extracting Strand definitions from a Yarn."""

    def extract_strands(self, yarn: Yarn) -> list[Strand]:
        """Extract all strand capabilities declared on or exposed by yarn."""
        ...


def reflect_strands(yarn: Any) -> list[Strand]:
    """Discover and return all strands declared on a Yarn."""
    if hasattr(yarn, "get_strands") and callable(yarn.get_strands):
        return cast(list[Strand], yarn.get_strands())

    discovered: list[Strand] = []
    cls = type(yarn)
    for attr_name in dir(cls):
        if attr_name.startswith("__"):
            continue
        try:
            method = getattr(yarn, attr_name, None)
        except SAFE_EXCEPTIONS:
            method = None
        if callable(method) and getattr(method, "_is_strand", False):
            s_name = getattr(method, "_strand_name", method.__name__)
            s_desc = getattr(method, "_strand_description", method.__doc__ or s_name)
            s_timeout = float(getattr(method, "_strand_timeout", 30.0))
            s_read = tuple(getattr(method, "_strand_read", ()))
            s_write = tuple(getattr(method, "_strand_write", ()))
            s_net = bool(getattr(method, "_strand_net", False))
            s_confirm = bool(getattr(method, "_strand_confirm", False))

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
                    capability=getattr(method, "_strand_capability", None),
                    read=s_read,
                    write=s_write,
                    net=s_net,
                    confirm=s_confirm,
                    parameters=params,
                    required=req,
                    timeout=s_timeout,
                    reason=getattr(method, "_strand_reason", None),
                    fallback=getattr(method, "_strand_fallback", None),
                )
            )
    return discovered


class DefaultStrandExtractor(StrandExtractorProtocol):
    """Default reflection strategy using @strand decorators and class introspection."""

    def extract_strands(self, yarn: Yarn) -> list[Strand]:
        return reflect_strands(yarn)


def reflect_cords(yarn: Any) -> list[Cord]:
    """Discover and return all @cord methods declared on a Yarn."""
    discovered: list[Cord] = []
    cls = type(yarn)
    for attr_name in dir(cls):
        if attr_name.startswith("__"):
            continue
        class_attr = getattr(cls, attr_name, None)
        if isinstance(class_attr, property):
            continue
        try:
            method = getattr(yarn, attr_name, None)
        except SAFE_EXCEPTIONS:
            method = None
        if callable(method) and getattr(method, "_is_cord", False):
            c_name = str(getattr(method, "_cord_name", method.__name__))
            c_desc = str(getattr(method, "_cord_description", method.__doc__ or c_name))
            c_schedule = float(getattr(method, "_cord_schedule", 30.0))
            raw_cd = getattr(method, "_cord_cooldown", None)
            c_cooldown = float(raw_cd) if raw_cd is not None else None
            c_read = tuple(getattr(method, "_cord_read", ()))
            c_write = tuple(getattr(method, "_cord_write", ()))
            c_net = bool(getattr(method, "_cord_net", False))
            c_timeout = float(getattr(method, "_cord_timeout", 10.0))
            discovered.append(
                Cord(
                    name=c_name,
                    description=c_desc,
                    schedule=c_schedule,
                    cooldown=c_cooldown,
                    handler=method,
                    read=c_read,
                    write=c_write,
                    net=c_net,
                    timeout=c_timeout,
                )
            )
    return discovered


__all__ = [
    "DefaultStrandExtractor",
    "StrandExtractorProtocol",
    "reflect_cords",
    "reflect_strands",
]
