"""
Textile Core Hem - Sandbox Error Definitions.
"""

from __future__ import annotations


class SandboxError(RuntimeError):
    """Base exception for sandbox execution errors."""


class SandboxUnavailableError(SandboxError):
    """Raised when Linux Landlock LSM sandboxing is unavailable on the host kernel."""


__all__ = [
    "SandboxError",
    "SandboxUnavailableError",
]
