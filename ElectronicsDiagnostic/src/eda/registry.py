"""Single source of truth for screens, tool routing, keys and help.

Both frontends — the CLI REPL (``cli.py``) and the terminal UI (``tui.py``) —
consume this catalog, so every name exists in exactly ONE place:

* ``SCREENS``            the TUI screens (sidebar + hotkeys)
* ``TOOL_ALIASES``        command word → canonical tool (Canifol, LTspice, …)
* ``NAV_HOTKEYS``         single-key actions in the TUI NAV mode
* ``NAV_FILL``            keys that prefill the command bar
* ``cli_help_text()``     the REPL/one-shot ``help`` text
* ``tui_help_text()``     the TUI cheat sheet (``help`` command + F1 overlay)

To add a screen, tool alias or hotkey: edit this module only — both
frontends pick it up. Pure data + formatting, no engine imports.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

# ---------------------------------------------------------------------------
# Screens (TUI)
# ---------------------------------------------------------------------------
# (key, label) — the sidebar menu. Hotkeys: 1-9, then 0, then a, b, c …
SCREENS: List[Tuple[str, str]] = [
    ("home", "Home"),
    ("open_case", "Open Case"),
    ("case_history", "Case History"),
    ("engines", "Engines"),
    ("measurements", "Measurements"),
    ("studies", "Studies"),
    ("campus", "Campus"),
    ("tasks", "Tasks"),
    ("case_analysis", "Case Analysis"),
    ("knowledge", "Knowledge"),
    ("reports", "Reports"),
    ("dataset", "Datasets"),
    ("tools", "Tools"),
    ("settings", "Settings"),
]


def screen_hotkeys() -> Dict[str, str]:
    """Hotkey → screen key (1-9, 0, then a, b, c …).

    Letter keys that NAV mode already uses as actions or command-bar
    prefills (n/d/t/h/r and m/s/c — see NAV_HOTKEYS / NAV_FILL) are
    skipped, so a screen hotkey can never shadow a one-key action.
    """
    reserved = set(NAV_HOTKEYS) | set(NAV_FILL)
    out: Dict[str, str] = {}
    letters = iter("abcdefghijklmnopqrstuvwxyz")
    for i, (key, _label) in enumerate(SCREENS):
        if i < 9:
            hk = str(i + 1)
        elif i == 9:
            hk = "0"
        else:
            hk = next(ch for ch in letters if ch not in reserved)
        out[hk] = key
    return out


def screen_for_hotkey(ch: str) -> str:
    return screen_hotkeys().get(ch, "")


# ---------------------------------------------------------------------------
# Integrated tools (one routing table for cli.py AND tui.py)
# ---------------------------------------------------------------------------
# command word → canonical tool name accepted by ``tools.run``. Keep in sync
# with the dispatch branches in ``tools/__init__.py`` — this table is the
# ONLY place the frontends look at.
TOOL_ALIASES: Dict[str, str] = {
    "canifol": "canifol",
    "ltspice": "ltspice",
    "trace": "trace",
    "bvsense": "bvsense",
    "deadboard": "deadboard",
    "qucs": "qucs_s",
    "qucs_s": "qucs_s",
    "chip": "chiphippo",
    "chiphippo": "chiphippo",
    "ff": "faultfinder",
    "faultfinder": "faultfinder",
    "repair": "repair",
}

# Every command word that routes to a tool (the old hand-mirrored tuples in
# cli.py and tui.py are replaced by this single tuple).
TOOL_COMMANDS: Tuple[str, ...] = tuple(sorted(TOOL_ALIASES))


# ---------------------------------------------------------------------------
# TUI keyboard model
# ---------------------------------------------------------------------------
# NAV mode: single keys act immediately (TAB/⇧TAB cycle screens, 1-9/0/a jump,
# arrows scroll). '/' or ':' opens the command bar (CMD mode) where full
# commands are typed. Keys below map a character to the command line that is
# dispatched right away.
NAV_HOTKEYS: Dict[str, str] = {
    "n": "new",      # conversational intake wizard
    "d": "d",        # diagnose the active case
    "t": "t",       # next-best-test recommendation
    "h": "h",        # hypotheses
    "r": "r",        # refresh / redraw
}

# Keys that open the command bar prefilled (CMD mode).
NAV_FILL: Dict[str, str] = {
    "/": "",
    ":": "",
    "m": "measure ",
    "s": "search ",
    "c": "/c ",
}

# Status-bar hints per mode (shown inside the retro frame).
STATUS_HINTS: Dict[str, str] = {
    "nav": (" TAB next screen · ⇧TAB previous · 1-9/0/a jump · ↑↓ scroll · "
            "/ command · F1 help · d diagnose · n new · q quit "),
    "cmd": (" COMMAND MODE · type a command · TAB complete · ↑↓ history · "
            "ENTER run · ESC cancel "),
    "report": (" REPORT VIEW · ↑↓/PgUp/PgDn scroll · HOME/END top/bottom · "
               "ESC/q back to the screen "),
    "help": (" HELP · ↑↓/PgUp/PgDn scroll · ESC/q close "),
}


# ---------------------------------------------------------------------------
# Command catalog (for the F1 overlay + cheat sheet)
# ---------------------------------------------------------------------------
# (key, command, usage) rows shown by the F1 help overlay.
NAV_KEY_ROWS: List[Tuple[str, str]] = [
    ("TAB / ⇧TAB", "next / previous screen"),
    ("1-9 0 a", "jump to a screen (sidebar numbers)"),
    ("↑ ↓ PgUp PgDn", "scroll the current screen"),
    ("/ or :", "open the command bar (CMD mode)"),
    ("ENTER", "run the typed command (CMD mode)"),
    ("ESC", "cancel command / close overlay"),
    ("m", "command bar prefilled  measure "),
    ("s", "command bar prefilled  search "),
    ("c", "command bar prefilled  /c  (analyze fault text)"),
    ("n", "new case — conversational intake wizard"),
    ("d", "diagnose the active case"),
    ("t", "next-best-test recommendation"),
    ("h", "hypotheses"),
    ("r", "redraw / refresh"),
    ("F1 or ?", "this help overlay"),
    ("q / F10", "quit"),
]

# Core commands reachable from the command bar (cheat-sheet subset; the full
# REPL reference is cli_help_text below).
CORE_COMMAND_ROWS: List[Tuple[str, str, str]] = [
    ("new", "new [<title>]", "create a case (no args: intake wizard)"),
    ("open", "open <id>", "open an existing case"),
    ("measure", "measure NAME = VALUE[unit]", "record a DMM reading"),
    ("/c", "/c <fault text>", "analyze text → structured case"),
    ("diagnose", "diagnose", "full advisor: likely fault + where to check"),
    ("search", "search <query>", "search knowledge base + history"),
    ("task", "task [board|add …]", "workbench task manager (parallel)"),
    ("edu", "edu [status|courses|lesson k]", "campus: XP, streaks, lesson quizzes"),
    ("pdf", "pdf add|notes <doc> --pages a-b", "PDF study notes (faithful)"),
    ("pdfquiz", "pdfquiz make <doc> --pages a-b", "MCQ quiz from studied pages"),
    ("rail", "rail [list|inject n v|check n v]", "mainboard rail analysis"),
    ("theme", "theme [classic|neon|modern]", "switch the retro theme"),
    ("generate", "generate", "save the case report"),
    ("close", "close", "resolve the active case"),
    ("tools", "tools", "open the Tools screen"),
]


def help_rows() -> List[Tuple[str, List[str], List[str]]]:
    """(section, keys, lines) blocks for the F1 overlay."""
    nav = [f"{k:<16} {what}" for k, what in NAV_KEY_ROWS]
    core = [f"{name:<12} {usage:<28} {desc}" for name, usage, desc in CORE_COMMAND_ROWS]
    tools = [f"{alias:<12} → {tool}" for alias, tool in sorted(TOOL_ALIASES.items())]
    return [
        ("KEYS · NAV MODE", nav),
        ("COMMANDS · via  /  bar", core),
        ("TOOLS (type the word, e.g.  repair bench )", tools),
    ]


# ---------------------------------------------------------------------------
# Completion (TAB in the command bar)
# ---------------------------------------------------------------------------
def complete(buf: str, candidates: List[str]) -> Tuple[str, List[str]]:
    """Prefix-complete ``buf`` against ``candidates``.

    Returns ``(new_buf, options)`` — ``new_buf`` is the longest common
    prefix of the matches (or ``buf`` unchanged when there is exactly one
    match, its full value), ``options`` lists every match for display.
    """
    if not buf or " " in buf:
        return buf, []
    prefix = buf.lower()
    options = [c for c in candidates if c.lower().startswith(prefix)]
    if not options:
        return buf, []
    if len(options) == 1:
        return options[0], options
    # longest common prefix of all matches
    first = min(options)
    last = max(options)
    i = 0
    while i < len(first) and i < len(last) and first[i] == last[i]:
        i += 1
    return first[:i], options


def command_words() -> List[str]:
    """Words offered for TAB completion in the command bar."""
    words = set(TOOL_ALIASES) | set(NAV_HOTKEYS.values())
    words |= {name for name, _u, _d in CORE_COMMAND_ROWS}
    words |= {"help", "tools", "new", "open", "d", "t", "h", "a", "r",
              "measure", "search", "symptom", "generate", "close",
              "theme", "retro", "canifol", "repair",
              "task", "edu", "pdf", "pdfquiz", "rail", "boardview"}
    words |= {key for key, _label in SCREENS}
    return sorted(words)


# ---------------------------------------------------------------------------
# Help texts (single source for both frontends)
# ---------------------------------------------------------------------------
_CLI_HELP_BODY = """\
Electronics Diagnostic Assistant — commands

