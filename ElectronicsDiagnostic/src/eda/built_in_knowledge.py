"""Built-in diagnostic knowledge base (fully offline).

The external dataset is intentionally optional and, per user feedback, partial.
This module is the *self-contained* knowledge the diagnostic engines and the
advisor fall back on: rail maps with expected values, the canonical laptop
power-up sequence, symptom->fault->first-test mappings, and per-category
decision trees. Everything here is standard bench-electronics knowledge for
common laptop / desktop / all-in-one boards; no proprietary data.

Used by:
* ``diagnostic_advisor`` — to judge a reading good/bad and to name likely faults
* ``conversation``        — to react to free-text readings ("+5VALW 0V" -> BAD)
* ``engine_selector``     — (indirectly) via the symptom->category mapping
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Rail map: nominal voltage, tolerance, class, enable / power-good signals.
# expected_min/max are nominal * (1 - tol) / (1 + tol).
# ---------------------------------------------------------------------------
RAILS: Dict[str, Dict[str, Any]] = {
    "VIN":       {"nominal": 19.0, "tol": 0.05, "unit": "V", "class": "input",
                  "enable": "adapter present", "pg": "ACOK",
                  "desc": "Adapter DC input at the jack"},
    "+19V":      {"nominal": 19.0, "tol": 0.05, "unit": "V", "class": "input",
                  "enable": "VIN", "pg": "—", "desc": "System main rail after the jack"},
    "+3VALW":    {"nominal": 3.3, "tol": 0.05, "unit": "V", "class": "always_on",
                  "enable": "VIN", "pg": "—",
                  "desc": "Always-on 3.3V standby (EC / RTC / button)"},
    "+5VALW":    {"nominal": 5.0, "tol": 0.05, "unit": "V", "class": "always_on",
                  "enable": "VIN", "pg": "—",
                  "desc": "Always-on 5V standby"},
    "+3V":       {"nominal": 3.3, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S5#", "pg": "—", "desc": "Run-time 3.3V (after S5)"},
    "+5V":       {"nominal": 5.0, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S5#", "pg": "—", "desc": "Run-time 5V"},
    "+1.8V":     {"nominal": 1.8, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S4#", "pg": "—", "desc": "PCH / DDR VDDQ1.5 ref"},
    "+1.05V":    {"nominal": 1.05, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S3#", "pg": "—", "desc": "VCCPCH (PCH core)"},
    "VCCRTC":    {"nominal": 3.0, "tol": 0.10, "unit": "V", "class": "always_on",
                  "enable": "battery", "pg": "—", "desc": "CMOS/RTC battery rail"},
    "+Vcore":    {"nominal": 1.0, "tol": 0.10, "unit": "V", "class": "cpu",
                  "enable": "VR_ON", "pg": "VRMPG",
                  "desc": "CPU VRM output (load-dependent, 0.8-1.2V)"},
    "+1.2V":     {"nominal": 1.2, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S3#", "pg": "—", "desc": "DDR VTT / PCH analog"},
    "+1.5V":     {"nominal": 1.5, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S3#", "pg": "—", "desc": "DDR3 VDDQ"},
    "+1.35V":    {"nominal": 1.35, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S3#", "pg": "—", "desc": "DDR3L VDDQ"},
    "+2.5V":     {"nominal": 2.5, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S3#", "pg": "—", "desc": "analog / codec ref"},
    "+3.3V_DUAL":{"nominal": 3.3, "tol": 0.05, "unit": "V", "class": "always_on",
                  "enable": "VIN", "pg": "—", "desc": "Dual 3.3V (S5 + run)"},
    "+5V_DUAL":  {"nominal": 5.0, "tol": 0.05, "unit": "V", "class": "always_on",
                  "enable": "VIN", "pg": "—", "desc": "Dual 5V (S5 + run)"},
    "+5V_USB":   {"nominal": 5.0, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "USB_ON", "pg": "—", "desc": "USB port VBUS"},
    "+12V":      {"nominal": 12.0, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S5#", "pg": "—", "desc": "12V (fans / audio amp)"},
    "+3.3V_LCD": {"nominal": 3.3, "tol": 0.05, "unit": "V", "class": "display",
                  "enable": "LCD_ON", "pg": "—", "desc": "Panel logic 3.3V"},
    "-3V_LCD":   {"nominal": -3.0, "tol": 0.05, "unit": "V", "class": "display",
                  "enable": "LCD_ON", "pg": "—", "desc": "Panel gate drive"},
    # v1.1.7: common NEGATIVE rails. Without these, "rail check -5V -5V"
    # fell through to the voltage-similarity match, lost the sign and was
    # judged against the +5V spec (reported LOW).
    "-5V":       {"nominal": -5.0, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S3#", "pg": "—",
                  "desc": "Analog −5V rail (op-amps / audio / bias)"},
    "-12V":      {"nominal": -12.0, "tol": 0.05, "unit": "V", "class": "sequential",
                  "enable": "SLP_S5#", "pg": "—",
                  "desc": "−12V rail (RS-232 / amp / bias)"},
    "BL_ENABLE": {"nominal": 3.3, "tol": 0.05, "unit": "V", "class": "display",
                  "enable": "EC", "pg": "—", "desc": "Backlight enable signal (active high)"},
    "ACOK":      {"nominal": 3.3, "tol": 0.10, "unit": "V", "class": "input",
                  "enable": "adapter", "pg": "—", "desc": "Adapter-valid signal to EC (high = ok)"},
    "BAT+":      {"nominal": 12.0, "tol": 0.20, "unit": "V", "class": "battery",
                  "enable": "battery", "pg": "—", "desc": "Battery pack voltage (3S ~11.1V)"},
    "R_GND_+3VALW":{"nominal": 100, "tol": 0.5, "unit": "ohm", "class": "resistance",
                  "enable": "—", "pg": "—", "desc": "R-to-GND on +3VALW (power off)"},
    "R_GND_+5VALW":{"nominal": 100, "tol": 0.5, "unit": "ohm", "class": "resistance",
                  "enable": "—", "pg": "—", "desc": "R-to-GND on +5VALW (power off)"},
    "CPU_TEMP":  {"nominal": 45, "tol": 0.5, "unit": "C", "class": "thermal",
                  "enable": "—", "pg": "—", "desc": "CPU die temperature (idle <60C)"},
    "FAN_PWM":   {"nominal": 3.3, "tol": 0.5, "unit": "V", "class": "thermal",
                  "enable": "EC", "pg": "—", "desc": "Fan PWM drive (active = spinning)"},
    # Rails merged from the user's professional_diagnostic_engine.py
    "EC_VCC":    {"nominal": 3.3, "tol": 0.03, "unit": "V", "class": "always_on",
                  "enable": "+3VALW", "pg": "EC_RUNNING",
                  "desc": "Embedded controller supply (from +3VALW; gates the whole sequence)"},
    "VMEM":      {"nominal": 1.2, "tol": 0.02, "unit": "V", "class": "sequential",
                  "enable": "MEM_EN", "pg": "VMEM_PGOOD",
                  "desc": "Memory VDDQ (user rail; DDR4 1.2V nominal)"},
    "+1.8V_PCH": {"nominal": 1.8, "tol": 0.03, "unit": "V", "class": "sequential",
                  "enable": "SLP_S3#", "pg": "—",
                  "desc": "PCH 1.8V (user rail; often feeds the VMEM regulator)"},
}

# Short-circuit severity thresholds (from the user's professional engine):
# <5R hard short, <20R soft short, <100R suspicious, >=100R normal.
SHORT_THRESHOLDS = {"hard": 5.0, "soft": 20.0, "suspicious": 100.0}


def classify_resistance(ohm: float) -> Dict[str, str]:
    """Classify an R-to-GND reading using the user's thresholds."""
    if ohm < SHORT_THRESHOLDS["hard"]:
        return {"status": "HARD_SHORT", "severity": "CRITICAL",
                "note": "<5 ohm — hard short; inject <=1V/1A and find the hot part"}
    if ohm < SHORT_THRESHOLDS["soft"]:
        return {"status": "SOFT_SHORT", "severity": "HIGH",
                "note": "5-20 ohm — soft short; thermal camera / IPA"}
    if ohm < SHORT_THRESHOLDS["suspicious"]:
        return {"status": "SUSPICIOUS", "severity": "MEDIUM",
                "note": "20-100 ohm — compare against a known-good board"}
    return {"status": "NORMAL", "severity": "NONE", "note": ">=100 ohm normal"}

