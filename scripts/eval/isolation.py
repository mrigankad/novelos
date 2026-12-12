"""A throwaway SQLite data dir for suites that touch the server's database, restored on exit."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

_KEYS = ("NOVEL_OS_DATA_DIR", "NOVEL_OS_LOCAL_ONLY", "NOVEL_OS_PASSWORD", "NOVEL_OS_DATABASE_URL")


@contextmanager
def isolated_data_dir(prefix: str = "novelos-eval-") -> Iterator[str]:
    from server.db import reset_engine

    saved = {k: os.environ.get(k) for k in _KEYS}
    path = tempfile.mkdtemp(prefix=prefix)
    os.environ["NOVEL_OS_DATA_DIR"] = path
    os.environ["NOVEL_OS_LOCAL_ONLY"] = "0"
    os.environ.pop("NOVEL_OS_PASSWORD", None)
    os.environ.pop("NOVEL_OS_DATABASE_URL", None)
    reset_engine()
    try:
        yield path
    finally:
        reset_engine()
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