Session
  new <title> [board model]      Create and open a new repair session
  open [<id>]                    Open a session by id; lists sessions if no id
  sessions                       List all sessions
  close                          Close the current session
  notes [<text>]                 Add a note, or show notes with no args

Diagnosis
  symptom <description>          Record a reported symptom
  measure <name> = <value>[unit] [@ point]
                                 Record a measurement, e.g.
                                   measure VIN = 19.4V @ board input
                                   measure +3VALW = 3.31V
                                   measure resistance_to_ground = 12.4ohm
  analyze                        Run the evidence-based reasoning engine
  next-test                      Show the recommended next test

Documents (never auto-scanned; only files you submit)
  add-file <path>                Import a datasheet/schematic/PDF/BoardView/BIOS
  documents                      List imported documents for this session
  remove-document <id>           Remove an imported document and its index
  search <query>                 Keyword search over knowledge base + documents

Reporting
  report [--pdf]                 Save a Markdown (and optionally PDF) report

Other
  settings [show]                 Show settings and LLM-engine status
  help                           This message
  exit                           Quit

Phase 2 computational engines (modular, deterministic; LLM only paraphrases)
  engines                        List registered engines
  engine <name> <method> [--key val ...]   Call an engine method
  validate <name> <val> <unit> [--lo N --hi N --condition S]
                                 Validate one measurement against a range
  hypotheses                     Run the structured hypothesis manager (v2)
  next-best-test                 Information-gain next-test recommendation
  sequence [default|list|analyze|get <name>]   Power-sequence analysis
  topology <add|netlist|on-net|origin|opens|shorts|unsupported> ...
                                 Circuit topology graph
  benchmark [run|--held-out]      Blind diagnostic benchmark
  learn record <fault> [--replaced C1,C2 --confirming test --outcome fixed --unverified]
                                 Record a completed repair case
  db <integrity|backup|recover|version>   DB integrity / recovery

