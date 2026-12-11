"""Freeze dev/fake-engine.py into src-tauri/binaries/novel-os-engine-<host-triple>[.exe].

Used only for local builds and CI until scripts/build_engine.py ships the real
sidecar. Needs PyInstaller (pip install pyinstaller).
"""

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DESKTOP = HERE.parent
BINARIES = DESKTOP / "src-tauri" / "binaries"


def host_triple() -> str:
    out = subprocess.run(["rustc", "-vV"], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.startswith("host: "):
            return line.split(": ", 1)[1].strip()
    raise SystemExit("could not read host triple from rustc -vV")


def main() -> int:
    triple = host_triple()
    name = f"novel-os-engine-{triple}"
    work = DESKTOP / "dev" / ".pyinstaller"
    cmd = [
        sys.executable, "-m", "PyInstaller", "--onefile", "--noconfirm", "--clean",
        "--name", name,
        "--distpath", str(BINARIES),
        "--workpath", str(work / "build"),
        "--specpath", str(work),
        str(HERE / "fake-engine.py"),
    ]
    subprocess.run(cmd, check=True)
    shutil.rmtree(work, ignore_errors=True)
    exe = BINARIES / (name + (".exe" if platform.system() == "Windows" else ""))
    print(f"built {exe} ({os.path.getsize(exe)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
