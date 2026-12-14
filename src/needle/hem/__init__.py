"""
Needle Hem - Native Linux Landlock LSM Sandboxing Package.
"""

from __future__ import annotations

from needle.hem.errors import (
    SandboxError,
    SandboxUnavailableError,
)
from needle.hem.sandbox import (
    PathGrant,
    Sandbox,
    create_base_ruleset,
    get_default_system_read_paths,
    is_landlock_supported,
)

__all__ = [
    "PathGrant",
    "Sandbox",
    "SandboxError",
    "SandboxUnavailableError",
    "create_base_ruleset",
    "get_default_system_read_paths",
    "is_landlock_supported",
]
