# Dataset Setup

This document explains how to make your **existing local datasets** available
to EDS after you extract the source package. You do **not** need to edit any
Python source code to configure the dataset path.

---

## 1. Where to extract the project

Extract `ElectronicsDiagnosticSuite_Offline_Source.zip` anywhere. The
application root is the `ElectronicsDiagnostic/` folder (the one containing
`src/`, `run.sh`, `run.bat`, `pyproject.toml`). Call that `<PROJECT_ROOT>`.

## 2. Where to place your existing datasets

The canonical default dataset directory is:

```
<PROJECT_ROOT>/data/datasets/raw/
```

This directory already exists (with a `README.txt` placeholder). Copy your
existing dataset files and folders **into it**. Preserve your own filenames
and folder organization — the indexer scans recursively and never modifies or
deletes originals.

```
ElectronicsDiagnostic/
└── data/
    ├── datasets/
    │   └── raw/
    │       ├── README.txt          ← already here
    │       └── <YOUR DATASETS GO HERE>
    ├── indexes/                    ← generated manifest + index (do not edit)
    └── runtime/                    ← runtime caches (generated)
```

## 3. Supported dataset formats

The catalog detects format by file extension:

| Category | Extensions |
|---|---|
| Documents | `.pdf` `.epub` `.html` `.htm` `.md` `.markdown` `.txt` `.csv` `.tsv` `.json` `.xml` `.yaml` `.yml` `.docx` |
| Firmware | `.bin` `.rom` `.fd` `.ima` `.fw` `.spi` `.hex` |
| Boardview | `.asc` `.brd2` `.bvr` |
| Images (schematics / board photos) | `.png` `.jpg` `.jpeg` `.gif` `.bmp` `.webp` `.svg` |

Unsupported formats are **reported**, not silently dropped.

## 4. How dataset scanning works

`dataset index` (or the **Dataset Manager** TUI screen → `index`) walks
`data/datasets/raw/` recursively, skipping `README.txt`/`manifest.json`. For
each file it records: relative path, absolute path, size, SHA-256, detected
format, and status (`indexed` / `unsupported` / `failed` / `duplicate`).
Duplicates are detected by SHA-256.

## 5. How indexing works

Indexing is **incremental**: a file whose SHA-256 and size are unchanged since
the last index is not reprocessed. Use `dataset reindex` (force) to recompute
every hash. The result is written to `data/indexes/dataset_manifest.json`.

Indexing catalogs reference material only — it does **not** auto-ingest
case-specific files into the shared knowledge base. Board-specific
schematics/firmware/attachments belong in case storage.

## 6. How to rebuild indexes

From the REPL/TUI: `dataset reindex`. From code:

```python
from eda import dataset_manager as DM
DM.index(force=True)
```

The manifest is always at `data/indexes/dataset_manifest.json`; delete it to
force a full rebuild on the next `index`.

## 7. How to change the dataset directory

Set the **`EDS_DATA_DIR`** environment variable to point at your dataset root.
The app then reads from `$EDS_DATA_DIR/datasets/raw/`.

- **Linux / macOS:** `export EDS_DATA_DIR=/path/to/your/data`
- **Windows (cmd):** `set EDS_DATA_DIR=D:\your\data`
- **Windows (persistent):** `setx EDS_DATA_DIR "D:\your\data"`

No source-code change is required. The default (when the variable is unset) is
`<PROJECT_ROOT>/data`.

## 8. How to verify successful dataset loading

Run `dataset status` (or open the **Dataset Manager** screen). It reports, with
no fabricated counts:

- dataset directory
- whether `EDS_DATA_DIR` is set
- sources detected
- indexed / failed / unsupported / duplicates
- last indexing time
- dataset version

If no dataset is present, every count is `0`, `last index` is empty, and the
application still starts and runs on its built-in engines and records.

## 9. Troubleshooting missing datasets

- **`sources detected: 0`** — your files are not under `data/datasets/raw/`
  (or under `$EDS_DATA_DIR/datasets/raw/`). Check the directory path printed
  by `dataset status`.
- **`unsupported` count > 0** — those files have extensions not in the
  supported list (section 3). Convert or rename them, or ignore (they are
  cataloged but not indexed).
- **`failed` count > 0** — a file could not be read/hashed (permissions,
  broken symlink). The error is recorded per file in the manifest.
- **Counts unchanged after adding files** — run `dataset reindex` (the
  indexer skips files whose hash is unchanged; new files are always picked
  up, but a force reindex is the clean reset).
- **Wrong directory** — `EDS_DATA_DIR` is set but points at the wrong root.
  The app uses `$EDS_DATA_DIR/datasets/raw/`. `dataset status` prints both
  the resolved directory and the env var value.

---

## Quick start (after extraction)

```
cd ElectronicsDiagnostic
# (optional) point at your dataset root:
export EDS_DATA_DIR=/path/to/your/data        # Linux/macOS
#   set EDS_DATA_DIR=D:\your\data             # Windows

pip install -e .                               # or: PYTHONPATH=src python -m eda
python -m eda dataset index
python -m eda dataset status
python -m eda tui                              # launch the integrated terminal UI
```

The exact default location:

```
<EDS_PROJECT_ROOT>/data/datasets/raw/
```
