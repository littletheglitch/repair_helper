"""Software Manager screen for EDS TUI.

Provides comprehensive software management:
- Tabbed interface (Installed, Available, Updates)
- Software list with status indicators
- Details panel
- Action buttons
"""

from typing import List, Optional
from dataclasses import dataclass, field
from enum import Enum

try:
    from . import ui_components as ui
except ImportError:
    import ui_components as ui


class SoftwareStatus(Enum):
    """Software installation status."""
    INSTALLED = "installed"
    AVAILABLE = "available"
    UPDATE_AVAILABLE = "update_available"
    INSTALLING = "installing"
    ERROR = "error"


@dataclass
class Software:
    """A software package."""
    name: str
    version: str
    size: str
    status: SoftwareStatus
    description: str = ""
    latest_version: Optional[str] = None
    category: str = "General"


@dataclass
class SoftwareManagerSession:
    """Active software manager session."""
    
    # Installed software
    installed: List[Software] = field(default_factory=lambda: [
        Software("BIOS Update Tool", "2.1.5", "2.3 MB", SoftwareStatus.INSTALLED, 
                "Official motherboard BIOS updater", latest_version="2.2.0"),
        Software("Chipset Driver", "10.5.1", "15.2 MB", SoftwareStatus.INSTALLED,
                "Intel Z790 chipset driver package"),
        Software("Audio Driver", "5.14.2", "8.9 MB", SoftwareStatus.INSTALLED),
        Software("Network Driver", "23.1.0", "5.6 MB", SoftwareStatus.INSTALLED),
        Software("Video BIOS", "1.0.4", "1.2 MB", SoftwareStatus.INSTALLED),
    ])
    
    # Available software
    available: List[Software] = field(default_factory=lambda: [
        Software("Firmware Extractor", "1.2.1", "3.1 MB", SoftwareStatus.AVAILABLE,
                "Extract and analyze firmware images"),
        Software("EEPROM Programmer", "2.5.0", "4.8 MB", SoftwareStatus.AVAILABLE,
                "Program EEPROM chips"),
        Software("Component Tester", "3.0.2", "2.1 MB", SoftwareStatus.AVAILABLE,
                "Test individual components"),
    ])
    
    # Updates available
    updates: List[Software] = field(default_factory=lambda: [
        Software("BIOS Update Tool", "2.2.0", "2.4 MB", SoftwareStatus.UPDATE_AVAILABLE,
                "Official motherboard BIOS updater", latest_version="2.2.0"),
        Software("Chipset Driver", "10.6.1", "15.5 MB", SoftwareStatus.UPDATE_AVAILABLE,
                "Intel Z790 chipset driver package"),
    ])
    
    # Active tab
    active_tab: str = "installed"  # "installed", "available", "updates"
    
    # Selection
    selected_index: int = 0
    scroll_position: int = 0
    
    # Details panel
    details_scroll: int = 0
    
    # Input buffer (for search)
    search_buffer: str = ""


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


def get_current_list(session: SoftwareManagerSession) -> List[Software]:
    """Get current software list based on active tab."""
    if session.active_tab == "installed":
        return session.installed
    elif session.active_tab == "available":
        return session.available
    else:  # updates
        return session.updates


def get_status_icon(status: SoftwareStatus) -> tuple:
    """Return (icon, color) for status."""
    icons = {
        SoftwareStatus.INSTALLED: ("✓", ui.C.GREEN),
        SoftwareStatus.AVAILABLE: ("↓", ui.C.AMBER),
        SoftwareStatus.UPDATE_AVAILABLE: ("⬆", ui.C.AMBER, ui.C.BOLD),
        SoftwareStatus.INSTALLING: ("◐", ui.C.CYAN, ui.C.BOLD),
        SoftwareStatus.ERROR: ("✗", ui.C.RED, ui.C.BOLD),
    }
    result = icons.get(status, ("?", ui.C.MUTED))
    return result


def render_tabs(session: SoftwareManagerSession) -> List[str]:
    """Render tab bar."""
    tabs = ["INSTALLED", "AVAILABLE", "UPDATES"]
    tab_strs = []
    
    for i, tab_name in enumerate(tabs):
        tab_key = ["installed", "available", "updates"][i]
        is_active = tab_key == session.active_tab
        
        if is_active:
            tab_str = _paint(f" {tab_name} ", ui.C.CYAN_B, ui.C.BOLD)
        else:
            tab_str = f" {tab_name} "
        
        tab_strs.append(tab_str)
    
    # Join with separator
    result = _paint("│", ui.C.CYAN).join(tab_strs)
    return [_paint("┌", ui.C.CYAN) + result + _paint("┐", ui.C.CYAN)]


