"""Measurement Manager screen for EDS TUI.

Provides comprehensive measurement tracking:
- Quick measurement input
- Measurement history table
- Voltage trend charts
- Notes and actions
"""

from typing import List, Optional, Tuple
from dataclasses import dataclass, field
import time

try:
    from . import ui_components as ui
except ImportError:
    import ui_components as ui


@dataclass
class Measurement:
    """A recorded measurement."""
    timestamp: str
    point: str
    value: float
    unit: str
    provenance: str = "manual"  # "manual", "instrument", "calculated"
    expected: Optional[float] = None
    status: str = "unknown"  # "ok", "low", "high", "unknown"
    
    @property
    def status_icon(self) -> str:
        """Return status indicator."""
        icons = {
            "ok": "✓",
            "low": "↓",
            "high": "↑",
            "unknown": "?",
        }
        return icons.get(self.status, "?")


@dataclass
class MeasurementSession:
    """Active measurement session."""
    case_id: int = 1
    case_title: str = "Power Supply Repair"
    
    # Measurement history
    measurements: List[Measurement] = field(default_factory=lambda: [
        Measurement("14:28", "TP6", 4.62, "V", expected=5.0, status="low"),
        Measurement("14:30", "TP6", 4.95, "V", expected=5.0, status="ok"),
        Measurement("14:33", "TP6", 5.01, "V", expected=5.0, status="ok"),
        Measurement("14:36", "TP6", 5.00, "V", expected=5.0, status="ok"),
    ])
    
    # Quick measurement UI state
    test_points: List[str] = field(default_factory=lambda: [
        "TP6 : +5V Output",
        "TP3 : +3.3V Output",
        "TP1 : +12V Input",
        "TP5 : -5V Output",
    ])
    selected_point: int = 0
    input_value: str = ""
    input_unit: str = "V"
    
    # Notes
    notes: List[str] = field(default_factory=lambda: [
        "Voltage drop detected on +5V rail.",
        "Check load and capacitor.",
    ])
    
    # Scroll positions
    scroll_history: int = 0
    scroll_actions: int = 0
    
    # Focus
    focus_section: str = "quick_input"  # "quick_input", "history", "trend", "actions"


def _paint(text: str, *attrs: str) -> str:
    """Apply ANSI colors."""
    return "".join(attrs) + str(text) + ui.C.RESET


def _fit(text: str, width: int, align: str = "<") -> str:
    """Fit text to width."""
    if len(text) > width:
        return text[:width-1] + "…"
    if align == "<":
        return text.ljust(width)
    elif align == ">":
        return text.rjust(width)
    else:
        return text.center(width)


