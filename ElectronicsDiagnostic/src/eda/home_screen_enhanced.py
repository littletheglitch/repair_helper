"""Enhanced Home Screen for EDS TUI.

Main menu with 9 diagnostic tools:
1. Debug Mode - Power Rail Analysis
2. Measurement Manager - Track voltages/parameters
3. Software Manager - Manage drivers/tools
4. Driver Manager - Install/update drivers
5. Image Manager - Manage BIOS/firmware images
6. USB Manager - Manage portable tools
7. System Info - Hardware/software inventory
8. Settings - Configure preferences
9. Help - User documentation
"""

from typing import List, Optional
from dataclasses import dataclass, field
from enum import Enum

try:
    from . import ui_components as ui
except ImportError:
    import ui_components as ui


class MenuItem:
    """A menu item in the home screen."""
    
    def __init__(self, key: str, name: str, description: str, 
                 category: str = "General", status: str = "ready"):
        self.key = key
        self.name = name
        self.description = description
        self.category = category
        self.status = status  # "ready", "busy", "error", "new"
    
    @property
    def status_icon(self) -> tuple:
        """Return (icon, color) for status."""
        icons = {
            "ready": ("●", ui.C.GREEN),
            "busy": ("◐", ui.C.AMBER, ui.C.BOLD),
            "error": ("✗", ui.C.RED, ui.C.BOLD),
            "new": ("★", ui.C.CYAN, ui.C.BOLD),
        }
        return icons.get(self.status, ("?", ui.C.MUTED))


@dataclass
class HomeScreenSession:
    """Active home screen session."""
    
    menu_items: List[MenuItem] = field(default_factory=lambda: [
        MenuItem("D", "Debug Mode", 
                "Power rail analysis, voltage measurement, test points",
                "Analysis"),
        MenuItem("M", "Measurement Manager", 
                "Track measurements, voltage trends, component testing",
                "Measurement"),
        MenuItem("S", "Software Manager", 
                "Install/update drivers, firmware tools, utilities",
                "Tools"),
        MenuItem("R", "Driver Manager", 
                "Manage system drivers and device updates",
                "Drivers"),
        MenuItem("I", "Image Manager", 
                "BIOS/firmware extraction, backup, programming",
                "Firmware", "new"),
        MenuItem("U", "USB Manager", 
                "Manage portable diagnostics and repair tools",
                "Tools"),
        MenuItem("Y", "System Info", 
                "Hardware inventory, diagnostics, sensor data",
                "System"),
        MenuItem("C", "Settings", 
                "Configure preferences, appearance, offline mode",
                "Config"),
        MenuItem("H", "Help", 
                "User guide, keyboard shortcuts, troubleshooting",
                "Help"),
    ])
    
    selected_index: int = 0
    scroll_position: int = 0
    
    # Case list (for quick access)
    recent_cases: List[tuple] = field(default_factory=lambda: [
        (1, "Power Supply Repair", "2026-12-05"),
        (2, "Motherboard Diagnostics", "2026-12-04"),
        (3, "Memory Testing", "2026-12-03"),
    ])
    
    # Quick stats
    cases_total: int = 42
    cases_this_month: int = 8
    devices_tested: int = 125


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


def render_header(session: HomeScreenSession) -> List[str]:
    """Render welcome header."""
    lines = []
    lines.append(_paint("╔════════════════════════════════════════════════════════════════╗", ui.C.CYAN))
    lines.append(_paint("║", ui.C.CYAN) + _fit("  ELECTRONICS DIAGNOSTIC SUITE - OFFLINE MODE", 62, "^") + _paint("║", ui.C.CYAN))
    lines.append(_paint("║", ui.C.CYAN) + _fit("  Keyboard-Driven Case Analysis & Repair Tools", 62, "^") + _paint("║", ui.C.CYAN))
    lines.append(_paint("╚════════════════════════════════════════════════════════════════╝", ui.C.CYAN))
    return lines


def render_welcome_panel() -> List[str]:
    """Render welcome message."""
    lines = []
    lines.append("")
    lines.append(_paint("Welcome to EDS!", ui.C.GREEN, ui.C.BOLD))
    lines.append(_paint("Select a tool below using arrow keys and press Enter.", ui.C.MUTED))
    lines.append("")
    return lines


