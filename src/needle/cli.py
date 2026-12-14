"""
needle.cli - Out-of-process Yarn manifest reflection and sandboxed strand executor.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import sys
from pathlib import Path
from typing import Any

import orjson

from needle.hem.sandbox import Sandbox, is_landlock_supported
from needle.loader import find_yarn_file, format_result, load_yarn_instance
from needle.models import Cord, Strand
from needle.reflector import reflect_cords, reflect_strands
from needle.roots import resolve_to_paths
from needle.zygote import run_zygote_server

__all__ = [
    "cmd_cord",
    "cmd_manifest",
    "cmd_run",
    "cmd_zygote",
    "find_yarn_file",
    "format_result",
    "load_yarn_instance",
    "main",
]


def cmd_manifest(args: argparse.Namespace) -> int:
    """Generate and print JSON manifest describing all strands and cords on the Yarn."""
    yarn_file = find_yarn_file(args.yarn_path)
    instance = load_yarn_instance(yarn_file)
    strands = reflect_strands(instance)
    cords = reflect_cords(instance)

    data = {
        "yarn": instance.name,
        "description": instance.description,
        "layer": instance.layer,
        "version": instance.version,
        "location": str(yarn_file.resolve()),
        "strands": [
            {
                "name": s.name,
                "description": s.description,
                "parameters": s.parameters,
                "required": s.required,
                "read": list(s.read),
                "write": list(s.write),
                "net": s.net,
                "confirm": s.confirm,
                "timeout": s.timeout,
                "capability": s.capability,
            }
            for s in strands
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
            for c in cords
        ],
    }

    sys.stdout.buffer.write(orjson.dumps(data, option=orjson.OPT_INDENT_2))
    sys.stdout.buffer.write(b"\n")
    return 0


def _apply_sandbox(
    read_roots: tuple[str, ...],
    write_roots: tuple[str, ...],
    yarn_file: Path,
) -> None:
    box = Sandbox(workspace=Path.cwd(), allow_network=False)
    box.allow_path(yarn_file.parent, writable=False)
    venv_dir = yarn_file.parent / ".venv"
    if venv_dir.is_dir():
        box.allow_path(venv_dir, writable=False)

    for p in read_roots:
        for resolved in resolve_to_paths(p):
            if resolved.exists():
                box.allow_path(resolved, writable=False)

    for p in write_roots:
        for resolved in resolve_to_paths(p):
            if resolved.exists():
                box.allow_path(resolved, writable=True)

    box.apply()


def _normalize_cord_event(item: Any, default_topic: str) -> dict[str, Any]:
    if isinstance(item, str):
        return {"topic": default_topic, "level": "info", "message": item, "data": None}
    if isinstance(item, dict):
        return {
            "topic": str(item.get("topic") or default_topic),
            "level": str(item.get("level") or "info").lower(),
            "message": str(item.get("message") or ""),
            "data": item.get("data"),
        }
    raise TypeError(f"Cord event must be dict or str, got {type(item).__name__}")


def _normalize_cord_output(raw: Any, default_topic: str) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [_normalize_cord_event(item, default_topic) for item in raw]
    return [_normalize_cord_event(raw, default_topic)]


def cmd_run(args: argparse.Namespace) -> int:
    """Execute a single strand within its Landlock sandbox, reading args from stdin."""
    yarn_file = find_yarn_file(args.yarn_path)
    instance = load_yarn_instance(yarn_file)

    strands = reflect_strands(instance)
    target_strand: Strand | None = next((s for s in strands if s.name == args.strand_name), None)

    if target_strand is None:
        sys.stderr.write(f"Error: Strand '{args.strand_name}' not found on Yarn '{instance.name}'\n")
        return 1

    # Read arguments from stdin
    stdin_data = sys.stdin.read().strip()
    clean_args: dict[str, Any] = {}
    if stdin_data:
        try:
            clean_args = orjson.loads(stdin_data)
        except (orjson.JSONDecodeError, ValueError, TypeError) as e:
            sys.stderr.write(f"Error parsing JSON arguments from stdin: {e}\n")
            return 1

    # Apply Landlock LSM sandbox if network is not requested
    if not target_strand.net and is_landlock_supported():
        _apply_sandbox(target_strand.read, target_strand.write, yarn_file)

    target_fn = getattr(instance, target_strand.name, None)
    if not callable(target_fn):
        sys.stderr.write(f"Error: Strand '{args.strand_name}' handler is not callable.\n")
        return 1

    try:
        res = target_fn(**clean_args) if clean_args else target_fn()
        if inspect.iscoroutine(res):
            res = asyncio.run(res)

        output = format_result(res)
        sys.stdout.write(output)
        sys.stdout.flush()
        return 0
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, TimeoutError) as e:
        sys.stderr.write(f"Error executing strand '{args.strand_name}': {e}\n")
        return 1


def cmd_cord(args: argparse.Namespace) -> int:
    """Execute a single scheduled @cord once under Landlock sandbox, reading state JSON from stdin."""
    yarn_file = find_yarn_file(args.yarn_path)
    instance = load_yarn_instance(yarn_file)

    cords = reflect_cords(instance)
    target_cord: Cord | None = next((c for c in cords if c.name == args.cord_name), None)
    if target_cord is None:
        sys.stderr.write(f"Error: Cord '{args.cord_name}' not found on Yarn '{instance.name}'\n")
        return 1

    stdin_data = sys.stdin.read().strip()
    state: dict[str, Any] = {}
    if stdin_data:
        try:
            payload = orjson.loads(stdin_data)
            if isinstance(payload, dict) and isinstance(payload.get("state"), dict):
                state = dict(payload["state"])
        except (orjson.JSONDecodeError, ValueError, TypeError) as e:
            sys.stderr.write(f"Error parsing JSON state from stdin: {e}\n")
            return 1

    if not target_cord.net and is_landlock_supported():
        _apply_sandbox(target_cord.read, target_cord.write, yarn_file)

    target_fn = target_cord.handler or getattr(instance, target_cord.name, None)
    if not callable(target_fn):
        sys.stderr.write(f"Error: Cord '{args.cord_name}' handler is not callable.\n")
        return 1

    try:
        sig = inspect.signature(target_fn)
        res = target_fn(state=state) if "state" in sig.parameters else target_fn()
        if inspect.iscoroutine(res):
            res = asyncio.run(res)

        events = _normalize_cord_output(res, target_cord.name)
        sys.stdout.buffer.write(orjson.dumps({"events": events, "state": state}) + b"\n")
        sys.stdout.flush()
        return 0
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, TimeoutError) as e:
        sys.stderr.write(f"Error executing cord '{args.cord_name}': {e}\n")
        return 1


def cmd_zygote(args: argparse.Namespace) -> int:
    """Run warm Zygote socket server listening for execution requests."""
    run_zygote_server(args.socket)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Needle Yarn CLI Runner")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_manifest = subparsers.add_parser("manifest", help="Reflect and print Yarn manifest JSON")
    p_manifest.add_argument("yarn_path", nargs="?", help="Path to yarn file or directory")

    p_run = subparsers.add_parser("run", help="Execute a strand under Landlock sandbox")
    p_run.add_argument("strand_name", help="Name of the strand to execute")
    p_run.add_argument("yarn_path", nargs="?", help="Path to yarn file or directory")

    p_cord = subparsers.add_parser("cord", help="Execute a @cord once under Landlock sandbox")
    p_cord.add_argument("cord_name", help="Name of the cord to execute")
    p_cord.add_argument("yarn_path", nargs="?", help="Path to yarn file or directory")

    p_zygote = subparsers.add_parser("zygote", help="Run warm Zygote server listening on Unix socket")
    p_zygote.add_argument("--socket", required=True, help="Path to Unix domain socket")

    parsed = parser.parse_args(argv)
    if parsed.command == "manifest":
        return cmd_manifest(parsed)
    if parsed.command == "run":
        return cmd_run(parsed)
    if parsed.command == "cord":
        return cmd_cord(parsed)
    if parsed.command == "zygote":
        return cmd_zygote(parsed)
    return 0


__all__ = [
    "cmd_manifest",
    "cmd_run",
    "cmd_zygote",
    "find_yarn_file",
    "format_result",
    "load_yarn_instance",
    "main",
]


if __name__ == "__main__":
    sys.exit(main())
