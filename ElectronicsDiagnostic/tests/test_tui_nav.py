"""Unit tests for the TUI navigation state machine.

``_apply_key`` is a pure keypress → state transition (no terminal I/O), so
the whole NAV/CMD/overlay/report model can be driven without a tty. The
key-reading layer itself is covered by ``test_key_reader.py``.
"""
from eda import registry, tui


def _st(screen: str = "home") -> "tui._NavState":
    return tui._NavState(screen)


def test_unknown_start_screen_falls_back_to_home():
    assert _st("nope").screen == "home"


# --------------------------- NAV mode --------------------------------------

def test_tab_cycles_and_shift_tab_reverses():
    st = _st("home")
    tui._apply_key(st, "TAB")
    assert st.screen == "open_case"
    tui._apply_key(st, "SHIFT_TAB")
    assert st.screen == "home"


def test_tab_wraps_around_the_screen_list():
    st = _st("settings")            # last screen
    tui._apply_key(st, "TAB")
    assert st.screen == "home"      # wraps to the first
    tui._apply_key(st, "SHIFT_TAB")
    assert st.screen == "settings"  # and back across the wrap


def test_digit_and_letter_hotkeys_jump_to_screens():
    # The sidebar gained the v1.1 screens (campus/tasks/case_analysis), so
    # the data-driven hotkey map shifted: letters skip the NAV action keys.
    st = _st("home")
    tui._apply_key(st, "5")
    assert st.screen == "measurements"
    tui._apply_key(st, "0")
    assert st.screen == "knowledge"
    tui._apply_key(st, "a")
    assert st.screen == "reports"
    tui._apply_key(st, "b")
    assert st.screen == "dataset"
    tui._apply_key(st, "e")
    assert st.screen == "tools"
    tui._apply_key(st, "f")
    assert st.screen == "settings"


def test_nav_hotkeys_dispatch_one_shot_commands():
    st = _st("home")
    assert tui._apply_key(st, "d").command == "d"
    assert tui._apply_key(st, "n").command == "new"
    assert tui._apply_key(st, "t").command == "t"


def test_slash_and_colon_open_the_command_bar():
    for opener in ("/", ":"):
        st = _st("home")
        tui._apply_key(st, opener)
        assert st.mode == "cmd" and st.buf == ""


def test_prefill_keys_open_the_command_bar_with_a_command():
    st = _st("home")
    tui._apply_key(st, "m")
    assert st.mode == "cmd" and st.buf == "measure "
    st = _st("home")
    tui._apply_key(st, "s")
    assert st.mode == "cmd" and st.buf == "search "


def test_q_f10_quit():
    for key in ("q", "F10", "CTRL_C", "CTRL_D"):
        st = _st("home")
        assert tui._apply_key(st, key).quit, key


def test_nav_scroll_keys_move_the_viewport():
    st = _st("home")
    tui._apply_key(st, "DOWN")
    tui._apply_key(st, "DOWN")
    tui._apply_key(st, "UP")
    assert st.scroll == 1
    tui._apply_key(st, "PGDN")
    assert st.scroll == 11
    tui._apply_key(st, "PGUP")
    assert st.scroll == 1
    tui._apply_key(st, "HOME")
    assert st.scroll == 0


def test_screen_jump_resets_scroll_report_and_overlay():
    st = _st("home")
    st.scroll = 7
    tui._apply_key(st, "4")
    assert st.screen == "engines" and st.scroll == 0


# --------------------------- help overlay ----------------------------------

def test_f1_and_question_mark_open_the_help_overlay():
    for key in ("F1", "?"):
        st = _st("home")
        tui._apply_key(st, key)
        assert st.overlay is True


def test_overlay_scrolls_then_closes_on_next_key():
    st = _st("home")
    tui._apply_key(st, "F1")
    tui._apply_key(st, "PGDN")
    assert st.overlay is True and st.scroll == 10
    tui._apply_key(st, "x")          # any non-scroll key closes
    assert st.overlay is False and st.scroll == 0