def render_quick_measurement(session: MeasurementSession, width: int) -> List[str]:
    """Render quick measurement input panel."""
    lines = [_paint("QUICK MEASUREMENT", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    # Test point dropdown
    lines.append(_paint("Test Point:", ui.C.CYAN))
    for i, tp in enumerate(session.test_points):
        prefix = _paint("▶ ", ui.C.AMBER, ui.C.BOLD) if i == session.selected_point else "  "
        lines.append(prefix + tp)
    
    lines.append("")
    lines.append(_paint("Value:", ui.C.CYAN))
    lines.append(_paint("│", ui.C.CYAN) + " " + session.input_value + " " + session.input_unit)
    
    lines.append("")
    lines.append(_paint("[ Save Measurement ]", ui.C.GREEN_B))
    
    return lines


def render_measurement_history(session: MeasurementSession, width: int) -> List[str]:
    """Render measurement history table."""
    lines = [_paint("MEASUREMENT HISTORY (TP6)", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    # Header
    cols = [
        ui.Column("TIME", 10),
        ui.Column("VALUE", 12, ">"),
        ui.Column("EXPECTED", 12, ">"),
        ui.Column("STATUS", 10),
    ]
    
    # Header line
    header_parts = []
    for col in cols:
        text = _fit(col.name, col.width, col.align)
        text = _paint(text, ui.C.CYAN_B, ui.C.BOLD)
        header_parts.append(text)
    lines.append(_paint(" │ ", ui.C.CYAN).join(header_parts))
    lines.append(_paint(_make_line(width - 2), ui.C.CYAN))
    
    # Data rows
    for m in session.measurements[-8:]:
        status_color = {
            "ok": ui.C.GREEN,
            "low": ui.C.AMBER,
            "high": ui.C.AMBER,
            "unknown": ui.C.MUTED,
        }.get(m.status, ui.C.MUTED)
        
        status_str = _paint(f"{m.status_icon} {m.status.upper()}", status_color)
        expected_str = f"{m.expected:.2f}" if m.expected else "—"
        
        row_data = [
            m.timestamp,
            f"{m.value:.2f} {m.unit}",
            expected_str,
            status_str,
        ]
        
        row_parts = []
        for col, val in zip(cols, row_data):
            text = _fit(str(val), col.width, col.align)
            row_parts.append(text)
        lines.append(_paint(" │ ", ui.C.CYAN).join(row_parts))
    
    return lines


def render_voltage_trend(session: MeasurementSession, width: int) -> List[str]:
    """Render voltage trend chart."""
    lines = [_paint("VOLTAGE TREND (TP6)", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    # Extract values for chart
    values = [m.value for m in session.measurements]
    
    if values:
        min_val = min(values) - 0.5
        max_val = max(values) + 0.5
        
        # Simple ASCII line chart
        height = 6
        range_val = max_val - min_val
        
        # Build chart row by row
        for row in range(height - 1, -1, -1):
            line = ""
            for i, val in enumerate(values):
                normalized = (val - min_val) / range_val
                if normalized >= (row / (height - 1)):
                    line += _paint("█", ui.C.GREEN)
                else:
                    line += " "
            
            # Y-axis label
            y_val = min_val + (row / (height - 1)) * range_val
            lines.append(f"{y_val:5.2f}V │ {line}")
        
        # X-axis
        lines.append(f"       └" + _paint("─" * len(values), ui.C.CYAN))
        # hoisted: same-quote nesting inside an f-string is a <=3.11 SyntaxError
        axis_labels = " ".join(str(i) for i in range(len(values)))
        lines.append(f"        {axis_labels}")
    else:
        lines.append(_paint("No measurements yet", ui.C.MUTED))
    
    return lines


def render_notes_and_actions(session: MeasurementSession, width: int) -> List[str]:
    """Render notes and actions panel."""
    lines = [_paint("NOTES & ACTIONS", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    # Notes
    lines.append(_paint("Notes:", ui.C.CYAN))
    for note in session.notes:
        lines.append(_paint("▪ ", ui.C.AMBER) + note)
    
    lines.append("")
    lines.append(_paint("Actions:", ui.C.CYAN))
    
    actions = [
        "1. Add Measurement",
        "2. View Details",
        "3. Export Report",
        "4. Back",
    ]
    
    for action in actions:
        lines.append(action)
    
    return lines


def _make_line(width: int) -> str:
    """Create a horizontal line."""
    return "─" * width


# ───────────────────────────────────────────────────────────────────────────
# MAIN SCREEN RENDERER
# ───────────────────────────────────────────────────────────────────────────

def render_measurement_manager(session: MeasurementSession, width: int, 
                               height: int) -> List[str]:
    """Render complete Measurement Manager screen.
    
    Layout:
    ┌────────────────┬──────────────────────┐
    │ Quick Measure  │ Voltage Trend        │
    │                │                      │
    ├────────────────┼──────────────────────┤
    │ Measurement    │ Notes & Actions      │
    │ History        │                      │
    └────────────────┴──────────────────────┘
    """
    all_lines = []
    
    # Header
    header = _paint(f"EDS - Measurement Manager", ui.C.CYAN_B, ui.C.BOLD)
    all_lines.append(header)
    desc = _paint(f"Case #{session.case_id}: {session.case_title}", ui.C.MUTED)
    all_lines.append(desc)
    all_lines.append("")
    
    col_width = (width - 2) // 2
    
    # Top row: Quick input + Trend chart
    quick = render_quick_measurement(session, col_width)
    trend = render_voltage_trend(session, col_width)
    top_row = ui.render_hstack(quick, trend, gap=2)
    all_lines.extend(top_row)
    all_lines.append("")
    
    # Bottom row: History + Notes/Actions
    history = render_measurement_history(session, col_width)
    actions = render_notes_and_actions(session, col_width)
    bottom_row = ui.render_hstack(history, actions, gap=2)
    all_lines.extend(bottom_row)
    
    # Footer
    all_lines.append("")
    all_lines.append(_paint("N: Next  B: Back  M: Measurements  H: History  C: Components  F1: Help  ESC: Exit", ui.C.MUTED))
    
    return all_lines
