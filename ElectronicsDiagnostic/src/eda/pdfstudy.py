"""PDF study — summaries, key points and multiple-choice quizzes (v1.1).

Covers two requirements:

* **Req 5** — take an imported PDF, let the technician pick the page range
  they studied, and generate four-option multiple-choice questions from
  exactly those pages (``pdfquiz make``).
* **Req 6** — review the same PDF and split out its important points and a
  faithful summary (``pdf notes``).

Anti-hallucination policy ("بدون خطا"): everything here is EXTRACTIVE.
Summaries quote sentences from the chosen pages; key points always carry
the page number they came from; every quiz question is built so that the
correct option is a value/term/sentence literally present in the studied
range and each question stores its source page. The generator never
invents facts — distractors are perturbed numbers, other terms from the
same document, or sentences from outside the studied range.

Offline and deterministic: questions are generated with a seeded RNG, so
the same ``make`` command reproduces the same set. No LLM required.
"""
from __future__ import annotations

import json
import random
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from . import database

# ---------------------------------------------------------------------------
# Stopwords (EN + FA) for the summarizer's term scoring
# ---------------------------------------------------------------------------
_STOP = set("""the a an and or of to in on for with is are was were be been it its
this that these those as at by from into if then than so such not no nor but
can may must will shall should would could do does did done has have had you
your we our they their he she his her each other any all more most some when
which who whom whose what where why how also only about above below between
during before after again further once here there both few own same too very
s. e.g i.e etc figure fig table chapter section page note notes example
و در به از که این با را برای است هست بود شدن شود می م یک های بر تا هم یا
اگر اما چون هر چه چه کدام خوب بد خیلی شده بوده دارد دارند داشت بین بعد قبل
همان همین
""".split())

_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫", "01234567890123456789.")

# value + unit pattern (works for English and Latinized units)
# v1.1.13: the tail is a lookahead, not \b — a word boundary can never
# exist after a NON-word unit character, so "50%" never matched at all
# and percentages could not seed a value question (round-8 audit). The
# lookahead keeps the old intent: reject a unit followed by a letter or
# digit ("5 V" inside "5 Volts" still does not match partially).
_NUM_UNIT = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(kV|mV|µV|uV|V|kA|mA|µA|uA|A|kΩ|KΩ|kohm|Mohm|mΩ|uΩ|Ω|"
    r"ohms?|kW|mW|W|MHz|kHz|GHz|Hz|µF|uF|nF|pF|mF|F|µH|uH|mH|H|kWh|Wh|°C|°F|C|"
    r"%|ms|µs|us|ns|s|min|mm|cm|m)(?![A-Za-z0-9])\.?", re.I)
_NUM = re.compile(r"\b\d+(?:[.,]\d+)?\b")
_FA_UNIT_FIX = {"ولت": "V", "امپر": "A", "آمپر": "A", "اوم": "Ω", "اهم": "Ω",
                "وات": "W", "هرتز": "Hz", "میلی": "m", "میکرو": "µ"}

_WORD = re.compile(r"[A-Za-z\u0600-\u06FF][A-Za-z\u0600-\u06FF\-]*")

_TERM_CANDIDATE = re.compile(r"\b[A-Z][A-Za-z]{2,}\b")

_DEF_PAT = re.compile(
    r"(?:\bis\b|\bare\b|\bmeans\b|\brefers to\b|\bdefined as\b|\bknown as\b|"
    r"\bis called\b|\bdenotes\b|\bdescribes\b|"
    r"گفته\s*می.?شود|نامیده\s*می.?شود|عبارت\s*است\s*از|یعنی|تعریف)", re.I)
_WARN_PAT = re.compile(
    r"(?:\bcaution\b|\bwarning\b|\bimportant\b|\bdanger\b|\bnever\b|\bdo not\b|"
    r"\bmust\b|\balways\b|\bnote that\b|"
    r"هشدار|توجه|مهم|خطر|هرگز|نباید|دقت\s*کنید|حتما)", re.I)
_FORMULA_PAT = re.compile(r"[=≈]+")

_SEL_PAT = re.compile(r"(?:which|what|how many|کدام|چه مقدار|چند)", re.I)


# ---------------------------------------------------------------------------
# Page retrieval
# ---------------------------------------------------------------------------

def find_pdf_doc(ref: str) -> Optional[Dict[str, Any]]:
    """Resolve a document by id or by (unique prefix of) file name."""
    if str(ref).isdigit():
        row = database.query_one(
            "SELECT * FROM documents WHERE id=? AND file_type='pdf'", (int(ref),))
        if row:
            return row
    rows = database.query_all(
        "SELECT * FROM documents WHERE file_type='pdf' ORDER BY id")
    ref_l = str(ref).lower()
    matches = [r for r in rows if ref_l in (r["file_name"] or "").lower()]
    return matches[0] if matches else None


def page_texts(doc_id: int, lo: int = 1, hi: int = 10**9) -> List[Tuple[int, str]]:
    """[(page, text)] assembled from the stored chunks, ordered."""
    rows = database.query_all(
        "SELECT page, text FROM document_chunks WHERE document_id=? AND "
        "page IS NOT NULL AND page BETWEEN ? AND ? ORDER BY page, seq",
        (doc_id, lo, hi))
    by_page: Dict[int, str] = {}
    for r in rows:
        page = int(r["page"])
        chunk = r["text"]
        if page not in by_page:
            by_page[page] = chunk
        elif by_page[page][-100:] == chunk[:100] and len(chunk) > 100:
            by_page[page] += chunk[100:]
        else:
            by_page[page] += "\n" + chunk
    return sorted(by_page.items())


# ---------------------------------------------------------------------------
# Text utilities
# ---------------------------------------------------------------------------

def _clean(text: str) -> str:
    t = text.replace("\x0c", " ")
    t = unicodedata.normalize("NFKC", t)
    # v1.1.15 (round-10): Persian digits are NOT translated to ASCII —
    # a Persian page is refused upstream (see _persian_share), and a
    # silent digit conversion is exactly how a wrong quiz answer is born.
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def sentences(text: str) -> List[str]:
    """Multilingual sentence split (Latin '.' '!' '?' + Persian '؟' '؛' '…').

    Decimal points survive because they are not followed by whitespace.
    """
    t = _clean(text)
    if not t:
        return []
    parts = re.split(r"(?<=[.!?؟…؛])\s+(?=\S)", t)
    out = []
    for p in parts:
        p = p.strip()
        # drop page headers/footers and tiny fragments
        if len(p) < 25:
            continue
        out.append(p)
    return out


def _words(text: str) -> List[str]:
    return [w.lower() for w in _WORD.findall(_clean(text))
            if len(w) > 1 and w.lower() not in _STOP and not w.isdigit()]


def _norm(s: str) -> str:
    return _clean(s).lower()


# ---------------------------------------------------------------------------
# Req 6 — extractive summary + key points
# ---------------------------------------------------------------------------

