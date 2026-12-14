"""
Textile Core Hem - Native Linux Landlock LSM Sandboxer.
Provides hardware-level, in-kernel filesystem and network confinement without Bubblewrap.
"""

from __future__ import annotations

import contextlib
import ctypes
import functools
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

import landlockpy._syscall as _ll_syscall
from landlockpy import AccessFS, AccessNet, Ruleset, abi_version, fs_for_abi

# Fast direct libc binding without running ctypes.util.find_library ('/sbin/ldconfig')
if _ll_syscall._libc is None and sys.platform == "linux":
    with contextlib.suppress(OSError):
        _libc = ctypes.CDLL("libc.so.6", use_errno=True)
        _libc.syscall.restype = ctypes.c_long
        _libc.prctl.restype = ctypes.c_int
        _ll_syscall._libc = _libc

from needle.hem.errors import SandboxUnavailableError

logger = logging.getLogger(__name__)

# Standard filesystem rights masks
DIR_READ_RIGHTS = AccessFS.READ_FILE | AccessFS.READ_DIR | AccessFS.EXECUTE
FILE_READ_RIGHTS = AccessFS.READ_FILE | AccessFS.EXECUTE
FILE_RW_RIGHTS = AccessFS.READ_FILE | AccessFS.EXECUTE | AccessFS.WRITE_FILE | AccessFS.TRUNCATE


def _get_read_write_rights(abi: int) -> AccessFS:
    """Resolve full read/write/modify rights supported by kernel ABI."""
    supported = fs_for_abi(abi)
    # Exclude IOCTL_DEV and RESOLVE_UNIX from standard workspace files unless supported
    return AccessFS(supported)


def _resolve_rights(path: Path, writable: bool, abi: int) -> AccessFS:
    """Resolve correct Landlock access mask depending on whether path is file/socket or directory."""
    if not path.is_dir():
        return FILE_RW_RIGHTS if writable else FILE_READ_RIGHTS
    return _get_read_write_rights(abi) if writable else DIR_READ_RIGHTS


@functools.cache
def get_landlock_abi() -> int:
    """Return cached Landlock ABI version of the running kernel."""
    try:
        return abi_version()
    except OSError, RuntimeError:
        return 0


def is_landlock_supported() -> bool:
    """Return True if the Linux kernel has active Landlock LSM support."""
    return get_landlock_abi() >= 1


@dataclass(frozen=True, slots=True)
class PathGrant:
    """Specification of an allowed path within the Landlock sandbox."""

    path: Path
    writable: bool = False

    def __init__(self, path: Path | str, writable: bool = False) -> None:
        resolved = Path(path).resolve()
        object.__setattr__(self, "path", resolved)
        object.__setattr__(self, "writable", writable)


@functools.cache
def get_default_system_read_paths() -> tuple[Path, ...]:
    """Resolve essential read-only system and runtime directories needed by Python."""
    candidates = [
        Path("/usr"),
        Path("/lib"),
        Path("/lib64"),
        Path("/etc"),
        Path("/proc"),
        Path(sys.prefix),
        Path(sys.base_prefix),
    ]
    # Include virtualenv site-packages if separate
    candidates.extend(
        Path(p).resolve() for p in sys.path if p and Path(p).is_dir()
    )

    # Filter to existing directories and deduplicate
    seen: set[Path] = set()
    result: list[Path] = []
    for c in candidates:
        if c.exists() and c not in seen:
            seen.add(c)
            result.append(c)
    return tuple(result)


@functools.cache
def _get_precomputed_system_read_rules() -> tuple[tuple[str, AccessFS], ...]:
    """Pre-resolve string paths and access rights once to avoid stat syscall overhead per sandbox."""
    return tuple((str(p), DIR_READ_RIGHTS if p.is_dir() else FILE_READ_RIGHTS) for p in get_default_system_read_paths())


# Pre-warm ABI and system read paths at import time so workers inherit them
if sys.platform == "linux":
    with contextlib.suppress(OSError, RuntimeError):
        get_landlock_abi()
        get_default_system_read_paths()
        _get_precomputed_system_read_rules()


def create_base_ruleset(allow_network: bool = False) -> Ruleset:
    """Pre-build and populate base Landlock ruleset with system paths."""
    handled_net = AccessNet.NONE if allow_network else None
    ruleset = Ruleset(handled_net=handled_net)
    for path_str, rights in _get_precomputed_system_read_rules():
        ruleset.allow_path(path_str, rights)

    # Standard safe device nodes essential for subprocess standard library functionality
    for dev_path, dev_rights in (
        (Path("/dev/null"), FILE_RW_RIGHTS),
        (Path("/dev/zero"), FILE_READ_RIGHTS),
        (Path("/dev/urandom"), FILE_READ_RIGHTS),
    ):
        if dev_path.exists():
            ruleset.allow_path(str(dev_path), dev_rights)

    return ruleset


class Sandbox:
    """Native Linux Landlock Sandbox configurator and enforcer."""

    @classmethod
    def is_available(cls) -> bool:
        """Return True if the Linux kernel has active Landlock LSM support."""
        return is_landlock_supported()

    def __init__(
        self,
        workspace: Path | str | None = None,
        *,
        writable: bool = False,
        allow_network: bool = False,
        profile: str = "strict",
    ) -> None:
        self.profile = profile
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.workspace_writable = writable
        self.allow_network_flag = allow_network
        self._grants: list[PathGrant] = []

    def allow(self, grant: PathGrant) -> Sandbox:
        """Add an explicit path grant to the sandbox."""
        self._grants.append(grant)
        return self

    def allow_path(self, path: Path | str, writable: bool = False) -> Sandbox:
        """Add an explicit path to the sandbox."""
        self._grants.append(PathGrant(path, writable=writable))
        return self

    def apply(self, base_ruleset: Ruleset | None = None) -> None:
        """Apply Landlock restrictions to the current process (irreversible in-kernel)."""
        if not self.is_available():
            raise SandboxUnavailableError(
                "Sandbox isolation unavailable: Linux kernel Landlock LSM is unavailable or disabled."
            )

        abi = get_landlock_abi()
        ruleset = base_ruleset or create_base_ruleset(self.allow_network_flag)

        try:
            # 1. Workspace path
            if self.workspace.exists():
                rights = _resolve_rights(self.workspace, writable=self.workspace_writable, abi=abi)
                ruleset.allow_path(str(self.workspace), rights)

            # 2. Explicit path grants
            for grant in self._grants:
                if grant.path.exists():
                    rights = _resolve_rights(grant.path, writable=grant.writable, abi=abi)
                    ruleset.allow_path(str(grant.path), rights)

            # 3. Enforce restrictions
            ruleset.restrict()
            logger.debug(
                "needle.hem.sandboxed",
                extra={"grants": len(self._grants), "network": self.allow_network_flag},
            )
        finally:
            ruleset.close()


__all__ = [
    "PathGrant",
    "Sandbox",
    "create_base_ruleset",
    "get_default_system_read_paths",
    "is_landlock_supported",
]
