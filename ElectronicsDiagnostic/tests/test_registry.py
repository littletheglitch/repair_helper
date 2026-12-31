"""Tests for the registry: the single source of truth for screens, tool
words, hotkeys and help texts shared by the CLI and the TUI."""
from eda import registry


def test_tool_commands_cover_every_tool():
    from eda import tools
    assert set(registry.TOOL_ALIASES.values()) == set(tools.names()), (
        "every tool in tools.TOOLS must be routable via registry")


def test_tool_command_words_are_unique():
    words = registry.TOOL_COMMANDS
    assert len(words) == len(set(words))
    for w in words:
        assert w and not w.strip() != w  # non-empty, trimmed


def test_screen_hotkeys_cover_every_screen_without_collisions():
    hk = registry.screen_hotkeys()
    assert len(hk) == len(registry.SCREENS)
    assert set(hk.values()) == {k for k, _ in registry.SCREENS}
    # a screen hotkey must never collide with an action/fill hotkey,
    # otherwise one keystroke would be ambiguous
    assert not (set(hk) & set(registry.NAV_HOTKEYS))
    assert not (set(hk) & set(registry.NAV_FILL))
    assert not (set(registry.NAV_HOTKEYS) & set(registry.NAV_FILL))


def test_cli_help_lists_core_commands_and_tools():
    text = registry.cli_help_text()
    assert "Electronics Diagnostic Assistant" in text
    for word in ("new", "measure", "analyze", "symptom", "search",
                 "tui", "theme"):
        assert word in text, f"`{word}` missing from the help text"
    for tool in ("canifol", "ltspice", "qucs", "trace", "bvsense",
                 "deadboard", "chip", "ff", "repair"):
        assert tool in text, f"tool `{tool}` missing from the help text"


def test_tui_help_documents_the_keyboard_model():
    text = registry.tui_help_text()
    assert "TAB" in text and "F1" in text
    assert "/" in text          # command-bar prefix
    assert "theme" in text


def test_help_rows_have_all_sections():
    sections = [title for title, _lines in registry.help_rows()]
    assert any("KEYS" in s for s in sections)
    assert any("COMMANDS" in s for s in sections)
    assert any("TOOLS" in s for s in sections)


def test_status_hints_for_every_mode():
    for mode in ("nav", "cmd", "report", "help"):
        assert registry.STATUS_HINTS.get(mode)


def test_completion_unique_prefix_fills():
    buf, opts = registry.complete("repai", registry.command_words())
    assert opts == ["repair"]
    assert buf == "repair"


def test_completion_ambiguous_prefix_shows_options():
    buf, opts = registry.complete("c", registry.command_words())
    assert len(opts) > 1
    assert buf == "c"  # no unique completion: keep what was typed


def test_completion_after_a_space_is_inert():
    buf, opts = registry.complete("repair ", registry.command_words())
    assert buf == "repair " and opts == []


def test_completion_no_match_keeps_buffer():
    buf, opts = registry.complete("zzz", registry.command_words())
    assert buf == "zzz" and opts == []
