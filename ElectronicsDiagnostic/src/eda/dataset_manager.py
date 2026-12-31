"""Dataset directory manager — catalog and index the user's local datasets.

The user already possesses their datasets locally. This module catalogs what
is present under the configured dataset root (``<PROJECT_ROOT>/data/datasets/
raw/`` by default, overridable via ``$EDS_DATA_DIR``) WITHOUT modifying or
deleting any source file, and WITHOUT auto-ingesting case-specific material
into the shared knowledge base.

It produces:

* a ``manifest.json`` recording every detected source file: relative path,
  absolute path, size, SHA-256, detected format, and status
  (indexed / unsupported / failed / duplicate);
* honest status counts: sources detected, indexed, failed, unsupported,
  duplicates, last indexing time, dataset version where available.

Rules:

* Never fabricate counts. If no dataset is present, status reports zero
  sources and the application still starts and runs on its built-in engines.
* Incremental: a file whose hash is unchanged since the last index is not
  reprocessed.
* Duplicate detection by SHA-256.
* Unsupported formats are reported, not silently dropped.
* Board-specific / case-specific attachments are NOT ingested here — they
  live in case storage. This catalog is reference material only.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config


# Supported dataset formats (best-effort by extension).
SUPPORTED_FORMATS = {
    "pdf", "epub", "html", "htm", "md", "markdown", "txt", "csv", "tsv",
    "json", "xml", "yaml", "yml",
    # datasheets / board / firmware
    "docx", "bin", "rom", "fd", "ima", "fw", "spi", "hex",
    "asc", "brd2", "bvr",
    # images (schematics / board photos)
    "png", "jpg", "jpeg", "gif", "bmp", "webp", "svg",
}

MANIFEST_VERSION = "1.0"


def _manifest_path() -> Path:
    return config.indexes_dir() / "dataset_manifest.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


@dataclass
class SourceEntry:
    rel_path: str
    abs_path: str
    size: int
    sha256: str
    format: str
    status: str            # indexed / unsupported / failed / duplicate
    indexed_at: str
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__


@dataclass
class DatasetStatus:
    directory: str
    exists: bool
    raw_file_count: int = 0
    sources_detected: int = 0
    indexed: int = 0
    failed: int = 0
    unsupported: int = 0
    duplicates: int = 0
    last_index_time: str = ""
    dataset_version: str = ""
    ed_data_dir_env: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__


def _prev_manifest() -> Optional[Dict[str, Any]]:
    p = _manifest_path()
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _walk_raw() -> List[Path]:
    raw = config.dataset_raw_dir()
    if not raw.exists():
        return []
    out = []
    for root, _dirs, files in os.walk(raw):
        for fn in files:
            if fn in ("README.txt", "manifest.json"):
                continue
            out.append(Path(root) / fn)
    return sorted(out)


def index(force: bool = False) -> Dict[str, Any]:
    """Scan and index the dataset directory. Returns the new manifest.

    ``force=True`` recomputes every hash; otherwise unchanged files (same
    hash as the previous manifest) are skipped.
    """
    raw = config.dataset_raw_dir()
    prev = _prev_manifest() or {}
    prev_by_path = {s["rel_path"]: s for s in prev.get("sources", [])}

    sources: List[SourceEntry] = []
    seen_hashes: Dict[str, str] = {}     # hash -> rel_path (first seen)
    counts = {"indexed": 0, "failed": 0, "unsupported": 0, "duplicates": 0}

    files = _walk_raw()
    for p in files:
        try:
            rel = str(p.relative_to(raw)).replace("\\", "/")
        except ValueError:
            rel = p.name
        ext = p.suffix.lower().lstrip(".")
        fmt = ext or "unknown"
        size = p.stat().st_size if p.exists() else 0
        status = "indexed"
        error = ""
        sha = ""
        try:
            old = prev_by_path.get(rel)
            if (not force and old and old.get("size") == size
                    and old.get("sha256") and old.get("status") == "indexed"):
                sha = old["sha256"]
            else:
                sha = _sha256(p)
        except OSError as e:
            status = "failed"
            error = f"hash error: {e}"
            counts["failed"] += 1
            sources.append(SourceEntry(rel, str(p), size, "", fmt, status,
                                        _now_iso(), error))
            continue
        # Duplicate detection (only for successfully hashed files).
        if sha in seen_hashes:
            status = "duplicate"
            error = f"same content as {seen_hashes[sha]}"
            counts["duplicates"] += 1
        elif fmt not in SUPPORTED_FORMATS:
            status = "unsupported"
            error = f"format '{fmt}' not supported"
            counts["unsupported"] += 1
        else:
            counts["indexed"] += 1
            seen_hashes[sha] = rel
        sources.append(SourceEntry(rel, str(p), size, sha, fmt, status,
                                    _now_iso(), error))

    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "generated_at": _now_iso(),
        "dataset_dir": str(raw),
        "ed_data_dir_env": os.environ.get(config.DATA_DIR_ENV, ""),
        "sources": [s.to_dict() for s in sources],
        "summary": {
            "raw_file_count": len(files),
            "sources_detected": len(sources),
            **counts,
        },
    }
    mp = _manifest_path()
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                  encoding="utf-8")
    return manifest


def status() -> DatasetStatus:
    """Return an honest snapshot of dataset availability.

    Never fabricates: if there is no manifest yet, every count is zero and
    ``last_index_time`` is empty.
    """
    raw = config.dataset_raw_dir()
    prev = _prev_manifest()
    if prev is None:
        files = _walk_raw()
        return DatasetStatus(
            directory=str(raw), exists=raw.exists(),
            raw_file_count=len(files), sources_detected=len(files),
            ed_data_dir_env=os.environ.get(config.DATA_DIR_ENV, ""),
        )
    summary = prev.get("summary", {})
    return DatasetStatus(
        directory=str(raw), exists=raw.exists(),
        raw_file_count=summary.get("raw_file_count", 0),
        sources_detected=summary.get("sources_detected", 0),
        indexed=summary.get("indexed", 0),
        failed=summary.get("failed", 0),
        unsupported=summary.get("unsupported", 0),
        duplicates=summary.get("duplicates", 0),
        last_index_time=prev.get("generated_at", ""),
        dataset_version=prev.get("manifest_version", ""),
        ed_data_dir_env=os.environ.get(config.DATA_DIR_ENV, ""),
    )


def manifest() -> Dict[str, Any]:
    """Return the current manifest (or an empty one if none indexed yet)."""
    m = _prev_manifest()
    if m is None:
        return {"manifest_version": MANIFEST_VERSION,
                "generated_at": "", "dataset_dir": str(config.dataset_raw_dir()),
                "sources": [], "summary": {}}
    return m


def sources_by_format() -> Dict[str, List[Dict[str, Any]]]:
    """Group indexed sources by format (for the Dataset Manager screen)."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for s in manifest().get("sources", []):
        if s.get("status") == "indexed":
            out.setdefault(s.get("format", "unknown"), []).append(s)
    return out