Phase 3 LLM orchestration + model registry (LLM drives diagnosis; engines compute)
  orchestrate [--iterations N --backend B]   LLM-driven diagnosis via tool calls
  backend [show|auto|stub|llama_server|llama_cli|cloud|disabled|stop]
                                 Show/switch the LLM backend
  models [list|download <key>|verify <file>|info <key>|bundle <dir>|import <dir>]
                                 Manage GGUF models (explicit download only)
  model-settings [key val]       Get/set n_ctx/n_threads/n_batch/n_gpu_layers/etc.
  model-profile [name]           Show/apply a CPU-only resource profile (low_memory|balanced|diagnostic)
  ram                            Show resident RAM of the running model process
  context                        Show the assembled context for the current session
  tools                          List the tools the orchestrator can call
  llm-benchmark [--backends stub,cloud]  Compare LLM backends on the orchestrator

Phase 4 Engineering Learning & Skill Development (separate subsystem; LLM-driven diagnosis unchanged)
  learning start [skill]        Start a Socratic learning path (one question at a time)
  learning mode <repair|learning>  Switch between repair and learning mode
  learning level <hint|guided|full]  Set the default explanation level (default: guided)
  learning skills                List all 16 skill categories + your mastery level
  learning progress              Summary of evidence-based mastery across skills
  learning gaps                  Skills you have not yet reached apprentice on
  learning review                Show concepts due for spaced review
  learning exercise [skill]      Get the next exercise (adaptive pick, or a skill)
  learning hint                  Get a hint (not the solution) for the current exercise
  learning explain [hint|guided|full]  Show the explanation at a level (default: guided)
  learning assess <answer>       Submit your answer to the current exercise (reasoning graded)
  learning case <session_id>    Convert a completed repair session into a learning case
  learning history [skill]      Show assessment history (append-only)

