"""The game: newGame (seeded dealing), judge, scoring, progress, the
expected-voltage table, the expert's path, and the teach-me scenarios."""
from __future__ import annotations

import math
from typing import Dict, List, Optional

from .en import parse, fmt
from . import library as L
from .library import pins_of, pin_nets, split_pin, TYPES, value_text
from .faults import faults, inject, part_name, pin_label, KINDS
from .meter import (Sim, good_sim, evaluate, measure, volts, resistance,
                    diode_test, COST, MODES, OHMS_OL, CONT_OHMS, RAW_MIN)

PAR = 3


# ---------------- seeded rng (mulberry32) ----------------

def rng(seed: int):
    a = seed & 0xFFFFFFFF

    def next_f():
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = a
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + ((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return next_f


def new_game(o: Optional[dict] = None) -> dict:
    """Start a game: {circuit | level, build, seed, fault?, board_faults?}."""
    o = o or {}
    rand = rng(o.get("seed", 1))
    build = o.get("build", "pcb")
    level = o.get("level", 2)
    if o.get("circuit"):
        pool = [L.get(o["circuit"])] if L.get(o["circuit"]) else []
    else:
        pool = [c for c in L.list_circuits()
                if (c.get("level", 1) <= max(level, 1) + 1
                    and (c.get("level", 1)) >= level - 1)]
    if not pool:
        pool = L.list_circuits()
    board_faults = o.get("board_faults") or {}
    for tries in range(40):
        c = pool[int(rand() * len(pool))]
        bf = board_faults.get(c["id"])
        fs = faults(c, build, bf)
        if o.get("fault"):
            fs = [f for f in fs if f["id"] == o["fault"]]
        elif not o.get("circuit") or tries < 20:
            lv = [f for f in fs
                  if f["level"] <= level
                  and f["level"] >= (2 if level == 3 else 1)]
            if lv:
                fs = lv
        while fs:
            i = int(rand() * len(fs))
            f = fs.pop(i)
            ev = evaluate(c, f)
            if ev["ok"]:
                gm, gr = good_sim(c)
                return {"c": c, "build": build, "fault": f,
                        "M": ev["M"], "r": ev["r"], "good": gr,
                        "symptoms": ev["symptoms"], "diffs": ev["diffs"],
                        "seed": o.get("seed")}
        if o.get("fault"):
            break
    raise RuntimeError("no visible fault found")


def complaint(g: dict) -> str:
    return "; and ".join(s["text"] for s in g["symptoms"][:2])


def judge(g: dict, guess: dict) -> dict:
    """Is a diagnosis right? guess = {ref, kind, nets?, net?, unit?}."""
    f = g["fault"]
    if guess.get("ref") != f["ref"]:
        return {"ok": False, "part": False}
    a, b = guess.get("kind"), f["kind"]
    same = (a == b or (a, b) in (("bridge", "touch"), ("touch", "bridge"),
                                 ("track", "jumper"), ("jumper", "track")))
    if not same:
        return {"ok": False, "part": True}
    if f.get("nets"):
        ok = (bool(guess.get("nets"))
              and sorted(guess["nets"]) == list(f["nets"]))
        return {"ok": ok, "part": True}
    if f.get("net"):
        return {"ok": guess.get("net") == f["net"], "part": True}
    if f.get("unit") and guess.get("unit") and guess["unit"] != f["unit"]:
        return {"ok": False, "part": True}
    return {"ok": True, "part": True}


def score(time: int, wrong: int = 0, mode: str = "challenge",
          solved: bool = True) -> int:
    """1000 at par (3 units) or less, −8 % per unit over, −40 % per wrong
    call; practice scores half, teach-me nothing; unsolved 0."""
    if not solved or mode == "teach":
        return 0
    s = (1000 * 0.92 ** max(0, time - PAR) * 0.6 ** wrong
         * (0.5 if mode == "practice" else 1.0))
    return round(s)


def empty_progress() -> dict:
    return {"played": 0, "solved": 0, "probes": 0, "time": 0, "points": 0,
            "byCircuit": {}, "byKind": {}, "history": []}


def record(p0: Optional[dict], res: dict) -> dict:
    import json
    p = json.loads(json.dumps(p0 or empty_progress()))
    p["played"] += 1
    if res.get("solved"):
        p["solved"] += 1
        p["probes"] += res.get("probes", 0)
        p["time"] += res.get("time", 0)
        p["points"] += res.get("points", 0)
    bc = p["byCircuit"].setdefault(res["circuit"],
                                   {"played": 0, "solved": 0, "best": 0})
    bc["played"] += 1
    if res.get("solved"):
        bc["solved"] += 1
        bc["best"] = max(bc["best"], res.get("points", 0))
    bk = p["byKind"].setdefault(res["kind"], {"played": 0, "solved": 0})
    bk["played"] += 1
    if res.get("solved"):
        bk["solved"] += 1
    p["history"].insert(0, {"circuit": res["circuit"], "kind": res["kind"],
                            "solved": bool(res.get("solved")),
                            "probes": res.get("probes", 0),
                            "points": res.get("points", 0),
                            "mode": res.get("mode"),
                            "at": res.get("at", 0)})
    p["history"] = p["history"][:30]
    return p


def average_probes(p: dict) -> float:
    return p["probes"] / p["solved"] if p and p.get("solved") else 0.0


# ---------------- explanation ----------------

def net_order(c: dict) -> List[str]:
    """Nets in the order an expert follows them (supply outwards, BFS)."""
    pn = pin_nets(c)
    by_part: Dict[str, set] = {}
    for pin, net in pn.items():
        ref = split_pin(pin)[0]
        by_part.setdefault(ref, set()).add(net)
    gnd = c.get("ground") or "GND"
    starts = []
    for p in c["parts"]:
        if p["type"] == "CONN" and p.get("sim") and any(
                k in p["sim"] for k in ("dc", "dual", "sine", "pulse")):
            for pin in pins_of(p):
                n = pn.get(f"{p['ref']}.{pin}")
                if n and n != gnd:
                    starts.append(n)
    order, seen = [], {gnd}
    q = list(dict.fromkeys(starts))
    seen.update(q)
    while q:
        n = q.pop(0)
        order.append(n)
        for nets in by_part.values():
            if n in nets:
                for m in nets:
                    if m not in seen:
                        seen.add(m)
                        q.append(m)
    for n in (c.get("nets") or {}):
        if n not in seen:
            order.append(n)
    return order


def voltage_table(g: dict) -> List[dict]:
    """The expected voltages, net by net, with the faulty circuit's."""
    c = g["c"]
    rows = []
    seen = set()
    for net in net_order(c) + [c.get("ground") or "GND"]:
        if net in seen or net not in (c.get("nets") or {}):
            continue
        seen.add(net)
        a = g["good"].stats_of(net)
        pins = c["nets"][net]
        bs = [g["r"].stats_of(g["M"].pad[p]) for p in pins]
        split = len({g["M"].pad[p] for p in pins}) > 1

        def _wrong(x):
            return (_differs(a["avg"], x["avg"])
                    or _differs(a["pp"], x["pp"], 0.1, 0.1)
                    or (math.isfinite(a["freq"]) != math.isfinite(x["freq"]))
                    or (math.isfinite(a["freq"])
                        and abs(x["freq"] - a["freq"]) > 0.05 * a["freq"]))

        rows.append({"net": net, "pins": pins, "good": a, "bad": bs[0],
                     "badAll": bs, "split": split,
                     "wrong": any(_wrong(x) for x in bs)})
    return rows


def _differs(a: float, b: float, abs_: float = 0.05, rel: float = 0.03):
    return abs(a - b) > abs_ + rel * max(abs(a), abs(b))


def _fmt_stat(s: dict) -> str:
    if s["pp"] > 0.2:
        freq = (f" at {fmt(s['freq'], 'Hz')}"
                if math.isfinite(s["freq"]) else "")
        return f"{fmt(s['min'], 'V')} … {fmt(s['max'], 'V')}{freq}"
    return fmt(s["avg"], "V")


def expert_path(g: dict) -> List[str]:
    """The expert's reasoning, as text steps with the real numbers."""
    c, f = g["c"], g["fault"]
    steps = []
    # 1. supplies
    sup = [p for p in c["parts"] if p["type"] == "CONN" and p.get("sim")
           and any(k in p["sim"] for k in ("dc", "dual"))]
    for p in sup:
        pins = pins_of(p)
        plus, minus = f"{p['ref']}.{pins[0]}", f"{p['ref']}.{pins[-1]}"
        a = volts(g["good"], plus, minus)
        b = volts(g["r"], plus, minus)
        tail = (" — the supply itself is wrong, so look there before "
                "anything else." if _differs(a, b)
                else " — fine, so the fault is in the circuit.")
        steps.append(f"Check the supply first: across {p['ref']} "
                     f"({pin_label(c, plus)} to {pin_label(c, minus)}) "
                     f"should read {fmt(a, 'V')}; it reads {fmt(b, 'V')}{tail}")
    # 2. half-split
    table = voltage_table(g)
    gnd = c.get("ground") or "GND"
    order = [t for t in table if t["net"] != gnd]
    if len(order) > 2:
        mid = order[len(order) // 2]
        tail = ("It is wrong, so the fault is at or before it."
                if mid["wrong"] else
                "It is right, so the fault lies beyond it.")
        steps.append(f"Half-split: of the {len(order)} nets from the supply "
                     f"or input to the far end, measure the middle one first "
                     f"— {mid['net']} (expected {fmt(mid['good']['avg'], 'V')}, "
                     f"here {fmt(mid['bad']['avg'], 'V')}). {tail} Each "
                     f"reading halves what is left.")
    bad = [t for t in order if t["wrong"]]
    if bad:
        bad_set = {t["net"] for t in bad}

        def touches(p):
            return len({pin_nets(c).get(f"{p['ref']}.{pin}")
                        for pin in pins_of(p)} & bad_set)

        sus = [p["ref"] for p in c["parts"] if touches(p) >= 2]
        if not sus:
            sus = [p["ref"] for p in c["parts"] if touches(p) >= 1]
        first = bad[0]
        names = (f"only {first['net']} reads wrong" if len(bad) == 1
                 else ", ".join(t["net"] for t in bad) + " read wrong")
        split_note = ("; its pins do not even agree with each other, so the "
                      "net itself is broken" if first["split"] else "")
        sus_note = (", above all those that touch more than one of them"
                    if sus and len(bad) > 1 else "")
        steps.append(f"Compare with the expected voltages: {names} — "
                     f"following the circuit from the supply, "
                     f"{first['net']} first (expected "
                     f"{_fmt_stat(first['good'])}, measured "
                     f"{_fmt_stat(first['bad'])}{split_note}). A fault sits "
                     f"at the border between right and wrong readings, so "
                     f"the suspects are the parts on the wrong nets"
                     f"{sus_note}: {', '.join(sus)}.")
    else:
        steps.append("Every net reads its expected DC voltage, so the fault "
                     "shows only in a waveform or with the power off — use "
                     "the scope and the ohms range.")
    # 3. confirm power-off
    conf = _confirm_step(g)
    if conf:
        steps.append(conf)
    steps.append(f"So: {f['desc']}.")
    return steps


def _confirm_step(g: dict) -> Optional[str]:
    c, f = g["c"], g["fault"]
    p = next((q for q in c["parts"] if q["ref"] == f["ref"]), None)
    pins = pins_of(p) if p else []
    pr = lambda i: f"{f['ref']}.{pins[i]}"

    def ohm(M, a, b):
        R = resistance(M, a, b)
        return fmt(R, "Ω") if math.isfinite(R) else "OL"

    def dio(M, a, b):
        V = diode_test(M, a, b)
        return fmt(V, "V") if math.isfinite(V) else "OL"

    try:
        if f["kind"] in ("bridge", "touch"):
            return (f"Confirm with the power off: continuity between "
                    f"{pin_label(c, f['pins'][0])} and "
                    f"{pin_label(c, f['pins'][1])} should read "
                    f"{ohm(g['good'].M, f['pins'][0], f['pins'][1])}; it "
                    f"reads {ohm(g['M'], f['pins'][0], f['pins'][1])} — two "
                    f"nets that should be separate are joined. Look closely "
                    f"at the neighbouring pads with a loupe.")
        if f["kind"] in ("track", "jumper"):
            other = next((q for q in c["nets"][f["net"]]
                          if q not in f["pins"]), None)
            if other:
                return (f"Confirm with the power off: continuity from "
                        f"{pin_label(c, f['pins'][0])} to "
                        f"{pin_label(c, other)} (both on {f['net']}) should "
                        f"beep ({ohm(g['good'].M, f['pins'][0], other)}); "
                        f"it reads {ohm(g['M'], f['pins'][0], other)}. The "
                        f"net is broken between them.")
        if not p:
            return None
        T = p["type"]
        if T in ("R", "POT"):
            return (f"Confirm with the power off: {f['ref']} measured in "
                    f"circuit should read "
                    f"{ohm(g['good'].M, pr(0), pr(len(pins) - 1))}; it reads "
                    f"{ohm(g['M'], pr(0), pr(len(pins) - 1))}. (In circuit, "
                    f"parallel paths can pull a reading down — lift one leg "
                    f"if in doubt.)")
        if T in ("D", "LED", "ZD"):
            a, b = f"{f['ref']}.A", f"{f['ref']}.K"
            return (f"Confirm with the power off on the diode range: red on "
                    f"{pin_label(c, a)}, black on {pin_label(c, b)} should "
                    f"read {dio(g['good'].M, a, b)} and reversed "
                    f"{dio(g['good'].M, b, a)}; here {dio(g['M'], a, b)} "
                    f"and {dio(g['M'], b, a)}.")
        if T in ("NPN", "PNP"):
            a, b = ((f"{f['ref']}.B", f"{f['ref']}.E") if T == "NPN"
                    else (f"{f['ref']}.E", f"{f['ref']}.B"))
            # hoisted: nested same-quote f-strings are a <=3.11 SyntaxError
            rc, re_ = f"{f['ref']}.C", f"{f['ref']}.E"
            good_ce = ohm(g["good"].M, rc, re_)
            here_ce = ohm(g["M"], rc, re_)
            return (f"Confirm with the power off on the diode range: the "
                    f"base–emitter junction ({pin_label(c, a)} to "
                    f"{pin_label(c, b)}) should read {dio(g['good'].M, a, b)}, "
                    f"collector to emitter "
                    f"{good_ce}; "
                    f"here {dio(g['M'], a, b)} and "
                    f"{here_ce}.")
        if T in ("NMOS", "PMOS"):
            rd, rs = f"{f['ref']}.D", f"{f['ref']}.S"
            good_ds = ohm(g["good"].M, rd, rs)
            here_ds = ohm(g["M"], rd, rs)
            return (f"Confirm with the power off: drain to source should "
                    f"read {good_ds}; "
                    f"here {here_ds}. "
                    f"With power on, a gate that is driven but a drain that "
                    f"does not follow means the part.")
        if T in ("C", "CP"):
            if f["kind"] in ("short", "leaky", "reversed"):
                return (f"A capacitor hides from a DC meter. With the power "
                        f"off it should read {ohm(g['good'].M, pr(0), pr(1))} "
                        f"across; it reads {ohm(g['M'], pr(0), pr(1))}.")
            return ("A capacitor hides from a DC meter. Its open circuit or "
                    "lost capacitance shows as a wrong timing or a missing "
                    "filter on the scope; the in-circuit resistances around "
                    "it are all right, which leaves the capacitor. An ESR "
                    "meter, or lifting one leg and checking it, confirms it.")
        if T in ("NE555", "OPAMP2", "LM386"):
            return (f"The inputs and supply of {f['ref']} are right, but its "
                    f"output does not follow them: when every input is as "
                    f"expected and the output is not, the chip is the fault "
                    f"(after checking its supply pins and that nothing on "
                    f"the output is shorted — lift the output pin or the "
                    f"load to be sure).")
        if T in ("REG78", "LM317"):
            gnd_pin = c["nets"][c.get("ground") or "GND"][0]
            rout = f"{f['ref']}.OUT"
            out_gnd = ohm(g["M"], rout, gnd_pin)
            return (f"{f['ref']}'s input is present but its output is not, "
                    f"and the output does not measure as a short to ground "
                    f"({out_gnd} with the "
                    f"power off): the regulator is dead.")
        if T == "CONN":
            return ("Measure the supply at its own terminals, unloaded and "
                    "loaded: a flat battery sags under load; a dead supply "
                    "reads nothing at all.")
    except (KeyError, ValueError, ZeroDivisionError):
        return None
    return None


# ---------------- teach-me scenarios ----------------

SCENARIOS = [
    {
        "id": "led-backwards", "title": "The LED that never lights",
        "circuit": "led-resistor", "build": "pcb", "fault": "D1:reversed",
        "steps": [
            {"text": "The complaint: the LED does not light. Before touching anything, the expert checks the supply — no supply, nothing else matters. Red on the battery +, black on −.",
             "measure": {"mode": "volts", "red": "J1.+", "black": "J1.-"},
             "after": "It reads {r} (it should be {g}). The battery is fine, so the fault is on the board."},
            {"text": "Next, the voltage at the LED's anode pad. A working red LED clamps it to about 1.9 V.",
             "measure": {"mode": "volts", "red": "D1.A", "black": "J1.-"},
             "after": "It reads {r}, where it should be {g}. The anode sits at the full supply, so no current is flowing through R1: if it were, R1 would drop some of the 9 V."},
            {"text": "No current, yet a resistor that does not drop anything: either the path through the LED is open, or the LED is blocking. Power off, and switch to the diode range: red on the anode pad, black on the cathode pad.",
             "measure": {"mode": "diode", "red": "D1.A", "black": "D1.K"},
             "after": "It reads {r} — a good LED would show {g} in this direction."},
            {"text": "Now the other way round: red on the cathode pad, black on the anode pad.",
             "measure": {"mode": "diode", "red": "D1.K", "black": "D1.A"},
             "after": "It reads {r}: the LED conducts from its cathode pad to its anode pad, so it is in backwards. Check the flat on the rim — it marks the cathode — and the longer leg, the anode."},
        ],
    },
    {
        "id": "bjt-open-base", "title": "The switch that does not switch",
        "circuit": "bjt-led-switch", "build": "pcb", "fault": "Q1:openB",
        "steps": [
            {"text": "The complaint: the LED never lights, though the microcontroller is toggling its pin. Supply first: red on J1 +, black on −.",
             "measure": {"mode": "volts", "red": "J1.+", "black": "J1.-"},
             "after": "It reads {r} (expected {g}). Good."},
            {"text": "Is the input arriving? It is a square wave, so a DC meter would only show its average — the scope tells more. Scope on the input pin.",
             "measure": {"mode": "scope", "red": "J2.IN", "black": "J2.GND"},
             "after": "The scope shows {r}. The 3.3 V square wave is there, so the fault is between the input and the LED."},
            {"text": "Half-split: the base is in the middle of the chain (input → R1 → base → transistor → LED). Scope on Q1's base.",
             "measure": {"mode": "scope", "red": "Q1.B", "black": "J1.-"},
             "after": "The base swings {r}. A working base–emitter junction clamps the base to about 0.7 V ({g}); here it follows the R1–R2 divider all the way to 3 V. The junction is not conducting."},
            {"text": "Confirm with the power off: diode range, red on the base, black on the emitter.",
             "measure": {"mode": "diode", "red": "Q1.B", "black": "Q1.E"},
             "after": "It reads {r}; a good 2N3904 shows {g}. The base–emitter junction is open: the transistor is dead (or its base lead is not soldered)."},
        ],
    },
    {
        "id": "555-dry-cap", "title": "The flasher that flickers",
        "circuit": "555-astable-led", "build": "pcb", "fault": "C1:dry",
        "steps": [
            {"text": "The complaint: the flasher used to blink about once a second; now the LED looks steadily on, a little dim. Supply first, across the battery.",
             "measure": {"mode": "volts", "red": "J1.+", "black": "J1.-"},
             "after": "It reads {r} (expected {g}). Fine."},
            {"text": "The 555 is the heart of it: scope its output, pin 3.",
             "measure": {"mode": "scope", "red": "U1.OUT", "black": "U1.GND"},
             "after": "The output shows {r}; it should be {g}. It is oscillating — far too fast. The 555 itself works; its timing is wrong."},
            {"text": "The timing comes from R1, R2 and C1. The capacitor voltage (pins 2 and 6) should swing between ⅓ and ⅔ of the supply. Scope it.",
             "measure": {"mode": "scope", "red": "U1.THR", "black": "U1.GND"},
             "after": "It swings {r} — the thresholds are right ({g}), so the chip's comparators are fine. The RC time constant is wrong."},
            {"text": "Power off and measure the timing resistors in circuit. R1 first.",
             "measure": {"mode": "ohms", "red": "R1.1", "black": "R1.2"},
             "after": "R1 reads {r} (expected {g})."},
            {"text": "Then R2.",
             "measure": {"mode": "ohms", "red": "R2.1", "black": "R2.2"},
             "after": "R2 reads {r} (expected {g}). Both resistors are right, so the capacitor is the suspect — and an old electrolytic that has lost most of its capacitance (it dries out) is a classic. An ESR meter would show its high ESR; replace C1."},
        ],
    },
]


def scenario_game(sid: str) -> Optional[dict]:
    s = next((x for x in SCENARIOS if x["id"] == sid), None)
    if not s or not L.get(s["circuit"]):
        return None
    g = new_game({"circuit": s["circuit"], "build": s["build"],
                  "fault": s["fault"], "seed": 1})
    g["scenario"] = s
    return g


def step_readings(g: dict, step: dict):
    """The text of a step's reading: {r, g, bad, good}."""
    if not step.get("measure"):
        return None
    bad = measure(g, step["measure"])
    good = measure({"M": g["good"].M, "r": g["good"]}, step["measure"])
    return {"r": bad["text"], "g": good["text"], "bad": bad, "good": good}
