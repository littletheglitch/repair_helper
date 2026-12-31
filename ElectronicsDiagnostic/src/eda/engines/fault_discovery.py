"""Board-level fault-discovery engine (merged from the user's
``professional_diagnostic_engine.py``).

This merges the user's own fault-discovery algorithms into the host engine
registry as a first-class engine, so the auto-selector can dispatch to them
like any other engine:

* **Fault-tree Bayesian reasoning** — symptom database (Persian/English
  symptoms) -> probable causes with probabilities -> confirmatory test.
* **Short-circuit severity classification** — <5R hard short, <20R soft
  short, <100R suspicious, else normal, with an isolation procedure
  (thermal/voltage-injection guidance).
* **Component test guides** — step-by-step bench procedures (MOSFET, PWM
  controller, capacitor, ...) from the user's component knowledge base.
* **Voltage-injection guidance** — safe current/voltage ceilings by rail
  voltage (with the 1 V / 1 A safety cap from the retro suite).
* **Extended rail map** — EC_VCC, VMEM, +1.8V_PCH rails from the user's
  power-sequence definition, merged into the built-in knowledge base.

Provenance: user-authored algorithms, adapted to the host Engine API
(EngineResult envelope, no raising, schema-validated inputs).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .base import Engine, MethodSpec
from ..schemas import EngineError, EngineResult, ErrorCode


# ---------------------------------------------------------------------------
# 1. Fault-tree symptom database (user-authored, verbatim probabilities).
# ---------------------------------------------------------------------------
SYMPTOM_DATABASE: Dict[str, Dict[str, Any]] = {
    "no_power_no_led": {
        "symptom": "برد هیچ واکنشی نشان نمی‌دهد، هیچ LED روشن نیست",
        "keywords": ["no power", "روشن نمی", "روشن نمیش", "led", "none", "dead",
                     "هیچ واکنش", "اصلا روشن"],
        "probable_causes": [
            {"cause": "No VIN (input power)", "probability": 0.4, "test": "Measure VIN at DC jack"},
            {"cause": "Input fuse blown", "probability": 0.2, "test": "Check fuse continuity"},
            {"cause": "+3VALW missing", "probability": 0.2, "test": "Measure +3VALW rail"},
            {"cause": "Main power IC shorted", "probability": 0.1, "test": "Check VIN rail current"},
            {"cause": "EC dead", "probability": 0.1, "test": "Check EC VCC and clock"},
        ],
    },
    "power_led_on_no_boot": {
        "symptom": "LED روشن است اما سیستم boot نمی‌شود",
        "keywords": ["led on", "no boot", "boot نمی", "no post", "post نمی",
                     "led روشن"],
        "probable_causes": [
            {"cause": "VCORE missing", "probability": 0.3, "test": "Measure VCORE rail"},
            {"cause": "CPU not enabled", "probability": 0.2, "test": "Check VCORE_EN signal"},
            {"cause": "VMEM missing", "probability": 0.2, "test": "Measure memory voltage"},
            {"cause": "EC firmware corrupted", "probability": 0.15, "test": "Try EC firmware reflash"},
            {"cause": "BIOS corrupted", "probability": 0.15, "test": "Try BIOS reflash"},
        ],
    },
    "boots_then_shuts_down": {
        "symptom": "سیستم شروع به boot می‌کند اما بعد از چند ثانیه خاموش می‌شود",
        "keywords": ["shuts down", "خاموش می", "خاموش میش", "shut down", "turns off",
                     "بعد چند ثانیه", "restart"],
        "probable_causes": [
            {"cause": "CPU overheating (no thermal contact)", "probability": 0.25, "test": "Check CPU temperature"},
            {"cause": "VCORE instability", "probability": 0.2, "test": "Monitor VCORE with scope"},
            {"cause": "Short circuit on a secondary rail", "probability": 0.2, "test": "Check all rails under load"},
            {"cause": "EC thermal protection", "probability": 0.15, "test": "Check thermistor readings"},
            {"cause": "Battery issue", "probability": 0.1, "test": "Remove battery and try AC only"},
            {"cause": "RAM fault", "probability": 0.1, "test": "Try different RAM or remove one"},
        ],
    },
    "low_voltage_on_rail": {
        "symptom": "ولتاژ یک ریل کمتر از حد نرمال است",
        "keywords": ["low voltage", "ولتاژ کم", "کمتر از حد", "droop"],
        "probable_causes": [
            {"cause": "Short circuit pulling voltage down", "probability": 0.4, "test": "Measure resistance to ground"},
            {"cause": "PWM controller not regulating properly", "probability": 0.2, "test": "Check FB voltage and gate drives"},
            {"cause": "MOSFET with high Rds(on)", "probability": 0.15, "test": "Check MOSFET gate voltage and Vds"},
            {"cause": "Inductor saturated or damaged", "probability": 0.1, "test": "Check inductor DCR"},
            {"cause": "High ESR output capacitors", "probability": 0.15, "test": "Measure ESR of output caps"},
        ],
    },
    "rail_voltage_missing": {
        "symptom": "ولتاژ یک ریل اصلا وجود ندارد (0V)",
        "keywords": ["0v", "missing", "وجود ندارد", "صفر", "dead rail", "rail dead"],
        "probable_causes": [
            {"cause": "Enable signal not present", "probability": 0.35, "test": "Check EN signal to controller"},
            {"cause": "PWM controller dead", "probability": 0.25, "test": "Check VCC to controller"},
            {"cause": "Hard short on output", "probability": 0.2, "test": "Measure resistance to ground (<5R)"},
            {"cause": "No input power to converter", "probability": 0.1, "test": "Check input rail"},
            {"cause": "Broken trace or missing component", "probability": 0.1, "test": "Visual inspection + continuity"},
        ],
    },
    "intermittent_problem": {
        "symptom": "مشکل گاهی پیش می‌آید، گاهی OK است",
        "keywords": ["intermittent", "گاهی", "بعضی وقتا", "sometimes", "ok است"],
        "probable_causes": [
            {"cause": "Cold solder joint", "probability": 0.3, "test": "Visual inspection + reflow suspected joints"},
            {"cause": "Thermal expansion/contraction issue", "probability": 0.25, "test": "Heat/cool board and observe"},
            {"cause": "Cracked PCB trace", "probability": 0.2, "test": "Flex board gently while testing"},
            {"cause": "Intermittent short (debris or whisker)", "probability": 0.15, "test": "Clean with IPA + ultrasonic"},
            {"cause": "Component on the edge of failure", "probability": 0.1, "test": "Monitor with thermal camera"},
        ],
    },
}


def match_symptom_patterns(text: str) -> List[Dict[str, Any]]:
    """Match free text (Persian/English) against the symptom database.

    Returns the matched patterns (keyword scoring, not substring-of-the-
    symptom-text, which the original used — the original matched whole
    symptom strings which fails on short inputs).
    """
    t = " ".join((text or "").lower().split())
    if not t:
        return []
    matched = []
    for key, pat in SYMPTOM_DATABASE.items():
        score = sum(1 for kw in pat["keywords"] if kw in t)
        if score > 0:
            matched.append({**pat, "_key": key, "_score": score})
    matched.sort(key=lambda p: p["_score"], reverse=True)
    return matched


def infer_root_cause(symptoms: List[str],
                     bad_rails: Optional[List[str]] = None,
                     good_rails: Optional[List[str]] = None) -> Dict[str, Any]:
    """The user's Bayesian-like fault-tree inference.

    1. Match each symptom against the database.
    2. Accumulate causes; a cause seen in a later pattern gets half weight
       (simplified Bayesian update).
    3. Normalize + rank; return the top cause with its confirmatory test.
    4. Measurement refinement (Bayesian evidence update):
       * a BAD rail multiplies causes whose confirmatory test mentions it
         (evidence FOR the cause), and
       * a GOOD rail *halves* causes whose test mentions it (the cause was
         checked and did not hold — evidence AGAINST it).
       So "VIN=19.4 OK, +5VALW=0 BAD" pushes "No VIN" down and pulls the
       standby-converter causes up.
    """
    matched_patterns: List[Dict[str, Any]] = []
    for s in symptoms or []:
        matched_patterns.extend(match_symptom_patterns(s))

    # Virtual symptoms from measurement evidence: a dead rail IS the
    # "rail voltage missing" pattern; a short IS the "low voltage" pattern.
    # (Evidence -> symptom, the inverse of symptom -> cause.)
    if bad_rails:
        virt = [f"rail voltage missing {r}" for r in bad_rails]
        for v in virt:
            matched_patterns.extend(match_symptom_patterns(v))

    if not matched_patterns:
        return {
            "status": "UNKNOWN",
            "message": "الگوی شناخته شده‌ای پیدا نشد",
            "suggestion": "شروع از power sequencing analysis",
        }

    all_causes: Dict[str, Dict[str, Any]] = {}
    for pattern in matched_patterns:
        for cause_item in pattern["probable_causes"]:
            cause = cause_item["cause"]
            prob = cause_item["probability"]
            if cause in all_causes:
                all_causes[cause]["probability"] += prob * 0.5
            else:
                all_causes[cause] = {"probability": prob,
                                     "confirmatory_test": cause_item["test"]}

    total = sum(i["probability"] for i in all_causes.values())
    if total > 0:
        for c in all_causes.values():
            c["probability"] /= total

    # Measurement refinement: boost on bad-rail evidence, demote on good.
    bad = [r.lower() for r in (bad_rails or [])]
    good = [r.lower() for r in (good_rails or [])]
    if bad or good:
        for cause, data in all_causes.items():
            test = data["confirmatory_test"].lower()
            if any(r in test for r in bad):
                data["probability"] *= 1.6
            if any(r in test for r in good):
                data["probability"] *= 0.4
        # re-normalize after refinement
        total2 = sum(i["probability"] for i in all_causes.values())
        if total2 > 0:
            for c in all_causes.values():
                c["probability"] /= total2

    sorted_causes = sorted(all_causes.items(), key=lambda x: x[1]["probability"],
                           reverse=True)
    return {
        "status": "PROBABLE_CAUSES_FOUND",
        "top_cause": {
            "cause": sorted_causes[0][0],
            "probability": round(sorted_causes[0][1]["probability"], 3),
            "confirmatory_test": sorted_causes[0][1]["confirmatory_test"],
        },
        "all_causes": [
            {"cause": c, "probability": round(d["probability"], 3),
             "test": d["confirmatory_test"]}
            for c, d in sorted_causes
        ],
        "recommended_action": (
            f"ابتدا '{sorted_causes[0][0]}' را بررسی کنید با تست: "
            f"{sorted_causes[0][1]['confirmatory_test']}"
        ),
    }


# ---------------------------------------------------------------------------
# 2. Short-circuit severity classification (user's thresholds, verbatim).
# ---------------------------------------------------------------------------
def detect_short(rail_name: str, resistance_ohm: float) -> Dict[str, Any]:
    """Classify a resistance-to-ground reading (user's thresholds).

    <5R hard short (CRITICAL) / <20R soft short (HIGH) /
    <100R suspicious (MEDIUM) / >=100R normal.
    """
    if resistance_ohm < 5.0:
        status, severity = "HARD_SHORT", "CRITICAL"
    elif resistance_ohm < 20.0:
        status, severity = "SOFT_SHORT", "HIGH"
    elif resistance_ohm < 100.0:
        status, severity = "SUSPICIOUS", "MEDIUM"
    else:
        status, severity = "NORMAL", "NONE"
    return {
        "rail": rail_name,
        "resistance": resistance_ohm,
        "status": status,
        "severity": severity,
        "isolation_method": short_isolation_procedure(status),
    }


def short_isolation_procedure(status: str) -> Optional[Dict[str, Any]]:
    """Isolation procedure per severity (user's procedures, safety-capped)."""
    if status == "HARD_SHORT":
        return {
            "method": "Thermal Imaging + Component Removal",
            "steps": [
                "Power off; confirm resistance again (probe pressure matters)",
                "Inject <=1.0V at <=1.0A max on the shorted rail (lab supply, current-limited)",
                "Feel/scan for the heating component (finger for large parts, thermal camera ideal)",
                "Check the rail's ceramic capacitors first — they short most often",
                "Lift one end / remove suspects one at a time, re-measure after each",
            ],
        }
    if status == "SOFT_SHORT":
        return {
            "method": "Voltage Injection + Thermal Camera",
            "steps": [
                "Inject <=0.5V at <=0.5A; a soft short shows a slow warm-up",
                "Scan with a thermal camera or IPA (evaporates over the hot spot)",
                "Compare R-to-GND of this rail against a known-good board if available",
                "Suspect: partially shorted MOSFET, contaminated flux under an IC, corroded via",
            ],
        }
    if status == "SUSPICIOUS":
        return {
            "method": "Comparison + Thermal",
            "steps": [
                "Measure the same rail on a known-good board (values vary by design)",
                "Thermal camera or careful injection at <=0.5V",
                "Check for liquid damage / corrosion nearby",
            ],
        }
    return None


# ---------------------------------------------------------------------------
# 3. Component test guides (user's knowledge base, condensed).
# ---------------------------------------------------------------------------
COMPONENT_TESTS: Dict[str, Dict[str, Any]] = {
    "mosfet": {
        "name": "MOSFET Testing",
        "steps": [
            {"step": 1, "test": "Visual Inspection",
             "method": "بررسی بصری قطعه برای سوختگی یا خرابی فیزیکی",
             "expected": "no burns/cracks", "tools": ["eye", "loupe"]},
            {"step": 2, "test": "Resistance Check (Power OFF)",
             "method": "اندازه‌گیری مقاومت بین Source-Drain (باید بالا باشه)",
             "expected": ">100kR سالم", "tools": ["multimeter"], "critical": True},
            {"step": 3, "test": "Diode Mode Test",
             "method": "تست دیودی Body Diode (D-S)",
             "expected": "0.4-0.7V یک جهت، OL جهت دیگر", "tools": ["diode mode"], "critical": True},
            {"step": 4, "test": "Gate Voltage Check (Power ON)",
             "method": "ولتاژ گیت در حالت ON",
             "expected": ">2.5V N-Channel, <-2.5V P-Channel", "tools": ["multimeter/scope"]},
            {"step": 5, "test": "Thermal Check",
             "method": "دمای MOSFET حین کار",
             "expected": "<80C", "tools": ["IR thermometer"]},
        ],
        "common_failures": [
            "Short Drain-Source (اتصالی D-S)",
            "Open Gate (گیت باز)",
            "Increased Rds(on)",
            "Body Diode Failure",
        ],
    },
    "pwm_controller": {
        "name": "PWM Controller Testing",
        "steps": [
            {"step": 1, "test": "VCC Supply",
             "method": "ولتاژ تغذیه VCC", "expected": "3.3V/5V per datasheet",
             "tools": ["multimeter"], "critical": True},
            {"step": 2, "test": "Enable Signal",
             "method": "سیگنال EN باید HIGH باشه", "expected": ">2.0V",
             "tools": ["multimeter/scope"], "critical": True},
            {"step": 3, "test": "Reference Voltage",
             "method": "FB یا REF pin", "expected": "0.6V/0.8V per datasheet",
             "tools": ["multimeter"], "critical": True},
            {"step": 4, "test": "Gate Drive Output",
             "method": "خروجی GATE", "expected": "PWM 300kHz-1MHz",
             "tools": ["oscilloscope"], "critical": True},
            {"step": 5, "test": "PGOOD Signal",
             "method": "Power Good", "expected": "HIGH when output OK",
             "tools": ["multimeter"]},
            {"step": 6, "test": "Soft-start Capacitor",
             "method": "خازن SS باید شارژ تدریجی بشه", "expected": "slow ramp",
             "tools": ["oscilloscope"]},
        ],
        "common_failures": [
            "No VCC", "Enable missing", "Dead output", "Oscillation",
            "Feedback loop broken",
        ],
    },
    "capacitor": {
        "name": "Capacitor Testing",
        "steps": [
            {"step": 1, "test": "Visual Inspection",
             "method": "باد کردگی (bulging) در الکترولیتی‌ها",
             "expected": "flat top", "tools": ["eye"], "critical": True},
            {"step": 2, "test": "ESR Measurement",
             "method": "ESR با ESR متر", "expected": "<1R برای 100uF+ الکترولیتی",
             "tools": ["ESR meter"], "critical": True},
            {"step": 3, "test": "Capacitance",
             "method": "ظرفیت", "expected": "within -20%/+80% of marking",
             "tools": ["LCR meter"]},
            {"step": 4, "test": "Leakage / Short",
             "method": "مقاومت در حالت خنک", "expected": "very high / OL",
             "tools": ["multimeter"]},
        ],
        "common_failures": [
            "High ESR (خشک شدن)", "Short", "Open", "Loss of capacitance",
        ],
    },
}


def component_test_guide(component_type: str) -> Dict[str, Any]:
    key = (component_type or "").strip().lower().replace(" ", "_")
    aliases = {"n_mosfet": "mosfet", "p_mosfet": "mosfet", "fet": "mosfet",
               "pwm": "pwm_controller", "controller": "pwm_controller",
               "cap": "capacitor", "electrolytic": "capacitor",
               "ceramic": "capacitor"}
    key = aliases.get(key, key)
    if key not in COMPONENT_TESTS:
        return {"status": "UNKNOWN",
                "message": f"no test guide for '{component_type}'",
                "available": sorted(COMPONENT_TESTS)}
    return {"status": "OK", **COMPONENT_TESTS[key]}


# ---------------------------------------------------------------------------
# 4. Voltage-injection guidance (safety-capped at 1V/1A).
# ---------------------------------------------------------------------------
def injection_guide(rail_voltage: float) -> Dict[str, Any]:
    """Safe voltage-injection ceilings by rail voltage (user's retro-suite cap)."""
    v = float(rail_voltage)
    if v <= 1.0:
        return {"voltage": v, "max_inject_v": 1.0, "max_current_a": 1.0,
                "note": "low-voltage rail: inject <=1V/1A, current-limited"}
    if v <= 5.0:
        return {"voltage": v, "max_inject_v": 1.0, "max_current_a": 1.0,
                "note": "3V/5V rail: inject <=1V/1A first; a good rail reads near its rating immediately"}
    if v <= 12.0:
        return {"voltage": v, "max_inject_v": 1.0, "max_current_a": 0.5,
                "note": "battery/12V rail: <=1V/0.5A, watch current draw"}
    return {"voltage": v, "max_inject_v": 1.0, "max_current_a": 0.5,
            "note": "main input: do NOT inject at VIN; test the adapter and jack instead"}


# ---------------------------------------------------------------------------
# 5. Host engine: registered as "fault_discovery".
# ---------------------------------------------------------------------------
class FaultDiscoveryEngine(Engine):
    """The user's board-level fault-discovery algorithms as a host engine."""

    name = "fault_discovery"
    version = "1.0.0"
    summary = ("Fault-tree Bayesian reasoning, short severity classification, "
               "component test guides, injection guidance")
    provenance = "merged from user's professional_diagnostic_engine.py"
    methods = {
        "analyze": MethodSpec(
            "analyze", "Match symptoms (Persian/English) to probable causes via fault-tree reasoning, refined by good/bad rail evidence",
            {"symptoms": ("list", True), "bad_rails": ("list", False),
             "good_rails": ("list", False)},
            "dict with top_cause/all_causes/recommended_action"),
        "detect_short": MethodSpec(
            "detect_short", "Classify a resistance-to-ground reading (<5R hard / <20R soft / <100R suspicious)",
            {"rail": ("string", True), "resistance_ohm": ("number", True)},
            "dict with status/severity/isolation_method"),
        "component_guide": MethodSpec(
            "component_guide", "Step-by-step bench test guide for a component type (mosfet/pwm_controller/capacitor)",
            {"component_type": ("string", True)},
            "dict with steps/common_failures"),
        "injection_guide": MethodSpec(
            "injection_guide", "Safe voltage-injection ceilings for a rail voltage (<=1V/1A cap)",
            {"rail_voltage": ("number", True)},
            "dict with max_inject_v/max_current_a"),
    }

    def run(self, method: str, inputs: Dict[str, Any]) -> EngineResult:
        if method == "analyze":
            symptoms = inputs.get("symptoms") or []
            bad = inputs.get("bad_rails") or []
            good = inputs.get("good_rails") or []
            result = infer_root_cause(symptoms, bad, good)
            return self._ok(method, value=result, inputs=inputs)
        if method == "detect_short":
            rail = inputs.get("rail") or ""
            try:
                r = float(inputs.get("resistance_ohm"))
            except (TypeError, ValueError):
                return self._err(method, ErrorCode.INVALID_INPUT,
                                 "resistance_ohm must be a number", "resistance_ohm", inputs)
            return self._ok(method, value=detect_short(rail, r), inputs=inputs)
        if method == "component_guide":
            ct = inputs.get("component_type") or ""
            result = component_test_guide(ct)
            if result.get("status") == "UNKNOWN":
                return self._err(method, ErrorCode.INVALID_INPUT,
                                 result.get("message", "unknown component"),
                                 "component_type", inputs)
            return self._ok(method, value=result, inputs=inputs)
        if method == "injection_guide":
            try:
                v = float(inputs.get("rail_voltage"))
            except (TypeError, ValueError):
                return self._err(method, ErrorCode.INVALID_INPUT,
                                 "rail_voltage must be a number", "rail_voltage", inputs)
            return self._ok(method, value=injection_guide(v), inputs=inputs)
        return self._err(method, ErrorCode.INTERNAL, f"unknown method {method}",
                         inputs=inputs)


# Registration with the host registry (idempotent, lazy import friendly).
def register_fault_discovery() -> None:
    from .base import register
    register("fault_discovery", "eda.engines.fault_discovery",
             "FaultDiscoveryEngine")


register_fault_discovery()
