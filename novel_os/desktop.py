"""Novel OS desktop engine: the FastAPI API plus the exported studio, for the Tauri shell.

    novel-os-engine --port 0 --data-dir <dir> --ui-dir <dir> --token <t> [--parent-pid <pid>]

Contract (the shell depends on it):
  * binds 127.0.0.1 only; --port 0 picks a free port
  * prints exactly one stdout line once migrations ran and the server accepts connections:
        NOVEL_OS_READY http://127.0.0.1:<port>
  * on a fatal error prints `NOVEL_OS_ERROR <message>` and exits non-zero
  * every /api request needs X-Novel-OS-Token, or the cookie set by GET /desktop/session?token=
  * POST /api/desktop/shutdown (token required) stops the engine cleanly
  * --parent-pid: exits when that process is gone

Logs go to stderr; stdout carries only the two status lines.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
from pathlib import Path
from typing import Optional, Sequence

READY_PREFIX = "NOVEL_OS_READY"
ERROR_PREFIX = "NOVEL_OS_ERROR"
WATCHDOG_SECONDS = 2.0


def _emit(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _fail(message: str) -> int:
    _emit(f"{ERROR_PREFIX} {' '.join(str(message).split())}")
    return 1


def _parse(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="novel-os-engine", description="Novel OS desktop engine.")
    parser.add_argument("--port", type=int, default=0, help="0 picks a free port (default)")
    parser.add_argument("--data-dir", required=True, help="where the SQLite database and media live")
    parser.add_argument("--ui-dir", required=True, help="the exported studio (index.html and _next/)")
    parser.add_argument("--token", required=True, help="access token for /api and /desktop/session")
    parser.add_argument("--parent-pid", type=int, default=None, help="exit when this process exits")
    return parser.parse_args(argv)


def _bind(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
    sock.bind(("127.0.0.1", port))
    return sock


def pid_alive(pid: int) -> bool:
    """True while the process exists. Never sends a signal (on Windows os.kill(pid, 0) would)."""
    if pid <= 0:
        return False
    if os.name == "nt":  # pragma: no cover - exercised on Windows only
        import ctypes
        from ctypes import wintypes

        still_active = 259
        query_limited = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(query_limited, False, pid)
        if not handle:
            return ctypes.GetLastError() == 5  # access denied: the process exists
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _watch_parent(pid: int, on_gone, done: threading.Event) -> None:  # noqa: ANN001
    while not done.wait(WATCHDOG_SECONDS):
        if not pid_alive(pid):
            on_gone()
            return


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse(argv)
    try:
        ui_dir = Path(args.ui_dir).resolve()
        if not (ui_dir / "index.html").is_file():
            return _fail(f"The studio folder has no index.html: {ui_dir}")
        data_dir = Path(args.data_dir).resolve()
        data_dir.mkdir(parents=True, exist_ok=True)
        # Must be set before server.config is first imported: it reads the env once.
        os.environ["NOVEL_OS_DATA_DIR"] = str(data_dir)
        # The engine is loopback-only. These decide what server.auth.check_bind() sees, so a
        # value inherited from the environment cannot widen the bind address.
        os.environ["NOVEL_OS_BIND_HOST"] = "127.0.0.1"
        os.environ.pop("NOVEL_OS_PUBLISH_ADDRESS", None)
        # Provider keys come from the OS keychain through the shell and stay in memory (server/keystore.py).
        os.environ["NOVEL_OS_DESKTOP"] = "1"

        from server.db import init_db  # noqa: E402  (after the env is set)

        init_db()
        from server.desktop_ui import UIApp  # noqa: E402
        import uvicorn  # noqa: E402
        from server.main import create_app  # noqa: E402

        sock = _bind(args.port)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - every startup failure becomes one error line
        return _fail(f"{type(exc).__name__}: {exc}")

    port = sock.getsockname()[1]
    holder: dict = {}
    ready = {"done": False}

    def request_stop() -> None:
        server = holder.get("server")
        if server is not None:
            server.should_exit = True

    app = create_app(desktop_token=args.token, on_shutdown=request_stop)
    asgi = UIApp(app, ui_dir)

    class _Server(uvicorn.Server):
        async def startup(self, sockets=None):  # noqa: ANN001, ANN202
            await super().startup(sockets=sockets)
            ready["done"] = True
            _emit(f"{READY_PREFIX} http://127.0.0.1:{port}")

    config = uvicorn.Config(
        asgi,
        log_config=None,  # uvicorn's default config logs to stdout, which is reserved for status lines
        log_level="warning",
        access_log=False,
        timeout_graceful_shutdown=2,  # SSE streams never end on their own
        use_colors=False,
    )
    server = _Server(config)
    holder["server"] = server
    if args.parent_pid:
        threading.Thread(
            target=_watch_parent, args=(args.parent_pid, request_stop, threading.Event()),
            daemon=True, name="parent-watchdog",
        ).start()
    try:
        server.run(sockets=[sock])
    except SystemExit as exc:  # uvicorn exits this way when the lifespan startup fails
        return _fail(f"startup failed (exit {exc.code})")
    except Exception as exc:  # noqa: BLE001
        return _fail(f"{type(exc).__name__}: {exc}")
    finally:
        sock.close()
    if not ready["done"]:
        return _fail("the server stopped before it was ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
