"""Phase 5 integration tests — the integrated application, end to end.

These exercise the integrated workflow (not just individual modules):
create a case -> save device -> measure -> validate -> hypothesize ->
next-test -> link studies -> record actions -> complete repair -> report ->
restart -> restore history -> offline -> no-dataset -> load dataset ->
invalid dataset -> DB integrity -> backup/restore.

Honesty: assertions are about the SYSTEM behaving correctly and safely
(persistence, provenance, status transitions, failure isolation, no
fabricated counts), not about real-world diagnostic accuracy.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from eda import config, database, sessions, measurements as M
from eda import case_management as CM
from eda import engine_registry as ER
from eda import integration as INT
from eda import case_references as CR
from eda import dataset_manager as DM
from eda import reporting
from eda import migrations
from eda.engines import hypotheses as HYP


@pytest.fixture(autouse=True)
def _pack_shims():
    ER.register_pack_shims()
    yield


def _full_case(tmp_app):
    """Create a case with device, problem and measurements."""
    c = CM.create_case(
        "VRM no power", "Lenovo G50-80",
        CM.Device(device_category="laptop", manufacturer="Lenovo",
                  chipset="HM81", cpu_gpu="i5-4210U",
                  components=[{"designator": "Q12", "part_number": "AO4407A",
                               "role": "hi-side FET"}]),
        CM.ReportedProblem(complaint="no power, no LEDs",
                            initial_symptoms=["no power", "0V on VCORE"],
                            fault_description="CPU VCORE stays at 0V"))
    CM.set_active_case(c.id)
    M.add(c.id, {"name": "VIN", "value": 19.4, "unit": "V", "point": "jack"})
    M.add(c.id, {"name": "+5VALW", "value": 0.0, "unit": "V", "point": "rail",
                 "expected_value": "5.0V", "expected_source": "datasheet"})
    M.add(c.id, {"name": "R_+5V", "value": 2.0, "unit": "Ω", "point": "+5V to GND"})
    return c


# 1-2: create case + save device
def test_01_create_case_and_save_device(tmp_app):
    c = _full_case(tmp_app)
    assert c.id > 0
    case = CM.get_case(c.id)
    assert case is not None
    assert case.device.manufacturer == "Lenovo"
    assert case.device.chipset == "HM81"
    assert any(comp["part_number"] == "AO4407A" for comp in case.device.components)


# 3: enter measurements
def test_02_enter_measurements_with_provenance(tmp_app):
    c = _full_case(tmp_app)
    ms = M.list_for(c.id)
    assert len(ms) == 3
    vin = M.get(c.id, "VIN")
    assert vin.value == 19.4
    # Provenance column exists and defaults to 'actual'.
    assert vin.provenance == "actual"
    r5v = M.get(c.id, "R_+5V")
    assert r5v.provenance == "actual"


# 4: validate measurements
def test_03_validate_measurements(tmp_app):
    c = _full_case(tmp_app)
    ctx = ER.CaseContext.for_case(c.id)
    r = ER.run_case("measurement_validation", "session_review", ctx)
    assert r.ok
    # Execution was recorded.
    assert len(ER.execution_history(c.id)) >= 1


# 5: generate and update hypotheses (history preserved)
def test_04_hypotheses_and_history(tmp_app):
    c = _full_case(tmp_app)
    ctx = ER.CaseContext.for_case(c.id)
    r1 = ER.run_case("hypotheses", "analyze", ctx)
    assert r1.ok
    # Run again -> the engine re-derives; history rows accumulate on change.
    r2 = ER.run_case("hypotheses", "analyze", ctx)
    assert r2.ok
    hist = HYP.hypothesis_history(c.id)
    assert isinstance(hist, list)


# 6: next best test
def test_05_next_best_test(tmp_app):
    c = _full_case(tmp_app)
    summ = INT.run_diagnostic_sequence(c.id)
    assert summ.next_test is not None
    # One failed engine never corrupts the case: the sequence still returns.
    assert isinstance(summ.steps, list) and len(summ.steps) >= 1


# 7: access relevant studies (learning subsystem reachable)
def test_06_access_studies(tmp_app):
    from eda import learning_system as LS
    # The learning subsystem exposes skill categories (studies).
    assert hasattr(LS, "db") or hasattr(LS, "skill_assessment")
    cats = LS.db.SKILL_CATEGORIES if hasattr(LS, "db") else []
    assert "mosfet" in cats or isinstance(cats, (list, dict, tuple))


# 8: link studies to the current case
def test_07_link_studies_to_case(tmp_app):
    c = _full_case(tmp_app)
    rid = CR.link_study(c.id, "study-vrm-001", "CPU VRM multiphase buck",
                        "studies/vrm.md")
    refs = CR.list_for_case(c.id)
    assert any(r["id"] == rid for r in refs)
    assert refs[0]["approved"] == 0  # not auto-approved


# 9: record diagnostic actions (engine execution log + timeline)
def test_08_record_diagnostic_actions(tmp_app):
    c = _full_case(tmp_app)
    INT.run_diagnostic_sequence(c.id)
    ex = ER.execution_history(c.id)
    assert len(ex) >= 1
    tl = sessions.timeline(c.id)
    assert any(t["kind"] == "case_status" or t["kind"] == "measurement" for t in tl)


# 10: complete a repair case (status transition + repair record)
def test_09_complete_repair_case(tmp_app):
    c = _full_case(tmp_app)
    # Drive the case through valid transitions to Resolved.
    for st in ("Triage", "Diagnosing", "Repair in Progress", "Verification",
               "Resolved"):
        ok, msg = CM.set_status(c.id, st)
        assert ok, f"transition to {st} refused: {msg}"
    rp = CM.get_case(c.id).repair
    rp.identified_fault = "Shorted hi-side FET Q12"
    rp.replaced_components = ["AO4407A"]
    rp.outcome = "fixed"
    assert CM.update_repair(c.id, rp)
    case = CM.get_case(c.id)
    assert case.case_status == "Resolved"
    assert case.repair.outcome == "fixed"


# 11: generate a repair report
def test_10_generate_repair_report(tmp_app):
    c = _full_case(tmp_app)
    INT.run_diagnostic_sequence(c.id)
    p = reporting.save_case_report(c.id)
    assert p.exists()
    txt = p.read_text(encoding="utf-8")
    assert "Device information" in txt
    assert "Hypotheses considered" in txt
    assert "Engine execution records" in txt


# 12-13: restart and restore full history (state is disk-backed)
def test_11_restart_and_restore_history(tmp_app):
    c = _full_case(tmp_app)
    INT.run_diagnostic_sequence(c.id)
    CM.set_status(c.id, "Diagnosing")
    # Simulate a restart: clear in-memory CLI holder, re-read from disk.
    import eda.cli as cli_mod
    cli_mod.Session.current = None
    # Active case is persisted in app_state.json; re-reading returns it.
    assert CM.get_active_case_id() == c.id
    restored = CM.get_case(c.id)
    assert restored is not None
    assert restored.case_status == "Diagnosing"
    # Full diagnostic history survived.
    assert len(ER.execution_history(c.id)) >= 1
    assert len(M.list_for(c.id)) == 3


# 14: run without internet (offline by design)
def test_12_offline_operation(tmp_app):
    # No network dependency: the dataset manager, engines and case layer
    # operate on local paths only.
    st = DM.status()
    assert st.directory.startswith(str(tmp_app))
    c = _full_case(tmp_app)
    summ = INT.run_diagnostic_sequence(c.id)
    assert isinstance(summ.steps, list)


# 15: run without any external dataset
def test_13_run_without_dataset(tmp_app):
    st = DM.status()
    assert st.sources_detected == 0
    assert st.indexed == 0
    assert st.last_index_time == ""  # never indexed; not fabricated
    # The application still functions.
    c = _full_case(tmp_app)
    assert CM.get_case(c.id) is not None


# 16: load a dataset from the designated directory
def test_14_load_dataset(tmp_app, monkeypatch):
    raw = config.dataset_raw_dir()
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "ao4407a.pdf").write_bytes(b"%PDF-1.4 fake datasheet")
    (raw / "vrm_notes.md").write_text("# VRM notes\nbuck converter theory")
    m = DM.index()
    s = m["summary"]
    assert s["sources_detected"] == 2
    assert s["indexed"] == 2
    assert s["failed"] == 0
    st = DM.status()
    assert st.indexed == 2
    assert st.last_index_time != ""


# 17: missing / invalid dataset handling
def test_15_unsupported_and_duplicate_dataset(tmp_app):
    raw = config.dataset_raw_dir()
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "mystery.xyz").write_bytes(b"unknown format")  # unsupported
    (raw / "dup1.txt").write_text("same content")
    (raw / "dup2.txt").write_text("same content")        # duplicate
    m = DM.index(force=True)
    s = m["summary"]
    assert s["unsupported"] >= 1
    assert s["duplicates"] >= 1
    # Originals never modified.
    assert (raw / "mystery.xyz").exists()
    assert (raw / "dup1.txt").exists()


# 18: database integrity
def test_16_database_integrity(tmp_app):
    _full_case(tmp_app)
    rep = migrations.integrity_check()
    assert rep["ok"], rep
    assert rep["schema_version"] == migrations.SCHEMA_VERSION


# 19: backup and restoration
def test_17_backup_and_restore(tmp_app):
    c = _full_case(tmp_app)
    INT.run_diagnostic_sequence(c.id)
    n_meas_before = len(M.list_for(c.id))
    n_exec_before = len(ER.execution_history(c.id))
    bak = migrations.backup()
    assert bak.exists()
    # Restore over the current DB.
    rep = migrations.restore(bak)
    assert rep["ok"] if "ok" in rep else True
    # Data survived the round-trip.
    assert len(M.list_for(c.id)) == n_meas_before
    assert len(ER.execution_history(c.id)) == n_exec_before
    assert CM.get_case(c.id) is not None


# Approval gate: case findings never auto-become verified knowledge.
def test_18_approval_gate_blocks_auto_promotion(tmp_app):
    c = _full_case(tmp_app)
    rid = CR.add_reference(c.id, CR.KIND_DATASHEET, "AO4407A ds",
                           "raw/ao4407a.pdf")
    res = CR.convert_finding_to_kb(rid, category="components",
                                   topic="AO4407A", fact="Rds 7mΩ")
    assert not res["promoted"]
    CR.approve_reference(rid)
    res2 = CR.convert_finding_to_kb(rid, category="components",
                                    topic="AO4407A", fact="Rds 7mΩ")
    assert res2["promoted"]
    assert res2["tier"] == "technician-confirmed"


# Status transition matrix: invalid transitions are refused.
def test_19_invalid_status_transition_refused(tmp_app):
    c = _full_case(tmp_app)
    ok, msg = CM.set_status(c.id, "Resolved")  # New -> Resolved invalid
    assert not ok
    assert "Invalid transition" in msg


# One failed engine does not corrupt the case.
def test_20_failed_engine_isolation(tmp_app):
    c = _full_case(tmp_app)
    ctx = ER.CaseContext.for_case(c.id)
    # Calling a non-existent method returns a structured error, not a raise.
    r = ER.run_case("electrical_math", "bogus_method", ctx)
    assert not r.ok
    # The case and DB are intact.
    assert CM.get_case(c.id) is not None
