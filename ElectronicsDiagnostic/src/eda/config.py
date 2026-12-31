"""Application configuration and path resolution.

All paths are resolved relative to the application root directory so the
application is fully portable. Nothing here touches the network.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict


APP_NAME = "ElectronicsDiagnostic"
APP_VERSION = "1.1.1"


def app_root() -> Path:
    """Return the directory that contains the running executable or source.

    When frozen with PyInstaller, ``sys.executable`` lives inside a temporary
    ``_MEIPASS`` for bundled resources; the *distribution* folder is the parent
    of the EXE. When running from source, the parent of ``src/eda`` is used.
    """
    if getattr(os.sys, "frozen", False):  # PyInstaller EXE
        return Path(os.sys.executable).resolve().parent
    # Source checkout: src/eda/config.py -> .../ElectronicsDiagnostic
    return Path(__file__).resolve().parents[2]


def resource_root() -> Path:
    """Where bundled, read-only resources live.

    In a PyInstaller ``--onefile`` build the bundle is unpacked to a
    temporary ``_MEIPASS`` on every launch; that is where data files added
    with ``--add-data`` land and where they must be *read* from. Running
    from source, resources sit at the project root. This never holds user
    data — writes go to :func:`app_dir` (next to the EXE), not here.
    """
    base = getattr(os.sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return app_root()


def resource_path(name: str) -> Path:
    """Path to a bundled resource directory/file (read-only)."""
    p = resource_root() / name
    return p


def app_dir(name: str) -> Path:
    """Return ``<root>/<name>``, creating it on demand."""
    p = app_root() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    return app_dir("Config") / "eda.sqlite3"


def config_path() -> Path:
    return app_dir("Config") / "settings.json"


DEFAULT_SETTINGS: Dict[str, Any] = {
    "app_name": APP_NAME,
    "app_version": APP_VERSION,
    # Local model runtime configuration. The engine tries these in order.
    "engine": {
        # llama.cpp server or main executable. None means "try to locate".
        "backend": "auto",               # auto | llama_server | llama_cli | cloud | disabled
        "model_file": None,              # e.g. "qwen2.5-1.5b-instruct-q4_k_m.gguf"
        "model_dir": "Models",
        "server_path": None,             # llama-server executable (optional explicit path)
        "cli_path": None,                # llama-cli executable (legacy fallback)
        "n_ctx": 2048,
        "n_threads": 4,
        "n_gpu_layers": 0,               # CPU-only target
        "temperature": 0.2,
        "max_tokens": 512,
        "timeout_seconds": 120,
        "fallback_to_rules": True,       # if model unavailable, use rule engine only
    },
    "documents": {
        "library_dir": "Documents",
        "temp_dir": "Temp",
        "max_extract_chars": 200_000,
        "ocr_enabled": False,            # local OCR is optional and off by default
    },
    "knowledge": {
        "builtin_dir": "Knowledge",
    },
    "ui": {
        "prompt": "repair> ",
        "show_safety_banner": True,
        "page_pause_lines": 24,
    },
    "logging": {
        "log_dir": "Logs",
        "level": "INFO",
    },
}


def load_settings() -> Dict[str, Any]:
    """Load settings from ``Config/settings.json``, filling defaults."""
    merged = json.loads(json.dumps(DEFAULT_SETTINGS))  # deep copy
    path = config_path()
    if path.exists():
        try:
            user = json.loads(path.read_text(encoding="utf-8"))
            _deep_update(merged, user)
        except (json.JSONDecodeError, OSError):
            pass
    return merged


def atomic_write_text(path: Path, text: str) -> None:
    """v1.1.15 (round-10): crash-safe file write — write to a temp file
    in the SAME directory, fsync, then os.replace (atomic on POSIX and
    Windows). A crash mid-write can never leave a truncated/half file
    that a later load would silently accept as valid; a FAILED write
    (e.g. disk full at the replace) removes the temp file before
    propagating the error — the previous file stays intact and no
    half-written artifact is left behind."""
    import os as _os
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{_os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            _os.fsync(f.fileno())
        _os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def save_settings(settings: Dict[str, Any]) -> None:
    atomic_write_text(config_path(),
                     json.dumps(settings, indent=2, ensure_ascii=False))


def _deep_update(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_update(base[k], v)
        else:
            base[k] = v
    return base


def ensure_layout() -> None:
    """Create every directory the application expects."""
    for name in (
        "Config", "Engine", "Models", "Knowledge", "Documents",
        "Sessions", "Temp", "Reports", "Logs",
    ):
        app_dir(name)
    ensure_data_layout()


# ---------------------------------------------------------------------------
# Dataset directory configuration
# ---------------------------------------------------------------------------
# The dataset root is configurable via the EDS_DATA_DIR environment variable
# so the user can point at their existing datasets WITHOUT editing source.
# Default: <PROJECT_ROOT>/data  (i.e. .../ElectronicsDiagnostic/data).
DATA_DIR_ENV = "EDS_DATA_DIR"


def data_root() -> Path:
    """Return the configured data root.

    Resolution order:
      1. ``$EDS_DATA_DIR`` environment variable.
      2. ``<app_root>/data``.
    """
    env = os.environ.get(DATA_DIR_ENV, "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return app_root() / "data"


def dataset_raw_dir() -> Path:
    """Where the user places their existing dataset files/folders."""
    return data_root() / "datasets" / "raw"


def indexes_dir() -> Path:
    return data_root() / "indexes"


def runtime_dir() -> Path:
    return data_root() / "runtime"


def ensure_data_layout() -> None:
    """Create the canonical dataset directory tree (empty placeholders).

    Datasets themselves are NEVER packaged or created here — only the
    directory structure the user drops their files into.
    """
    for p in (dataset_raw_dir(), indexes_dir(), runtime_dir()):
        p.mkdir(parents=True, exist_ok=True)
    # A README so the user knows where datasets go.
    readme = dataset_raw_dir() / "README.txt"
    if not readme.exists():
        try:
            readme.write_text(_DATASET_README, encoding="utf-8")
        except OSError:
            pass


_DATASET_README = (
    "EDS dataset directory\n"
    "======================\n\n"
    "Place your EXISTING dataset files and folders HERE, in this directory:\n\n"
    "    <EDS_PROJECT_ROOT>/data/datasets/raw/\n\n"
    "The application scans this directory (recursively) when you run a dataset\n"
    "index. Original files are never modified or deleted.\n\n"
    "To use a different location, set the EDS_DATA_DIR environment variable\n"
    "to point at your dataset root (its 'datasets/raw' subfolder is used).\n"
)
