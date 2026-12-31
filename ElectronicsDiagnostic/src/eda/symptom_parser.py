"""Symptom parser — understand a free-text fault description.

When a technician opens a case they describe the problem in their own words
("laptop won't turn on, no LEDs, was working yesterday"). This module turns
that sentence into structured signals the diagnostic engines can use:

* ``symptoms``        — canonical symptom tags ("no power", "no display", ...)
* ``device_category`` — laptop / desktop / phone / tablet / display / motherboard
* ``brand``           — Lenovo, Dell, HP, ... (when mentioned)
* ``fault_category``  — power / display / charging / thermal / instability /
                        liquid / physical / no-post / network / usb / unknown
* ``recommended_measurements`` — the first readings to take for this category,
                        each with a point and a one-line "why"
* ``summary``         — a short human-readable recap

It is a deterministic keyword/regex matcher — no network, no model. Unknown
text falls back to ``unknown`` and still returns the raw tokens as a symptom so
nothing the technician typed is lost. It never invents measurements that are
not implied by the words used.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List


# Each rule: (canonical symptom, list of trigger phrases, fault category).
# v1.1.15: English triggers only — Persian input is refused upstream.
_SYMPTOM_RULES: List[tuple] = [
    ("no power", ["no power", "wont turn on", "won't turn on", "doesnt turn on",
                  "doesn't turn on", "not turning on", "dead", "no sign of life",
                  "completely dead", "no response",
                  "روشن نمیشه", "روشن نمیش", "روشن نمی شه", "اصلا روشن",
                  "جون نداره", "قد نمیده"], "power"),
    ("no LEDs", ["no led", "no light", "no lights", "led dead", "no standby light",
                 "no power light",
                 "چراغی نمیزنه", "هیچ چراغی", "ال ای دی نداره", "نور نداره"], "power"),
    ("no display", ["no display", "no video", "black screen", "blank screen",
                    "no image", "no backlight", "dim screen", "screen dark",
                    "no picture",
                    "تصویر نیست", "تصویر نداره", "تصویری نیست", "تصویری نداره",
                    "صفحه سیاه", "نمایش نداره", "نمایشگر روشن نمیشه",
                    "کم نور", "نور صفحه"], "display"),
    ("charging fault", ["wont charge", "won't charge", "not charging",
                        "doesnt charge", "doesn't charge", "charge problem",
                        "charging issue", "no charge",
                        "شارژ نمیشه", "شارژ نمیکنه", "شارژ نمی کنه", "شارژ نمی",
                        "شارژر وصل میشه ولی"], "charging"),
    ("battery fault", ["battery", "battery dead", "battery drain", "battery not",
                       "swollen battery", "bad battery",
                       "باتری ورم", "باتری خالی", "باتری نگه نمی"], "charging"),
    ("overheating", ["overheat", "over heating", "getting hot", "runs hot",
                     "too hot", "thermal", "shuts down hot", "fan loud",
                     "fan always on", "fan not working",
                     "داغ میشه", "گرم میشه", "حرارت بالا", "فن کار نمی",
                     "فن نمیزنه"], "thermal"),
    ("random shutdown", ["random shutdown", "shuts down", "turns off randomly",
                         "randomly off", "dies randomly", "powers off",
                         "خاموش میشه", "خاموش میش", "خاموش خودش", "قطع میشه",
                         "بعد یه مدتی خاموش"], "instability"),
    ("restarts", ["restart", "reboot", "boot loop", "keeps restarting",
                  "restarts on its own",
                  "ریستارت", "ریست میشه", "خاموش روشن"], "instability"),
    ("freezes", ["freeze", "hangs", "hang", "locks up", "unresponsive",
                 "frozen",
                 "هنگ میکنه", "هنگ می کنه", "فریز", "لاک میشه", "جام میمونه"], "instability"),
    ("blue screen", ["blue screen", "bsod", "stop error", "crash",
                     "آبی میشه", "صفحه آبی", "کرش"], "instability"),
    ("no POST", ["no post", "no beep", "post code", "stuck on post",
                 "wont post", "won't post",
                 "پست نمیده", "بیپ نمیزنه"], "no-post"),
    ("liquid damage", ["water", "spill", "spilled", "liquid", "wet", "rain",
                       "corrosion", "corroded", "coffee", "juice",
                       "آب خورده", "مایع", "نم خورده", "چای ریخته", "قهوه",
                       "خیس شده", "خوردگی"], "liquid"),
    ("physical damage", ["drop", "dropped", "cracked", "crack", "broken",
                         "smashed", "physically damaged", "bent",
                         "شکسته", "ضربه خورده", "افتاده زمین", "خم شده"], "physical"),
    ("network fault", ["no wifi", "no wi-fi", "wifi not", "wireless not",
                       "no network", "no internet", "lan not", "ethernet not",
                       "no connectivity",
                       "وای فای نداره", "وایفای نداره", "شبکه نداره",
                       "اینترنت نداره", "وای فای نمیشه"], "network"),
    ("USB fault", ["usb", "usb port", "port not working", "no usb",
                   "پورت یو اس بی", "یو اس بی"], "usb"),
    ("audio fault", ["no sound", "no audio", "speaker", "sound not",
                     "صدا نداره", "اسپیکر", "صدایی نمیاد"], "audio"),
    ("keyboard fault", ["keyboard", "keys not", "some keys",
                        "کیبورد", "کلیدها کار نمی", "کلید کار نمی"], "input"),
]

# Persian device words -> category.
_DEVICE_FA: Dict[str, str] = {
    "لپتاپ": "laptop", "لپ تاپ": "laptop", "نوت بوک": "laptop",
    "دسکتاپ": "desktop", "کیس": "desktop",
    "گوشی": "phone", "موبایل": "phone", "تلفن همراه": "phone",
    "تبلت": "tablet", "آیپد": "tablet",
    "تلویزیون": "display", "مانیتور": "display",
    "مادربرد": "motherboard", "برد اصلی": "motherboard",
}

# Persian brand names -> canonical Latin brand.
_BRANDS_FA: Dict[str, str] = {
    "لنوو": "Lenovo", "لنووا": "Lenovo",
    "دل": "Dell", "اچ پی": "HP", "ایسوس": "Asus", "آسوس": "Asus",
    "ایسر": "Acer", "اپل": "Apple", "مک بوک": "Apple",
    "سامسونگ": "Samsung", "شیائومی": "Xiaomi", "شاومی": "Xiaomi",
    "هواوی": "Huawei", "ام اس آی": "MSI", "توشیبا": "Toshiba",
    "سونی": "Sony", "ال جی": "LG", "مایکروسافت": "Microsoft",
    "گیگابایت": "Gigabyte",
}

_DEVICE_RULES: List[tuple] = [
    ("laptop", ["laptop", "notebook", "ultrabook", "macbook"]),
    ("desktop", ["desktop", "pc", "tower", "workstation", "all-in-one"]),
    ("phone", ["phone", "mobile", "smartphone", "iphone", "cellphone"]),
    ("tablet", ["tablet", "ipad"]),
    ("display", ["tv", "monitor", "television", "screen only"]),
    ("motherboard", ["motherboard", "mainboard", "bare board", "board only"]),
]

_BRANDS: List[str] = [
    "lenovo", "dell", "hp", "asus", "acer", "apple", "mac", "samsung",
    "xiaomi", "huawei", "msi", "toshiba", "sony", "lg", "microsoft",
    "huawei", "gigabyte", "intel", "amd",
]

# Recommended first measurements per fault category. These are the canonical
# "start here" probes a technician takes for that class of fault.
_RECOMMENDED: Dict[str, List[Dict[str, str]]] = {
    "power": [
        {"name": "VIN", "unit": "V", "point": "DC jack / adapter tip",
         "why": "Confirms the adapter reaches the board."},
        {"name": "+3VALW", "unit": "V", "point": "+3VALW inductor / test point near EC",
         "why": "Always-on standby rail; must be present with adapter in."},
        {"name": "+5VALW", "unit": "V", "point": "+5VALW inductor / test point",
         "why": "Always-on 5V rail; pairs with +3VALW."},
        {"name": "R-to-GND +3VALW", "unit": "ohm", "point": "+3VALW to GND (power off)",
         "why": "Low resistance = short on the standby rail."},
    ],
    "display": [
        {"name": "+3V/-3V", "unit": "V", "point": "display connector (LVDS/eDP)",
         "why": "Display supply rails at the panel connector."},
        {"name": "BL_ENABLE", "unit": "V", "point": "backlight enable pin",
         "why": "Backlight on/off signal from the EC/GPU."},
        {"name": "+5V/+3.3V", "unit": "V", "point": "display power rails",
         "why": "Panel logic supply."},
        {"name": "eDP/LVDS clock", "unit": "—", "point": "display data lanes",
         "why": "Presence of a video signal to the panel."},
    ],
    "charging": [
        {"name": "VIN", "unit": "V", "point": "DC jack",
         "why": "Adapter voltage at the input."},
        {"name": "ACOK/ACIN", "unit": "V", "point": "charger IC ACOK pin",
         "why": "Charger-valid signal to the EC."},
        {"name": "BAT+", "unit": "V", "point": "battery connector",
         "why": "Battery voltage / presence."},
        {"name": "ISYS", "unit": "V", "point": "charger IC system rail",
         "why": "Charger output to the system."},
    ],
    "thermal": [
        {"name": "CPU temp", "unit": "C", "point": "thermal sensor / EC",
         "why": "Actual die temperature under load."},
        {"name": "FAN_PWM", "unit": "V", "point": "fan PWM/tach pin",
         "why": "Whether the fan is being driven."},
        {"name": "VRM temp", "unit": "C", "point": "VRM area",
         "why": "VRM overheating trips protection."},
    ],
    "instability": [
        {"name": "+Vcore", "unit": "V", "point": "CPU VRM output (under load)",
         "why": "Vcore droop causes random shutdowns."},
        {"name": "+1.2V DDR", "unit": "V", "point": "DDR rail",
         "why": "Memory rail instability."},
        {"name": "PCH rails", "unit": "V", "point": "+1.05V / +1.8V",
         "why": "PCH rail faults cause resets."},
    ],
    "no-post": [
        {"name": "POST code", "unit": "—", "point": "POST debug LED / port 80h",
         "why": "Where the board halts in the POST sequence."},
        {"name": "+3VALW/+5VALW", "unit": "V", "point": "always-on rails",
         "why": "Standby rails must be up before POST."},
        {"name": "PCH_BIOS", "unit": "V", "point": "SPI flash CS / power",
         "why": "BIOS read failure halts POST."},
    ],
    "liquid": [
        {"name": "R-to-GND all rails", "unit": "ohm", "point": "each rail to GND (power off)",
         "why": "Liquid causes shorts anywhere; check every rail."},
        {"name": "visual inspection", "unit": "—", "point": "corrosion / deposits",
         "why": "Locate the spill area before powering on."},
    ],
    "physical": [
        {"name": "visual inspection", "unit": "—", "point": "cracks / broken connectors",
         "why": "Find mechanical damage first."},
        {"name": "affected rail", "unit": "V", "point": "near impact area",
         "why": "Impacts crack traces/pins; probe the local rail."},
    ],
    "network": [
        {"name": "3.3V LAN/WLAN", "unit": "V", "point": "NIC/WLAN module power",
         "why": "Module supply present."},
        {"name": "LAN_CLK", "unit": "—", "point": "NIC clock",
         "why": "Clock presence for the PHY."},
    ],
    "usb": [
        {"name": "+5V_USB", "unit": "V", "point": "USB port VBUS",
         "why": "5V present at the port."},
        {"name": "USB_OC#", "unit": "V", "point": "over-current sense pin",
         "why": "Low = tripped OC protection."},
    ],
    "audio": [
        {"name": "AUDIO_VDD", "unit": "V", "point": "codec power",
         "why": "Codec supply present."},
    ],
    "input": [
        {"name": "KB_SCAN", "unit": "V", "point": "keyboard matrix / controller",
         "why": "Scan lines active."},
    ],
    "unknown": [
        {"name": "VIN", "unit": "V", "point": "DC jack",
         "why": "Start at the input and work inward."},
    ],
}


def parse(text: str) -> Dict[str, Any]:
    """Parse a free-text fault description into structured signals.

    v1.1.15 (round-10): English/Latin only — Persian descriptions are
    refused with the English not-supported message instead of being
    half-matched by a keyword table (by product decision; see
    conversation.has_persian).
    """
    from .conversation import has_persian, PERSIAN_NOT_SUPPORTED
    raw = (text or "").strip()
    if has_persian(raw):
        return {"raw": raw, "error": PERSIAN_NOT_SUPPORTED,
                "symptoms": [], "brand": "", "device_category": "unknown",
                "fault_category": "unknown", "categories": [],
                "recommended_measurements": [], "summary": ""}
    t = raw.lower()
    symptoms: List[str] = []
    seen = set()
    categories: List[str] = []
    for sym, triggers, cat in _SYMPTOM_RULES:
        for tr in triggers:
            if tr in t and sym not in seen:
                symptoms.append(sym)
                seen.add(sym)
                if cat not in categories:
                    categories.append(cat)
                break

    device_category = "laptop"  # sensible default for a bench tool
    for cat, triggers in _DEVICE_RULES:
        if any(tr in t for tr in triggers):
            device_category = cat
            break
    else:
        for fa, cat in _DEVICE_FA.items():
            if fa in t:
                device_category = cat
                break

    brand = ""
    for fa, latin in _BRANDS_FA.items():
        if fa in t:
            brand = latin
            break
    if not brand:
        for b in _BRANDS:
            if re.search(r"\b" + re.escape(b) + r"\b", t):
                brand = b.capitalize() if b not in ("mac",) else "Apple"
                break

    fault_category = categories[0] if categories else "unknown"
    recommended = _RECOMMENDED.get(fault_category, _RECOMMENDED["unknown"])

    if not symptoms and raw:
        # Nothing matched — keep the technician's words verbatim as a symptom.
        symptoms = [raw[:80]]

    summary_parts = []
    if brand:
        summary_parts.append(brand)
    summary_parts.append(device_category)
    summary_parts.append(" / ".join(symptoms) if symptoms else "unspecified fault")
    summary = " — ".join(summary_parts)

    return {
        "raw": raw,
        "symptoms": symptoms,
        "device_category": device_category,
        "brand": brand,
        "fault_category": fault_category,
        "categories": categories,
        "recommended_measurements": recommended,
        "summary": summary,
    }


def recommend_text(parsed: Dict[str, Any]) -> str:
    """A friendly 'here is what to check first' summary for the intake wizard."""
    recs = parsed["recommended_measurements"]
    lines = [f"Detected: {parsed['summary']}",
             f"Fault category: {parsed['fault_category']}",
             "", "Recommended first measurements / اندازه‌گیری‌های اولیه:"]
    for i, m in enumerate(recs, 1):
        point = m.get("point", "")
        lines.append(f"  {i}. {m['name']} ({m.get('unit','')}) @ {point}")
        lines.append(f"     why: {m.get('why','')}")
    lines += ["", "Now just type what you measure, e.g.",
              "  آداپتور ۱۹ ولت اومد، ۵ ولت استندبای صفره",
              "  resistance to ground on 3v3 is 4 ohms",
              "then press  d  to diagnose."]
    return "\n".join(lines)
