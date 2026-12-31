"""ACCEPTANCE PATH v2 (round 9): the repair game on a named motherboard —
MNT Reform 2 — following THE SAME net and THE SAME test point from load
through a virtual fault to the comparison against the healthy board.

Two arcs, one session:
  A. C35 — the part the scenario's +5 V objective (4.85–5.15 V) names.
     Probe C35.1 (the SAME test point) before / during / after a 1 Ω
     leak across the part. Finding (honest): this synthesized deck's
     +5 V rail is fed by an (almost) ideal source, so even a 1 Ω leak
     only shifts the point by ~25 mV — measurable and repeatable, but
     never below spec; the fix restores the EXACT healthy value.
  B. D2 — a diode in the gated 30 V input string (bench supply clipped
     to 30V_GATE, per the scenario text). The bench node Net-_D2-K_
     (the SAME node each time) collapses when the diode goes open and
     returns to the golden value after the fix.

The healthy-board reference = the readings taken BEFORE the fault on
the as-shipped board (+5 V and the gate string are healthy as shipped;
only the designed +3V3 puzzle is dead, 2/3 baseline).
"""
import sys, tempfile, pathlib, shutil, glob, time, re

sys.path.insert(0, "src")
tmp = pathlib.Path(tempfile.mkdtemp()) / "EDA"
(tmp / "Knowledge").mkdir(parents=True)
for f in glob.glob("Knowledge/*.json"):
    shutil.copy(f, tmp / "Knowledge" / pathlib.Path(f).name)
from eda import config, database
config.app_root = lambda: tmp
database._connections.clear()
database.init_db()
from eda.cli import dispatch

P = "vendor/deadboard/public/demos/demo-mnt-reform2-mb30.pcbfix.json"
t0 = time.time()
def mark(label):
    print(f"[{time.time() - t0:7.1f}s] {label}", flush=True)

PROBE = re.compile(r"DMM VDC at (\S+)\s*→\s*(-?\d+\.?\d*)\s*V")
ROW = re.compile(r"(\S+)\s+(-?\d+\.\d+) V\s+(-?\d+\.\d+) V\s+([+-]?\d+\.?\d*)")

def probe_v(out, pad=None):
    for m in PROBE.finditer(out):
        if pad is None or m.group(1).endswith("." + str(pad)):
            return float(m.group(2))
    return None

def node_values(out, node):
    for ln in out.splitlines():
        m = ROW.search(ln)
        if m and m.group(1).casefold() == node.casefold():
            return float(m.group(2)), float(m.group(3))  # golden, faulty
    return None, None

def obj_line(out):
    for ln in out.splitlines():
        if "test bench" in ln:
            return ln.strip()
    return "?"

D2_NODE = "Net-_D2-K_"

# ---------------- arc A: leak on the +5 V objective test point ----------
dispatch(f'repair load "{P}"')
mark("1 · load MNT Reform 2")
p1 = dispatch("repair probe C35")
v_h = probe_v(p1)
mark(f"2 · probe C35.1 (healthy)  : {v_h} V")
b1 = dispatch("repair bench")
g_d2, f_d2_ship = node_values(b1, D2_NODE)
mark(f"3 · bench baseline · {obj_line(b1)} · [{D2_NODE}] golden={g_d2}")

dispatch("repair inject C35 leak 1")
p2 = dispatch("repair probe C35")
v_f = probe_v(p2)
mark(f"4 · inject C35 leak 1Ω → probe C35.1 (faulty): {v_f} V")
dispatch("repair fix C35")
p3 = dispatch("repair probe C35")
v_x = probe_v(p3)
b3 = dispatch("repair bench")
mark(f"5 · fix C35 → probe C35.1 (fixed): {v_x} V · {obj_line(b3)}")

# ---------------- arc B: open series feed in the gated 30 V string ------
# L2 (0.02 Ω, the board's modeled inductor) is the SERIES feed from
# bat1fused into the D2/D29 string; opening it collapses BOTH bench
# nodes (Net-_D2-K_ and Net-_D29-K_) exactly like the round-8 random
# fault did. (burnt on D2 itself does nothing — D2 is the clamp to
# GND, a parallel part; a fault must sit in the series path.)
dispatch("repair inject L2 burnt")
b4 = dispatch("repair bench")
g_d2b, f_d2 = node_values(b4, D2_NODE)
p4 = dispatch("repair probe L2 1")
mark(f"6 · inject L2 burnt → bench [{D2_NODE}] golden={g_d2b} faulty={f_d2}"
     f" · probe L2.1={probe_v(p4)} · {obj_line(b4)}")
dispatch("repair fix L2")
b5 = dispatch("repair bench")
g_d2c, f_d2x = node_values(b5, D2_NODE)
mark(f"7 · fix L2 → bench [{D2_NODE}] golden={g_d2c} faulty={f_d2x} "
     f"· {obj_line(b5)}")

# ---------------- checks ------------------------------------------------
okA_fault = (v_h is not None and v_f is not None
             and (v_h - v_f) >= 0.010)                    # measurable sag
okA_restored = (v_x is not None and v_h is not None
                and abs(v_x - v_h) <= 0.005)              # exact restore
okB_collapsed = (g_d2b is not None and f_d2 is not None
                 and abs(f_d2 - g_d2b) > 1.0)             # node collapsed
okB_restored = (g_d2c is not None and f_d2x is not None
                and abs(f_d2x - g_d2c) <= 0.10)           # back to golden
okA_obj = obj_line(b3) == obj_line(b1)
okB_obj = obj_line(b5) == obj_line(b1)
print("", flush=True)
print(f"ARC A · leak on C35 (same point C35.1): measurable sag {okA_fault} "
      f"(healthy {v_h} → faulty {v_f} V)", flush=True)
print(f"ARC A · exact restoration after fix   : {okA_restored} "
      f"(fixed {v_x} vs healthy {v_h} V)", flush=True)
print(f"ARC A · objectives back to baseline   : {okA_obj} "
      f"({obj_line(b3)})", flush=True)
print(f"ARC B · open L2 collapsed {D2_NODE}  : {okB_collapsed} "
      f"(golden {g_d2b} → faulty {f_d2} V)", flush=True)
print(f"ARC B · same node back to golden      : {okB_restored} "
      f"(faulty {f_d2x} vs golden {g_d2c} V)", flush=True)
print(f"ARC B · objectives back to baseline   : {okB_obj} "
      f"({obj_line(b5)})", flush=True)
all_ok = all([okA_fault, okA_restored, okA_obj, okB_collapsed,
              okB_restored, okB_obj])
print("ACCEPTANCE", "PASS" if all_ok else "FAIL", flush=True)
