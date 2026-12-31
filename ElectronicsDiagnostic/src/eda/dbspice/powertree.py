"""Behavioral power-tree models: universal converter templates.

Port of src/spice/powertree.ts + powermodels.ts + loads.ts (DEADBOARD),
restructured: instead of emitting B-source expressions (which the JS engine
compiles), the converters stamp their Norton equations directly — the same
math, natively:

  output : I = clamp(G·(Vset − Vout), −lim, +lim) · EN · UVLO
  input  : switcher Pout/(η·Vin); linear Iout
  UVLO   : input must exceed the target (+ headroom); 2.5 V for switches
  enable : named EN net above `enVth` (active-low nets: below it)

Net semantics (isGroundName / netBase / railVoltage / netRole /
powerStateRank) are ported verbatim from powertree.ts.
"""
from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Set, Tuple

from .devices import Device, DevReport, stamp_i, Ctx
from .connectivity import Conn


# ---------------- net semantics (powertree.ts) ----------------

def is_ground_name(n: str) -> bool:
    return bool(re.match(r"^(GND|VSS|AGND|DGND|PGND|SGND|GND_[A-Z0-9_]+|"
                         r"[A-Z0-9_]+_GND|0)$", n or "", re.I))


def net_base(name: str) -> str:
    return re.sub(r"^.*/", "", name or "")


def rail_voltage(name: str) -> Optional[float]:
    """Nominal voltage encoded in a rail name (PP3V3_S0 → 3.3, +5V → 5,
    PP-5V / -5V / -12V → negative)."""
    name = net_base(name or "").translate(
        str.maketrans({0x2212: "-", 0x2013: "-", 0x2014: "-",
                       0xFE63: "-", 0xFF0D: "-"}))
    # negative rails first: the sign must survive (v1.1.7) — "-5V",
    # "−5V" and "PP-5V" all resolve to -5.0
    neg = re.match(r"^(?:PP)?[-−](\d+)(?:\.(\d+))?V", name, re.I)
    if neg:
        v = float(f"{neg.group(1)}.{neg.group(2) or 0}")
        return -v if 0 < v < 60 else None
    stripped = re.sub(r"^\+", "", name)
    d = re.match(r"^(?:PP|P|VCC_?|VDD_?|V_?)?(\d+)\.(\d+)V", stripped, re.I)
    if d:
        v = float(f"{d.group(1)}.{d.group(2)}")
        return v if 0 < v < 60 else None
    m = (re.match(r"^(?:PP|P|\+|VCC_?|VDD_?|V_?)?(\d+)V(\d*)", stripped, re.I)
         or re.match(r"^(?:PP|P|\+)?(\d+)V(\d*)", name, re.I))
    if not m:
        return None
    v = float(f"{m.group(1)}.{m.group(2) or 0}")
    return v if 0 < v < 60 else None


_RAIL_RE = re.compile(r"^(PP|VCC|VDD|VIN|VBAT|VBUS|VSYS|VMAIN|\+\d|P\d+V\d*"
                      r"|\d+V\d*_|\d+\.\d+V)", re.I)
_ROLE_TOKENS = [
    ("pgood", re.compile(r"^(PGOOD|PGD|PWRGD|PG|PWR_GOOD|PGOOD_L)$")),
    ("boot", re.compile(r"^(BOOT|BST|BOOTSTRAP|BOOST_CAP|BOOST)$")),
    ("gate", re.compile(r"^(DRVH|DRVL|UGATE\d*|LGATE\d*|HGATE|HDRV|LDRV|GATE"
                        r"|[A-Z]?GATE|DRV)$")),
    ("switch", re.compile(r"^(LL|SW|LX|PHASE\d*|SWN|SWNODE)$")),
    ("feedback", re.compile(r"^(FB|VFB|FBK)$")),
    ("sense", re.compile(r"^(ISNS|CSP|CSN|CS|SNS|SENSE|IMON|VSENSE|VMON|MON)$")),
    ("enable", re.compile(r"^(EN|ENA|ENABLE|ON|PWREN|EN_L|ON_L|ONOFF)$")),
]