def render_software_list(session: SoftwareManagerSession, width: int) -> List[str]:
    """Render software list."""
    lines = []
    current_list = get_current_list(session)
    
    # Header
    cols = [
        ui.Column("", 2),  # Status icon
        ui.Column("NAME", 25),
        ui.Column("VERSION", 10),
        ui.Column("SIZE", 10),
    ]
    
    # Header line
    header_parts = []
    for i, col in enumerate(cols):
        if i == 0:
            continue
        text = _fit(col.name, col.width)
        text = _paint(text, ui.C.CYAN_B)
        header_parts.append(text)
    lines.append(_paint("   ", ui.C.CYAN) + _paint("│", ui.C.CYAN).join(header_parts))
    lines.append(_paint("   " + "─" * (width - 5), ui.C.CYAN))
    
    # Software items
    for i, soft in enumerate(current_list):
        is_selected = i == session.selected_index
        
        icon_parts = get_status_icon(soft.status)
        icon = _paint(icon_parts[0], *icon_parts[1:])
        
        name = _fit(soft.name, 25)
        version = _fit(soft.version, 10)
        size = _fit(soft.size, 10, ">")
        
        if is_selected:
            prefix = _paint("▶ ", ui.C.AMBER, ui.C.BOLD)
            line = prefix + icon + " " + name + " │ " + version + " │ " + size
            line = _paint(line, ui.C.INVERSE)
        else:
            line = "  " + icon + " " + name + " │ " + version + " │ " + size
        
        lines.append(line)
    
    return lines


def render_details_panel(session: SoftwareManagerSession, width: int) -> List[str]:
    """Render details panel for selected software."""
    lines = [_paint("DETAILS", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    current_list = get_current_list(session)
    if session.selected_index < len(current_list):
        soft = current_list[session.selected_index]
        
        lines.append(_paint("Name:", ui.C.CYAN) + " " + soft.name)
        lines.append(_paint("Version:", ui.C.CYAN) + " " + soft.version)
        lines.append(_paint("Size:", ui.C.CYAN) + " " + soft.size)
        lines.append(_paint("Category:", ui.C.CYAN) + " " + soft.category)
        lines.append("")
        lines.append(_paint("Description:", ui.C.CYAN))
        
        desc = soft.description or "No description available"
        for line in desc.split("\n"):
            if line:
                lines.append("  " + _fit(line, width - 4))
        
        # Status-specific info
        if soft.status == SoftwareStatus.UPDATE_AVAILABLE and soft.latest_version:
            lines.append("")
            lines.append(_paint("New Version Available:", ui.C.AMBER, ui.C.BOLD))
            lines.append(_paint(f"  {soft.latest_version}", ui.C.AMBER))
    else:
        lines.append(_paint("No software selected", ui.C.MUTED))
    
    return lines


def render_actions(session: SoftwareManagerSession) -> List[str]:
    """Render action buttons."""
    lines = [_paint("ACTIONS", ui.C.CYAN_B, ui.C.BOLD)]
    lines.append("")
    
    current_list = get_current_list(session)
    if session.selected_index >= len(current_list):
        lines.append(_paint("(Select a software first)", ui.C.MUTED))
        return lines
    
    soft = current_list[session.selected_index]
    
    # Context-sensitive actions
    if session.active_tab == "installed":
        actions = [
            (_paint("I", ui.C.GREEN, ui.C.BOLD), "Info"),
            (_paint("U", ui.C.AMBER, ui.C.BOLD), "Update" if soft.latest_version else "Uninstall"),
            (_paint("R", ui.C.MUTED), "Reinstall"),
            (_paint("C", ui.C.MUTED), "Configure"),
        ]
    elif session.active_tab == "available":
        actions = [
            (_paint("I", ui.C.GREEN, ui.C.BOLD), "Info"),
            (_paint("D", ui.C.AMBER, ui.C.BOLD), "Download"),
            (_paint("H", ui.C.MUTED), "Help"),
        ]
    else:  # updates
        actions = [
            (_paint("I", ui.C.GREEN, ui.C.BOLD), "Info"),
            (_paint("U", ui.C.AMBER, ui.C.BOLD), "Update"),
            (_paint("S", ui.C.MUTED), "Skip"),
        ]
    
    for key, label in actions:
        lines.append(f"[{key}] {label}")
    
    return lines


# ───────────────────────────────────────────────────────────────────────────
# MAIN SCREEN RENDERER
# ───────────────────────────────────────────────────────────────────────────

def render_software_manager(session: SoftwareManagerSession, width: int, 
                            height: int) -> List[str]:
    """Render complete Software Manager screen.
    
    Layout:
    ┌────────────────────────────────────┐
    │ [INSTALLED] [AVAILABLE] [UPDATES]  │
    ├────────────────────────────────────┤
    │                                    │
    │ Software List          Details     │
    │                        Panel       │
    │                                    │
    │                        Actions     │
    └────────────────────────────────────┘
    """
    all_lines = []
    
    # Header
    header = _paint(f"EDS - Software Manager", ui.C.CYAN_B, ui.C.BOLD)
    all_lines.append(header)
    all_lines.append("")
    
    # Tabs
    all_lines.extend(render_tabs(session))
    all_lines.append("")
    
    # Layout split: list (60%) + details+actions (40%)
    list_width = int(width * 0.55)
    details_width = width - list_width - 2
    
    # Render list and details side by side
    software_list = render_software_list(session, list_width)
    details = render_details_panel(session, details_width)
    actions = render_actions(session)
    
    # Combine details + actions
    details_actions = details + [""] + actions
    
    # Pad details_actions to match software_list height
    while len(details_actions) < len(software_list):
        details_actions.append("")
    details_actions = details_actions[:len(software_list)]
    
    # Merge horizontally
    for list_line, detail_line in zip(software_list, details_actions):
        combined = _fit(list_line, list_width) + "  " + detail_line
        all_lines.append(combined)
    
    # Footer
    all_lines.append("")
    all_lines.append(_paint("TAB: Switch  ↑↓: Select  Enter: Action  /: Search  ESC: Exit", ui.C.MUTED))
    
    return all_lines
