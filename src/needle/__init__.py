"""
needle - The Sharp, Minimal Developer SDK for Textile Yarns and Agents.
"""

from __future__ import annotations

import logging

from needle import roots
from needle.decorators import cord, parse_duration_seconds, strand
from needle.errors import (
    NeedleError,
    StrandCollisionError,
    StrandError,
    StrandNotFoundError,
    StrandOperationalError,
    YarnNotFoundError,
)
from needle.guardrails import AccessBoundaryError, ScopedPath, SessionProcessGuard
from needle.hem import Sandbox, SandboxError, SandboxUnavailableError, is_landlock_supported
from needle.models import Cord, Strand
from needle.reflector import (
    DefaultStrandExtractor,
    StrandExtractorProtocol,
    reflect_cords,
    reflect_strands,
)
from needle.roots import (
    EnvRoot,
    HwmonRoot,
    PathRoot,
    ThermalRoot,
    dev,
    devices,
    env,
    etc,
    hwmon,
    proc,
    run,
    socket,
    sys,
    thermal,
    tmp,
    var,
)
from needle.schema import python_type_to_schema
from needle.settings import (
    SettingsObject,
    load_package_settings,
    resolve_yarn_settings,
)
from needle.yarn import DEFAULT_LAYER, Yarn

__version__ = "0.3.0"

logging.getLogger("needle").addHandler(logging.NullHandler())

__all__ = [
    "DEFAULT_LAYER",
    "AccessBoundaryError",
    "Cord",
    "DefaultStrandExtractor",
    "EnvRoot",
    "HwmonRoot",
    "NeedleError",
    "PathRoot",
    "Sandbox",
    "SandboxError",
    "SandboxUnavailableError",
    "ScopedPath",
    "SessionProcessGuard",
    "SettingsObject",
    "Strand",
    "StrandCollisionError",
    "StrandError",
    "StrandExtractorProtocol",
    "StrandNotFoundError",
    "StrandOperationalError",
    "ThermalRoot",
    "Yarn",
    "YarnNotFoundError",
    "cord",
    "dev",
    "devices",
    "env",
    "etc",
    "hwmon",
    "is_landlock_supported",
    "load_package_settings",
    "parse_duration_seconds",
    "proc",
    "python_type_to_schema",
    "reflect_cords",
    "reflect_strands",
    "resolve_yarn_settings",
    "roots",
    "run",
    "socket",
    "strand",
    "sys",
    "thermal",
    "tmp",
    "var",
]
