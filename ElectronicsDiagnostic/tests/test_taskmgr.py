"""Tests for the v1.1 task manager (taskmgr)."""
from __future__ import annotations

import pytest

from eda import taskmgr as TM


def test_add_and_list(tmp_app):
    tid = TM.add("Measure +3VALW rail", context_kind="case", context_id=7,
                 priority="high")
    assert tid > 0
    rows = TM.list_tasks("open")
    assert any(t["id"] == tid for t in rows)
    t = TM.get(tid)
    assert t["title"] == "Measure +3VALW rail"
    assert t["priority"] == "high"
    assert t["status"] == "todo"


def test_status_flow_and_defaults(tmp_app):
    tid = TM.add("Order Schottky diodes")
    assert TM.set_status(tid, "doing")
    assert TM.get(tid)["status"] == "doing"
    assert TM.set_status(tid, "done")
    row = TM.get(tid)
    assert row["status"] == "done" and row["completed_at"]
    # status normalization: unknown falls back to todo
    assert TM.normalize_status("banana") == "todo"
    assert TM.normalize_priority("urgent!") == "normal"
    assert TM.normalize_priority("!!") == "urgent"


def test_note_edit_delete(tmp_app):
    tid = TM.add("Practice repair bench")
    TM.note(tid, "use the ESP32 demo board")
    assert "ESP32 demo" in TM.get(tid)["detail"]
    TM.edit(tid, priority="urgent")
    assert TM.get(tid)["priority"] == "urgent"
    assert TM.delete(tid) is True
    assert TM.get(tid) is None


def test_board_renders(tmp_app):
    TM.add("Check PGOOD chain", priority="urgent")
    text = TM.render_board()
    assert "WORKBENCH BOARD" in text
    assert "Check PGOOD chain" in text
    assert "URGENT" in text


def test_parse_args(tmp_app):
    out = TM.parse_args(["add", "--case", "3", "--prio", "high",
                         "--due", "2026-12-10", "Fix", "charger"])
    assert out["opts"]["context_id"] == 3
    assert out["opts"]["prio"] == "high"
    assert out["opts"]["due"] == "2026-12-10"
    assert out["rest"] == ["add", "Fix", "charger"]