# Canonical laptop always-on -> S5 -> S4 -> S3 -> S0 power-up order.
POWER_SEQUENCE: List[str] = ["VIN", "+19V", "+3VALW", "+5VALW",
                             "+3V", "+5V", "+1.8V", "+1.05V",
                             "+Vcore", "+1.2V", "+12V"]


def _bounds(rail: Dict[str, Any]) -> tuple:
    nom = float(rail["nominal"]); tol = float(rail["tol"])
    return tuple(sorted((nom * (1 - tol), nom * (1 + tol)))) + (nom,)


def find_rail(name: str) -> Optional[Dict[str, Any]]:
    """Look up a rail by name, tolerant of case / prefixes."""
    if not name:
        return None
    # v1.1.8: Unicode minus variants normalize first — '−5V' (U+2212)
    # must find the '-5V' spec, never fall back to a magnitude match.
    n = name.translate(str.maketrans({0x2212: "-", 0x2013: "-",
                                      0x2014: "-", 0xFE63: "-",
                                      0xFF0D: "-"})).strip()
    # R-to-GND aliases
    low = n.lower().replace(" ", "_")
    if low.startswith("r_to_gnd") or low.startswith("r-to-gnd") or low.startswith("resistance"):
        tail = low.split("_")[-1] if "_" in low else ""
        for key in ("R_GND_+3VALW", "R_GND_+5VALW"):
            if tail and tail in key.lower():
                return RAILS[key]
        return RAILS["R_GND_+3VALW"]  # generic resistance entry
    if n in RAILS:
        return RAILS[n]
    for key, val in RAILS.items():
        if key.lower() == low or val.get("desc", "").lower().startswith(low):
            return val
    # prefix match (e.g. "+5valw" -> "+5VALW")
    for key in RAILS:
        if key.lower().startswith(low[:4]) and len(low) >= 3:
            return RAILS[key]
    return None