def net_role(name: str) -> str:
    name = net_base(name)
    if is_ground_name(name):
        return "ground"
    if re.match(r"^unconnected-", name, re.I):
        return "signal"
    auto = re.match(r"^Net-\((.+)-([^()-]+)\)$", name, re.I)
    if auto:
        pin = auto.group(2).upper()
        pin = re.sub(r"^~\{(.*)\}$", r"\1_L", pin)
        for role, rx in _ROLE_TOKENS:
            if rx.match(pin) or rx.match(re.sub(r"\d+$", "", pin)):
                return role
        return "signal"
    n = name.upper()
    toks = re.split(r"[_\-.]", n)
    pp = n.startswith("PP")
    if re.match(r"^\d+V\d*_GATED?$", n):
        return "rail"
    for i in range(len(toks) - 1, 0, -1):
        tok = re.sub(r"\d+$", "", toks[i])
        for role, rx in _ROLE_TOKENS:
            if (rx.match(toks[i]) or rx.match(tok)) and not pp:
                return role
        if not pp and re.match(r"^(COMP|VREF|VREG|FUNC|SKIPSEL|SS|TRK|ILIM"
                               r"|RT|FREQ|MODE|IOUT|RF)$", tok):
            return "signal"
    if re.search(r"(GATE|_DIV(_L)?$)", n) and not pp:
        return "gate"
    if _RAIL_RE.match(n) and not re.search(r"(_DIV|_L$|_R_L$)",
                                            re.sub(r"^PP.*", "", n)):
        return "rail"
    return "signal"


def power_state_rank(name: str) -> Optional[float]:
    n = net_base(name).upper()
    m = re.search(r"(?:^|_)(G3H?|S5|S4|S3|S0)(SW)?(?:_|$|RS|[A-Z])", n)
    if not m:
        return None
    base = {"G3": 0, "G3H": 0, "S5": 1, "S4": 2, "S3": 3, "S0": 4}.get(m.group(1), 5)
    return base + (0.5 if (m.group(2) or re.search(r"S\dSW", n)) else 0)


# ---------------- power tree discovery ----------------

class PowerSource:
    def __init__(self, kind, ref, parts, input, output, enable=None,
                 pgood=None, feedback=None, switch_node=None, v_target=None,
                 v_source="unknown", confidence="low", why="", pmos=None):
        self.kind = kind          # buck boost ldo charger load-switch fet-switch diode-or pass-through
        self.ref = ref
        self.parts = parts
        self.input = input
        self.output = output
        self.enable = enable
        self.pgood = pgood
        self.feedback = feedback
        self.switch_node = switch_node
        self.v_target = v_target
        self.v_source = v_source
        self.confidence = confidence
        self.why = why
        self.pmos = pmos
        self.divider = None       # (top_ref, bot_ref, r_top, r_bot, ratio)


class PowerTree:
    def __init__(self, rails, sources, roots):
        self.rails = rails        # {name: {v, sources, loads}}
        self.sources = sources
        self.roots = roots


def _prefix_of(ref: str) -> str:
    return re.sub(r"\d.*$", "", ref or "").upper()


def _is_ic(c: dict) -> bool:
    p = _prefix_of(c.get("ref", ""))
    return bool(re.match(r"^(U|IC|PMIC|VR)$", p)) or (
        c.get("kind") == "ic" and not re.match(r"^(Q|D)$", p))


def _is_fet(c: dict) -> bool:
    return _prefix_of(c.get("ref", "")) in ("Q", "M")


def _is_inductor(c: dict) -> bool:
    return (_prefix_of(c.get("ref", "")) == "L"
            and len({p["name"] for p in c.get("pads", [])}) == 2)


