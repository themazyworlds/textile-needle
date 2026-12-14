"""
needle.zygote - Persistent warm Zygote process for instant, sandboxed strand execution.
Listens on a Unix domain socket, forking sandboxed child workers on demand.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import os
import signal
import socket
import sys
from pathlib import Path
from typing import Any

import orjson

from needle.hem.sandbox import Sandbox, is_landlock_supported
from needle.loader import find_yarn_file, format_result, load_yarn_instance
from needle.models import Strand
from needle.reflector import reflect_strands
from needle.roots import resolve_to_paths

logger = logging.getLogger(__name__)

BUFFER_SIZE: int = 65536

IGNORED_RECORD_ATTRS: frozenset[str] = frozenset({
    "name", "msg", "args", "levelname", "levelno", "pathname",
    "filename", "module", "exc_info", "exc_text", "stack_info",
    "lineno", "funcName", "created", "msecs", "relativeCreated",
    "thread", "threadName", "processName", "process", "taskName",
})


class NeedleJsonFormatter(logging.Formatter):
    """Serialize LogRecord into compact single-line JSON for supervisor IPC ingestion."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "event": record.getMessage(),
            "logger": record.name,
            "level": record.levelname.lower(),
            **{k: v for k, v in record.__dict__.items() if k not in IGNORED_RECORD_ATTRS},
        }
        return orjson.dumps(payload).decode("utf-8")


def _apply_sandbox(target_strand: Strand, yarn_file: Path) -> None:
    """Apply Linux Landlock LSM sandbox before executing untrusted strand logic."""
    if target_strand.net or not is_landlock_supported():
        return

    box = Sandbox(workspace=Path.cwd(), allow_network=False)
    box.allow_path(yarn_file.parent, writable=False)

    venv_dir = yarn_file.parent / ".venv"
    if venv_dir.is_dir():
        box.allow_path(venv_dir, writable=False)

    for p in target_strand.read:
        for resolved in resolve_to_paths(p):
            if resolved.exists():
                box.allow_path(resolved, writable=False)

    for p in target_strand.write:
        for resolved in resolve_to_paths(p):
            if resolved.exists():
                box.allow_path(resolved, writable=True)

    box.apply()
    logger.debug("needle.hem.sandboxed", extra={"strand": target_strand.name, "network": target_strand.net})


def _execute_in_child(conn: socket.socket, payload: dict[str, Any]) -> None:
    """Execute strand in forked child process and write result directly to client socket."""
    try:
        site_packages = payload.get("site_packages")
        if site_packages and site_packages not in sys.path:
            sys.path.insert(0, site_packages)

        yarn_path = Path(payload["yarn_path"])
        strand_name = payload["strand_name"]
        clean_args = payload.get("args") or {}

        yarn_file = find_yarn_file(str(yarn_path))
        instance = load_yarn_instance(yarn_file)
        if "settings" in payload and isinstance(payload["settings"], dict):
            instance.set_user_settings(payload["settings"])

        strands = reflect_strands(instance)
        target_strand = next((s for s in strands if s.name == strand_name), None)

        if target_strand is None:
            conn.sendall(orjson.dumps({"error": f"Strand '{strand_name}' not found on '{instance.name}'"}) + b"\n")
            os._exit(1)

        _apply_sandbox(target_strand, yarn_file)

        target_fn = getattr(instance, target_strand.name, None)
        if not callable(target_fn):
            conn.sendall(orjson.dumps({"error": f"Strand '{strand_name}' is not callable"}) + b"\n")
            os._exit(1)

        logger.debug(
            "needle.zygote.worker.started",
            extra={"strand": strand_name, "yarn": instance.name, "pid": os.getpid()},
        )
        res = target_fn(**clean_args) if clean_args else target_fn()
        if inspect.iscoroutine(res):
            res = asyncio.run(res)

        output = format_result(res)
        logger.debug("needle.zygote.worker.completed", extra={"strand": strand_name, "pid": os.getpid()})
        conn.sendall(orjson.dumps({"result": output}) + b"\n")
        os._exit(0)
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, TimeoutError) as e:
        logger.error(
            "needle.zygote.worker.failed",
            extra={"strand": payload.get("strand_name"), "error": str(e)},
        )
        with contextlib.suppress(OSError):
            conn.sendall(orjson.dumps({"error": str(e)}) + b"\n")
        os._exit(1)


def run_zygote_server(socket_path_str: str) -> None:
    """Run warm Zygote socket server loop, forking isolated workers for each request."""
    root = logging.getLogger()
    if not root.handlers:
        log_level_name = os.getenv("NEEDLE_LOG_LEVEL", os.getenv("TEXTILE_LOG_LEVEL", "DEBUG")).upper()
        log_level = getattr(logging, log_level_name, logging.DEBUG)
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(NeedleJsonFormatter())
        root.addHandler(handler)
        root.setLevel(log_level)

    sock_path = Path(socket_path_str).resolve()
    sock_path.parent.mkdir(parents=True, exist_ok=True)
    sock_path.unlink(missing_ok=True)

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(sock_path))
    server.listen(128)
    logger.info("needle.zygote.server.listening", extra={"socket": str(sock_path)})

    def _cleanup_and_exit(signum: int, frame: Any) -> None:
        _ = (signum, frame)
        logger.info("needle.zygote.server.shutdown", extra={"signal": signum})
        server.close()
        sock_path.unlink(missing_ok=True)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _cleanup_and_exit)
    signal.signal(signal.SIGINT, _cleanup_and_exit)

    try:
        while True:
            conn, _ = server.accept()
            try:
                raw_data = conn.recv(BUFFER_SIZE)
                if not raw_data:
                    conn.close()
                    continue
                payload = orjson.loads(raw_data.strip())
            except (OSError, orjson.JSONDecodeError):
                conn.close()
                continue

            pid = os.fork()
            if pid == 0:
                server.close()
                _execute_in_child(conn, payload)
            else:
                conn.close()
                os.waitpid(pid, 0)
    finally:
        server.close()
        sock_path.unlink(missing_ok=True)


__all__ = ["run_zygote_server"]