def summarize(pages: List[Tuple[int, str]], n_sentences: int = 8) -> List[Dict[str, Any]]:
    """Top sentences by TF×IDF-ish weight, returned in reading order."""
    sents: List[Tuple[int, int, str]] = []  # (page, idx_in_page, sentence)
    for page, txt in pages:
        for i, s in enumerate(sentences(txt)):
            sents.append((page, i, s))
    if not sents:
        return []
    n_pages = max(1, len(pages))
    # document frequency over the range's sentences
    df: Dict[str, int] = {}
    s_tokens: List[List[str]] = []
    for _p, _i, s in sents:
        toks = set(_words(s))
        s_tokens.append(sorted(toks))
        for t in toks:
            df[t] = df.get(t, 0) + 1
    n_sents = max(1, len(sents))
    scored = []
    for (page, idx, s), toks in zip(sents, s_tokens):
        if not toks:
            continue
        import math
        w = 0.0
        for t in toks:
            tf = 1.0  # presence-based (stable across sentence lengths)
            idf = math.log((n_sents + 1) / (0.5 + df.get(t, 0)))
            w += tf * idf
        score = w / (len(toks) + 4.0)
        if idx == 0:               # first sentence of a page usually topical
            score *= 1.15
        if _NUM_UNIT.search(s) or _NUM.search(s):
            score *= 1.05          # concrete facts slightly preferred
        scored.append((score, page, idx, s))
    scored.sort(key=lambda x: -x[0])
    top = scored[:max(1, n_sentences)]
    top.sort(key=lambda x: (x[1], x[2]))   # back to reading order
    return [{"page": p, "text": s} for _s, p, i2, s in top]