def discover_power_tree(board: dict, conn: Conn) -> PowerTree:
    """Which part produces each rail, from what input, gated by which enable."""
    # index: net name → pins
    pins: Dict[str, List[Tuple[dict, str]]] = {}

    def name_of(net: int) -> str:
        return conn.net_names[net] if 0 <= net < len(conn.net_names) else ""

    def nets_of(c: dict) -> Dict[str, str]:
        idx = conn.pad_item.get(c["ref"])
        out = {}
        if not idx:
            return out
        cold = set((c.get("state") or {}).get("cold") or [])
        for pi, p in enumerate(c.get("pads", [])):
            if pi not in cold:
                out[p["name"]] = name_of(conn.net[idx[pi]])
        return out

    for c in board.get("components", []):
        if not (c.get("state") or {}).get("populated", True):
            continue
        for pad, nm in nets_of(c).items():
            if not nm:
                continue
            lst = pins.setdefault(nm, [])
            if not any(x[0] is c and x[1] == pad for x in lst):
                lst.append((c, pad))

    comps = [c for c in board.get("components", [])
             if (c.get("state") or {}).get("populated", True)]
    sources: List[PowerSource] = []
    inferred: Set[str] = set()

    def is_rail(n: Optional[str]) -> bool:
        return bool(n) and (n in inferred or net_role(n) == "rail")

    def caps_to_gnd(n: str) -> int:
        return sum(1 for c, _ in pins.get(n, [])
                   if _prefix_of(c["ref"]) == "C"
                   and any(is_ground_name(m) for m in nets_of(c).values()))

    def unnamed_input(c: dict, skip: Set[str]) -> Optional[str]:
        pins_on: Dict[str, int] = {}
        for n in nets_of(c).values():
            pins_on[n] = pins_on.get(n, 0) + 1
        cands = [n for n in pins_on
                 if n not in skip and not is_ground_name(n)
                 and net_role(n) == "signal" and caps_to_gnd(n) > 0]
        cands.sort(key=lambda n: (-pins_on[n], -caps_to_gnd(n)))
        return cands[0] if cands else None

    # 1. switching converters: inductor between a switch node and a rail
    for L in [c for c in comps if _is_inductor(c)]:
        nets = list(dict.fromkeys(nets_of(L).values()))
        if len(nets) != 2:
            continue
        n1, n2 = nets

        def switchy(n: str) -> bool:
            return any(c is not L and (_is_fet(c) or _is_ic(c)
                                       or _prefix_of(c["ref"]) == "D")
                       for c, _ in pins.get(n, []))

        def score(n: str) -> int:
            return ((2 if caps_to_gnd(n) == 0 else 0) + (1 if switchy(n) else 0)
                    + (2 if net_role(n) == "switch" else 0)
                    - (3 if is_rail(n) and n.startswith("PP") else 0))

        s1, s2 = score(n1), score(n2)
        if abs(s1 - s2) < 2:
            continue
        sw, rail = (n1, n2) if s1 > s2 else (n2, n1)
        if (net_role(rail) != "rail" and caps_to_gnd(rail) == 0
                and any(c is not L and (_is_fet(c) or _prefix_of(c["ref"]) == "D")
                        for c, _ in pins.get(rail, []))):
            continue
        sw_pins = [(c, p) for c, p in pins.get(sw, []) if c is not L]
        fets = list({id(c): c for c, _ in sw_pins if _is_fet(c)}.values())
        ctrl = next((c for c, _ in sw_pins if _is_ic(c)), None)
        if not ctrl:
            gate_nets = {n for f in fets for n in nets_of(f).values()
                         if net_role(n) == "gate"}
            for g in gate_nets:
                ctrl = next((c for c, _ in pins.get(g, []) if _is_ic(c)), None)
                if ctrl:
                    break
        diodes = [c for c, _ in sw_pins if _prefix_of(c["ref"]) == "D"]
        boost_diode = next((d for d in diodes
                            if any(n != sw and is_rail(n)
                                   for n in nets_of(d).values())), None)
        ctrl_nets = list(dict.fromkeys(nets_of(ctrl).values())) if ctrl else []

        def pick(role: str) -> Optional[str]:
            return next((n for n in ctrl_nets if net_role(n) == role), None)

        if boost_diode:
            out = next(n for n in nets_of(boost_diode).values()
                       if n != sw and is_rail(n))
            sources.append(PowerSource(
                "boost", ctrl["ref"] if ctrl else boost_diode["ref"],
                [L["ref"], boost_diode["ref"]] + [f["ref"] for f in fets],
                rail, out, pick("enable"), pick("pgood"), pick("feedback"), sw,
                rail_voltage(out),
                "rail-name" if rail_voltage(out) is not None else "unknown",
                "high" if ctrl else "medium",
                f"{L['ref']} from {rail} to switch node {sw}, rectified by "
                f"{boost_diode['ref']} into {out}"))
            continue
        in_cands: Set[str] = set()
        for f in fets:
            for n in nets_of(f).values():
                if is_rail(n) and n != rail:
                    in_cands.add(n)
        for n in ctrl_nets:
            if is_rail(n) and n != rail:
                in_cands.add(n)
        v_out = rail_voltage(rail)

        def input_named(n: str) -> int:
            return 1 if re.search(r"(^|_)P?VIN($|_)|_IN$", net_base(n), re.I) else 0

        ordered = sorted(in_cands, key=lambda n: (-(rail_voltage(n) or 99),
                                                  -input_named(n)))
        inp = ordered[0] if ordered else None
        if not inp and ctrl:
            fb = pick("feedback")
            inp = unnamed_input(ctrl, {sw, rail} | ({fb} if fb else set()))
            if inp:
                inferred.add(inp)
        sources.append(PowerSource(
            "buck", ctrl["ref"] if ctrl else (fets[0]["ref"] if fets else L["ref"]),
            [L["ref"]] + [f["ref"] for f in fets],
            inp, rail, pick("enable"), pick("pgood"), pick("feedback"), sw,
            v_out, "rail-name" if v_out is not None else "unknown",
            "high" if ctrl and inp else "medium" if ctrl or inp else "low",
            f"{L['ref']} from switch node {sw} into {rail}"
            + (f" (power stage {', '.join(f['ref'] for f in fets)})" if fets else "")
            + (f", controller {ctrl['ref']}" if ctrl else "")))

    produced = {s.output for s in sources}

    # 2. discrete FET switches between two rails
    for q in [c for c in comps if _is_fet(c)]:
        nets = list(dict.fromkeys(nets_of(q).values()))
        if len(nets) != 3:
            continue
        g = next((n for n in nets if net_role(n) in ("gate", "enable")
                  or re.search(r"DIV|_G$|_GATE", n)), None)
        if not g:
            continue
        ab = [n for n in nets if n != g]
        d, s = ab
        if not (is_rail(d) and is_rail(s)) or d == s:
            continue
        out, inp = (d, s) if True else (s, d)  # P-FET default: drain = output
        sources.append(PowerSource(
            "fet-switch", q["ref"], [], inp, out, g, pmos=True,
            v_target=None, v_source="input", confidence="medium",
            why=f"{q['ref']} P-FET between {inp} and {out}, gate {g}"))

    # 3. ICs passing one rail to another (LDOs / load switches)
    for u in [c for c in comps if _is_ic(c)]:
        nets = list(dict.fromkeys(nets_of(u).values()))
        if len(nets) > 12 or any(s.ref == u["ref"] for s in sources):
            continue
        rails = [n for n in nets if is_rail(n)]
        en0 = next((n for n in nets if net_role(n) == "enable"), None)
        pg0 = next((n for n in nets if net_role(n) == "pgood"), None)
        en = en0 or pg0
        pg = pg0 if en0 else None
        if len(rails) < 2 or not en:
            continue
        cand = [n for n in rails if n not in produced]
        for out in cand:
            others = [n for n in rails if n != out]
            vo = rail_voltage(out)
            higher = sorted((n for n in others
                             if (rail_voltage(n) or 99) > (vo or 0) + 0.05),
                            key=lambda n: rail_voltage(n) or 99)
            same = [n for n in others if vo is not None
                    and rail_voltage(n) is not None
                    and abs(rail_voltage(n) - vo) < 0.05]
            is_switch = bool(same)
            same_in = [n for n in same
                       if (power_state_rank(n) or 9) <= (power_state_rank(out) or 9)]
            if is_switch and not same_in:
                continue
            inp = same_in[0] if is_switch else (higher[0] if higher else None)
            if not inp:
                continue
            sources.append(PowerSource(
                "load-switch" if is_switch else "ldo", u["ref"], [], inp, out,
                enable=en, pgood=pg, v_target=None if is_switch else vo,
                v_source="input" if is_switch else
                ("rail-name" if vo is not None else "unknown"),
                confidence="medium" if en else "low",
                why=f"{u['ref']} ({len(nets)} nets) has {inp} and {out}, enable {en}"))
            produced.add(out)
            break

    # 4. diode OR-ing between rails
    for d in [c for c in comps if _prefix_of(c["ref"]) == "D"]:
        nets = list(dict.fromkeys(nets_of(d).values()))
        rails = [n for n in nets if is_rail(n)]
        if len(rails) < 2:
            continue
        counts: Dict[str, int] = {}
        for n in nets_of(d).values():
            counts[n] = counts.get(n, 0) + 1
        out = next((n for n in rails if n not in produced), None) \
            or rails[-1]
        for inp in [n for n in rails if n != out]:
            sources.append(PowerSource(
                "diode-or", d["ref"], [], inp, out, v_target=None,
                v_source="input", confidence="low",
                why=f"{d['ref']} between {inp} and {out}"))

    # 5. pass-through: fuses / sense resistors / beads between two rails
    edges = []
    for c in comps:
        pre = _prefix_of(c["ref"])
        if pre not in ("F", "R", "L", "XW", "SL", "FB"):
            continue
        nets = [n for n in dict.fromkeys(nets_of(c).values()) if is_rail(n)]
        if len(nets) != 2:
            continue
        a, b = nets
        related = (a.startswith(b) or b.startswith(a)
                   or re.sub(r"_(R|FET|FET_R|REG|REG_R|ISNS)$", "", a)
                   == re.sub(r"_(R|FET|FET_R|REG|REG_R|ISNS)$", "", b))
        r = c.get("value") if c.get("kind") == "resistor" else None
        if pre == "R" and r is not None and r > 1 \
                and c.get("label") != "Inductor" and not related:
            continue
        if any(c["ref"] in s.parts for s in sources):
            continue
        edges.append((a, b, c["ref"], pre))
    fed = {s.output for s in sources}
    oriented = set()
    changed = True
    while changed:
        changed = False
        for i, (a, b, ref, pre) in enumerate(edges):
            if i in oriented:
                continue
            fa, fb = a in fed, b in fed
            if fa == fb:
                continue
            inp, out = (a, b) if fa else (b, a)
            sources.append(PowerSource(
                "pass-through", ref, [], inp, out, v_target=None,
                v_source="input", confidence="medium",
                why=f"{ref} ({pre}) links {inp} → {out}"))
            fed.add(out)
            oriented.add(i)
            changed = True
    for i, (a, b, ref, pre) in enumerate(edges):
        if i in oriented:
            continue
        ra, rb = power_state_rank(a) or 9, power_state_rank(b) or 9
        inp, out = ((a, b) if ra != rb and ra < rb else
                    (b, a) if ra != rb else
                    (a, b) if len(a) <= len(b) else (b, a))
        sources.append(PowerSource(
            "pass-through", ref, [], inp, out, v_target=None,
            v_source="input", confidence="low",
            why=f"{ref} ({pre}) links {inp} → {out} (orientation by name)"))

    # feedback dividers: FB net with one R to the output and one to ground
    def ohm(c: dict) -> Optional[float]:
        if c.get("kind") == "resistor" and c.get("value") != 1000:
            return c.get("value")
        return None

    comp_by_ref = {c["ref"]: c for c in comps}

    def related(a: str, b: str) -> bool:
        return (a == b or a.startswith(b) or b.startswith(a)
                or re.sub(r"_(R|REG|REG_R|FET_R)$", "", a)
                == re.sub(r"_(R|REG|REG_R|FET_R)$", "", b))

    for src in sources:
        if src.kind not in ("buck", "boost", "ldo"):
            continue
        ctrl = comp_by_ref.get(src.ref)
        fb_nets = set()
        if src.feedback:
            fb_nets.add(src.feedback)
        if ctrl:
            fb_nets |= {n for n in nets_of(ctrl).values()
                        if net_role(n) == "feedback"}
        for fb in fb_nets:
            rs = [c for c, _ in pins.get(fb, [])
                  if _prefix_of(c["ref"]) == "R"]
            bot = top = None
            for rcmp in rs:
                other = next((n for n in nets_of(rcmp).values() if n != fb), None)
                if not other:
                    continue
                if is_ground_name(other):
                    bot = rcmp
                elif related(other, src.output):
                    top = rcmp
            rt = ohm(top) if top else None
            rb = ohm(bot) if bot else None
            if top and bot and rt is not None and rb is not None and rt >= 0 and rb > 0:
                src.feedback = fb
                src.divider = (top["ref"], bot["ref"], rt, rb, rb / (rt + rb))
                break

    # rail table
    rails: Dict[str, dict] = {}
    for n, ps in pins.items():
        if is_rail(n):
            rails[n] = {"v": rail_voltage(n), "sources": [], "loads": len(ps)}
    for s in sources:
        if s.output in rails:
            rails[s.output]["sources"].append(s)
    roots = [n for n, r in rails.items() if not r["sources"]]
    return PowerTree(rails, sources, roots)