def judge(name: str, value: float) -> Dict[str, Any]:
    """Judge a reading against its rail's expected range.

    Returns {'status':'good'|'bad'|'unknown','expected','nominal','unit','verdict'}.
    Never invents an expected value: unknown rails return status 'unknown'.
    """
    rail = find_rail(name)
    if rail is None:
        return {"status": "unknown", "expected": "—", "nominal": "—",
                "unit": "", "verdict": f"no built-in spec for '{name}'"}
    lo, hi, nom = _bounds(rail)
    unit = rail["unit"]
    try:
        v = float(value)
    except (TypeError, ValueError):
        return {"status": "unknown", "expected": f"{lo:.2f}-{hi:.2f} {unit}",
                "nominal": f"{nom} {unit}", "unit": unit,
                "verdict": "non-numeric value"}
    if lo <= v <= hi:
        status = "good"
        verdict = f"{name}={v}{unit} OK (expected {nom}{unit})"
    else:
        status = "bad"
        # v1.1.8: direction follows the SIGN — on a negative rail a
        # more-negative reading is HIGH (over-voltage), not sag/LOW.
        too_low = (v > hi) if nom < 0 else (v < lo)
        if v == 0:
            verdict = f"{name}=0{unit} BAD — rail dead (expected {nom}{unit})"
        elif too_low:
            verdict = f"{name}={v}{unit} LOW (expected {nom}{unit}) — droop/under-voltage"
        else:
            verdict = f"{name}={v}{unit} HIGH (expected {nom}{unit}) — over-voltage / regulator drift"
    return {"status": status, "expected": f"{lo:.2f}-{hi:.2f} {unit}",
            "nominal": f"{nom} {unit}", "unit": unit, "verdict": verdict}


# ---------------------------------------------------------------------------
# Symptom -> likely fault -> first test (the advisor's starting hypothesis).
# ---------------------------------------------------------------------------
SYMPTOM_TO_FAULT: Dict[str, Dict[str, str]] = {
    "no power":   {"fault": "always-on converter failure or short on standby rail",
                   "first_test": "measure +3VALW and +5VALW; if 0V, R-to-GND them"},
    "no LEDs":    {"fault": "no standby rails (EC not powered)",
                   "first_test": "measure +3VALW/+5VALW; check ACOK to EC"},
    "no display": {"fault": "backlight or panel power failure",
                   "first_test": "measure BL_ENABLE and +3.3V_LCD"},
    "charging fault": {"fault": "charger IC or adapter input fault",
                       "first_test": "measure VIN, ACOK, BAT+"},
    "battery fault": {"fault": "battery pack or fuel-gauge fault",
                      "first_test": "measure BAT+ and ISYS"},
    "overheating": {"fault": "thermal management failure (fan/paste/heatsink)",
                    "first_test": "read CPU_TEMP and FAN_PWM"},
    "random shutdown": {"fault": "VRM droop or thermal trip",
                        "first_test": "measure +Vcore under load; check CPU_TEMP"},
    "restarts":   {"fault": "PCH/CPU rail instability or BIOS",
                   "first_test": "measure +1.05V and +Vcore; check POST"},
    "freezes":    {"fault": "memory or PCH rail instability",
                   "first_test": "measure +1.2V/+1.5V; run memory test"},
    "blue screen": {"fault": "memory or storage fault",
                    "first_test": "measure DDR rails; check storage SMART"},
    "no POST":    {"fault": "POST halt — BIOS/CPU/PCH/memory",
                   "first_test": "read POST code; measure standby + Vcore rails"},
    "liquid damage": {"fault": "shorted rail from corrosion",
                      "first_test": "R-to-GND on EVERY rail before powering on"},
    "physical damage": {"fault": "cracked trace or broken connector",
                        "first_test": "visual + probe the rail near the impact"},
    "network fault": {"fault": "NIC/WLAN module or PHY fault",
                      "first_test": "measure 3.3V LAN/WLAN rail"},
    "USB fault":  {"fault": "USB port or over-current protection",
                   "first_test": "measure +5V_USB and OC# pin"},
    "audio fault": {"fault": "codec or amp fault",
                    "first_test": "measure codec supply (AUDIO_VDD)"},
    "keyboard fault": {"fault": "keyboard controller or matrix",
                       "first_test": "probe KB scan lines"},
}


