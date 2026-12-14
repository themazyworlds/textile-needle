"""
needle.roots - Semantic path roots for capability-based Landlock sandboxing.
Provides dynamic, zero-hardcoding path descriptors (hwmon, devices, proc, socket, run, sys, dev, env).
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any


class PathRoot:
    """Dynamic path root allowing dot-notation, indexing, and path division."""

    __slots__ = ("_base_fn",)

    def __init__(self, base: str | Path | Callable[[], Path | str]) -> None:
        if callable(base):
            self._base_fn = base
        else:
            p = Path(base)
            self._base_fn = lambda: p

    @property
    def path(self) -> Path:
        return Path(self._base_fn())

    def __getattr__(self, name: str) -> PathRoot:
        clean = name.rstrip("_")
        return PathRoot(self.path / clean)

    def __getitem__(self, item: str) -> PathRoot:
        return PathRoot(self.path / item)

    def __truediv__(self, other: str | Path | PathRoot) -> PathRoot:
        other_path = str(other)
        return PathRoot(self.path / other_path)

    def __fspath__(self) -> str:
        return str(self.path)

    def __str__(self) -> str:
        return str(self.path)

    def __repr__(self) -> str:
        return f"PathRoot({self.path})"

    def get_landlock_paths(self) -> tuple[Path, ...]:
        """Return concrete filesystem paths to add to the Landlock ruleset."""
        return (self.path.resolve() if self.path.is_symlink() else self.path,)


def _resolve_symlink_dir(dir_path: Path) -> tuple[Path, ...]:
    """Return the directory itself plus resolved target paths for all symlinks inside it."""
    results: list[Path] = [dir_path]
    if dir_path.is_dir():
        with contextlib.suppress(OSError):
            for entry in dir_path.iterdir():
                with contextlib.suppress(OSError):
                    if entry.is_symlink():
                        target = entry.resolve()
                        if target.exists():
                            results.append(target)
    return tuple(results)


class HwmonRoot(PathRoot):
    """Specialized root for /sys/class/hwmon that dynamically resolves sensor symlinks for Landlock."""

    def __init__(self) -> None:
        super().__init__("/sys/class/hwmon")

    def get_landlock_paths(self) -> tuple[Path, ...]:
        return _resolve_symlink_dir(self.path)


class ThermalRoot(PathRoot):
    """Specialized root for /sys/class/thermal that dynamically resolves thermal symlinks for Landlock."""

    def __init__(self) -> None:
        super().__init__("/sys/class/thermal")

    def get_landlock_paths(self) -> tuple[Path, ...]:
        return _resolve_symlink_dir(self.path)


class EnvRoot:
    """Dynamic environment proxy resolving environment variables to PathRoots."""

    def _resolve(self, name: str) -> PathRoot:
        clean = name.rstrip("_")
        lowered = clean.lower()
        if lowered == "cwd":
            return PathRoot(Path.cwd)
        if lowered == "home":
            return PathRoot(Path.home)

        raw = (
            os.environ.get(clean)
            or os.environ.get(clean.upper())
            or os.environ.get(clean.lower())
            or ""
        )
        raw = raw.removeprefix("unix:path=")
        return PathRoot(raw)

    def __getattr__(self, name: str) -> PathRoot:
        return self._resolve(name)

    def __getitem__(self, item: str) -> PathRoot:
        return self._resolve(item)

    def __repr__(self) -> str:
        return "EnvRoot()"


def _user_runtime_dir() -> Path:
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    return Path(xdg) if xdg else Path(f"/run/user/{os.getuid()}")


# Built-in semantic roots
sys: PathRoot = PathRoot("/sys")
devices: PathRoot = PathRoot("/sys/devices")
hwmon: HwmonRoot = HwmonRoot()
thermal: ThermalRoot = ThermalRoot()
proc: PathRoot = PathRoot("/proc")
dev: PathRoot = PathRoot("/dev")
run: PathRoot = PathRoot("/run")
var: PathRoot = PathRoot("/var")
etc: PathRoot = PathRoot("/etc")
tmp: PathRoot = PathRoot("/tmp")
socket: PathRoot = PathRoot(_user_runtime_dir)
env: EnvRoot = EnvRoot()


def resolve_to_paths(target: Any) -> tuple[Path, ...]:
    """Helper converting PathRoot, Path, or str into concrete Landlock Path tuples."""
    if hasattr(target, "get_landlock_paths"):
        return target.get_landlock_paths()
    p = target if isinstance(target, Path) else Path(os.path.expandvars(str(target)))
    resolved = p.resolve() if p.is_symlink() else p
    str_p = str(resolved)
    if str_p in ("/sys/class/hwmon", "/sys/class/thermal"):
        return _resolve_symlink_dir(resolved)
    return (resolved,)


__all__ = [
    "EnvRoot",
    "HwmonRoot",
    "PathRoot",
    "ThermalRoot",
    "dev",
    "devices",
    "env",
    "etc",
    "hwmon",
    "proc",
    "resolve_to_paths",
    "run",
    "socket",
    "sys",
    "thermal",
    "tmp",
    "var",
]