# ---------------- power-state sequencing (sequencer.ts) ----------------

POWER_STATES = {"G3H": 0, "S5": 1, "S4": 2, "S3": 3, "S0": 4, "S0SW": 4.5}


def enables_for_state(tree: PowerTree, state: str) -> List[dict]:
    """Enables the power controller asserts in `state` (sequencer.enablesForState)."""
    rank = POWER_STATES.get(state, 4)
    pg_nets = {s.pgood for s in tree.sources if s.pgood}
    out: Dict[str, dict] = {}
    for s in tree.sources:
        if not s.enable or s.enable in pg_nets:
            continue
        if s.kind not in ("buck", "boost", "ldo", "load-switch"):
            continue
        r = power_state_rank(s.output)
        if (r if r is not None else 4) > rank:
            continue
        d = out.setdefault(s.enable, {
            "net": s.enable,
            "level": "low" if re.search(r"_L$|_N$", s.enable, re.I) else "high",
            "by": []})
        d["by"].append(s.ref)
    return list(out.values())


# ---------------- rail loads (loads.ts) ----------------

LOAD_W_PER_CAP = 0.02
STATE_ACTIVITY = {"G3H": 0.05, "S5": 0.1, "S4": 0.1, "S3": 0.25, "S0": 1.0,
                  "S0SW": 1.0}


