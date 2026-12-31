"""Deep text analyzer for fault descriptions and pasted repair reports.

Triggered by the TUI ``/c`` command: the technician pastes a fault
description (Persian/English) and any report snippets (voltage tables,
POST codes, error strings, signal names, component designators). This
module pulls every useful signal out of the raw text — device, brand,
symptoms, fault category, subsystem, named signals, components, error /
POST codes, embedded measurements, and temperatures — so the case starts
already structured, with the right first probes recommended.

Pure deterministic extraction (regex + the symptom_parser + conversation
parsers). No network, no model. Nothing is invented: unknown fields stay
empty and are reported as such.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from . import symptom_parser as SP
from . import conversation as CV
from . import built_in_knowledge as BK


# ---------------------------------------------------------------------------
# Signal names (schematic-style tokens: ACOK, PGOOD, SLP_S0#, RSMRST#, EN, …)
# ---------------------------------------------------------------------------
_SIGNAL_RE = re.compile(
    r"\b("
    r"(?:ACOK|ACIN|ACDET|AC_OK|AC_IN|ACOK#)"            # adapter-valid
    r"|(?:PGOOD|PWRGD|PWR_OK|PWROK|PG#)"                # power-good
    r"|(?:SLP_S[0-5]#?|SLPS[0-5]_#?|RSMRST#?|RSMRST_PWROK)"
    r"|(?:[A-Z0-9_]*?_EN(?:#)?|ENBL#?|ENABLE)"          # enables
    r"|(?:VRTC|RTC_CLK|SUSCLK|32K|Y\d)"                 # RTC
    r"|(?:LPC_AD\d|LPC_FRAME#|LPC_CLK)"                 # LPC
    r"|(?:SPI_CS#?|SPI_MISO|SPI_MOSI|SPI_CLK)"          # BIOS SPI
    r"|(?:H_PROBE|THERMTRIP#?|PROCHOT#?|ALERT#?)"       # thermal
    r"|(?:BATLOW#?|CHARGER_EN|CEC_EN|MODE1|MODE2)"      # charger
    r"|(?:BL_EN|BKLT_EN|EDP_HPD|LVDS_EN)"               # display
    r"|(?:USB_OC#?|OC#|PRTCTL)"                         # USB OC
    r"|(?:TXD|RXD|UART_TX|UART_RX)"                     # UART
    r"|(?:VCORE_EN|VR_ON|MEM_EN|VDDQ_EN|RUNPWROK)"
    r")\b", re.IGNORECASE)

# Component designators: Q12, U33, R5, C5, D2, L3, F1, J1, Y1, T2, P4, B1
_COMP_RE = re.compile(r"\b([QURCDLFJYTPBKM])(\d{1,3})\b")

# POST / debug codes: "POST 0x42", "post code 42", "80h 0x42", "debug 0xA5"
_POST_RE = re.compile(
    r"(?:post(?:\s+code)?|debug(?:\s+code)?|port\s*80h?|0x80)[:\s#]*"
    r"(0x[0-9A-Fa-f]{1,4}|\d{1,3})\b", re.IGNORECASE)
_HEXCODE_RE = re.compile(r"\b0x([0-9A-Fa-f]{2,4})\b")

# Error strings: "error PNP0C50", "ERR 0x...", "ACPI: _PRT failed"
_ERR_RE = re.compile(
    r"\b(?:error|err|fault|acpi)[:\s#]*([A-Z]{3,}[0-9A-Z]{1,12})\b",
    re.IGNORECASE)

# Temperatures: "85°C", "85 C", "85 deg", "۸۵ درجه"
_TEMP_RE = re.compile(
    r"(\d{2,3})\s*(?:°?c|deg(?:ree)?[sf]?|درجه|سلسوس|سانتیگراد)\b",
    re.IGNORECASE)

# Faulty-component hints: "Q12 shorted", "U33 overheating", "C5 blown"
_FAULTY_COMP_RE = re.compile(
    r"\b([QURCDLFJYTPBKM]\d{1,3})\s+"
    r"(short|shorted|open|blown|burnt|burned|overheating|hot|leaky|dead|"
    r"اتصالی|سوخته|داغ|باز)\b", re.IGNORECASE)


# Subsystem derivation from category + bad rails + symptoms.
def _subsystem(category: str, bad_rails: List[str],
               symptoms: List[str]) -> str:
    s = " ".join(symptoms).lower()
    rails = " ".join(bad_rails).lower()
    if category == "power":
        if "bat" in rails or "charge" in s or "شارژ" in s:
            return "charging / battery path"
        if "vcore" in rails or "cpu" in s:
            return "CPU VRM (Vcore)"
        if any("alw" in r or "valw" in r for r in bad_rails):
            return "always-on standby converter (+3VALW/+5VALW)"
        if "vin" in rails:
            return "input protection / DC jack"
        return "main power sequence"
    if category == "display":
        if "backlight" in s or "بک" in s or "bl_" in rails:
            return "backlight driver (BL_EN / boost)"
        if "edp" in s or "lvds" in s or "panel" in s:
            return "panel logic + eDP/LVDS signal"
        return "display power / signal path"
    if category == "charging":
        return "charger IC + battery pack"
    if category == "thermal":
        return "thermal management (fan / VRM / die)"
    if category == "instability":
        if "vcore" in rails or "vrm" in s:
            return "CPU VRM load transient"
        if "mem" in rails or "ddr" in s or "رم" in s:
            return "memory rail (VDDQ / VTT)"
        return "PCH / reset logic"
    if category == "no-post":
        if "bios" in s or "spi" in s:
            return "BIOS SPI + PCH POST flow"
        return "POST sequence (CPU/PCH/memory)"
    if category == "liquid":
        return "corrosion / shorted rail (liquid damage)"
    if category == "physical":
        return "mechanical (connector / cracked trace)"
    if category == "network":
        return "network PHY / antenna path"
    if category == "usb":
        return "USB port + over-current protection"
    if category == "audio":
        return "audio codec + amplifier"
    if category == "input":
        return "keyboard controller (EC / matrix)"
    return "unspecified subsystem"


def analyze(text: str) -> Dict[str, Any]:
    """Extract every diagnostic signal from a fault/report text.

    Returns a dict with: raw, device_category, brand, symptoms,
    fault_category, categories, subsystem, signals, components,
    faulty_components, post_codes, error_codes, temperatures,
    measurements (judged), recommended_measurements, summary, notes.
    """
    raw = (text or "").strip()
    if not raw:
        return {"raw": "", "error": "empty text"}
    # v1.1.15 (round-10): measurement extraction is English/Latin only —
    # a Persian reading must never be misinterpreted into the record.
    if CV.has_persian(raw):
        return {"raw": raw, "error": CV.PERSIAN_NOT_SUPPORTED,
                "measurements": [], "bad_rails": []}

    # 1. Symptom parser: device + brand + symptoms + category + recs.
    parsed = SP.parse(raw)

    # 2. Embedded measurements (Persian/English) via the conversation parser.
    raw_meas = CV.parse_measurements(raw)
    judged: List[Dict[str, Any]] = []
    bad_rails: List[str] = []
    seen_bad: set = set()
    for m in raw_meas:
        j = CV.judge_reading(m["rail"], m["value"], m["kind"], m["unit"])
        judged.append({**j, "rail": m["rail"], "value": m["value"],
                       "unit": m["unit"], "kind": m["kind"]})
        if j["status"] == "bad" and m["rail"] not in seen_bad:
            bad_rails.append(m["rail"])
            seen_bad.add(m["rail"])

    # 3. Signal names (deduped, original case).
    signals = sorted({m.group(1).upper() for m in _SIGNAL_RE.finditer(raw)})

    # 4. Component designators (deduped).
    components = sorted({f"{m.group(1)}{m.group(2)}"
                        for m in _COMP_RE.finditer(raw)})

    # 5. Faulty components (designator + failure word).
    faulty = sorted({m.group(1) + m.group(2)
                     for m in _FAULTY_COMP_RE.finditer(raw)})

    # 6. POST / error codes.
    post_codes = sorted({m.group(1).upper() for m in _POST_RE.finditer(raw)})
    if not post_codes:
        # bare 0xNN codes only when no other 0x codes were captured and the
        # text mentions "code"/"debug"
        if re.search(r"\b(code|debug|post)\b", raw, re.IGNORECASE):
            post_codes = sorted({f"0x{m.group(1).upper()}"
                                 for m in _HEXCODE_RE.finditer(raw)})
    error_codes = sorted({m.group(1) for m in _ERR_RE.finditer(raw)})

    # 7. Temperatures.
    temps = [int(m.group(1)) for m in _TEMP_RE.finditer(raw)]
    temps = sorted(set(temps))

    # 8. Subsystem.
    subsystem = _subsystem(parsed["fault_category"], bad_rails,
                           parsed["symptoms"])

    # 9. Recommended measurements: from the parser, but if we already have a
    # bad rail that is NOT in the recommendations, add it.
    recommended = list(parsed["recommended_measurements"])
    rec_names = {r["name"].upper() for r in recommended}
    for r in bad_rails:
        if r.upper() not in rec_names and BK.find_rail(r):
            rail = BK.find_rail(r)
            recommended.append({
                "name": r, "unit": rail["unit"],
                "point": rail.get("desc", "")[:40],
                "why": f"this rail read BAD — confirm and trace its source",
            })

    summary = (f"{parsed['brand'] + ' ' if parsed['brand'] else ''}"
               f"{parsed['device_category']} · {subsystem} · "
               f"{', '.join(parsed['symptoms']) or 'unspecified fault'}")

    return {
        "raw": raw,
        "device_category": parsed["device_category"],
        "brand": parsed["brand"],
        "symptoms": parsed["symptoms"],
        "fault_category": parsed["fault_category"],
        "categories": parsed["categories"],
        "subsystem": subsystem,
        "signals": signals,
        "components": components,
        "faulty_components": faulty,
        "post_codes": post_codes,
        "error_codes": error_codes,
        "temperatures": temps,
        "measurements": judged,
        "bad_rails": bad_rails,
        "recommended_measurements": recommended,
        "summary": summary,
        "notes": [],
    }


def format_report(a: Dict[str, Any]) -> str:
    """Human-readable extraction report (bilingual labels)."""
    if a.get("error"):
        return f"_analysis error: {a['error']}"

    L: List[str] = [_paint_header("ANALYZED FAULT TEXT / تحلیل متن ایراد")]

    def row(label: str, value: Any) -> None:
        if value:
            if isinstance(value, list):
                value = ", ".join(str(v) for v in value)
            L.append(f"  {label:<22} {value}")

    row("device / دستگاه", a["device_category"])
    row("brand / برند", a["brand"] or "—")
    row("fault category", a["fault_category"])
    row("subsystem / زیرسیستم", a["subsystem"])
    row("symptoms / علائم", a["symptoms"])
    row("signals / سیگنال‌ها", a["signals"])
    row("components / قطعات", a["components"])
    row("faulty components", a["faulty_components"])
    row("POST / debug codes", a["post_codes"])
    row("error codes", a["error_codes"])
    row("temperatures (°C)", a["temperatures"])

    if a["measurements"]:
        L.append("")
        L.append("  readings extracted / اندازه‌گیری‌ها:")
        for j in a["measurements"]:
            mark = {"good": "OK ", "bad": "BAD", "suspicious": "?! ",
                    "unknown": "?? "}.get(j["status"], "?? ")
            L.append(f"    [{mark}] {j['verdict']}")

    if a["recommended_measurements"]:
        L.append("")
        L.append("  recommended first measurements / اندازه‌گیری‌های اولیه:")
        for i, m in enumerate(a["recommended_measurements"], 1):
            L.append(f"    {i}. {m['name']} ({m.get('unit','')}) @ {m.get('point','')}")
            L.append(f"       why: {m.get('why','')}")

    return "\n".join(L)


def _paint_header(title: str) -> str:
    # ANSI color kept inline so the report renders in the TUI; stripped by
    # the caller when color is off.
    return f"\033[1;38;5;51m {title} \033[0m\n  \033[38;5;240m{'─' * 60}\033[0m"
