"""Debug Mode - Power Rail Analysis screen for EDS TUI.

Provides comprehensive board-level diagnostics:
- ASCII schematic visualization
- Test point voltage matrix
- Live measurement values
- Diagnostic workflow steps
- Repair history log
"""

from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field
import time

# Import UI components
try:
    from . import ui_components as ui
except ImportError:
    import ui_components as ui


@dataclass
class TestPoint:
    """A test point on the board."""
    name: str
    expected_voltage: float
    actual_voltage: Optional[float] = None
    unit: str = "V"
    
    @property
    def status(self) -> str:
        """Return status: "ok", "low", "high", "unknown"."""
        if self.actual_voltage is None:
            return "unknown"
        tolerance = 0.5  # 0.5V tolerance
        if abs(self.actual_voltage - self.expected_voltage) <= tolerance:
            return "ok"
        elif self.actual_voltage < self.expected_voltage:
            return "low"
        else:
            return "high"


@dataclass
class DiagnosticStep:
    """A step in the diagnostic workflow."""
    name: str
    status: str = "pending"  # "pending", "in_progress", "done", "failed"
    notes: str = ""


@dataclass
class RepairHistoryEntry:
    """An entry in the repair history log."""
    timestamp: str
    action: str
    result: str
    notes: str = ""


@dataclass
class DebugSession:
    """Active debug session state."""
    board_model: str = "Generic Power Board"
    board_id: str = "Not specified"
    
    # Test points (TP1-TP7 in the prototype)
    test_points: List[TestPoint] = field(default_factory=lambda: [
        TestPoint("TP1", 12.0, 11.95),
        TestPoint("TP2", 5.0, None),
        TestPoint("TP3", 3.3, None),
        TestPoint("TP4", 1.8, None),
        TestPoint("TP5", 0.9, None),
        TestPoint("TP6", -5.0, None),
        TestPoint("TP7", -12.0, None),
    ])
    
    # Diagnostic workflow
    workflow_steps: List[DiagnosticStep] = field(default_factory=lambda: [
        DiagnosticStep("Check for short circuit on +5V rail"),
        DiagnosticStep("Verify UCC28DP-5 output under no-load"),
        DiagnosticStep("Check output capacitors"),
        DiagnosticStep("Replace UCC28DP-5 if needed"),
        DiagnosticStep("Re-verify all rails"),
    ])
    
    # Repair history
    history: List[RepairHistoryEntry] = field(default_factory=lambda: [
        RepairHistoryEntry("2026-12-05 14:20", "Initial Check", "OK"),
        RepairHistoryEntry("2026-12-05 14:25", "Measured TP1", "12.0V"),
        RepairHistoryEntry("2026-12-05 14:28", "TP3 Low", "3.0V instead of 3.3V"),
        RepairHistoryEntry("2026-12-05 14:28", "TP5 4.2V (FAULT)", "Abnormal"),
    ])
    
    scroll_tp: int = 0  # Scroll position for test points
    scroll_workflow: int = 0  # Scroll position for workflow
    scroll_history: int = 0  # Scroll position for history
    focus_section: str = "tp_matrix"  # "tp_matrix", "workflow", "history"
    
    input_buffer: str = ""


def render_board_schematic(width: int) -> List[str]:
    """Render ASCII board schematic."""
    lines = [
        _paint("BOARD SCHEMATIC (Simplified View)", ui.C.CYAN_B, ui.C.BOLD),
        "",
        "    ┌──────────────────────────────────┐",
        "    │   INPUT POWER (19V jack)         │",
        "    └───────────┬──────────────────────┘",
        "                │",
        "        ┌───────▼────────┐",
        "        │  UCC28DP       │  ◄─── PSU Controller",
        "        └───┬──────┬─────┘",
        "            │      │",
        "        +5V │      │ +3.3V",
        "    ┌───────┴──┐  ┌┴─────────┐",
        "    │ Rail-5V  │  │ Rail-3.3V│",
        "    └────┬─────┘  └──┬───────┘",
        "         │           │",
        "    [TP5]│       [TP3]│",
        "         │           │",
        "    Load Test → Fault?",
    ]
    return lines