def estimate_rail_loads(board: dict, conn: Conn, tree: PowerTree) -> List[dict]:
    """One load per produced rail with a known voltage (decoupling proxy)."""
    produced = {s.output for s in tree.sources
                if s.kind in ("buck", "boost", "ldo", "load-switch")}
    caps: Dict[int, int] = {}
    for c in board.get("components", []):
        if c.get("kind") != "capacitor" \
                or not (c.get("state") or {}).get("populated", True):
            continue
        idx = conn.pad_item.get(c["ref"])
        if not idx:
            continue
        for i in idx:
            n = conn.net[i]
            if n >= 0:
                caps[n] = caps.get(n, 0) + 1
    out = []
    seen = set()
    for net, name in enumerate(conn.net_names):
        if name in seen or name not in produced:
            continue
        v = tree.rails.get(name, {}).get("v") or rail_voltage(name)
        n = caps.get(net, 0)
        if not v or n == 0:
            continue
        seen.add(name)
        out.append({"rail": name, "v": v, "caps": n, "watts": n * LOAD_W_PER_CAP})
    return out


# ---------------- behavioral converter device ----------------

CURRENT_LIMIT = {"buck": 8.0, "boost": 3.0, "ldo": 1.0, "load-switch": 2.0,
                 "fet-switch": 10.0, "diode-or": 5.0}
