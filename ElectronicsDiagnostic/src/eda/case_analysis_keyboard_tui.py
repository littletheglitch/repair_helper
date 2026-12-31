"""Keyboard-driven case analysis TUI with Tab/Shift+Tab navigation.

Pure keyboard interaction — no mouse. Navigate between analysis sections
using Tab (next) and Shift+Tab (previous). Each section has focused actions
and state that persists during the analysis workflow.

Sections (in order):
  1. INPUT        — multi-line editor for fault description / pasted report
  2. ANALYSIS     — extracted signals, components, symptoms, error codes
  3. ACTIONS      — suggested next steps (measure, search, diagnose,
                    apply to case) — Enter runs the HIGHLIGHTED entry
  4. BOARD        — the case's attached boardview/netlist rails
                    (rail list with expected voltages, attach hints)
  5. HISTORY      — timeline of changes in this session
  6. QUICK-HELP   — inline keyboard reference

Focus states:
  - 'input'       — in the input editor (can type freely, Tab = next focus)
  - 'section'     — a collapsed section (Up/Down = scroll, Enter = expand)
  - 'actions'     — action list (Up/Down = navigate, Enter = select)
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict, Tuple, Any

from . import text_analyzer as TX
from . import case_management as CM
from . import database
from . import measurements as M
from . import sessions
from . import board_assist as BA


class FocusState(str, Enum):
    """Current keyboard focus point in the analysis UI."""
    INPUT = "input"
    ANALYSIS = "analysis"
    ACTIONS = "actions"
    BOARD = "board"
    HISTORY = "history"
    HELP = "help"


@dataclass
class AnalysisSnapshot:
    """One analysis result + metadata."""
    text: str
    result: Dict[str, Any]
    timestamp: str
    case_id: Optional[int] = None


@dataclass
class KeyboardAnalysisState:
    """State machine for keyboard-driven case analysis.
    
    Tracks:
    - Current focus (which section has keyboard)
    - Input buffer (what the user has typed so far)
    - Analysis results (extracted signals, symptoms, etc.)
    - Navigation history (for undo/back)
    - Scroll position within each section
    """
    focus: FocusState = FocusState.INPUT
    input_text: str = ""
    input_lines: List[str] = field(default_factory=list)
    input_cursor_line: int = 0
    input_cursor_col: int = 0
    
    # Latest analysis (from text_analyzer.analyze)
    analysis_result: Optional[Dict[str, Any]] = None
    analysis_text: str = ""
    
    # History of analyses in this session
    history: List[AnalysisSnapshot] = field(default_factory=list)
    
    # Scroll positions per section (for Up/Down in section views)
    scroll_analysis: int = 0
    scroll_actions: int = 0
    scroll_history: int = 0
    scroll_board: int = 0
    
    # Current case context
    case_id: Optional[int] = None
    case_session: Optional[CM.Case] = None
    
    # UI hints / status
    last_action: str = ""
    last_action_time: float = 0.0
    last_output: str = ""
    error_message: str = ""
    
    def elapsed_since_action(self) -> float:
        """How long since the last action (in seconds). Used to fade hints."""
        return time.time() - self.last_action_time


# Global instance (per session)
_state: KeyboardAnalysisState = KeyboardAnalysisState()


def reset_state(case_id: Optional[int] = None) -> None:
    """Reset to a fresh analysis state."""
    global _state
    _state = KeyboardAnalysisState(case_id=case_id)


def set_focus(focus: FocusState) -> None:
    """Move keyboard focus to a section."""
    global _state
    _state.focus = focus


def get_focus() -> FocusState:
    """Current keyboard focus."""
    return _state.focus


def on_input_char(ch: str) -> None:
    """User typed a character in INPUT section."""
    global _state
    if _state.focus != FocusState.INPUT:
        return
    
    # Simple line-based editor
    if ch == "\n":
        # Newline
        rest = _state.input_text[_state.input_cursor_col:]
        _state.input_text = (
            _state.input_text[:_state.input_cursor_col] + "\n" + rest
        )
        _state.input_lines = _state.input_text.split("\n")
        _state.input_cursor_line += 1
        _state.input_cursor_col = 0
    elif ch == "\b":
        # Backspace
        if _state.input_cursor_col > 0:
            _state.input_text = (
                _state.input_text[:_state.input_cursor_col - 1] +
                _state.input_text[_state.input_cursor_col:]
            )
            _state.input_cursor_col -= 1
        elif _state.input_cursor_line > 0:
            _state.input_cursor_line -= 1
            _state.input_cursor_col = len(_state.input_lines[_state.input_cursor_line])
            _state.input_text = "\n".join(_state.input_lines)
    else:
        # Regular character
        _state.input_text = (
            _state.input_text[:_state.input_cursor_col] + ch +
            _state.input_text[_state.input_cursor_col:]
        )
        _state.input_cursor_col += 1
    
    _state.input_lines = _state.input_text.split("\n")


def on_tab_key(shift: bool = False) -> None:
    """User pressed Tab (or Shift+Tab for reverse)."""
    global _state
    
    focus_order = [
        FocusState.INPUT,
        FocusState.ANALYSIS,
        FocusState.ACTIONS,
        FocusState.BOARD,
        FocusState.HISTORY,
        FocusState.HELP,
    ]

    try:
        idx = focus_order.index(_state.focus)
    except ValueError:
        idx = 0

    if shift:
        idx = (idx - 1) % len(focus_order)
    else:
        idx = (idx + 1) % len(focus_order)

    _state.focus = focus_order[idx]
    _state.scroll_analysis = 0  # Reset scroll when changing focus
    _state.scroll_actions = 0
    _state.scroll_history = 0
    _state.scroll_board = 0


def on_arrow_key(direction: str) -> None:
    """User pressed Up/Down/Left/Right arrow key."""
    global _state
    
    if _state.focus == FocusState.INPUT:
        # In input, arrows move cursor or scroll lines
        if direction == "up" and _state.input_cursor_line > 0:
            _state.input_cursor_line -= 1
        elif direction == "down" and _state.input_cursor_line < len(_state.input_lines) - 1:
            _state.input_cursor_line += 1
        elif direction == "left" and _state.input_cursor_col > 0:
            _state.input_cursor_col -= 1
        elif direction == "right":
            line = _state.input_lines[_state.input_cursor_line] if _state.input_cursor_line < len(_state.input_lines) else ""
            if _state.input_cursor_col < len(line):
                _state.input_cursor_col += 1
    
    elif _state.focus == FocusState.ANALYSIS:
        if direction == "up":
            _state.scroll_analysis = max(0, _state.scroll_analysis - 1)
        elif direction == "down":
            _state.scroll_analysis += 1
    
    elif _state.focus == FocusState.ACTIONS:
        if direction == "up":
            _state.scroll_actions = max(0, _state.scroll_actions - 1)
        elif direction == "down":
            _state.scroll_actions += 1

    elif _state.focus == FocusState.BOARD:
        if direction == "up":
            _state.scroll_board = max(0, _state.scroll_board - 1)
        elif direction == "down":
            _state.scroll_board += 1

    elif _state.focus == FocusState.HISTORY:
        if direction == "up":
            _state.scroll_history = max(0, _state.scroll_history - 1)
        elif direction == "down":
            _state.scroll_history += 1


def on_enter_key() -> Tuple[str, str]:
    """User pressed Enter. Returns (action, detail) for the caller to handle."""
    global _state
    
    if _state.focus == FocusState.INPUT:
        # Trigger analysis on the input text
        return ("analyze", _state.input_text)
    
    elif _state.focus == FocusState.ANALYSIS:
        # Could expand/collapse or show detail
        return ("show_analysis_detail", "")
    
    elif _state.focus == FocusState.ACTIONS:
        # Execute the selected action
        return ("execute_action", "")
    
    return ("", "")


def run_analysis(text: str) -> None:
    """Run the text analyzer and store the result."""
    global _state
    
    if not text.strip():
        _state.error_message = "Input is empty. Paste or type a fault description."
        return
    
    try:
        result = TX.analyze(text)
        _state.analysis_result = result
        _state.analysis_text = text
        
        # Record in history
        snapshot = AnalysisSnapshot(
            text=text,
            result=result,
            timestamp=time.strftime("%H:%M:%S"),
            case_id=_state.case_id
        )
        _state.history.append(snapshot)
        
        # Clear error
        _state.error_message = ""
        _state.last_action = "Analysis complete"
        _state.last_action_time = time.time()
        
        # Auto-advance to analysis results
        _state.focus = FocusState.ANALYSIS
        _state.scroll_analysis = 0
        
    except Exception as e:
        _state.error_message = f"Analysis failed: {str(e)}"
        _state.last_action = "Error"
        _state.last_action_time = time.time()


def apply_to_case() -> str:
    """Apply the latest analysis result to the active case.

    Records every extracted measurement and every NEW symptom on the
    case via the same tables the conversation engine uses (measurements
    + symptoms). Returns a user-facing status message.
    """
    global _state

    if not _state.analysis_result:
        return "no analysis to apply — run one first (Enter on INPUT)"
    if not _state.case_id:
        return "no active case — open one first (case open <id>)"

    result = _state.analysis_result
    added_meas = 0
    dup_meas = 0
    added_sym = 0

    # 1. Measurements — judged dicts with rail/value/unit keys (the
    #    same shape conversation.handle stores). v1.1.7: deduplicated
    #    against what the case ALREADY has — re-running Apply used to
    #    insert the same readings a second time (symptoms were deduped,
    #    measurements were not).
    try:
        existing = [(m.name.upper(), float(m.value), (m.unit or "").lower())
                    for m in M.list_for(_state.case_id)]
    except Exception:
        existing = []
    for jm in result.get("measurements") or []:
        if jm.get("value") is None:
            continue
        try:
            name = (jm.get("rail") or jm.get("name") or "?").upper()
            unit = (jm.get("unit")
                    or ("ohm" if jm.get("kind") == "resistance" else "V")).lower()
            value = float(jm.get("value"))
            key = (name, value, unit)
            if any(e[0] == key[0] and e[2] == key[2]
                   and abs(e[1] - key[1]) <= 1e-6 * max(1.0, abs(key[1]))
                   for e in existing):
                dup_meas += 1
                continue
            M.add(_state.case_id, {
                "name": jm.get("rail") or jm.get("name") or "?",
                "value": jm.get("value"),
                "unit": jm.get("unit")
                        or ("ohm" if jm.get("kind") == "resistance" else "V"),
                "raw_text": (_state.analysis_text or "")[:120],
            })
            existing.append(key)
            added_meas += 1
        except Exception:
            pass

    # 2. Symptoms — deduped against what the case already has.
    try:
        existing = list(sessions.symptoms(_state.case_id) or [])
    except Exception:
        existing = []
    for sym in result.get("symptoms") or []:
        if sym in existing:
            continue
        try:
            sessions.add_symptom(_state.case_id, sym)
            existing.append(sym)
            added_sym += 1
        except Exception:
            pass

    msg = (f"Applied to case #{_state.case_id}: {added_meas} measurements"
           + (f" ({dup_meas} duplicates skipped)" if dup_meas else "")
           + f", {added_sym} new symptoms")
    _state.last_action = msg
    _state.last_action_time = time.time()
    return msg


def format_analysis_view(width: int, height: int) -> List[str]:
    """Format the analysis result for display (scrollable, read-only)."""
    if not _state.analysis_result:
        return ["(no analysis yet)"]
    
    lines: List[str] = []
    r = _state.analysis_result
    
    # Device
    if r.get("device"):
        lines.append("┌─ DEVICE")
        for k, v in r["device"].items():
            if v:
                lines.append(f"  {k}: {v}")
        lines.append("")
    
    # Symptoms
    if r.get("symptoms"):
        lines.append("┌─ SYMPTOMS")
        for sym in r["symptoms"]:
            lines.append(f"  · {sym}")
        lines.append("")
    
    # Fault category
    if r.get("fault_category"):
        lines.append(f"┌─ FAULT CATEGORY: {r['fault_category']}")
        if r.get("subsystem"):
            lines.append(f"   subsystem: {r['subsystem']}")
        lines.append("")
    
    # Signals
    if r.get("signals"):
        lines.append("┌─ SIGNALS DETECTED")
        for sig in r["signals"][:8]:
            lines.append(f"  · {sig}")
        if len(r["signals"]) > 8:
            lines.append(f"  · ... +{len(r['signals']) - 8} more")
        lines.append("")
    
    # Components
    if r.get("components"):
        lines.append("┌─ COMPONENTS")
        for comp in r["components"][:8]:
            lines.append(f"  · {comp}")
        if len(r["components"]) > 8:
            lines.append(f"  · ... +{len(r['components']) - 8} more")
        lines.append("")
    
    # Measurements
    if r.get("measurements"):
        lines.append("┌─ EMBEDDED MEASUREMENTS")
        for meas in r["measurements"][:6]:
            lines.append(f"  · {meas}")
        if len(r["measurements"]) > 6:
            lines.append(f"  · ... +{len(r['measurements']) - 6} more")
        lines.append("")
    
    # Error codes
    if r.get("error_codes"):
        lines.append("┌─ ERROR CODES")
        for code in r["error_codes"]:
            lines.append(f"  · {code}")
        lines.append("")
    
    # Confidence / notes
    conf = r.get("confidence", {})
    if conf:
        lines.append(f"┌─ CONFIDENCE: {conf.get('overall', '?')}")
        if conf.get("missing"):
            lines.append(f"   still need: {', '.join(conf['missing'][:3])}")
        lines.append("")
    
    # Apply scroll offset
    if _state.scroll_analysis < len(lines):
        lines = lines[_state.scroll_analysis:]
    
    # Clip to height
    return lines[:height]


def format_actions_view(width: int, height: int) -> List[str]:
    """Format suggested next actions."""
    lines: List[str] = []

    acts = _current_actions()
    if not acts:
        return ["(run analysis first)"]

    for i, (label, cmd) in enumerate(acts):
        marker = "→" if _state.scroll_actions == i else " "
        lines.append(f"  {marker} {label:<30} [{cmd}]")

    if _state.last_output:
        lines.append("")
        lines.append("  ── output ──")
        lines.extend(f"  {ln}" for ln in _state.last_output.splitlines()[:6])

    return lines[:height]


def _current_actions() -> List[Tuple[str, str]]:
    """(label, command) pairs offered by the ACTIONS section.

    Shared by the renderer and the executor so the highlighted entry
    (scroll_actions) always matches what Enter actually runs.
    """
    if not _state.analysis_result:
        return []
    r = _state.analysis_result
    actions: List[Tuple[str, str]] = []

    if r.get("measurements"):
        actions.append(("Verify measurements", "measure"))
    if r.get("components"):
        actions.append(("Check component", f"search {r['components'][0]}"))
    if r.get("fault_category"):
        actions.append(("Search knowledge base", f"search {r['fault_category']}"))
    actions.append(("Apply to case", "apply"))
    actions.append(("Run diagnosis", "diagnose"))
    actions.append(("Clear and retry", "clear"))
    return actions


def run_selected_action() -> str:
    """Execute the highlighted ACTIONS entry. Returns a status line.

    The pre-1.1.6 build ignored the selection and always applied to the
    case; now each entry runs its own handler.
    """
    global _state
    acts = _current_actions()
    if not acts:
        return "no actions — run an analysis first (Enter on INPUT)"
    i = min(max(0, _state.scroll_actions), len(acts) - 1)
    _label, cmd = acts[i]
    verb = cmd.split(" ", 1)[0]

    if verb == "apply":
        return apply_to_case()

    if verb == "clear":
        _state.input_text = ""
        _state.input_lines = []
        _state.input_cursor_line = 0
        _state.input_cursor_col = 0
        _state.analysis_result = None
        _state.analysis_text = ""
        _state.focus = FocusState.INPUT
        return "input cleared — type a new fault description"

    if verb == "search":
        query = cmd.split(" ", 1)[1] if " " in cmd else ""
        try:
            from . import knowledge_base as KB
            hits = KB.search_facts(query, limit=3)
            if hits:
                _state.last_output = "\n".join(
                    f"[{h.get('provenance', '?')}] "
                    f"{str(h.get('topic') or h.get('fact', ''))[:64]}"
                    for h in hits)
                return f"{len(hits)} knowledge hits for '{query}'"
            _state.last_output = ""
            return f"no knowledge hits for '{query}'"
        except Exception as e:
            return f"search failed: {e}"

    if verb == "measure":
        for jm in _state.analysis_result.get("measurements") or []:
            if jm.get("value") is None:
                continue
            try:
                M.add(_state.case_id, {
                    "name": jm.get("rail") or jm.get("name") or "?",
                    "value": jm.get("value"),
                    "unit": jm.get("unit") or "V",
                    "raw_text": (_state.analysis_text or "")[:120],
                })
                return (f"recorded {jm.get('rail')} = {jm.get('value')} "
                        f"{jm.get('unit') or 'V'} on case #{_state.case_id}")
            except Exception as e:
                return f"could not record measurement: {e}"
        return "no numeric measurement found in the analysis"

    if verb == "diagnose":
        if not _state.case_id:
            return "no active case — open one first (case open <id>)"
        try:
            from . import reasoning as RS
            syms = sessions.symptoms(_state.case_id) or []
            ms = M.list_for(_state.case_id)
            if not syms and not ms:
                return ("case has no symptoms/measurements yet — "
                        "apply the analysis first")
            analysis = RS.analyze(_state.case_id, syms, ms)
            hyps = getattr(analysis, "hypotheses", []) or []
            if hyps:
                lines = [f"{getattr(h, 'name', '?')} "
                         f"({float(getattr(h, 'probability', 0)):.0%})"
                         for h in hyps[:3]]
                _state.last_output = "\n".join(lines)
                return f"top hypothesis: {lines[0]} — see DIAGNOSIS screen"
            _state.last_output = ""
            return "diagnosis produced no hypotheses — add measurements"
        except Exception as e:
            return f"diagnosis failed: {e}"

    return f"unknown action '{cmd}'"


def format_board_view(width: int, height: int) -> List[str]:
    """Format the case's attached boardview rails (read-only, scrollable).

    Mirrors board_assist.rails_list so the keyboard analysis flow can
    see WHICH rails the attached board must show before probing.
    """
    lines: List[str] = []
    if not _state.case_id:
        return ["(no active case — attach a board with 'case boardview <path>')"]
    try:
        row = BA.active_row(_state.case_id)
        nrow = BA.active_netlist_row(_state.case_id)
        if not row and not nrow:
            return ["(no board attached to this case)",
                    "  attach one:  case boardview <path.pcbfix.json>",
                    "               case netlist <path.cir>"]
        src = row or nrow
        lines.append(f"attached: {src['title'] or src['path']} "
                     f"({src['n_components']} parts · {src['n_nets']} nets)")
        lines.append("")
        report = BA.rails_list(_state.case_id)
        lines.extend(report.splitlines())
        lines.append("")
        lines.append("rail inject/check run from the case chat or CLI:")
        lines.append("  rail inject <net> <volts>   rail check <net> <reading>")
    except Exception as e:
        lines.append(f"board view failed: {e}")
    if _state.scroll_board:
        lines = lines[_state.scroll_board:]
    return lines[:height]


def format_history_view(width: int, height: int) -> List[str]:
    """Format analysis history."""
    lines: List[str] = []
    
    if not _state.history:
        return ["(no history yet)"]
    
    for snapshot in _state.history:
        lines.append(f"┌─ {snapshot.timestamp}  (case #{snapshot.case_id})")
        lines.append(f"   {snapshot.text[:60]}{'…' if len(snapshot.text) > 60 else ''}")
        lines.append("")
    
    if _state.scroll_history < len(lines):
        lines = lines[_state.scroll_history:]
    
    return lines[:height]


def format_help_view(width: int) -> List[str]:
    """Keyboard shortcut hints."""
    return [
        "TAB            → Next section",
        "Shift+TAB      ← Previous section",
        "Arrow keys     ↑↓← → Navigate / scroll",
        "Enter          ✓ Analyze / Execute selected action",
        "Ctrl+C         ⊗ Clear input",
        "",
        "Sections: INPUT → ANALYSIS → ACTIONS → BOARD → HISTORY → HELP",
        "Current focus: " + _state.focus.value.upper(),
        "Status: " + (_state.last_action if time.time() - _state.last_action_time < 3 else ""),
        "Error: " + (_state.error_message if _state.error_message else "(none)"),
    ]


def handle_key(key: str) -> Dict[str, Any]:
    """Process a single keyboard input in case analysis mode.
    
    Args:
        key: The key code (TAB, SHIFT_TAB, UP, DOWN, LEFT, RIGHT, ENTER, etc.)
    
    Returns:
        Dict with possible keys:
        - 'update': True if screen needs redraw
        - 'command': Command to execute (apply, back, quit, etc.)
        - 'back_to_nav': True to return to main navigation
        - 'quit': True to exit completely
    """
    global _state
    result = {"update": True}
    
    # --- Tab: cycle to next section ---
    if key == "TAB":
        on_tab_key(shift=False)
        _state.last_action = f"Moved to {_state.focus.value}"
        _state.last_action_time = time.time()
        return result
    
    # --- Shift+Tab: cycle to previous section ---
    if key == "SHIFT_TAB":
        on_tab_key(shift=True)
        _state.last_action = f"Moved to {_state.focus.value}"
        _state.last_action_time = time.time()
        return result
    
    # --- Arrow keys: navigation / scroll within current section ---
    if key in ("UP", "DOWN", "LEFT", "RIGHT"):
        on_arrow_key(key.lower())
        _state.last_action_time = time.time()
        return result
    
    # --- Enter: analyze or execute action ---
    if key == "ENTER":
        if _state.focus == FocusState.INPUT:
            # Analyze the input text
            run_analysis(_state.input_text)
            _state.last_action = "Analysis complete"
            _state.last_action_time = time.time()
        elif _state.focus == FocusState.ACTIONS:
            # Run the HIGHLIGHTED action (selection-aware)
            msg = run_selected_action()
            _state.last_action = msg
            if msg.startswith(("Applied to case", "recorded")):
                result["command"] = "apply"
            _state.last_action_time = time.time()
        elif _state.focus == FocusState.BOARD:
            _state.last_action = "board: use 'rail <net>' / 'rail inject' in chat"
            _state.last_action_time = time.time()
        return result
    
    # --- Ctrl+C: clear input or back to nav ---
    if key == "CTRL_C":
        if _state.focus == FocusState.INPUT and _state.input_text:
            _state.input_text = ""
            _state.input_lines = []
            _state.input_cursor_line = 0
            _state.input_cursor_col = 0
            _state.last_action = "Input cleared"
        else:
            result["back_to_nav"] = True
        _state.last_action_time = time.time()
        return result
    
    # --- Escape: return to main navigation ---
    if key == "ESC":
        result["back_to_nav"] = True
        return result
    
    # --- q or Ctrl+D: quit ---
    if key in ("q", "CTRL_D"):
        result["quit"] = True
        return result
    
    # --- Regular character: add to input (if in INPUT focus) ---
    if _state.focus == FocusState.INPUT and len(key) == 1 and key.isprintable():
        on_input_char(key)
        _state.last_action_time = time.time()
        return result
    
    # --- Backspace: delete character ---
    if key == "BACKSPACE" and _state.focus == FocusState.INPUT:
        if _state.input_text:
            _state.input_text = _state.input_text[:-1]
            _state.input_lines = _state.input_text.split("\n")
            _state.input_cursor_col = max(0, _state.input_cursor_col - 1)
            _state.last_action_time = time.time()
        return result
    
    return result
