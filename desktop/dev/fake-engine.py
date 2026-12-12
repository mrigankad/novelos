"""Stand-in for the novel-os-engine sidecar.

Honours the desktop shell contract so the shell can be built and tested before
the real engine exists:

  args:   --port 0 --data-dir DIR --ui-dir DIR --token HEX --parent-pid PID
  stdout: NOVEL_OS_READY http://127.0.0.1:<port>      once listening
          NOVEL_OS_ERROR <message>                    on a fatal start-up error
  HTTP:   GET  /api/health
          GET  /desktop/session?token=...             placeholder page
          POST /api/desktop/shutdown                  requires X-Novel-OS-Token

Test switches (environment):
  FAKE_ENGINE_FAIL=<msg>        print NOVEL_OS_ERROR <msg> and exit 1
  FAKE_ENGINE_HANG=1            never print READY (exercises the 60 s timeout)
  FAKE_ENGINE_CRASH_AFTER=<s>   exit(3) after <s> seconds (exercises the one restart)

Run directly:  python desktop/dev/fake-engine.py --port 0 --data-dir x --ui-dir y --token t --parent-pid 0
"""

import argparse
import contextlib
import html
import http.server
import json
import os
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse


def parent_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    if os.name == "nt":
        import ctypes

        SYNCHRONIZE = 0x00100000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return False
        # WAIT_TIMEOUT (0x102) means the process is still running.
        alive = kernel32.WaitForSingleObject(handle, 0) == 0x102
        kernel32.CloseHandle(handle)
        return alive
    try:
        os.kill(pid, 0)  # signal 0 only probes on POSIX
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def watch_parent(pid: int) -> None:
    while True:
        time.sleep(1.0)
        if not parent_alive(pid):
            sys.stderr.write("fake-engine: parent process gone, exiting\n")
            sys.stderr.flush()
            os._exit(0)


def make_handler(token: str, data_dir: str, ui_dir: str):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "FakeEngine/0.1"

        def log_message(self, fmt, *args):  # route access logs to stderr
            sys.stderr.write("fake-engine: " + (fmt % args) + "\n")

        def _send(self, status: int, body: str, ctype: str = "application/json"):
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/api/health":
                return self._send(200, json.dumps({"ok": True, "engine": "fake", "version": "0.0.0"}))
            if url.path == "/desktop/session":
                given = parse_qs(url.query).get("token", [""])[0]
                if given != token:
                    return self._send(403, json.dumps({"error": "bad token"}))
                page = (
                    "<!doctype html><meta charset=utf-8><title>Novel OS (fake engine)</title>"
                    "<body style='font:15px system-ui;background:#f7f7f8;color:#111;padding:48px'>"
                    "<h1 style='margin:0 0 12px'>Novel OS</h1>"
                    "<p>Placeholder page served by the fake engine.</p>"
                    f"<p>data dir: <code>{html.escape(data_dir)}</code></p>"
                    f"<p>ui dir: <code>{html.escape(ui_dir)}</code></p>"
                    "</body>"
                )
                return self._send(200, page, "text/html")
            if url.path == "/":
                return self._send(200, "<!doctype html><p>Fake engine. Open /desktop/session?token=...</p>", "text/html")
            return self._send(404, json.dumps({"error": "not found"}))

        def do_POST(self):
            if urlparse(self.path).path == "/api/desktop/shutdown":
                if self.headers.get("X-Novel-OS-Token") != token:
                    return self._send(401, json.dumps({"error": "bad token"}))
                self._send(200, json.dumps({"ok": True, "shutting_down": True}))
                threading.Timer(0.2, lambda: os._exit(0)).start()
                return None
            return self._send(404, json.dumps({"error": "not found"}))

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--ui-dir", default="")
    parser.add_argument("--token", default="dev-token")
    parser.add_argument("--parent-pid", type=int, default=0)
    args = parser.parse_args()

    fail = os.environ.get("FAKE_ENGINE_FAIL")
    if fail:
        print(f"NOVEL_OS_ERROR {fail}", flush=True)
        return 1
    if os.environ.get("FAKE_ENGINE_HANG"):
        time.sleep(3600)
        return 0

    if args.data_dir:
        os.makedirs(args.data_dir, exist_ok=True)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.token, args.data_dir, args.ui_dir))
    port = server.server_address[1]
    print(f"fake-engine: data={args.data_dir} ui={args.ui_dir}", file=sys.stderr, flush=True)
    print(f"NOVEL_OS_READY http://127.0.0.1:{port}", flush=True)

    threading.Thread(target=watch_parent, args=(args.parent_pid,), daemon=True).start()
    crash = os.environ.get("FAKE_ENGINE_CRASH_AFTER")
    if crash:
        threading.Timer(float(crash), lambda: os._exit(3)).start()

    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