DIODE_OR_DROP = 0.3


class BehavioralConverter(Device):
    """Norton behavioral model of a converter (powermodels.ts, native stamp).

    output : I = clamp(G·(Vset − Vout), −lim, +lim) · EN · UVLO
    input  : switcher draws Pout/(η·Vin); linear passes Iout through
    """

    def __init__(self, name, kind, out, inp, vset, g, limit, en=-1,
                 active_low=False, en_vth=1.0, eta=0.9, forced_on=None):
        super().__init__(name)
        self.kind = kind
        self.out = out
        self.inp = inp
        self.vset = vset      # target voltage (None for load-switch: follows input)
        self.g = g
        self.limit = limit
        self.en = en
        self.active_low = active_low
        self.en_vth = en_vth
        self.eta = eta
        self.forced_on = forced_on  # controller decision when EN has no node
        self.limited = False
        self.i_out = 0.0

    def load(self, ctx: Ctx):
        x = ctx.x
        vout = x[self.out] if self.out >= 0 else 0.0
        vin = x[self.inp] if self.inp >= 0 else 0.0
        # enable: a real EN node, else the emulated controller's decision
        if self.en >= 0:
            ven = x[self.en]
            on = (ven < self.en_vth) if self.active_low else (ven > self.en_vth)
        elif self.forced_on is not None:
            on = self.forced_on
        else:
            on = True
        # UVLO: input above target + headroom (switches: 2.5 V)
        if self.vset is not None:
            uvlo_v = 2.5 if self.kind in ("boost", "load-switch") \
                else max(2.5, self.vset * 1.05 + 0.2)
        else:
            uvlo_v = 2.5
        uvlo = vin > uvlo_v
        if not on or not uvlo:
            # disabled: hi-Z output, no input draw
            ctx.A.add(self.out, self.out, ctx.gmin)
            ctx.A.add(self.inp, self.inp, ctx.gmin)
            self.i_out = 0.0
            return
        # set point
        if self.kind == "load-switch":
            vset = vin
        elif self.kind == "ldo":
            vset = min(self.vset, vin - 0.15) if self.vset is not None else vin
        elif self.kind == "buck":
            vset = min(self.vset, vin) if self.vset is not None else vin
        else:
            vset = self.vset if self.vset is not None else vin
        err = vset - vout
        i_unlimited = self.g * err
        # the real B-source expression: switcher min(g·err, lim) with the
        # negative side clamped (a buck sourcing into a short holds its limit;
        # below the set point it can only push current, never pull)
        if self.kind in ("ldo", "load-switch"):
            # series devices source only
            if i_unlimited > self.limit:
                self.i_out = self.limit
                self.limited = True
            elif i_unlimited < 0:
                self.i_out = 0.0
                self.limited = False
            else:
                self.i_out = i_unlimited
                self.limited = False
        else:
            # buck/boost: min(g·err, lim) clamped at −lim
            self.i_out = max(min(i_unlimited, self.limit), -self.limit)
            self.limited = abs(i_unlimited) > self.limit
        if abs(self.i_out - i_unlimited) < 1e-15:
            # linear region: Norton conductance g toward the set point
            ctx.A.add(self.out, self.out, self.g)
            if self.out >= 0:
                ctx.b[self.out] += self.g * vset
        else:
            # current-limited region: constant current source
            ctx.A.add(self.out, self.out, ctx.gmin)
            if self.out >= 0:
                ctx.b[self.out] += self.i_out
        # input draw
        if self.kind in ("ldo", "load-switch"):
            i_in = self.i_out
        else:
            i_in = (self.i_out * max(vout, 0.0)
                    / (self.eta * max(vin, 1.0)))
        if self.inp >= 0:
            ctx.b[self.inp] -= i_in
        self._i_in = i_in

    def report(self, x):
        vout = x[self.out] if self.out >= 0 else 0.0
        return DevReport(i=self.i_out, p=vout * self.i_out, v=vout,
                         extra={"limited": 1.0 if self.limited else 0.0})