# ---------------------------------------------------------------------------
# Per-category decision trees (condition -> implication -> next test).
# Conditions are simple predicates over recorded measurements; the advisor
# evaluates them with the actual readings.
# ---------------------------------------------------------------------------
DECISION_TREES: Dict[str, List[Dict[str, str]]] = {
    "power": [
        {"if": "VIN == 0", "then": "adapter / DC jack / input fuse open",
         "next": "test adapter with a load; reseat jack"},
        {"if": "+3VALW == 0 and VIN ok", "then": "always-on 3.3V converter dead OR shorted",
         "next": "R-to-GND +3VALW; if low, find the short"},
        {"if": "+5VALW == 0 and +3VALW ok", "then": "always-on 5V converter dead OR shorted",
         "next": "R-to-GND +5VALW"},
        {"if": "+3VALW ok and +5VALW ok and no SLP_S5#", "then": "EC not issuing power sequence",
         "next": "check power button / EC RTC / KBC"},
        {"if": "R-to-GND +3VALW low", "then": "short on the standby rail",
         "next": "inject voltage, feel for heat; isolate the shorted component"},
    ],
    "charging": [
        {"if": "VIN == 0", "then": "adapter / jack", "next": "test adapter"},
        {"if": "VIN ok and ACOK low", "then": "charger IC not seeing valid input",
         "next": "check ACIN divider / charger IC"},
        {"if": "ACOK ok and BAT+ == 0", "then": "battery absent / fuel gauge dead",
         "next": "reseat battery; check SMBus"},
        {"if": "ACOK ok and BAT+ ok and ISYS == 0", "then": "charger not delivering",
         "next": "check charger IC gate drive / ISL"},
    ],
    "display": [
        {"if": "BL_ENABLE == 0", "then": "backlight off (EC/GPU not enabling)",
         "next": "check lid switch / EC backlight signal"},
        {"if": "+3.3V_LCD == 0", "then": "panel not powered", "next": "check LCD fuse / +3.3V_LCD"},
        {"if": "panel power ok, no image", "then": "GPU/eDP signal fault",
         "next": "test with external monitor"},
    ],
    "thermal": [
        {"if": "FAN_PWM == 0", "then": "fan not driven", "next": "check fan / FAN_PWM / tach"},
        {"if": "FAN_PWM ok and CPU_TEMP high", "then": "heatsink/paste/airflow",
         "next": "re-paste; check heatsink contact"},
        {"if": "VRM area hot", "then": "VRM overheating", "next": "check VRM MOSFETs / heatsink"},
    ],
    "instability": [
        {"if": "+Vcore droops under load", "then": "VRM weak",
         "next": "check VRM inductors/MOSFETs; bulk caps"},
        {"if": "+1.2V / +1.5V off", "then": "memory rail fault", "next": "DDR regulator"},
        {"if": "+1.05V off", "then": "PCH rail fault", "next": "PCH VRM"},
    ],
    "no-post": [
        {"if": "+3VALW or +5VALW missing", "then": "standby not up — no POST",
         "next": "fix standby rails first"},
        {"if": "standby ok and POST code 00", "then": "CPU not executing",
         "next": "check +Vcore / CPU socket / BIOS"},
        {"if": "POST code on memory", "then": "memory training fail",
         "next": "reseat DIMM; measure DDR rails"},
        {"if": "POST code on BIOS", "then": "BIOS read fail", "next": "re-flash BIOS"},
    ],
    "liquid": [
        {"if": "any rail R-to-GND low", "then": "shorted rail from corrosion",
         "next": "clean corrosion; replace shorted component"},
        {"if": "all rails R-to-GND ok", "then": "no short — visual inspection next",
         "next": "find and clean corrosion deposits"},
    ],
    "physical": [
        {"if": "rail near impact dead", "then": "cracked trace / broken pin",
         "next": "probe along the trace; jumper if cracked"},
    ],
}


def likely_fault_for(symptom: str) -> Optional[Dict[str, str]]:
    return SYMPTOM_TO_FAULT.get(symptom)


def decision_tree(category: str) -> List[Dict[str, str]]:
    return DECISION_TREES.get(category, [])
