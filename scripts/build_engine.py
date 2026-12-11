#!/usr/bin/env python3
"""Build the frozen desktop engine into dist/engine/<platform>/.

    python scripts/build_engine.py            # needs PyInstaller (pip install pyinstaller)

Output: dist/engine/<platform>/novel-os-engine(.exe) with _internal/ beside it. Platform
folders are windows-x64, macos-arm64, macos-x64 or linux-x64. PyInstaller cannot cross-compile,
so each OS builds its own folder.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCH = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}
SYSTEM = {"win32": "windows", "darwin": "macos", "linux": "linux"}


def platform_name() -> str:
    system = SYSTEM.get(sys.platform, sys.platform)
    machine = platform.machine().lower()
    return f"{system}-{ARCH.get(machine, machine)}"


def main() -> int:
    name = platform_name()
    dist = ROOT / "dist" / "engine"
    env = {**os.environ, "NOVEL_OS_ENGINE_PLATFORM": name}
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(dist), "--workpath", str(ROOT / "build" / "engine"),
        str(ROOT / "packaging" / "engine.spec"),
    ]
    try:
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    except FileNotFoundError:
        print("PyInstaller is not installed for this Python: python -m pip install pyinstaller", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    exe = dist / name / ("novel-os-engine.exe" if sys.platform == "win32" else "novel-os-engine")
    if not exe.is_file():
        print(f"Build finished but {exe} is missing", file=sys.stderr)
        return 1
    print(f"Engine built: {exe.parent}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