# --------------------------- report viewer ---------------------------------

def test_report_viewer_scrolls_then_closes():
    st = _st("tools")
    st.report = "alpha\nbeta\ngamma"
    tui._apply_key(st, "DOWN")
    assert st.report is not None and st.scroll == 1
    tui._apply_key(st, "ESC")
    assert st.report is None and st.scroll == 0


# --------------------------- CMD mode ---------------------------------------

def test_cmd_typing_backspace_and_enter():
    st = _st("home")
    st.mode = "cmd"
    for ch in "mea":
        tui._apply_key(st, ch)
    tui._apply_key(st, "BACKSPACE")
    assert st.buf == "me"
    for ch in "asure":
        tui._apply_key(st, ch)
    act = tui._apply_key(st, "ENTER")
    assert act.command == "measure"
    assert st.mode == "nav" and st.buf == ""
    assert st.history == ["measure"]


def test_cmd_enter_empty_returns_to_nav_without_command():
    st = _st("home")
    st.mode = "cmd"
    act = tui._apply_key(st, "ENTER")
    assert act.command is None and st.mode == "nav"


def test_cmd_escape_cancels_the_buffer():
    st = _st("home")
    st.mode = "cmd"
    st.buf = "measu"
    tui._apply_key(st, "ESC")
    assert st.mode == "nav" and st.buf == ""


def test_cmd_tab_completes_command_words():
    st = _st("home")
    st.mode = "cmd"
    st.buf = "repai"
    tui._apply_key(st, "TAB")
    assert st.buf == "repair "       # unique match: fill + trailing space


def test_cmd_tab_lists_ambiguous_completions_in_the_message():
    st = _st("home")
    st.mode = "cmd"
    st.buf = "c"
    tui._apply_key(st, "TAB")
    assert st.buf == "c"             # ambiguous: nothing filled
    assert "canifol" in st.msg       # options are surfaced to the user


def test_cmd_history_walks_backwards_and_forwards():
    st = _st("home")
    st.history = ["measure VIN=19V", "diagnose"]
    st.hidx = 2
    st.mode = "cmd"
    tui._apply_key(st, "UP")
    assert st.buf == "diagnose"
    tui._apply_key(st, "UP")
    assert st.buf == "measure VIN=19V"
    tui._apply_key(st, "DOWN")
    assert st.buf == "diagnose"
    tui._apply_key(st, "DOWN")       # past the end: back to a fresh line
    assert st.buf == ""


# --------------------------- frames / viewport ------------------------------

def test_framed_screen_has_title_status_and_bottom_border():
    tui._set_theme("classic")
    out = tui.render_screen("tools", 100)
    assert out.startswith("╔")
    assert "╡" in out                # embedded title in the top border
    assert "╝" in out               # bottom border present
    assert "TAB" in out              # status-bar key hints
    tui._set_theme("classic")


def test_help_overlay_frame_is_scrollable_and_framed():
    tui._set_theme("classic")
    parts = tui._help_parts(100)
    lines = tui._viewport(parts, 10, 0)
    assert len(lines) == 10          # fixed height: chrome (3) + body (7)
    assert "HELP" in lines[0]
    assert lines[-1] == parts["bottom"]
    assert tui._max_scroll(parts, 10) > 0   # the catalog doesn't fit: scrolls
    tui._set_theme("classic")


def test_report_parts_wrap_to_the_frame_width():
    parts = tui._report_parts("word " * 300, 100)
    assert parts["framed"] is True
    body_w = max(tui._visible_width(l) for l in parts["body"])
    assert body_w == 100             # framed rows pad to the exact frame width
    wrapped = tui._wrap_ansi("word " * 300, 94)
    assert max(tui._visible_width(l) for l in wrapped) <= 94


def test_dispatch_help_shows_the_keyboard_cheat_sheet():
    _sc, msg = tui.dispatch("help", "home")
    assert "TAB" in msg and "F1" in msg
