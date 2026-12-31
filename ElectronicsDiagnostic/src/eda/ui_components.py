"""Advanced UI components for retro terminal interface.

Supports:
- Tabbed interfaces
- ASCII charts and graphs
- Multi-column layouts
- Status indicators
- Selectable lists with focus management
- Info panels arranged in grids
"""

from typing import List, Tuple, Optional, Dict, Any
from dataclasses import dataclass

# Color constants (from tui.py conventions)
class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    ITALIC = "\033[3m"
    UNDERLINE = "\033[4m"
    
    BLACK = "\033[30m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"
    
    GRAY = "\033[90m"
    RED_B = "\033[91m"
    GREEN_B = "\033[92m"
    YELLOW_B = "\033[93m"
    BLUE_B = "\033[94m"
    PURPLE = "\033[35m"
    CYAN_B = "\033[96m"
    WHITE_B = "\033[97m"
    
    AMBER = "\033[38;5;214m"
    MUTED = "\033[90m"


# Box-drawing characters
_TL = "┌"
_TR = "┐"
_BL = "└"
_BR = "┘"
_H = "─"
_V = "│"
_T = "┬"
_B = "┴"
_L = "├"
_R = "┤"
_X = "┼"


def _paint(text: str, *attrs: str) -> str:
    """Apply ANSI color/style attributes."""
    return "".join(attrs) + str(text) + C.RESET


def _fit(text: str, width: int, align: str = "<") -> str:
    """Pad/truncate text to width."""
    if len(text) > width:
        return text[:width-1] + "…"
    if align == "<":
        return text.ljust(width)
    elif align == ">":
        return text.rjust(width)
    else:
        return text.center(width)


# ───────────────────────────────────────────────────────────────────────────
# TABS
# ───────────────────────────────────────────────────────────────────────────

def render_tabs(tabs: List[Tuple[str, str]], active_tab: int, width: int, 
                active_color: str = C.CYAN_B, inactive_color: str = C.MUTED) -> str:
    """Render horizontal tabs. Returns one line.
    
    Args:
        tabs: List of (key, label) tuples
        active_tab: Index of active tab
        width: Available width
        active_color: Color for active tab
        inactive_color: Color for inactive tabs
    
    Returns: Single line with all tabs
    """
    parts = []
    for i, (key, label) in enumerate(tabs):
        if i == active_tab:
            part = _paint(f"[ {label} ]", active_color, C.BOLD)
        else:
            part = _paint(f"[ {label} ]", inactive_color)
        parts.append(part)
    
    result = "  ".join(parts)
    if len(result) > width:
        result = result[:width-1] + "…"
    return result.ljust(width)


# ───────────────────────────────────────────────────────────────────────────
# TABLES
# ───────────────────────────────────────────────────────────────────────────

@dataclass
class Column:
    """Table column descriptor."""
    name: str
    width: int
    align: str = "<"  # "<", ">", "^"
    color: Optional[str] = None


def render_table_header(columns: List[Column], sep_color: str = C.CYAN) -> str:
    """Render table header row."""
    parts = []
    for col in columns:
        text = _fit(col.name, col.width, col.align)
        if col.color:
            text = _paint(text, col.color, C.BOLD)
        else:
            text = _paint(text, C.CYAN_B, C.BOLD)
        parts.append(text)
    
    result = _paint(" │ ", sep_color).join(parts)
    sep_line = _paint(_H * len(result), sep_color)
    return result + "\n" + sep_line


def render_table_row(columns: List[Column], values: List[str], 
                    row_color: Optional[str] = None, sep_color: str = C.CYAN) -> str:
    """Render one table row."""
    parts = []
    for col, val in zip(columns, values):
        text = _fit(str(val), col.width, col.align)
        if row_color:
            text = _paint(text, row_color)
        parts.append(text)
    
    return _paint(" │ ", sep_color).join(parts)


def render_table(columns: List[Column], rows: List[List[str]], 
                max_rows: int = 10) -> List[str]:
    """Render complete table with header and rows."""
    lines = [render_table_header(columns)]
    for i, row in enumerate(rows[-max_rows:]):
        lines.append(render_table_row(columns, row))
    return lines


# ───────────────────────────────────────────────────────────────────────────
# ASCII CHARTS
# ───────────────────────────────────────────────────────────────────────────

def render_line_chart(title: str, values: List[float], width: int = 40, 
                     height: int = 8, min_val: Optional[float] = None,
                     max_val: Optional[float] = None) -> List[str]:
    """Render a simple ASCII line chart.
    
    Args:
        title: Chart title
        values: Y-axis values
        width: Chart width
        height: Chart height
        min_val: Y-axis minimum (auto if None)
        max_val: Y-axis maximum (auto if None)
    
    Returns: List of lines (chart + axis labels)
    """
    if not values:
        return [_paint(title, C.CYAN_B, C.BOLD), _paint("No data", C.MUTED)]
    
    # Auto scale
    if min_val is None:
        min_val = min(values)
    if max_val is None:
        max_val = max(values)
    
    if min_val == max_val:
        min_val -= 1
        max_val += 1
    
    # Normalize values to [0, height-1]
    range_val = max_val - min_val
    normalized = [(v - min_val) / range_val * (height - 1) for v in values]
    
    # Build chart
    lines = [_paint(title, C.CYAN_B, C.BOLD)]
    
    # Render each row
    for row in range(height - 1, -1, -1):
        line = ""
        for col in range(min(len(normalized), width)):
            if normalized[col] >= row:
                line += _paint("█", C.GREEN)
            else:
                line += " "
        # Add Y-axis label
        y_val = min_val + (row / (height - 1)) * range_val
        lines.append(f"{y_val:6.2f} │ {line}")
    
    # X-axis
    x_axis = "       └" + _paint(_H * width, C.CYAN)
    lines.append(x_axis)
    
    # X-axis labels (start, middle, end)
    x_labels = f"        {0:<{width//2}}{len(values)//2:<{width//2}}{len(values)}"
    lines.append(x_labels)
    
    return lines


