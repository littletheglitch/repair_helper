"""Terminal-native EDS interface — a retro DOS/BBS-style full-screen TUI.

The UI is intentionally implemented with ANSI colors and Unicode box-drawing
characters only: no webview, no GUI toolkit, no runtime dependency and no
network access.  The default ``classic`` theme is a DOS/BBS-console look
(double-line frames ╔═╗, cyan borders, yellow titles, inverse-video status
bar); ``neon`` (CRT cyberpunk) and ``modern`` (single-line engineering
console) are one keystroke away (``theme`` command).

Interaction model (see :mod:`eda.registry` for the single source of truth):

* NAV mode (default) — TAB/⇧TAB cycle screens, 1-9/0/a jump, arrows/PgUp/
  PgDn scroll, F1 or ? opens the help overlay, ``/`` or ``:`` opens the
  command bar.
* CMD mode — a full command line (``measure VIN=19.4V``, ``repair bench``,
  …) with TAB completion and ↑↓ history; ESC returns to NAV.

All renderers are read-only and defensive.  A missing optional table, empty
library or absent dataset is shown as an empty state; no fictional counters or
measurements are presented.
"""
from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
import sys
import time
import unicodedata
import textwrap
from typing import Callable, Dict, List, Optional, Tuple

from . import config
from . import case_management as CM
from . import engine_registry as ER
from . import measurements as M
from . import sessions
from . import dataset_manager as DM
from . import reporting
from . import integration as INT
from . import database
from . import diagnostic_advisor as DA
from . import symptom_parser as SP
from . import conversation as CV
from . import engine_selector as ES
from . import built_in_knowledge as BK
from . import text_analyzer as TX
from . import tools as TOOLS
from . import registry


# ---------------------------------------------------------------------------
# Terminal capabilities and visual system
# ---------------------------------------------------------------------------
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _enable_windows_ansi() -> None:
    """Enable VT output on supported Windows consoles without extra packages."""
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


_enable_windows_ansi()
_USE_COLOR = bool(getattr(sys.stdout, "isatty", lambda: False)()) and not os.environ.get("NO_COLOR")


class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    CYAN = "\033[38;5;45m"
    CYAN_B = "\033[1;38;5;51m"
    GREEN = "\033[38;5;46m"
    GREEN_B = "\033[1;38;5;82m"
    AMBER = "\033[38;5;214m"
    RED = "\033[38;5;203m"
    PURPLE = "\033[38;5;141m"
    BLUE = "\033[38;5;75m"
    WHITE = "\033[38;5;252m"
    MUTED = "\033[38;5;244m"
    DARK = "\033[38;5;240m"
    BG_CYAN = "\033[48;5;45;38;5;16m"
    BG_ACTIVE = "\033[48;5;23;38;5;87m"
    BG_DARK = "\033[48;5;234m"


def _paint(text: object, *codes: str) -> str:
    value = str(text)
    if not _USE_COLOR or not codes:
        return value
    return "".join(codes) + value + C.RESET


def _char_width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def _visible_width(text: str) -> int:
    clean = _ANSI_RE.sub("", str(text))
    return sum(_char_width(ch) for ch in clean)


def _clip_ansi(text: str, width: int) -> str:
    """Clip a possibly colored string by terminal cells, preserving ANSI tokens."""
    if width <= 0:
        return ""
    out: List[str] = []
    visible = 0
    i = 0
    while i < len(text):
        if text[i] == "\x1b":
            match = _ANSI_RE.match(text, i)
            if match:
                out.append(match.group(0))
                i = match.end()
                continue
        ch = text[i]
        cw = _char_width(ch)
        if visible + cw > width:
            break
        out.append(ch)
        visible += cw
        i += 1
    if "\x1b[" in "".join(out):
        out.append(C.RESET)
    return "".join(out)


def _fit(text: object, width: int, align: str = "left") -> str:
    value = str(text).replace("\r", " ").replace("\n", " ")
    clipped = _clip_ansi(value, width)
    used = _visible_width(clipped)
    pad = max(0, width - used)
    if align == "right":
        return " " * pad + clipped
    if align == "center":
        left = pad // 2
        return " " * left + clipped + " " * (pad - left)
    return clipped + " " * pad


def _term_size() -> Tuple[int, int]:
    try:
        size = shutil.get_terminal_size((150, 42))
        return max(84, size.columns), max(24, size.lines)
    except Exception:
        return 150, 42


# ---------------------------------------------------------------------------
# Themes — classic (default) / neon / modern
# ---------------------------------------------------------------------------
# classic : DOS/BBS console — double-line frames (╔═╗), cyan borders, bright
#           yellow titles, white text on black, inverse-video status bar.
# neon    : CRT cyberpunk — magenta/cyan/lime on pure black (the old
#           ``retro`` mode; the ``retro`` command still toggles it).
# modern  : the original engineering-console look — single-line borders.
#
# A theme is applied by mutating the ``C`` palette attributes and the box
# glyphs in place: every renderer reads them at call time, so the next draw
# picks up the theme. ``registry.STATUS_HINTS`` carries the per-mode key
# hints rendered into the status bar.
_H = "═"
_V = "║"
_TL, _TR, _BL, _BR = "╔", "╗", "╚", "╝"
_THEME = "classic"
_RETRO = False  # True while the neon theme is active (compat flag)

_THEME_PALETTES: Dict[str, Dict[str, str]] = {
    "modern": {
        "CYAN": "\033[38;5;45m", "CYAN_B": "\033[1;38;5;51m",
        "GREEN": "\033[38;5;46m", "GREEN_B": "\033[1;38;5;82m",
        "AMBER": "\033[38;5;214m", "RED": "\033[38;5;203m",
        "PURPLE": "\033[38;5;141m", "BLUE": "\033[38;5;75m",
        "WHITE": "\033[38;5;252m", "MUTED": "\033[38;5;244m",
        "DARK": "\033[38;5;240m",
        "BG_CYAN": "\033[48;5;45;38;5;16m",
        "BG_ACTIVE": "\033[48;5;23;38;5;87m",
        "BG_DARK": "\033[48;5;234m",
    },
    "classic": {
        # DOS/BBS console: cyan frames, bright yellow titles/accents,
        # pure white body text, magenta highlights.
        "CYAN": "\033[38;5;44m", "CYAN_B": "\033[1;38;5;51m",
        "GREEN": "\033[38;5;40m", "GREEN_B": "\033[1;38;5;46m",
        "AMBER": "\033[38;5;226m", "RED": "\033[38;5;196m",
        "PURPLE": "\033[38;5;201m", "BLUE": "\033[38;5;117m",
        "WHITE": "\033[38;5;15m", "MUTED": "\033[38;5;244m",
        "DARK": "\033[38;5;238m",
        "BG_CYAN": "\033[48;5;44;38;5;16m",      # status bar: black on cyan
        "BG_ACTIVE": "\033[48;5;238;38;5;226m",  # focus row: yellow on gray
        "BG_DARK": "\033[48;5;234m",
    },
    "neon": {
        "CYAN": "\033[38;5;51m", "CYAN_B": "\033[1;38;5;51m",
        "GREEN": "\033[38;5;46m", "GREEN_B": "\033[1;38;5;46m",
        "AMBER": "\033[38;5;227m", "RED": "\033[38;5;198m",
        "PURPLE": "\033[38;5;201m", "BLUE": "\033[38;5;45m",
        "WHITE": "\033[38;5;255m", "MUTED": "\033[38;5;91m",
        "DARK": "\033[38;5;54m",
        "BG_CYAN": "\033[48;5;51;38;5;16m",
        "BG_ACTIVE": "\033[48;5;53;38;5;201m",
        "BG_DARK": "\033[48;5;16m",
    },
}

_THEME_BORDERS: Dict[str, Tuple[str, str, str, str, str, str]] = {
    "modern": ("─", "│", "┌", "┐", "└", "┘"),   # single-line frames
    "classic": ("═", "║", "╔", "╗", "╚", "╝"),  # double-line frames
    "neon": ("═", "║", "╔", "╗", "╚", "╝"),    # double-line frames
}

THEMES = tuple(_THEME_PALETTES)  # ("modern", "classic", "neon")


def theme() -> str:
    return _THEME


def _set_theme(name: str) -> str:
    """Install a theme by name. Returns a human-readable confirmation."""
    global _THEME, _RETRO, _H, _V, _TL, _TR, _BL, _BR
    n = (name or "").strip().lower()
    if n not in _THEME_PALETTES:
        return f"unknown theme: {name}  (themes: {', '.join(THEMES)})"
    _THEME = n
    _RETRO = (n == "neon")
    for k, v in _THEME_PALETTES[n].items():
        setattr(C, k, v)
    _H, _V, _TL, _TR, _BL, _BR = _THEME_BORDERS[n]
    return f"theme set: {n}"


def _set_retro(on: bool) -> str:
    """Toggle the neon/CRT theme (compat with the ``retro`` command)."""
    if on:
        _set_theme("neon")
        return "RETRO MODE ON ▓ neon/cyberpunk palette + CRT double-line borders"
    _set_theme("classic")
    return "retro mode off ▓ classic DOS/BBS theme restored"


# Boot into the retro classic theme (the intended default look).
_set_theme("classic")


def _panel(title: str, lines: List[str], width: int, accent: str = C.CYAN,
           height: Optional[int] = None) -> List[str]:
    width = max(12, width)
    title_txt = f" {title.strip()} "
    title_txt = _clip_ansi(title_txt, max(1, width - 4))
    top_left = _paint(_TL + _H, accent)
    title_col = _paint(title_txt, C.BOLD, accent)
    remaining = max(0, width - 3 - _visible_width(title_txt))
    top = top_left + title_col + _paint(_H * remaining + _TR, accent)
    inner = max(0, width - 2)
    body = list(lines)
    if height is not None:
        body = body[:max(0, height - 2)]
        body += [""] * max(0, height - 2 - len(body))
    result = [top]
    result.extend(_paint(_V, accent) + _fit(line, inner) + _paint(_V, accent)
                  for line in body)
    result.append(_paint(_BL + _H * (width - 2) + _BR, accent))
    return result


def _hstack(*panels: List[str], gap: int = 1) -> List[str]:
    if not panels:
        return []
    heights = [len(p) for p in panels]
    max_h = max(heights)
    widths = [max((_visible_width(line) for line in p), default=0) for p in panels]
    rows: List[str] = []
    for i in range(max_h):
        chunks = []
        for p, w in zip(panels, widths):
            line = p[i] if i < len(p) else ""
            chunks.append(_fit(line, w))
        rows.append((" " * gap).join(chunks))
    return rows


def _vstack(*blocks: List[str]) -> List[str]:
    result: List[str] = []
    for i, block in enumerate(blocks):
        if i:
            result.append("")
        result.extend(block)
    return result


def _bar(value: float, width: int = 16, color: str = C.GREEN) -> str:
    value = max(0.0, min(100.0, float(value)))
    filled = int(round(width * value / 100.0))
    return _paint("█" * filled, color) + _paint("░" * (width - filled), C.DARK)


def _safe_count(sql: str, params: tuple = ()) -> int:
    try:
        row = database.query_one(sql, params)
        return int(row["n"]) if row else 0
    except Exception:
        return 0


def _active_case() -> Optional[CM.Case]:
    try:
        return CM.get_active_case()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Shared navigation and shell
# ---------------------------------------------------------------------------
# The screen list lives in ``registry`` (single source of truth); the name is
# re-exported here because screens, renderers and tests address it via
# ``tui.SCREENS``.
SCREENS = registry.SCREENS

# Studies reader selection is intentionally session-local UI state; reading
# progress, bookmarks and notes remain in the persistent learning database.
_STUDY_QUERY = ""
_STUDY_SELECTED_ID: Optional[int] = None

# Cached diagnostic advice (set by the `diagnose` command, read by the
# diagnosis screen). Kept case-scoped so a redraw never re-runs the engines.
_LAST_ADVICE: Optional["DA.DiagnosticAdvice"] = None


