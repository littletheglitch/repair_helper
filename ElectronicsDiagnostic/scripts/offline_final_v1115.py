"""FINAL OFFLINE TEST (round-10, item 2-14): on this laptop, no network.

Two SEPARATE interpreter processes simulate closing and reopening the
program: phase A builds data (case + English measurement + English PDF
quiz + repair scenario + SQLite-safe backup), phase B reopens the SAME
app directory, verifies everything survived, RESTORES the backup and
re-verifies, and proves Persian input changes nothing anywhere.
"""
import json
import subprocess
import sys
import tempfile
import pathlib

TREE = pathlib.Path(__file__).resolve().parents[1] / \
    "work/eds_extract/EDS/ElectronicsDiagnostic"
LOG = "/home/z/my-project/work/offline_v1115.log"

PHASE_A = r'''
import sys, json, pathlib
sys.path.insert(0, "src")
appdir = pathlib.Path(sys.argv[1])
from eda import config, database
config.app_root = lambda: appdir
database._connections.clear()
database.init_db()
from eda import case_management as CM, conversation as CV, documents as D
from eda import measurements as M, sessions, pdfstudy as PS
from eda.cli import dispatch

# reportlab: a small ENGLISH 2-page PDF with measurable values
from reportlab.pdfgen import canvas
pdf = appdir / "english_test.pdf"
c = canvas.Canvas(str(pdf))
c.setFont("Helvetica", 11)
c.drawString(60, 760, "Bench notes - main rail")
c.drawString(60, 740, "The main rail voltage measured 5V after ten minutes "
                      "of warm-up time.")
c.drawString(60, 720, "The input capacitor filters the supply ripple in "
                      "the linear power supply.")
c.showPage()
c.setFont("Helvetica", 11)
c.drawString(60, 760, "Bench notes - secondary")
c.drawString(60, 740, "The freewheeling diode conducts during the off-time "
                      "of every switching cycle period.")
c.drawString(60, 720, "Standby voltage stayed at 19.4 volts across the "
                      "full laboratory test run.")
c.save()

c = CM.create_case("offline final")
CM.set_active_case(c.id)
deck = appdir / "vin.cir"
deck.write_text("VIN bench deck\nV1 VIN 0 19.4\nR0 VIN VIN-SENSE 0.1\n"
                "R1 VIN-SENSE 0 100\n.op\n.end\n", encoding="utf-8")
assert "attached" in dispatch(f'case netlist "{deck}"').lower()

res = D.import_file(pdf, session_id=c.id, requested_by="offline-test")
assert res.status in ("extracted", "partially_extracted"), res.message
doc_id = res.doc_id

# Persian input: refused, and it must NOT touch any store
fa_reply, fa_info = CV.reply(c.id, "ولتاژ ورودی ۱۹ ولت است ولی خروجی صفر است")
assert fa_info.get("persian_refused") is True, fa_reply
assert "not supported" in fa_reply
assert len(M.list_for(c.id)) == 0 and sessions.symptoms(c.id) == []

# English measurement: recorded
en_reply, _ = CV.reply(c.id, "VIN is 19.4 volts")
assert "19.4" in en_reply
assert any(m.name == "VIN" and m.value == 19.4 for m in M.list_for(c.id))

# English quiz from the imported PDF
out = dispatch(f"pdfquiz make {doc_id} --pages 1-2 -n 5")
assert "question" in out.lower() or "quiz" in out.lower(), out

# repair scenario on the training board
out = dispatch('repair load "vendor/deadboard/public/demos/'
               'demo-night-light-repair.pcbfix.json"')
assert "loaded" in out.lower(), out
out = dispatch("repair bench")
assert "REPAIR · BENCH" in out, out

# SQLite-consistent backup (zip: db + WAL/SHM handled by the backup API)
bk = dispatch("db backup")
assert "backup" in bk.lower(), bk
bpath = [ln.split()[-1] for ln in bk.splitlines()
         if "backup" in ln.lower() and (".zip" in ln.lower())][0]

manifest = {"case_id": c.id, "doc_id": doc_id,
            "backup": bpath,
            "measurements": [(m.name, m.value) for m in M.list_for(c.id)],
            "n_symptoms": len(sessions.symptoms(c.id))}
(appdir / "manifest.json").write_text(json.dumps(manifest))
print("PHASE_A_OK")
'''

PHASE_B = r'''
import sys, json, pathlib
sys.path.insert(0, "src")
appdir = pathlib.Path(sys.argv[1])
from eda import config, database
config.app_root = lambda: appdir
database._connections.clear()
database.init_db()
from eda import case_management as CM, conversation as CV, documents as D
from eda import measurements as M, sessions, pdfstudy as PS
from eda.cli import dispatch

man = json.loads((appdir / "manifest.json").read_text())

# everything survived the program close
c = CM.get_case(man["case_id"])
assert c is not None, "case lost after reopen"
ms = [(m.name, m.value) for m in M.list_for(c.id)]
assert ("VIN", 19.4) in ms, ms
assert D.list_documents(c.id), "document lost after reopen"
doc = D.list_documents(c.id)[0]
_sid, qs = PS.make_quiz(doc, 1, 2, 5)
assert qs, "quiz cannot be rebuilt after reopen"

# Persian input STILL refused after reopen — and changes nothing
fa_reply, fa_info = CV.reply(c.id, "ولتاژ ریل پنج ولت است")
assert fa_info.get("persian_refused") is True
assert len(M.list_for(c.id)) == len(man["measurements"])
assert sessions.symptoms(c.id) == []

# restore the backup, then re-verify the same data
out = dispatch(f"db restore {man['backup']}")
assert "restor" in out.lower(), out
assert "fail" not in out.lower(), out
c2 = CM.get_case(man["case_id"])
assert c2 is not None, "case lost after restore"
ms2 = [(m.name, m.value) for m in M.list_for(c2.id)]
assert ms2 == ms, (ms2, ms)
assert D.list_documents(c2.id), "document lost after restore"
doc2 = D.list_documents(c2.id)[0]
_sid, qs2 = PS.make_quiz(doc2, 1, 2, 5)
assert qs2, "quiz lost after restore"
print("PHASE_B_OK")
'''


def run_phase(code, appdir):
    p = subprocess.run([sys.executable, "-c", code, str(appdir)],
                       cwd=str(TREE), capture_output=True, text=True,
                       timeout=600)
    return p


def main():
    appdir = pathlib.Path(tempfile.mkdtemp()) / "EDA"
    (appdir / "Knowledge").mkdir(parents=True)
    import shutil
    for f in (TREE / "Knowledge").glob("*.json"):
        shutil.copy(f, appdir / "Knowledge" / f.name)
    pa = run_phase(PHASE_A, appdir)
    log = f"[phase A] rc={pa.returncode}\n{pa.stdout[-800:]}\n{pa.stderr[-800:]}\n"
    if pa.returncode != 0 or "PHASE_A_OK" not in pa.stdout:
        pathlib.Path(LOG).write_text(log + "OFFLINE FAIL (phase A)")
        print(log + "OFFLINE FAIL (phase A)")
        return
    pb = run_phase(PHASE_B, appdir)
    log += f"[phase B] rc={pb.returncode}\n{pb.stdout[-800:]}\n{pb.stderr[-800:]}\n"
    ok = pb.returncode == 0 and "PHASE_B_OK" in pb.stdout
    verdict = "OFFLINE PASS" if ok else "OFFLINE FAIL (phase B)"
    pathlib.Path(LOG).write_text(log + verdict)
    print(log + verdict)


if __name__ == "__main__":
    main()
