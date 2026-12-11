"""PyInstaller entry point for the desktop engine.

A plain script, because novel_os/desktop.py uses package-relative imports.
"""

import sys

from novel_os.desktop import main

if __name__ == "__main__":
    sys.exit(main())