def power_tree_devices(tree: PowerTree, node_of, min_confidence="medium",
                        setpoints=None, en_vth=1.0):
    """Build BehavioralConverter specs + a report.

    Returns (specs, report) where each spec is a dict with node NAMES;
    call :func:`instantiate_converters` after the Engine exists to bind
    them to unknown indices (the index table is only known then).
    """
    conf = {"low": 0, "medium": 1, "high": 2}
    min_c = conf[min_confidence]
    setpoints = setpoints or {}
    specs: List[dict] = []
    report = []
    for src in tree.sources:
        if src.kind not in ("buck", "boost", "ldo", "load-switch"):
            report.append({"ref": src.ref, "kind": src.kind,
                           "output": src.output, "modelled": False,
                           "why": f"kind {src.kind} not modelled behaviorally"})
            continue
        if conf[src.confidence] < min_c:
            report.append({"ref": src.ref, "kind": src.kind,
                           "output": src.output, "modelled": False,
                           "why": f"confidence {src.confidence}"})
            continue
        out = node_of(src.output)
        inp = node_of(src.input) if src.input else None
        if out is None or inp is None or out == "0":
            report.append({"ref": src.ref, "kind": src.kind,
                           "output": src.output, "modelled": False,
                           "why": "rail not in netlist"})
            continue
        # target voltage: setpoint > rail name > downstream rail name
        v = setpoints.get(src.output)
        if v is None:
            v = src.v_target
        if v is None and src.kind not in ("load-switch",):
            seen, queue = {src.output}, [src.output]
            while queue and v is None:
                r = queue.pop(0)
                for c in tree.sources:
                    if c.kind == "pass-through" and c.input == r \
                            and c.output not in seen:
                        v = rail_voltage(c.output)
                        seen.add(c.output)
                        queue.append(c.output)
        if v is None and src.kind in ("buck", "boost"):
            report.append({"ref": src.ref, "kind": src.kind,
                           "output": src.output, "modelled": False,
                           "why": "no target voltage (rail name has none)"})
            continue
        en = node_of(src.enable) if src.enable else None
        active_low = bool(src.enable
                          and re.search(r"_L$|_N$", src.enable.upper()))
        specs.append({"ref": src.ref, "kind": src.kind, "out": out,
                      "inp": inp, "v": v, "en": en,
                      "enable_net": src.enable, "active_low": active_low,
                      "en_vth": en_vth})
        report.append({"ref": src.ref, "kind": src.kind, "output": src.output,
                       "input": src.input, "v": v, "modelled": True,
                       "why": src.why})
    return specs, report


def instantiate_converters(engine, specs) -> List[BehavioralConverter]:
    """Bind converter specs to the engine's unknown indices."""
    out = []
    for sp in specs:
        def idx(node_name):
            return engine._node_idx.get(node_name.lower(), -1)
        g = (1 / 0.03 if sp["kind"] == "load-switch"
             else 1 / 0.05 if sp["kind"] == "ldo" else 1 / 0.005)
        dev = BehavioralConverter(
            f"B_{sp['ref']}_{sp['kind']}", sp["kind"],
            idx(sp["out"]), idx(sp["inp"]), sp["v"], g,
            CURRENT_LIMIT[sp["kind"]],
            en=idx(sp["en"]) if sp["en"] else -1,
            active_low=sp["active_low"], en_vth=sp["en_vth"],
            forced_on=sp.get("forced_on"))
        if dev.out < 0 or dev.inp < 0:
            continue
        engine.devices.append(dev)
        engine.device_by_name[dev.name.lower()] = dev
        out.append(dev)
    return out