def render_bar_chart(title: str, labels: List[str], values: List[float],
                    width: int = 40, height: int = 1) -> List[str]:
    """Render horizontal bar chart."""
    if not values:
        return [_paint(title, C.CYAN_B, C.BOLD), _paint("No data", C.MUTED)]
    
    max_val = max(values)
    if max_val == 0:
        max_val = 1
    
    lines = [_paint(title, C.CYAN_B, C.BOLD)]
    
    for label, val in zip(labels, values):
        bar_width = int((val / max_val) * width)
        bar = _paint("█" * bar_width, C.GREEN)
        line = f"{label:<15} │{bar:<{width}}│ {val:.1f}"
        lines.append(line)
    
    return lines


# ───────────────────────────────────────────────────────────────────────────
# STATUS INDICATORS
# ───────────────────────────────────────────────────────────────────────────

def render_status(status: str, style: str = "circle") -> str:
    """Render status indicator.
    
    Status values: "ok", "warning", "error", "unknown"
    Styles: "circle", "square", "text"
    """
    styles = {
        "ok": {"circle": "●", "square": "■", "text": "OK"},
        "warning": {"circle": "●", "square": "■", "text": "WARN"},
        "error": {"circle": "●", "square": "■", "text": "FAIL"},
        "unknown": {"circle": "●", "square": "■", "text": "?"},
    }
    
    colors = {
        "ok": C.GREEN,
        "warning": C.AMBER,
        "error": C.RED,
        "unknown": C.MUTED,
    }
    
    icon = styles.get(status, {}).get(style, "?")
    color = colors.get(status, C.MUTED)
    
    return _paint(icon, color, C.BOLD)


# ───────────────────────────────────────────────────────────────────────────
# SELECTABLE LISTS
# ───────────────────────────────────────────────────────────────────────────

@dataclass
class ListItem:
    """Item in a selectable list."""
    text: str
    color: Optional[str] = None
    selected: bool = False
    data: Optional[Any] = None


def render_list(items: List[ListItem], focus_index: int = 0, width: int = 40,
               max_items: int = 10) -> List[str]:
    """Render selectable list with focus indicator."""
    lines = []
    
    for i, item in enumerate(items[-max_items:]):
        actual_idx = len(items) - max_items + i if len(items) > max_items else i
        
        prefix = _paint("▶ ", C.CYAN_B) if actual_idx == focus_index else "  "
        text = _fit(item.text, width - 3)
        
        if item.color:
            text = _paint(text, item.color)
        
        lines.append(prefix + text)
    
    return lines


# ───────────────────────────────────────────────────────────────────────────
# INFO GRIDS
# ───────────────────────────────────────────────────────────────────────────

@dataclass
class InfoItem:
    """Key-value pair for info display."""
    label: str
    value: str
    color: Optional[str] = None


def render_info_grid(items: List[InfoItem], cols: int = 2, width: int = 80) -> List[str]:
    """Render info items in a grid."""
    col_width = (width - 2) // cols
    lines = []
    
    for i in range(0, len(items), cols):
        row_items = items[i:i+cols]
        row = ""
        for item in row_items:
            label = _fit(item.label, col_width // 2 - 2)
            value = item.value if not item.color else _paint(item.value, item.color)
            cell = f"{label} : {value}"
            row += _fit(cell, col_width)
        lines.append(row)
    
    return lines


# ───────────────────────────────────────────────────────────────────────────
# PANELS
# ───────────────────────────────────────────────────────────────────────────

def render_panel(title: str, content: List[str], width: int, 
                color: str = C.CYAN, height: Optional[int] = None) -> List[str]:
    """Render a bordered panel."""
    # Header
    header_text = _fit(f" {title} ", width - 4)
    header = _paint(_TL + _H * 2, color) + _paint(header_text, color, C.BOLD) + \
             _paint(_H * 2 + _TR, color)
    
    lines = [header]
    
    # Content
    for line in content[:height-2] if height else content:
        padded = _fit(line, width - 4)
        lines.append(_paint(_V + " ", color) + padded + _paint(" " + _V, color))
    
    # Padding
    if height:
        for _ in range(height - len(lines) - 1):
            lines.append(_paint(_V + " " * (width - 2) + _V, color))
    
    # Footer
    footer = _paint(_BL + _H * (width - 2) + _BR, color)
    lines.append(footer)
    
    return lines


# ───────────────────────────────────────────────────────────────────────────
# LAYOUTS
# ───────────────────────────────────────────────────────────────────────────

def render_hstack(*panels: List[str], gap: int = 1) -> List[str]:
    """Stack panels horizontally."""
    if not panels:
        return []
    
    max_height = max(len(p) for p in panels)
    result = []
    
    for row in range(max_height):
        line_parts = []
        for panel in panels:
            if row < len(panel):
                line_parts.append(panel[row])
            else:
                line_parts.append(" " * len(panel[0]))
        result.append((" " * gap).join(line_parts))
    
    return result


def render_vstack(*panels: List[str], gap: int = 1) -> List[str]:
    """Stack panels vertically."""
    result = []
    for i, panel in enumerate(panels):
        result.extend(panel)
        if i < len(panels) - 1:
            result.extend([""] * gap)
    return result
