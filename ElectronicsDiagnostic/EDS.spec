# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Electronics Diagnostic Suite — one file.

Build:  pyinstaller EDS.spec
Output: dist/EDS  (a single self-contained executable)

Bundled read-only resources (read from _MEIPASS at runtime via
config.resource_path): vendor/faultfinder/* and Knowledge/*.json.
User data (the SQLite DB, reports, models, runtime) is written next to
the executable (config.app_root = parent of the EXE), so it survives
across runs.
"""
from PyInstaller.building.build_main import Analysis
from PyInstaller.building.api import EXE, PYZ

datas = [
    # (source, dest_dir_inside_bundle)  — read-only resources → _MEIPASS
    ('vendor/faultfinder', 'vendor/faultfinder'),
    ('Knowledge', 'Knowledge'),
]

hiddenimports = [
    # reached only through string dispatch / lazy import; make sure they
    # are pulled in
    'eda.tools.canifol', 'eda.tools.ltspice', 'eda.tools.qucs_s',
    'eda.tools.trace', 'eda.tools.bvsense', 'eda.tools.deadboard',
    'eda.tools.chiphippo', 'eda.tools.faultfinder',
    'eda.tools.repair_scenario',
    'eda.edaff.en', 'eda.edaff.net', 'eda.edaff.sim', 'eda.edaff.library',
    'eda.edaff.model', 'eda.edaff.faults', 'eda.edaff.meter',
    'eda.edaff.game', 'eda.edaff.pcb',
    'sqlite3', 'json', 'csv', 'xml.etree.ElementTree',
]

a = Analysis(
    ['scripts/eds_launcher.py'],
    pathex=['src'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # heavy optional deps the TUI does not need at runtime
        'matplotlib', 'tkinter', 'PySide6', 'PyQt5', 'PyQt6',
        'IPython', 'notebook', 'jupyter', 'pandas',
    ],
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name='EDS',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,           # UPX breaks rich/curses on some glibcs
    runtime_tmpdir=None,
    console=True,        # TUI needs a terminal
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