def _header(width: int) -> str:
    """One-line banner (modern theme; classic/neon use the frame title)."""
    ac = _active_case()
    case = f"CASE #{ac.id} · {ac.case_status.upper()}" if ac else "NO ACTIVE CASE"
    left = _paint(" EDS ", C.BOLD, C.CYAN_B) + _paint("// ELECTRONICS DIAGNOSTIC SUITE ", C.WHITE)
    version = _paint(f"v{config.APP_VERSION}", C.GREEN_B)
    right = _paint("● OFFLINE", C.GREEN_B) + _paint(f"  │  {case}  │  {time.strftime('%H:%M:%S')} ", C.MUTED)
    gap = max(0, width - _visible_width(left + version) - _visible_width(right))
    return _fit(left + version + " " * gap + right, width)


def _frame_title(width: int) -> str:
    """Outer top border with the app title embedded: ╔═╡ TITLE ╞═══╗."""
    ac = _active_case()
    case = f"CASE #{ac.id} · {ac.case_status.upper()}" if ac else "NO ACTIVE CASE"
    left = f" ▓▒░ EDS ░▒▓  ELECTRONICS DIAGNOSTIC SUITE  v{config.APP_VERSION} "
    right = f" {case} │ ●OFFLINE │ {time.strftime('%H:%M:%S')} "
    span = max(1, width - 6)               # room inside TL H ╡ … ╞ H TR
    left = _clip_ansi(left, span)
    span -= _visible_width(left)
    right = _clip_ansi(right, max(0, span))
    span -= _visible_width(right)
    return (_paint(_TL + _H + "╡", C.CYAN)
            + _paint(left, C.BOLD, C.AMBER)
            + _paint(_H * max(0, span), C.CYAN)
            + _paint(right, C.GREEN_B if "CASE" in right else C.MUTED)
            + _paint("╞" + _H + _TR, C.CYAN))


def _frame_body_line(line: str, width: int) -> str:
    """One content row inside the outer frame: ║ padded content ║."""
    inner = max(8, width - 4)
    return _paint(_V, C.CYAN) + " " + _fit(line, inner) + " " + _paint(_V, C.CYAN)


def _status_row(text: str, width: int) -> str:
    """Inverse-video status bar row inside the frame (the key hints)."""
    inner = max(8, width - 4)
    bar = _paint(_fit(text, inner), C.BG_CYAN)
    return _paint(_V, C.CYAN) + " " + bar + " " + _paint(_V, C.CYAN)


def _frame_bottom(width: int) -> str:
    return _paint(_BL + _H * max(0, width - 2) + _BR, C.CYAN)


def _sidebar(selected: str, width: int) -> List[str]:
    hotkeys = {v: k for k, v in registry.screen_hotkeys().items()}
    entries = []
    for key, label in SCREENS:
        num = hotkeys.get(key, "·")
        if key == selected:
            entries.append(_paint(f"▶ [{num}] {label}", C.CYAN_B, C.BOLD))
        else:
            entries.append(_paint(f"  [{num}] {label}", C.WHITE))
    ac = _active_case()
    try:
        desc = ER.descriptors()
        available = sum(1 for d in desc if d.status == "available")
        engine_line = f"{available}/{len(desc)} engines"
    except Exception:
        engine_line = "engine status n/a"
    try:
        ds = DM.status()
        ds_line = f"{ds.sources_detected} dataset sources"
    except Exception:
        ds_line = "dataset status n/a"
    lines = [
        _paint(" EDS // CONTROL", C.CYAN_B, C.BOLD),
        _paint("─" * max(3, width - 4), C.DARK),
        *entries,
        "",
        _paint("ACTIVE WORKSPACE", C.GREEN_B, C.BOLD),
        _paint(f"#{ac.id} {ac.title}" if ac else "No active repair", C.WHITE if ac else C.AMBER),
        _paint(ac.case_status if ac else "Create or open a case", C.MUTED),
        "",
        _paint("LOCAL SYSTEM", C.GREEN_B, C.BOLD),
        _paint(engine_line, C.MUTED),
        _paint(ds_line, C.MUTED),
        "",
        _paint("KEYS", C.GREEN_B, C.BOLD),
        _paint("F1  Help overlay", C.MUTED),
        _paint("/   Command bar", C.MUTED),
        _paint("TAB/⇧TAB  Screens", C.MUTED),
        _paint("↑↓  Scroll", C.MUTED),
        _paint("d   Diagnose case", C.MUTED),
        _paint("n   New case", C.MUTED),
        _paint("q   Quit", C.MUTED),
    ]
    return _panel("NAVIGATION", lines, width, C.CYAN)


def _shell_parts(screen: str, workspace: List[str], width: int = 0,
                 mode: str = "nav") -> Dict[str, object]:
    """Build the chrome around a workspace render, as separate parts.

    classic/neon wrap everything in the outer double-line frame (title in
    the top border, inverse status bar above the bottom border); modern
    keeps the original header/separator/footer layout. The parts let the
    interactive loop scroll the body inside a fixed-height viewport.
    """
    width = width or _term_size()[0]
    width = max(96, width)
    side_w = 23
    gap = 1
    if _THEME == "modern":
        main_w = max(68, width - side_w - gap)
        side = _sidebar(screen, side_w)
        body = _hstack(side, workspace, gap=gap)
        footer_text = (
            " TAB/SHIFT-TAB navigate   / command   F1 help   d diagnose   "
            "n new case   retro theme   r refresh   q quit   "
            "│  MEASURE · ANALYZE · VALIDATE · REPAIR "
        )
        return {"title": _header(width),
                "sep": _paint("─" * width, C.CYAN),
                "body": body,
                "footer": _paint(_fit(footer_text, width), C.CYAN),
                "mode": mode, "framed": False}
    # classic / neon — the outer double-line frame
    inner = width - 4
    main_w = max(64, inner - side_w - gap)
    side = _sidebar(screen, side_w)
    body = _hstack(side, workspace, gap=gap)
    hints = registry.STATUS_HINTS.get(mode, registry.STATUS_HINTS["nav"])
    return {"title": _frame_title(width),
            "body": [_frame_body_line(ln, width) for ln in body],
            "status": _status_row(hints, width),
            "bottom": _frame_bottom(width),
            "mode": mode, "framed": True}


def _shell(screen: str, workspace: List[str], width: int = 0,
           mode: str = "nav") -> str:
    """Assemble the full chrome around a workspace render."""
    p = _shell_parts(screen, workspace, width, mode)
    if not p["framed"]:
        return "\n".join([p["title"], p["sep"], *p["body"],
                          p["sep"], p["footer"]])
    return "\n".join([p["title"], *p["body"], p["status"], p["bottom"]])


