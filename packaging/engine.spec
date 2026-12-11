# PyInstaller spec for the desktop engine (onedir). Built by scripts/build_engine.py:
#   <platform>/novel-os-engine(.exe) plus _internal/ next to it, under dist/engine/<platform>/.
# NOVEL_OS_ENGINE_PLATFORM names that folder (set by the build script).
# -*- mode: python ; coding: utf-8 -*-

import importlib.util
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821  (SPECPATH is provided by PyInstaller)
PLATFORM = os.environ.get("NOVEL_OS_ENGINE_PLATFORM", "engine")

# Code that the app imports by name at runtime (routers are found with importlib, and the
# engine reaches core/ through sys.path), so PyInstaller's static scan would miss it.
hidden = []
for package in ("server", "core", "novel_os", "uvicorn", "sqlmodel", "alembic", "sqlalchemy", "multipart", "dotenv"):
    hidden += collect_submodules(package)
# The MCP connector is a separate entry point (python -m novel_os mcp); the desktop engine does not need it.
hidden = [m for m in hidden if not m.startswith("server.mcp_server")]
hidden += ["uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets.auto",
           "uvicorn.lifespan.on", "sqlalchemy.dialects.sqlite", "sqlalchemy.dialects.sqlite.pysqlite"]

# Optional model providers: bundled only when installed, otherwise excluded outright.
OPTIONAL_PROVIDERS = ("boto3", "google.genai", "azure")
optional_excludes = []
for name in OPTIONAL_PROVIDERS:
    top = name.split(".")[0]
    if importlib.util.find_spec(top) is None:
        optional_excludes.append(name)

# Packages the engine never uses. Some are reached through optional imports of other libraries
# in the dev environment; left in, they pull in hundreds of MB (torch, scipy, librosa, ...).
heavy_excludes = [
    "tkinter", "matplotlib", "pytest", "IPython", "notebook", "jupyter",
    "PyQt5", "PyQt6", "PySide2", "PySide6", "playwright",
    "torch", "torchvision", "torchaudio", "tensorflow", "keras", "jax", "transformers",
    "sentence_transformers", "tensorboard", "librosa", "numba", "llvmlite", "soundfile",
    "yt_dlp", "yt_dlp_ejs", "skimage", "scipy", "sklearn", "pandas", "numpy", "sympy",
    # `from google import genai` makes PyInstaller collect the whole `google` namespace
    # (Vertex AI, Generative AI SDK, BigQuery, ...), and azure's hook does the same.
    # The engine only needs google.genai and azure.identity.
    "google.cloud", "google.generativeai", "google.ai", "googleapiclient",
    "azure.search", "azure.ai", "azure.mgmt", "azure.storage", "azure.keyvault",
    "azure.cognitiveservices", "azure.eventhub", "azure.data", "azure.monitor",
    "fastmcp", "mcp.server.fastmcp",
    "gradio", "wandb", "langchain", "langchain_core", "langchain_community", "langsmith",
    "modelscope", "accelerate", "datasets", "diffusers", "huggingface_hub", "spacy", "paddle",
    "paddleocr", "cv2", "polars", "pyarrow", "moviepy", "imageio_ffmpeg", "ctranslate2",
    "faiss", "onnxruntime", "bitsandbytes", "shapely", "IPython", "sentry_sdk", "selenium",
    "av", "duckdb", "faster_whisper", "whisper",
]


def tree(rel: str) -> list:
    """Every file under ROOT/rel as (source, destination folder), skipping bytecode caches."""
    out = []
    for path in (ROOT / rel).rglob("*"):
        if path.is_dir() or "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
            continue
        out.append((str(path), str(path.parent.relative_to(ROOT))))
    return out


# Data the code reads from disk at runtime, laid out as in the source tree:
#   agents/<role>/prompt.md        (server/agents/context.py, ROOT = the bundle root)
#   migrations/                    (Alembic; server/db.py)
#   alembic.ini                    (server/db.py)
#   core/                          (server/publish and server/llm.py use core's flat imports)
#   templates/                     (story bible, chapter and character templates)
datas = []
for rel in ("agents", "migrations", "core", "templates"):
    datas += tree(rel)
datas.append((str(ROOT / "alembic.ini"), "."))

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "engine_entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=heavy_excludes + optional_excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="novel-os-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # the shell reads the READY line from stdout
    disable_windowed_traceback=False,
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=PLATFORM,
)
