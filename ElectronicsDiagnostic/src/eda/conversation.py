"""Natural-language conversation for open cases (ENGLISH/LATIN ONLY).

v1.1.15 (round-10 audit): Persian processing is DISABLED by explicit
product decision — the wrong-result-prevention priority. A Persian
sentence must never be *interpreted* into a measurement: a misparsed
reading silently changes the diagnosis path, so the whole Persian
parsing layer (digits, word-numbers, aliases, symptom phrases, bilingual
replies) was removed, not disabled at one entry point. Any input
carrying Arabic-script characters gets a clear English refusal and
NOTHING is recorded. The technician types like they talk — in English:

    "plugged the adapter, 19 volts came up but 5V standby is zero"
        -> VIN=19.0 (good), +5VALW=0.0 (bad)
    "resistance to ground on 3v3 is 4 ohms, board gets hot near the choke"
    "nothing on vcore, chip is cold"
    "VIN-SENSE is 2 volts"   -> recorded on the EXACT net VIN-SENSE

Layers:
1. ``normalize_text``     — typographic dashes -> ASCII, collapse spaces.
2. ``parse_measurements`` — rail mentions + values; case nets must match
   EXACTLY and UNIQUELY (ambiguous names are never auto-picked).
3. ``parse_observations`` — English symptom phrases, canonical keys.
4. ``reply``              — what was understood, the judgment (measured
   vs reference kept apart, Unknown when no reference), the next step.

Pure functions; never invents readings; unparseable text becomes an
observation so nothing the user said is lost.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from . import built_in_knowledge as BK
from . import engine_selector as ES

# ---------------------------------------------------------------------------
# 0. Language gate (v1.1.15): Arabic/Persian script is not processed.
# ---------------------------------------------------------------------------
# Covers Arabic + Arabic Supplement + Arabic Presentation Forms A/B, so
# Persian (پ ی چ گ ...), Arabic yeh/kaf variants and presentation-form
# ligatures are all caught. Latin-only input keeps parsing deterministic;
# a Persian unit word (ولت) or digit (۱۹) is exactly where misparses began.
_SCRIPT_RX = re.compile(r"[\u0600-\u06FF\u0750-\u077F"
                        r"\uFB50-\uFDFF\uFE70-\uFEFF]")

PERSIAN_NOT_SUPPORTED = (
    "Persian input is not supported in this version — nothing was "
    "recorded. Please write the reading in English/Latin script, e.g. "
    "'adapter 19V, 5V standby is zero' or 'resistance to ground on 3v3 "
    "is 4 ohms'.")


def has_persian(text: str) -> bool:
    """True when the text carries Arabic-script characters."""
    return bool(_SCRIPT_RX.search(text or ""))


# ---------------------------------------------------------------------------
# 1. Normalization
# ---------------------------------------------------------------------------
def normalize_text(text: str) -> str:
    """Collapse whitespace, map typographic dashes to ASCII.

    v1.1.15: no Persian-digit mapping, no yeh/kaf unification, no ZWNJ
    handling — input with Arabic script is refused before this runs and
    Persian digits are not numbers here (``\\d`` is ASCII-only), so a
    Persian value can never be parsed into the record.
    """
    s = (text or "").replace("−", "-").replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", " ", s).strip()
    return s


# English word numbers (bench values like "nineteen", "twenty five").
_EN_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
             "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
             "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
             "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
             "ninety": 90}


def _word_number(tokens: List[str], i: int) -> Tuple[Optional[float], int]:
    """Parse an ENGLISH word-number starting at tokens[i].

    Returns (value, tokens_consumed). Handles "nineteen", "twenty five",
    "twenty-five".
    """
    if i >= len(tokens):
        return None, 0
    t = tokens[i].lower()

    def _pw(t: str) -> Optional[int]:
        if t in _EN_WORDS:
            return _EN_WORDS[t]
        if "-" in t:  # "twenty-five"
            a, b = t.split("-", 1)
            if a in _EN_WORDS and b in _EN_WORDS:
                return _EN_WORDS[a] + _EN_WORDS[b]
        return None

    v1 = _pw(t)
    if v1 is None:
        return None, 0
    consumed = 1
    total = float(v1)
    # "twenty five" (adjacent)
    if i + 1 < len(tokens) and t in _EN_WORDS:
        v2 = _pw(tokens[i + 1].lower())
        if v2 is not None:
            total += v2
            consumed = 2
    return total, consumed


# ---------------------------------------------------------------------------
# 2. Rail aliases (how people actually name rails — English only)
# ---------------------------------------------------------------------------
RAIL_ALIASES: Dict[str, List[str]] = {
    "VIN": ["vin", "adapter", "adaptor", "dc in", "dc jack", "main input",
            "19v", "adapter voltage"],
    "+3VALW": ["3valw", "3v alw", "+3valw", "3.3 valw", "3.3valw", "3v3 alw",
               "3.3 standby", "3v3 standby", "alw 3", "3.3v alw", "+3.3valw",
               "3.3 alw", "on 3.3", "3v3"],
    "+5VALW": ["5valw", "5v alw", "+5valw", "5.0 valw", "5v standby",
               "alw 5", "5.0v alw", "+5.0valw"],
    "+3V": ["+3v", "3v rail", "3v run", "rail 3"],
    "+5V": ["+5v", "5v rail", "5v run", "rail 5"],
    "+Vcore": ["vcore", "v core", "core voltage", "cpu voltage",
               "cpu core", "1.05v core"],
    "+1.8V": ["1.8v", "+1.8", "1.8"],
    "+1.05V": ["1.05v", "+1.05", "1.05", "1v05"],
    "+1.2V": ["1.2v", "+1.2", "1.2", "vtt", "1v2"],
    "+1.5V": ["1.5v", "+1.5", "1.5", "ddr3"],
    "+1.35V": ["1.35v", "+1.35", "1.35", "ddr3l"],
    "+12V": ["12v", "+12"],
    "+5V_USB": ["5v usb", "usb 5v", "usb vbus", "vbus", "usb rail"],
    "+3.3V_LCD": ["3.3v lcd", "lcd 3.3", "lcd power", "3.3v panel", "lcd vdd",
                  "3v3 lcd"],
    "BL_ENABLE": ["bl enable", "bl_en", "backlight enable", "beklight",
                  "backlight en"],
    "ACOK": ["acok", "ac ok", "acok#", "ac in ok", "ac present", "acdet"],
    "BAT+": ["bat+", "battery", "battery voltage"],
    "EC_VCC": ["ec vcc", "ec supply", "ec 3.3", "embedded controller"],
    "VMEM": ["vmem", "mem voltage", "ddr vddq", "vddq", "memory rail",
             "memory"],
    "CPU_TEMP": ["cpu temp", "temperature", "temp cpu"],
    "FAN_PWM": ["fan", "fan pwm"],
    "ISYS": ["isys", "sys current", "system current", "current draw"],
}

# Unit words near a value (English only).
_UNIT_WORDS = {
    "V": ["volt", "volts", "v."],
    "A": ["amp", "amps", "amper", "ampere", "ma"],
    "ohm": ["ohm", "ohms", "k ohm", "kilo ohm"],
    "C": ["celsius", "degc", "°c", "degree"],
}

# Dead-rail wording (no explicit value). Matched with word boundaries.
_DEAD_WORDS = ["none", "nothing", "zero", "0v", "missing", "dead",
               "not there", "no voltage", "open line"]

# Observations (canonical symptom <- how people say it).
_OBSERVATION_MAP: List[Tuple[str, List[str]]] = [
    ("hot", ["hot", "heats up", "burns", "overheat"]),
    ("burnt smell", ["burnt", "burn smell", "smell", "burned"]),
    ("clicking", ["click", "clicking"]),
    ("buzzing", ["buzz", "squeal"]),
    ("liquid damage", ["liquid", "water", "spilled"]),
    ("corrosion", ["corrosion", "corroded", "rust"]),
    ("physical damage", ["broken", "cracked", "dropped", "impact"]),
    ("flicker", ["flicker", "flickering"]),
    ("dim display", ["dim", "no backlight"]),
    ("no display", ["no display", "no image", "black screen"]),
    ("restarts", ["restart", "reboots"]),
    ("shutdowns", ["shuts down", "turns off", "shutdown"]),
    ("no power", ["wont turn on", "won't turn on", "no power"]),
    ("intermittent", ["intermittent", "sometimes"]),
]


def _find_rail_mentions(norm: str) -> List[Tuple[str, int, int]]:
    """Rail mentions in normalized text: [(canonical, start, end)].

    Finds EVERY occurrence of every alias (a rail mentioned twice in a
    report yields two mentions). Longest aliases are matched first so
    "3.3 valw" wins over "3v"; aliases use pseudo word boundaries so "5v"
    doesn't fire inside "15v", and — v1.1.14 (round-9 audit) — so "vin"
    doesn't fire inside "VIN-SENSE": '-' joins an identifier just like a
    letter or digit, on both sides of the alias. Overlapping duplicates
    are collapsed (longest wins).
    """
    found: List[Tuple[str, int, int]] = []
    low = " " + norm.lower() + " "
    for canon, aliases in RAIL_ALIASES.items():
        seen_spans: List[Tuple[int, int]] = []
        for alias in sorted(aliases, key=len, reverse=True):
            for m in re.finditer(rf"(?<![\w.-]){re.escape(alias)}(?![\w.-])",
                                 low):
                # -1: ``low`` has one leading space -> spans shifted +1 vs norm
                span = (m.start() - 1, m.end() - 1)
                # skip if a longer alias already covered this span
                if any(s <= span[0] < e for s, e in seen_spans):
                    continue
                seen_spans.append(span)
                found.append((canon, span[0], span[1]))
    found.sort(key=lambda x: (x[1], -(x[2] - x[1])))
    # Drop overlapping duplicates: keep the longest mention per position.
    out: List[Tuple[str, int, int]] = []
    for canon, s, e in found:
        if out and s < out[-1][2]:
            continue  # overlaps the previous (longer) mention
        out.append((canon, s, e))
    return out


def _dedupe_family(mentions: List[Tuple[str, int, int]]) -> List[Tuple[str, int, int]]:
    """Collapse same-family rails near each other.

    People say "5v standby" which matches both +5V (via "5v") and
    +5VALW (via "5v standby"). When two mentions of the same voltage
    family are within a few characters, keep the more specific one
    (ALW/standby).
    """
    SPECIFIC = {"+3VALW", "+5VALW", "+3.3V_LCD", "+5V_USB", "EC_VCC", "VMEM",
                "+Vcore", "BAT+", "ACOK", "BL_ENABLE"}
    out: List[Tuple[str, int, int]] = []
    for m in mentions:
        replaced = False
        for i, (c, s, e) in enumerate(out):
            if abs(s - m[1]) < 12 and _same_family(c, m[0]):
                # keep the more specific rail
                if m[0] in SPECIFIC and c not in SPECIFIC:
                    out[i] = m
                replaced = True
                break
        if not replaced:
            out.append(m)
    return out


def _same_family(a: str, b: str) -> bool:
    if a == b:
        return True
    fa = {"+3V", "+3VALW", "+3.3V_LCD"}
    fb = {"+5V", "+5VALW", "+5V_USB"}
    return (a in fa and b in fa) or (a in fb and b in fb)


def _unit_from_context(after: str, before: str) -> str:
    """Guess the unit from words near the value, but ONLY within the same
    clause as the reading — ``before`` is already the tail clause (caller
    trims at sentence boundaries) so a unit word from a previous rail's
    clause does not bleed across.

    Uses TOKEN matching (not substring) so ``v`` does not fire inside
    ``5v5``.
    """
    toks = set((before + " " + after).lower().split())
    joined = (before + " " + after).lower()
    # ohm is most specific (V is ambiguous with rail names); check first.
    for w in _UNIT_WORDS["ohm"]:
        if w in toks:
            return "ohm"
    # multi-word ohm phrases
    if "kilo ohm" in joined or "k ohm" in joined:
        return "ohm"
    for unit in ("V", "A", "C"):
        for w in _UNIT_WORDS[unit]:
            if w in toks:
                return unit
    return ""


def _rgnd_position(low_norm: str) -> Optional[int]:
    """Position of a resistance-to-ground phrase in *normalized* text.

    Works on ``norm.lower()`` directly (no padding), so the returned offset
    is comparable with rail-mention spans.

    Diode-mode phrases are deliberately NOT here: a diode test reports the
    FORWARD VOLTAGE DROP in volts, never ohms — treating it as resistance
    turned "+3VALW diode mode 0.42V" into "0.42 Ω" (a hard-short verdict).
    Diode phrasing is detected separately by ``_diode_position``.
    """
    for alias in ["resistance to ground", "r to gnd", "r-to-gnd",
                  "short to ground", "resistance", "ohm to ground"]:
        m = re.search(rf"(?<![\w.]){re.escape(alias)}(?![\w.])", low_norm)
        if m:
            return m.start()
    return None


# Diode-test phrasing — the reading is the forward drop in VOLTS
# (power-off, DMM's diode mode). Never a working voltage, never ohms.
_DIODE_ALIASES = ["diode mode", "diode test", "diode reading", "diode drop",
                  "diode"]


def _diode_position(low_norm: str) -> Optional[int]:
    """Position of a diode-test phrase in normalized text (same rules as
    ``_rgnd_position``: word-bounded, offset comparable with rail spans)."""
    for alias in _DIODE_ALIASES:
        m = re.search(rf"(?<![\w.]){re.escape(alias)}(?![\w.])", low_norm)
        if m:
            return m.start()
    return None


def _ol_in(window: str) -> bool:
    """Open-loop wording with token boundaries (so 'ol' != 'old'/'volt')."""
    toks = window.lower().replace("(", " ").replace(")", " ").split()
    return any(t in ("ol", "open") for t in toks)


def _pre_word_number(pre: str) -> Optional[Tuple[str, float]]:
    """Number (digit or word) near the END of a pre-window, before unit words.

    Accepts "19.4 volts on", "nineteen volts on", "19v into" — i.e. a
    number phrase followed by optional filler/unit words, ending at the
    window end. Returns (phrase, value) or None. Never matches a number
    that has other (non-filler) words between it and the end, so a value
    belonging to an earlier rail is not stolen.
    """
    toks = pre.split()
    fillers = {"volt", "volts", "v", "amp", "amps", "a", "amper", "is", "on",
               "read", "reads", "the", "of", "at", "with"}
    i = len(toks)
    while i > 0 and toks[i - 1].lower() in fillers:
        i -= 1
    if i == 0:
        return None
    # digit number ending at i?
    t = toks[i - 1]
    if re.fullmatch(r"\d+(?:\.\d+)?", t):
        return (t, float(t))
    # word-number phrase ending at i?
    for start in range(max(0, i - 3), i):
        v, used = _word_number(toks, start)
        if v is not None and start + used == i:
            return (" ".join(toks[start:i]), v)
    return None


def _dead_in(window: str) -> bool:
    """Dead-rail wording with word boundaries."""
    w = " " + window.lower() + " "
    return any(f" {d} " in w for d in _DEAD_WORDS)


def _strip_rail_numbers(window: str, canon: str) -> str:
    """Remove numbers that are part of the rail's own name from a window.

    E.g. for +3VALW the "3" in "on 3.3" is the rail name, not a reading.
    """
    name_nums = set(re.findall(r"\d+(?:\.\d+)?", canon))
    if not name_nums:
        return window
    # only strip when directly attached to the rail mention text
    out = window
    for n in name_nums:
        out = re.sub(rf"(?<![\w.]){re.escape(n)}(?![\w.])", " ", out, count=1)
    return out


def _clause_has_reading(seg: str) -> bool:
    """True when a clause carries an actual reading.

    A reading is a number tied to a unit word ("19 volts", "1.02v",
    "4 amps"), a spoken word-number ("nineteen volts"), or dead-rail
    wording ("zero"). A bare number without a unit ("3 capacitors") is
    NOT a reading — that is exactly what keeps a value in the next
    clause from being borrowed as a unit-less guess.
    """
    if _dead_in(seg):
        return True
    if re.search(r"\d+(?:\.\d+)?\s*(?:volt|volts?|v|amp|amps?|a|ohm|ohms?)\b",
                 seg, re.IGNORECASE):
        return True
    return _pre_word_number(seg) is not None


def _case_net_candidates(low: str, extra_rails: List[str]) -> Tuple[
        List[Tuple[str, int, int]], Dict[Tuple[int, int], List[str]]]:
    """Exact-name mentions of the case's own nets in ``low`` (lowercased
    norm). Returns (mentions, ambiguous_spans).

    v1.1.15 (round-10 audit): a mention is only usable when the net name
    is UNIQUE — if the same span matches two different case nets (e.g.
    the board carries both 'NetA' and 'neta', or '3v3' as two distinct
    nets), that span is AMBIGUOUS: it is returned separately so the
    caller can refuse to record and ask the user to name the net exactly.
    A nearest/closest net is NEVER picked automatically — a silent pick
    would put the reading on the wrong rail and change the diagnosis.
    """
    mentions: List[Tuple[str, int, int]] = []
    by_span: Dict[Tuple[int, int], List[str]] = {}
    for name in extra_rails or []:
        nm = str(name).strip().lower()
        if (not nm or nm.isdigit() or nm in ("0", "gnd", "ground",
                                             "earth", "nc")):
            continue
        for m in re.finditer(rf"(?<![\w.-]){re.escape(nm)}(?![\w.-])",
                             " " + low + " "):
            span = (m.start() - 1, m.end() - 1)   # drop the pad space
            mentions.append((str(name).strip(), span[0], span[1]))
            by_span.setdefault(span, []).append(str(name).strip())
    ambiguous = {span: names for span, names in by_span.items()
                 if len(names) > 1}
    return mentions, ambiguous


def parse_measurements(text: str,
                       extra_rails: List[str] = None) -> List[Dict[str, Any]]:
    """Extract measurements from natural English speech.

    Handles explicit values ("19.4V", "nineteen volts"), value-before-rail
    order ("19v input" -> VIN=19), dead-rail wording ("vcore is dead" ->
    0), and resistance phrasing ("resistance to ground on 3.3, 4 ohms").
    Returns [{'rail','value','unit','kind','raw'}].

    v1.1.13: ``extra_rails`` — net names of the case's ATTACHED circuit
    (netlist or boardview). A sentence like "CUSTOM_RAIL is 2 volts"
    names a rail the model actually carries; without this the mention
    finder only knew the built-in alias families, the sentence parsed as
    NO measurement, while the explicit `rail check CUSTOM_RAIL 2`
    accepted the same rail (round-8 audit).

    v1.1.14 (round-9 audit): the FULL name wins over a partial match
    ("VIN-SENSE" never registers to VIN) — candidates from built-in
    aliases and case nets are merged longest-span-first.

    v1.1.15 (round-10 audit): AMBIGUOUS case-net mentions (one span
    matching more than one net) are dropped from the measurement list —
    the caller (``reply``) surfaces them for explicit confirmation
    instead of recording a guess. Persian input returns [] unchanged.
    """
    if has_persian(text):
        return []            # language gate — never interpreted (v1.1.15)
    norm = normalize_text(text)
    if not norm:
        return []
    out: List[Dict[str, Any]] = []
    low = norm.lower()

    rail_mentions = [rm for rm in _dedupe_family(_find_rail_mentions(norm))
                     if rm[0] != "R_GND"]
    ambiguous_spans: Dict[Tuple[int, int], List[str]] = {}
    if extra_rails:
        net_mentions, ambiguous_spans = _case_net_candidates(low, extra_rails)
        # drop ambiguous spans from the candidate pool entirely
        net_mentions = [m for m in net_mentions
                        if (m[1], m[2]) not in ambiguous_spans]
        cand = list(rail_mentions) + net_mentions
        cand.sort(key=lambda x: (-(x[2] - x[1]), x[1]))
        kept: List[Tuple[str, int, int]] = []
        for canon, s, e in cand:
            if any(s < k2 and k1 < e for k1, k2 in
                   ((k[1], k[2]) for k in kept)):
                continue   # overlaps an already-kept LONGER mention
            kept.append((canon, s, e))
        rail_mentions = sorted(kept, key=lambda x: x[1])
    rgnd = _rgnd_position(low)

    def _nums_in(s: str) -> List[Tuple[float, str, str]]:
        # Mask component designators (Q12, U33, C5, ...), hex codes (0x42),
        # and alphanumeric error/device codes (PNP0C50, ACPI ids, T480) so
        # their digits are never read as measurements.
        s = re.sub(r"\b[QURCDLFJYTPBKM]\d{1,3}\b", " _COMP_ ", s)
        s = re.sub(r"\b0x[0-9A-Fa-f]{2,4}\b", " _HEX_ ", s)
        s = re.sub(r"\b[A-Z]{2,}\d[A-Z0-9]*\b", " _CODE_ ", s)
        results = []
        for m in re.finditer(r"-?\d+(?:\.\d+)?", s):
            results.append((float(m.group(0)), m.group(0), "digits"))
        toks = s.split(" ")
        i = 0
        while i < len(toks):
            v, used = _word_number(toks, i)
            if v is not None and used:
                results.append((v, " ".join(toks[i:i + used]), "words"))
                i += used
            else:
                i += 1
        return results

    # Track char-spans of numbers already consumed by an earlier rail, so a
    # value is never stolen by a later mention's backward window.
    consumed: List[Tuple[int, int]] = []

    def _mark_consumed(start: int, end: int) -> None:
        consumed.append((start, end))

    def _overlaps_consumed(start: int, end: int) -> bool:
        return any(s < end and start < e for s, e in consumed)

    for canon, mstart, mend in rail_mentions:
        nxt = [s for _, s, _e in rail_mentions if s > mend]  # next mention's START
        end = nxt[0] if nxt else len(norm)
        window = norm[mend:end]
        # Allow a dictated pause immediately after a rail name, but do
        # not borrow the unit or mode from the following reading. When
        # the clause before the pause carries NO reading at all, the
        # rail was only NAMED there ("plugged the adapter, 19 volts came
        # up") — then a reading in the next clause, tied to a unit or
        # dead wording, belongs to this rail and the window is extended
        # to cover it.
        leading = len(window) - len(window.lstrip(" ,;"))
        wsegs = re.split(r"[,;!?]|\.(?=\s|$)", window[leading:])
        if (len(wsegs) > 1 and not _clause_has_reading(wsegs[0])
                and _clause_has_reading(wsegs[1])):
            window = (window[:leading] + wsegs[0] + ", " + wsegs[1])
        else:
            window = window[:leading] + wsegs[0]

        # Dead-rail wording may sit before OR after the mention
        # ("nothing on vcore" / "vcore is dead"). When checking BEFORE,
        # only look at the tail clause (after the last sentence boundary)
        # so a dead word belonging to a previous rail's clause ("... zero.
        # resistance to ground on 3.3 ...") does not bleed across
        # sentences.
        pre_full = norm[max(0, mstart - 25):mstart]
        _bound = max(pre_full.rfind("."), pre_full.rfind("!"),
                     pre_full.rfind("?"), pre_full.rfind(";"),
                     pre_full.rfind(":"), pre_full.rfind("\n"))
        pre_tail = pre_full[_bound + 1:] if _bound >= 0 else pre_full
        dead_before = _dead_in(pre_tail)

        # Value sitting just before the mention: "19v input" /
        # "nineteen volts on the adapter". The backward window stops at
        # the previous mention's end AND skips numbers already consumed.
        prev_end = max(0, *(p for _, _, p in rail_mentions if p < mstart)) \
            if any(p < mstart for _, _, p in rail_mentions) else 0
        pre_val = None
        pre_val_pos = mstart
        pre_start = max(prev_end, mstart - 25)
        pre = norm[pre_start:mstart]
        pm = re.search(r"(\d+(?:\.\d+)?)\s*(?:volt|volts?|v|amp|amps?|a)?\s*$",
                       pre, re.IGNORECASE)
        if pm:
            pre_val = float(pm.group(1))
            # span start of the value inside ``norm``
            pre_val_pos = pre_start + pm.start(1)
        else:
            wv = _pre_word_number(pre)
            if wv is not None:
                phrase, val = wv
                pre_val = val
                off = pre.rfind(phrase)
                pre_val_pos = pre_start + (off if off >= 0 else 0)
        if pre_val is not None and _overlaps_consumed(pre_val_pos, mstart):
            pre_val = None  # already used by the previous rail
        if dead_before and pre_val is None:
            # "nothing on vcore" — dead word directly before the mention
            out.append({"rail": canon, "value": 0.0, "unit": "V",
                        "kind": "voltage", "raw": "dead wording (before)"})
            continue

        nums = _nums_in(window)

        # Measurement-kind modifier (nearest rail within the clause wins):
        #   diode-test phrasing → kind "diode" (a forward VOLTAGE drop,
        #     taken power-off; never ohms, never a working rail voltage);
        #   resistance phrasing → kind "resistance";
        #   default → "voltage". Diode wins over resistance when both
        # appear (a "diode mode" mention is the meter setting, not an
        # ohms reading).
        pre_clause = re.split(r"[,;!?]|\.(?=\s)", norm[prev_end:mstart])[-1]
        context = pre_clause + " " + window
        kind = "diode" if _diode_position(context.lower()) is not None else (
            "resistance" if _rgnd_position(context.lower()) is not None else "voltage")
        unit = _unit_from_context(window, "")

        if pre_val is not None:
            # "5v standby zero": the value BEFORE is the rail rating; a
            # dead word after the mention means the reading is 0.
            if _dead_in(window) and kind == "voltage":
                out.append({"rail": canon, "value": 0.0, "unit": "V",
                            "kind": "voltage", "raw": "dead wording"})
                continue
            v, raw = pre_val, "value-before"
            _mark_consumed(pre_val_pos, mstart)
        elif nums:
            v, raw, _ = nums[0]
            # mark the consumed value span inside the window so a later
            # mention's backward window can't steal it
            win_off = window.find(str(raw))
            if win_off >= 0:
                _mark_consumed(mend + win_off, mend + win_off + len(str(raw)))
        else:
            if _dead_in(window) or (kind == "diode" and _ol_in(window)):
                if kind == "diode":
                    # OL in diode mode = no conduction in this direction
                    out.append({"rail": canon, "value": None, "unit": "V",
                                "kind": "diode", "raw": "OL (open)"})
                else:
                    out.append({"rail": canon, "value": 0.0,
                                "unit": "ohm" if kind == "resistance" else "V",
                                "kind": kind, "raw": "dead wording"})
            continue

        # The explicit suffix of THIS number takes precedence over a
        # nearby resistance keyword. Diode drops remain volts, not ohms.
        value_text = pre if pre_val is not None else window
        suffix = re.search(r"(?<![\w.])[-+]?\d+(?:\.\d+)?\s*(kilo\s*ohms?|[km]?ohms?|[kM]?Ω|volts?|v|ma|amps?|a)(?!\w)", value_text, re.I)
        if suffix:
            mode = suffix.group(1).lower()
            if mode in ("volt", "volts", "v"):
                if kind != "diode":
                    kind = "voltage"
                unit = "V"
            elif mode in ("ma", "a", "amp", "amps"):
                kind, unit = "current", "A"
                if mode == "ma":
                    v /= 1000
            else:
                if kind == "diode":
                    continue  # incompatible mode and unit — do not log it
                kind, unit = "resistance", "ohm"
                if mode.startswith("k"):
                    v *= 1000
                elif mode.startswith("m"):
                    v *= 1e6
        if kind == "diode":
            unit = "V"
        if kind == "resistance":
            unit = "ohm"
        elif unit == "ohm":
            kind = "resistance"
        out.append({"rail": canon, "value": v,
                    "unit": unit or ("V" if kind != "resistance" else "ohm"),
                    "kind": kind, "raw": raw})

    # Bare resistance with no rail named: "resistance to ground, 4 ohms"
    if rgnd is not None and not rail_mentions:
        nums = _nums_in(norm[rgnd:])
        if nums:
            v, raw, _ = nums[0]
            out.append({"rail": "R_GND", "value": v, "unit": "ohm",
                        "kind": "resistance", "raw": raw})

    # Dedupe by (rail, kind), keep first.
    seen = set()
    uniq = []
    for m in out:
        key = (m["rail"], m["kind"])
        if key not in seen:
            seen.add(key)
            uniq.append(m)
    return uniq


def parse_observations(text: str) -> List[str]:
    """Canonical observations from natural English speech."""
    if has_persian(text):
        return []            # language gate — never interpreted (v1.1.15)
    norm = normalize_text(text).lower()
    obs = []
    for canon, phrases in _OBSERVATION_MAP:
        if any(p in norm for p in phrases):
            obs.append(canon)
    return obs


def judge_reading(rail: str, value: Optional[float], kind: str,
                  unit: str) -> Dict[str, Any]:
    """Judge: voltage via rail specs, resistance via the user's thresholds,
    diode test by forward-drop ranges (power-off, volts — never ohms).

    v1.1.15 (round-10 audit): a net with no valid reference is reported
    as UNKNOWN — measured value kept, reference kept apart, no invented
    comparison, and no certainty claim.
    """
    if kind == "diode":
        if value is None:
            return {"status": "suspicious",
                    "verdict": (f"diode {rail}→GND = OL — no junction path in "
                                "this direction; check the reverse direction "
                                "and the rail's own diode topology"),
                    "severity": "MEDIUM"}
        if value <= 0.05:
            return {"status": "bad",
                    "verdict": (f"diode {rail}→GND = {value} V — ~0 V drop "
                                "means a dead short to ground, not a junction"),
                    "severity": "CRITICAL"}
        if value <= 0.9:
            return {"status": "good",
                    "verdict": (f"diode {rail}→GND = {value} V — normal "
                                "junction drop (silicon 0.4–0.7 V; body/"
                                "protection diodes vary)"),
                    "severity": "NONE"}
        if value <= 1.5:
            return {"status": "suspicious",
                    "verdict": (f"diode {rail}→GND = {value} V — high drop; "
                                "possible high-side junction or early open"),
                    "severity": "MEDIUM"}
        return {"status": "suspicious",
                "verdict": (f"diode {rail}→GND = {value} V — near-open "
                            "(a healthy rail usually clamps below ~0.9 V)"),
                "severity": "MEDIUM"}
    if kind == "current":
        return {"status": "unknown", "verdict": f"{rail} = {value:g} A — use rail check against the matching injection", "severity": "NONE"}
    if kind == "resistance":
        cls = BK.classify_resistance(value)
        status = ("bad" if cls["severity"] in ("CRITICAL", "HIGH")
                  else "suspicious" if cls["severity"] == "MEDIUM" else "good")
        return {"status": status,
                "verdict": f"R-to-GND {rail} = {value} ohm — {cls['status']} ({cls['note']})",
                "severity": cls["severity"]}
    j = BK.judge(rail, value)
    if j["status"] != "unknown":
        return {"status": j["status"], "verdict": j["verdict"],
                "severity": "HIGH" if j["status"] == "bad" else "NONE"}
    # Unknown reference: keep MEASURED, REFERENCE and ASSUMPTION apart.
    return {"status": "unknown",
            "verdict": (f"{rail} = {value}{unit} — Unknown: no valid "
                        "reference for this net on this board. Recorded as "
                        "measured; attach a spec/datasheet or a healthy-board "
                        "reading to compare."),
            "severity": "NONE"}


# ---------------------------------------------------------------------------
# 3. Reply generation
# ---------------------------------------------------------------------------
def _case_net_names(case_id: int) -> List[str]:
    """v1.1.13: net names of the circuit attached to THIS case (netlist
    or boardview), in attachment order — the rails the technician can
    actually name in free speech ("CUSTOM_RAIL is 2 volts"). Guarded so
    a failure never breaks a conversation turn."""
    try:
        from . import board_assist as BA
        b = BA.bundle(case_id)
        if not b:
            return []
        nets: List[str] = []
        for c in b["board"].get("components", []):
            for p in c.get("pads", []):
                n = str(p.get("net") or "").strip()
                if n and n not in nets:
                    nets.append(n)
        return nets[:300]
    except Exception:
        return []


# Heuristic: "<name> is/equals <number>" — a reading the assistant could
# NOT register (unknown rail). Used to tell the user what was skipped
# instead of a generic "no number found" (round-10 audit).
_UNREGISTERED_RX = re.compile(
    r"(?<![\w.-])([A-Za-z][\w#+.-]{1,30})\s*(?:is|=|reads? at)\s*-?\d",
    re.IGNORECASE)


def reply(case_id: int, text: str) -> Tuple[str, Dict[str, Any]]:
    """One conversational turn. Returns (reply_text, info_dict).

    v1.1.15 (round-10 audit): English/Latin only — Persian input gets an
    English refusal and nothing is recorded; ambiguous net names are
    never auto-resolved (confirmation asked); cause ranking is presented
    as a heuristic WITHOUT a percentage.
    """
    from . import measurements as M
    from . import sessions
    from .engines import fault_discovery as FD

    # v1.1: board-aware commands run first (where U47 / rail +3VALW /
    # rail inject +3V3 3.3 / rail check +5V 4.2ohm / net CHIP_PU …).
    try:
        from . import board_assist as BA
        hooked = BA.chat_hook(case_id, text)
        if hooked is not None:
            return hooked, {"board_command": True}
    except Exception:
        pass

    # Language gate: refuse BEFORE any interpretation (v1.1.15).
    if has_persian(text):
        return PERSIAN_NOT_SUPPORTED, {"recorded": [], "judged": [],
                                       "observations": [],
                                       "persian_refused": True}

    nets = _case_net_names(case_id)
    norm = normalize_text(text)
    meas = parse_measurements(text, extra_rails=nets)
    obs = parse_observations(text)
    # v1.1.15: ambiguous case-net spans — ask, never guess.
    _, ambiguous = _case_net_candidates(norm.lower(), nets) if nets else ([], {})

    recorded: List[Dict[str, Any]] = []
    judged: List[Dict[str, Any]] = []
    for m in meas:
        if m["kind"] == "voltage":
            rail_name = m["rail"]
        elif m["kind"] == "diode":
            rail_name = f"DIODE_{m['rail']}"
        elif m["kind"] == "current":
            rail_name = f"CURRENT_{m['rail']}"
        else:
            rail_name = f"R_GND_{m['rail']}"
        try:
            M.add(case_id, {"name": rail_name, "value": m["value"],
                            "unit": m["unit"], "point": ""})
        except Exception:
            pass
        j = judge_reading(m["rail"], m["value"], m["kind"], m["unit"])
        judged.append({**j, "rail": m["rail"], "value": m["value"]})
        recorded.append(m)
    for o in obs:
        try:
            if o not in (sessions.symptoms(case_id) or []):
                sessions.add_symptom(case_id, o)
        except Exception:
            pass

    # Fault-tree inference (user's Bayesian algorithm, merged engine),
    # refined with ALL recorded evidence of the case (not just this turn),
    # so an earlier "VIN OK" keeps demoting "No VIN" in later turns.
    all_symptoms: List[str] = []
    try:
        all_symptoms = sessions.symptoms(case_id) or []
    except Exception:
        pass
    bad_rails: List[str] = []
    good_rails: List[str] = []
    try:
        from . import measurements as _M
        for m in _M.list_for(case_id) or []:
            if m.name.startswith("CURRENT_"):
                continue  # current needs a same-condition injection reference
            if m.name.startswith("DIODE_"):
                m_kind = "diode"
            elif m.name.startswith("R_GND"):
                m_kind = "resistance"
            else:
                m_kind = "voltage"
            j = judge_reading(m.name.replace("DIODE_", "").replace("R_GND_", ""),
                              m.value, m_kind, getattr(m, "unit", "") or "")
            if j["status"] == "bad":
                bad_rails.append(m.name.replace("R_GND_", "")
                                 .replace("DIODE_", ""))
            elif j["status"] == "good":
                good_rails.append(m.name.replace("R_GND_", "")
                                  .replace("DIODE_", ""))
    except Exception:
        pass
    # this turn's fresh judgments take precedence (already recorded above)
    for j in judged:
        r = j["rail"]
        if j["status"] == "bad" and r not in bad_rails:
            bad_rails.append(r)
        elif j["status"] == "good" and r not in good_rails:
            good_rails.append(r)
    try:
        fd_result = FD.infer_root_cause(all_symptoms, bad_rails, good_rails)
    except Exception:
        fd_result = {}

    lines: List[str] = []

    if recorded:
        lines.append("Got it — here's what I captured:")
        for j in judged:
            mark = {"good": "OK ", "bad": "BAD", "suspicious": "?! ",
                    "unknown": "?  "}.get(j["status"], "?  ")
            lines.append(f"  [{mark}] {j['verdict']}")
    elif obs:
        pass  # symptoms-only turn; fall through to next-step advice
    else:
        skipped = _UNREGISTERED_RX.search(norm)
        if skipped:
            lines.append(f"Not recorded: '{skipped.group(1)}' is not a "
                         "known rail and not a net on this board's attached "
                         "circuit.")
            lines.append("Type 'rail list' to see the nets the board "
                         "actually carries, then name one exactly.")
        else:
            lines.append("Noted, but I couldn't find a number in that.")
            lines.append('Try: "adapter 19V, 5V standby is zero" or '
                         '"resistance to ground on 3v3 is 4 ohms"')

    # v1.1.15 (round-10): ambiguous net names — ask for confirmation,
    # never pick the closest one automatically.
    for _span, names in sorted(ambiguous.items()):
        uniq_names = sorted(set(names))
        lines.append(f"AMBIGUOUS NET '{norm[_span[0]:_span[1]]}' — matches "
                     f"{len(uniq_names)} nets: {', '.join(uniq_names)}. "
                     "Nothing recorded for it; name the net exactly "
                     "(spelling and case) to record the reading.")

    if obs:
        lines.append("Symptoms: " + ", ".join(obs))

    if fd_result.get("status") == "PROBABLE_CAUSES_FOUND":
        top = fd_result["top_cause"]
        # v1.1.15 (round-10 audit): the ranking is a heuristic over the
        # recorded evidence — it is NOT a calibrated probability, so no
        # percentage is shown. State it as a candidate cause + how to
        # confirm/refute it.
        lines.append(f"Candidate cause (heuristic ranking of the recorded "
                     f"evidence — not a probability): {top['cause']}")
        lines.append(f"Next step: {top['confirmatory_test']}")
    elif recorded or obs:
        try:
            sel = ES.select_for_case(case_id)
            tree = BK.decision_tree(sel.get("category", "unknown"))
            if tree:
                lines.append(f"Next: {tree[0]['next']}")
        except Exception:
            pass

    lines.append("Press d for the full diagnosis.")
    # v1.1: if a boardview is attached, ground the answer in the real board
    # (which converter feeds this rail on THIS board).
    try:
        from . import board_assist as BA
        for j in judged[:2]:
            extra = BA.enrich(case_id, j["rail"])
            if extra:
                lines.append(extra)
                break
    except Exception:
        pass
    return "\n".join(lines), {"recorded": recorded, "judged": judged,
                              "observations": obs, "fault_tree": fd_result,
                              "ambiguous_nets": [sorted(set(n)) for n
                                                 in ambiguous.values()]}


# Backwards-compatible API (used by dispatch/tui and older tests).
def handle(case_id: int, text: str) -> Tuple[str, Dict[str, Any]]:
    return reply(case_id, text)


def extract_measurements(text: str) -> List[Dict[str, Any]]:
    return parse_measurements(text)


def extract_observations(text: str) -> List[str]:
    return parse_observations(text)