def render_menu_items(session: HomeScreenSession) -> List[str]:
    """Render main menu items."""
    lines = []
    lines.append(_paint("MAIN MENU", ui.C.CYAN_B, ui.C.BOLD))
    lines.append("")
    
    for i, item in enumerate(session.menu_items):
        is_selected = i == session.selected_index
        
        icon_parts = item.status_icon
        icon = _paint(icon_parts[0], *icon_parts[1:])
        
        key = _paint(f"[{item.key}]", ui.C.AMBER, ui.C.BOLD)
        name = _fit(item.name, 20)
        desc = _fit(item.description, 40)
        
        if is_selected:
            prefix = _paint("▶ ", ui.C.AMBER, ui.C.BOLD)
            line = prefix + icon + " " + key + " " + name + " — " + desc
            line = _paint(line, ui.C.INVERSE)
        else:
            line = "  " + icon + " " + key + " " + name + " — " + desc
        
        lines.append(line)
    
    return lines


def render_recent_cases(session: HomeScreenSession) -> List[str]:
    """Render recent cases panel."""
    lines = []
    lines.append(_paint("RECENT CASES", ui.C.CYAN_B, ui.C.BOLD))
    lines.append("")
    
    for case_id, title, date in session.recent_cases[:4]:
        lines.append(_paint(f"Case #{case_id}", ui.C.CYAN) + f"  {title}")
        lines.append(_paint(f"  {date}", ui.C.MUTED))
    
    return lines


def render_quick_stats(session: HomeScreenSession) -> List[str]:
    """Render quick statistics."""
    lines = []
    lines.append(_paint("STATISTICS", ui.C.CYAN_B, ui.C.BOLD))
    lines.append("")
    
    stats = [
        ("Total Cases", str(session.cases_total)),
        ("This Month", str(session.cases_this_month)),
        ("Devices Tested", str(session.devices_tested)),
        ("Status", _paint("ONLINE", ui.C.GREEN, ui.C.BOLD)),
    ]
    
    for label, value in stats:
        lines.append(_paint(label + ":", ui.C.CYAN) + " " + value)
    
    return lines


def render_keyboard_guide() -> List[str]:
    """Render keyboard guide."""
    lines = []
    lines.append(_paint("KEYBOARD SHORTCUTS", ui.C.CYAN_B, ui.C.BOLD))
    lines.append("")
    
    shortcuts = [
        ("↑ ↓", "Navigate menu"),
        ("Enter", "Select tool"),
        ("Q", "Quit EDS"),
        ("H", "Help & Documentation"),
        ("C", "Settings"),
        ("/", "Search cases"),
    ]
    
    for key, desc in shortcuts:
        key_str = _fit(key, 8)
        lines.append(_paint(key_str, ui.C.AMBER) + " " + desc)
    
    return lines


# ───────────────────────────────────────────────────────────────────────────
# MAIN SCREEN RENDERER
# ───────────────────────────────────────────────────────────────────────────

def render_home_screen(session: HomeScreenSession, width: int, 
                       height: int) -> List[str]:
    """Render complete Home Screen.
    
    Layout:
    ┌────────────────────────────────────┐
    │          Header Banner             │
    │                                    │
    │ Main Menu          Recent Cases    │
    │ (9 items)          & Statistics    │
    │                                    │
    │ Keyboard Guide                     │
    │                                    │
    │ Footer & Status                    │
    └────────────────────────────────────┘
    """
    all_lines = []
    
    # Header
    all_lines.extend(render_header(session))
    all_lines.extend(render_welcome_panel())
    
    # Split layout: menu (55%) + sidebar (45%)
    menu_width = int(width * 0.55)
    sidebar_width = width - menu_width - 2
    
    # Render left and right columns
    menu_lines = render_menu_items(session)
    
    # Sidebar = recent cases + stats + shortcuts
    sidebar = []
    sidebar.extend(render_recent_cases(session))
    sidebar.append("")
    sidebar.extend(render_quick_stats(session))
    sidebar.append("")
    sidebar.extend(render_keyboard_guide())
    
    # Pad to match heights
    max_height = max(len(menu_lines), len(sidebar))
    while len(menu_lines) < max_height:
        menu_lines.append("")
    while len(sidebar) < max_height:
        sidebar.append("")
    
    # Merge columns
    for menu_line, sidebar_line in zip(menu_lines[:max_height], sidebar[:max_height]):
        combined = _fit(menu_line, menu_width) + "  " + _fit(sidebar_line, sidebar_width)
        all_lines.append(combined)
    
    # Footer
    all_lines.append("")
    all_lines.append(_paint("─" * (width - 2), ui.C.CYAN))
    all_lines.append(_paint("Press ↑↓ to navigate  •  Enter to select  •  Q to quit  •  Press 'H' for Help", ui.C.MUTED))
    
    return all_lines
