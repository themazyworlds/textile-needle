"""
needle.loader - Dynamic yarn module discovery, loading, and result serialization.
"""

from __future__ import annotations

import importlib.util
import inspect
import logging
import sys
from pathlib import Path
from typing import Any

import orjson

from needle.yarn import Yarn

logger = logging.getLogger(__name__)

__all__ = [
    "find_yarn_file",
    "format_result",
    "load_yarn_instance",
]


def find_yarn_file(hint_path: str | None = None) -> Path:
    """Locate canonical yarn Python entrypoint file (<yarn_dir>/<yarn_dir_name>.py)."""
    target = Path(hint_path).resolve() if hint_path else Path.cwd()
    entry = target if target.is_file() else (target / f"{target.name}.py")
    if not entry.is_file():
        raise FileNotFoundError(f"Canonical yarn entrypoint not found: {entry}")
    logger.debug("needle.loader.located", extra={"location": str(entry)})
    return entry


def load_yarn_instance(file_path: Path) -> Yarn:
    """Import target module and instantiate the Yarn class."""
    mod_name = f"yarn_{file_path.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    if not spec or not spec.loader:
        raise ImportError(f"Cannot load module spec from: {file_path}")

    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)

    yarn_cls: type[Yarn] | None = None
    for attr_name in dir(mod):
        val = getattr(mod, attr_name, None)
        if inspect.isclass(val) and issubclass(val, Yarn) and val is not Yarn:
            yarn_cls = val
            break

    if yarn_cls is None:
        raise TypeError(f"No subclass of Yarn found in {file_path}")

    instance = yarn_cls()
    instance.location = file_path
    logger.debug("needle.loader.loaded", extra={"yarn": instance.name, "location": str(file_path)})
    return instance


def format_result(res: Any) -> str:
    """Format strand execution result into standard string."""
    if res is None:
        return "Success"
    if isinstance(res, (dict, list)):
        return orjson.dumps(res).decode("utf-8")
    return str(res)
