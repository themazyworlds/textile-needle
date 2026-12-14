"""
needle.schema - Python type annotation to JSON schema translation.
"""

from __future__ import annotations

import inspect
import types
from collections.abc import Iterable, Mapping, MutableMapping, MutableSequence, Sequence
from collections.abc import Set as AbstractSet
from typing import Any, Literal, Union, get_args, get_origin


def python_type_to_schema(annotation: Any) -> dict[str, Any]:
    """Convert a Python type annotation to a JSON schema dictionary."""
    if annotation in (Any, None, type(None), inspect.Parameter.empty):
        return {"type": "string"}

    if isinstance(annotation, str):
        type_str_map = {
            "str": {"type": "string"},
            "int": {"type": "integer"},
            "float": {"type": "number"},
            "bool": {"type": "boolean"},
            "list": {"type": "array", "items": {"type": "string"}},
            "dict": {"type": "object"},
            "set": {"type": "array", "items": {"type": "string"}},
            "tuple": {"type": "array", "items": {"type": "string"}},
        }
        return type_str_map.get(annotation.strip().lower(), {"type": "string"})

    origin = get_origin(annotation)
    args = get_args(annotation)

    if origin is Union or origin is types.UnionType:
        non_none = [a for a in args if a not in (type(None), None)]
        if non_none:
            return python_type_to_schema(non_none[0])
        return {"type": "string"}

    if origin is Literal:
        elements = list(args)
        elem_type = "string"
        if elements and all(isinstance(x, bool) for x in elements):
            elem_type = "boolean"
        elif elements and all(isinstance(x, int) for x in elements):
            elem_type = "integer"
        elif elements and all(isinstance(x, (int, float)) for x in elements):
            elem_type = "number"
        return {"type": elem_type, "enum": elements}

    if origin in {list, tuple, set, Sequence, Iterable, MutableSequence, AbstractSet} or (
        isinstance(origin, type)
        and issubclass(origin, (list, tuple, set, Sequence))
        and origin is not str
        and origin is not bytes
    ):
        item_schema = python_type_to_schema(args[0]) if args else {"type": "string"}
        return {"type": "array", "items": item_schema}

    if origin in {dict, Mapping, MutableMapping} or (isinstance(origin, type) and issubclass(origin, (dict, Mapping))):
        return {"type": "object"}

    type_map: dict[type, dict[str, Any]] = {
        str: {"type": "string"},
        int: {"type": "integer"},
        float: {"type": "number"},
        bool: {"type": "boolean"},
        dict: {"type": "object"},
        list: {"type": "array", "items": {"type": "string"}},
        set: {"type": "array", "items": {"type": "string"}},
        tuple: {"type": "array", "items": {"type": "string"}},
    }
    if annotation in type_map:
        return type_map[annotation].copy()

    if isinstance(annotation, type):
        if issubclass(annotation, (list, tuple, set)) and annotation is not str and annotation is not bytes:
            return {"type": "array", "items": {"type": "string"}}
        if issubclass(annotation, (dict, Mapping)):
            return {"type": "object"}
        if issubclass(annotation, bool):
            return {"type": "boolean"}
        if issubclass(annotation, int):
            return {"type": "integer"}
        if issubclass(annotation, float):
            return {"type": "number"}
        if issubclass(annotation, str):
            return {"type": "string"}

    return {"type": "string"}


__all__ = ["python_type_to_schema"]
