"""Tiny process supervisor for the all-in-one Docker image.

Runs uvicorn (:8000) and the Next standalone server (:3000), forwards SIGTERM/SIGINT
to both, and exits as soon as either one dies so the container restarts cleanly.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

API_PORT = os.environ.get("NOVEL_OS_API_PORT", "8000")
WEB_PORT = os.environ.get("PORT", "3000")
# Loopback unless the container image says otherwise (Dockerfile sets 0.0.0.0 so the
# published port can reach the process). The API refuses non-loopback without a password.
API_HOST = os.environ.get("NOVEL_OS_API_HOST", "127.0.0.1")
WEB_HOST = os.environ.get("NOVEL_OS_WEB_HOST", "127.0.0.1")

CMDS = {
    "api": ([sys.executable, "-m", "uvicorn", "server.main:app", "--host", API_HOST, "--port", API_PORT,
             "--proxy-headers"], "/app"),
    "web": (["node", "server.js"], "/app/web"),
}


def main() -> int:
    env = {**os.environ, "HOSTNAME": WEB_HOST, "PORT": WEB_PORT, "NOVEL_OS_BIND_HOST": API_HOST}
    procs = {name: subprocess.Popen(cmd, cwd=cwd, env=env) for name, (cmd, cwd) in CMDS.items()}
    stopping = False

    def shutdown(*_):
        nonlocal stopping
        stopping = True
        for p in procs.values():
            if p.poll() is None:
                p.terminate()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    code = 0
    while not stopping:
        for name, p in procs.items():
            if p.poll() is not None:
                print(f"[supervise] {name} exited with {p.returncode}; stopping", flush=True)
                code = p.returncode or 1
                shutdown()
                break
        time.sleep(0.5)
    deadline = time.time() + 10
    for p in procs.values():
        try:
            p.wait(timeout=max(0.1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            p.kill()
    return code


if __name__ == "__main__":
    sys.exit(main())