v1.1 Campus — Duolingo-style gamified learning (XP, streaks, levels, MCQ)
  edu [status]                  Level, XP, streak, badges, next lesson
  edu courses                   The 4 courses / 16 lessons with progress
  edu lesson <key>              Theory card + 4-option lesson quiz
  edu answer <1-4>              Answer the current lesson-quiz question
  edu badges | edu daily        Badge case · last-7-days XP + streak calendar

v1.1 PDF study — faithful notes + quizzes from the pages you studied
  pdf add <file>                Import a PDF (pages are extracted per-page)
  pdf list                      Imported PDFs with page counts
  pdf notes <doc> --pages 12-40 [--save]
                                Extractive summary + key points (definitions,
                                values, warnings, formulas — page-cited)
  pdfquiz make <doc> --pages 12-40 [-n 10]
                                Generate 4-option MCQs from exactly that range
  pdfquiz start <set> → pdfquiz answer <1-4>
                                Answer and score; wrong ones keep their page ref

v1.1 Workbench — task manager (run every feature in parallel)
  task [board]                  The parallel board: case + bench + reviews + tasks
  task add <title> [--case <id>] [--prio high] [--due YYYY-MM-DD]
  task <done|start|drop|note|del> <id> [text]

v1.1 Board assistant — the repair-chat digital twin (attach a real boardview)
  case boardview <path.pcbfix.json>   Attach a boardview to the active case
  rail list                     The board's power rails + expected voltages
  rail <name>                   Rail report: spec, converter path, loads,
                                recorded readings with verdicts
  rail inject <name> <volts>    Simulated bench-supply injection on a rail
                                (Req: expected V, current draw, downstream rails,
                                power-off signatures, switch-node signal guidance)
  rail check <name> <v>[ohm]    Judge an entered reading against the spec
  where <ref> / net <name>      In chat: part → pads → nets, net → parts (digital)

Integrated tools (Canifol / LTspice / Qucs-S / TRACE / BVSense / DEADBOARD /
Chip Hippo / Fault-finder / REPAIR bench) — see the Tools screen or F1 in the
TUI for the per-tool syntax:
  canifol · ltspice · qucs · trace · bvsense · deadboard · chip · ff · repair

Terminal UI (retro TUI)
  tui [screen]                   Launch the full-screen retro UI (default
                                 when stdin+stdout are a terminal)
  theme [classic|neon|modern]    Switch the theme (retro classic is default)
  EDS_NO_TUI=1                   Environment override: boot the REPL, not the TUI

Safety: resistance measurements require power off and discharged caps.
        Live measurements require a stated ground reference and caution.
"""


def cli_help_text() -> str:
    """Full command reference for the REPL / one-shot ``help``."""
    return _CLI_HELP_BODY


def tui_help_text() -> str:
    """Cheat sheet shown by the ``help`` command in the TUI."""
    return """\
EDS · retro TUI — cheat sheet
──────────────────────────────
NAV MODE (default)
  TAB / ⇧TAB    next / previous screen        1-9 0 a   jump to a screen
  ↑ ↓ PgUp PgDn scroll the workspace          F1 or ?   this help (overlay)
  n  new case (intake wizard)                 d  diagnose the active case
  t  next-best-test                           h  hypotheses
  m  measure … (command bar)                  s  search …
  c  /c analyze fault text                    r  redraw
  q  quit

COMMAND MODE (press  /  or  :)
  type any command + ENTER · TAB completes · ESC cancels
  measure NAME=VAL · /c <text> · diagnose · search <q> · theme <name>
  tools: canifol · ltspice · qucs · trace · bvsense · deadboard · chip ·
         ff · repair  (e.g.  repair load board.pcbfix.json )

Screens: """ + " · ".join(label.lower() for _k, label in SCREENS) + """
Theme: theme classic | neon | modern   (default: classic)"""
