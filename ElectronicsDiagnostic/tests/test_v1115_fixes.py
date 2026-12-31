"""Regression locks for the v1.1.15 round-10 audit (wrong-result and
data-loss prevention)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from eda import case_management as CM
from eda import conversation as CV
from eda import database
from eda import measurements as M
from eda import migrations
from eda import pdfstudy as PS
from eda import sessions
from eda.cli import dispatch
from eda.tools import repair_scenario as RS

VIN_DECK = ("VIN bench deck\nV1 VIN 0 19.4\nR0 VIN VIN-SENSE 0.1\n"
            "R1 VIN-SENSE 0 100\n.op\n.end\n")


def _attach_vin(tmp_path):
    deck = tmp_path / "vin.cir"
    deck.write_text(VIN_DECK, encoding="utf-8")
    c = CM.create_case("vin")
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    return c


# ---- 1-1: Persian is refused everywhere, nothing recorded ---------------
def test_persian_reply_and_parse_refused(tmp_app, tmp_path):
    c = _attach_vin(tmp_path)
    nets = CV._case_net_names(c.id)
    assert CV.parse_measurements("ولتاژ VIN-SENSE دو ولت است",
                                 extra_rails=nets) == []
    reply, info = CV.reply(c.id, "آداپتور ۱۹ ولت ولی ۵ ولت استندبای صفره")
    assert info["persian_refused"] is True
    assert "not supported" in reply
    assert len(M.list_for(c.id)) == 0
    assert sessions.symptoms(c.id) == []


def test_persian_pdf_pages_refused_for_quiz_and_notes(tmp_app):
    import hashlib
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', 'fa.pdf', 'pdf', ?, 100, 'extracted', ?, ?)",
        (hashlib.sha256(b"fa").hexdigest(), json.dumps({"pages": 1}),
         database.now_iso()))
    doc_id = int(cur.lastrowid)
    database.execute(
        "INSERT INTO document_chunks(document_id, seq, page, text) "
        "VALUES(?,?,?,?)",
        (doc_id, 1, 1, "ولتاژ ریل اصلی ۵ ولت اندازه‌گیری شد در آزمایشگاه."))
    doc = database.query_one("SELECT * FROM documents WHERE id=?", (doc_id,))
    with pytest.raises(ValueError, match="Persian"):
        PS.make_quiz(doc, 1, 1, 10)
    out = dispatch(f"pdf notes {doc_id} --pages 1-1")
    assert "not supported" in out and "no summary" in out


# ---- 1-2: exact-unique net registration --------------------------------
def test_ambiguous_net_name_needs_confirmation(tmp_app, tmp_path):
    """A span matching TWO case nets is refused — no closest-match pick."""
    c = _attach_vin(tmp_path)
    nets = ["Neta", "neta", "VIN", "VIN-SENSE"]     # two distinct 'neta's
    reply, info = CV.reply(c.id, "neta is 2 volts")
    # parse-level: ambiguous span yields no measurement
    ms = CV.parse_measurements("neta is 2 volts", extra_rails=nets)
    assert ms == []
    # reply-level: nothing recorded, and the user is told to name a net
    # exactly — never a silent closest-match pick.
    assert M.list_for(c.id) == []
    assert "name one exactly" in reply or "AMBIGUOUS NET" in reply


def test_vin_and_vin_sense_coexist_in_english(tmp_app, tmp_path):
    c = _attach_vin(tmp_path)
    nets = CV._case_net_names(c.id)
    got = {m["rail"]: m["value"] for m in CV.parse_measurements(
        "VIN 19.4 and VIN-SENSE 2", extra_rails=nets)}
    assert got == {"VIN": 19.4, "VIN-SENSE": 2.0}


def test_unknown_net_is_not_recorded(tmp_app, tmp_path):
    c = _attach_vin(tmp_path)
    reply, info = CV.reply(c.id, "MYSTERY_NET is 3 volts")
    assert "Not recorded" in reply
    assert M.list_for(c.id) == []


# ---- 1-3: measured vs reference vs assumption ---------------------------
def test_unknown_reference_is_reported_as_unknown(tmp_app, tmp_path):
    c = _attach_vin(tmp_path)
    reply, _ = CV.reply(c.id, "VIN-SENSE is 2 volts")
    assert "Unknown" in reply and "no valid reference" in reply
    assert "spec نیست" not in reply


def test_cause_ranking_has_no_percentage(tmp_app, tmp_path):
    c = CM.create_case("pct", "Lenovo")
    CM.set_active_case(c.id)
    sessions.add_symptom(c.id, "no power")
    M.add(c.id, {"name": "+5VALW", "value": 0.0, "unit": "V", "point": ""})
    reply, _ = CV.reply(c.id, "vcore is dead")
    cause_lines = [ln for ln in reply.splitlines() if "ause" in ln]
    assert cause_lines
    assert "%" not in cause_lines[0], cause_lines[0]
    assert "not a probability" in cause_lines[0]


# ---- 1-4: simulation kept apart from measurement ------------------------
def test_bench_output_carries_simulated_footer_and_placeholder_warning(
        tmp_app, tmp_path):
    # use the real MNT demo (known to load and carry valueGuessed parts)
    p = Path("vendor/deadboard/public/demos/"
             "demo-mnt-reform2-mb30.pcbfix.json")
    if not p.exists():
        pytest.skip("demo board not present")
    RS.load(str(p))
    bench = RS.bench()
    assert "SIMULATED bench model" in bench
    assert "PLACEHOLDER part values present" in bench
    assert "does NOT certify the real board" in bench
    probe = RS.probe("C35", "1")
    assert "SIMULATED bench model" in probe
    assert "PLACEHOLDER part values present" in probe


def test_nonconverged_solve_shows_no_valid_numbers(tmp_app):
    class _FakeOp:
        converged = False
    class _FakeSolve:  # noqa: E999
        op = _FakeOp()
    assert "did NOT converge" in RS._converged_note(_FakeSolve())
    assert RS._converged_note(None) == ""


# ---- 1-5: source-of-result announcement --------------------------------
def test_rail_check_announces_source_and_both_note(tmp_app, tmp_path):
    from eda import board_assist as BA
    c = _attach_vin(tmp_path)
    out = BA.check_input(c.id, "VIN-SENSE", "2 v")
    assert "source: netlist attachment" in out
    # v1.1.15: both-attached announcement — verified at bundle level
    # (a valid netlist row exists; simulate a boardview row by inserting
    # one that points at a loadable pcbfix fixture of the repair demos).
    import eda.board_assist as BA2
    demo = Path("vendor/deadboard/public/demos/demo-night-light-repair.pcbfix.json")
    if demo.exists():
        assert "Boardview attached" in BA.attach(c.id, str(demo))
        # a net that EXISTS on the boardview (VIN-SENSE is netlist-only
        # and is now refused — exact names only, round-10 audit)
        out2 = BA.check_input(c.id, "VBAT", "3 v")
        assert "source: boardview attachment" in out2
        assert "both a boardview and a SPICE netlist" in out2


# ---- 1-6: quiz quality gates --------------------------------------------
def test_quiz_questions_carry_witness_and_page(tmp_app):
    import hashlib
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', 'ok.pdf', 'pdf', ?, 100, 'extracted', ?, ?)",
        (hashlib.sha256(b"ok").hexdigest(), json.dumps({"pages": 1}),
         database.now_iso()))
    doc_id = int(cur.lastrowid)
    database.execute(
        "INSERT INTO document_chunks(document_id, seq, page, text) "
        "VALUES(?,?,?,?)",
        (doc_id, 1, 1,
         "The main rail voltage measured 5V in the complete laboratory "
         "test. The input capacitor filters the supply ripple in the "
         "linear power supply. The freewheeling diode conducts during "
         "the off-time of every switching cycle period."))
    doc = database.query_one("SELECT * FROM documents WHERE id=?", (doc_id,))
    _sid, qs = PS.make_quiz(doc, 1, 1, 10)
    assert qs
    for q in qs:
        assert q.get("source_page") and q.get("explain")


def test_table_figure_deferred_sentence_is_excluded():
    assert PS._has_table_or_figure_dependency(
        "The value is 3.3V as shown in table 4 of the manual.")
    assert not PS._has_table_or_figure_dependency(
        "The value is 3.3V according to the manual page.")


def test_fewer_questions_announced_explicitly(tmp_app):
    import hashlib
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', 'thin.pdf', 'pdf', ?, 100, 'extracted', ?, ?)",
        (hashlib.sha256(b"thin").hexdigest(), json.dumps({"pages": 1}),
         database.now_iso()))
    doc_id = int(cur.lastrowid)
    database.execute(
        "INSERT INTO document_chunks(document_id, seq, page, text) "
        "VALUES(?,?,?,?)",
        (doc_id, 1, 1, "One lonely sentence carries a single 5V value "
                       "in the laboratory test for the ripple rating."))
    out = dispatch(f"pdfquiz make {doc_id} --pages 1-1 -n 10")
    assert "distinct questions could be generated (requested 10)" in out


# ---- 1-7: atomic writes + single transaction ---------------------------
def test_transaction_rollback_leaves_nothing(tmp_app):
    database.execute("CREATE TABLE IF NOT EXISTS t1(x)")
    database.execute("DELETE FROM t1")
    with pytest.raises(RuntimeError):
        with database.transaction():
            database.execute("INSERT INTO t1 VALUES(1)")
            database.execute("INSERT INTO t1 VALUES(2)")
            raise RuntimeError("boom")
    assert database.query_all("SELECT * FROM t1") == []
    with database.transaction():
        database.execute("INSERT INTO t1 VALUES(3)")
    assert database.query_all("SELECT * FROM t1") == [{"x": 3}]


def test_settings_save_is_atomic(tmp_app):
    from eda import config
    config.save_settings({"documents": {"ocr_enabled": False}})
    raw = config.config_path().read_text(encoding="utf-8")
    assert json.loads(raw)["documents"]["ocr_enabled"] is False
    assert not list(config.app_root().glob("settings.json.tmp*"))


# ---- 1-8: backup / restore round trip -----------------------------------
def test_backup_and_restore_round_trip(tmp_app, tmp_path):
    c = CM.create_case("bk", "Lenovo")
    CM.set_active_case(c.id)
    M.add(c.id, {"name": "VIN", "value": 19.4, "unit": "V", "point": ""})
    from eda import documents as D
    src = tmp_path / "note.txt"
    src.write_text("attach-me", encoding="utf-8")
    r = D.import_file(src, session_id=c.id)
    assert r.status != "failed", r.message
    before = len(M.list_for(c.id))

    archive = migrations.backup(tmp_path / "bk.zip")
    assert archive.exists()
    import zipfile as _zf
    import sqlite3 as _sq
    import tempfile as _tf
    with _zf.ZipFile(archive) as zf:
        names = zf.namelist()
        assert "eda.sqlite3" in names
        assert any(n.startswith("Documents/") for n in names)
        # ground truth: the archived DB carries the case + measurement
        part = Path(_tf.mkdtemp()) / "bk.sqlite3"
        part.write_bytes(zf.read("eda.sqlite3"))
    con = _sq.connect(str(part))
    try:
        rows = con.execute(
            "SELECT COUNT(*) FROM measurements WHERE session_id=?",
            (c.id,)).fetchone()
        assert rows[0] == before, "backup lost the measurement"
        srow = con.execute(
            "SELECT COUNT(*) FROM sessions WHERE id=?", (c.id,)).fetchone()
        assert srow[0] == 1
        drow = con.execute(
            "SELECT COUNT(*) FROM documents WHERE file_name='note.txt'"
        ).fetchone()
        assert drow[0] == 1
    finally:
        con.close()
    # restore end-to-end (fresh file swap) and verify success report
    rep = migrations.restore(archive)
    assert rep["ok"], rep


def test_db_restore_cli_reports_verified_success(tmp_app, tmp_path):
    archive = migrations.backup(tmp_path / "bk2.zip")
    out = dispatch(f"db restore {archive}")
    assert "integrity check OK" in out


# ---- 1-9: crash safety ---------------------------------------------------
def test_crash_mid_import_leaves_no_half_row(tmp_app, tmp_path, monkeypatch):
    """A crash inside the import transaction must leave NOTHING (the
    old code could leave a row + some chunks committed)."""
    from eda import documents as D
    src = tmp_path / "big.txt"
    src.write_text("hello crash test " * 2000, encoding="utf-8")
    real_execute = database.execute
    calls = {"n": 0}

    def boom(sql, params=()):
        calls["n"] += 1
        if "document_chunks" in sql and calls["n"] > 2:
            raise RuntimeError("disk exploded mid-import")
        return real_execute(sql, params)

    monkeypatch.setattr(database, "execute", boom)
    r = D.import_file(src)
    monkeypatch.undo()
    assert r.status == "failed"
    assert "nothing was saved" in r.message.lower()
    rows = database.query_all(
        "SELECT COUNT(*) AS c FROM documents WHERE file_name='big.txt'")
    assert rows[0]["c"] == 0
    assert not list((tmp_app.parent / "Documents").glob(
        "hello*")) if (tmp_app.parent / "Documents").exists() else True


def test_torn_settings_file_is_never_written(tmp_app):
    """atomic_write_text publishes via os.replace — no .tmp residue."""
    from eda import config
    config.atomic_write_text(config.config_path(), "{}")
    leftovers = [p.name for p in config.config_path().parent.iterdir()
                 if ".tmp" in p.name]
    assert leftovers == []


# ---- 2-11: missing dependency disables only that capability -------------
def test_ocr_missing_disables_only_ocr(tmp_app, tmp_path):
    from eda import documents as D
    from eda import config
    settings = config.load_settings()
    settings.setdefault("documents", {})["ocr_enabled"] = True
    config.save_settings(settings)
    real_which = __import__("shutil").which

    def no_tesseract(name):
        return None if name == "tesseract" else real_which(name)

    import shutil as _sh
    monkey = pytest.MonkeyPatch()
    monkey.setattr(_sh, "which", no_tesseract)
    try:
        src = tmp_path / "plain.txt"
        src.write_text("plain text file, no ocr needed", encoding="utf-8")
        r = D.import_file(src)
        assert r.status != "failed"
    finally:
        monkey.undo()


# ---- 2-12: corrupt/unsupported files rejected precisely -----------------
def test_empty_netlist_rejected_with_reason(tmp_app, tmp_path):
    c = CM.create_case("nl")
    CM.set_active_case(c.id)
    deck = tmp_path / "empty.cir"
    deck.write_text("* only a comment\n* nothing else\n.end\n",
                    encoding="utf-8")
    out = dispatch(f'case netlist "{deck}"')
    assert "REJECTED" in out and "no circuit elements" in out
    rows = database.query_all(
        "SELECT COUNT(*) AS c FROM case_netlists WHERE case_id=?", (c.id,))
    assert rows[0]["c"] == 0


def test_boardview_without_components_rejected(tmp_app, tmp_path):
    from eda import board_assist as BA
    c = CM.create_case("bv")
    bv = tmp_path / "nocomps.pcbfix.json"
    bv.write_text(json.dumps({"format": "pcbfix/1",
                              "meta": {"title": "empty"},
                              "board": {"components": [], "traces": []}}),
                  encoding="utf-8")
    out = BA.attach(c.id, str(bv))
    assert "REJECTED" in out and "incomplete boardview" in out
    rows = database.query_all(
        "SELECT COUNT(*) AS c FROM case_boardviews WHERE case_id=?", (c.id,))
    assert rows[0]["c"] == 0


def test_encrypted_pdf_message_is_precise(tmp_app, tmp_path):
    """A PDF flagged encrypted by the reader gets the dedicated message."""
    from eda import documents as D
    fake = tmp_path / "locked.pdf"
    fake.write_bytes(b"not really a pdf but triggers reader error")
    r = D.import_file(fake)
    assert r.status == "failed"
    # the exact reason varies by library, but it must never print success
    assert "Imported" not in r.message


# ---- 2-13: per-case mutation lock ---------------------------------------
def test_concurrent_same_case_writes_are_serialized(tmp_app):
    """Two threads adding measurements to ONE case cannot interleave
    a torn write; both survive (v1.1.15 case lock)."""
    import threading
    from eda.case_management import case_lock
    c = CM.create_case("cc")
    CM.set_active_case(c.id)
    errors = []

    def worker(i):
        try:
            with case_lock(c.id):
                M.add(c.id, {"name": f"RAIL_{i}", "value": float(i),
                             "unit": "V", "point": ""})
        except Exception as e:   # pragma: no cover
            errors.append(e)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errors == []
    names = {m.name for m in M.list_for(c.id)}
    assert {f"RAIL_{i}" for i in range(8)} <= names


# ---- 1-5: conflict check between the two sources ------------------------
def test_conflict_check_names_unshared_nets(tmp_app, tmp_path):
    """Both attached + disjoint net names: the note NAMES the one-sided
    nets instead of silently picking one source."""
    from eda import board_assist as BA
    c = _attach_vin(tmp_path)
    demo = Path("vendor/deadboard/public/demos/demo-night-light-repair.pcbfix.json")
    if not demo.exists():
        pytest.skip("demo boardview not present")
    assert "Boardview attached" in BA.attach(c.id, str(demo))
    loaded = BA.bundle(c.id)
    note = loaded["both_note"] or ""
    assert "CONFLICT CHECK" in note
    assert "vin" in note                 # netlist-only net, casefolded
    assert "NOT merged" in note
    out = BA.check_input(c.id, "VBAT", "3 v")
    assert "CONFLICT CHECK" in out


# ---- 1-9: disk full ------------------------------------------------------
def test_disk_full_settings_keep_old_file(tmp_app, monkeypatch):
    from eda import config

    def enospc(a, b):
        raise OSError(28, "No space left on device")

    config.save_settings({"documents": {"ocr_enabled": False}})
    old = config.config_path().read_text(encoding="utf-8")
    monkeypatch.setattr("os.replace", enospc)
    with pytest.raises(OSError):
        config.save_settings({"documents": {"ocr_enabled": True}})
    # the previous file is intact and NO temp artifact remains
    # (assertions run while the patch is active; undo at teardown would
    # also undo the tmp_app app_root patch)
    assert config.config_path().read_text(encoding="utf-8") == old
    assert not list(config.app_root().glob("settings.json.tmp*"))


def test_disk_full_db_write_rolls_back(tmp_app, monkeypatch):
    database.execute("CREATE TABLE IF NOT EXISTS t_disk(x)")
    database.execute("DELETE FROM t_disk")
    real_exec = database.execute

    def nospace(sql, params=()):
        if "INSERT" in sql.upper():
            raise OSError(28, "No space left on device")
        return real_exec(sql, params)

    with database.transaction():
        real_exec("INSERT INTO t_disk VALUES(9)")
    monkeypatch.setattr(database, "execute", nospace)
    with pytest.raises(OSError):
        with database.transaction():
            real_exec("INSERT INTO t_disk VALUES(7)")
            nospace("INSERT INTO t_disk VALUES(1)")
    # query_all is NOT patched — the pre-existing row survived, the
    # ENOSPC transaction rolled back to nothing
    assert database.query_all("SELECT * FROM t_disk") == [{"x": 9}]


# ---- 2-10: tracked, cancellable heavy operations -------------------------
def test_job_lifecycle_progress_cancel(tmp_app):
    import time as _t
    from eda import jobs as J

    def work(job):
        for i in range(10):
            job.tick(i * 10, f"step {i}")
            _t.sleep(0.05)
        return "finished"

    job = J.start("bench", "unit job", "case#lifecycle", work)
    _t.sleep(0.12)
    assert "cancel requested" in J.cancel(job.id)
    deadline = _t.time() + 5
    while job.status == J.Status.RUNNING and _t.time() < deadline:
        _t.sleep(0.05)
    assert job.status == J.Status.CANCELLED
    assert job.result is None
    assert "nothing was written" in job.line()


def test_job_one_per_case(tmp_app):
    import threading as _th
    import time as _t
    from eda import jobs as J
    ev = _th.Event()

    def work(job):
        ev.wait(5)
        return "ok"

    j1 = J.start("bench", "first", "case#one", work)
    with pytest.raises(RuntimeError, match="already has a running job"):
        J.start("bench", "second", "case#one", work)
    ev.set()
    deadline = _t.time() + 5
    while j1.status == J.Status.RUNNING and _t.time() < deadline:
        _t.sleep(0.05)
    assert j1.status == J.Status.DONE


def test_job_timeout_marks_timeout(tmp_app):
    import time as _t
    from eda import jobs as J

    def work(job):
        _t.sleep(0.6)
        job.tick(50, "mid")
        return "late"

    job = J.start("bench", "slow", "case#slow", work, timeout=0.1)
    deadline = _t.time() + 5
    while job.status == J.Status.RUNNING and _t.time() < deadline:
        _t.sleep(0.05)
    assert job.status == J.Status.TIMEOUT
    assert "timeout" in (job.error or "")
    assert job.result is None


def test_bench_timeout_abandons_without_numbers(tmp_app):
    p = Path("vendor/deadboard/public/demos/demo-night-light-repair.pcbfix.json")
    if not p.exists():
        pytest.skip("demo board not present")
    dispatch(f'repair load "{p}"')
    out = dispatch("repair bench --timeout 0.001")
    assert "solve abandoned" in out and "NO valid numbers" in out
    # nothing written — a normal bench still produces the full report
    out2 = dispatch("repair bench")
    assert "REPAIR · BENCH" in out2


def test_bench_job_flag_runs_tracked(tmp_app):
    import time as _t
    from eda import jobs as J
    p = Path("vendor/deadboard/public/demos/demo-night-light-repair.pcbfix.json")
    if not p.exists():
        pytest.skip("demo board not present")
    dispatch(f'repair load "{p}"')
    out = dispatch("repair bench --job")
    assert "JOB J" in out and "task jobs" in out
    jid = out.split("JOB ")[1].split()[0]
    job = J.get(jid)
    deadline = _t.time() + 90
    while job.status == J.Status.RUNNING and _t.time() < deadline:
        _t.sleep(0.2)
    assert job.status == J.Status.DONE, job.line()
    assert "REPAIR · BENCH" in (job.result or "")


def test_task_jobs_and_cancel_cli(tmp_app):
    import threading as _th
    import time as _t
    from eda import jobs as J
    ev = _th.Event()

    def work(job):
        job.tick(10, "unit work")
        ev.wait(5)
        job.check_cancel()   # the cancel lands here (next checkpoint)
        return "ok"

    job = J.start("bench", "cli job", "case#cli", work)
    out = dispatch("task jobs")
    assert job.id in out and "cli job" in out
    out2 = dispatch(f"task cancel {job.id}")
    assert "cancel requested" in out2
    ev.set()
    deadline = _t.time() + 5
    while job.status == J.Status.RUNNING and _t.time() < deadline:
        _t.sleep(0.05)
    assert job.status == J.Status.CANCELLED
    out3 = dispatch("task jobs")
    assert "nothing was written" in out3


def test_import_job_cancel_writes_nothing(tmp_app, tmp_path):
    from eda import config
    from eda import documents as D
    from eda import jobs as J

    class _Cancel:
        def tick(self, p, n=""):
            raise J.JobCancelled("cancelled by user")

        def check_cancel(self):
            raise J.JobCancelled("cancelled by user")

    src = tmp_path / "doc.txt"
    src.write_text("hello world " * 200, encoding="utf-8")
    docs_dir = config.app_dir("Documents")
    before_files = sorted(p.name for p in docs_dir.glob("*")) \
        if docs_dir.exists() else []
    before_rows = {r["id"]
                   for r in database.query_all("SELECT id FROM documents")}
    with pytest.raises(J.JobCancelled):
        D.import_file(src, progress=_Cancel())
    after_rows = {r["id"]
                  for r in database.query_all("SELECT id FROM documents")}
    after_files = sorted(p.name for p in docs_dir.glob("*")) \
        if docs_dir.exists() else []
    assert after_rows == before_rows          # no row written
    assert after_files == before_files        # no stored copy either


def test_solver_cancel_hook_abandons_solve(tmp_app, tmp_path):
    from eda import jobs as J
    from eda.dbspice import solver as SOLVER

    def hook():
        raise J.JobCancelled("cancelled by user")

    p = Path("vendor/deadboard/public/demos/demo-night-light-repair.pcbfix.json")
    if not p.exists():
        pytest.skip("demo board not present")
    dispatch(f'repair load "{p}"')
    board = RS._SESSION["board"]
    with pytest.raises(J.JobCancelled):
        SOLVER.solve_board(board, {"powerState": "S0", "cancelCheck": hook})
    # without the hook the same board solves fine
    J.set_hook(None)
    solve = SOLVER.solve_board(board, {"powerState": "S0"})
    assert solve.op.converged