def render_tp_matrix(session: DebugSession, width: int) -> List[str]:
    """Render test point voltage matrix."""
    lines = [_paint("TEST POINT MATRIX (TP1-TP7)", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    # Header
    cols = [
        ui.Column("TP", 5),
        ui.Column("EXPECTED", 12, ">"),
        ui.Column("ACTUAL", 12, ">"),
        ui.Column("STATUS", 12),
    ]
    lines.extend(ui.render_table(cols, [], max_rows=0))
    
    # Rows
    for i, tp in enumerate(session.test_points[session.scroll_tp:session.scroll_tp+7]):
        actual_str = f"{tp.actual_voltage:.2f}" if tp.actual_voltage is not None else "—"
        status = tp.status.upper()
        
        status_color = {
            "ok": ui.C.GREEN,
            "low": ui.C.AMBER,
            "high": ui.C.AMBER,
            "unknown": ui.C.MUTED,
        }.get(tp.status, ui.C.MUTED)
        
        status_str = _paint(status, status_color, ui.C.BOLD)
        
        row_data = [
            tp.name,
            f"{tp.expected_voltage:.2f} {tp.unit}",
            actual_str,
            status_str,
        ]
        lines.append(ui.render_table_row(cols, row_data))
    
    return lines


def render_live_measurements(session: DebugSession) -> List[str]:
    """Render live measurements panel."""
    lines = [_paint("LIVE MEASUREMENTS", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    items = []
    for tp in session.test_points:
        val = f"{tp.actual_voltage:.2f} V" if tp.actual_voltage else "—"
        color = {
            "ok": ui.C.GREEN,
            "low": ui.C.AMBER,
            "high": ui.C.AMBER,
            "unknown": ui.C.MUTED,
        }.get(tp.status, ui.C.MUTED)
        items.append(ui.InfoItem(tp.name, val, color))
    
    lines.extend(ui.render_info_grid(items, cols=2, width=40))
    return lines


def render_board_info() -> List[str]:
    """Render board information panel."""
    lines = [_paint("BOARD INFORMATION", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    items = [
        ui.InfoItem("Board ID", "Not specified", ui.C.MUTED),
        ui.InfoItem("Board Type", "Mainboard", ui.C.CYAN),
        ui.InfoItem("Input Power", "+19V DC", ui.C.GREEN),
        ui.InfoItem("CPU", "Intel i5/i7", ui.C.MUTED),
        ui.InfoItem("Memory", "DDR4", ui.C.MUTED),
        ui.InfoItem("OS", "Windows 11", ui.C.MUTED),
    ]
    
    lines.extend(ui.render_info_grid(items, cols=1, width=40))
    return lines


def render_diagnostic_workflow(session: DebugSession, width: int) -> List[str]:
    """Render diagnostic workflow steps."""
    lines = [_paint("DIAGNOSTIC WORKFLOW", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    for i, step in enumerate(session.workflow_steps[session.scroll_workflow:session.scroll_workflow+5]):
        prefix = {
            "pending": _paint("○ ", ui.C.MUTED),
            "in_progress": _paint("◐ ", ui.C.AMBER, ui.C.BOLD),
            "done": _paint("● ", ui.C.GREEN, ui.C.BOLD),
            "failed": _paint("✗ ", ui.C.RED, ui.C.BOLD),
        }.get(step.status, "? ")
        
        text = _fit(step.name, width - 10)
        lines.append(prefix + text)
    
    return lines


def render_repair_history(session: DebugSession, width: int) -> List[str]:
    """Render repair history log."""
    lines = [_paint("REPAIR HISTORY", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    for entry in session.history[session.scroll_history:session.scroll_history+5]:
        time_str = _fit(entry.timestamp, 18)
        action_str = _fit(entry.action, 20)
        result_str = entry.result
        
        lines.append(f"{_paint(time_str, ui.C.MUTED)}  {action_str}  {result_str}")
    
    return lines


# Helper function
def _paint(text: str, *attrs: str) -> str:
    """Apply ANSI colors."""
    return "".join(attrs) + str(text) + ui.C.RESET


def _fit(text: str, width: int) -> str:
    """Fit text to width."""
    if len(text) > width:
        return text[:width-1] + "…"
    return text.ljust(width)


# ───────────────────────────────────────────────────────────────────────────
# MAIN SCREEN RENDERER
# ───────────────────────────────────────────────────────────────────────────

def render_debug_mode(session: DebugSession, width: int, height: int) -> List[str]:
    """Render complete Debug Mode screen.
    
    Layout:
    ┌─────────────────────┬──────────────────┐
    │  Board Schematic    │  Info Panels     │
    ├─────────────────────┼──────────────────┤
    │  TP Matrix          │  Live Measure    │
    ├─────────────────────┴──────────────────┤
    │  Diagnostic Workflow                  │
    ├───────────────────────────────────────┤
    │  Repair History                       │
    └───────────────────────────────────────┘
    """
    all_lines = []
    
    # Header
    header = _paint(f"EDS - Debug Mode: Power Rail Analysis", ui.C.CYAN_B, ui.C.BOLD)
    all_lines.append(header)
    board_desc = _paint(f"Board: {session.board_model}", ui.C.MUTED)
    all_lines.append(board_desc)
    all_lines.append("")
    
    col_width = (width - 2) // 2
    
    # Top row: schematic + info
    schematic = render_board_schematic(col_width)
    info = render_board_info()
    top_row = ui.render_hstack(schematic, info, gap=2)
    all_lines.extend(top_row)
    all_lines.append("")
    
    # Middle row: TP matrix + live measurements
    tp_matrix = render_tp_matrix(session, col_width)
    live = render_live_measurements(session)
    mid_row = ui.render_hstack(tp_matrix, live, gap=2)
    all_lines.extend(mid_row)
    all_lines.append("")
    
    # Workflow section
    workflow = render_diagnostic_workflow(session, width)
    all_lines.extend(workflow)
    all_lines.append("")
    
    # History section
    history = render_repair_history(session, width)
    all_lines.extend(history)
    
    # Footer
    all_lines.append("")
    all_lines.append(_paint("N: Next  B: Back  M: Measurements  H: History  C: Components  F1: Help  ESC: Exit", ui.C.MUTED))
    
    return all_lines
