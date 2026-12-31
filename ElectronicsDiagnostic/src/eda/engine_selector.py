"""Engine auto-selector.

There was no system that picked *which* engine to run for a given fault —
``integration.run_diagnostic_sequence`` ran every engine in a fixed order
regardless of the symptom class. This module selects the relevant engines for
the fault category and explains *why*, so the advisor runs a focused sequence
instead of a blanket one (faster, and the reasoning is surfaced to the user).

Selection is driven by ``symptom_parser``'s fault category plus the recorded
measurements, falling back to a full sequence when the category is unknown.
"""
from __future__ import annotations

from typing import Any, Dict, List

from . import engine_registry as ER
from . import symptom_parser as SP
from . import case_management as CM
from . import measurements as M

# The four core diagnostic engines (the ones the advisor aggregates).
# Order matters: power_sequence maps rails -> measurement_validation judges
# them -> hypotheses rank faults -> next_best_test picks the next probe.
_POWER = ["power_sequence", "measurement_validation", "hypotheses", "next_best_test"]

# Per-category selection. Each entry: (engine_name, reason).
_SELECTIONS: Dict[str, List[tuple]] = {
    "power": [
        ("power_sequence", "always-on rails are the root of no-power faults"),
        ("measurement_validation", "judge each rail against its nominal value"),
        ("hypotheses", "rank standby-converter / short / adapter hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "pick the next probe that splits the hypotheses"),
    ],
    "charging": [
        ("power_sequence", "VIN -> charger IC -> battery is the charge path"),
        ("measurement_validation", "judge VIN/ACOK/BAT+ against expected"),
        ("hypotheses", "rank adapter / charger-IC / battery hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "isolate adapter vs charger IC vs battery"),
    ],
    "display": [
        ("measurement_validation", "judge display rails + backlight enable"),
        ("topology", "trace the display power + signal path"),
        ("hypotheses", "rank panel / backlight / GPU-output hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "split panel vs backlight vs signal"),
    ],
    "thermal": [
        ("measurement_validation", "judge CPU temp / fan PWM against limits"),
        ("hypotheses", "rank heatsink / fan / VRM-thermal hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "isolate airflow vs fan vs paste"),
        ("power_sequence", "thermal trips often gate the power sequence"),
    ],
    "instability": [
        ("measurement_validation", "judge Vcore / DDR rails under load"),
        ("power_sequence", "VRM droop gates the load sequence"),
        ("hypotheses", "rank VRM / memory / PCH hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "catch the rail that droops under load"),
    ],
    "no-post": [
        ("power_sequence", "POST needs every standby + sequential rail up"),
        ("measurement_validation", "judge the rails + BIOS SPI signals"),
        ("hypotheses", "rank BIOS / CPU / PCH / memory hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "read the POST code and split by stage"),
    ],
    "liquid": [
        ("measurement_validation", "R-to-GND on EVERY rail (liquid shorts)"),
        ("hypotheses", "rank shorted-rail / corrosion hypotheses"),
        ("fault_discovery", "fault-tree + short severity (user's algorithms)"),
        ("next_best_test", "find the low-impedance rail first"),
        ("power_sequence", "confirm the sequence once shorts are cleared"),
    ],
    "physical": [
        ("topology", "trace traces/connectors near the impact"),
        ("measurement_validation", "judge the affected rail"),
        ("hypotheses", "rank cracked-trace / broken-pin hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "probe the local rail near the damage"),
    ],
    "network": [
        ("topology", "trace the NIC/WLAN power + signal path"),
        ("measurement_validation", "judge the 3.3V LAN/WLAN rail"),
        ("hypotheses", "rank module / PHY / antenna hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "split module vs PHY vs antenna"),
    ],
    "usb": [
        ("topology", "trace the USB power + OC sense path"),
        ("measurement_validation", "judge +5V_USB + OC# pin"),
        ("hypotheses", "rank port / OC-protection / hub hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "split port vs protection vs controller"),
    ],
    "audio": [
        ("measurement_validation", "judge the codec supply"),
        ("topology", "trace the codec -> amp -> speaker path"),
        ("hypotheses", "rank codec / amp / speaker hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "split codec vs amp vs speaker"),
    ],
    "input": [
        ("measurement_validation", "judge the KB controller scan lines"),
        ("topology", "trace the keyboard matrix"),
        ("hypotheses", "rank controller / matrix / connector hypotheses"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "split controller vs matrix vs connector"),
    ],
    "unknown": [
        ("power_sequence", "no category -> start at the input + standby rails"),
        ("measurement_validation", "judge every recorded rail"),
        ("hypotheses", "rank from whatever evidence exists"),
        ("fault_discovery", "fault-tree Bayesian causes (user's algorithm)"),
        ("next_best_test", "pick the most informative next probe"),
    ],
}


def available_engines() -> List[str]:
    """Engine ids actually registered (so we never select a missing one)."""
    try:
        return [d.engine_id for d in ER.descriptors() if d.status == "available"]
    except Exception:
        return list(_POWER)


def select(category: str) -> List[Dict[str, str]]:
    """Return [{'engine','reason'}] for a fault category.

    Returns the full plan (not filtered by current availability): the advisor
    runs each and records any that are unavailable in ``failed_engines``, which
    is more informative than silently dropping them.
    """
    chosen = _SELECTIONS.get(category, _SELECTIONS["unknown"])
    return [{"engine": e, "reason": r} for e, r in chosen]


def select_for_case(case_id: int) -> Dict[str, Any]:
    """Select engines for a case using its symptoms + fault category."""
    case = CM.get_case(case_id)
    if case is None:
        return {"category": "unknown", "engines": select("unknown"),
                "symptoms": [], "measurements": 0}
    syms: List[str] = []
    try:
        from . import sessions
        syms = sessions.symptoms(case_id) or []
    except Exception:
        pass
    ms = []
    try:
        ms = M.list_for(case_id) or []
    except Exception:
        pass
    complaint = ""
    try:
        if case.problem and case.problem.complaint:
            complaint = case.problem.complaint
    except Exception:
        pass
    # Derive a category from the complaint + symptoms via the parser.
    parsed = SP.parse(" ".join([complaint] + list(syms)))
    category = parsed["fault_category"]
    return {
        "category": category,
        "engines": select(category),
        "symptoms": syms,
        "measurements": len(ms),
        "parsed": parsed,
    }


def selected_names(category: str) -> List[str]:
    return [e["engine"] for e in select(category)]
