"""Campus — the Duolingo-style gamified learning layer (v1.1, Req 2).

Sits on top of the Phase-4 learning subsystem and gives it the missing
game economy: XP points, daily streaks, levels with titles, badges and
ready-made courses with lesson quizzes (four-option multiple choice).

Design notes:
  * XP ledger is append-only (``xp_events``); the per-day ``daily_activity``
    table is an aggregate that is upserted, never hand-edited.
  * Lesson quizzes reuse the ``quiz_sets`` / ``quiz_questions`` /
    ``quiz_attempts`` tables with ``doc_id = NULL`` and
    ``generator = 'edu-lesson'`` — the exact same tables the PDF-study
    quiz generator uses, so scoring/attempt history is shared.
  * Courses are seeded from code (``COURSES``). Every lesson maps to one
    of the 16 skill categories, so solving lessons feeds the same
    evidence-based mastery model the Socratic engine uses.
  * Everything is offline and deterministic; no LLM required.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from . import database

DAILY_GOAL_XP = 50          # Duolingo-style daily goal
XP = {                      # XP economy (tuned like Duolingo's crowns)
    "lesson_question_correct": 5,
    "lesson_complete": 25,
    "lesson_perfect": 10,       # bonus for 100% on top of complete
    "quiz_question_correct": 2,
    "quiz_set_complete": 15,
    "exercise_solved": 10,
    "review_done": 5,
    "repair_solved": 40,
    "faultfinder_solved": 30,
    "case_resolved": 50,
}


# ---------------------------------------------------------------------------
# Levels — level N needs XP(N) = 50*N*(N+1) cumulative (smooth curve).
# ---------------------------------------------------------------------------
_LEVEL_TITLES = [
    (1, "Rookie"), (3, "Apprentice"), (6, "Bench Tech"),
    (10, "Technician"), (15, "Senior Tech"), (20, "Board Whisperer"),
    (30, "Master Technician"), (40, "Grand Master"), (50, "Legend"),
]


def level_of(xp: int) -> int:
    n = 0
    total = 0
    while total + 50 * (n + 1) * (n + 2) // 2 <= xp:
        n += 1
        total = 50 * n * (n + 1) // 2
    # cumulative XP to *reach* level n+1 is 50*(n+1)(n+2)/2
    return n + 1


def level_title(level: int) -> str:
    t = "Rookie"
    for lv, name in _LEVEL_TITLES:
        if level >= lv:
            t = name
    return t


def xp_for_level(level: int) -> int:
    """Total XP needed to BE at ``level`` (its floor)."""
    n = max(0, level - 1)
    return 50 * n * (n + 1) // 2


# ---------------------------------------------------------------------------
# Badges
# ---------------------------------------------------------------------------
BADGES: Dict[str, Dict[str, str]] = {
    "first_steps":   {"name": "First Steps", "desc": "Earn your first XP"},
    "scholar_100":   {"name": "Scholar", "desc": "Earn 100 XP total"},
    "scholar_1000":  {"name": "Bookworm", "desc": "Earn 1000 XP total"},
    "streak_3":      {"name": "Warm Up", "desc": "3-day streak"},
    "streak_7":      {"name": "On Fire", "desc": "7-day streak"},
    "streak_30":     {"name": "Unstoppable", "desc": "30-day streak"},
    "lesson_first":  {"name": "First Lesson", "desc": "Complete a lesson"},
    "lesson_10":     {"name": "Course Walker", "desc": "Complete 10 lessons"},
    "quiz_perfect":  {"name": "Perfect Quiz", "desc": "100% on a quiz set"},
    "repair_first":  {"name": "First Fix", "desc": "Solve a repair-bench job"},
    "case_closed":   {"name": "Case Closed", "desc": "Resolve a repair case"},
    "level_5":       {"name": "Level 5", "desc": "Reach level 5"},
    "level_10":      {"name": "Level 10", "desc": "Reach level 10"},
}


# ---------------------------------------------------------------------------
# Courses — 4 tracks, 16 lessons (one per skill category), each with a
# theory card and a 3-question multiple-choice quiz.
# Question: {"stem", "options": [4], "correct": idx, "explain"}
# ---------------------------------------------------------------------------
_C = Dict[str, Any]

COURSES: Dict[str, _C] = {
    "foundations": {
        "title": "Electronics Foundations",
        "fa": "مبانی الکترونیک",
        "desc": "Units, Ohm/Kirchhoff, networks, dividers, RC/RL — the math every repair leans on.",
        "lessons": [
            {
                "key": "units_math", "title": "SI units & prefixes",
                "fa": "یکاها و پیشوندها", "skill": "electrical_math",
                "theory": [
                    "Current I is amperes (A), voltage V is volts, resistance R is ohms (Ω), power P is watts (W = V·I).",
                    "Prefixes: 1 kΩ = 1 000 Ω · 1 MΩ = 1 000 kΩ · 1 mA = 0.001 A · 1 µF = 0.000 001 F · 1 nF = 0.001 µF.",
                    "So 1000 µF = 1 mF, and 4700 µF is written 4700µ or 4m7.",
                    "Ohm's law V = I·R and power P = V·I = I²·R = V²/R work in base units — convert first, then compute.",
                ],
                "quiz": [
                    {"stem": "1000 µF equals:",
                     "options": ["1 mF", "0.1 mF", "10 mF", "100 nF"],
                     "correct": 0, "explain": "1000 µF = 1 mF (milli = 10⁻³, micro = 10⁻⁶)."},
                    {"stem": "12 V across a 4.7 kΩ resistor draws a current of about:",
                     "options": ["2.55 mA", "25.5 mA", "0.255 mA", "2.55 µA"],
                     "correct": 0, "explain": "I = V/R = 12 / 4700 ≈ 2.55 mA."},
                    {"stem": "An adapter outputs 19 V and the board draws 3.42 A. Delivered power is:",
                     "options": ["≈ 65 W", "≈ 19 W", "≈ 5.6 W", "≈ 22 W"],
                     "correct": 0, "explain": "P = V·I = 19 × 3.42 ≈ 65 W."},
                ],
            },
            {
                "key": "ohm_kirchhoff", "title": "Ohm's law & Kirchhoff's laws",
                "fa": "قانون اهم و کیرشهف", "skill": "ohm_kirchhoff",
                "theory": [
                    "KVL: around any closed loop the signed voltage sums to zero — supply voltage = sum of the drops.",
                    "KCL: into any node, current in = current out.",
                    "On a board this is how you sanity-check a rail: what the source pushes in must equal what every load branch takes.",
                ],
                "quiz": [
                    {"stem": "A 12 V supply feeds two series resistors, 220 Ω and 1 kΩ. The loop current is about:",
                     "options": ["9.8 mA", "54.5 mA", "12 mA", "3.3 mA"],
                     "correct": 0, "explain": "I = 12 / (220 + 1000) = 12 / 1220 ≈ 9.8 mA."},
                    {"stem": "At a node, 3 A arrives; one outgoing branch carries 1 A. The rest of the current leaving is:",
                     "options": ["2 A", "4 A", "1 A", "3 A"],
                     "correct": 0, "explain": "KCL: current in (3 A) = current out (1 A + x) → x = 2 A."},
                    {"stem": "A 19 V rail feeds three series loads; two drop 5 V and 9 V. The third drops:",
                     "options": ["5 V", "14 V", "9 V", "0 V"],
                     "correct": 0, "explain": "KVL: 19 − 5 − 9 = 5 V."},
                ],
            },
            {
                "key": "series_parallel", "title": "Series & parallel networks",
                "fa": "مدارهای سری و موازی", "skill": "series_parallel",
                "theory": [
                    "Series: same current everywhere, resistances add, voltages divide.",
                    "Parallel: same voltage across each branch, currents add, R = 1/(1/R1 + 1/R2 …). Two equal resistors in parallel = half each.",
                    "Two equal resistors R in parallel give R/2; in series they give 2R.",
                ],
                "quiz": [
                    {"stem": "Two 10 Ω resistors in parallel give:",
                     "options": ["5 Ω", "20 Ω", "10 Ω", "2.5 Ω"],
                     "correct": 0, "explain": "Equal parallel resistors: R/n → 10/2 = 5 Ω."},
                    {"stem": "2.2 kΩ in series with 3.3 kΩ is:",
                     "options": ["5.5 kΩ", "1.32 kΩ", "1.1 kΩ", "5.5 Ω"],
                     "correct": 0, "explain": "Series resistances simply add: 2.2 k + 3.3 k = 5.5 k."},
                    {"stem": "In a parallel circuit, each branch has:",
                     "options": ["the same voltage", "the same current",
                                 "the same resistance", "half the source voltage"],
                     "correct": 0, "explain": "Parallel branches share the same two nodes → same voltage."},
                ],
            },
            {
                "key": "voltage_divider", "title": "Voltage dividers",
                "fa": "مقسم ولتاژ", "skill": "voltage_divider",
                "theory": [
                    "Vout = Vin · R2 / (R1 + R2) for R1 on top (to Vin) and R2 on the bottom (to GND).",
                    "Equal resistors halve the voltage; R2 = 2·R1 gives 2/3 of Vin.",
                    "A divider is NOT a regulator: any load connected to Vout appears in parallel with R2 and pulls the voltage down.",
                ],
                "quiz": [
                    {"stem": "Vin = 5 V, R1 = 10 kΩ (top), R2 = 10 kΩ (bottom). Vout is:",
                     "options": ["2.5 V", "5 V", "1.25 V", "3.3 V"],
                     "correct": 0, "explain": "Vout = 5 · 10/(10+10) = 2.5 V."},
                    {"stem": "Vin = 12 V, R1 = 10 kΩ, R2 = 20 kΩ. Vout is:",
                     "options": ["8 V", "4 V", "6 V", "10 V"],
                     "correct": 0, "explain": "Vout = 12 · 20/30 = 8 V."},
                    {"stem": "You attach a heavy load to a divider's output. The output voltage will:",
                     "options": ["drop below the calculated value", "rise above the calculated value",
                                 "stay exactly the same", "become exactly 0 V"],
                     "correct": 0, "explain": "The load parallels R2, lowering the effective bottom resistance → Vout sags."},
                ],
            },
            {
                "key": "rc_rl", "title": "RC / RL time behavior",
                "fa": "رفتار زمانی RC/RL", "skill": "rc_rl",
                "theory": [
                    "Time constant τ = R·C (seconds). One τ ≈ 63 % of the final value; ≈5τ ≈ 99 % → 'settled'.",
                    "Big electrolytics on a rail mean a slow ramp at power-on — and a charged cap long after power-off (discharge before touching!).",
                    "A capacitor in series with the signal path blocks DC and passes changing signals (high-pass); an inductor resists current changes.",
                ],
                "quiz": [
                    {"stem": "R = 10 kΩ, C = 100 µF. The time constant τ is:",
                     "options": ["1 s", "0.1 s", "10 s", "1 ms"],
                     "correct": 0, "explain": "τ = R·C = 10 000 × 0.0001 = 1 s."},
                    {"stem": "A capacitor is considered fully charged (≈99 %) after about:",
                     "options": ["5 τ", "1 τ", "10 τ", "0.5 τ"],
                     "correct": 0, "explain": "After 5 time constants the exponential is within ~1 % of the target."},
                    {"stem": "A capacitor in SERIES between a signal source and a load acts as a:",
                     "options": ["DC block / high-pass", "short at DC",
                                 "low-pass filter", "voltage regulator"],
                     "correct": 0, "explain": "Series C blocks DC (coupling cap) — it is the classic high-pass behavior."},
                ],
            },
        ],
    },
    "components": {
        "title": "Components & ICs",
        "fa": "قطعات و آی‌سی‌ها",
        "desc": "Diodes, BJTs, MOSFETs, op-amps, battery chargers — read them with a DMM like a pro.",
        "lessons": [
            {
                "key": "diodes_bjt", "title": "Diodes & BJTs on the DMM",
                "fa": "دیود و ترانزیستور با مولتی‌متر", "skill": "diodes_bjt",
                "theory": [
                    "Diode mode puts ~3 V / constant current through the part and shows the forward drop: silicon ≈ 0.5–0.7, Schottky ≈ 0.2–0.4, LED 1.5–2.5.",
                    "Good diode: ~0.6 one way, OL (over-limit) the other way. 0.000 both ways = shorted; OL both ways = open.",
                    "A BJT is two diodes back-to-back: B→E and B→C show ~0.6–0.7 forward. NPN turns on when the base sits ~+0.65 V above the emitter.",
                ],
                "quiz": [
                    {"stem": "Diode mode across a healthy silicon diode, red on anode, shows about:",
                     "options": ["0.55–0.70", "0.000", "OL", "3.00"],
                     "correct": 0, "explain": "Forward-biased silicon junction drop ≈ 0.6 V."},
                    {"stem": "Diode mode reads 0.000 in BOTH directions across a part. The part is:",
                     "options": ["shorted", "open", "fine", "reversed"],
                     "correct": 0, "explain": "A dead short reads ~0 V both ways; a good junction reads one way + OL the other."},
                    {"stem": "An NPN BJT conducts collector current when the base is roughly:",
                     "options": ["+0.65 V above the emitter", "−0.65 V below the emitter",
                                 "+5 V above the emitter always", "at the same potential as the collector"],
                     "correct": 0, "explain": "V_BE ≈ 0.65 V forward-biases the base-emitter junction and turns the transistor on."},
                ],
            },
            {
                "key": "mosfet", "title": "MOSFETs & gate drive",
                "fa": "موسفت و درایو گیت", "skill": "mosfet",
                "theory": [
                    "The gate is insulated (no DC gate current); conduction depends on V_GS vs the threshold V_th from the datasheet.",
                    "V_th is specified at a tiny test current — a half-on MOSFET cooks. Power MOSFETs need V_GS well above V_th (often 4–10 V).",
                    "R_ds(on) times I² is the conduction loss; shorted MOSFETs read ~0 Ω drain→source and drag a rail down.",
                    "Every MOSFET has a body diode: in an N-channel it points source→drain (anode at source).",
                ],
                "quiz": [
                    {"stem": "An N-channel MOSFET starts to conduct when:",
                     "options": ["V_GS exceeds V_th", "V_DS exceeds V_th",
                                 "the gate draws current", "V_GS = 0"],
                     "correct": 0, "explain": "Gate-source voltage above threshold forms the channel."},
                    {"stem": "DC current flowing into a MOSFET gate is:",
                     "options": ["≈ 0 (insulated)", "equal to drain current",
                                 "half the drain current", "set by R_ds(on)"],
                     "correct": 0, "explain": "The gate oxide insulates: no steady-state gate current."},
                    {"stem": "The body diode of an N-channel MOSFET conducts:",
                     "options": ["from source to drain", "from drain to source",
                                 "never", "only with gate drive"],
                     "correct": 0, "explain": "Anode at source, cathode at drain — it conducts S→D when drain is pulled below source."},
                ],
            },
            {
                "key": "opamps_comparators", "title": "Op-amps & comparators",
                "fa": "اپ‌امپ و کامپاراتور", "skill": "opamps_comparators",
                "theory": [
                    "With negative feedback the op-amp drives its output until V− ≈ V+ ('virtual short'). That single rule solves most circuits.",
                    "Non-inverting gain = 1 + Rf/Rin. Inverting gain = −Rf/Rin.",
                    "A comparator has NO feedback: output slams to a rail depending on which input is higher; hysteresis (positive feedback) stops chatter.",
                ],
                "quiz": [
                    {"stem": "Non-inverting amp with Rf = 9 kΩ, Rin = 1 kΩ. Gain is:",
                     "options": ["10", "9", "0.1", "1"],
                     "correct": 0, "explain": "G = 1 + Rf/Rin = 1 + 9 = 10."},
                    {"stem": "With negative feedback in linear operation, V− ≈ V+ because the output:",
                     "options": ["drives to make the inputs equal", "is grounded",
                                 "is saturated", "floats to half supply"],
                     "correct": 0, "explain": "Feedback forces the error (V+ − V−) toward zero — the virtual short."},
                    {"stem": "A comparator used without feedback behaves like:",
                     "options": ["a 1-bit A/D: output slams to a rail", "a linear amplifier with gain 10",
                                 "an integrator", "a voltage follower"],
                     "correct": 0, "explain": "No feedback → huge open-loop gain → output saturates at one rail."},
                ],
            },
            {
                "key": "battery_charging", "title": "Battery charging circuits",
                "fa": "مدارهای شارژ باتری", "skill": "battery_charging",
                "theory": [
                    "Li-ion charging is CC then CV: constant current until the cell reaches ~4.2 V, then hold 4.2 V while current tapers.",
                    "Charge ends (termination) when the tapering current falls to roughly C/10 (e.g. 0.1·capacity).",
                    "Laptop charger ICs refuse to start unless prerequisites pass: adapter present (ACOK), battery temperature/NTC sane, cell voltage within window.",
                ],
                "quiz": [
                    {"stem": "During the CV phase of Li-ion charging:",
                     "options": ["voltage is held while current tapers", "current is held while voltage tapers",
                                 "both fall together", "the charger outputs 0 V"],
                     "correct": 0, "explain": "CV = constant VOLTAGE; the current decays as the cell fills."},
                    {"stem": "Charge termination is typically detected when the current falls to about:",
                     "options": ["C/10", "C", "2C", "zero exactly"],
                     "correct": 0, "explain": "≈ one tenth of capacity — the taper tail."},
                    {"stem": "A laptop charger IC usually will not enable charging until:",
                     "options": ["adapter OK + battery temp/NTC OK", "the OS boots",
                                 "the CPU rail is up", "the fan spins"],
                     "correct": 0, "explain": "Safety prerequisites (ACOK, NTC, cell window) gate the charger."},
                ],
            },
        ],
    },
    "power": {
        "title": "Power Systems",
        "fa": "سیستم‌های قدرت",
        "desc": "Buck/boost, PWM controllers and power sequencing — the heart of every mainboard.",
        "lessons": [
            {
                "key": "buck_boost", "title": "Buck & boost converters",
                "fa": "کاهنده و افزاینده", "skill": "buck_boost",
                "theory": [
                    "Buck (step-down): Vout = D · Vin, D = duty cycle. Boost (step-up): Vout = Vin / (1 − D).",
                    "The inductor stores energy; a freewheel diode or synchronous MOSFET keeps current flowing during the off phase.",
                    "Bench clue: output dead while input is fine → check both MOSFETs (diode mode) and the bootstrap/EN pins before blaming the IC.",
                ],
                "quiz": [
                    {"stem": "Buck converter: Vin = 19 V, duty D = 0.25. Vout ≈:",
                     "options": ["4.75 V", "19 V", "9.5 V", "25.3 V"],
                     "correct": 0, "explain": "Vout = D·Vin = 0.25 × 19 = 4.75 V."},
                    {"stem": "Boost converter: Vin = 3.7 V, D = 0.5. Vout ≈:",
                     "options": ["7.4 V", "1.85 V", "3.7 V", "14.8 V"],
                     "correct": 0, "explain": "Vout = Vin/(1−D) = 3.7/0.5 = 7.4 V."},
                    {"stem": "In a buck converter, the component that keeps current flowing during the off-time is the:",
                     "options": ["freewheel diode / low-side MOSFET", "output capacitor",
                                 "feedback divider", "input fuse"],
                     "correct": 0, "explain": "The freewheel path carries inductor current when the high-side switch turns off."},
                ],
            },
            {
                "key": "pwm_controllers", "title": "PWM controller pins & behavior",
                "fa": "کنترلرهای PWM", "skill": "pwm_controllers",
                "theory": [
                    "The feedback (FB) pin compares a divided Vout with an internal reference: FB low → duty up, FB high → duty down.",
                    "Soft-start ramps the duty so inrush doesn't trip the current limit; EN/UVLO gates the whole chip.",
                    "If a rail never starts: FB at 0 V with EN high means the converter is trying — look for a short; EN at 0 V means it is told to stay off — look upstream.",
                ],
                "quiz": [
                    {"stem": "The FB pin sits below the internal reference. The controller will:",
                     "options": ["increase duty to raise Vout", "decrease duty",
                                 "shut down", "do nothing"],
                     "correct": 0, "explain": "FB below reference = output low → controller pushes duty up."},
                    {"stem": "Soft-start exists mainly to limit:",
                     "options": ["inrush current at enable", "output ripple",
                                 "EMI at 1 MHz", "feedback offset"],
                     "correct": 0, "explain": "Ramping the duty avoids a giant charging surge into the output caps."},
                    {"stem": "A rail stays dead. EN pin reads 0 V. You should first check:",
                     "options": ["what is supposed to drive EN (upstream)", "the output capacitor",
                                 "the inductor value", "the FB divider"],
                     "correct": 0, "explain": "EN low = the chip is told to stay off; find the missing enable."},
                ],
            },
            {
                "key": "power_sequencing", "title": "Power sequencing & PGOOD",
                "fa": "ترتیب روشن‌شدن ریل‌ها", "skill": "power_sequencing",
                "theory": [
                    "Rails come up in a chain: always-on (ALW) first, then S5, S3, S0 rails — each gated by an enable that the previous rail's PGOOD releases.",
                    "ALW rails (+3VALW/+5VALW) live as soon as adapter or battery is present; CPU core (Vcore) is last, load-dependent.",
                    "When a rail is missing: walk the chain backwards — is the enable asserted? is the previous PGOOD stuck low? A stuck PGOOD freezes everything after it.",
                ],
                "quiz": [
                    {"stem": "Which rail family is expected live immediately after plugging the adapter?",
                     "options": ["+3VALW / +5VALW always-on", "CPU Vcore", "+1.8V S0 rail",
                                 "VTT memory termination"],
                     "correct": 0, "explain": "ALW = always: standby rails come up first to feed the EC."},
                    {"stem": "PGOOD of one converter is used to:",
                     "options": ["enable the next rail in the sequence", "limit output ripple",
                                 "set the duty cycle", "discharge the output caps"],
                     "correct": 0, "explain": "PGOOD is the handshake that releases the next enable."},
                    {"stem": "Vcore is best described as:",
                     "options": ["the last, load-dependent CPU rail", "an always-on standby rail",
                                 "the adapter input rail", "a battery charger node"],
                     "correct": 0, "explain": "CPU core voltage comes up last, set by the SVID/loadline request."},
                ],
            },
        ],
    },
    "repair": {
        "title": "Repair Skills",
        "fa": "مهارت تعمیر",
        "desc": "Measurement interpretation, topology, fault isolation, datasheets — think like a technician.",
        "lessons": [
            {
                "key": "measurement_interp", "title": "Measurement interpretation",
                "fa": "تفسیر اندازه‌گیری", "skill": "measurement_interp",
                "theory": [
                    "Voltage mode: measured LIVE, relative to a stated ground reference (black probe on GND).",
                    "Resistance & diode mode: measured POWER-OFF with caps discharged — live ohms meters both lie and die.",
                    "Read the pair together: a rail at 0 V that shows ~4 Ω to ground is shorted; 0 V with ~50 kΩ to ground is just not enabled.",
                ],
                "quiz": [
                    {"stem": "You need a resistance reading on a rail. Correct practice:",
                     "options": ["power off, caps discharged", "leave the board running",
                                 "measure in voltage mode", "press the probes hard on live pins"],
                     "correct": 0, "explain": "Ohms mode injects its own current — the circuit must be dead and discharged."},
                    {"stem": "A rail reads 0 V and ~4 Ω to ground (power off). Most likely:",
                     "options": ["a dead short on that rail", "the rail is fine, just disabled",
                                 "the meter battery is low", "normal for standby rails"],
                     "correct": 0, "explain": "Near-zero ohms to ground = shorted rail; 0 V with high ohms = not enabled."},
                    {"stem": "For DC voltage readings on a mainboard, the black probe goes to:",
                     "options": ["a stated ground reference point", "the positive rail",
                                 "any component pin", "the adapter tip"],
                     "correct": 0, "explain": "Every reading is relative to the reference you choose — state it and keep it fixed."},
                ],
            },
            {
                "key": "schematic_topology", "title": "Schematic & board topology",
                "fa": "توپولوژی مدار و شماتیک", "skill": "schematic_topology",
                "theory": [
                    "A rail is one copper net feeding many parts: its name (+3VALW…) tells its role; ALW = always-on, S0/S5 = state-gated.",
                    "To find why a rail is dead, walk UPSTREAM: rail → its converter → enable pin → who drives that enable → previous PGOOD.",
                    "Two parts sharing a net are electrically the same node — a short anywhere on the net shows everywhere on it.",
                ],
                "quiz": [
                    {"stem": "The '+3VALW' name tells you the rail is:",
                     "options": ["3.3 V always-on (standby)", "3.3 V only in S0",
                                 "a 3.3 V battery charger output", "analog 3.3 V audio supply"],
                     "correct": 0, "explain": "ALW = always present, feeds the EC/standby logic."},
                    {"stem": "A rail is dead but its input node has voltage. The next thing to trace is:",
                     "options": ["its converter's enable path", "the battery LED",
                                 "the BIOS chip", "the audio codec"],
                     "correct": 0, "explain": "Input OK + output dead = the converter between them (enable/switcher) is the suspect."},
                    {"stem": "Parts X and Y are on the same net. This means:",
                     "options": ["they are electrically one node", "they share the same package",
                                 "they must both be ICs", "they are on opposite board sides only"],
                     "correct": 0, "explain": "A net is a copper island: same node, same voltage, shorts propagate."},
                ],
            },
            {
                "key": "fault_isolation", "title": "Fault isolation discipline",
                "fa": "نظم ایزوله‌کردن خرابی", "skill": "fault_isolation",
                "theory": [
                    "Rank hypotheses with a DECISIVE test — one measurement that splits the candidates into 'yes' and 'no' groups.",
                    "Shorted rail with 20 parts on it: measure resistance to ground, then split the rail (lift/isolate sections or follow the current with freeze spray/thermal) — the short is in the half that stays low.",
                    "Never replace on suspicion; confirm, replace, then re-verify the whole rail (V, R, diode, current draw).",
                ],
                "quiz": [
                    {"stem": "A rail is shorted and 20 parts sit on it. The smartest next step is:",
                     "options": ["measure R-to-GND, then split the rail into halves", "replace the biggest IC",
                                 "re-flash the BIOS", "replace every capacitor"],
                     "correct": 0, "explain": "Halving the network with isolation finds the short in log2(steps) tries."},
                    {"stem": "A 'decisive test' is one that:",
                     "options": ["separates competing hypotheses", "takes the least time",
                                 "uses the fewest probes", "always needs a scope"],
                     "correct": 0, "explain": "Information is the goal: the result must eliminate at least one hypothesis."},
                    {"stem": "After replacing the suspected part you should:",
                     "options": ["re-verify the rail: V, R-to-GND, diode, current", "close the case immediately",
                                 "only check that it powers on", "recycle the old part first"],
                     "correct": 0, "explain": "Verify the full signature before declaring victory — shorts love company."},
                ],
            },
            {
                "key": "datasheet_interp", "title": "Datasheet interpretation",
                "fa": "خواندن دیتاشیت", "skill": "datasheet_interp",
                "theory": [
                    "Order of the tables matters: 'Absolute Maximum Ratings' are stress limits (never operating points), 'Recommended Operating Conditions' is where the part lives.",
                    "Typ vs Min/Max: 'typ' is the average unit, not a promise; design/judge against min/max.",
                    "Every parameter carries conditions: R_ds(on) at V_GS=10 V says nothing about V_GS=2.5 V. Read the fine print row.",
                ],
                "quiz": [
                    {"stem": "'Absolute Maximum Ratings' are:",
                     "options": ["stress limits — not operating points", "the normal operating range",
                                 "guaranteed typical values", "the test conditions"],
                     "correct": 0, "explain": "Exceeding them may destroy the part; staying near them is already abuse."},
                    {"stem": "V_GS(th) = 2 V in the datasheet means the MOSFET fully conducts at 2 V:",
                     "options": ["false — V_th is at a tiny test current", "true, by definition",
                                 "true only for P-channel", "true at 25 °C junction"],
                     "correct": 0, "explain": "Threshold is where conduction JUST begins (µA-level); real switching needs far more V_GS."},
                    {"stem": "R_ds(on) = 10 mΩ 'at V_GS = 10 V' — at V_GS = 4.5 V you should expect:",
                     "options": ["a higher R_ds(on)", "the same 10 mΩ",
                                 "a lower R_ds(on)", "no conduction at all"],
                     "correct": 0, "explain": "Lower gate drive → weaker channel → higher on-resistance; always match the conditions."},
                ],
            },
        ],
    },
    # ---- Electronics Math Path (v1.1.2) -----------------------------------
    # A STRICTLY ORDERED, step-by-step curriculum for the physics math of
    # electronics: take `edu place` first (recommended), then climb the
    # stages in order — each stage unlocks when the previous one is
    # completed. This is the standalone math track the review found
    # missing ("a dedicated step-by-step path from placement to advanced
    # topics"); the general courses above stay free-order.
    "math-path": {
        "title": "Electronics Math Path",
        "fa": "مسیر ریاضی الکترونیک",
        "desc": "A step-by-step math track: engineering notation → Ohm → "
                "power → Kirchhoff/networks → Thevenin → reactance → "
                "time & frequency domain → AC power. Start with: edu place.",
        "ordered": True,
        "lessons": [
            {
                "key": "math_units", "title": "Stage 1 · Engineering notation",
                "fa": "مرحله ۱ · نماد مهندسی و یکاها", "skill": "electrical_math",
                "theory": [
                    "Every prefix is a power of ten: k = 10³, M = 10⁶, m = 10⁻³, µ = 10⁻⁶, n = 10⁻⁹, p = 10⁻¹².",
                    "Convert to BASE units BEFORE computing: R = 4.7 kΩ → 4700 Ω; C = 100 nF → 0.1 µF → 1e-7 F.",
                    "Check magnitudes the same way: 9 V / 4.7 kΩ ≈ 2 mA (volts over kilo-ohms ≈ milliamps) — never 1.9 A.",
                    "A wrong prefix is the #1 arithmetic fault on the bench: a '0.1' that should have been '0.1 µ' changes the answer by 10⁶.",
                ],
                "quiz": [
                    {"stem": "47 kΩ equals:",
                     "options": ["470 Ω", "4,700 Ω", "47,000 Ω", "470,000 Ω"],
                     "correct": 2, "explain": "k = 10³ → 47 × 1000 = 47,000 Ω."},
                    {"stem": "0.1 µF expressed in nanofarads is:",
                     "options": ["0.1 nF", "1 nF", "10 nF", "100 nF"],
                     "correct": 3, "explain": "1 µF = 1000 nF, so 0.1 µF = 100 nF."},
                    {"stem": "I = V/R with V = 9 V and R = 4.7 kΩ is about:",
                     "options": ["1.9 A", "1.9 mA", "19 mA", "0.19 A"],
                     "correct": 1, "explain": "9 / 4700 ≈ 1.9×10⁻³ A = 1.9 mA."},
                ],
            },
            {
                "key": "math_ohm", "title": "Stage 2 · Ohm's law, all three forms",
                "fa": "مرحله ۲ · قانون اهم", "skill": "electrical_math",
                "theory": [
                    "V = I·R, I = V/R, R = V/I — one triangle, three answers.",
                    "Rail health check: a 3.3 V rail whose complete path is 220 mΩ would source 15 A if shorted — that is WHY a shorted rail drags the supply down.",
                    "Current-sense resistors are Ohm's law used backwards: V_sense = I·R_sense, so 50 mV across 2 Ω = 25 mA flowing.",
                    "Series resistance limits current by design: to keep a 5 V rail under 100 mA, the path must present at least 50 Ω.",
                ],
                "quiz": [
                    {"stem": "A 3.3 V rail with 220 mΩ total path resistance would source (if shorted):",
                     "options": ["15 A", "1.5 A", "150 mA", "0.67 A"],
                     "correct": 0, "explain": "I = V/R = 3.3 / 0.22 = 15 A."},
                    {"stem": "The drop across a 2 Ω current-sense resistor is 50 mV. The current is:",
                     "options": ["25 mA", "100 mA", "4 mA", "2.5 A"],
                     "correct": 0, "explain": "I = 0.05 / 2 = 0.025 A = 25 mA."},
                    {"stem": "A 5 V rail must not exceed 100 mA. The minimum total series resistance is:",
                     "options": ["5 Ω", "20 Ω", "50 Ω", "500 Ω"],
                     "correct": 2, "explain": "R = V/I = 5 / 0.1 = 50 Ω."},
                ],
            },
            {
                "key": "math_power", "title": "Stage 3 · Power & efficiency",
                "fa": "مرحله ۳ · توان و بازده", "skill": "electrical_math",
                "theory": [
                    "P = V·I = I²·R = V²/R — three forms so you can use whichever pair you measured.",
                    "Adapter math: 19 V × 3.42 A ≈ 65 W is the ceiling the board may draw; a board that wants more will brown out.",
                    "Heat is I²R: the SAME current through 10× the resistance makes 10× the heat — why bad joints cook their neighbours.",
                    "Efficiency η = P_out / P_in: a 5 V/1 A converter drawing 12 V × 0.6 A = 7.2 W in is 5/7.2 ≈ 69% efficient; the missing 2.2 W is heat.",
                ],
                "quiz": [
                    {"stem": "A 19 V adapter rated 3.42 A can deliver about:",
                     "options": ["65 W", "22 W", "5.6 W", "16 W"],
                     "correct": 0, "explain": "P = 19 × 3.42 ≈ 65 W."},
                    {"stem": "5 V across a 10 Ω resistor dissipates:",
                     "options": ["2.5 W", "0.5 W", "25 W", "50 W"],
                     "correct": 0, "explain": "P = V²/R = 25/10 = 2.5 W."},
                    {"stem": "A converter outputs 5 V at 1 A and draws 12 V at 0.6 A. Efficiency is about:",
                     "options": ["69%", "83%", "120%", "45%"],
                     "correct": 0, "explain": "η = 5 W / 7.2 W ≈ 0.69 → 69%."},
                ],
            },
            {
                "key": "math_networks", "title": "Stage 4 · Kirchhoff & network reduction",
                "fa": "مرحله ۴ · کیرشهف و کاهش شبکه", "skill": "electrical_math",
                "theory": [
                    "KVL: voltages around a loop sum to zero. KCL: currents at a node sum to zero.",
                    "Reduce before you compute: series adds (R + R), parallel divides (two equal R → R/2).",
                    "A loaded divider is a NETWORK problem: the load parallels the bottom resistor, so 12 V · (1 kΩ ∥ 1 kΩ)/(2 kΩ + 0.5 kΩ) = 2.4 V, not 4 V.",
                    "Kirchhoff on a board: what the source pushes in equals what every branch takes — the basis of 'current accounting' on rails.",
                ],
                "quiz": [
                    {"stem": "12 V feeds R1 = 100 Ω in series with (R2 = 200 Ω ∥ R3 = 200 Ω). Total resistance is:",
                     "options": ["500 Ω", "300 Ω", "200 Ω", "150 Ω"],
                     "correct": 2, "explain": "200 ∥ 200 = 100 Ω; +100 Ω in series = 200 Ω."},
                    {"stem": "At a node 2 A arrives; two branches take 0.7 A and 0.9 A. The third branch takes:",
                     "options": ["0.4 A", "1.6 A", "3.6 A", "0 A"],
                     "correct": 0, "explain": "KCL: 2 − 0.7 − 0.9 = 0.4 A."},
                    {"stem": "12 V divider with R1 = 2 kΩ (top), R2 = 1 kΩ (bottom), and a 1 kΩ load at Vout. Vout is:",
                     "options": ["4 V", "2.4 V", "6 V", "3 V"],
                     "correct": 1, "explain": "R2 ∥ load = 500 Ω → Vout = 12 × 500/2500 = 2.4 V."},
                ],
            },
            {
                "key": "math_thevenin", "title": "Stage 5 · Thevenin & Norton equivalents",
                "fa": "مرحله ۵ · معادل تونن و نورتون", "skill": "electrical_math",
                "theory": [
                    "Any linear two-terminal network = one source + one resistor: V_th (open-circuit voltage) in series with R_th.",
                    "V_th: the unloaded output voltage — a 9 V divider of two 10 kΩ has V_th = 4.5 V.",
                    "R_th: resistance seen from the terminals with sources killed — the same divider gives 10 kΩ ∥ 10 kΩ = 5 kΩ.",
                    "Max power transfer at R_load = R_th — and why a regulator's output impedance should be LOW, not matched: you want the LOAD to get the volts, not the source.",
                ],
                "quiz": [
                    {"stem": "A 9 V source with R1 = R2 = 10 kΩ as a divider. V_th at the midpoint is:",
                     "options": ["4.5 V", "9 V", "2.25 V", "5 V"],
                     "correct": 0, "explain": "Equal divider → half the input: 9/2 = 4.5 V."},
                    {"stem": "The same divider's R_th (sources killed) is:",
                     "options": ["20 kΩ", "10 kΩ", "5 kΩ", "0 Ω"],
                     "correct": 2, "explain": "10 k ∥ 10 k = 5 kΩ."},
                    {"stem": "Maximum power is transferred to the load when:",
                     "options": ["R_load ≫ R_th", "R_load = R_th", "R_load ≪ R_th", "never"],
                     "correct": 1, "explain": "The classic max-power-transfer theorem: R_load = R_th (= R_source)."},
                ],
            },
            {
                "key": "math_reactance", "title": "Stage 6 · Reactance & impedance",
                "fa": "مرحله ۶ · راکتانس و امپدانس", "skill": "electrical_math",
                "theory": [
                    "Capacitor: X_C = 1/(2πfC) — impedance FALLS with frequency (100 nF at 1 kHz ≈ 1.6 kΩ).",
                    "Inductor: X_L = 2πfL — impedance RISES with frequency (10 µH at 1 MHz ≈ 63 Ω).",
                    "Impedance Z combines R and X with magnitude √(R² + X²) — a 100 Ω resistor in series with 100 Ω of reactance gives |Z| ≈ 141 Ω, not 200 Ω.",
                    "Phase: current leads voltage through a capacitor, lags through an inductor — the first step to reading scope waveforms.",
                ],
                "quiz": [
                    {"stem": "X_C of a 100 nF capacitor at 1 kHz is about:",
                     "options": ["1.6 kΩ", "16 Ω", "16 kΩ", "160 Ω"],
                     "correct": 0, "explain": "X_C = 1/(2π × 1000 × 1e-7) ≈ 1592 Ω ≈ 1.6 kΩ."},
                    {"stem": "X_L of a 10 µH inductor at 1 MHz is about:",
                     "options": ["63 Ω", "6.3 Ω", "628 Ω", "0.63 Ω"],
                     "correct": 0, "explain": "X_L = 2π × 1e6 × 1e-5 ≈ 62.8 Ω."},
                    {"stem": "As frequency rises, a capacitor's impedance:",
                     "options": ["rises", "falls", "stays constant", "turns purely resistive"],
                     "correct": 1, "explain": "X_C ∝ 1/f: ten times the frequency, one-tenth the impedance."},
                ],
            },
            {
                "key": "math_timefreq", "title": "Stage 7 · Time & frequency domain",
                "fa": "مرحله ۷ · حوزه زمان و فرکانس", "skill": "rc_rl",
                "theory": [
                    "Transient: τ = R·C — 1 kΩ with 10 µF gives τ = 10 ms; ~63% at 1τ, ~99% settled at 5τ.",
                    "The same RC viewed in frequency: f₋₃dB = 1/(2πRC) = 1/(2π × 10 ms) ≈ 16 Hz — one circuit, two views.",
                    "Decibels compare gains: dB = 20·log₁₀(V_out/V_in); 0.1 → −20 dB, 0.707 → −3 dB, 10× → +20 dB.",
                    "A single RC rolls off at −20 dB/decade; each reactive element adds another pole — the slope of a Bode plot COUNTS poles.",
                ],
                "quiz": [
                    {"stem": "τ for 1 kΩ in series with 10 µF is:",
                     "options": ["10 ms", "1 ms", "100 ms", "10 µs"],
                     "correct": 0, "explain": "τ = 1000 × 1e-5 = 0.01 s = 10 ms."},
                    {"stem": "The −3 dB cutoff of that same RC (1 kΩ, 10 µF) is about:",
                     "options": ["16 Hz", "1.6 Hz", "160 Hz", "50 Hz"],
                     "correct": 0, "explain": "f = 1/(2πRC) = 1/(2π × 0.01) ≈ 15.9 Hz."},
                    {"stem": "A gain of 0.1 (V_out/V_in) in dB is:",
                     "options": ["−20 dB", "−10 dB", "−40 dB", "+20 dB"],
                     "correct": 0, "explain": "20·log₁₀(0.1) = −20 dB."},
                ],
            },
            {
                "key": "math_acpower", "title": "Stage 8 · AC power, RMS & power factor",
                "fa": "مرحله ۸ · توان AC، RMS و ضریب توان", "skill": "electrical_math",
                "theory": [
                    "RMS is the heating-equivalent value: a sine's V_rms = V_peak/√2 → a 3.3 V peak sine is 2.33 V RMS.",
                    "Square waves: average = duty × V_peak (0–10 V at 50% averages 5 V), RMS = √duty × V_peak = 7.07 V — DMM-DC and true-RMS meters legitimately DISAGREE.",
                    "True power P = V_rms · I_rms · cos φ; in a purely reactive (ideal L or C) circuit φ = 90° and true power = 0 W even with full current flowing.",
                    "Why a scope + DMM pair beats either alone: the scope gives shape/phase, the DMM gives calibrated RMS — 'watts' from V·I alone is wrong whenever the current is not in phase.",
                ],
                "quiz": [
                    {"stem": "A 3.3 V peak sine (no DC offset) has an RMS value of about:",
                     "options": ["2.33 V", "3.3 V", "1.65 V", "6.6 V"],
                     "correct": 0, "explain": "V_rms = V_peak/√2 = 3.3/1.414 ≈ 2.33 V."},
                    {"stem": "True power in an IDEAL purely capacitive AC circuit is:",
                     "options": ["0 W", "V × I", "V × I × √2", "infinite"],
                     "correct": 0, "explain": "Current leads by 90° → cos φ = 0 → P = 0; the energy sloshes back and forth."},
                    {"stem": "The RMS value of a 0–10 V square wave with 50 % duty is:",
                     "options": ["7.07 V", "5 V", "10 V", "3.54 V"],
                     "correct": 0, "explain": "RMS = √0.5 × 10 ≈ 7.07 V (the average is 5 V — not the same thing)."},
                ],
            },
        ],
    },
}


COURSES["diagnostic-lab"] = {
    "title": "Advanced diagnostic lab",
    "fa": "آزمایشگاه عیب‌یابی پیشرفته",
    "desc": "Quantify meter loading and uncertainty; recognize scope aliasing.",
    "lessons": [
        {"key": "lab_uncertainty", "title": "Measurement uncertainty and loading",
         "fa": "عدم قطعیت و بارگذاری ابزار", "level": "advanced",
         "skill": "electrical_math",
         "theory": [
             "A meter is part of the circuit. A 10 MΩ probe on a 1 MΩ source measures 10/11 of the open-circuit voltage.",
             "For independent error sources, combine standard uncertainties as √(u₁² + u₂²); for guaranteed bounds, sum their absolute maxima.",
             "Repair exercise: record the test point, meter range, probe orientation and power state before comparing two readings.",
         ],
         "quiz": [
             {"stem": "A 5 V Thévenin source with 1 MΩ series resistance is measured with a 10 MΩ meter. What does it show?",
              "options": ["4.55 V", "5.50 V", "0.45 V", "5.00 V"], "correct": 0,
              "explain": "Use the loaded divider: 5 × 10/(10 + 1) ≈ 4.55 V."},
             {"stem": "Independent standard uncertainties are 3 mV and 4 mV. What is their combined standard uncertainty?",
              "options": ["7 mV", "1 mV", "5 mV", "12 mV"], "correct": 2,
              "explain": "Root-sum-square: √(3² + 4²) = 5 mV, assuming independence."},
         ]},
        {"key": "lab_sampling", "title": "Scope sampling and aliasing",
         "fa": "نمونه‌برداری اسیلوسکوپ و علیاسینگ", "level": "advanced", "skill": "rc_rl",
         "theory": [
             "A sine above half the sampling rate can appear as a false lower frequency. Changing the timebase can expose aliasing.",
             "A pulse needs substantially more bandwidth and samples than its repetition frequency suggests; edges contain high-frequency components.",
             "Compare traces only at the same test point and with matching coupling, attenuation and load.",
         ],
         "quiz": [
             {"stem": "A 900 Hz sine is sampled at 1,000 samples/s. Which false frequency may appear?",
              "options": ["450 Hz", "100 Hz", "1,900 Hz", "500 Hz"], "correct": 1,
              "explain": "It folds to |1,000 − 900| = 100 Hz in the first Nyquist band."},
             {"stem": "The apparent frequency of a steady signal jumps when the scope sample rate changes. First suspect:",
              "options": ["DC offset", "Probe polarity", "Aliasing", "Short to ground"], "correct": 2,
              "explain": "A stable physical frequency does not follow the scope sample rate; increase sampling and verify the capture."},
         ]},
    ],
}


def _lesson_index() -> Dict[str, Tuple[str, dict]]:
    """lesson_key -> (course_key, lesson)."""
    out: Dict[str, Tuple[str, dict]] = {}
    for ck, c in COURSES.items():
        for l in c["lessons"]:
            out[l["key"]] = (ck, l)
    return out


# Difficulty tags per lesson key (v1.1.3): the catalog shows each lesson's
# level so a learner can see beginner → advanced coverage in every domain.
_LESSON_LEVELS = {
    # foundations: beginner → intermediate
    "units_math": "beginner", "ohm_kirchhoff": "beginner",
    "voltage_divider": "beginner", "rc_rl": "intermediate",
    "power_basics": "intermediate",
    # components
    "diodes_bjt": "beginner", "mosfet": "intermediate",
    "opamps_comparators": "advanced", "battery_charging": "advanced",
    # power
    "buck_boost": "intermediate", "pwm_controllers": "advanced",
    "power_sequencing": "advanced",
    # repair
    "measurement_interp": "beginner", "schematic_topology": "intermediate",
    "fault_isolation": "intermediate", "datasheet_interp": "advanced",
    # math path: stages 1–3 beginner, 4–5 intermediate, 6–8 advanced
    "math_units": "beginner", "math_ohm": "beginner",
    "math_power": "beginner", "math_networks": "intermediate",
    "math_thevenin": "intermediate", "math_reactance": "advanced",
    "math_timefreq": "advanced", "math_acpower": "advanced",
}
_DEFAULT_LEVELS = ("beginner", "beginner", "intermediate",
                   "intermediate", "advanced", "advanced", "advanced",
                   "advanced")


def _apply_levels() -> None:
    """Stamp every lesson with a difficulty level: explicit map first,
    positional default second (each course runs beginner → advanced)."""
    for course in COURSES.values():
        for i, l in enumerate(course["lessons"]):
            l.setdefault("level", _LESSON_LEVELS.get(
                l["key"], _DEFAULT_LEVELS[i % len(_DEFAULT_LEVELS)]))


_apply_levels()


LESSONS = _lesson_index()


# ---------------------------------------------------------------------------
# Profile + XP + streaks + badges
# ---------------------------------------------------------------------------
def _profile_id() -> int:
    from .learning_system import db as LDB
    return int(LDB.get_or_create_profile()["id"])


def total_xp(profile_id: Optional[int] = None) -> int:
    pid = profile_id or _profile_id()
    r = database.query_one(
        "SELECT COALESCE(SUM(amount),0) AS n FROM xp_events WHERE profile_id=?",
        (pid,))
    return int(r["n"]) if r else 0


def today() -> str:
    return database.now_iso()[:10]


def streak_summary(profile_id: Optional[int] = None) -> str:
    """One-line Duolingo-style status: 'Level 4 · Bench Tech · 620 XP · 🔥 5-day streak'."""
    pid = profile_id or _profile_id()
    xp = total_xp(pid)
    lv = level_of(xp)
    cur, best = streaks(pid)
    goal_done = _xp_today(pid)
    return (f"Level {lv} · {level_title(lv)} · {xp} XP · "
            f"🔥 {cur}-day streak (best {best}) · today {goal_done}/{DAILY_GOAL_XP} XP")


def _xp_today(profile_id: int) -> int:
    r = database.query_one(
        "SELECT xp FROM daily_activity WHERE day=? AND profile_id=?",
        (today(), profile_id))
    return int(r["xp"]) if r else 0


def streaks(profile_id: Optional[int] = None) -> Tuple[int, int]:
    """(current streak, best streak) of consecutive active days."""
    pid = profile_id or _profile_id()
    days = sorted(r["day"] for r in database.query_all(
        "SELECT DISTINCT day FROM daily_activity WHERE profile_id=? AND xp>0",
        (pid,)))
    if not days:
        return 0, 0

    def _to_int(d: str) -> int:
        try:
            y, m, dd = d.split("-")
            return int(y) * 10000 + int(m) * 100 + int(dd)
        except Exception:
            return 0

    nums = [_to_int(d) for d in days]
    best = cur = 1
    for i in range(1, len(nums)):
        prev, d = nums[i - 1], nums[i]
        # next calendar day (with month/year rollovers handled loosely by
        # difference <= 2 covers month ends: 20260131 -> 20260201 diff is 70;
        # so compare via datetime instead)
        from datetime import date
        try:
            y, m, dd = days[i].split("-")
            y2, m2, d2 = days[i - 1].split("-")
            delta = (date(int(y), int(m), int(dd)) -
                     date(int(y2), int(m2), int(d2))).days
        except Exception:
            delta = d - prev
        if delta == 1:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    best = max(best, cur)
    # current streak counts only if active today or yesterday
    from datetime import date as _d
    try:
        y, m, dd = days[-1].split("-")
        last = _d(int(y), int(m), int(dd))
        if (_d.today() - last).days > 1:
            cur = 0
    except Exception:
        pass
    return cur, best


def _grant_badge(pid: int, key: str, earned: List[str]) -> None:
    row = database.query_one(
        "SELECT 1 FROM badges WHERE profile_id=? AND badge_key=?", (pid, key))
    if row:
        return
    database.execute(
        "INSERT INTO badges(profile_id, badge_key, earned_at) VALUES(?,?,?)",
        (pid, key, database.now_iso()))
    earned.append(key)


def _check_badges(pid: int, earned: List[str]) -> None:
    xp = total_xp(pid)
    lv = level_of(xp)
    cur, _best = streaks(pid)
    if xp >= 1:
        _grant_badge(pid, "first_steps", earned)
    if xp >= 100:
        _grant_badge(pid, "scholar_100", earned)
    if xp >= 1000:
        _grant_badge(pid, "scholar_1000", earned)
    if cur >= 3:
        _grant_badge(pid, "streak_3", earned)
    if cur >= 7:
        _grant_badge(pid, "streak_7", earned)
    if cur >= 30:
        _grant_badge(pid, "streak_30", earned)
    if lv >= 5:
        _grant_badge(pid, "level_5", earned)
    if lv >= 10:
        _grant_badge(pid, "level_10", earned)
    n_done = database.query_one(
        "SELECT COUNT(*) AS n FROM course_progress WHERE profile_id=? AND "
        "status='completed'", (pid,))
    nd = int(n_done["n"]) if n_done else 0
    if nd >= 1:
        _grant_badge(pid, "lesson_first", earned)
    if nd >= 10:
        _grant_badge(pid, "lesson_10", earned)


def award(amount: int, reason: str, ref_kind: str = "",
          ref_id: Optional[int] = None,
          profile_id: Optional[int] = None) -> Dict[str, Any]:
    """Grant XP; returns {'xp','level','level_up','badges':[names]}."""
    pid = profile_id or _profile_id()
    if amount:
        database.execute(
            "INSERT INTO xp_events(profile_id, amount, reason, ref_kind, ref_id, "
            "created_at) VALUES(?,?,?,?,?,?)",
            (pid, int(amount), reason, ref_kind or None,
             ref_id if ref_id is not None else None, database.now_iso()))
    database.execute(
        "INSERT INTO daily_activity(day, profile_id, xp, events) VALUES(?,?,?,1) "
        "ON CONFLICT(day, profile_id) DO UPDATE SET xp = xp + excluded.xp, "
        "events = events + 1",
        (today(), pid, int(amount)))
    before = level_of(total_xp(pid) - int(amount)) if amount else level_of(total_xp(pid))
    after = level_of(total_xp(pid))
    new_badges: List[str] = []
    _check_badges(pid, new_badges)
    return {"xp": total_xp(pid), "level": after,
            "level_up": after > before, "badges": new_badges}


def badge_list(profile_id: Optional[int] = None) -> List[Dict[str, Any]]:
    pid = profile_id or _profile_id()
    rows = database.query_all(
        "SELECT badge_key, earned_at FROM badges WHERE profile_id=? "
        "ORDER BY earned_at", (pid,))
    return [{"key": r["badge_key"], **BADGES.get(r["badge_key"], {}),
             "earned_at": r["earned_at"]} for r in rows]


# ---------------------------------------------------------------------------
# Course progress + lesson quiz flow (shared quiz tables, doc_id = NULL)
# ---------------------------------------------------------------------------

def course_progress(profile_id: Optional[int] = None) -> Dict[str, Any]:
    pid = profile_id or _profile_id()
    rows = database.query_all(
        "SELECT lesson_key, status, score FROM course_progress WHERE profile_id=?",
        (pid,))
    return {r["lesson_key"]: {"status": r["status"], "score": r["score"]}
            for r in rows}


def next_lesson(profile_id: Optional[int] = None) -> Optional[Tuple[str, dict, str]]:
    """First lesson not completed, in course order."""
    prog = course_progress(profile_id)
    for ck, c in COURSES.items():
        for l in c["lessons"]:
            st = prog.get(l["key"], {}).get("status")
            if st != "completed":
                return ck, l, c["title"]
    return None


def _ensure_lesson_quiz_set(lkey: str) -> int:
    """Create (or reuse) the quiz set for a lesson; seed its questions."""
    lkey = lkey.lower()
    if lkey not in LESSONS:
        raise ValueError(f"unknown lesson: {lkey}")
    ck, lesson = LESSONS[lkey]
    existing = database.query_one(
        "SELECT id FROM quiz_sets WHERE generator='edu-lesson' AND title=?",
        (f"lesson:{lkey}",))
    if existing:
        return int(existing["id"])
    now = database.now_iso()
    cur = database.execute(
        "INSERT INTO quiz_sets(doc_id, title, page_lo, page_hi, n_questions, "
        "generator, created_at) VALUES(NULL, ?, 0, 0, ?, 'edu-lesson', ?)",
        (f"lesson:{lkey}", len(lesson["quiz"]), now))
    set_id = int(cur.lastrowid)
    for i, q in enumerate(lesson["quiz"]):
        database.execute(
            "INSERT INTO quiz_questions(set_id, idx, kind, stem, options_json, "
            "correct_idx, explanation, source_page) VALUES(?,?,?,?,?,?,?,NULL)",
            (set_id, i, "edu", q["stem"],
             json.dumps(q["options"], ensure_ascii=False),
             int(q["correct"]), q.get("explain", "")))
    return set_id


def next_open_seq() -> int:
    """Fresh open-order number for a quiz session (v1.1.5).

    `started_at` is second-resolution and the v1.1.4 rowid tie-break was
    a no-op (set_id is INTEGER PRIMARY KEY, i.e. an alias for the
    rowid), so sessions opened within one second need their own
    monotonic counter: max(open_seq)+1 — frozen-clock safe, unaffected
    by deletes, and a reopened session always outranks older ones."""
    row = database.query_one(
        "SELECT COALESCE(MAX(open_seq), 0) AS m FROM quiz_state")
    return int(row["m"] if row else 0) + 1


def lesson_start(lkey: str) -> str:
    """Render the theory card and open question 1 of the lesson quiz.

    ONE active lesson session (parallel-workbench rule): opening a new
    lesson closes any previous lesson quiz, so the question on screen is
    always the session `edu answer` grades — the displayed-vs-graded
    mismatch the auditor reproduced (two lessons open, answers landing
    on the lower set_id) cannot occur any more.

    Ordered courses (the Math Path) are stage-gated: a stage refuses to
    open until the previous one is completed (or `edu place` skipped it).
    """
    lkey = lkey.lower()
    ck, lesson = LESSONS.get(lkey, (None, None))
    if lesson is None:
        keys = ", ".join(sorted(LESSONS))
        return f"Unknown lesson '{lkey}'. Lessons: {keys}"
    gate = _ordered_gate(lkey)
    if gate:
        return gate
    set_id = _ensure_lesson_quiz_set(lkey)
    # enforce one active lesson session; note the closure in the output
    prev = database.query_all(
        "SELECT quiz_state.set_id AS sid FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
        "WHERE quiz_sets.generator = 'edu-lesson' "
        "AND quiz_state.set_id != ?", (set_id,))
    closed_note = ""
    if prev:
        database.execute(
            "DELETE FROM quiz_state WHERE set_id IN "
            "(SELECT id FROM quiz_sets WHERE generator = 'edu-lesson' "
            "AND id != ?)", (set_id,))
        closed_note = ("\n(ℹ closed the previous open lesson session "
                       + ", ".join(f"#{r['sid']}" for r in prev) + ")")
    # (re)open answering state
    # v1.1.12: a retake must score THIS attempt only — the previous run's
    # quiz_attempts accumulated into the final count (round-7 repro: a
    # 3-question lesson, retaken perfectly, printed '6/3 correct').
    database.execute("DELETE FROM quiz_attempts WHERE set_id=?", (set_id,))
    database.execute("DELETE FROM quiz_state WHERE set_id=?", (set_id,))
    database.execute(
        "INSERT INTO quiz_state(set_id, cursor, correct_count, started_at, "
        "open_seq) VALUES(?,0,0,?,?)",
        (set_id, database.now_iso(), next_open_seq()))
    prog = course_progress().get(lkey, {})
    L = [f"LESSON — {lesson['title']}  ({ck}/{lkey})  "
         f"[{prog.get('status', 'new')}]"]
    L.append("═" * 56)
    for line in lesson["theory"]:
        L.append(f"  • {line}")
    L.append("═" * 56)
    L.append("Quiz — answer with:  edu answer <1-4>   (1..4 = option number)")
    q = lesson["quiz"][0]
    L.append(f"\nQ1. {q['stem']}")
    for i, o in enumerate(q["options"], 1):
        L.append(f"    {i}) {o}")
    return "\n".join(L) + closed_note


def lesson_answer(choice: int) -> str:
    """Grade the current lesson-quiz question, advance, finish, award XP.

    Session-scoped routing (parallel-workbench fix): the answering state
    is looked up THROUGH quiz_sets.generator, so an open PDF quiz can
    never steal the answer — and vice versa. quiz_state holds one row
    per open set; without this join, `SELECT * FROM quiz_state` picked
    whatever row came first (lowest set_id) for BOTH activities.
    """
    st_rows = database.query_all(
        "SELECT quiz_state.* FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
        "WHERE quiz_sets.generator = 'edu-lesson' "
        "ORDER BY quiz_state.set_id")
    if not st_rows:
        return ("No open lesson quiz. Start one:  edu lesson <key>   "
                "(list: edu courses)")
    if len(st_rows) > 1:
        # legacy / manually built state — never guess between sessions
        return ("Several lesson sessions are open: "
                + ", ".join(f"#{r['set_id']}" for r in st_rows)
                + "\n  reopen the one you want:  edu lesson <key> "
                  "(it closes the rest)")
    st = st_rows[0]
    set_id = st["set_id"]
    qs = database.query_all(
        "SELECT * FROM quiz_questions WHERE set_id=? ORDER BY idx", (set_id,))
    i = int(st["cursor"])
    if i >= len(qs):
        return "Quiz already finished — see 'edu status'."
    q = qs[i]
    opts = json.loads(q["options_json"])
    correct = choice == q["correct_idx"] + 1
    database.execute(
        "INSERT INTO quiz_attempts(set_id, question_id, chosen_idx, correct, "
        "answered_at) VALUES(?,?,?,?,?)",
        (set_id, q["id"], choice - 1, 1 if correct else 0, database.now_iso()))
    L = []
    if correct:
        L.append(f"✔ Correct — {q['explanation']}")
    else:
        L.append(f"✘ Correct answer was {q['correct_idx'] + 1}) "
                 f"{opts[q['correct_idx']]} — {q['explanation']}")
    nxt = i + 1
    if correct:
        award(XP["lesson_question_correct"], "lesson question",
              "lesson", set_id)
    if nxt < len(qs):
        database.execute(
            "UPDATE quiz_state SET cursor=?, correct_count=correct_count+? "
            "WHERE set_id=?",
            (nxt, 1 if correct else 0, set_id))
        nq = qs[nxt]
        nopts = json.loads(nq["options_json"])
        L.append(f"\nQ{nxt + 1}. {nq['stem']}")
        for k, o in enumerate(nopts, 1):
            L.append(f"    {k}) {o}")
        return "\n".join(L)
    # ---- quiz finished ----
    total_correct = int(st["correct_count"]) + (1 if correct else 0)
    database.execute("DELETE FROM quiz_state WHERE set_id=?", (set_id,))
    score = total_correct / max(1, len(qs))
    lkey = (database.query_one(
        "SELECT title FROM quiz_sets WHERE id=?", (set_id,))["title"]
        or "").replace("lesson:", "")
    completed = score >= 0.8
    pid = _profile_id()
    # v1.1.12: the completion and perfect bonuses belong to the FIRST
    # completion — a retake scores as PRACTICE (best score kept), never
    # a second award (round-7 repro: both bonuses were re-granted).
    prev = database.query_one(
        "SELECT status, score FROM course_progress WHERE profile_id=? AND "
        "lesson_key=?", (pid, lkey))
    already = bool(prev) and prev["status"] == "completed"
    if completed:
        best = max(score, float(prev["score"]) if prev else 0.0)
        database.execute(
            "INSERT INTO course_progress(profile_id, course_key, lesson_key, "
            "status, score, completed_at, updated_at) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(profile_id, lesson_key) DO UPDATE SET status='completed',"
            " score=excluded.score, completed_at=excluded.completed_at, "
            "updated_at=excluded.updated_at",
            (pid, LESSONS.get(lkey, ("", {}))[0], lkey, "completed", best,
             database.now_iso(), database.now_iso()))
        if not already:
            award(XP["lesson_complete"], "lesson complete", "lesson", set_id)
            if score == 1.0:
                award(XP["lesson_perfect"], "lesson perfect", "lesson", set_id)
    res = database.query_one(
        "SELECT COUNT(*) AS n FROM quiz_attempts WHERE set_id=? AND correct=1",
        (set_id,))
    L.append(f"\nQuiz finished: {int(res['n'])}/{len(qs)} correct "
             f"({score:.0%}).")
    if completed and not already:
        bonus = (f" +{XP['lesson_perfect']} perfect bonus"
                 if score == 1.0 else "")
        L.append(f"Lesson '{lkey}' completed ✔ "
                 f"(+{XP['lesson_complete']} XP{bonus})")
    elif completed and already:
        L.append(f"Lesson '{lkey}' was already completed — this retake "
                 f"counts as practice (best score kept at {best:.0%}); "
                 "no repeat completion XP.")
    else:
        L.append("Not completed (need ≥80%). Re-run: edu lesson " + lkey)
    b = award(0, "lesson check", "lesson", set_id)
    if b["badges"]:
        L.append("🏅 New badge(s): " + ", ".join(
            BADGES[k]["name"] for k in b["badges"]))
    if b["level_up"]:
        L.append(f"⬆ LEVEL UP → {b['level']} · {level_title(b['level'])}")
    L.append(streak_summary())
    nl = next_lesson()
    if nl:
        L.append(f"Next up: {nl[2]} → '{nl[1]['title']}'  (edu lesson {nl[1]['key']})")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# CLI rendering helpers
# ---------------------------------------------------------------------------
def render_courses() -> str:
    prog = course_progress()
    L = ["CAMPUS COURSES — Duolingo-style tracks", "═" * 56]
    for ck, c in COURSES.items():
        done = sum(1 for l in c["lessons"] if prog.get(l["key"], {}).get("status") == "completed")
        ordered = " · step-by-step" if c.get("ordered") else ""
        L.append(f"\n📘 {c['title']} ({c['fa']}) — {done}/{len(c['lessons'])}"
                 f" lessons{ordered}")
        L.append(f"   {c['desc']}")
        for l in c["lessons"]:
            mark = {"completed": "✔", "doing": "…", "started": "…"}.get(
                prog.get(l["key"], {}).get("status", ""), " ")
            L.append(f"   [{mark}] edu lesson {l['key']:<20} {l['title']}"
                     f"  [{l.get('level', '?')}]")
    nl = next_lesson()
    if nl:
        L.append(f"\nRecommended next: edu lesson {nl[1]['key']}")
    L.append("Levels: beginner → intermediate → advanced (shown per lesson)")
    L.append("Answer flow: edu lesson <key> → read theory → edu answer <1-4> …")
    return "\n".join(L)


def render_status() -> str:
    pid = _profile_id()
    xp = total_xp(pid)
    lv = level_of(xp)
    cur, best = streaks(pid)
    prog = course_progress()
    n_done = sum(1 for v in prog.values() if v["status"] == "completed")
    n_lessons = sum(len(c["lessons"]) for c in COURSES.values())
    L = ["CAMPUS STATUS", "═" * 56,
         f"  Level {lv} · {level_title(lv)}   ({xp} XP total)",
         f"  Streak: 🔥 {cur} day(s)   best: {best}   "
         f"today: {_xp_today(pid)}/{DAILY_GOAL_XP} XP",
         f"  Lessons completed: {n_done}/{n_lessons}",
         ""]
    bl = badge_list(pid)
    if bl:
        L.append("  Badges: " + " · ".join(f"🏅{b.get('name', b['key'])}" for b in bl))
    else:
        L.append("  Badges: none yet — earn XP to unlock")
    nl = next_lesson()
    if nl:
        L.append(f"\n  Next lesson: {nl[2]} → {nl[1]['title']}  "
                 f"(edu lesson {nl[1]['key']})")
    L.append("\n  Commands: edu courses | edu lesson <key> | edu answer <1-4> | "
             "edu badges | edu daily")
    return "\n".join(L)


def render_daily() -> str:
    pid = _profile_id()
    rows = database.query_all(
        "SELECT day, xp, events FROM daily_activity WHERE profile_id=? "
        "ORDER BY day DESC LIMIT 7", (pid,))
    cur, best = streaks(pid)
    L = ["CAMPUS — LAST 7 DAYS", "═" * 56]
    for r in rows:
        bar = "█" * min(20, int(r["xp"]) // 5 or (1 if r["xp"] else 0))
        L.append(f"  {r['day']}  {r['xp']:>4} XP  {bar}")
    if not rows:
        L.append("  (no activity yet)")
    L.append(f"\n  Current streak 🔥 {cur} · best {best} · "
             f"daily goal {DAILY_GOAL_XP} XP")
    return "\n".join(L)


def render_badges() -> str:
    got = {b["key"] for b in badge_list()}
    L = ["CAMPUS BADGES", "═" * 56]
    for key, b in BADGES.items():
        mark = "🏅" if key in got else "  "
        L.append(f"  {mark} {b['name']:<18} — {b['desc']}")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# Electronics Math Path — placement test + ordered stages (v1.1.2)
# ---------------------------------------------------------------------------

MATH_PATH = "math-path"
_PLACEMENT_MARKER = "__placement__"

# One question per difficulty band. A correct answer on band i means the
# learner has already mastered math-path stage i+1's material well enough
# to SKIP it; the first wrong band pins where the path should start.
# All numbers are computed values (verified in tests/test_v112_fixes.py).
# One question per difficulty band. The first _MATH_BANDS bands map to the
# math-path stages (sequential: the first wrong band pins where the path
# starts); the bands AFTER them map to GENERAL-course lessons across the
# other domains — a correct answer marks that lesson completed (v1.1.3:
# placement covers all three domains, not just math). All numbers are
# computed values (verified in tests/test_v113_fixes.py).
_MATH_BANDS = 6
_PLACEMENT_QS = [
    {"skip": "math_units", "stage": "Stage 1 (units)",
     "stem": "47 kΩ equals:",
     "options": ["470 Ω", "4,700 Ω", "47,000 Ω", "470,000 Ω"],
     "correct": 2, "explain": "k = 10³ → 47,000 Ω."},
    {"skip": "math_ohm", "stage": "Stage 2 (Ohm's law)",
     "stem": "I = V/R for 5 V across 1 kΩ is:",
     "options": ["5 A", "500 mA", "5 mA", "50 µA"],
     "correct": 2, "explain": "5 / 1000 = 5×10⁻³ A = 5 mA."},
    {"skip": "math_power", "stage": "Stage 3 (power)",
     "stem": "A 12 V rail delivering 0.5 A carries:",
     "options": ["6 W", "24 W", "2.4 W", "0.6 W"],
     "correct": 0, "explain": "P = V·I = 12 × 0.5 = 6 W."},
    {"skip": "math_networks", "stage": "Stage 4 (Kirchhoff/networks)",
     "stem": "100 Ω in series with (200 Ω ∥ 200 Ω) totals:",
     "options": ["500 Ω", "200 Ω", "300 Ω", "100 Ω"],
     "correct": 1, "explain": "200∥200 = 100 Ω → 100 + 100 = 200 Ω."},
    {"skip": "math_thevenin", "stage": "Stage 5 (Thevenin)",
     "stem": "A 9 V divider with R1 = R2 = 10 kΩ: V_th at the midpoint is:",
     "options": ["4.5 V", "9 V", "2.25 V", "5 V"],
     "correct": 0, "explain": "Equal divider → half of 9 V = 4.5 V."},
    {"skip": "math_reactance", "stage": "Stage 6 (reactance)",
     "stem": "X_C of a 1 µF capacitor at 1 kHz is about:",
     "options": ["160 Ω", "1 kΩ", "16 Ω", "1.6 kΩ"],
     "correct": 0, "explain": "X_C = 1/(2πfC) = 1/(2π×1000×1e-6) ≈ 159 Ω."},
    # ---- general-domain bands: components / power / repair ----
    {"skip": "diodes_bjt", "stage": "Components (diodes & BJTs)",
     "stem": "A healthy silicon diode on diode mode reads about:",
     "options": ["0.4–0.7 V one way, OL the other", "0.4–0.7 Ω both ways",
                 "0 V both ways", "12 V one way"],
     "correct": 0, "explain": "Forward drop 0.4–0.7 V; reverse = no "
                              "conduction (OL)."},
    {"skip": "buck_boost", "stage": "Power (converters)",
     "stem": "A buck converter's switch node (SW pin) normally shows:",
     "options": ["a square wave between 0 V and VIN", "a flat line at VIN",
                 "a flat line at 0 V", "a 50 Hz sine"],
     "correct": 0, "explain": "The MOSFET chops VIN: a square wave at the "
                              "switching frequency, 0 V to VIN."},
    {"skip": "fault_isolation", "stage": "Repair (fault isolation)",
     "stem": "A rail reads 0 V but its R-to-GND is normal. The BEST next "
             "test is:",
     "options": ["check the converter's EN/PGOOD and its input rail",
                 "replace the output cap immediately",
                 "heat the board with a hot air gun",
                 "measure resistance of an unrelated rail"],
     "correct": 0, "explain": "Rail dead + no short → the SOURCE is not "
                              "delivering: walk upstream (enable, input)."},
]


def _open_session_generator() -> Optional[str]:
    """Generator tag of the single open answering session, if any."""
    rows = database.query_all(
        "SELECT quiz_sets.generator AS g FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id")
    if len(rows) == 1:
        return rows[0]["g"]
    if rows:
        return "multiple"
    return None


def answer(choice: int) -> str:
    """`edu answer <1-4>` — routes to the most recently OPENED edu session
    (placement or lesson) by its generator tag, so a placement run and a
    lesson run can never grade each other's questions. PDF quizzes are a
    separate answer path (`pdfquiz answer`) and are never touched here."""
    rows = database.query_all(
        "SELECT quiz_state.set_id AS sid, quiz_state.started_at AS st, "
        "quiz_sets.generator AS g FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
        "WHERE quiz_sets.generator IN ('edu-lesson', 'edu-placement') "
        "ORDER BY quiz_state.started_at DESC, "
        "quiz_state.open_seq DESC")
    if rows:
        latest = rows[0]
        if latest["g"] == "edu-placement":
            return place_answer(choice)
        return lesson_answer(choice)
    return lesson_answer(choice)   # renders its own 'no open quiz' help


def place_start() -> str:
    """Start the placement test for the Electronics Math Path.

    Six questions of rising difficulty, one per stage band. The first
    band you miss pins your starting stage; everything below it is
    marked completed (no XP — you did not work through it) so the path
    unlock logic stays honest."""
    existing = database.query_one(
        "SELECT id FROM quiz_sets WHERE generator='edu-placement' "
        "ORDER BY id DESC LIMIT 1")
    if existing:
        set_id = existing["id"]
        # fresh run: wipe questions AND stale attempts of the previous run
        database.execute("DELETE FROM quiz_questions WHERE set_id=?", (set_id,))
        database.execute("DELETE FROM quiz_attempts WHERE set_id=?", (set_id,))
    else:
        cur = database.execute(
            "INSERT INTO quiz_sets(doc_id, title, page_lo, page_hi, "
            "n_questions, generator, created_at) VALUES(?,?,?,?,?,?,?)",
            (None, "math-path placement", 0, 0, len(_PLACEMENT_QS),
             "edu-placement", database.now_iso()))
        set_id = int(cur.lastrowid)
    for i, q in enumerate(_PLACEMENT_QS):
        database.execute(
            "INSERT INTO quiz_questions(set_id, idx, kind, stem, options_json,"
            " correct_idx, explanation, source_page) VALUES(?,?,?,?,?,?,?,?)",
            (set_id, i, "placement", q["stem"],
             json.dumps(q["options"], ensure_ascii=False),
             int(q["correct"]), q["explain"], i + 1))
    # placement replaces any PREVIOUS placement only — an open PDF quiz or
    # lesson quiz is NOT closed (parallel-workbench rule; v1.1.3 fixed the
    # wipe-all that killed every open session)
    prev_place = database.query_all(
        "SELECT quiz_state.set_id AS sid FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
        "WHERE quiz_sets.generator = 'edu-placement'")
    note = ""
    if prev_place:
        database.execute(
            "DELETE FROM quiz_state WHERE set_id IN "
            "(SELECT id FROM quiz_sets WHERE generator='edu-placement')")
        note = ("\n(ℹ replaced the previous placement "
                + ", ".join(f"#{r['sid']}" for r in prev_place) + ")")
    database.execute(
        "INSERT INTO quiz_state(set_id, cursor, correct_count, started_at, "
        "open_seq) VALUES(?,0,0,?,?)",
        (set_id, database.now_iso(), next_open_seq()))
    L = [f"PLACEMENT — {len(_PLACEMENT_QS)} questions, rising difficulty",
         "═" * 56,
         "The first 6 bands place you on the MATH PATH (a miss pins your",
         "start stage); the last 3 cover components, power and repair —",
         "each correct band skips that general lesson.",
         "Answer with:  edu answer <1-4>", ""]
    q = _PLACEMENT_QS[0]
    L.append(f"Q1. {q['stem']}")
    for i, o in enumerate(q["options"], 1):
        L.append(f"    {i}) {o}")
    return "\n".join(L) + note


def place_answer(choice: int) -> str:
    """Grade one placement answer; on the last question, compute the
    recommended start stage and pre-complete the skipped stages."""
    st_rows = database.query_all(
        "SELECT quiz_state.* FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
        "WHERE quiz_sets.generator='edu-placement'")
    if not st_rows:
        return "No placement in progress. Start it:  edu place"
    st = st_rows[0]
    set_id = st["set_id"]
    qs = database.query_all(
        "SELECT * FROM quiz_questions WHERE set_id=? ORDER BY idx", (set_id,))
    i = int(st["cursor"])
    if i >= len(qs):
        return "Placement already finished — see 'edu path'."
    q = qs[i]
    opts = json.loads(q["options_json"])
    correct = choice == q["correct_idx"] + 1
    database.execute(
        "INSERT INTO quiz_attempts(set_id, question_id, chosen_idx, correct, "
        "answered_at) VALUES(?,?,?,?,?)",
        (set_id, q["id"], choice - 1, 1 if correct else 0, database.now_iso()))
    L = []
    if correct:
        L.append(f"✔ Correct — you can skip "
                 f"{_PLACEMENT_QS[i]['skip']}")
    else:
        L.append(f"✘ Correct answer was {q['correct_idx'] + 1}) "
                 f"{opts[q['correct_idx']]} — {_PLACEMENT_QS[i]['explain']}")
    nxt = i + 1
    if nxt < len(qs):
        database.execute(
            "UPDATE quiz_state SET cursor=?, correct_count=correct_count+? "
            "WHERE set_id=?", (nxt, 1 if correct else 0, set_id))
        nq = qs[nxt]
        nopts = json.loads(nq["options_json"])
        L.append(f"\nQ{nxt + 1}. {nq['stem']}")
        for k, o in enumerate(nopts, 1):
            L.append(f"    {k}) {o}")
        return "\n".join(L)
    # ---- placement finished ----
    database.execute("DELETE FROM quiz_state WHERE set_id=?", (set_id,))
    rows = database.query_all(
        "SELECT question_id, correct FROM quiz_attempts WHERE set_id=?",
        (set_id,))
    results = {r["question_id"]: bool(r["correct"]) for r in rows}
    # Two-phase scoring (v1.1.3): the first _MATH_BANDS bands are the
    # stage-gated math track — sequential, the first miss pins the start.
    # The general-domain bands after them (components / power / repair)
    # are scored independently: each correct band skips that lesson.
    start_idx = _MATH_BANDS
    for i in range(min(_MATH_BANDS, len(_PLACEMENT_QS))):
        if not results.get(qs[i]["id"]):
            start_idx = i
            break
    skipped = [_PLACEMENT_QS[i]["skip"] for i in range(start_idx)]
    domain_skipped = []
    for j in range(_MATH_BANDS, len(_PLACEMENT_QS)):
        if results.get(qs[j]["id"]):
            skipped.append(_PLACEMENT_QS[j]["skip"])
            domain_skipped.append(_PLACEMENT_QS[j]["skip"])
    lessons = COURSES[MATH_PATH]["lessons"]
    start_key = lessons[start_idx]["key"] if start_idx < len(lessons) \
        else lessons[-1]["key"]
    pid = _profile_id()
    if skipped:
        for lkey in skipped:
            course_key = LESSONS.get(lkey, (MATH_PATH, None))[0]
            database.execute(
                "INSERT INTO course_progress(profile_id, course_key, "
                "lesson_key, status, score, completed_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(profile_id, lesson_key) DO NOTHING",
                (pid, course_key, lkey, "completed", 0.0,
                 database.now_iso(), database.now_iso()))
    # remember the placement itself (marker row; stage index in score)
    database.execute(
        "INSERT INTO course_progress(profile_id, course_key, lesson_key, "
        "status, score, completed_at, updated_at) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(profile_id, lesson_key) DO UPDATE SET "
        "score=excluded.score, updated_at=excluded.updated_at",
        (pid, MATH_PATH, _PLACEMENT_MARKER, "completed", float(start_idx),
         database.now_iso(), database.now_iso()))
    award(XP["quiz_set_complete"], "placement completed", "placement", set_id)
    L.append("")
    L.append("═" * 56)
    L.append(f"PLACEMENT DONE — start the math path at Stage {start_idx + 1}: "
             f"'{LESSONS[start_key][1]['title']}'")
    L.append(f"  skipped math stages: "
             + (", ".join(_PLACEMENT_QS[i]["skip"] for i in range(start_idx))
                if start_idx else "none"))
    if domain_skipped:
        L.append("  general lessons skipped: " + ", ".join(domain_skipped))
    L.append("  (skipped lessons were marked completed with 0 XP — only "
             "worked lessons earn XP)")
    L.append(f"\nStart now:   edu lesson {start_key}")
    L.append("Full track:  edu path   ·   All courses: edu courses")
    return "\n".join(L)


def placement_taken(profile_id: Optional[int] = None) -> bool:
    pid = profile_id or _profile_id()
    row = database.query_one(
        "SELECT 1 FROM course_progress WHERE profile_id=? AND lesson_key=?",
        (pid, _PLACEMENT_MARKER))
    return row is not None


def _ordered_gate(lkey: str) -> Optional[str]:
    """For lessons of ordered courses (the math path): the error message
    when earlier stages are not completed yet, else None."""
    ck, lesson = LESSONS.get(lkey, (None, None))
    if not lesson or not COURSES.get(ck, {}).get("ordered"):
        return None
    lessons = COURSES[ck]["lessons"]
    idx = next((i for i, l in enumerate(lessons) if l["key"] == lkey), 0)
    if idx == 0:
        return None
    prev = lessons[idx - 1]["key"]
    prog = course_progress()
    if prog.get(prev, {}).get("status") == "completed":
        return None
    return (f" The Math Path is STEP-BY-STEP: complete "
            f"'{LESSONS[prev][1]['title']}' first.\n"
            f"    next:  edu lesson {prev}\n"
            f"    (or take the placement once to jump ahead:  edu place)")


def render_path() -> str:
    """The Electronics Math Path — stages, progress, where you stand."""
    c = COURSES[MATH_PATH]
    prog = course_progress()
    L = [f"MATH PATH — {c['title']}  ({c['fa']})", "═" * 56]
    if not placement_taken():
        L.append("ⓘ Placement not taken yet — 6 questions pin your start:")
        L.append("    edu place")
        L.append("")
    first_open = next((i for i, l in enumerate(c["lessons"])
                       if prog.get(l["key"], {}).get("status") != "completed"),
                      None)
    for i, l in enumerate(c["lessons"], 1):
        st = prog.get(l["key"], {}).get("status", "")
        mark = "✔" if st == "completed" else " "
        cur = "  ← current stage" if i - 1 == first_open else ""
        L.append(f"  [{mark}] Stage {i} · edu lesson {l['key']:<15} "
                 f"{l['title']}{cur}")
    done = sum(1 for l in c["lessons"]
               if prog.get(l["key"], {}).get("status") == "completed")
    L.append(f"\n  {done}/{len(c['lessons'])} stages completed"
             + ("  — path complete 🏅" if done == len(c["lessons"]) else ""))
    # next incomplete stage
    for l in c["lessons"]:
        if prog.get(l["key"], {}).get("status") != "completed":
            L.append(f"  Next: edu lesson {l['key']}  ({l['title']})")
            break
    L.append("\nGeneral courses: edu courses   ·   Placement: edu place")
    return "\n".join(L)


def math_path_next() -> Optional[str]:
    """Key of the next incomplete math-path stage (None when done)."""
    prog = course_progress()
    for l in COURSES[MATH_PATH]["lessons"]:
        if prog.get(l["key"], {}).get("status") != "completed":
            return l["key"]
    return None
