"""Unit tests for the raw-mode key reader (TAB / SHIFT-TAB / ENTER / ...).

We cannot attach a real tty in tests, so we drive ``_read_unix_raw`` directly
with a fake ``os.read`` buffer and a held-raw ``_RAW_FD``. This verifies the
byte->symbol mapping that the TAB-navigation feature depends on.
"""
from __future__ import annotations

import eda.tui as T


def _drive(monkeypatch, buf: bytes, count: int):
    pos = [0]

    def fake_read(fd, n=1):
        chunk = buf[pos[0]:pos[0] + n]
        pos[0] += len(chunk)
        return chunk

    monkeypatch.setattr(T.os, "read", fake_read)
    monkeypatch.setattr(T, "_RAW_FD", 0)  # pretend a raw session is held
    # For ESC sequences, pretend the fd is always readable so the reader
    # consumes the following bytes.
    monkeypatch.setattr(T._select, "select", lambda *a, **k: ([1], [], []))
    return [T._read_key() for _ in range(count)]


def test_tab_maps(monkeypatch):
    # TAB = 0x09
    assert _drive(monkeypatch, b"\t", 1) == ["TAB"]


def test_enter_and_backspace(monkeypatch):
    assert _drive(monkeypatch, b"\r\x7f", 2) == ["ENTER", "BACKSPACE"]


def test_shift_tab_sequence(monkeypatch):
    # SHIFT-TAB = ESC [ Z  (0x1b 0x5b 0x5a) — one key consumes 3 bytes.
    assert _drive(monkeypatch, b"\x1b[Z", 1) == ["SHIFT_TAB"]


def test_ctrl_c_and_printable(monkeypatch):
    assert _drive(monkeypatch, b"\x03A", 2) == ["CTRL_C", "A"]


def test_bare_esc(monkeypatch):
    # ESC alone (no following bytes within the select window) -> "ESC".
    pos = [0]
    monkeypatch.setattr(T.os, "read", lambda fd, n=1: b"\x1b")
    monkeypatch.setattr(T, "_RAW_FD", 0)
    monkeypatch.setattr(T._select, "select", lambda *a, **k: ([], [], []))  # nothing more
    assert T._read_key() == "ESC"


def test_read_key_line_when_no_tty(monkeypatch):
    # No held raw session, no msvcrt, no tty -> "LINE" fallback.
    monkeypatch.setattr(T, "_RAW_FD", None)
    monkeypatch.setattr(T, "_HAS_MSVCRT", False)
    monkeypatch.setattr(T, "_HAS_TERMIOS", True)
    monkeypatch.setattr(T.sys.stdin, "isatty", lambda: False)
    assert T._read_key() == "LINE"


# ----------------------- navigation keys (CSI / SS3) -----------------------

def test_arrow_keys_map_to_directions(monkeypatch):
    # ESC [ A/B/C/D = Up/Down/Right/Left — one key consumes 3 bytes
    assert _drive(monkeypatch, b"\x1b[A", 1) == ["UP"]
    assert _drive(monkeypatch, b"\x1b[B", 1) == ["DOWN"]
    assert _drive(monkeypatch, b"\x1b[C", 1) == ["RIGHT"]
    assert _drive(monkeypatch, b"\x1b[D", 1) == ["LEFT"]


def test_two_arrow_keys_back_to_back_are_not_swallowed(monkeypatch):
    # fast typing: the second key's bytes must survive the first sequence
    assert _drive(monkeypatch, b"\x1b[A\x1b[B", 2) == ["UP", "DOWN"]


def test_pgup_pgdn_home_end(monkeypatch):
    assert _drive(monkeypatch, b"\x1b[5~", 1) == ["PGUP"]
    assert _drive(monkeypatch, b"\x1b[6~", 1) == ["PGDN"]
    assert _drive(monkeypatch, b"\x1b[H", 1) == ["HOME"]
    assert _drive(monkeypatch, b"\x1b[F", 1) == ["END"]
    assert _drive(monkeypatch, b"\x1b[1~", 1) == ["HOME"]
    assert _drive(monkeypatch, b"\x1b[4~", 1) == ["END"]


def test_f_keys_ss3_and_csi_forms(monkeypatch):
    # SS3 form: ESC O P..S
    assert _drive(monkeypatch, b"\x1bOP", 1) == ["F1"]
    assert _drive(monkeypatch, b"\x1bOQ", 1) == ["F2"]
    # CSI numeric form: ESC [ 11 ~ …
    assert _drive(monkeypatch, b"\x1b[11~", 1) == ["F1"]
    assert _drive(monkeypatch, b"\x1b[24~", 1) == ["F12"]


def test_modified_arrow_maps_to_the_base_key(monkeypatch):
    # shift+up = ESC [ 1;2 A — the base key still applies
    assert _drive(monkeypatch, b"\x1b[1;2A", 1) == ["UP"]
    assert _drive(monkeypatch, b"\x1b[1;5~", 1) == ["HOME"]


def test_unknown_sequence_falls_back_to_esc(monkeypatch):
    assert _drive(monkeypatch, b"\x1b[9~", 1) == ["ESC"]