def key_points(pages: List[Tuple[int, str]], per_cat: int = 6,
               exclude: Optional[set] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Categorized important points, every item citing its page.

    ``exclude`` (v1.1.8): normalized[:90] keys already shown elsewhere
    (e.g. the summary) — such sentences are not repeated here."""
    cats: Dict[str, List[Dict[str, Any]]] = {
        "definitions": [], "values": [], "warnings": [],
        "formulas": [], "core": [],
    }
    seen = set()
    placed = set()   # v1.1.7: keys already shown in SOME category
    all_pages = pages
    for page, txt in all_pages:
        for s in sentences(txt):
            key = _norm(s)[:90]
            if key in seen:
                continue
            seen.add(key)
            if exclude and key in exclude:
                continue   # v1.1.8: already quoted in the summary
            item = {"page": page, "text": s}
            # v1.1.7: one sentence, ONE category. The old code appended to
            # EVERY matching category, so a sentence like "a ripple rating
            # is 20 V …" (definition pattern "is" + number) appeared under
            # both DEFINITIONS and VALUES. Priority: warnings > formulas >
            # values > definitions — a safety warning is never demoted and
            # a numbered fact does not vanish into a generic "is" match.
            if _WARN_PAT.search(s):
                cats["warnings"].append(item)
                placed.add(key)
            elif _FORMULA_PAT.search(s) and 8 < len(s) < 130 and "=" in s:
                cats["formulas"].append(item)
                placed.add(key)
            elif _NUM_UNIT.search(s):
                cats["values"].append(item)
                placed.add(key)
            elif _DEF_PAT.search(s):
                cats["definitions"].append(item)
                placed.add(key)
    # core statements: first sentence of each page not already placed in
    # another category (the old check only compared against core itself,
    # duplicating sentences that were already listed under values etc.)
    core_keys: set = set()
    for page, txt in all_pages:
        ss = sentences(txt)
        if ss:
            s0 = ss[0]
            key0 = _norm(s0)[:90]
            if key0 in placed or key0 in core_keys \
                    or (exclude and key0 in exclude):
                continue
            core_keys.add(key0)
            cats["core"].append({"page": page, "text": s0})
    out: Dict[str, List[Dict[str, Any]]] = {}
    for k, items in cats.items():
        out[k] = items[:per_cat]
    return {k: v for k, v in out.items() if v}


def _cat_title(k: str) -> str:
    return {"definitions": "DEFINITIONS", "values": "VALUES & RATINGS",
            "warnings": "WARNINGS / IMPORTANT", "formulas": "FORMULAS",
            "core": "CORE STATEMENTS"}[k]


def render_notes(doc_row: Dict[str, Any], lo: int, hi: int,
                 pages: List[Tuple[int, str]], n_sum: int = 8,
                 per_cat: int = 6) -> str:
    summ = summarize(pages, n_sum)
    # v1.1.8: a sentence quoted in the summary is not repeated in the
    # key-point categories (the notes used to show the same sentence in
    # both sections).
    kps = key_points(pages, per_cat,
                     exclude={_norm(x["text"])[:90] for x in summ})
    # v1.1.12: the quiz pipeline drops value-conflicting sentences; the
    # NOTES must not carry them silently either — flag every summary or
    # key-point sentence the shared conflict scan (unit-normalized)
    # rejects, so the reader knows which numbers are contested (round-7
    # audit: 5 V and 10000 mV both sat in the saved summary, unmarked).
    range_sents = [(p, s) for p, t in pages for s in sentences(t)]
    conflicted = _conflicted_sentences(range_sents) if range_sents else set()

    def _mark(text: str) -> str:
        return ("  ⚠ [contradicted elsewhere in this range]"
                if text in conflicted else "")

    L = [f"PDF STUDY NOTES — {doc_row['file_name']} (pages {lo}–{hi})",
         "═" * 60,
         f"Summary (top {len(summ)} sentences, extractive — quoted from the text):"]
    for s in summ:
        L.append(f"  [p{s['page']}] {s['text']}{_mark(s['text'])}")
    # v1.1.9: an extractive summary can carry two contradictory numeric
    # statements without saying so — surface the conflict when detected.
    conflict = _summary_conflicts(summ)
    if conflict:
        L.append(f"  ⚠ {conflict}")
    for k, items in kps.items():
        L.append("")
        L.append(f"■ {_cat_title(k)}")
        for it in items:
            L.append(f"  [p{it['page']}] {it['text']}{_mark(it['text'])}")
    L.append("")
    meta = doc_row.get("meta") or {}
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except ValueError:
            meta = {}
    missing = max(0, hi - lo + 1 - len(pages))
    if missing:
        L.append(f"Coverage warning: {missing} requested page(s) had no indexed text.")
    ocr = [str(p) for p in meta.get("ocr_pages", []) if lo <= p <= hi] if isinstance(meta, dict) else []
    if ocr:
        L.append("OCR used on p" + ", p".join(ocr) + "; verify numbers and units on the original pages.")
    L.append(f"(source: document #{doc_row['id']} · {len(pages)} indexed pages · "
             "extractive notes; tables, figures and omitted context still need checking)")
    return "\n".join(L)


def save_notes(doc_id: int, lo: int, hi: int, summary_text: str,
               keypoints: Dict[str, List[Dict[str, Any]]]) -> int:
    cur = database.execute(
        "INSERT INTO study_notes(doc_id, page_lo, page_hi, summary, "
        "keypoints_json, created_at) VALUES(?,?,?,?,?,?)",
        (doc_id, lo, hi, summary_text,
         json.dumps(keypoints, ensure_ascii=False), database.now_iso()))
    return int(cur.lastrowid)


# ---------------------------------------------------------------------------
# Req 5 — multiple-choice quiz generation from a page range
# ---------------------------------------------------------------------------
_AVAILABLE_LEXICON = [
    "multivibrator", "superheterodyne", "tyrister", "galvanometer",
    "electrolytic", "ferromagnetic", "isotope", "calorimeter", "pyrometer",
    "synchro", "gyroscope", "manometer", "selsyn", "zener", "avalanche",
    "Schmitt", "Darlington", "Cascode", "astable", "monostable",
    "sawtooth", "hysteresis", "substrate", "passivation", "epitaxial",
]


def _terms_in(text: str, limit: int = 40) -> List[str]:
    """Frequency-ranked technical-looking terms in the text."""
    freq: Dict[str, int] = {}
    for m in _TERM_CANDIDATE.findall(_clean(text)):
        w = m.strip()
        if w.lower() in _STOP or len(w) < 4:
            continue
        freq[w] = freq.get(w, 0) + 1
    # v1.1.15 (round-10): no Persian fallback terms — Persian pages are
    # refused upstream (see _persian_share), never summarized/quizzed.
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
    return [w for w, _f in ranked[:limit]]


def _subject_before(text: str, pos: int, max_words: int = 6) -> str:
    """Up to max_words of context before position ``pos``."""
    left = _clean(text)[:pos].strip(" ,;:—–-\u060C")
    words = left.split()
    frag = words[-max_words:]
    return " ".join(frag) if frag else "the quantity"


def _perturb(value: float, rng: random.Random) -> List[float]:
    # v1.1.13: negative values perturb by MAGNITUDE and keep their sign
    # — the old loop skipped every non-positive candidate, so a signed
    # reading ("-5 V") could never build three distractors (round-8
    # audit). Nothing ever crosses zero. For positive values the
    # candidate list is identical to the old one.
    sign = -1.0 if value < 0 else 1.0
    mag = abs(value)
    cands = [mag * 0.5, mag * 2.0, mag * 1.25, mag * 0.9,
             mag * 0.75, mag * 1.5, mag + max(1.0, mag * 0.1)]
    rng.shuffle(cands)
    out: List[float] = []
    for c in cands:
        c *= sign
        if c * value <= 0:   # zero or the WRONG sign (crossed zero)
            continue
        if all(abs(c - o) / max(o, 1e-9) > 0.02 for o in out + [value]):
            out.append(c)
        if len(out) >= 3:
            break
    return out


def _fmt_num(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:g}"


# v1.1.7: clause boundaries for value questions. Split ONLY at strong
# connectors and never inside a number ("3.3", "1,000"), so the phrase
# that decides the mode/condition («در حالت استندبای», "when in standby")
# stays attached to the value it governs.
_CLAUSE_SPLIT_RX = re.compile(
    r"[،؛!؟?]"
    r"|(?<!\d)[.,](?!\d)"
    r"|\s+(?:ولی|اما|ولیکن|but|while|when|whereas|however)\s+",
    re.I)


def _clause_span(text: str, start: int, end: int) -> Tuple[int, int]:
    """Span of the clause of ``text`` containing the [start:end) match."""
    left = 0
    for mm in _CLAUSE_SPLIT_RX.finditer(text, 0, start):
        left = mm.end()
    mm = _CLAUSE_SPLIT_RX.search(text, end)
    right = mm.start() if mm else len(text)
    return left, right


def _parse_number(num_s: str) -> Optional[float]:
    """Parse a number token, distinguishing a THOUSANDS separator
    ("1,000 mA" → 1000) from a decimal comma ("3,3 V" → 3.3) (v1.1.8).
    "1,000 mA" used to parse as 1.0 and the marked answer was wrong.
    v1.1.9: a group after a LEADING ZERO ("0,125 A") is a decimal comma —
    thousands never start with 0, so "0,125" → 0.125 (it used to become
    125 A)."""
    s = (num_s or "").strip()
    if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", s):
        return float(s.replace(",", ""))
    if re.fullmatch(r"\d+,\d{1,2}", s):
        return float(s.replace(",", "."))
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


# v1.1.8: mode/condition tokens — a value bound to a condition ("در حالت
# عادی", "in standby", "S3", "maximum") may coexist with another value of
# the same quantity bound to a DIFFERENT condition; the same quantity
# under the SAME condition must not.
_COND_TOKEN_RX = re.compile(
    r"حالت|وضعیت|عادی|استندبای|آماده|نرمال|معمول|حداکثر|حداقل"
    r"|mode|state|standby|normal|idle|sleep|suspend|maximum|minimum"
    r"|typical|full.load|no.load|S\d\b|when|while", re.I)
_HEDGE_RX = re.compile(
    r"approx|about|around|roughly", re.I)
# v1.1.15 (round-10): measurement ACT verbs ('measured', 'recorded',
# 'was read as') describe how the value was obtained, not WHICH quantity
# it belongs to — removing them keeps reworded English pairs detectable
# as the same quantity (mirrors the old Persian corpora behavior).
_ACT_RX = re.compile(
    r"measur\w*|record\w*|read\w*|observ\w*|report\w*|obtain\w*"
    r"|logged|noted|seen|found|registr\w*", re.I)


def _condition_key(s: str) -> Optional[Tuple[str, ...]]:
    """Mode/condition tokens of a sentence; None when stated unconditionally."""
    conds = set()
    for m in re.finditer(r"(?:در\s+)?(?:حالت|وضعیت)\s+([\u0600-\u06FF]{2,})", s):
        conds.add("حالت:" + m.group(1).lower())
    for m in re.finditer(r"in\s+(?:the\s+)?([A-Za-z]+)\s*(?:mode|state)", s, re.I):
        conds.add("mode:" + m.group(1).lower())
    for m in re.finditer(
            r"\bS\d\b|\bstandby\b|\bidle\b|\bsuspend\b|\bmaximum\b"
            r"|\bminimum\b|\btypical\b|\bfull.load\b|\bno.load\b"
            r"|استندبای|آماده\s*به\s*کار|حداکثر|حداقل|عادی", s, re.I):
        conds.add(m.group(0).lower().replace(" ", ""))
    return tuple(sorted(conds)) or None


def _quantity_key(s: str, num_start: int) -> str:
    """Head words governing the value (condition/hedge tokens removed) —
    the last two content words before the number."""
    words = _quantity_words(s, num_start)
    return " ".join(words[-2:]) if words else ""


def _quantity_words(s: str, num_start: int) -> List[str]:
    """Content words governing the value, in order (condition/hedge tokens
    and determiners removed)."""
    return [w for w in _words(s[:num_start])
            if not _COND_TOKEN_RX.search(w) and not _HEDGE_RX.search(w)
            and not _ACT_RX.search(w)]


def _same_quantity(wa: List[str], wb: List[str]) -> bool:
    """v1.1.9: do two sentences speak of the SAME quantity? Word ORDER is
    unreliable across rewordings ('ولتاژ ریل اصلی در حالت کاری …' vs
    'در همان حالت کاری، ولتاژ ریل …' — the round-4 audit still slipped a
    5 V / 10 V pair through the exact-key match), so compare SETS: the
    difference must be ONE-SIDED (an extra descriptor on one side only).
    A SYMMETRIC difference is a different quantity — 'ورودی' vs 'خروجی'
    or 'دیجیتال' vs 'آنالوگ' must never merge."""
    sa, sb = set(wa), set(wb)
    if not sa or not sb:
        return False
    if sa == sb:
        return True
    only_a, only_b = sa - sb, sb - sa
    return bool(sa & sb) and (not only_b or not only_a)


def _conds_compatible(ca: Optional[Tuple[str, ...]],
                      cb: Optional[Tuple[str, ...]]) -> bool:
    """v1.1.9: can two condition keys describe the SAME working mode?
    None (unqualified) is compatible with anything — an unqualified value
    beside a qualified one is ambiguous. A subset relation is one mode
    with descriptive filler ('حالت کاری عادی' ≈ 'همان حالت کاری'). A
    symmetric difference ('عادی' vs 'استندبای') means genuinely different
    modes — a mode-qualified pair must survive."""
    if ca is None or cb is None:
        return True
    if ca == cb:
        return True
    sa, sb = set(ca), set(cb)
    return bool(sa <= sb or sb <= sa)


def _opt_value(q: Dict[str, Any]) -> Optional[float]:
    m = re.search(r"[+-]?\d+(?:[.,]\d+)?", q["options"][q["correct"]])
    return _parse_number(m.group(0)) if m else None


def _drop_conflicting_value_questions(questions: List[Dict[str, Any]]) -> None:
    """v1.1.8/1.1.9: when the studied range gives two DIFFERENT values for
    the same quantity under the SAME condition, neither reading may claim
    to be "the" answer — drop EVERY question of that conflict. v1.1.9:
    quantities match by word SETS with a one-sided difference (reworded
    repeats still conflict) and units must be equal; mode-qualified pairs
    (normal vs standby) survive via incompatible conditions."""
    facts = []
    for i, q in enumerate(questions):
        if q.get("kind") == "value" and q.get("_qtyw"):
            v = _opt_value(q)
            if v is not None:
                facts.append((i, list(q["_qtyw"]), q.get("_cond"),
                              q.get("_unit"), v))
    drop = set()
    for a in range(len(facts)):
        for b in range(a + 1, len(facts)):
            ia, ka, ca, ua, va = facts[a]
            ib, kb, cb, ub, vb = facts[b]
            if ua == ub and \
                    abs(va - vb) > 0.005 * max(abs(va), abs(vb)) and \
                    _same_quantity(ka, kb) and _conds_compatible(ca, cb):
                drop.add(ia)
                drop.add(ib)
    if drop:
        questions[:] = [q for i, q in enumerate(questions) if i not in drop]


def _summary_conflicts(summ: List[Dict[str, Any]]) -> Optional[str]:
    """v1.1.9/12: the summary is EXTRACTIVE — when two of its sentences
    state different values for the same quantity under a compatible
    condition, warn instead of silently presenting both as equally good
    facts (the round-4 audit saw contradictory statements with no
    warning). v1.1.12: units are normalized with the SAME _unit_to_base
    the quiz conflict scan uses — 5 V vs 10000 mV is the same
    contradiction (round-7 audit: the raw-token comparison missed it
    and the summary carried both values without a warning)."""
    facts = []
    for s in summ:
        t = s["text"]
        for m in _NUM_UNIT.finditer(t):
            v = _parse_number(m.group(1))
            if v is not None:
                base, mult = _unit_to_base(m.group(2))
                facts.append((s["page"], _quantity_words(t, m.start()),
                              _condition_key(t), base, v * mult))
    for a in range(len(facts)):
        for b in range(a + 1, len(facts)):
            pa, ka, ca, ua, va = facts[a]
            pb, kb, cb, ub, vb = facts[b]
            if ua == ub and abs(va - vb) > 0.005 * max(abs(va), abs(vb)) \
                    and _same_quantity(ka, kb) \
                    and _conds_compatible(ca, cb):
                return (f"the summary mixes CONFLICTING values for the same "
                        f"quantity ({_fmt_num(va)} vs {_fmt_num(vb)} {ua}; "
                        f"p{pa} vs p{pb}) — the source pages remain the "
                        "reference for numbers and conditions.")
    return None


def _make_value_q(rng: random.Random, page: int, s: str) -> Optional[Dict[str, Any]]:
    matches = list(_NUM_UNIT.finditer(s))
    if not matches:
        return None
    m = matches[0]
    num_s, unit = m.group(1), m.group(2)
    # v1.1.8: a thousands separator is not a decimal point — "1,000 mA"
    # used to parse as 1.0 and the marked answer was wrong.
    value = _parse_number(num_s)
    if value is None:
        return None
    # v1.1.13: the SIGN belongs to the answer — "-5 V" used to mask as
    # "-___" while the marked answer was the unsigned "5 V", so the
    # question could not be answered as stated (round-8 audit). A
    # leading minus/en-dash joins the value when it is a SIGN, not a
    # range hyphen: the character before it must not be a digit or a
    # decimal point ("4.75-5.25 V" stays a range, both values stay
    # positive as before).
    vstart = m.start()
    if vstart > 0 and s[vstart - 1] in "-−–":
        k = vstart - 1
        if not (k > 0 and (s[k - 1].isdigit() or s[k - 1] in ".,٫")):
            value = -value
            vstart = k
    # v1.1.7: the stem QUOTES the text with the value masked, instead of
    # the old 6-word subject window. That window could cut away exactly
    # the phrase deciding WHICH mode the value belongs to ("normal" vs
    # "standby"), leaving two values in the text while only one was marked
    # correct — an unanswerable question. Quoting keeps the deciding words
    # in view; long sentences quote just their clause.
    c_left, c_right = _clause_span(s, m.start(), m.end())
    left, right = (c_left, c_right) if len(s[c_left:c_right].split()) > 24 \
        else (0, len(s))
    quoted = (s[left:vstart] + "___" + s[m.end():right]).strip(" ،؛,;:—–-")
    if "___" not in quoted:
        return None
    # v1.1.8: a second value in the SAME unit is acceptable only when it
    # sits in a DIFFERENT clause that carries its own condition token
    # ("3.3 V in S0 … but 0 V in standby"); otherwise one question would
    # mark a single reading as "the" answer while the text states both
    # under one condition — drop the question instead.
    for other in matches:
        if other is m:
            continue
        if not (left <= other.start() and other.end() <= right):
            continue
        if other.group(2) != unit:
            continue
        o_left, o_right = _clause_span(s, other.start(), other.end())
        if o_left != left and _condition_key(s[o_left:o_right]):
            continue
        return None
    distr = _perturb(value, rng)
    if len(distr) < 3:
        return None
    opts = [f"{_fmt_num(value)} {unit}"] + [
        f"{_fmt_num(d)} {unit}" for d in distr]
    order = list(range(4))
    rng.shuffle(order)
    options = [opts[i] for i in order]
    correct = options.index(f"{_fmt_num(value)} {unit}")
    return {"kind": "value",
            "stem": f"Which value fills the blank, exactly as the text "
                    f"states it?  «{quoted}»",
            "options": options, "correct": correct,
            "explain": f"The text states: «{s.strip()}»",
            "source_page": page,
            "_qty": _quantity_key(s, vstart),
            "_qtyw": _quantity_words(s, vstart),
            "_unit": unit,
            "_cond": _condition_key(s)}


def _make_definition_q(rng: random.Random, page: int, s: str,
                       term_pool: List[str]) -> Optional[Dict[str, Any]]:
    m = _DEF_PAT.search(s)
    if not m:
        return None
    subject = _subject_before(s, m.start(), 4).strip()
    if not subject or len(subject) < 3 or len(subject.split()) > 5:
        return None
    predicate = s[m.start():].strip()
    if len(predicate) > 160:
        return None
    distractors = [t for t in term_pool if t.lower() != subject.lower()
                   and t.lower() not in subject.lower()
                   and subject.lower() not in t.lower()][:3]
    if len(distractors) < 3:
        return None
    options = [subject] + distractors
    order = list(range(4))
    rng.shuffle(order)
    options = [options[i] for i in order]
    correct = options.index(subject)
    return {"kind": "definition",
            "stem": f"Fill the blank — «___ {predicate}»  (which term fits?):",
            "options": options, "correct": correct,
            "explain": f"The text defines: «{subject} {predicate}»",
            "source_page": page}


def _mutate_sentence(rng: random.Random, s: str,
                      term_pool: List[str]) -> List[str]:
    """Untrue variants of a STUDIED sentence — the distractors for recall
    questions are built ONLY from the studied range itself (user rule:
    no option may come from unread pages). Numbers are perturbed when
    present; otherwise a technical term from the same range is swapped in.
    Every variant is guaranteed NOT to appear verbatim in the range text."""
    distractors: List[str] = []
    nums = list(_NUM.finditer(s))
    if nums:
        mm = rng.choice(nums)
        v = _parse_number(mm.group(0))   # v1.1.8: thousands-aware
        if v is not None:
            for c in (v * 2, v / 2 if v else None, v * 1.5, v + 1, v * 0.75):
                if c is None or c == v:
                    continue
                s2 = s[:mm.start()] + _fmt_num(c) + s[mm.end():]
                if s2 not in distractors and s2 != s:
                    distractors.append(s2)
                if len(distractors) >= 3:
                    break
    if len(distractors) < 3:
        # word-level mutation: swap one content word for another term
        # that appears in the SAME studied range
        words = s.split()
        idxs = [i for i, w in enumerate(words)
                if len(w) >= 4 and w.isalnum()]
        rng.shuffle(idxs)
        for i in idxs:
            for t in rng.sample(term_pool, k=min(len(term_pool), 8)):
                if t.lower() == words[i].lower():
                    continue
                s2 = " ".join(words[:i] + [t] + words[i + 1:])
                if s2 not in distractors and s2 != s:
                    distractors.append(s2)
                    break
            if len(distractors) >= 3:
                break
    return distractors


def _make_recall_q(rng: random.Random, page: int, s: str,
                   range_text: str,
                   terms: List[str]) -> Optional[Dict[str, Any]]:
    if len(s) < 45 or len(s) > 220:
        return None
    # Distractors come from the SAME studied pages only: mutated (untrue)
    # variants of text from the range — never sentences from pages the
    # user has not read yet (the old generator pulled them from the
    # rest of the document). A variant that happens to appear VERBATIM
    # anywhere in the range is dropped (it would be a second correct
    # answer to a verbatim question).
    def _clean(ds: List[str]) -> List[str]:
        out = []
        for d in ds:
            dn = _norm(d)
            if d == s or dn in seen_norm:
                continue
            seen_norm.add(dn)
            out.append(d)
        return out

    seen_norm: set = {_norm(s)}
    distractors = _clean(_mutate_sentence(rng, s, terms))
    if len(distractors) < 3:
        return None
    # extra verbatim guarantee against the whole range text
    distractors = [d for d in distractors if _norm(d) not in _norm(range_text)]
    if len(distractors) < 3:
        return None
    how = "modified (untrue) variants of sentences from the studied pages"
    correct = s.strip()
    opts = [correct] + distractors
    order = list(range(len(opts)))
    rng.shuffle(order)
    options = [opts[i] for i in order]
    correct_idx = options.index(correct)
    return {"kind": "recall",
            "stem": "Which statement appears VERBATIM in the studied pages?",
            "options": options, "correct": correct_idx,
            "explain": f"Page {page} states: «{correct[:180]}» "
                       f"(wrong options: {how})",
            "source_page": page}


def _make_absent_q(rng: random.Random, page: int,
                   range_text: str) -> Optional[Dict[str, Any]]:
    """'Which term does NOT appear in the studied pages?' — the three
    present options are terms from the studied range; the answer is a
    term guaranteed absent from the STUDIED RANGE (checked against the
    range text itself, so nothing hinges on unread pages)."""
    present = _terms_in(range_text, 60)
    if len(present) < 3:
        return None
    range_norm = _norm(range_text)
    absent_pool = [t for t in _AVAILABLE_LEXICON
                   if t.lower() not in range_norm]
    if not absent_pool:
        return None
    absent = rng.choice(absent_pool)
    picks = rng.sample(present, 3)
    options = picks + [absent]
    order = list(range(4))
    rng.shuffle(order)
    options = [options[i] for i in order]
    correct = options.index(absent)
    return {"kind": "absent",
            "stem": "Which of these terms does NOT appear in the studied pages?",
            "options": options, "correct": correct,
            "explain": f"«{absent}» does not occur in the studied range; "
                       f"the others appear there (p{page} …).",
            "source_page": page}


# v1.1.11: normalize a unit token to (base unit, multiplier) BEFORE the
# conflict scan — the round-6 miss: '5 V' vs '10000 mV' describe the same
# quantity in different units, the raw-token comparison saw different
# units and never flagged the pair. Case is folded, so 'MΩ' (megaohm)
# also reads as milli — an accepted ambiguity of case-insensitive
# matching in repair documents.
_UNIT_BASE: Dict[str, Tuple[str, float]] = {
    "µv": ("V", 1e-6), "uv": ("V", 1e-6), "mv": ("V", 1e-3),
    "v": ("V", 1.0), "kv": ("V", 1e3),
    "µa": ("A", 1e-6), "ua": ("A", 1e-6), "ma": ("A", 1e-3),
    "a": ("A", 1.0), "ka": ("A", 1e3),
    "uω": ("Ω", 1e-6), "mω": ("Ω", 1e-3), "ω": ("Ω", 1.0),
    "ohm": ("Ω", 1.0), "ohms": ("Ω", 1.0),
    "kω": ("Ω", 1e3),
    "mw": ("W", 1e-3), "w": ("W", 1.0), "kw": ("W", 1e3),
    "hz": ("Hz", 1.0), "khz": ("Hz", 1e3), "mhz": ("Hz", 1e6),
    "ghz": ("Hz", 1e9),
    "pf": ("F", 1e-12), "nf": ("F", 1e-9), "µf": ("F", 1e-6),
    "uf": ("F", 1e-6), "mf": ("F", 1e-3), "f": ("F", 1.0),
    "µh": ("H", 1e-6), "uh": ("H", 1e-6), "mh": ("H", 1e-3), "h": ("H", 1.0),
    "ns": ("s", 1e-9), "µs": ("s", 1e-6), "us": ("s", 1e-6),
    "ms": ("s", 1e-3), "s": ("s", 1.0), "min": ("s", 60.0),
    "mm": ("m", 1e-3), "cm": ("m", 1e-2), "m": ("m", 1.0),
    "wh": ("Wh", 1.0), "kwh": ("Wh", 1e3),
    "°c": ("°C", 1.0), "°f": ("°F", 1.0), "%": ("%", 1.0),
}


def _unit_to_base(unit: str) -> Tuple[str, float]:
    """Return (base unit, multiplier) for a matched unit token.
    v1.1.12: the Ω family keeps its PREFIX CASE — the matched group
    preserves the original characters, so 'MΩ'/'Mohm' is MEGA and
    'mΩ'/'mohm' is MILLI (round-7 audit: case-folding made 1 MΩ and
    1 mΩ look equal, so equal values could read as contradictory and
    different values as agreeing). 'KΩ' and 'kΩ' are both kilo in
    repair documents."""
    u = (unit or "").strip()
    if u in ("MΩ", "Mohm", "Mohms"):
        return ("Ω", 1e6)
    if u in ("mΩ", "mohm", "mohms"):
        return ("Ω", 1e-3)
    if u in ("KΩ", "kΩ", "Kohm", "kohm", "Kohms", "kohms"):
        return ("Ω", 1e3)
    ul = u.lower()
    return _UNIT_BASE.get(ul, (ul, 1.0))


def _conflicted_sentences(sents: List[Tuple[int, str]]) -> set:
    """v1.1.10/11: sentence-level value-conflict scan, run BEFORE question
    selection. The question-level drop only ever saw the FIRST value of
    each sentence — a sentence carrying two facts ('جریان … 120mA …
    ولتاژ … 10V') could hide the second value from the guard, leaving the
    other page's contradictory value marked as the one true answer
    (round-5 audit). This reads EVERY value+unit in every sentence.
    v1.1.11: units are normalized first, so '5 V' conflicts with
    '10000 mV' on the same quantity. Returns the raw sentence texts that
    must never feed a value or recall question."""
    facts = []
    for si, (_p, s) in enumerate(sents):
        for m in _NUM_UNIT.finditer(s):
            v = _parse_number(m.group(1))
            if v is not None:
                base, mult = _unit_to_base(m.group(2))
                facts.append((si, _quantity_words(s, m.start()),
                              _condition_key(s), base, v * mult))
    bad = set()
    for a in range(len(facts)):
        for b in range(a + 1, len(facts)):
            ia, ka, ca, ua, va = facts[a]
            ib, kb, cb, ub, vb = facts[b]
            if ia == ib:
                # v1.1.12: a sentence carrying TWO different values of
                # the SAME quantity+unit is multi-valued in itself
                # ('5 V or 10000 mV') — never a single-answer fact
                # (round-7 audit: it still fed a value AND a quote
                # question); it leaves the value and recall pools like
                # any conflict.
                if ua == ub and _same_quantity(ka, kb) \
                        and _conds_compatible(ca, cb) \
                        and abs(va - vb) > 0.005 * max(abs(va), abs(vb)):
                    bad.add(ia)
                continue  # cross-sentence checks below
            if ua == ub and \
                    abs(va - vb) > 0.005 * max(abs(va), abs(vb)) and \
                    _same_quantity(ka, kb) and _conds_compatible(ca, cb):
                bad.add(ia)
                bad.add(ib)
    return {sents[i][1] for i in bad}


_PERSIAN_PAGE_RX = re.compile(r"[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]")


def _persian_share(pages: List[Tuple[int, str]]) -> Tuple[float, List[int]]:
    """(share_of_pages_with_arabic_script, those page numbers).

    v1.1.15 (round-10): a mostly-Persian document, or Persian SELECTED
    pages, are not quizzed/summarized — the module's English-only
    extractors would build an unreliable summary/quiz from half-read
    text (wrong-answer prevention beats partial capability)."""
    hits = [p for p, t in pages if _PERSIAN_PAGE_RX.search(t or "")]
    return (len(hits) / len(pages) if pages else 0.0), hits


def _ocr_suspect_pages(pages: List[Tuple[int, str]]) -> List[int]:
    """Pages whose text looks like bad OCR: very high non-alphanumeric
    garbage ratio or a long run of isolated single characters.

    v1.1.15 (round-10): questions sourced from these pages are dropped —
    an unreadable scan is not a witness for a quiz answer."""
    bad: List[int] = []
    for p, t in pages:
        t = (t or "").strip()
        if not t:
            continue
        letters = sum(ch.isalpha() or ch.isspace() for ch in t)
        singles = len(re.findall(r"\b[A-Za-z]\b", t))
        if letters / len(t) < 0.55 or singles / max(1, len(t.split())) > 0.5:
            bad.append(p)
    return bad


def _has_table_or_figure_dependency(sent: str) -> bool:
    """The sentence explicitly defers to a table/figure/formula that the
    text-only import cannot carry ('see table 3', 'as shown in fig. 2',
    'per the equation below'). A question answered from such a sentence
    depends on unextracted content — v1.1.15 drops it."""
    return bool(re.search(
        r"\b(see|according to|as (?:shown|per)|from|in)\s+"
        r"(table|tab\.|figure|fig\.|graph|chart|diagram|equation|eq\.)"
        r"\s*[0-9ivx]*", sent, re.IGNORECASE))


def make_quiz(doc_row: Dict[str, Any], lo: int, hi: int, n: int = 10,
              seed: str = "") -> Tuple[int, List[Dict[str, Any]]]:
    """Generate and store a quiz set. Returns (set_id, questions).

    v1.1.15 (round-10) quality gates:
    - Persian/mostly-Persian range is refused with the English
      not-supported message (no half-understood quiz).
    - Every question must carry a page citation AND a textual answer
      witness; a question without either is dropped, not stored.
    - Sentences that defer to tables/figures/equations and pages that
      look like unreadable OCR are excluded from every pool — their
      answers cannot be verified against extracted text.
    - If fewer questions than requested can be built, that is ANNOUNCED
      (the caller renders it; the stored n_questions is the real count).
    """
    doc_id = doc_row["id"]
    pages = page_texts(doc_id, lo, hi)
    if not pages:
        raise ValueError("no extracted text in that page range (scanned PDF? "
                         "see the import status / OCR note)")
    from .conversation import PERSIAN_NOT_SUPPORTED
    share, fa_pages = _persian_share(pages)
    if pages and share >= 0.5:
        raise ValueError(
            "selected pages are in Persian, which is not supported in this "
            "version — " + PERSIAN_NOT_SUPPORTED)
    rng = random.Random(seed or f"{doc_id}-{lo}-{hi}-{n}")
    range_text = "\n".join(t for _p, t in pages)
    lo_p, hi_p = pages[0][0], pages[-1][0]
    sents = [(p, s) for p, t in pages for s in sentences(t)]
    if not sents:
        raise ValueError("no sentences found in that range")
    terms = _terms_in(range_text)
    questions: List[Dict[str, Any]] = []
    seen_stems = set()

    amb: Dict[str, float] = {}

    def _push(q: Optional[Dict[str, Any]]) -> None:
        if not q:
            return
        key = _norm(q["stem"])[:80]
        if key in seen_stems or len(set(q["options"])) < 4:
            return
        if q["kind"] == "value":
            # v1.1.7 ambiguity guard: two value questions whose quoted
            # stems differ ONLY in the number are the same question with
            # different answers (the normal-vs-standby failure). Keep one.
            opt = q["options"][q["correct"]]
            vm = re.search(r"\d+(?:[.,]\d+)?", opt)
            qv = float(vm.group(0).replace(",", ".")) if vm else None
            shape = re.sub(r"\d+(?:[.,]\d+)?", "#", _norm(q["stem"]))
            if shape in amb:
                return
            if qv is not None:
                amb[shape] = qv
        seen_stems.add(key)
        questions.append(q)

    # Prefer sourced numeric and definition questions; use recall to fill gaps.
    # Absence is not a reliable fact on partially indexed PDFs.
    # v1.1.10/11: sentences whose values conflict with another sentence in
    # the range are excluded BEFORE selection — an ambiguous pair must
    # never reach the builder, where only one value could be marked
    # correct. v1.1.11: they also leave the RECALL pool — a quote question
    # asserting one side of a contradictory pair is technically 'what the
    # text says' but useless for learning the right value.
    conflicted = _conflicted_sentences(sents)
    # v1.1.15 (round-10): un-sourceable material leaves every pool.
    ocr_pages = set(_ocr_suspect_pages(pages))
    usable = [x for x in sents
             if x[0] not in ocr_pages
             and not _has_table_or_figure_dependency(x[1])]
    val_sents = [x for x in usable
                 if _NUM_UNIT.search(x[1]) and x[1] not in conflicted]
    def_sents = [x for x in usable if _DEF_PAT.search(x[1])]
    rng.shuffle(val_sents)
    rng.shuffle(def_sents)
    rng.shuffle(usable)
    pools = {
        "value": list(val_sents), "definition": list(def_sents),
        "recall": [x for x in usable if x[1] not in conflicted],
    }
    target = max(1, min(int(n), 30))
    while len(questions) < target and any(pools.values()):
        for kind in ("value", "definition", "recall"):
            if len(questions) >= target:
                break
            pool = pools.get(kind) or []
            while pool:
                page, s = pool.pop()
                if kind == "value":
                    q = _make_value_q(rng, page, s)
                elif kind == "definition":
                    q = _make_definition_q(rng, page, s, terms)
                else:
                    q = _make_recall_q(rng, page, s, range_text, terms)
                if q:
                    _push(q)
                    break
    # v1.1.8: same quantity + same condition + different value anywhere in
    # the studied range → the text contradicts itself for that fact; drop
    # EVERY question of the conflict instead of marking one reading as
    # "the" answer. Mode-qualified pairs (normal vs standby) survive.
    _drop_conflicting_value_questions(questions)
    # v1.1.15 (round-10): page citation + answer witness are mandatory —
    # a question that cannot show WHERE its answer comes from is dropped.
    questions = [q for q in questions
                 if q.get("source_page") and q.get("explain")]
    if not questions:
        raise ValueError("could not build any VERIFIABLE question from this "
                         "range — answers need a page citation and a "
                         "textual witness (sparse text, OCR noise, or "
                         "table/figure-only content)")
    # v1.1.15 (round-10): the quiz set row and ALL its questions are
    # ONE transaction — a crash mid-quiz can no longer leave a partial
    # quiz set that the UI would offer as if complete.
    now = database.now_iso()
    with database.transaction():
        cur = database.execute(
            "INSERT INTO quiz_sets(doc_id, title, page_lo, page_hi, n_questions, "
            "generator, created_at) VALUES(?,?,?,?,?,?,?)",
            (doc_id, f"{doc_row['file_name']} p{lo}-{hi}", lo_p, hi_p,
             len(questions), "pdfstudy-v1", now))
        set_id = int(cur.lastrowid)
        for i, q in enumerate(questions):
            database.execute(
                "INSERT INTO quiz_questions(set_id, idx, kind, stem, options_json, "
                "correct_idx, explanation, source_page) VALUES(?,?,?,?,?,?,?,?)",
                (set_id, i, q["kind"], q["stem"],
                 json.dumps(q["options"], ensure_ascii=False),
                 int(q["correct"]), q.get("explain", ""), q.get("source_page")))
    return set_id, questions


def set_rows(set_id: int) -> List[Dict[str, Any]]:
    return database.query_all(
        "SELECT * FROM quiz_questions WHERE set_id=? ORDER BY idx", (set_id,))


def render_question(q: Dict[str, Any], number: int) -> str:
    """Render one question. Accepts BOTH shapes:
    a DB row (options_json / correct_idx / source_page columns) and the
    in-memory dict make_quiz returns (options / correct / source_page) —
    the make command renders the returned questions directly, which used
    to blow up on the missing 'options_json' key while the questions were
    already safely stored."""
    if "options" in q and "options_json" not in q:
        q = {**q, "options_json": json.dumps(q["options"])}
    opts = json.loads(q["options_json"])
    page = q.get("source_page", "?")
    kind = q.get("kind", "?")
    stem = q.get("stem", "")
    L = [f"Q{number}. [{kind}] {stem}   (source: p{page})"]
    for i, o in enumerate(opts, 1):
        L.append(f"    {i}) {o}")
    return "\n".join(L)


def start(set_id: int, *, keep: bool = False) -> str:
    """Open the answering state and render question 1.

    ONE active PDF-quiz session (parallel-workbench rule): opening a new
    set closes any previous PDF-quiz session, so the question on screen
    is always the one `pdfquiz answer` grades — the auditor's repro
    (two sets open, answers landing on the lower set_id) cannot occur.

    The TYPE check happens BEFORE any session state is touched: a lesson
    set id passed to `pdfquiz start` must neither close the open PDF
    session nor reset the lesson's answering state (audit round 4).
    """
    srow = database.query_one("SELECT * FROM quiz_sets WHERE id=?", (set_id,))
    if not srow:
        return f"Quiz set #{set_id} not found. See: pdfquiz list"
    if srow["generator"] == "edu-placement":
        return (f"Quiz set #{set_id} is a placement quiz. Use: edu place "
                "(your open sessions were left untouched)")
    if srow["generator"] == "edu-lesson":
        lkey = str(srow["title"] or "").removeprefix("lesson:")
        return (f"Quiz set #{set_id} is a lesson quiz — it is graded on the"
                f" campus side, not here\n"
                f"  open it with:  edu lesson {lkey}\n"
                f"  (your open sessions were left untouched)")
    qs = set_rows(set_id)
    if not qs:
        return f"Quiz set #{set_id} has no questions."
    if keep:
        state = database.query_one("SELECT cursor FROM quiz_state WHERE set_id=?", (set_id,))
        if state:
            cursor = int(state["cursor"])
            if 0 <= cursor < len(qs):
                return (f"QUIZ SET #{set_id} — resumed\n" + render_question(qs[cursor], cursor + 1)
                        + f"\nAnswer with: pdfquiz answer <1-4> {set_id}")
    prev = [] if keep else database.query_all(
        "SELECT quiz_state.set_id AS sid FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
        "WHERE quiz_sets.generator NOT IN ('edu-lesson', 'edu-placement') "
        "AND quiz_state.set_id != ?", (set_id,))
    closed_note = ""
    if prev:
        database.execute(
            "DELETE FROM quiz_state WHERE set_id IN "
            "(SELECT id FROM quiz_sets WHERE generator NOT IN "
            "('edu-lesson', 'edu-placement') AND id != ?)", (set_id,))
        closed_note = ("\n(ℹ closed the previous open quiz session "
                       + ", ".join(f"#{r['sid']}" for r in prev) + ")")
    database.execute("DELETE FROM quiz_state WHERE set_id=?", (set_id,))
    from . import edu  # local: edu and pdfstudy keep each other at arm's length
    database.execute(
        "INSERT INTO quiz_state(set_id, cursor, correct_count, started_at, "
        "open_seq) VALUES(?,0,0,?,?)",
        (set_id, database.now_iso(), edu.next_open_seq()))
    return (f"QUIZ SET #{set_id} — {srow['title']} "
            f"({len(qs)} questions)\n" + "═" * 60 + "\n" +
            render_question(qs[0], 1) +
            (f"\nAnswer with: pdfquiz answer <1-4> {set_id}   · give up: pdfquiz stop {set_id}"
             if keep else "\nAnswer with:  pdfquiz answer <1-4>   · give up: pdfquiz stop")
            + closed_note)


def answer(choice: int, set_id: Optional[int] = None) -> str:
    """Grade the current question of the open quiz and advance.

    Session-scoped routing (parallel-workbench fix): only PDF-study sets
    are picked up here ('edu-lesson' and 'edu-placement' mark the other
    activities), so neither an open lesson quiz NOR an open placement
    can swallow PDF answers — and this handler can never grade another
    activity's question (v1.1.3: it used to pick up the placement too).
    """
    if not 1 <= choice <= 4:
        return "Choose an answer from 1 to 4."
    st_rows = database.query_all(
        "SELECT quiz_state.* FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
        "WHERE quiz_sets.generator NOT IN ('edu-lesson', 'edu-placement') "
        "ORDER BY quiz_state.set_id")
    if set_id is not None:
        st_rows = [r for r in st_rows if r["set_id"] == set_id]
    if not st_rows:
        return ("No open quiz. Start one:  pdfquiz start <set_id>   "
                "(list: pdfquiz list)")
    if len(st_rows) > 1:
        # legacy / manually built state — never guess between sessions
        return ("Several quiz sessions are open: "
                + ", ".join(f"#{r['set_id']}" for r in st_rows)
                + "\n  use: pdfquiz answer <1-4> <set_id>  ·  pdfquiz resume <set_id>")
    st = st_rows[0]
    set_id = st["set_id"]
    qs = set_rows(set_id)
    i = int(st["cursor"])
    if i >= len(qs):
        return "Quiz already finished — see 'pdfquiz list' for your score."
    q = qs[i]
    opts = json.loads(q["options_json"])
    ok = choice == q["correct_idx"] + 1
    database.execute(
        "INSERT INTO quiz_attempts(set_id, question_id, chosen_idx, correct, "
        "answered_at) VALUES(?,?,?,?,?)",
        (set_id, q["id"], choice - 1, 1 if ok else 0, database.now_iso()))
    L = []
    if ok:
        L.append(f"✔ Correct — p{q['source_page']}: {q['explanation']}")
    else:
        L.append(f"✘ Correct was {q['correct_idx'] + 1}) {opts[q['correct_idx']]} "
                 f"— p{q['source_page']}: {q['explanation']}")
    from . import edu
    if ok:
        edu.award(edu.XP["quiz_question_correct"], "pdf quiz", "quiz", set_id)
    nxt = i + 1
    if nxt < len(qs):
        database.execute(
            "UPDATE quiz_state SET cursor=?, correct_count=correct_count+? "
            "WHERE set_id=?", (nxt, 1 if ok else 0, set_id))
        L.append("")
        L.append(render_question(qs[nxt], nxt + 1))
        return "\n".join(L)
    # finished
    total_ok = int(st["correct_count"]) + (1 if ok else 0)
    database.execute("DELETE FROM quiz_state WHERE set_id=?", (set_id,))
    score = total_ok / max(1, len(qs))
    edu.award(edu.XP["quiz_set_complete"], "pdf quiz set complete", "quiz", set_id)
    if score == 1.0:
        edu.award(edu.XP["lesson_perfect"], "perfect quiz set", "quiz", set_id)
    L.append("")
    L.append(f"SET #{set_id} FINISHED — {total_ok}/{len(qs)} ({score:.0%}) "
             f"+{edu.XP['quiz_set_complete']} XP")
    b = edu.award(0, "quiz check", "quiz", set_id)
    if b["badges"]:
        L.append("🏅 New badge(s): " + ", ".join(
            edu.BADGES[k]["name"] for k in b["badges"]))
    L.append(edu.streak_summary())
    return "\n".join(L)


def list_sets() -> str:
    rows = database.query_all(
        """SELECT s.*, d.file_name,
             (SELECT COUNT(*) FROM quiz_attempts a WHERE a.set_id=s.id) AS att,
             (SELECT COUNT(*) FROM quiz_attempts a WHERE a.set_id=s.id AND a.correct=1) AS ok
           FROM quiz_sets s LEFT JOIN documents d ON d.id = s.doc_id
           ORDER BY s.id DESC LIMIT 20""")
    if not rows:
        return ("No quiz sets yet. Create one:  pdfquiz make <doc> "
                "--pages 10-30 -n 10")
    L = ["QUIZ SETS (latest first)", "═" * 60]
    for r in rows:
        kind = "lesson" if r["generator"] == "edu-lesson" else "pdf"
        L.append(f"  #{r['id']} [{kind}] {r['title']} — {r['n_questions']} q · "
                 f"answered {r['att']} · correct {r['ok']}")
    L.append("\nAnswer an open one:  pdfquiz start <set_id>  → pdfquiz answer <1-4>")
    return "\n".join(L)


def export_markdown(set_id: int) -> str:
    """Write the quiz (with answer key) as Markdown; returns the path."""
    srow = database.query_one("SELECT * FROM quiz_sets WHERE id=?", (set_id,))
    if not srow:
        return f"Quiz set #{set_id} not found."
    qs = set_rows(set_id)
    from . import config
    out_dir = config.app_dir("Reports")
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", srow["title"] or f"quiz{set_id}")
    path = out_dir / f"quiz_{set_id}_{safe[:40]}.md"
    lines = [f"# Quiz #{set_id} — {srow['title']}",
             f"_{len(qs)} questions · pages {srow['page_lo']}–{srow['page_hi']} · "
             f"generated {srow['created_at']}_", ""]
    key_lines = []
    for i, q in enumerate(qs, 1):
        opts = json.loads(q["options_json"])
        lines.append(f"**Q{i}. [{q['kind']}] {q['stem']}**  _(p{q['source_page']})_")
        for j, o in enumerate(opts, 1):
            lines.append(f"- {j}) {o}")
        lines.append("")
        key_lines.append(f"{i}. **{q['correct_idx'] + 1})** "
                         f"{opts[q['correct_idx']]} — {q['explanation']} "
                         f"_(p{q['source_page']})_")
    lines += ["---", "## Answer key", ""] + key_lines
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)
