#!/usr/bin/env python3
"""Package the EDS source into a clean ZIP.

Includes all source, engines, integration code, tests, docs, dataset loader,
dataset-directory placeholder, build/launch scripts and lockfiles.

EXCLUDES (per the integration spec): actual datasets, generated indexes,
runtime caches, log files, virtual environments, node_modules, build
artifacts, the populated SQLite DB, model weights, local settings/secrets,
__pycache__, and .git.

Usage:
    python scripts/package_source.py [output.zip]
Default output: ./ElectronicsDiagnosticSuite_Offline_Source.zip
"""
from __future__ import annotations

import fnmatch
import hashlib
import os
import sys
import zipfile
from pathlib import Path


# Repo root = parent of this script's ElectronicsDiagnostic/ directory.
ROOT = Path(__file__).resolve().parents[2]

# Directory/file basename patterns to always exclude.
EXCLUDE_DIRS = {
    ".git", "__pycache__", ".pytest_cache", ".venv", "venv", "env",
    "node_modules", "dist", "build", ".eggs", ".idea", ".vscode",
    "htmlcov", ".mypy_cache", ".tox",
}
EXCLUDE_FILE_GLOBS = [
    "*.pyc", "*.pyo", "*.pyd", "*.egg-info", "*.spec.bak",
    "*.gguf", "*.exe", "*.dll", "*.so",
    "eda.sqlite3", "eda.sqlite3-shm", "eda.sqlite3-wal",
    "app_state.json", "settings.json",
    ".DS_Store", "*.swp", ".coverage",
]
# Specific path patterns (relative to ROOT, forward slashes) to exclude,
# but keep the directory placeholders/READMEs.
EXCLUDE_PATH_GLOBS = [
    "*/data/datasets/raw/*",        # user datasets never packaged
    "*/data/indexes/*",
    "*/data/runtime/*",
    "*/Logs/*", "*/Temp/*", "*/Reports/*", "*/Sessions/*",
    "*/Models/*",                    # model weights
    "*/Engine/llama-*", "*/Engine/main", "*/Engine/server*",
]
# Files to ALWAYS keep even inside excluded dirs.
KEEP_FILES = {"README.txt"}


def _excluded(path: Path) -> bool:
    rel = path.relative_to(ROOT).as_posix()
    name = path.name
    # Keep explicit placeholders.
    if name in KEEP_FILES:
        return False
    for pat in EXCLUDE_FILE_GLOBS:
        if fnmatch.fnmatch(name, pat):
            return True
    for pat in EXCLUDE_PATH_GLOBS:
        if fnmatch.fnmatch(rel, pat):
            return True
    return False


def _walk():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dp = Path(dirpath)
        # prune excluded dirs in-place
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS
                       and not d.endswith(".egg-info")]
        for fn in filenames:
            p = dp / fn
            if _excluded(p):
                continue
            yield p


def build(out: Path) -> Path:
    if out.exists():
        out.unlink()
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in _walk():
            arc = p.relative_to(ROOT).as_posix()
            z.write(p, arc)
            n += 1
    return out, n


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else (
        ROOT / "ElectronicsDiagnosticSuite_Offline_Source.zip")
    out, n = build(out)
    size = out.stat().st_size
    digest = sha256(out)
    print(f"ZIP:   {out}")
    print(f"files: {n}")
    print(f"size:  {size:,} bytes ({size/1024/1024:.1f} MB)")
    print(f"sha256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