# ---------------------------------------------------------------------------
# Home dashboard — real local system and repair data
# ---------------------------------------------------------------------------
def _screen_home(width: int) -> List[str]:
    ac = _active_case()
    try:
        ER.register_pack_shims()
        descriptors = ER.descriptors()
    except Exception:
        descriptors = []
    cases = []
    try:
        cases = CM.list_cases(include_archived=False)
    except Exception:
        pass
    try:
        ds = DM.status()
    except Exception:
        ds = None
    facts = _safe_count("SELECT COUNT(*) AS n FROM knowledge_facts")
    documents = _safe_count("SELECT COUNT(*) AS n FROM documents")
    engines_ok = sum(1 for d in descriptors if d.status == "available")
    try:
        disk = shutil.disk_usage(config.app_root())
        free_gb = disk.free / (1024 ** 3)
        disk_percent = (disk.used / disk.total * 100.0) if disk.total else 0.0
        disk_line = f"Free disk   {free_gb:,.1f} GB"
    except Exception:
        disk_percent = 0.0
        disk_line = "Free disk   unavailable"
    try:
        db_bytes = config.db_path().stat().st_size if config.db_path().exists() else 0
        db_mb = db_bytes / (1024 ** 2)
        db_line = f"Local DB    {db_mb:.2f} MB"
    except Exception:
        db_line = "Local DB    unavailable"

    # Theme-aware EDS monogram: double-line in retro, single-line otherwise.
    if _RETRO:
        mono = [_paint(f"{_TL}{_H*12}{_TR}", C.PURPLE, C.BOLD),
                _paint(f"{_V}   E D S    {_V}", C.PURPLE, C.BOLD),
                _paint(f"{_BL}{_H*12}{_BR}", C.PURPLE, C.BOLD)]
    else:
        mono = [_paint(f"{_TL}{_H*12}{_TR}", C.CYAN_B, C.BOLD),
                _paint(f"{_V}   E D S    {_V}", C.CYAN_B, C.BOLD),
                _paint(f"{_BL}{_H*12}{_BR}", C.CYAN_B, C.BOLD)]
    hero_lines = [
        mono[0] + _paint("  EDS // ELECTRONICS DIAGNOSTIC SUITE", C.WHITE, C.BOLD),
        mono[1] + _paint("  OFFLINE REPAIR WORKSTATION / BOARD-LEVEL DIAGNOSTICS", C.MUTED),
        mono[2] + _paint("  Measure  →  Analyze  →  Validate  →  Diagnose  →  Repair", C.CYAN),
        (f"ACTIVE CASE  #{ac.id}  {ac.title}  /  {ac.case_status.upper()}" if ac
         else _paint("NO ACTIVE CASE  /  Start a repair to begin collecting evidence", C.AMBER)),
    ]
    hero = _panel("SYSTEM CONSOLE", hero_lines, width, C.CYAN, height=7)

    engine_percent = (engines_ok / len(descriptors) * 100.0) if descriptors else 0.0
    system_lines = [
        f"Platform     {platform.system()} {platform.release()}",
        f"Python       {platform.python_version()}",
        f"Engines      {_paint(f'{engines_ok}/{len(descriptors)} available', C.GREEN_B if descriptors and engines_ok == len(descriptors) else C.AMBER)}",
        f"Health       {_bar(engine_percent, 18, C.GREEN)} {engine_percent:3.0f}%",
        f"Disk used    {_bar(disk_percent, 18, C.PURPLE)} {disk_percent:3.0f}%",
        f"{disk_line}  ·  {db_line}",
    ]
    system_panel = _panel("SYSTEM OVERVIEW", system_lines, (width - 1) // 2, C.CYAN, height=10)

    recent_lines = []
    if cases:
        for case in cases[:5]:
            current = "▶" if ac and case.id == ac.id else "·"
            status_color = C.GREEN if case.case_status == "Resolved" else C.AMBER
            recent_lines.append(
                f"{_paint(current, C.CYAN)} #{case.id:<4} {_fit(case.title, 28)} "
                f"{_paint(case.case_status.upper(), status_color)}"
            )
    else:
        recent_lines = [_paint("No repair cases recorded yet.", C.MUTED),
                        "Command: new <case title>"]
    recent_panel = _panel("RECENT REPAIR CASES", recent_lines, width - (width - 1) // 2 - 1,
                          C.CYAN, height=10)

    col_w = (width - 2) // 3
    quick = [
        _paint("new <title>  Start case", C.CYAN_B),
        "[2]  Open active case",
        "[4]  Diagnostic engines",
        "[5]  Measurements",
        "[T]  Run next test",
    ]
    quick_panel = _panel("QUICK ACCESS", quick, col_w, C.PURPLE, height=9)

    engine_lines = [
        f"Registered      {len(descriptors)}",
        f"Available       {_paint(str(engines_ok), C.GREEN_B)}",
        f"Unavailable     {_paint(str(max(0, len(descriptors)-engines_ok)), C.AMBER)}",
        f"Availability    {_bar(engine_percent, 15, C.GREEN)} {engine_percent:.0f}%",
        "",
        _paint("Deterministic engines remain usable", C.MUTED),
        _paint("without a local LLM model.", C.MUTED),
    ]
    engine_panel = _panel("ENGINE STATUS", engine_lines, col_w, C.GREEN, height=9)

    ds_lines = [
        f"KB facts       {facts:,}",
        f"Documents      {documents:,}",
        f"Dataset files  {getattr(ds, 'sources_detected', 0) if ds else 0}",
        f"Indexed        {getattr(ds, 'indexed', 0) if ds else 0}",
        _paint("No external dataset required", C.GREEN_B),
    ]
    kb_panel = _panel("KNOWLEDGE / DATA", ds_lines, width - 2 * col_w - 2, C.PURPLE, height=9)

    return _vstack(hero, _hstack(system_panel, recent_panel),
                   _hstack(quick_panel, engine_panel, kb_panel))


# ---------------------------------------------------------------------------
# Open Case — evidence-first technical workspace
# ---------------------------------------------------------------------------
def _next_step_hint(ms, hypotheses, next_tests) -> str:
    """A plain-language 'what to do next' line for the Open Case workspace."""
    if not ms:
        return "record readings — e.g.  measure VIN = 19V @ jack   (then press d)"
    if next_tests:
        t = next_tests[0]
        return f"probe next: {t.get('test', '?')} @ {t.get('where_to_measure', '?')}   (or press d)"
    if not hypotheses:
        return "press d to diagnose the recorded readings"
    return "press d for the full actionable diagnosis"


def _screen_open_case(width: int) -> List[str]:
    ac = _active_case()
    if ac is None:
        cases = []
        try:
            cases = CM.list_cases(include_archived=False)
        except Exception:
            pass
        lines = [
            _paint("NO ACTIVE REPAIR CASE", C.AMBER, C.BOLD),
            "The diagnostic workspace is waiting for a case.",
            "",
            _paint("CREATE", C.GREEN_B, C.BOLD) + "  new <case title> [board model]",
            _paint("OPEN", C.CYAN_B, C.BOLD) + "   open <case id>",
            "",
        ]
        for case in cases[:8]:
            lines.append(f"#{case.id:<4} {case.title}  ·  {case.case_status}")
        return _panel("OPEN CASE // WORKSPACE", lines, width, C.CYAN, height=16)

    device = ac.device
    problem = ac.problem
    try:
        recorded_symptoms = sessions.symptoms(ac.id)
    except Exception:
        recorded_symptoms = []
    symptom_text = (problem.complaint or ", ".join(problem.initial_symptoms)
                    or ", ".join(recorded_symptoms) or "Not recorded")
    try:
        ms = M.list_for(ac.id)
    except Exception:
        ms = []
    try:
        hypotheses = database.query_all(
            "SELECT rank, fault, rationale, supporting, contradicting, confidence "
            "FROM hypotheses WHERE session_id=? ORDER BY rank, id LIMIT 5", (ac.id,))
    except Exception:
        hypotheses = []
    try:
        next_tests = database.query_all(
            "SELECT test, where_to_measure, reference_point, expected, rationale, priority "
            "FROM next_tests WHERE session_id=? ORDER BY priority DESC, id DESC LIMIT 3", (ac.id,))
    except Exception:
        next_tests = []
    try:
        history = ER.execution_history(ac.id, limit=4)
    except Exception:
        history = []
    try:
        timeline = [dict(r) for r in sessions.timeline(ac.id)[-4:]]
    except Exception:
        timeline = []

    hero = _panel(
        f"CASE #{ac.id:04d}  //  {ac.case_status.upper()}  //  {ac.title}",
        [
            f"DEVICE  {device.manufacturer or 'Unknown'} {device.model or ac.title}  |  "
            f"BOARD  {device.board_model or ac.board_model or 'Not recorded'}  "
            f"REV  {device.board_revision or '—'}",
            f"SYMPTOM  {symptom_text}",
            _paint("EVIDENCE → MEASUREMENT VALIDATION → HYPOTHESES → NEXT BEST TEST → REPAIR VERIFICATION", C.CYAN),
            _paint("NEXT STEP: " + _next_step_hint(ms, hypotheses, next_tests), C.GREEN_B, C.BOLD),
        ], width, C.CYAN, height=7)

    half = (width - 1) // 2
    device_lines = [
        f"Category       {device.device_category or '—'}",
        f"Manufacturer   {device.manufacturer or '—'}",
        f"Model          {device.model or ac.title or '—'}",
        f"Board          {device.board_model or ac.board_model or '—'}",
        f"Revision       {device.board_revision or '—'}",
        f"Chipset        {device.chipset or '—'}",
        f"CPU / GPU      {device.cpu_gpu or '—'}",
        f"Status         {_paint(ac.case_status, C.GREEN_B if ac.case_status == 'Resolved' else C.AMBER)}",
    ]
    device_panel = _panel("DEVICE / CASE DATA", device_lines, half, C.CYAN, height=11)

    measurement_lines = [
        _paint(f"{'POINT':<14}{'READING':<12}{'SOURCE':<12}{'EXPECTED':<14}", C.MUTED),
    ]
    if ms:
        for m in ms[-6:][::-1]:
            val = f"{m.value:g} {m.unit}" if m.value is not None else f"— {m.unit}"
            src_color = C.GREEN if m.provenance == M.PROVENANCE_ACTUAL else C.PURPLE
            measurement_lines.append(
                f"{_fit(m.name, 14)}{_fit(val, 12)}"
                f"{_fit(_paint(m.provenance, src_color), 12)}"
                f"{_fit(m.expected_value or '—', 14)}"
            )
            if m.point or m.reference:
                measurement_lines.append(_paint(
                    f"  @ {m.point or 'point not recorded'}  /  REF {m.reference or 'GND assumed'}",
                    C.MUTED))
    else:
        measurement_lines += [_paint("No readings recorded.", C.AMBER),
                              "Command: measure VIN = 19V @ input"]
    measurement_lines += ["", f"TOTAL READINGS  {len(ms)}"]
    measurements_panel = _panel("MEASUREMENT REGISTER", measurement_lines, width-half-1,
                                 C.GREEN, height=11)

    third = (width - 2) // 3
    hypotheses_lines = []
    if hypotheses:
        for h in hypotheses[:4]:
            conf = float(h.get("confidence") or 0)
            hypotheses_lines.append(f"H{h['rank']}  {_fit(h['fault'], max(8, third-10))}")
            if h.get("confidence") is not None:
                hypotheses_lines.append(f"    confidence {conf:.0%}")
    else:
        hypotheses_lines = [_paint("No persisted hypotheses yet.", C.MUTED),
                            "Run: analyze / sequence"]
    hypotheses_panel = _panel("ACTIVE HYPOTHESES", hypotheses_lines, third, C.PURPLE, height=10)

    next_lines = []
    if next_tests:
        for i, t in enumerate(next_tests[:3], 1):
            next_lines.append(_paint(f"{i}. {t['test']}", C.CYAN_B, C.BOLD))
            if t.get("where_to_measure"):
                next_lines.append(f"   Point: {t['where_to_measure']}")
            if t.get("expected"):
                next_lines.append(f"   Expected: {t['expected']}")
    else:
        next_lines = [_paint("No next-test record found.", C.AMBER),
                      "Run: next-test / sequence"]
    next_panel = _panel("NEXT BEST TEST", next_lines, third, C.AMBER, height=10)

    engine_lines = []
    if history:
        for e in history[:4]:
            state = _paint("OK", C.GREEN_B) if e["ok"] else _paint("ERR", C.RED)
            engine_lines.append(f"{e['engine']}.{e['method']}  {state}")
            engine_lines.append(f"   {e['duration_ms']} ms  ·  {e['executed_at'][-8:]}")
    else:
        engine_lines = [_paint("No engine executions recorded.", C.MUTED),
                        "Run [A] analyze or: sequence"]
    engine_panel = _panel("ENGINE TRACE", engine_lines, width - 2 * third - 2,
                          C.CYAN, height=10)

    timeline_lines = []
    if timeline:
        for ev in timeline:
            stamp = str(ev.get("event_at", ""))[-8:]
            timeline_lines.append(f"{stamp}  {_fit(ev.get('kind','event'), 12)}  {ev.get('text','')}")
    else:
        timeline_lines = [_paint("No timeline events recorded yet.", C.MUTED)]
    timeline_panel = _panel("CASE TIMELINE", timeline_lines, width, C.BLUE, height=7)

    return _vstack(hero, _hstack(device_panel, measurements_panel),
                   _hstack(hypotheses_panel, next_panel, engine_panel), timeline_panel)


# ---------------------------------------------------------------------------
# Studies — local library + actual learning-system records
# ---------------------------------------------------------------------------
def _screen_studies(width: int) -> List[str]:
    categories: List[dict] = []
    exercises: List[dict] = []
    docs: List[dict] = []
    due_count = 0
    assessments_count = 0
    evidence_count = 0
    profile_id = None
    try:
        from .learning_system import db as LDB
        categories = LDB.list_skill_categories()
        profiles = database.query_all("SELECT id FROM learning_profiles ORDER BY id LIMIT 1")
        if profiles:
            profile_id = int(profiles[0]["id"])
            due_count = len(LDB.due_reviews(profile_id))
            assessments_count = len(LDB.list_assessments(profile_id))
            evidence_count = len(LDB.list_evidence(profile_id))
        exercises = LDB.list_exercises(limit=8)
    except Exception:
        categories = []
    try:
        docs = [dict(r) for r in database.query_all(
            "SELECT file_name, file_type, status, imported_at FROM documents "
            "ORDER BY imported_at DESC LIMIT 8")]
    except Exception:
        docs = []
    facts = _safe_count("SELECT COUNT(*) AS n FROM knowledge_facts")
    knowledge_results: List[dict] = []
    featured_fact = None
    try:
        from . import knowledge_base as KB
        if _STUDY_QUERY:
            knowledge_results = [dict(r) for r in KB.search_facts(_STUDY_QUERY, limit=8)]
        else:
            knowledge_results = [dict(r) for r in database.query_all(
                "SELECT id, category, topic, fact, provenance, confidence, source_title "
                "FROM knowledge_facts ORDER BY category, topic LIMIT 8")]
        if _STUDY_SELECTED_ID is not None:
            row = database.query_one(
                "SELECT id, category, topic, fact, provenance, confidence, source_title "
                "FROM knowledge_facts WHERE id=?", (_STUDY_SELECTED_ID,))
            featured_fact = dict(row) if row else None
        if featured_fact is None and knowledge_results:
            featured_fact = knowledge_results[0]
    except Exception:
        knowledge_results = []
        featured_fact = None

    hero = _panel("STUDIES // PERSONAL KNOWLEDGE SYSTEM", [
        _paint("LEARN  /  PRACTICE  /  RECALL  /  ASSESS  /  RETAIN", C.CYAN_B, C.BOLD),
        "Offline technical library and evidence-based learning tracker.",
        _paint(f"SEARCH  {('search ' + _STUDY_QUERY) if _STUDY_QUERY else 'search <topic>   ·   study-open <fact id>'}", C.MUTED),
        f"SKILL DOMAINS  {len(categories)}   EXERCISES  {_safe_count('SELECT COUNT(*) AS n FROM exercises')}   "
        f"ASSESSMENTS  {assessments_count}   DUE REVIEWS  {due_count}",
    ], width, C.PURPLE, height=7)

    gap = 2
    left_w = max(28, int((width - gap) * 0.30))
    mid_w = max(31, int((width - gap) * 0.34))
    right_w = max(28, width - gap - left_w - mid_w)

    cat_lines = []
    if categories:
        compact_labels = {
            "electrical_math": "Electrical math",
            "ohm_kirchhoff": "Ohm + Kirchhoff",
            "series_parallel": "Series / parallel",
            "voltage_divider": "Voltage dividers",
            "rc_rl": "RC / RL behavior",
            "mosfet": "MOSFET operation",
            "diodes_bjt": "Diodes / BJTs",
            "opamps_comparators": "Op-amps / comps",
            "buck_boost": "Buck / Boost",
            "pwm_controllers": "PWM controllers",
            "battery_charging": "Battery charging",
            "power_sequencing": "Power sequencing",
            "datasheet_interp": "Datasheet reading",
            "schematic_topology": "Circuit topology",
            "measurement_interp": "Measurement analysis",
            "fault_isolation": "Fault isolation",
        }
        for i, c in enumerate(categories[:16], 1):
            key = c.get("key", "")
            label = compact_labels.get(key, c.get("label", key))
            cat_lines.append(f"{i:02d}  {_fit(label, left_w - 9)}")
            # Progress is deliberately not fabricated; only show if evidence exists.
    else:
        cat_lines = [_paint("Learning schema is not initialized.", C.AMBER),
                     "Open Studies once the local DB is ready."]
    cat_lines += ["", _paint("16 canonical engineering domains", C.MUTED)]
    cat_panel = _panel("SKILL MAP", cat_lines, left_w, C.PURPLE, height=23)

    library_lines = [_paint("KNOWLEDGE TOPICS  /  LOCAL INDEX", C.CYAN_B, C.BOLD)]
    if knowledge_results:
        for fact in knowledge_results[:6]:
            marker = "▶" if featured_fact and fact.get("id") == featured_fact.get("id") else "·"
            library_lines.append(
                f"{_paint(marker, C.CYAN)} [{fact.get('id', '?')}] {_fit(fact.get('topic', 'Untitled topic'), mid_w - 11)}")
            library_lines.append(_paint(f"   {fact.get('category', 'reference')} · {fact.get('provenance') or 'unclassified'}", C.MUTED))
    else:
        library_lines += [_paint("No matching local topics.", C.AMBER),
                          "Try another search term."]
    library_lines += ["", _paint("IMPORTED DOCUMENTS", C.GREEN_B, C.BOLD)]
    if docs:
        for d in docs[:2]:
            status = d.get("status") or "stored"
            color = C.GREEN if status in ("indexed", "ready", "processed") else C.AMBER
            library_lines.append(f"{_fit(d.get('file_name','untitled'), mid_w - 8)}")
            library_lines.append(f"   {_paint(str(status).upper(), color)} · {d.get('file_type') or 'document'}")
    else:
        library_lines.append(_paint("No imported documents.", C.MUTED))
    library_lines += ["", _paint("PRACTICE EXERCISES", C.GREEN_B, C.BOLD)]
    if exercises:
        for ex in exercises[:2]:
            library_lines.append(_fit(ex.get("prompt", "Exercise"), mid_w - 4))
    else:
        library_lines.append(_paint("No exercises generated yet.", C.MUTED))
    library_panel = _panel("LIBRARY / EXERCISES", library_lines, mid_w, C.CYAN, height=23)

    desk_lines = [
        _paint("CURRENT KNOWLEDGE ENTRY", C.PURPLE, C.BOLD),
    ]
    if featured_fact:
        desk_lines += [
            _paint(f"[{featured_fact.get('category', 'REFERENCE')}] {featured_fact.get('topic', '')}", C.CYAN_B),
            "",
            *textwrap.wrap(str(featured_fact.get("fact", "")), width=max(16, right_w - 6))[:5],
            "",
            _paint(f"Source: {featured_fact.get('source_title') or 'built-in knowledge'}", C.MUTED),
            _paint(f"Provenance: {featured_fact.get('provenance') or 'not recorded'}  ·  Confidence: {featured_fact.get('confidence') or 'not recorded'}", C.MUTED),
        ]
    else:
        desk_lines += [_paint("No knowledge entry available.", C.AMBER)]
    desk_lines += [
        "",
        _paint("LEARNING RECORDS", C.GREEN_B, C.BOLD),
        f"Facts {facts}  ·  Assessments {assessments_count}",
        f"Evidence {evidence_count}  ·  Reviews due {due_count}",
        "",
        _paint("STUDY COMMANDS", C.GREEN_B, C.BOLD),
        "learning skills  /  learning progress",
        "learning exercise  /  learning review",
    ]
    ac = _active_case()
    if ac:
        try:
            from . import case_references as CR
            refs = CR.list_for_case(ac.id)
            desk_lines += ["", _paint(f"CASE #{ac.id} REFERENCES", C.AMBER, C.BOLD)]
            for ref in refs[:3]:
                desk_lines.append(_fit(ref.get("ref_title", "Reference"), right_w - 4))
        except Exception:
            pass
    desk_panel = _panel("READING AREA / LEARNING DESK", desk_lines, right_w, C.PURPLE, height=23)

    if width < 96:
        cat_panel = _panel("SKILL MAP", cat_lines, width, C.PURPLE, height=20)
        library_panel = _panel("LIBRARY / EXERCISES", library_lines, width, C.CYAN, height=16)
        desk_panel = _panel("READING AREA / LEARNING DESK", desk_lines, width, C.PURPLE, height=17)
        return _vstack(hero, cat_panel, library_panel, desk_panel)
    return _vstack(hero, _hstack(cat_panel, library_panel, desk_panel, gap=1))


# ---------------------------------------------------------------------------
# Remaining workspaces: retain existing operations, share the same visual shell
# ---------------------------------------------------------------------------
def _screen_case_history(width: int) -> List[str]:
    lines = [_paint("REPAIR HISTORY / PERSISTENT CASE RECORDS", C.CYAN_B, C.BOLD), ""]
    try:
        cases = CM.list_cases(include_archived=True)
    except Exception as exc:
        return lines + [f"Case history unavailable: {exc}"]
    if not cases:
        lines.append(_paint("No cases recorded.", C.MUTED))
    for c in cases[:18]:
        lines.append(f"#{c.id:<4} [{c.case_status:<20}] {_fit(c.title, 42)}  "
                     f"{c.board_model or '—'}  ·  {c.repair.outcome or 'pending'}")
    lines += ["", "Commands: open <id>  |  search <query>  |  report <id>"]
    return _panel("CASE HISTORY", lines, width, C.CYAN)


def _screen_engines(width: int) -> List[str]:
    try:
        ER.register_pack_shims()
        descs = ER.descriptors()
    except Exception as exc:
        return _panel("ENGINE REGISTRY", [f"Unavailable: {exc}"], width, C.RED)
    ac = _active_case()
    lines = [f"Registered engines: {len(descs)}", ""]
    for d in descs:
        st = _paint("● READY", C.GREEN_B) if d.status == "available" else _paint("● OFFLINE", C.RED)
        lines.append(f"{st}  {_fit(d.engine_id, 24)}  v{d.version}  {', '.join(d.capabilities) or '—'}")
    if ac:
        lines += ["", f"EXECUTION HISTORY / CASE #{ac.id}"]
        for e in ER.execution_history(ac.id, limit=10):
            ok = _paint("OK", C.GREEN_B) if e["ok"] else _paint("ERROR", C.RED)
            lines.append(f"{e['engine']}.{e['method']}  {ok}  {e['duration_ms']} ms  {e['executed_at']}")
    return _panel("DIAGNOSTIC ENGINES", lines, width, C.CYAN)


def _screen_measurements(width: int) -> List[str]:
    ac = _active_case()
    lines = [_paint("MEASUREMENT REGISTER", C.CYAN_B, C.BOLD), ""]
    if not ac:
        lines.append(_paint("No active case.", C.AMBER))
    else:
        ms = M.list_for(ac.id)
        lines.append(f"CASE #{ac.id}  ·  {ac.title}  ·  {len(ms)} readings")
        lines.append("")
        lines.append(f"{'POINT':<20}{'VALUE':<16}{'UNIT':<8}{'PROVENANCE':<20}{'EXPECTED / SOURCE'}")
        for m in ms[-24:][::-1]:
            val = "—" if m.value is None else f"{m.value:g}"
            color = C.GREEN if m.provenance == M.PROVENANCE_ACTUAL else C.PURPLE
            lines.append(f"{m.name:<20}{val:<16}{m.unit:<8}{_paint(m.provenance, color):<20}{m.expected_value or m.expected_source or '—'}")
        lines += ["", "Commands: measure <name>=<value><unit>  |  validate"]
    return _panel("MEASUREMENTS", lines, width, C.GREEN)


def _screen_knowledge(width: int) -> List[str]:
    lines = [_paint("LOCAL KNOWLEDGE BASE", C.CYAN_B, C.BOLD), ""]
    try:
        facts = [dict(r) for r in database.query_all(
            "SELECT category, topic, fact, provenance, confidence, source_title "
            "FROM knowledge_facts ORDER BY category, topic LIMIT 18")]
        lines.append(f"Loaded local facts: {_safe_count('SELECT COUNT(*) AS n FROM knowledge_facts')}")
        for f in facts:
            lines.append(f"[{f.get('category','')}] {f.get('topic','')}: {f.get('fact','')}")
            lines.append(_paint(f"   source: {f.get('source_title') or '—'} · {f.get('provenance') or '—'}", C.MUTED))
        lines += ["", "Command: search <query>"]
    except Exception as e:
        lines.append(f"Knowledge base unavailable: {e}")
    return _panel("KNOWLEDGE BASE", lines, width, C.PURPLE)


def _screen_reports(width: int) -> List[str]:
    ac = _active_case()
    lines = [_paint("REPORTS / REPAIR RECORDS", C.CYAN_B, C.BOLD), ""]
    if ac:
        lines += [f"Active case #{ac.id}: {ac.title}",
                  "A report can include measurements, hypotheses, engine trace and repair outcome.",
                  "", "Command: generate"]
    else:
        lines += ["No active case.", "Commands: search <query>  |  open <id> then generate"]
    return _panel("REPORT CENTER", lines, width, C.CYAN)


def _screen_dataset(width: int) -> List[str]:
    st = DM.status()
    lines = [
        _paint("LOCAL DATASET STATUS", C.CYAN_B, C.BOLD), "",
        f"Dataset directory  {st.directory}",
        f"Directory exists   {st.exists}",
        f"EDS_DATA_DIR       {st.ed_data_dir_env or '(not set — using default)'}",
        f"Sources detected   {st.sources_detected}",
        f"Indexed            {st.indexed}",
        f"Failed             {st.failed}",
        f"Unsupported        {st.unsupported}",
        f"Duplicates         {st.duplicates}",
        f"Last index         {st.last_index_time or '(never — run index)'}",
        "",
    ]
    if st.sources_detected == 0:
        lines.append(_paint("No external dataset found. EDS remains usable with built-in knowledge and engines.", C.GREEN_B))
    lines += ["Commands: index  |  reindex  |  manifest"]
    return _panel("DATASET MANAGER", lines, width, C.PURPLE)


def _screen_settings(width: int) -> List[str]:
    s = config.load_settings()
    ac = _active_case()
    lines = [
        _paint("LOCAL APPLICATION SETTINGS", C.CYAN_B, C.BOLD), "",
        f"Backend       {s.get('engine', {}).get('backend', 'auto')}",
        f"Database      {config.db_path()}",
        f"Data root     {config.data_root()}",
        f"Dataset raw   {config.dataset_raw_dir()}",
        f"Active case   {ac.id if ac else 'None'}",
        "",
        "Commands: backend <auto|stub|llama_server|disabled>  |  active <id>",
    ]
    return _panel("SETTINGS", lines, width, C.CYAN)


# ---------------------------------------------------------------------------
# v1.1 — Tasks (parallel workbench manager), Campus (gamified learning) and
# Case Analysis (keyboard-driven fault-text analysis, previously unwired).
# ---------------------------------------------------------------------------
def _screen_tasks(width: int) -> List[str]:
    from . import taskmgr as TM
    try:
        text = TM.render_board()
    except Exception as e:
        text = f"task board failed: {e}"
    lines = [_paint("WORKBENCH TASK MANAGER — parallel status", C.CYAN_B, C.BOLD),
             ""]
    lines += text.splitlines()
    lines += ["", _paint("Commands: task board · task add <title> --case <id> "
                         "· task done <id>", C.MUTED)]
    return _panel("TASKS", lines, width, C.CYAN)


def _screen_campus(width: int) -> List[str]:
    from . import edu as EDU
    lines = [_paint("CAMPUS — gamified learning", C.CYAN_B, C.BOLD), ""]
    try:
        lines.append(EDU.streak_summary())
        lines.append("")
        prog = EDU.course_progress()
        for ck, c in EDU.COURSES.items():
            done = sum(1 for l in c["lessons"]
                       if prog.get(l["key"], {}).get("status") == "completed")
            lines.append(f" {done}/{len(c['lessons'])}  {c['title']} ({c['fa']})")
            for l in c["lessons"]:
                mark = "✔" if prog.get(l["key"], {}).get("status") == "completed" else " "
                lines.append(f"   [{mark}] edu lesson {l['key']:<18} {l['title']}")
        nl = EDU.next_lesson()
        if nl:
            lines += ["", _paint(f"Next: edu lesson {nl[1]['key']} — "
                                 f"{nl[1]['title']}", C.AMBER)]
        badges = EDU.badge_list()
        if badges:
            lines += ["", "Badges: " + " · ".join(
                f"🏅{b.get('name', b['key'])}" for b in badges)]
    except Exception as e:
        lines.append(f"campus unavailable: {e}")
    lines += ["", _paint("Commands: edu status · edu courses · edu lesson <key> "
                         "· edu answer <1-4>", C.MUTED)]
    return _panel("CAMPUS", lines, width, C.MAGENTA if hasattr(C, "MAGENTA")
                  else C.CYAN)


def _screen_case_analysis(width: int) -> List[str]:
    """Keyboard-driven case analysis (the previously unwired screen).

    Paste/analyze fault text via '/c <text>' — the state machine in
    case_analysis_keyboard_tui renders its INPUT/ANALYSIS/ACTIONS/HISTORY
    sections here; the full Tab-key workflow runs inside the Tools screen
    command too.
    """
    lines = [_paint("CASE ANALYSIS — keyboard workflow", C.CYAN_B, C.BOLD), ""]
    try:
        from . import case_analysis_keyboard_tui as CAK
        lines += CAK.format_analysis_view(width, 18)
        lines += ["", _paint("Keys: '/c <text>' analyzes · Tab moves focus · "
                             "Enter applies to case · 'a' returns here",
                             C.MUTED)]
    except Exception as e:
        lines.append(f"case-analysis screen unavailable: {e}")
        lines += ["", "Fallback: use the '/c <fault text>' command instead."]
    return _panel("CASE ANALYSIS", lines, width, C.AMBER)


# ---------------------------------------------------------------------------
# Diagnosis — the actionable "what is wrong and where to check" workspace.
# Renders the cached DiagnosticAdvice (set by `diagnose`) as rich panels:
# likely fault, where to probe, decision tree, power rails, hypotheses.
# ---------------------------------------------------------------------------
def _screen_diagnosis(width: int) -> List[str]:
    global _LAST_ADVICE
    ac = _active_case()
    advice = _LAST_ADVICE
    if advice is None or (ac is not None and advice.case_id != ac.id):
        if ac is None:
            return _panel("DIAGNOSTIC ADVISOR", [
                _paint("NO ACTIVE CASE", C.AMBER, C.BOLD), "",
                "Start the intake wizard: type " + _paint("new", C.CYAN)
                + " and describe the problem.", "",
                _paint("Then press d to diagnose.", C.MUTED)], width, C.AMBER, height=8)
        try:
            advice = DA.advise(ac.id)
            _LAST_ADVICE = advice
        except Exception as e:
            return _panel("DIAGNOSTIC ADVISOR", [
                _paint("DIAGNOSIS FAILED", C.RED, C.BOLD), f"error: {e}"],
                width, C.RED, height=8)
    a = advice
    hero = _panel(
        f"DIAGNOSTIC ADVISOR  //  CASE #{a.case_id:04d}  //  {a.timestamp}",
        [f"EVIDENCE  {a.measurements_count} measurements  ·  {len(a.symptoms)} "
         f"symptoms  ·  {len(a.hypotheses)} hypotheses  ·  {len(a.power_rails)} "
         f"rails  ·  failed: {', '.join(a.failed_engines) or 'none'}",
         _paint("NEXT:  d re-run  ·  t next-test  ·  h hypotheses  ·  "
                "a full sequence  ·  measure <NAME> = <VAL>  ·  2 open case", C.MUTED)],
        width, C.CYAN, height=5)

    cn = a.check_next
    if cn:
        check_lines = [
            _paint(cn.get("test", "—"), C.GREEN_B, C.BOLD), "",
            f"WHERE       {cn.get('where', '—')}",
            f"INSTRUMENT  {cn.get('instrument', '—')}",
            f"EXPECTED    {_paint(cn.get('expected', '—'), C.GREEN)}",
            f"REFERENCE   {cn.get('reference', '—')}",
        ]
        if cn.get("board_state"):
            check_lines.append(f"BOARD STATE {cn['board_state']}")
        check_panel = _panel("CHECK NEXT  //  WHERE TO PROBE", check_lines,
                             width, C.GREEN, height=10)
    else:
        check_panel = _panel("CHECK NEXT  //  WHERE TO PROBE", [
            _paint("Record more measurements, then press d again.", C.AMBER),
            _paint("Start with:  measure VIN = 19V @ jack", C.MUTED)],
            width, C.AMBER, height=10)

    half = (width - 1) // 2
    lf = a.likely_fault
    if lf.get("description"):
        lf_lines = [_paint(lf["description"], C.AMBER, C.BOLD),
                    f"status      {lf.get('status', '?')}",
                    f"confidence  {lf.get('confidence_basis', 'qualitative')}"]
        req = lf.get("required_evidence") or []
        if req:
            lf_lines.append("to confirm:")
            for r in req[:3]:
                lf_lines.append(f"  · {r}")
        lf_panel = _panel("LIKELY FAULT", lf_lines, half, C.AMBER, height=9)
    else:
        lf_panel = _panel("LIKELY FAULT", [
            _paint("Insufficient evidence to name a fault yet.", C.AMBER),
            "Record symptoms + voltage/resistance readings, then press d."],
            half, C.AMBER, height=9)

    if a.outcomes:
        dt_lines = []
        for o in a.outcomes[:6]:
            dt_lines.append(_paint(f"IF  {o.get('condition', '?')}", C.CYAN))
            dt_lines.append(f"    -> {o.get('implication', '?')}")
        dt_panel = _panel("DECISION TREE", dt_lines, width - half - 1,
                          C.GREEN, height=9)
    else:
        dt_panel = _panel("DECISION TREE", [_paint("No decision branches available.", C.MUTED)],
                          width - half - 1, C.DIM, height=9)

    if a.power_rails:
        pr_lines = [_paint(f"{'RAIL':<26}{'V':<8}STATUS", C.MUTED)]
        for r in a.power_rails[:14]:
            st = (r.status or "?").lower()
            col = (C.GREEN if any(k in st for k in ("alive", "ok", "present", "good", "up", "on"))
                   else C.RED if any(k in st for k in ("dead", "down", "missing", "fault", "fail", "short"))
                   else C.AMBER)
            pr_lines.append(f"{_fit(r.display_name, 26)}{_fit(r.nominal_voltage, 8)}"
                            f"{_paint(r.status or '?', col)}")
        pr_panel = _panel("POWER RAIL STATUS", pr_lines, half, C.CYAN, height=12)
    else:
        pr_panel = _panel("POWER RAIL STATUS", [_paint("No rail map available.", C.MUTED)],
                          half, C.CYAN, height=12)

    if a.hypotheses:
        hyp_lines = []
        for h in a.hypotheses[:6]:
            col = (C.GREEN_B if h.status in ("confirmed", "strongly_supported")
                   else C.RED if h.status in ("rejected", "contradicted")
                   else C.AMBER)
            hyp_lines.append(f"{h.rank}. {_paint(h.description[: max(8, half - 12)], col)}")
            if h.suggested_test:
                hyp_lines.append(_paint(f"    -> {h.suggested_test[: max(8, half - 8)]}", C.MUTED))
        hyp_panel = _panel("RANKED HYPOTHESES", hyp_lines, width - half - 1,
                           C.PURPLE, height=12)
    else:
        hyp_panel = _panel("RANKED HYPOTHESES", [_paint("No hypotheses yet.", C.MUTED)],
                           width - half - 1, C.PURPLE, height=12)

    val = a.validation
    val_lines = []
    verdict = val.get("verdict") if isinstance(val, dict) else ""
    if verdict:
        col = C.GREEN if "ok" in str(verdict).lower() else C.AMBER
        val_lines.append(_paint(f"verdict: {verdict}", col, C.BOLD))
    findings = val.get("findings") if isinstance(val, dict) else None
    if isinstance(findings, list):
        for f in findings[:4]:
            if isinstance(f, dict):
                val_lines.append(f"  · {f.get('code', '?')}: {f.get('message', '')}")
            else:
                val_lines.append(f"  · {f}")
    if not val_lines:
        val_lines = [_paint("No validation findings.", C.MUTED)]
    val_panel = _panel("MEASUREMENT VALIDATION", val_lines, width, C.GREEN, height=7)

    # Auto-selected engines + decision tree (surfaces the engine selector).
    eng_lines = [_paint(f"fault category: {a.fault_category}", C.CYAN_B, C.BOLD),
                 "engines auto-selected for this fault:"]
    for e in a.selected_engines[:6]:
        eng_lines.append(f"  · {_paint(e['engine'], C.WHITE)} — {e['reason']}")
    if a.fault_tree and a.fault_tree.get("all_causes"):
        eng_lines += ["", "fault tree (probable causes):"]
        for c in a.fault_tree["all_causes"][:4]:
            pct = int((c.get("probability") or 0) * 100)
            eng_lines.append(f"  {pct:2d}%  {c['cause']}")
            eng_lines.append(_paint(f"       test: {c.get('test','')}", C.MUTED))
    if a.decision_tree:
        eng_lines += ["", "decision tree:"]
        for b in a.decision_tree[:5]:
            eng_lines.append(f"  IF {b['if']} -> {b['then']}")
            eng_lines.append(_paint(f"     next: {b['next']}", C.MUTED))
    eng_panel = _panel("ENGINES & REASONING", eng_lines, width, C.PURPLE, height=12)

    return _vstack(hero, check_panel, _hstack(lf_panel, dt_panel),
                   _hstack(pr_panel, hyp_panel), val_panel, eng_panel)


def _screen_tools(width: int) -> List[str]:
    """Catalog of the seven integrated diagnostic tools."""
    lines = [_paint("INTEGRATED DIAGNOSTIC TOOLS", C.CYAN_B, C.BOLD),
             _paint("seven offline modules — circuit / boardview / shop / "
                     "training / digital", C.MUTED), ""]
    cat_color = {"shop": C.AMBER, "circuit": C.CYAN, "boardview": C.PURPLE,
                 "compare": C.GREEN, "training": C.RED, "digital": C.BLUE}
    for t in TOOLS.TOOLS:
        cat = t["category"]
        badge = _paint(f"[{cat.upper():<9}]", cat_color.get(cat, C.CYAN))
        lines.append(f"  {badge}  {_paint(t['label'], C.BOLD, C.WHITE)}")
        lines.append(f"           {t['desc']}")
        lines.append(f"           {_paint(t['invoke'], C.MUTED)}")
        lines.append("")
    lines.append(_paint("invoke any tool from the command line, e.g.:", C.MUTED))
    lines.append(_paint("  ltspice V1 in 0 5 / R1 in out 1k / R2 out 0 1k",
                        C.CYAN))
    lines.append(_paint("  canifol add Ali:Lenovo T480:no power", C.CYAN))
    lines.append(_paint("  bvsense VIN 19.2 +5VALW 0 / VIN 19.0 +5VALW 5.0",
                        C.CYAN))
    lines.append(_paint("  bvsense board vendor/deadboard/public/demos/"
                        "demo-mnt-reform2-mb30.pcbfix.json", C.CYAN))
    lines.append(_paint("  deadboard list · start <id> · bench · ohm C173 ·"
                        " fix C173 · check", C.CYAN))
    lines.append(_paint("  ff new challenge 2 · ff v D1.A · ff call D1"
                        " reversed · ff teach led-backwards", C.CYAN))
    lines.append(_paint("  trace <board.pcbfix.json> net +3V3", C.CYAN))
    lines.append(_paint("  chip input A B / output Y / G1 XOR A B / Y = G1",
                        C.CYAN))
    return _panel("TOOLS", lines, width, C.CYAN, height=40)


_RENDERERS: Dict[str, Callable[[int], List[str]]] = {
    "home": _screen_home,
    "open_case": _screen_open_case,
    "case_history": _screen_case_history,
    "engines": _screen_engines,
    "measurements": _screen_measurements,
    "studies": _screen_studies,
    "campus": _screen_campus,
    "tasks": _screen_tasks,
    "case_analysis": _screen_case_analysis,
    "knowledge": _screen_knowledge,
    "reports": _screen_reports,
    "dataset": _screen_dataset,
    "tools": _screen_tools,
    "settings": _screen_settings,
    "diagnosis": _screen_diagnosis,
}


def render_screen(name: str, width: int = 0) -> str:
    """Render a complete terminal screen at the requested column width."""
    terminal_width = width or _term_size()[0]
    terminal_width = max(96, terminal_width)
    # classic/neon: the outer frame eats 4 columns (║ + space on both sides).
    main_width = (terminal_width - 24 if _THEME == "modern"
                  else max(64, terminal_width - 28))
    renderer = _RENDERERS.get(name, _screen_home)
    workspace = renderer(main_width)
    return _shell(name, workspace, terminal_width)


# ---------------------------------------------------------------------------
# Report viewer / help overlay (framed, scrollable) + viewport helpers
# ---------------------------------------------------------------------------
def _border_title_row(left: str, right: str, width: int) -> str:
    """Top border with an embedded title: ╔═╡ left ╞═ right ═╗."""
    span = max(1, width - 6)
    left = _clip_ansi(left, span)
    span -= _visible_width(left)
    right = _clip_ansi(right, max(0, span))
    span -= _visible_width(right)
    return (_paint(_TL + _H + "╡", C.CYAN)
            + _paint(left, C.BOLD, C.AMBER)
            + _paint(_H * max(0, span), C.CYAN)
            + _paint(right, C.MUTED)
            + _paint("╞" + _H + _TR, C.CYAN))


def _wrap_ansi(text: str, width: int) -> List[str]:
    """Word-wrap possibly colored text to a visible width."""
    out: List[str] = []
    for para in str(text).splitlines():
        if not para.strip():
            out.append("")
            continue
        line, line_w = "", 0
        for word in para.split():
            ww = _visible_width(word)
            if ww > width:            # one very long word: hard-clip
                if line:
                    out.append(line)
                    line, line_w = "", 0
                out.append(_clip_ansi(word, width))
            elif not line:
                line, line_w = word, ww
            elif line_w + 1 + ww <= width:
                line += " " + word
                line_w += 1 + ww
            else:
                out.append(line)
                line, line_w = word, ww
        if line:
            out.append(line)
    return out


def _report_parts(text: str, width: int = 0) -> Dict[str, object]:
    """Framed, scrollable viewer for a long tool/report output."""
    width = width or _term_size()[0]
    width = max(96, width)
    lines = _wrap_ansi(text, max(20, width - 6))
    return {"title": _border_title_row(" ▓▒░ REPORT ░▒▓  tool output ",
                                       f" {len(lines)} lines ", width),
            "body": [_frame_body_line(ln, width) for ln in lines],
            "status": _status_row(registry.STATUS_HINTS["report"], width),
            "bottom": _frame_bottom(width),
            "framed": True, "mode": "report"}


def _help_parts(width: int = 0) -> Dict[str, object]:
    """Framed, scrollable F1 help overlay generated from the registry."""
    width = width or _term_size()[0]
    width = max(96, width)
    body: List[str] = []
    for section, lines in registry.help_rows():
        body.append(_paint(f"▓ {section} ", C.BOLD, C.AMBER))
        for ln in lines:
            body.append(_paint(ln, C.WHITE))
        body.append("")
    return {"title": _border_title_row(" ▓▒░ HELP ░▒▓  keys + commands ",
                                       " registry · single source ", width),
            "body": [_frame_body_line(ln, width) for ln in body],
            "status": _status_row(registry.STATUS_HINTS["help"], width),
            "bottom": _frame_bottom(width),
            "framed": True, "mode": "help"}


def _viewport(parts: Dict[str, object], height: int, scroll: int) -> List[str]:
    """Slice the body to a fixed height so the frame chrome stays put."""
    framed = bool(parts["framed"])
    chrome = 3 if framed else 4
    vh = max(1, height - chrome)
    body = list(parts["body"])
    if len(body) > vh:
        body = body[scroll:scroll + vh]
    else:
        body += [""] * (vh - len(body))
    if framed:
        return [parts["title"], *body, parts["status"], parts["bottom"]]
    return [parts["title"], parts["sep"], *body, parts["sep"], parts["footer"]]


def _max_scroll(parts: Dict[str, object], height: int) -> int:
    chrome = 3 if bool(parts["framed"]) else 4
    vh = max(1, height - chrome)
    return max(0, len(parts["body"]) - vh)


# ---------------------------------------------------------------------------
# Command dispatch (preserved; UI redesign does not replace business logic)
# ---------------------------------------------------------------------------
def _analyze_text(text: str, current: str = "home") -> Tuple[str, str]:
    """The ``/c`` flow: analyze a fault/report text, create a case from the
    extracted structure, record any embedded measurements, and return a
    human-readable extraction report.

    Multi-line paste is supported: the caller may pass a block joined by
    newlines (reports, voltage tables, POST-code dumps).
    """
    # v1.1.15 (round-10): Persian text is not analyzed — an English
    # refusal instead of a half-understood case (by product decision).
    if CV.has_persian(text):
        return current, CV.PERSIAN_NOT_SUPPORTED
    a = TX.analyze(text)
    if a.get("error"):
        return "open_case", f"analysis error: {a['error']}"
    # Build the case from the extracted structure.
    symptoms = a["symptoms"] or ["unspecified fault"]
    device = CM.Device(device_category=a["device_category"],
                       manufacturer=a["brand"] or None)
    problem = CM.ReportedProblem(complaint=a["raw"][:200],
                                 initial_symptoms=symptoms)
    title = (a["summary"] or a["raw"])[:60]
    try:
        c = CM.create_case(title, a["brand"] or "", device=device,
                           problem=problem)
        CM.set_active_case(c.id)
    except Exception as e:
        return "open_case", f"case creation failed: {e}"
    # Record any measurements the analyzer pulled out of the text.
    recorded = 0
    for j in a["measurements"]:
        name = (j["rail"] if j["kind"] == "voltage"
                else f"R_GND_{j['rail']}")
        try:
            M.add(c.id, {"name": name, "value": j["value"],
                         "unit": j["unit"], "point": ""})
            recorded += 1
        except Exception:
            pass
    report = TX.format_report(a)
    footer = (f"\n  → case #{c.id} created · {recorded} reading(s) recorded"
              f" · subsystem: {a['subsystem']}"
              "\n  now type more readings or press  d  to diagnose.")
    return "open_case", report + footer


def dispatch(line: str, current: str) -> Tuple[str, str]:
    """Handle a command line. Returns (next_screen, message)."""
    global _STUDY_QUERY, _STUDY_SELECTED_ID, _LAST_ADVICE
    parts = (line or "").strip().split(None, 1)
    if not parts:
        return current, ""
    cmd = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""

    if cmd in ("q", "quit", "exit"):
        raise SystemExit(0)
    if cmd in ("r", "refresh"):
        return current, "refreshed"
    if cmd in ("retro", "neon"):
        return current, _set_retro(not _RETRO)
    if cmd in ("theme", "color") and arg:
        return current, _set_theme(arg)
    if cmd == "themes":
        return current, f"themes: {', '.join(THEMES)}  (current: {_THEME})"
    # Integrated diagnostic tools (Canifol / LTspice / TRACE / BVSense /
    # DEADBOARD / Qucs-S / Chip Hippo / Fault-finder / REPAIR bench). Each
    # routes to the tools package; the word list lives in ``registry`` so the
    # CLI and the TUI accept exactly the same tool words.
    if cmd in registry.TOOL_COMMANDS:
        sc, report = TOOLS.run(cmd, arg)
        return sc, report
    if cmd == "tool" and arg:
        first, rest = arg.split(None, 1) if " " in arg else (arg, "")
        sc, report = TOOLS.run(first, rest)
        return sc, report
    if cmd in ("tools",):
        return "tools", ""
    if cmd in ("help", "?"):
        return current, registry.tui_help_text()
    if cmd in ("a", "analyze") and _active_case():
        ac = _active_case()
        summary = INT.run_diagnostic_sequence(ac.id)
        return "open_case", (f"analysis complete: {len(summary.steps)} engine steps; "
                              f"{len(summary.hypotheses)} hypotheses; "
                              f"failed: {summary.failed_engines or 'none'}")
    if cmd in ("d", "diagnose"):
        ac = _active_case()
        if ac is None:
            return "open_case", "no active case — type 'new' to start the intake wizard"
        _LAST_ADVICE = DA.advise(ac.id)
        lf = _LAST_ADVICE.likely_fault.get("description", "") or "no fault named"
        cn = (_LAST_ADVICE.check_next.get("test", "")
              if _LAST_ADVICE.check_next else "")
        return "diagnosis", (f"diagnosed: likely '{lf[:48]}' | "
                             f"check: {cn[:48]}")
    if cmd in ("t", "next-test", "next_best_test") and _active_case():
        ac = _active_case()
        result = ER.run_case("next_best_test", "recommend",
                             ER.CaseContext.for_case(ac.id))
        if result.ok and isinstance(result.value, dict):
            rec = result.value
            return "open_case", f"NEXT TEST: {rec.get('test', '—')} | WHERE: {rec.get('where', '—')} | EXPECTED: {rec.get('expected', '—')}"
        error = result.error.message if result.error else "recommendation unavailable"
        return "open_case", f"next-test unavailable: {error}"
    if cmd in ("h", "hypotheses") and _active_case():
        ac = _active_case()
        result = ER.run_case("hypotheses", "analyze", ER.CaseContext.for_case(ac.id))
        count = len(result.value.get("hypotheses", [])) if result.ok and isinstance(result.value, dict) else 0
        return "open_case", f"hypothesis analysis: {count} candidate(s)" if result.ok else f"hypotheses unavailable: {result.error.message}"
    if cmd.isdigit():
        idx = int(cmd)
        idx = 9 if idx == 0 else idx - 1
        if 0 <= idx < len(SCREENS):
            return SCREENS[idx][0], ""
        return current, "unknown screen"
    names = {k: k for k, _ in SCREENS}
    if cmd in names:
        return names[cmd], ""

    ac = _active_case()
    if cmd in ("new", "n") and arg:
        c = CM.create_case(arg)
        CM.set_active_case(c.id)
        return "open_case", f"created and activated case #{c.id}"
    if cmd == "open" and arg and arg.isdigit():
        cid = int(arg)
        if CM.get_case(cid):
            CM.set_active_case(cid)
            return "open_case", f"opened case #{cid}"
        return current, f"case #{cid} not found"
    if cmd == "status" and arg and ac:
        ok, msg = CM.set_status(ac.id, arg)
        return current, msg if ok else f"refused: {msg}"
    if cmd == "close" and ac:
        CM.set_status(ac.id, "Resolved")
        CM.set_active_case(None)
        return "case_history", f"case #{ac.id} resolved (active cleared)"
    if cmd in ("add", "measure") and arg and ac:
        parsed = M.parse_line(f"measure {arg}")
        if parsed:
            mid = M.add(ac.id, parsed)
            return "measurements", f"recorded measurement #{mid}"
        return current, "could not parse (use VIN=19V or +3VALW=3.3V)"
    if cmd in ("symptom", "sym") and arg and ac:
        sessions.add_symptom(ac.id, arg)
        return "open_case", "symptom recorded"
    if cmd == "validate" and ac:
        r = ER.run_case("measurement_validation", "session_review",
                        ER.CaseContext.for_case(ac.id))
        return "engines", "validation ok" if r.ok else f"validation: {r.error.message}"
    if cmd == "sequence" and ac:
        summ = INT.run_diagnostic_sequence(ac.id)
        return "engines", (f"ran {len(summ.steps)} steps; "
                           f"{len(summ.hypotheses)} hypotheses; "
                           f"failed: {summ.failed_engines or 'none'}")
    if cmd == "run" and arg and ac:
        a = arg.split()
        if len(a) >= 2:
            r = ER.run_case(a[0], a[1], ER.CaseContext.for_case(ac.id))
            return "engines", "ok" if r.ok else f"error: {r.error.message}"
    if cmd == "link-study" and arg and ac:
        from . import case_references as CR
        rid = CR.add_reference(ac.id, CR.KIND_LEARNING, arg, arg)
        return "studies", f"linked study ref #{rid} (not approved)"
    if cmd == "approve" and arg and arg.isdigit():
        from . import case_references as CR
        ok = CR.approve_reference(int(arg))
        return "studies", "approved" if ok else "not found"
    if cmd == "promote" and ac:
        from . import case_references as CR
        a = arg.split(None, 3)
        if len(a) == 4:
            res = CR.convert_finding_to_kb(int(a[0]), category=a[1],
                                            topic=a[2], fact=a[3])
            return "studies", ("promoted" if res["promoted"]
                                else f"refused: {res['reason']}")
    if cmd == "index":
        m = DM.index()
        s = m["summary"]
        return "dataset", f"indexed {s['indexed']} of {s['sources_detected']}"
    if cmd == "reindex":
        m = DM.index(force=True)
        s = m["summary"]
        return "dataset", f"reindexed {s['indexed']} of {s['sources_detected']}"
    if cmd == "manifest":
        return "dataset", f"{DM.manifest()['summary']}"
    if cmd == "generate" and ac:
        p = reporting.save_case_report(ac.id)
        return "reports", f"report saved: {p}"
    if cmd == "search" and arg:
        if current == "studies":
            _STUDY_QUERY = arg.strip()
            _STUDY_SELECTED_ID = None
            try:
                from . import knowledge_base as KB
                matches = KB.search_facts(_STUDY_QUERY, limit=100)
                return "studies", f"{len(matches)} local knowledge match(es) for: {_STUDY_QUERY}"
            except Exception as exc:
                return "studies", f"knowledge search failed: {exc}"
        res = reporting.search_history(arg)
        return "case_history", f"{len(res)} match(es)"
    if cmd in ("study-open", "study") and arg.isdigit():
        sid = int(arg)
        exists = database.query_one("SELECT 1 AS n FROM knowledge_facts WHERE id=?", (sid,))
        if exists:
            _STUDY_SELECTED_ID = sid
            return "studies", f"opened local knowledge entry #{sid}"
        return "studies", f"knowledge entry #{sid} not found"
    if cmd in ("study-clear", "clear-search"):
        _STUDY_QUERY = ""
        _STUDY_SELECTED_ID = None
        return "studies", "study search cleared"
    if cmd == "backend" and arg:
        s = config.load_settings()
        s.setdefault("engine", {})["backend"] = arg
        config.save_settings(s)
        return "settings", f"backend set to {arg}"
    if cmd == "active" and arg and arg.isdigit():
        CM.set_active_case(int(arg) if CM.get_case(int(arg)) else None)
        return "settings", "active case updated"
    # CLI-feature bridge (v1.1.6): the task manager, PDF study, the
    # page-range quiz generator and the rail assistant were CLI-only —
    # the TUI could not reach them at all (Req 4/5/6/7 gap). Route the
    # same command words to the same CLI handlers so both frontends
    # accept exactly the same words.
    if cmd in ("pdf", "pdfquiz", "task", "rail"):
        from .cli import cmd_pdf, cmd_pdfquiz, cmd_task, cmd_rail
        fn = {"pdf": cmd_pdf, "pdfquiz": cmd_pdfquiz,
              "task": cmd_task, "rail": cmd_rail}[cmd]
        # v1.1.7: tokenize exactly like the CLI (shlex) so a quoted path
        # with spaces survives:  pdf import "my documents/board.pdf".
        # The old arg.split() tore the path apart, so importing a file
        # with a spaced path failed in the TUI while the same quoted
        # path worked on the CLI.
        try:
            toks = shlex.split(arg, posix=(os.name != "nt"))
        except ValueError:
            toks = arg.split()      # unbalanced quote — pass through raw
        try:
            return current, fn(toks)
        except SystemExit:
            raise
        except Exception as e:
            return current, f"{cmd}: {e}"
    # /c — analyze a fault/report text and build a case from it. With no
    # argument, enter a paste-friendly multi-line mode.
    if cmd in ("/c", "/analyze", "/parse"):
        if not arg.strip():
            print()
            print(_paint("ANALYZE — paste the fault text + any report snippets.",
                         C.CYAN_B, C.BOLD))
            print(_paint("Type a single '.' on its own line to finish.", C.MUTED))
            lines: List[str] = []
            with _cooked():
                while True:
                    try:
                        ln = input("… ")
                    except EOFError:
                        break
                    if ln.strip() == ".":
                        break
                    if not ln.strip():
                        # first empty line: finish if we have text, else cancel
                        if lines:
                            break
                        else:
                            return current, "analysis cancelled (no text)"
                    lines.append(ln)
            arg = "\n".join(lines).strip()
        if not arg:
            return current, "analysis cancelled (no text)"
        return _analyze_text(arg, current)
    # Free text that is not a known command: if a case is open, treat it as a
    # conversational reading/observation (e.g. "VIN 19.4V, +5VALW 0V") rather
    # than an error. This is the text-driven flow for open cases.
    ac = _active_case()
    if ac is not None and line.strip():
        try:
            reply, _info = CV.handle(ac.id, line)
            return "open_case", reply
        except Exception as e:
            return current, f"conversation error: {e}"
    return current, f"unknown command: {cmd}  (type 'help' for commands, or describe a reading to record it)"


# ---------------------------------------------------------------------------
# Keyboard navigation + conversational intake
# ---------------------------------------------------------------------------
try:
    import termios as _termios
    import tty as _tty
    import select as _select
    _HAS_TERMIOS = True
except ImportError:  # Windows / non-POSIX
    _HAS_TERMIOS = False
try:
    import msvcrt as _msvcrt
    _HAS_MSVCRT = True
except ImportError:
    _HAS_MSVCRT = False

# Held-raw session state (Unix). When _RAW_FD is set, the terminal is in raw
# mode for the whole TUI session — we do NOT toggle raw/cooked per key (that
# was fragile and could desync with `os.system`). The wizard temporarily
# restores cooked mode via the ``_cooked`` context manager.
_RAW_FD = None
_RAW_OLD = None


def _enter_raw() -> bool:
    """Enter raw mode for the whole session. Returns True if engaged."""
    global _RAW_FD, _RAW_OLD
    if _HAS_TERMIOS and sys.stdin.isatty():
        fd = sys.stdin.fileno()
        _RAW_OLD = _termios.tcgetattr(fd)
        _tty.setraw(fd)
        _RAW_FD = fd
        return True
    return False


def _exit_raw() -> None:
    global _RAW_FD, _RAW_OLD
    if _RAW_FD is not None:
        try:
            _termios.tcsetattr(_RAW_FD, _termios.TCSADRAIN, _RAW_OLD)
        except Exception:
            pass
        _RAW_FD = None
        _RAW_OLD = None


import atexit
atexit.register(_exit_raw)  # safety net: always restore the terminal on exit


import contextlib


@contextlib.contextmanager
def _cooked():
    """Temporarily restore cooked mode inside a held-raw session (for input())."""
    if _RAW_FD is not None and _RAW_OLD is not None:
        saved = _termios.tcgetattr(_RAW_FD)
        _termios.tcsetattr(_RAW_FD, _termios.TCSADRAIN, _RAW_OLD)
        try:
            yield
        finally:
            _termios.tcsetattr(_RAW_FD, _termios.TCSADRAIN, saved)
    else:
        yield


def _read_unix_raw() -> str:
    fd = _RAW_FD
    ch = os.read(fd, 1)
    if not ch:
        return "CTRL_D"
    b = ch[0]
    if b in (0x0d, 0x0a):
        return "ENTER"
    if b in (0x08, 0x7f):
        return "BACKSPACE"
    if b == 0x09:
        return "TAB"
    if b in (0x03, 0x04):
        return "CTRL_C" if b == 0x03 else "CTRL_D"
    if b == 0x1b:  # ESC or a CSI/SS3 sequence (arrows, PgUp/PgDn, F-keys…)
        r, _, _ = _select.select([fd], [], [], 0.05)
        if not r:
            return "ESC"
        nxt = os.read(fd, 1)
        if nxt == b"O":  # SS3: ESC O <final> (F1-F4, arrows on some terminals)
            ch = os.read(fd, 1)
            return {"P": "F1", "Q": "F2", "R": "F3", "S": "F4",
                    "A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT",
                    "H": "HOME", "F": "END", "Z": "SHIFT_TAB"}.get(
                        ch.decode("latin-1", "ignore"), "ESC")
        if nxt != b"[":
            return "ESC"  # stray byte after ESC: ignore
        # CSI: ESC [ <params> <final>. Consume byte-by-byte so a fast
        # keypress after the sequence is never swallowed.
        params = b""
        final = ""
        while len(params) < 8:
            c = os.read(fd, 1)
            if not c:
                return "ESC"
            if 0x40 <= c[0] <= 0x7E:  # the sequence's final byte
                final = c.decode("latin-1")
                break
            params += c
        if not final:
            return "ESC"
        base = params.split(b";")[0].decode("latin-1", "ignore")
        key = (base + "~") if final == "~" else final
        return {
            "A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT",
            "H": "HOME", "F": "END", "Z": "SHIFT_TAB",
            "1~": "HOME", "2~": "INS", "3~": "DEL", "4~": "END",
            "7~": "HOME", "8~": "END",
            "5~": "PGUP", "6~": "PGDN",
            "11~": "F1", "12~": "F2", "13~": "F3", "14~": "F4",
            "15~": "F5", "17~": "F6", "18~": "F7", "19~": "F8",
            "20~": "F9", "21~": "F10", "23~": "F11", "24~": "F12",
            "200~": "ESC", "201~": "ESC",  # bracketed paste markers
        }.get(key, "ESC")
    if b < 0x20:
        return ""
    if b >= 0xc0:  # multi-byte UTF-8
        need = 2 if b < 0xe0 else 3 if b < 0xf0 else 4
        while len(ch) < need:
            more = os.read(fd, 1)
            if not more:
                break
            ch += more
    try:
        return ch.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def _read_msvcrt() -> str:
    ch = _msvcrt.getwch()
    if ch in ("\x00", "\xe0"):  # Windows extended key (arrows, F-keys, SHIFT-TAB)
        ch2 = _msvcrt.getwch()
        return {"Z": "SHIFT_TAB",
                "H": "UP", "P": "DOWN", "K": "LEFT", "M": "RIGHT",
                "G": "HOME", "O": "END", "I": "PGUP", "Q": "PGDN",
                ";": "F1", "<": "F2", "=": "F3", ">": "F4",
                "R": "F0", "t": "F5", "u": "F6", "v": "F7", "w": "F8",
                "x": "F9", "y": "F10"}.get(ch2, "EXT")
    if ch == "\t":
        return "TAB"
    if ch in ("\r", "\n"):
        return "ENTER"
    if ch == "\x08":
        return "BACKSPACE"
    if ch == "\x1b":
        return "ESC"
    if ch == "\x03":
        return "CTRL_C"
    return ch


def _read_key() -> str:
    """Read one keypress.

    Returns symbolic names for special keys ('TAB','SHIFT_TAB','ENTER',
    'BACKSPACE','ESC','CTRL_C','CTRL_D','EXT','LINE') or a one-character
    string. 'LINE' signals the caller to fall back to line input.
    """
    global _RAW_FD
    if _RAW_FD is not None:
        return _read_unix_raw()
    if _HAS_MSVCRT:
        return _read_msvcrt()
    if _HAS_TERMIOS and sys.stdin.isatty():
        # Ad-hoc use (no held session): toggle raw for this one read.
        fd = sys.stdin.fileno()
        old = _termios.tcgetattr(fd)
        try:
            _tty.setraw(fd)
            _RAW_FD = fd
            return _read_unix_raw()
        finally:
            _RAW_FD = None
            _termios.tcsetattr(fd, _termios.TCSADRAIN, old)
    return "LINE"


def _cooked_input(prompt: str) -> str:
    """Read a full line (cooked mode restored inside a raw session)."""
    try:
        with _cooked():
            return input(prompt)
    except (EOFError, KeyboardInterrupt):
        return ""


def _intake_wizard() -> Tuple[str, str]:
    """Conversational new-case flow: describe the problem -> parse -> create.

    Turns free text into structured symptoms + device + recommended first
    measurements, creates the case, and tells the technician exactly what to
    record next.
    """
    print()
    # v1.1.15 (round-10): English-only intake (Persian is refused).
    print(_paint("NEW CASE — describe the problem in English:", C.CYAN_B, C.BOLD))
    print(_paint("e.g.  Lenovo laptop wont turn on, no LEDs at all", C.MUTED))
    desc = _cooked_input(_paint("describe › ", C.GREEN_B)).strip()
    if not desc:
        return "open_case", "intake cancelled"
    if CV.has_persian(desc):
        print()
        print(_paint(CV.PERSIAN_NOT_SUPPORTED, C.RED_B))
        _cooked_input(_paint("(press Enter to return) ", C.MUTED))
        return "open_case", "intake cancelled (Persian not supported)"
    parsed = SP.parse(desc)
    device = CM.Device(device_category=parsed["device_category"],
                       manufacturer=parsed["brand"] or None)
    problem = CM.ReportedProblem(complaint=desc, initial_symptoms=parsed["symptoms"])
    title = (parsed["summary"] or desc)[:60]
    try:
        c = CM.create_case(title, parsed["brand"] or "", device=device, problem=problem)
        CM.set_active_case(c.id)
        # initial_symptoms are persisted by create_case -> update_problem;
        # no extra add_symptom calls (would duplicate them).
    except Exception as e:
        return "open_case", f"intake error: {e}"
    print()
    print(_paint(f"case #{c.id} created — {parsed['summary']}", C.GREEN_B, C.BOLD))
    print()
    print(SP.recommend_text(parsed))
    print()
    print(_paint("Now type any measurement here the way you'd say it "
                 "(e.g. adapter 19V came up, 5V standby is zero) — "
                 "then press  d  to diagnose.", C.CYAN))
    _cooked_input(_paint("(press Enter to return) ", C.MUTED))
    return "open_case", f"case #{c.id} created — record measurements, then press d"


def _screen_index(name: str) -> int:
    for i, (key, _) in enumerate(SCREENS):
        if key == name:
            return i
    return 0


# ---------------------------------------------------------------------------
# Interactive loop — NAV / CMD modes, viewport scrolling, report viewer and
# the F1 help overlay. The key→state transition lives in ``_apply_key``
# (pure, unit-testable without a terminal); the loops only draw and execute
# the returned action.
# ---------------------------------------------------------------------------
class _KeyAction:
    """What the interactive loop should do after one keypress."""

    __slots__ = ("redraw", "command", "quit")

    def __init__(self, redraw: bool = True, command: Optional[str] = None,
                 quit: bool = False) -> None:
        self.redraw = redraw
        self.command = command
        self.quit = quit


class _NavState:
    """Pure state for the interactive TUI loop (no terminal I/O)."""

    __slots__ = ("screen", "mode", "scroll", "buf", "msg", "report",
                 "overlay", "history", "hidx")

    def __init__(self, screen: str = "home") -> None:
        known = {k for k, _ in SCREENS}
        self.screen = screen if screen in known else "home"
        self.mode = "nav"          # "nav" | "cmd"
        self.scroll = 0
        self.buf = ""
        self.msg = ""
        self.report: Optional[str] = None
        self.overlay = False       # F1 help overlay open?
        self.history: List[str] = []
        self.hidx = 0

    def jump(self, screen: str) -> None:
        """Switch to a screen, resetting the viewport/overlay/report."""
        self.screen = screen
        self.scroll = 0
        self.report = None
        self.overlay = False


_SCROLL_KEYS = ("UP", "DOWN", "PGUP", "PGDN", "HOME", "END")


def _scroll_by(st: "_NavState", key: str, page: int) -> None:
    if key == "UP":
        st.scroll = max(0, st.scroll - 1)
    elif key == "DOWN":
        st.scroll += 1
    elif key == "PGUP":
        st.scroll = max(0, st.scroll - page)
    elif key == "PGDN":
        st.scroll += page
    elif key == "HOME":
        st.scroll = 0
    elif key == "END":
        st.scroll = 1 << 30  # clamped against the content by the draw step


def _apply_key(st: "_NavState", key: str) -> _KeyAction:
    """Pure keypress → state transition (no terminal I/O).

    NAV mode: TAB/⇧TAB cycle screens, 1-9/0/a jump, scroll keys scroll,
    ``/`` or ``:`` open the command bar, hotkeys dispatch one-shot commands.
    CMD mode: everything typed goes to the buffer; TAB completes, ↑↓ walk
    history, ENTER dispatches, ESC cancels.
    """
    # --- F1 help overlay: scroll or close ---
    if st.overlay:
        if key in _SCROLL_KEYS:
            _scroll_by(st, key, 10)
            return _KeyAction(True)
        st.overlay = False
        st.scroll = 0
        return _KeyAction(True)
    # --- report viewer: scroll or close ---
    if st.report is not None:
        if key in _SCROLL_KEYS:
            _scroll_by(st, key, 10)
            return _KeyAction(True)
        if key not in ("TAB", "SHIFT_TAB"):
            st.report = None
            st.scroll = 0
        return _KeyAction(True)
    # --- command bar (CMD mode) ---
    if st.mode == "cmd":
        if key == "ENTER":
            line = st.buf.strip()
            st.buf = ""
            st.mode = "nav"
            if not line:
                return _KeyAction(True)
            st.history.append(line)
            st.hidx = len(st.history)
            return _KeyAction(True, command=line)
        if key == "ESC":
            st.buf = ""
            st.mode = "nav"
            return _KeyAction(True)
        if key == "BACKSPACE":
            st.buf = st.buf[:-1]
            return _KeyAction(True)
        if key == "TAB":
            new_buf, options = registry.complete(st.buf,
                                                  registry.command_words())
            if options:
                st.buf = new_buf + (" " if len(options) == 1 else "")
                shown = " · ".join(options[:10])
                st.msg = shown + (" …" if len(options) > 10 else "")
            return _KeyAction(True)
        if key == "UP":  # walk command history backwards
            if st.history:
                st.hidx = max(0, st.hidx - 1)
                st.buf = st.history[st.hidx]
            return _KeyAction(True)
        if key == "DOWN":
            if st.history and st.hidx < len(st.history) - 1:
                st.hidx += 1
                st.buf = st.history[st.hidx]
            else:
                st.hidx = len(st.history)
                st.buf = ""
            return _KeyAction(True)
        if key and len(key) == 1 and key.isprintable():
            st.buf = (st.buf + key)[:200]
            return _KeyAction(True)
        return _KeyAction(True)
    # --- NAV mode ---
    if key == "TAB":
        i = _screen_index(st.screen)
        st.jump(SCREENS[(i + 1) % len(SCREENS)][0])
        return _KeyAction(True)
    if key == "SHIFT_TAB":
        i = _screen_index(st.screen)
        st.jump(SCREENS[(i - 1) % len(SCREENS)][0])
        return _KeyAction(True)
    target = registry.screen_for_hotkey(key)
    if target:
        st.jump(target)
        return _KeyAction(True)
    if key in registry.NAV_HOTKEYS:
        return _KeyAction(True, command=registry.NAV_HOTKEYS[key])
    if key in registry.NAV_FILL:
        st.mode = "cmd"
        st.buf = registry.NAV_FILL[key]
        st.msg = ""
        return _KeyAction(True)
    if key in ("?", "F1"):
        st.overlay = True
        st.scroll = 0
        return _KeyAction(True)
    if key in ("q", "F10", "CTRL_C", "CTRL_D"):
        return _KeyAction(True, quit=True)
    if key in _SCROLL_KEYS:
        _scroll_by(st, key, 10)
        return _KeyAction(True)
    return _KeyAction(True)


def _current_parts(st: "_NavState", width: int) -> Dict[str, object]:
    """Frame parts for the current view (help overlay / report / screen)."""
    if st.overlay:
        return _help_parts(width)
    if st.report is not None:
        return _report_parts(st.report, width)
    main_w = (max(68, width - 24) if _THEME == "modern"
              else max(64, width - 28))
    renderer = _RENDERERS.get(st.screen, _screen_home)
    workspace = renderer(main_w)
    return _shell_parts(st.screen, workspace, width, st.mode)


def _run_raw(st: "_NavState") -> str:
    """Full-screen loop with raw keys — the retro TUI experience.

    Returns "quit" (user is done) or "fallback" (raw mode was lost: the
    caller should continue with plain line input).
    """
    while True:
        width, height = _term_size()
        frame_h = max(6, height - 2)          # room for the command + msg lines
        parts = _current_parts(st, width)
        st.scroll = min(st.scroll, _max_scroll(parts, frame_h))
        lines = _viewport(parts, frame_h, st.scroll)
        if st.mode == "cmd":
            cmdline = (_paint(" ▌CMD ", C.BG_ACTIVE)
                       + _paint(st.buf, C.BOLD, C.WHITE)
                       + _paint("█", C.BG_ACTIVE))
        else:
            cmdline = _paint(
                f" ▌NAV  {st.screen}  ·  / command · F1 help · TAB screens · q quit",
                C.MUTED)
        if st.msg:
            shown = " │ ".join(st.msg.splitlines()[:2])[: max(10, width - 2)]
            msg_line = _paint(" " + shown, C.AMBER)
        else:
            msg_line = ""
        # raw mode disables OPOST: write explicit \r\n so lines don't staircase
        out = "\r\033[H" + "\r\n".join(lines) + "\033[J"
        out += "\r\n" + cmdline + "\r\033[K"
        if msg_line:
            out += "\r\n" + msg_line + "\r\033[K"
        sys.stdout.write(out)
        sys.stdout.flush()
        key = _read_key()
        if key == "LINE":
            return "fallback"
        action = _apply_key(st, key)
        if action.quit:
            return "quit"
        if action.command is not None:
            line = action.command
            try:
                if line.lower() in ("new", "intake"):
                    with _cooked():
                        st.screen, st.msg = _intake_wizard()
                else:
                    st.screen, st.msg = dispatch(line, st.screen)
                    if st.msg and len(st.msg.splitlines()) > 2:
                        st.report = st.msg   # long output → report viewer
                        st.msg = ""
                        st.scroll = 0
            except SystemExit:
                return "quit"
            except Exception as e:
                st.msg = f"error: {e}"


def _run_lines(st: "_NavState") -> None:
    """Fallback loop: plain line input (piped stdin, exotic consoles)."""
    while True:
        sys.stdout.write("\033[H\033[J")
        print(render_screen(st.screen))
        if st.msg:
            print(_paint(st.msg, C.AMBER))
        try:
            line = input(_paint(f" EDS [{st.screen}] › ", C.CYAN_B)).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            st.msg = ""
            continue
        try:
            if line.lower() in ("new", "intake"):
                st.screen, st.msg = _intake_wizard()
            else:
                st.screen, st.msg = dispatch(line, st.screen)
        except SystemExit:
            print()
            return
        except Exception as e:
            st.msg = f"error: {e}"


def run(start_screen: str = "home") -> None:
    """Run the interactive retro TUI.

    Two modes (always labeled in the status bar): NAV — TAB/⇧TAB cycle the
    screens, 1-9/0/a jump, arrows/PgUp/PgDn scroll, F1 or ? opens the help
    overlay, ``/`` or ``:`` opens the command bar; CMD — a full command line
    (``measure VIN=19.4V``, ``repair bench``, …) with TAB completion and ↑↓
    history. Long tool outputs open in a scrollable report viewer. Falls
    back to plain line input when a raw terminal is unavailable.
    """
    config.ensure_layout()
    database.init_db()
    st = _NavState(start_screen)
    raw_capable = _enter_raw() or (_HAS_MSVCRT and sys.stdin.isatty())
    try:
        if raw_capable:
            if _run_raw(st) != "fallback":
                return
        _run_lines(st)
    finally:
        _exit_raw()
