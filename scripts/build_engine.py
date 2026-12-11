#!/usr/bin/env python3
"""Build the frozen desktop engine (the Tauri sidecar).

    python scripts/build_engine.py                              # host target, dist/engine/<triple>/
    python scripts/build_engine.py --target x86_64-pc-windows-msvc --out desktop/src-tauri/binaries

Output: <out>/novel-os-engine-<target-triple>[.exe], one onefile executable, the name
Tauri's externalBin expects. PyInstaller cannot cross-compile, so a target must be built on
its own OS and architecture (the script refuses otherwise). Needs PyInstaller installed.
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    # target triple: (sys.platform, machine names that match)
    "x86_64-pc-windows-msvc": ("win32", {"amd64", "x86_64"}),
    "aarch64-pc-windows-msvc": ("win32", {"arm64", "aarch64"}),
    "x86_64-apple-darwin": ("darwin", {"x86_64"}),
    "aarch64-apple-darwin": ("darwin", {"arm64", "aarch64"}),
    "x86_64-unknown-linux-gnu": ("linux", {"x86_64", "amd64"}),
    "aarch64-unknown-linux-gnu": ("linux", {"aarch64", "arm64"}),
}


def host_target() -> str:
    machine = platform.machine().lower()
    for triple, (plat, machines) in TARGETS.items():
        if plat == sys.platform and machine in machines:
            return triple
    raise SystemExit(f"no target triple for {sys.platform}/{machine}; pass --target")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", help="target triple (default: this machine's)")
    parser.add_argument("--out", help="output folder (default: dist/engine/<target>)")
    args = parser.parse_args()

    host = host_target()
    target = args.target or host
    if target not in TARGETS:
        print(f"unknown target {target}; known: {', '.join(TARGETS)}", file=sys.stderr)
        return 2
    if target != host:
        print(f"PyInstaller cannot cross-compile: this machine builds {host}, not {target}. "
              "Run the build on that OS and architecture.", file=sys.stderr)
        return 2

    out = Path(args.out).resolve() if args.out else ROOT / "dist" / "engine" / target
    name = f"novel-os-engine-{target}"
    exe_name = name + (".exe" if sys.platform == "win32" else "")
    env = {**os.environ, "NOVEL_OS_ENGINE_NAME": name}
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(out), "--workpath", str(ROOT / "build" / "engine" / target),
        str(ROOT / "packaging" / "engine.spec"),
    ]
    try:
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    except FileNotFoundError:
        print("PyInstaller is not installed for this Python: python -m pip install pyinstaller", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    exe = out / exe_name
    if not exe.is_file():
        print(f"Build finished but {exe} is missing", file=sys.stderr)
        return 1
    print(f"Engine built: {exe} ({exe.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
