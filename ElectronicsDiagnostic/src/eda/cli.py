"""Command-line interface for the Electronics Diagnostic Assistant.

Usage::

    ElectronicsDiagnostic.exe            # interactive REPL
    ElectronicsDiagnostic.exe <command>  # one-shot command
    ElectronicsDiagnostic.exe --analyze  # analyze current session

Commands are listed in the ``help`` action. Natural-language input is
also accepted: if a line does not match a known command, the CLI
attempts to interpret it as a symptom, a measurement, or a freeform
question routed to the reasoning engine.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import List, Optional

from . import config
from . import database
from . import sessions
from . import measurements as M
from . import documents as D
from . import retrieval
from . import reasoning
from . import reporting
from . import knowledge_base
from . import llm_engine
from . import safety
from . import llm_backend as LB
from . import orchestrator as ORCH
from . import tool_interface as TI
from . import context_manager as CM
from . import model_registry as MR
from . import registry
from . import taskmgr as TM
from . import edu as EDU
from . import pdfstudy as PS
from . import conversation as CV
from . import board_assist as BA
from .learning_system import LearningSession, ExplanationLevel
from .learning_system import db as LDB
from .learning_system import RepairToLearning


class Session:
    """The currently-open session. Stored as a module-level holder so the
    REPL persists it across commands. ``None`` means no session is open."""
    current: Optional[sessions.Session] = None


# ---- One-shot command handlers ----------------------------------------

def cmd_help(args: List[str]) -> str:
    # The command reference lives in ``registry`` — the single source shared
    # by the CLI, the TUI and the F1 help overlay.
    return registry.cli_help_text()


def cmd_new(args: List[str]) -> str:
    if not args:
        return "Usage: new <title> [board model...]"
    title = args[0]
    board_model = " ".join(args[1:]) if len(args) > 1 else ""
    s = sessions.create(title, board_model)
    Session.current = s
    return (f"Created session #{s.id}: {s.title} ({s.board_model or 'no model'})\n"
            f"Use 'symptom', 'measure', 'analyze' to record data.")


def cmd_open(args: List[str]) -> str:
    if not args:
        rows = sessions.list_sessions()
        if not rows:
            return "No sessions yet. Use 'new <title>' to create one."
        lines = ["Sessions:"]
        for r in rows:
            lines.append(f"  #{r.id}  [{r.status}]  {r.title}  ({r.board_model or ''})  created {r.created_at}")
        lines.append("Use 'open <id>' to open one.")
        return "\n".join(lines)
    try:
        sid = int(args[0])
    except ValueError:
        return f"'{args[0]}' is not a session id."
    s = sessions.get(sid)
    if not s:
        return f"No session with id {sid}."
    Session.current = s
    return f"Opened session #{s.id}: {s.title}"


def cmd_sessions(args: List[str]) -> str:
    rows = sessions.list_sessions(open_only=False)
    if not rows:
        return "No sessions yet. Use 'new <title>' to create one."
    lines = ["Sessions:"]
    for r in rows:
        marker = "*" if (Session.current and r.id == Session.current.id) else " "
        lines.append(f"{marker}#{r.id}  [{r.status}]  {r.title}  ({r.board_model or ''})  created {r.created_at}")
    return "\n".join(lines)


def _require_session() -> Optional[sessions.Session]:
    if Session.current is None:
        print("No active session. Use 'new <title>' or 'open <id>' first.")
        return None
    return Session.current


def cmd_symptom(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    if not args:
        return "Usage: symptom <description>"
    text = " ".join(args)
    sessions.add_symptom(s.id, text)
    return f"Recorded symptom: {text}"


# Persian/Arabic script detection for the structured measurement syntax —
# the structured entry takes LATIN input only (the bilingual chat flow is
# the place for Persian); a Persian measurement line gets guidance, never a
# silent misparse (a Persian diode-mode line was once typed as plain volts).
_PERSIAN_RX = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def _latin_measurement_error(line: str) -> Optional[str]:
    """Guidance (in both languages) when a measurement line mixes in Persian
    script. Latin digits/units keep the parse deterministic — Persian
    decimal separators (٫) and unit words are where misparses began."""
    if not _PERSIAN_RX.search(line):
        return None
    return ("اندازه‌گیری ساختاریافته فقط با حروف لاتین پذیرفته می‌شود.\n"
            "  مثال: measure +3VALW = 3.31V\n"
            "  مقاومت به زمین: measure R_GND_+3VALW = 4ohm\n"
            "  تست دیود (ولت، خاموش): measure DIODE_+3VALW = 0.42V\n"
            "(For mixed Persian chat, describe the reading inside the case "
            "conversation instead — it understands Persian.)")


def cmd_measure(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    if not args:
        return ("Usage: measure <name> = <value>[unit] [@ point]\n"
                "Example: measure VIN = 19.4V @ board input\n"
                "Example: measure resistance_to_ground = 12.4ohm\n"
                "Diode test: measure DIODE_+3VALW = 0.42V  (power-off drop)")
    line = "measure " + " ".join(args)
    fa = _latin_measurement_error(line)
    if fa:
        return fa
    parsed = M.parse_line(line)
    if not parsed:
        return (f"Could not parse: '{line}'\n"
                "Expected: measure NAME = VALUE UNIT [@ point]\n"
                "Diode test (volts, power-off): measure DIODE_+3VALW = 0.42V")
    mid = M.add(s.id, parsed)
    return (f"Recorded measurement #{mid}: {parsed['name']} = "
            f"{parsed.get('value')} {parsed.get('unit','')}".strip())


def cmd_analyze(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    platform = None
    if "--platform" in args:
        try:
            platform_index = args.index("--platform")
            platform = args[platform_index + 1].strip().lower()
        except (ValueError, IndexError):
            return "Usage: analyze [--platform laptop|desktop]"
        if platform not in {"laptop", "desktop"}:
            return "Platform must be 'laptop' or 'desktop'."
    syms = sessions.symptoms(s.id)
    ms = M.list_for(s.id)
    if not syms and not ms:
        return ("No symptoms or measurements yet. Add at least a symptom "
                "(symptom <text>) and one measurement (measure ...) first.")
    analysis = reasoning.analyze(s.id, syms, ms)
    text = analysis.to_text()
    # Optionally paraphrase with the LLM if available.
    para = llm_engine.paraphrase_analysis(text, syms)
    if para:
        text = text + "\n\n--- LLM explanation ---\n" + para
    # Expansion Pack is an independent specialist pass; it never overrides
    # the host's evidence-based reasoning result.
    try:
        import json
        from .orchestrator import run_expansion_pack_sequence
        pack_result, pack_platform, platform_note = run_expansion_pack_sequence(s.id, platform)
        text += "\n\n--- Expansion Pack: power-on sequence (" + pack_platform + ") ---\n"
        if pack_result.ok:
            text += json.dumps(pack_result.value, ensure_ascii=False, indent=2, default=str)
        else:
            error = pack_result.error.to_dict() if pack_result.error else "unknown engine error"
            text += "Not available: " + json.dumps(error, ensure_ascii=False, default=str)
        if platform_note:
            text += "\nPlatform note: " + platform_note
    except Exception as exc:
        text += "\n\n--- Expansion Pack ---\nCould not run: " + str(exc)
    return text


def cmd_next_test(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    syms = sessions.symptoms(s.id)
    ms = M.list_for(s.id)
    analysis = reasoning.analyze(s.id, syms, ms)
    nt = analysis.next_test
    if not nt:
        return "No next test could be derived from the current evidence."
    out = [
        f"Next most informative test: {nt.test}",
        f"  Where: {nt.where_to_measure}",
        f"  Reference: {nt.reference_point}",
        f"  Expected: {nt.expected}",
        f"  Why: {nt.rationale}",
    ]
    if nt.caution:
        out.append(f"  {nt.caution}")
    if nt.needs_document:
        out.append("")
        out.append(nt.needs_document.render_prompt())
    return "\n".join(out)


def cmd_add_file(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    if not args:
        return ("Usage: add-file <path> [path2 ...]  ·  add-file --job "
                "<path> [...]\n"
                "Drag-and-drop the file into the CMD window and press Enter.")
    # v1.1.15 (round-10): 'add-file --job <paths>' imports as a tracked
    # background job (progress per file; cancel before the per-file
    # transaction writes — an abandoned import writes nothing).
    job_mode = args[0] == "--job"
    paths = args[1:] if job_mode else args
    if job_mode and not paths:
        return "Usage: add-file --job <path> [path2 ...]"

    def _import_one(j, raw):
        raw = raw.strip().strip('"').strip("'")
        if not raw:
            return ""
        path = Path(raw)
        try:
            res = D.import_file(path, session_id=s.id,
                                requested_by="user", progress=j)
        except Exception as e:
            return f"  {raw}: FAILED ({e})"
        return (
            f"  {res.file_name}: {res.status} "
            f"({res.file_type}, {res.size_bytes} bytes, "
            f"sha256={res.sha256[:12]}…) — {res.message}")

    if job_mode:
        from . import jobs as _jobs

        def _run(j):
            out = []
            for i, raw in enumerate(paths):
                j.tick(100.0 * i / len(paths), f"importing {raw}")
                out.append(_import_one(j, raw))
            return "Import results:\n" + "\n".join(
                ln for ln in out if ln)

        try:
            job = _jobs.start("import", f"import {len(paths)} file(s)",
                              f"case#{s.id}" if s else "no-case", _run)
        except RuntimeError as e:
            return f" {e}"
        return (f" JOB {job.id} started: import {len(paths)} file(s)\n"
                f"  progress: 'task jobs' · cancel: 'task cancel {job.id}'")
    results = []
    for raw in paths:
        # Drag-and-drop on Windows quotes paths with spaces; shlex handles that,
        # but a user can also paste a bare path. Strip surrounding quotes.
        raw = raw.strip().strip('"').strip("'")
        if not raw:
            continue
        # Handle Windows-style D:\ paths on Linux gracefully.
        path = Path(raw)
        try:
            res = D.import_file(path, session_id=s.id, requested_by="user")
        except Exception as e:
            results.append(f"  {raw}: FAILED ({e})")
            continue
        results.append(
            f"  {res.file_name}: {res.status} "
            f"({res.file_type}, {res.size_bytes} bytes, sha256={res.sha256[:12]}…) "
            f"— {res.message}"
        )
    return "Import results:\n" + "\n".join(results)


def cmd_documents(args: List[str]) -> str:
    s = _require_session()
    if not s:
        # Show all docs in the library when no session is open.
        docs = D.list_documents()
    else:
        docs = D.list_documents(session_id=s.id)
    if not docs:
        return "No documents imported yet. Use 'add-file <path>'."
    lines = ["Documents:"]
    for d in docs:
        lines.append(
            f"  #{d['id']}  {d['file_name']}  ({d['file_type']}, {d['status']}, "
            f"{d['size_bytes']} bytes, sha256={d['sha256'][:12]}…)"
        )
    return "\n".join(lines)


def cmd_search(args: List[str]) -> str:
    if not args:
        return "Usage: search <query>"
    query = " ".join(args)
    res = retrieval.search_all(query, limit=10)
    lines = []
    if res["knowledge"]:
        lines.append("Knowledge base:")
        for r in res["knowledge"][:6]:
            lines.append(f"  - [{r['confidence']}] {r['topic']}: {r['fact']}")
            if r.get("source_title"):
                lines.append(f"      source: {r['source_title']}")
    if res["documents"]:
        lines.append("")
        lines.append("Imported documents:")
        for r in res["documents"][:6]:
            lines.append(f"  - {r['file_name']} p.{r['page']}: {r['snippet'][:120]}")
    if not lines:
        return f"No results for '{query}'."
    return "\n".join(lines)


def cmd_notes(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    if not args:
        return f"Notes for session #{s.id}:\n{s.notes or '(none)'}"
    text = " ".join(args)
    sessions.set_notes(s.id, text)
    return "Note added."


def cmd_report(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    pdf = "--pdf" in args
    md = reporting.save_markdown(s.id)
    lines = [f"Markdown report saved: {md}"]
    if pdf:
        p = reporting.save_pdf(s.id)
        if p:
            lines.append(f"PDF report saved: {p}")
        else:
            lines.append("PDF generation failed (reportlab not available?).")
    return "\n".join(lines)


def cmd_remove_document(args: List[str]) -> str:
    if not args:
        return "Usage: remove-document <id>"
    try:
        did = int(args[0])
    except ValueError:
        return f"'{args[0]}' is not a document id."
    ok = D.remove_document(did)
    return f"Removed document #{did}." if ok else f"No document with id {did}."


def cmd_settings(args: List[str]) -> str:
    eng = llm_engine.get_engine()
    lines = [
        "Settings:",
        f"  app_version: {config.APP_VERSION}",
        f"  app_root: {config.app_root()}",
        f"  db_path: {config.db_path()}",
        "",
        "LLM engine:",
        eng.availability_report(),
        "",
        f"Knowledge facts loaded: {database.count_facts()}",
    ]
    if args and args[0] == "show":
        import json
        lines.append("")
        lines.append(json.dumps(config.load_settings(), indent=2, ensure_ascii=False))
    return "\n".join(lines)


def cmd_exit(args: List[str]) -> str:
    raise EOFError


# ---- Phase 2 engine commands ------------------------------------------

def _json_arg(args: List[str], key: str, default=None):
    """Pull a --key value pair from a token list."""
    if f"--{key}" in args:
        i = args.index(f"--{key}")
        if i + 1 < len(args):
            return args[i + 1]
    return default


def _kv_args(args: List[str]) -> dict:
    """Parse trailing --key value tokens into a dict (values are strings)."""
    out = {}
    i = 0
    while i < len(args):
        tok = args[i]
        if tok.startswith("--") and i + 1 < len(args):
            out[tok[2:]] = args[i + 1]
            i += 2
        else:
            i += 1
    return out


def cmd_engines(args: List[str]) -> str:
    from .engines import base as EB
    names = EB.available()
    lines = ["Engines registered:"]
    for n in names:
        try:
            eng = EB.get(n)
            lines.append(f"  {n:24s} v{eng.version}  {eng.summary[:60]}")
        except Exception as e:
            lines.append(f"  {n:24s} (load failed: {e})")
    return "\n".join(lines)


def cmd_engine(args: List[str]) -> str:
    """engine <name> <method> [--key value ...]"""
    if len(args) < 2:
        return ("Usage: engine <name> <method> [--key value ...]\n"
                "Use 'engines' to list available engines.")
    name, method = args[0], args[1]
    inputs = _kv_args(args[2:])
    # Coerce numeric-looking values.
    coerced = {}
    for k, v in inputs.items():
        try:
            if "." in v or "e" in v.lower():
                coerced[k] = float(v)
            else:
                coerced[k] = int(v)
        except (ValueError, TypeError):
            coerced[k] = v
    from .engines import base as EB
    r = EB.call(name, method, coerced)
    if not r.ok:
        return f"[{name}.{method}] ERROR: {r.error}"
    # Render the value nicely.
    v = r.value
    if isinstance(v, dict):
        import json
        return f"[{name}.{method}] OK\n" + json.dumps(v, indent=2, default=str, ensure_ascii=False)
    return f"[{name}.{method}] OK\n{r.render()}"


def cmd_validate(args: List[str]) -> str:
    """validate <name> <value> <unit> [--lo N --hi N --condition S]"""
    if not args:
        return ("Usage: validate <name> <value> <unit> [--lo N --hi N --condition S]")
    name = args[0]
    if len(args) < 3:
        return "Need: <name> <value> <unit>"
    try:
        value = float(args[1])
    except ValueError:
        return f"'{args[1]}' is not a number"
    unit = args[2]
    kv = _kv_args(args[3:])
    rng = None
    if "lo" in kv and "hi" in kv:
        try:
            rng = {"lo": float(kv["lo"]), "hi": float(kv["hi"]),
                   "source": kv.get("source", "explicit")}
        except ValueError:
            return "lo/hi must be numbers"
    from .engines import base as EB
    inputs = {"name": name, "value": value, "unit": unit,
              "operating_condition": kv.get("condition", "")}
    if rng is not None:
        inputs["range"] = rng
    r = EB.call("measurement_validation", "validate", inputs)
    if not r.ok:
        return f"ERROR: {r.error}"
    import json
    return json.dumps(r.value, indent=2, default=str, ensure_ascii=False)


def cmd_hypotheses(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    from .engines import base as EB
    r = EB.call("hypotheses", "analyze", {"session_id": s.id})
    if not r.ok:
        return f"ERROR: {r.error}"
    out = ["Structured hypotheses (v2):"]
    for h in r.value["hypotheses"]:
        out.append(f"  {h['rank']}. [{h['status']}] {h['description']}")
        out.append(f"     basis: {h['confidence_basis']}")
        if h["supporting"]:
            out.append("     supporting: " + "; ".join(h["supporting"]))
        if h["contradicting"]:
            out.append("     contradicting: " + "; ".join(h["contradicting"]))
        if h["required_evidence"]:
            out.append("     required: " + "; ".join(h["required_evidence"]))
    if r.value["confirmed"]:
        out.append("")
        out.append("CONFIRMED: " + r.value["confirmed"])
    return "\n".join(out)


def cmd_next_best_test(args: List[str]) -> str:
    s = _require_session()
    if not s:
        return ""
    from .engines import base as EB
    r = EB.call("next_best_test", "recommend", {"session_id": s.id})
    if not r.ok:
        return f"No next-best test: {r.error}"
    rec = r.value
    out = [
        f"Next best test: {rec['test']}",
        f"  Where: {rec['where']}",
        f"  Reference: {rec['reference']}",
        f"  Board state: {rec['board_state']}",
        f"  Adapter/battery: {rec['adapter_battery']}",
        f"  Instrument: {rec['instrument']}",
        f"  Expected: {rec['expected']}  (source: {rec['expected_supported_by']})",
        f"  Distinguishes: {', '.join(rec['distinguishes'])}  "
        f"(information gain {rec['information_gain']})",
        f"  Rationale: {rec['rationale']}",
    ]
    if rec["safety_precautions"]:
        out.append(f"  {rec['safety_precautions']}")
    out.append("  Outcomes:")
    for o in rec["outcomes"]:
        out.append(f"    - {o['condition']} -> {o['implication']}")
    return "\n".join(out)


def cmd_sequence(args: List[str]) -> str:
    """sequence [default|list|analyze|get <name>]"""
    from .engines import base as EB
    if not args or args[0] == "default":
        r = EB.call("power_sequence", "default_sequence", {})
        out = ["Default power sequence:"]
        for n in r.value:
            out.append(f"  {n['node_key']:18s} [{n['state']:3s}] "
                       f"deps={n.get('depends_on', [])} nom={n.get('nominal_voltage', '')}")
        return "\n".join(out)
    if args[0] == "list":
        r = EB.call("power_sequence", "list_sequences", {})
        return "\n".join(f"  {s['name']}: {s.get('board_model','')}" for s in r.value["sequences"]) or "(none saved)"
    if args[0] == "analyze":
        s = _require_session()
        if not s:
            return ""
        name = args[1] if len(args) > 1 else "default"
        r = EB.call("power_sequence", "analyze",
                    {"session_id": s.id, "sequence_name": name})
        if not r.ok:
            return f"ERROR: {r.error}"
        import json
        return json.dumps(r.value, indent=2, default=str, ensure_ascii=False)
    if args[0] == "get" and len(args) > 1:
        r = EB.call("power_sequence", "get_sequence", {"name": args[1]})
        import json
        return json.dumps(r.value, indent=2, default=str, ensure_ascii=False)
    return ("Usage: sequence [default|list|analyze [name]|get <name>]")


def cmd_topology(args: List[str]) -> str:
    """topology <add|netlist|on-net|origin|opens|shorts|unsupported> ..."""
    if not args:
        return ("Usage: topology <sub> ...\n"
                "  add <component> <pin> <net> [role]\n"
                "  netlist \"<ASCII netlist>\"\n"
                "  on-net <net>\n"
                "  origin <net>\n"
                "  opens\n"
                "  shorts\n"
                "  unsupported <format>")
    s = _require_session()
    if not s and args[0] not in ("unsupported",):
        return ""
    sub = args[0]
    rest = args[1:]
    from .engines import base as EB
    if sub == "add":
        if len(rest) < 3:
            return "Need: <component> <pin> <net> [role]"
        r = EB.call("topology", "add_node", {
            "session_id": s.id, "component": rest[0], "pin": rest[1],
            "net": rest[2], "role": rest[3] if len(rest) > 3 else "",
        })
        return "Added." if r.ok else f"ERROR: {r.error}"
    if sub == "netlist":
        if not rest:
            return "Need: <ASCII netlist string>"
        r = EB.call("topology", "parse_netlist",
                    {"session_id": s.id, "netlist": " ".join(rest)})
        return f"Added {r.value['added']}, skipped {len(r.value['skipped'])}." if r.ok else f"ERROR: {r.error}"
    if sub == "on-net":
        if not rest:
            return "Need: <net>"
        r = EB.call("topology", "components_on_net",
                    {"session_id": s.id, "net": rest[0]})
        return f"Components on {rest[0]}: {r.value['components']}" if r.ok else f"ERROR: {r.error}"
    if sub == "origin":
        if not rest:
            return "Need: <net>"
        r = EB.call("topology", "rail_origin",
                    {"session_id": s.id, "net": rest[0]})
        return f"Origin of {rest[0]}: {r.value['origin']}" if r.ok else f"ERROR: {r.error}"
    if sub == "opens":
        r = EB.call("topology", "find_opens", {"session_id": s.id})
        return f"Possible opens: {r.value['possible_opens']}" if r.ok else f"ERROR: {r.error}"
    if sub == "shorts":
        r = EB.call("topology", "find_shorts", {"session_id": s.id})
        return f"Possible internal shorts: {r.value['possible_internal_shorts']}" if r.ok else f"ERROR: {r.error}"
    if sub == "unsupported":
        fmt = rest[0] if rest else "unknown"
        r = EB.call("topology", "request_for_unsupported_format", {"format": fmt})
        return r.value["message"]
    return f"Unknown topology sub-command: {sub}"


def cmd_benchmark(args: List[str]) -> str:
    """benchmark [run|--held-out]"""
    from . import benchmark as B
    held = "--held-out" in args
    report = B.run_benchmark(held_out_only=held)
    return B.render_report_text(report)


def cmd_learn(args: List[str]) -> str:
    """learn record <actual_fault> [--replaced C1,C2] [--confirming test] [--outcome fixed] [--unverified]"""
    s = _require_session()
    if not s:
        return ""
    if not args or args[0] != "record":
        return ("Usage: learn record <actual_fault> "
                "[--replaced C1,C2] [--confirming test] [--outcome fixed] [--unverified]")
    kv = _kv_args(args[1:])
    fault = " ".join(a for a in args[1:] if not a.startswith("--"))
    # fault is the remaining non-flag tokens before any --key.
    # Recompute: take tokens after 'record' up to the first --flag.
    fault_tokens = []
    for a in args[1:]:
        if a.startswith("--"):
            break
        fault_tokens.append(a)
    fault = " ".join(fault_tokens)
    if not fault:
        return "actual_fault required"
    replaced = [c for c in (kv.get("replaced", "") or "").split(",") if c]
    confirming = kv.get("confirming", "")
    outcome = kv.get("outcome", "fixed")
    confirmed = "--unverified" not in args
    from . import learning as L
    r = L.record_case(s.id, fault, replaced, confirming, outcome,
                      technician_confirmed=confirmed)
    if not r.get("ok"):
        return f"ERROR: {r.get('error')}"
    return (f"Recorded case (version {r['version']}, "
            f"{'confirmed' if confirmed else 'unverified'}).")


def cmd_db(args: List[str]) -> str:
    """db <integrity|backup|restore|recover|version>"""
    if not args:
        return ("Usage: db <integrity|backup|restore <path>|recover|version>\n"
                "  backup          — SQLite-consistent .zip archive of DB + "
                "Documents/ + Reports/ + settings\n"
                "  restore <path>  — restore from that archive (verified "
                "before reporting success)")
    from . import migrations as M
    if args[0] == "integrity":
        rep = M.integrity_check()
        import json
        return json.dumps(rep, indent=2, default=str, ensure_ascii=False)
    if args[0] == "backup":
        p = M.backup()
        return (f"Backup saved: {p}\n"
                "  (SQLite-consistent copy of the database plus Documents/, "
                "Reports/ and Config state — see 'db restore' to bring it "
                "back)")
    if args[0] == "restore":
        if len(args) < 2:
            return "Usage: db restore <backup.zip>"
        rep = M.restore(args[1].strip().strip('"').strip("'"))
        if rep.get("ok"):
            out = (f"Restored from: {rep['restored_from']}\n"
                   f"  database: {rep['to']} — integrity check OK\n"
                   "  Documents/, Reports/ and Config state restored "
                   "where present in the archive.")
            return out
        return f"Restore FAILED, previous data left untouched: {rep.get('error')}"
    if args[0] == "recover":
        rep = M.recover()
        import json
        return json.dumps(rep, indent=2, default=str, ensure_ascii=False)
    if args[0] == "version":
        return f"Schema version: {M.current_version()}"
    return f"Unknown db sub-command: {args[0]}"


def cmd_exit(args: List[str]) -> str:
    raise EOFError


# The command reference (_HELP_TEXT) lives in eda.registry — the single
# source shared by the CLI, the TUI and the F1 help overlay.



# ---- LLM orchestration + model registry commands (Phase 3) -------------

def cmd_orchestrate(args: List[str]) -> str:
    """orchestrate [--iterations N] [--backend stub|llama_server|llama_cli|cloud|disabled]

    Run the LLM-driven diagnostic orchestrator on the current session.
    The orchestrator assembles the session context, calls specialized
    engines via the tool interface, compares hypotheses, and recommends
    the next test. The deterministic rule engine is always run as a
    cross-check; its output is shown if the LLM backend is unavailable.
    """
    s = _require_session()
    if not s:
        return ""
    syms = sessions.symptoms(s.id)
    ms = M.list_for(s.id)
    if not syms and not ms:
        return ("No symptoms or measurements yet. Add a symptom and a "
                "measurement first, then run orchestrate again.")
    iters = 8
    backend_override = None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--iterations" and i + 1 < len(args):
            try:
                iters = max(1, min(20, int(args[i + 1])))
            except ValueError:
                pass
            i += 2
            continue
        if a == "--backend" and i + 1 < len(args):
            backend_override = args[i + 1]
            i += 2
            continue
        i += 1
    # Build the backend (override or current settings).
    settings = config.load_settings()
    if backend_override:
        settings.setdefault("engine", {})["backend"] = backend_override
        LB.shutdown()  # reset singleton so the new backend is built
    backend = LB.get_backend(settings)
    # StubBackend generates canned/example tool calls. Never execute it
    # as part of a real repair diagnosis, even when explicitly selected
    # in settings or supplied through --backend.
    if isinstance(backend, LB.StubBackend):
        analysis = reasoning.analyze(s.id, syms, ms)
        return (analysis.to_text() +
                "\n\n[LLM skipped: StubBackend is reserved for development/benchmarks. "
                "The deterministic rule engine was used instead.]")
    if not backend.is_available():
        # Rule engine fallback.
        analysis = reasoning.analyze(s.id, syms, ms)
        return (analysis.to_text() + "\n\n[LLM unavailable: "
                + backend.availability_report() + "]")
    orch = ORCH.Orchestrator(settings, backend=backend)
    result = orch.run(s.id, max_iterations=iters)
    return result.to_text()


def cmd_backend(args: List[str]) -> str:
    """backend [show|auto|stub|llama_server|llama_cli|cloud|disabled|stop]"""
    if not args or args[0] == "show":
        b = LB.get_backend()
        return b.availability_report()
    cmd = args[0].strip().lower()
    if cmd == "stop":
        LB.shutdown()
        return "Backend shut down (next call will rebuild it)."
    # Older setting names are accepted as aliases for automatic local discovery.
    cmd = {"llama_cpp": "auto", "llama-cpp": "auto",
           "openai_api": "auto", "openai-api": "auto"}.get(cmd, cmd)
    valid = {"auto", "stub", "llama_server", "llama_cli", "cloud", "disabled"}
    if cmd not in valid:
        return f"Usage: backend [{'|'.join(sorted(valid))}]|show|stop"
    s = config.load_settings()
    s.setdefault("engine", {})["backend"] = cmd
    config.save_settings(s)
    LB.shutdown()
    b = LB.get_backend(s)
    note = ("\nNote: Stub is development/benchmark only; 'orchestrate' will bypass it."
            if cmd == "stub" else "")
    return f"Backend set to '{cmd}'.\n" + b.availability_report() + note


def cmd_models(args: List[str]) -> str:
    """models [list|download <key>|verify <filename>|info <key>]"""
    if not args or args[0] == "list":
        lines = []
        for klass in ("1b-1.5b", "3b-4b", "7b-8b"):
            info = MR.MODEL_CLASSES[klass]
            lines.append(f"== {info['label']} (class '{klass}') ==")
            lines.append(f"  {info['notes']}")
            for m in info["models"]:
                present = (MR.config.app_dir("Models") / m["filename"]).exists()
                mark = "[installed]" if present else "[not downloaded]"
                lines.append(f"  - {m['key']}")
                lines.append(f"      file: {m['filename']}  ~{m['size_gb_approx']} GB  {mark}")
            lines.append("")
        lines.append("Models live in Models/ and are NOT bundled into the EXE.")
        lines.append("Download with: models download <key>  (explicit only)")
        return "\n".join(lines)
    if args[0] == "download" and len(args) > 1:
        # Explicit confirmation prompt; never downloads silently.
        m = MR.find_model(args[1])
        if not m:
            return f"Unknown model key '{args[1]}'. Use 'models list'."
        if m.exists and "--force" not in args:
            return (f"{m.filename} is already present. "
                    "Pass --force to re-download.")
        print(f"Will download: {m.url}")
        print(f"Approx size:   {m.size_gb_approx} GB")
        print(f"Destination:   {m.path}")
        ans = input("Proceed? [y/N] ").strip().lower() if "--yes" not in args else "y"
        if ans not in ("y", "yes"):
            return "Aborted."
        r = MR.download_model(args[1], yes=True)
        if not r["ok"]:
            return f"Download failed: {r['note']}"
        return (f"Downloaded {m.filename}.\n"
                f"  SHA-256: {r['sha256']}\n"
                f"  Size:    {r['size_bytes']} bytes\n"
                f"  Verified: {r['verified']}  ({r['note']})")
    if args[0] == "verify" and len(args) > 1:
        from pathlib import Path
        p = Path(args[1])
        if not p.exists():
            return f"File not found: {p}"
        sha = MR.sha256_file(p)
        return f"SHA-256 of {p.name}:\n  {sha}\n  size: {p.stat().st_size} bytes"
    if args[0] == "info" and len(args) > 1:
        m = MR.find_model(args[1])
        if not m:
            return f"Unknown model key '{args[1]}'."
        import json
        return json.dumps(m.to_dict(), indent=2, ensure_ascii=False)
    if args[0] == "bundle" and len(args) > 1:
        from pathlib import Path
        out = Path(args[1])
        r = MR.export_bundle(out)
        return (f"Bundle written to {r['out_dir']}: "
                f"{r['models']} model(s), {r['engine_files']} engine file(s).")
    if args[0] == "import" and len(args) > 1:
        from pathlib import Path
        r = MR.import_bundle(Path(args[1]))
        if not r["ok"]:
            return f"Import failed: {r.get('note','')}"
        return (f"Imported {r['models_imported']} model(s), "
                f"{r['engine_imported']} engine file(s).")
    return ("Usage: models [list|download <key>|verify <file>|info <key>"
            "|bundle <dir>|import <dir>]")


def cmd_model_settings(args: List[str]) -> str:
    """model-settings [n_ctx N|n_threads N|n_batch N|n_gpu_layers N|
                       temperature F|max_tokens N|server_port N]"""
    if not args:
        eng = MR.runtime_settings()
        lines = ["Current runtime settings:"]
        for k in ("n_ctx", "n_threads", "n_batch", "n_gpu_layers",
                  "temperature", "max_tokens", "server_port", "server_host"):
            lines.append(f"  {k}: {eng.get(k)}")
        lines.append("")
        lines.append("Adjust with: model-settings <key> <value>")
        lines.append("Example: model-settings n_ctx 4096")
        return "\n".join(lines)
    if len(args) < 2:
        return "Usage: model-settings <key> <value>"
    key = args[0]
    valid = {"n_ctx", "n_threads", "n_batch", "n_gpu_layers",
             "temperature", "max_tokens", "timeout_seconds",
             "startup_timeout_seconds", "server_port", "server_host"}
    if key not in valid:
        return f"Unknown setting '{key}'. Valid: {sorted(valid)}"
    try:
        if key in ("temperature",):
            val: object = float(args[1])
        else:
            val = int(args[1])
    except ValueError:
        return f"Invalid value for {key}: {args[1]}"
    MR.set_runtime_settings(**{key: val})
    return f"Set {key} = {val}."


def cmd_model_profile(args: List[str]) -> str:
    """model-profile [name] — show or apply a CPU-only resource profile.

    Profiles (for the 1B–1.5B Q4_K_M class on the 8 GB target):
      low_memory  n_ctx=1024 threads=2 batch=256  (~1.2 GB)
      balanced    n_ctx=2048 threads=4 batch=512  (~1.5–2 GB)  [start here]
      diagnostic  n_ctx=4096 threads=4 batch=512  (~2.2–2.8 GB)

    No profile is claimed optimal; run the hardware validation harness
    on the target to confirm fit. Applying a profile only changes
    settings.engine; it does not reload a running model.
    """
    from . import profiles as PF
    if not args:
        return PF.profile_report()
    name = args[0]
    if name not in PF.list_profiles():
        return (f"Unknown profile '{name}'. Available: "
                + ", ".join(PF.list_profiles()))
    res = PF.apply_profile(name)
    if not res.get("ok"):
        return res.get("error", "could not apply profile")
    lines = [f"Applied profile '{name}'."]
    changed = res.get("changed", {})
    if changed:
        lines.append("Changed:")
        for k, (old, new) in changed.items():
            lines.append(f"  {k}: {old} -> {new}")
    else:
        lines.append("(no values changed; profile was already active)")
    if res.get("warning"):
        lines.append(f"WARNING: {res['warning']}")
    lines.append("")
    lines.append("Restart the model (or relaunch) for the new values to "
                 "take effect on a running server.")
    return "\n".join(lines)



def cmd_ram(args: List[str]) -> str:
    """ram — show resident memory of the running llama-server/CLI."""
    r = MR.ram_usage_mb()
    if not r["running"]:
        return ("No llama-server/llama-cli process is running. "
                "The model is loaded only when the orchestrator is invoked.")
    lines = [f"Running: yes (pid {r['pid']})",
             f"Resident RAM: {r['rss_mb']} MB"]
    if r.get("note"):
        lines.append(f"Note: {r['note']}")
    lines.append("")
    lines.append("Compare against your 8 GB target: leave ~3 GB for the OS.")
    return "\n".join(lines)


def cmd_context(args: List[str]) -> str:
    """context — show the assembled context for the current session."""
    s = _require_session()
    if not s:
        return ""
    ctx = CM.assemble(s.id)
    out = [ctx.text, "",
           f"--- context stats ---",
           f"total tokens: {ctx.total_tokens} / budget {ctx.budget_tokens}",
           f"KB facts included: {len(ctx.kb_facts)}",
           f"measurements omitted (still in DB): {ctx.measurements_omitted}"]
    return "\n".join(out)


def cmd_tools(args: List[str]) -> str:
    """tools — list the tools the orchestrator can call."""
    specs = TI.build_catalog()
    lines = [f"{len(specs)} tools available to the orchestrator:", ""]
    for s in specs:
        arg_strs = []
        for a, meta in s.args.items():
            tag = f"{a}:{meta['type']}" + ("*" if meta["required"] else "")
            arg_strs.append(tag)
        lines.append(f"  {s.name}({', '.join(arg_strs)})")
        lines.append(f"    {s.purpose}")
    return "\n".join(lines)


def cmd_llm_benchmark(args: List[str]) -> str:
    """llm-benchmark [--backends stub,cloud,auto] [--json]

    Run the LLM orchestrator benchmark across the requested backends
    and print a comparison table. The stub backend is the deterministic
    upper-bound reference; cloud is an optional reference model
    (requires the z-ai CLI); auto uses the configured backend.
    """
    import json
    from . import llm_benchmark as LBENCH
    backends = ["stub"]
    want_json = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--backends" and i + 1 < len(args):
            backends = [b.strip() for b in args[i + 1].split(",") if b.strip()]
            i += 2
            continue
        if a == "--json":
            want_json = True
            i += 1
            continue
        i += 1
    reports = []
    for name in backends:
        if name == "stub":
            b = LB.StubBackend()
        elif name == "cloud":
            b = LB.CloudBackend()
        elif name == "auto":
            b = LB.get_backend()
        else:
            # Treat as a settings backend key
            s = config.load_settings()
            s.setdefault("engine", {})["backend"] = name
            b = LB.get_backend(s)
        if not b.is_available():
            reports.append(LBENCH.BackendReport(backend=name,
                                                model=getattr(b, "model", ""),
                                                case_scores=[]))
            continue
        rep = LBENCH.run_backend(b)
        reports.append(rep)
    if want_json:
        return json.dumps([r.to_dict() for r in reports], indent=2,
                          default=str, ensure_ascii=False)
    return LBENCH.render_report(reports)


# ---- Learning subsystem commands (Phase 4) ------------------------------

# Module-level learning session (a single-user REPL). Created lazily on
# first use so importing the CLI has no cost when the user only repairs.
_learning_session: Optional[LearningSession] = None
# A module-level holder for the "current exercise" the user is working
# on, so 'learning exercise' -> 'learning hint'/'learning assess' form a
# short interaction without the user re-typing the exercise id.
_current_exercise_id: Optional[int] = None


def _get_learning_session() -> LearningSession:
    global _learning_session
    if _learning_session is None:
        _learning_session = LearningSession.create()
    return _learning_session


def cmd_learning(args: List[str]) -> str:
    """learning <start|mode|level|profile|skills|progress|review|exercise|
                 hint|explain|assess|case|history> [args...]

    The Engineering Learning & Skill Development subsystem. Distinct from
    the existing 'learn record' command (which records a completed repair
    case). Default explanation level is 'guided' (not full disclosure).
    """
    if not args:
        return _learning_help()
    sub = args[0]
    rest = args[1:]
    handlers = {
        "start": _learning_start, "mode": _learning_mode,
        "level": _learning_level, "profile": _learning_profile,
        "skills": _learning_skills, "progress": _learning_progress,
        "review": _learning_review, "exercise": _learning_exercise,
        "hint": _learning_hint, "explain": _learning_explain,
        "assess": _learning_assess, "case": _learning_case,
        "history": _learning_history, "gaps": _learning_gaps,
        "help": lambda a: _learning_help(),
    }
    if sub in handlers:
        return handlers[sub](rest) or ""
    return f"Unknown learning subcommand '{sub}'.\n" + _learning_help()


def _learning_help() -> str:
    return """learning — Engineering Learning & Skill Development (Phase 4)

Subcommands:
  learning start [ohm_kirchhoff|voltage_divider|mosfet|...]
                                 Start a Socratic learning path on a skill
                                 (asks one focused question at a time).
  learning mode <repair|learning>  Switch between repair and learning mode.
  learning level <hint|guided|full>  Set the default explanation level.
  learning profile               Show the active learning profile.
  learning skills                 List all 16 skill categories + your level.
  learning progress               Summary of mastery across skills.
  learning gaps                   Skills you have not yet reached apprentice on.
  learning review                 Show concepts due for spaced review.
  learning exercise [skill]       Get the next exercise (adaptive pick, or a skill).
  learning hint                   Get a hint for the current exercise.
  learning explain [hint|guided|full]  Show the explanation at a level.
  learning assess <your answer>   Submit your answer to the current exercise.
  learning case <session_id>      Convert a completed repair session into a learning case.
  learning history [skill]        Show assessment history (append-only).

Default level is 'guided' (hint/guided, not full disclosure).
Use 'learning explain full' only when you want the complete solution.
"""


def _learning_start(args: List[str]) -> str:
    sess = _get_learning_session()
    skill = args[0] if args else ""
    if not skill:
        # Pick the skill the user has the lowest mastery on.
        rec = sess.adaptive.recommend_next()
        skill = rec.skill_key
    turn = sess.socratic.start(skill)
    if not turn:
        avail = ", ".join(sess.socratic.available_skills())
        return (f"No Socratic path for '{skill}'. Available: {avail}")
    return (f"[Socratic path: {turn.skill_key}, step {turn.step + 1}/"
            f"{turn.question and '?'} — focus: {turn.focus}]\n{turn.question}")


def _learning_mode(args: List[str]) -> str:
    sess = _get_learning_session()
    if not args:
        return f"Current mode: {sess.mode}\nUse 'learning mode <repair|learning>' to switch."
    mode = args[0]
    try:
        sess.set_mode(mode)
    except ValueError as e:
        return str(e)
    return (f"Mode set to '{mode}'. "
            + ("Diagnostic orchestration is active (the existing flow)."
               if mode == "repair" else
               "Learning mode is active (this subsystem)."))


def _learning_level(args: List[str]) -> str:
    sess = _get_learning_session()
    if not args:
        return (f"Current explanation level: {sess.level}\n"
                "Use 'learning level <hint|guided|full>'. Default is 'guided'.")
    try:
        sess.set_level(args[0])
    except ValueError as e:
        return str(e)
    return f"Explanation level set to '{sess.level}'."


def _learning_profile(args: List[str]) -> str:
    sess = _get_learning_session()
    profs = LDB.list_profiles()
    lines = [f"Active profile: {sess.profile_name} (id {sess.profile_id})",
             f"Mode: {sess.mode}", f"Default level: {sess.level}"]
    lines.append("All profiles:")
    for p in profs:
        lines.append(f"  - id {p['id']}: {p['name']} (level={p['default_level']})")
    return "\n".join(lines)


def _learning_skills(args: List[str]) -> str:
    sess = _get_learning_session()
    skills = sess.skills()
    lines = [f"{'Skill':<28} {'Level':<13} {'Indep':>5} {'Distinct':>8} {'Hints':>5} {'NewCtx':>6}"]
    lines.append("-" * 70)
    for s in skills:
        lines.append(f"{s['label'][:27]:<28} {s['level']:<13} "
                     f"{s['independent']:>5} {s['distinct']:>8} "
                     f"{s['with_hints']:>5} {s['new_context']:>6}")
    lines.append("")
    lines.append("Level: novice<apprentice<practitioner<expert. "
                 "Mastery is evidence-based; viewing does NOT raise it.")
    return "\n".join(lines)


def _learning_progress(args: List[str]) -> str:
    sess = _get_learning_session()
    p = sess.progress()
    lines = ["Learning progress summary:"]
    lines.append(f"  Skills tracked: {p['skills_tracked']}")
    lines.append(f"  novice: {p['novice']}  apprentice: {p['apprentice']}  "
                 f"practitioner: {p['practitioner']}  expert: {p['expert']}")
    lines.append(f"  Total independent solves: {p['total_independent_solves']}")
    lines.append(f"  Total explanation views: {p['total_views']}")
    lines.append("")
    lines.append("Only independent solves (and new-context demonstrations) "
                 "raise mastery. Views and attempts do not.")
    return "\n".join(lines)


def _learning_gaps(args: List[str]) -> str:
    sess = _get_learning_session()
    gaps = sess.adaptive.gaps()
    if not gaps:
        return ("No gaps detected — every skill is at practitioner or "
                "expert. Run 'learning review' for spaced repetition.")
    lines = ["Knowledge gaps (skills below apprentice):"]
    for g in gaps:
        lines.append(f"  - {g['skill_key']}: level={g['level']}, "
                     f"{g['independent_solves']} independent solve(s), "
                     f"{g['distinct_exercises']} distinct. {g['rationale']}")
    return "\n".join(lines)


def _learning_review(args: List[str]) -> str:
    sess = _get_learning_session()
    due = sess.review.due_now()
    if not due:
        upcoming = sess.review.upcoming(within_days=7)
        if not upcoming:
            return ("Nothing due now and nothing scheduled in the next 7 days. "
                    "Solve exercises with 'learning exercise' to build a "
                    "review queue.")
        lines = ["Nothing due now. Upcoming in the next 7 days:"]
        for u in upcoming:
            lines.append(f"  - {u.skill_key} (ex {u.exercise_id}) due {u.due_at}")
        return "\n".join(lines)
    lines = [f"Due now ({len(due)}):"]
    for d in due:
        lines.append(f"  - {d.skill_key} (ex {d.exercise_id}) due {d.due_at} "
                     f"[interval={d.interval_days}d ease={d.ease_factor} "
                     f"reps={d.repetitions}]")
    lines.append("Re-attempt with 'learning exercise <skill>' then 'learning assess'.")
    return "\n".join(lines)


def _learning_exercise(args: List[str]) -> str:
    global _current_exercise_id
    sess = _get_learning_session()
    skill = args[0] if args else None
    rec = sess.adaptive.recommend_next(focus_skill=skill)
    if not rec.exercise_id:
        # Generate one if adaptive had none.
        exs = sess.generator.generate(rec.skill_key, n=1)
        if exs:
            rec.exercise_id = exs[0].id
            rec.exercise_prompt = exs[0].prompt
            rec.exercise_source_kind = exs[0].source_kind
    if not rec.exercise_id:
        return (f"No exercise available for '{rec.skill_key}'. "
                f"Reason: {rec.reason}")
    _current_exercise_id = rec.exercise_id
    ex = sess.generator.get(rec.exercise_id)
    if not ex:
        return f"Exercise {rec.exercise_id} not found."
    out = [f"[Exercise #{ex.id} — skill: {ex.skill_key}, "
           f"difficulty: {ex.difficulty}, source: {ex.source_kind}]",
           ex.prompt, "",
           f"Reason: {rec.reason}", "",
           "Submit your answer with: learning assess <your reasoning + answer>",
           "Get a hint with:   learning hint",
           "See the solution:  learning explain (default level: " + sess.level + ")"]
    return "\n".join(out)


def _learning_hint(args: List[str]) -> str:
    global _current_exercise_id
    if _current_exercise_id is None:
        return ("No active exercise. Use 'learning exercise [skill]' to get one.")
    sess = _get_learning_session()
    ex = sess.generator.get(_current_exercise_id)
    if not ex:
        return f"Exercise {_current_exercise_id} not found."
    return sess.explain(ex.__dict__, level=ExplanationLevel.HINT)


def _learning_explain(args: List[str]) -> str:
    global _current_exercise_id
    if _current_exercise_id is None:
        return ("No active exercise. Use 'learning exercise [skill]' to get one.")
    sess = _get_learning_session()
    ex = sess.generator.get(_current_exercise_id)
    if not ex:
        return f"Exercise {_current_exercise_id} not found."
    level = args[0] if args else None
    if level and level not in ExplanationLevel.ALL:
        return f"Level must be one of {ExplanationLevel.ALL}"
    return sess.explain(ex.__dict__, level=level)


def _learning_assess(args: List[str]) -> str:
    global _current_exercise_id
    if _current_exercise_id is None:
        return ("No active exercise. Use 'learning exercise [skill]' to get one.")
    if not args:
        return ("Usage: learning assess <your reasoning + answer>. "
                "Example: learning assess Using Ohm's law R=V/I, so R=5/2=2.5 ohm")
    sess = _get_learning_session()
    ex = sess.generator.get(_current_exercise_id)
    if not ex:
        return f"Exercise {_current_exercise_id} not found."
    user_text = " ".join(args)
    res = sess.attempt(ex.__dict__, user_text, hints_used=0)
    ev = res["evaluation"]
    out = ["--- Evaluation ---", ev["feedback"], "",
           f"Reasoning score: {ev['reasoning_score']:.2f} / 1.00",
           f"Answer in range: {ev['answer_in_range']}",
           f"Counted as solved independently: {res['solved_independently']}"]
    if ev["issues"]:
        out.append("Issues:")
        for i in ev["issues"]:
            out.append(f"  - {i}")
    # Show updated mastery for this skill.
    m = sess.assessment.mastery(ex.skill_key)
    out.append("")
    out.append(f"Mastery on {ex.skill_key}: {m.level} "
               f"({m.independent_solves} independent, "
               f"{m.distinct_exercises_solved} distinct, "
               f"{m.new_context_demos} new-context). {m.rationale}")
    # v1.1 campus XP: reward a genuinely-solved exercise.
    if ev.get("answer_in_range") or res.get("solved_independently"):
        try:
            b = EDU.award(EDU.XP["exercise_solved"], "exercise solved",
                          "exercise", ex.id)
            out.append(f"Campus: +{EDU.XP['exercise_solved']} XP · "
                       + EDU.streak_summary())
            if b["badges"]:
                out.append("🏅 New badge(s): " + ", ".join(
                    EDU.BADGES[k]["name"] for k in b["badges"]))
        except Exception:
            pass
    return "\n".join(out)


def _learning_case(args: List[str]) -> str:
    if not args:
        return ("Usage: learning case <session_id>. Converts a completed "
                "repair session into a learning case (follow-up exercises).")
    try:
        sid = int(args[0])
    except ValueError:
        return f"session_id must be an integer, got '{args[0]}'"
    sess = _get_learning_session()
    r2l = RepairToLearning(profile_id=sess.profile_id)
    res = r2l.convert(sid, seed=sid)
    if not res.get("ok"):
        return f"ERROR: {res.get('error')}"
    case = res["case"]
    out = ["Converted repair session into a learning case:",
           f"  Board: {case['board_model']}",
           f"  Symptoms: {', '.join(case['symptoms'][:3])}",
           f"  Confirmed: {case['confirmed']} (outcome: {case['outcome']})",
           f"  Root cause: {case['confirmed_root_cause'] or '(unconfirmed — not disclosed)'}",
           f"  Relevant principles: {', '.join(case['relevant_principles'])}",
           f"  Knowledge gaps exposed: {len(case['knowledge_gaps'])}",
           f"  Follow-up exercises generated: {case['exercises_generated']}",
           "",
           "The follow-up exercises are SIMILAR BUT NOT IDENTICAL to the "
           "original case (component labels and values perturbed). The "
           "original solution is hidden; solve them with "
           "'learning exercise <skill>' + 'learning assess'."]
    return "\n".join(out)


def _learning_history(args: List[str]) -> str:
    sess = _get_learning_session()
    skill = args[0] if args else None
    rows = sess.history(skill)
    if not rows:
        return ("No assessment history yet. Solve exercises with "
                "'learning exercise' + 'learning assess' to build it.")
    lines = [f"Assessment history ({'skill=' + skill if skill else 'all skills'}):"]
    for r in rows[:30]:
        lines.append(f"  {r['assessed_at']}  {r['skill_key']:<22} "
                     f"{r['level']:<12} ({r['evidence_type']})")
    lines.append(f"(showing {min(30, len(rows))} of {len(rows)}; append-only)")
    return "\n".join(lines)


# ---- Dispatcher ---------------------------------------------------------

# ---- Phase 5 integration: TUI + case management + datasets ---------------
from . import case_management as case_mgmt
from . import engine_registry as _ER
from . import case_references as _CR
from . import dataset_manager as _DM
from . import integration as _INT
from . import tui as _TUI


def cmd_tui(args: List[str]) -> str:
    """tui — launch the integrated terminal UI."""
    config.ensure_layout()
    database.init_db()
    try:
        from . import knowledge_base as _KB
        _KB.load_builtin()
    except Exception:
        pass
    try:
        _ER.register_pack_shims()
    except Exception:
        pass
    start = args[0] if args else "home"
    _TUI.run(start)
    return ""


def cmd_theme(args: List[str]) -> str:
    """theme [classic|neon|modern] — switch the TUI theme."""
    name = args[0] if args else "classic"
    return _TUI._set_theme(name)


def _case_id_of_active() -> Optional[int]:
    ac = case_mgmt.get_active_case()
    return ac.id if ac else None


def cmd_case(args: List[str]) -> str:
    """case <subcommand> — unified case management.

    subcommands: new <title> | open <id> | list | status <id> <status> |
    device <id> <category|manufacturer|model|board|chipset|cpu>=<val> |
    repair <id> <fault|actions|outcome>=<val> | active [<id>] | history |
    search <query> | boardview [<path>] | detach
    """
    if not args:
        return ("Usage: case new <title> | open <id> | list | status <id> <status> "
                "| device <id> k=v | repair <id> k=v | active [<id>] | history | search <q> "
                "| boardview <path> | netlist <path.cir> | html [out.html] | detach")
    sub = args[0].lower()
    rest = args[1:]
    if sub == "new":
        title = " ".join(rest) or "Untitled case"
        c = case_mgmt.create_case(title)
        case_mgmt.set_active_case(c.id)
        Session.current = sessions.get(c.id)
        return f"Created and activated case #{c.id}: {c.title}"
    if sub == "open":
        if not rest or not rest[0].isdigit():
            return "Usage: case open <id>"
        cid = int(rest[0])
        if case_mgmt.get_case(cid) is None:
            return f"Case #{cid} not found"
        case_mgmt.set_active_case(cid)
        Session.current = sessions.get(cid)
        return f"Activated case #{cid}"
    if sub == "list" or sub == "history":
        cases = case_mgmt.list_cases(include_archived=(sub == "history"))
        if not cases:
            return "(no cases)"
        return "\n".join(f"#{c.id} [{c.case_status}] {c.title} ({c.board_model})"
                         for c in cases)
    if sub == "status":
        if len(rest) < 2 or not rest[0].isdigit():
            return "Usage: case status <id> <status>"
        ok, msg = case_mgmt.set_status(int(rest[0]), rest[1])
        if ok and str(rest[1]).lower() in ("resolved", "repaired", "closed"):
            b = EDU.award(EDU.XP["case_resolved"], "case resolved",
                          "case", int(rest[0]))
            msg += f"  (+{EDU.XP['case_resolved']} XP"
            if b["badges"]:
                msg += " · 🏅 " + ", ".join(EDU.BADGES[k]["name"]
                                            for k in b["badges"])
            msg += ")"
        return msg if ok else f"Refused: {msg}"
    if sub == "device":
        # case device <id> manufacturer=Lenovo model=X1 ...
        if not rest or not rest[0].isdigit():
            return "Usage: case device <id> key=value ..."
        cid = int(rest[0])
        case = case_mgmt.get_case(cid)
        if case is None:
            return f"Case #{cid} not found"
        kv = {}
        for tok in rest[1:]:
            if "=" in tok:
                k, v = tok.split("=", 1)
                kv[k.strip()] = v
        d = case.device
        for k, v in kv.items():
            attr = {"category": "device_category", "board": "board_model"}.get(k, k)
            if hasattr(d, attr):
                setattr(d, attr, v)
        case_mgmt.update_device(cid, d)
        return f"Device updated for case #{cid}"
    if sub == "repair":
        if not rest or not rest[0].isdigit():
            return "Usage: case repair <id> key=value ..."
        cid = int(rest[0])
        case = case_mgmt.get_case(cid)
        if case is None:
            return f"Case #{cid} not found"
        rp = case.repair
        for tok in rest[1:]:
            if "=" in tok:
                k, v = tok.split("=", 1)
                attr = {"fault": "identified_fault", "actions": "repair_actions",
                        "outcome": "outcome"}.get(k, k)
                if hasattr(rp, attr):
                    setattr(rp, attr, v)
        case_mgmt.update_repair(cid, rp)
        return f"Repair record updated for case #{cid}"
    if sub == "active":
        if not rest:
            ac = case_mgmt.get_active_case()
            return f"Active case: #{ac.id} {ac.title} [{ac.case_status}]" if ac else "No active case."
        if rest[0].lower() in ("none", "clear"):
            case_mgmt.set_active_case(None)
            return "Active case cleared."
        if rest[0].isdigit():
            case_mgmt.set_active_case(int(rest[0]))
            return f"Active case set to #{rest[0]}"
        return "Usage: case active [<id>|none]"
    if sub == "boardview":
        if not rest:
            row = BA.active_row(_case_id_of_active())
            if not row:
                return ("No boardview attached. Usage: case boardview "
                        "<path.pcbfix.json>")
            return (f"Attached boardview: {row['path']}\n"
                    f"  title: {row['title']} · parts {row['n_components']} · "
                    f"nets {row['n_nets']}\n"
                    "Try: rail list · rail <name> · where <ref> · net <name>")
        cid = _case_id_of_active()
        if cid is None:
            return "No active case. Open one first: case open <id>"
        return BA.attach(cid, " ".join(rest))
    if sub == "netlist":
        # Same case, second input type: a SPICE deck feeds the SAME rail
        # commands (rail inject / rail check) the boardview does — one
        # pipeline, two input formats.
        cid = _case_id_of_active()
        if not rest:
            row = BA.active_netlist_row(cid) if cid else None
            if not row:
                return ("No netlist attached. Usage: case netlist "
                        "<path.cir|.net|.spice>")
            return (f"Attached netlist: {row['path']}\n"
                    f"  title: {row['title']} · elements {row['n_elements']} · "
                    f"nodes {row['n_nodes']}\n"
                    "Try: rail list · rail inject <node> <volts> · where <ref>")
        if cid is None:
            return "No active case. Open one first: case open <id>"
        if rest[0].lower() in ("detach", "remove"):
            return BA.detach_netlist(cid)
        return BA.attach_netlist(cid, " ".join(rest))
    if sub == "html":
        # v1.1.4: extracted-connections view — interactive board map of the
        # attached boardview/netlist (NOT the device's original schematic)
        cid = _case_id_of_active()
        if cid is None:
            return "No active case. Open one first: case open <id>"
        from . import connections_html as CH
        return CH.render_case_html(cid, rest[0] if rest else None)
    if sub == "detach":
        cid = _case_id_of_active()
        if cid is None:
            return "No active case."
        return BA.detach(cid)
    if sub == "search":
        q = " ".join(rest)
        res = case_mgmt.search_history(q)
        if not res:
            return f"No cases match '{q}'"
        return "\n".join(f"#{c.id} [{c.case_status}] {c.title} → {c.repair.outcome or 'pending'}"
                         for c in res)
    if sub == "report":
        if not rest or not rest[0].isdigit():
            return "Usage: case report <id>"
        from . import reporting as _RP
        p = _RP.save_case_report(int(rest[0]))
        return f"Report saved: {p}"
    return f"Unknown case subcommand: {sub}"


def cmd_dataset(args: List[str]) -> str:
    """dataset <status|index|reindex|manifest> — manage the local dataset."""
    if not args or args[0].lower() == "status":
        st = _DM.status()
        return (f"Dataset directory: {st.directory}\n"
                f"  EDS_DATA_DIR env: {st.ed_data_dir_env or '(not set — default)'}\n"
                f"  sources detected: {st.sources_detected}\n"
                f"  indexed: {st.indexed}   failed: {st.failed}   "
                f"unsupported: {st.unsupported}   duplicates: {st.duplicates}\n"
                f"  last index: {st.last_index_time or '(never)'}")
    sub = args[0].lower()
    if sub == "index":
        m = _DM.index()
        s = m["summary"]
        return (f"Indexed {s['indexed']} of {s['sources_detected']} sources "
                f"(failed {s['failed']}, unsupported {s['unsupported']}, "
                f"duplicates {s['duplicates']}).")
    if sub == "reindex":
        m = _DM.index(force=True)
        s = m["summary"]
        return f"Reindexed: {s['indexed']} of {s['sources_detected']} sources."
    if sub == "manifest":
        m = _DM.manifest()
        return f"Manifest: {m.get('summary', {})}  (generated {m.get('generated_at','(never)')})"
    return "Usage: dataset [status|index|reindex|manifest]"


def cmd_engines_extended(args: List[str]) -> str:
    """integration — run the full engine sequence for the active case."""
    ac = case_mgmt.get_active_case()
    if ac is None:
        return "No active case. Use: case new <title>  or  case open <id>"
    _ER.register_pack_shims()
    summ = _INT.run_diagnostic_sequence(ac.id)
    lines = [f"Diagnostic sequence for case #{ac.id}:",
             f"  steps: {len(summ.steps)}   failed: {summ.failed_engines or 'none'}",
             f"  hypotheses: {len(summ.hypotheses)}"]
    if summ.next_test:
        nt = summ.next_test
        lines.append(f"  next test: {nt.get('test','?')} @ {nt.get('where','?')}")
    lines.append("  rule engine cross-check ran: "
                 + ("yes" if summ.rule_engine_text else "no"))
    return "\n".join(lines)


def cmd_diagnose(args: List[str]) -> str:
    """diagnose [<case id>] — actionable fault diagnosis: likely fault,
    where to check next, expected values, and a decision tree."""
    from . import diagnostic_advisor as _DA
    if args and args[0].isdigit():
        cid = int(args[0])
        if case_mgmt.get_case(cid) is None:
            return f"Case #{cid} not found"
    else:
        ac = case_mgmt.get_active_case()
        if ac is None:
            return "No active case. Use: case new <title>  or  case open <id>"
        cid = ac.id
    _ER.register_pack_shims()
    return _DA.advise_text(cid)


# ---- v1.1 Workbench upgrade: task manager / campus / PDF study / rails ----

def cmd_task(args: List[str]) -> str:
    """task <add|list|run|done|start|drop|note|edit|del|board> — the workbench
    task manager (runs every feature in parallel). `task run` executes the
    tasks' '$ <command>' lines concurrently (v1.1.6)."""
    if not args or args[0] in ("board", "status"):
        return TM.render_board()
    sub = args[0].lower()
    rest = args[1:]
    parsed = TM.parse_args(rest)
    opts, words = parsed["opts"], parsed["rest"]
    if sub == "add":
        title = " ".join(words)
        if not title:
            return ("Usage: task add <title> [--case <id>] [--prio high] "
                    "[--due YYYY-MM-DD] [--ctx lesson|study|repair|board]")
        tid = TM.add(title,
                     detail=opts.get("detail", ""),
                     context_kind=opts.get("ctx", opts.get("context_kind", "")),
                     context_id=opts.get("context_id"),
                     priority=opts.get("prio", opts.get("priority", "normal")),
                     due_at=opts.get("due", ""))
        return f"Task #{tid} added: {title}"
    if sub == "list":
        status = words[0] if words else "open"
        rows = TM.list_tasks(status, opts.get("ctx", opts.get("context_kind", "")),
                             opts.get("prio", opts.get("priority", "")),
                             context_id=opts.get("context_id"))
        return "\n".join(f"#{t['id']} [{t['status']}] ({t['priority']}) "
                         f"{t['title']}" for t in rows) or "(no tasks)"
    if sub == "run":
        # Parallel execution (v1.1.6, Req 4): run every selected open
        # task's '$ <command>' line concurrently in subprocesses.
        from .taskrunner import run_parallel, DEFAULT_JOBS, DEFAULT_TIMEOUT_S
        ids = [w for w in words if w.isdigit()]
        try:
            jobs = int(opts.get("jobs", DEFAULT_JOBS))
            timeout = int(opts.get("timeout", DEFAULT_TIMEOUT_S))
        except ValueError:
            return "Usage: task run [id ...] [--jobs N] [--timeout S] [--dry]"
        return run_parallel(task_ids=[int(i) for i in ids] or None,
                            jobs=jobs, timeout=timeout,
                            dry_run="dry" in opts or "dry_run" in opts)
    # v1.1.15 (round-10): tracked heavy operations — 'task jobs' lists
    # running/finished jobs (progress + notes), 'task cancel <id>' asks a
    # job to abandon at its next checkpoint (nothing is written).
    if sub == "jobs":
        from . import jobs as _jobs
        return "\n".join(_jobs.lines())
    if sub == "cancel" and words:
        from . import jobs as _jobs
        return _jobs.cancel(words[0])
    if not words or not words[0].isdigit():
        return ("Usage: task <done|start|drop|note|edit|del> <id> [text]   "
                "(task board — overview)")
    tid = int(words[0])
    text = " ".join(words[1:])
    if sub == "done":
        if TM.set_status(tid, "done"):
            EDU.award(5, "task done", "task", tid)
            return f"Task #{tid} done ✓ (+5 XP)"
        return f"Task #{tid} not found"
    if sub == "start":
        return f"Task #{tid} in progress." if TM.set_status(tid, "doing") \
            else f"Task #{tid} not found"
    if sub == "drop":
        return f"Task #{tid} dropped." if TM.set_status(tid, "dropped") \
            else f"Task #{tid} not found"
    if sub == "note":
        if not text:
            return "Usage: task note <id> <text>"
        return f"Noted on #{tid}." if TM.note(tid, text) else f"Task #{tid} not found"
    if sub == "edit":
        return ("Updated." if TM.edit(tid, title=text or None,
                                      priority=opts.get("prio"),
                                      due_at=opts.get("due"))
                else f"Task #{tid} not found")
    if sub == "del":
        return f"Deleted #{tid}." if TM.delete(tid) else f"Task #{tid} not found"
    return f"Unknown task subcommand: {sub}"


def cmd_study(args: List[str]) -> str:
    """study — ONE unified learning path across every learning feature.

    The review found the educational capabilities split between `edu`
    and `learning` with no single path. `study` is that path: it shows
    where you stand on the Electronics Math Path (placement + stages),
    the general courses, open answer sessions, due reviews and the
    adaptive exercise — each with the exact next command to run."""
    prog = EDU.course_progress()
    # --- Math Path position -------------------------------------------------
    mp = EDU.COURSES[EDU.MATH_PATH]
    mp_done = sum(1 for l in mp["lessons"]
                  if prog.get(l["key"], {}).get("status") == "completed")
    placed = EDU.placement_taken()
    L = ["STUDY — your unified learning path", "═" * 60]
    L.append("")
    L.append("1) ELECTRONICS MATH PATH (step-by-step, stage-gated)")
    if not placed:
        L.append("   not started — take the 6-question placement first:")
        L.append("     edu place")
    else:
        for i, l in enumerate(mp["lessons"], 1):
            st = prog.get(l["key"], {}).get("status", "")
            if st != "completed":
                L.append(f"   Stage {i}/8 — edu lesson {l['key']}"
                         f"   ({l['title']})")
                break
        else:
            L.append("   all 8 stages complete 🏅 — keep it sharp with "
                     "'learning review'")
        L.append(f"   progress: {mp_done}/{len(mp['lessons'])} stages · "
                 "details: edu path")
    # --- general courses ----------------------------------------------------
    nl = EDU.next_lesson()
    if nl:
        L.append("")
        L.append("2) GENERAL COURSES")
        L.append(f"   next lesson: {nl[2]} → {nl[1]['title']}"
                 f"   (edu lesson {nl[1]['key']})")
    # --- open answer sessions ----------------------------------------------
    sess = database.query_all(
        "SELECT quiz_state.set_id AS sid, quiz_sets.generator AS g, "
        "quiz_sets.title AS t FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id")
    L.append("")
    L.append("3) OPEN ANSWER SESSIONS")
    if not sess:
        L.append("   none — start any of the above; answers route "
                 "automatically (edu answer / pdfquiz answer)")
    for s in sess:
        if s["g"] == "edu-lesson":
            L.append(f"   lesson quiz #{s['sid']} — {s['t']}  →  edu answer <1-4>")
        elif s["g"] == "edu-placement":
            L.append("   MATH-PATH PLACEMENT in progress  →  edu answer <1-4>")
        else:
            L.append(f"   PDF quiz #{s['sid']} — {s['t']}  →  pdfquiz answer <1-4> {s['sid']}")
    # --- learning subsystem (best-effort) ----------------------------------
    L.append("")
    L.append("4) PRACTICE & SPACED REVIEW (adaptive)")
    try:
        lsess = _get_learning_session()
        due = lsess.review.due_now()
        if due:
            L.append(f"   {len(due)} review(s) due now — learning review")
        else:
            L.append("   nothing due — learning review")
        rec = lsess.adaptive.recommend_next()
        if rec and rec.exercise_id:
            L.append(f"   next exercise: {rec.skill_key} — learning exercise"
                     + (f" {rec.skill_key}" if rec.skill_key else ""))
        else:
            L.append("   learning exercise  (adaptive pick)")
    except Exception:
        L.append("   learning exercise  ·  learning review")
    L.append("")
    L.append("XP today: " + EDU.streak_summary())
    L.append("═" * 60)
    L.append("Everything above is one path: math stages → courses → "
             "practice → reviews.")
    return "\n".join(L)


def cmd_edu(args: List[str]) -> str:
    """edu <status|courses|place|path|lesson <key>|answer <1-4>|badges|daily|
    review> — the Duolingo-style campus: XP, streaks, levels, lesson
    quizzes, and XP-earning spaced reviews (v1.1.6)."""
    if not args or args[0] == "status":
        return EDU.render_status()
    sub = args[0].lower()
    rest = args[1:]
    if sub == "courses":
        return EDU.render_courses()
    if sub == "badges":
        return EDU.render_badges()
    if sub == "daily":
        return EDU.render_daily()
    if sub == "place":
        return EDU.place_start()
    if sub == "path":
        return EDU.render_path()
    if sub == "lesson":
        if not rest:
            return "Usage: edu lesson <key>   (list: edu courses / edu path)"
        return EDU.lesson_start(rest[0])
    if sub == "answer":
        if not rest or not rest[0].isdigit():
            return "Usage: edu answer <1-4>"
        # routes by generator: open placement → place_answer, lesson →
        # lesson_answer (a placement can never be graded as a lesson)
        return EDU.answer(int(rest[0]))
    if sub == "stop":
        # close ONLY the lesson-quiz session (parallel-workbench fix):
        # wiping the whole table also killed any open PDF quiz
        database.execute(
            "DELETE FROM quiz_state WHERE set_id IN "
            "(SELECT id FROM quiz_sets WHERE generator IN "
            "('edu-lesson', 'edu-placement'))")
        return "Open lesson/placement quiz closed."
    if sub == "review":
        # Bridge the spaced-review queue into the campus XP economy
        # (v1.1.6): due reviews were only visible via `learning review`
        # and earning nothing — studying and the game loop stayed split.
        sess = _get_learning_session()
        if not rest or rest[0] == "list":
            due = sess.review.due_now()
            if not due:
                upcoming = sess.review.upcoming(within_days=7)
                if not upcoming:
                    return ("Campus review: nothing due and nothing "
                            "scheduled in the next 7 days.")
                lines = ["Campus review: nothing due. Upcoming:"]
                lines += [f"  - {u.skill_key}"
                          + (f" (ex {u.exercise_id})" if u.exercise_id else "")
                          + f" due {u.due_at}" for u in upcoming[:8]]
                return "\n".join(lines)
            lines = [f"Campus review — {len(due)} due now "
                     "(grade with:  edu review <0-5> <skill> [ex-id]):"]
            lines += [f"  - {d.skill_key}"
                      + (f" (ex {d.exercise_id})" if d.exercise_id else "")
                      + f" [interval={d.interval_days:.0f}d rep={d.repetitions}]"
                      for d in due[:12]]
            return "\n".join(lines)
        if rest and rest[0].isdigit():
            quality = int(rest[0])
            if not 0 <= quality <= 5:
                return "Quality must be 0–5 (SM-2: <3 = failed)."
            if len(rest) < 2:
                return "Usage: edu review <0-5> <skill> [ex-id]"
            skill = rest[1]
            ex_id = int(rest[2]) if len(rest) > 2 and rest[2].isdigit() else None
            due = sess.review.due_now()
            match = [d for d in due if d.skill_key == skill
                     and (ex_id is None or d.exercise_id == ex_id)]
            if not match:
                return (f"'{skill}' is not due now — see: edu review list")
            target = match[0]
            state = sess.review.record_review(
                target.skill_key, quality, exercise_id=target.exercise_id)
            gained = EDU.XP["review_done"] if quality >= 3 else 1
            res = EDU.award(gained, f"review {target.skill_key}",
                            "review", state["review_id"])
            nxt = (f"next review {state['due_at']}"
                   f" (interval {state['interval_days']:.1f}d)")
            msg = (f"Review '{target.skill_key}' graded {quality}/5 → {nxt}. "
                   f"+{gained} XP (total {res['xp']}, level {res['level']})"
                   + ("  🎉 level up!" if res["level_up"] else "")
                   + (f"  badge: {', '.join(res['badges'])}"
                      if res["badges"] else ""))
            return msg
        return "Usage: edu review [list]  |  edu review <0-5> <skill> [ex-id]"
    return ("Usage: edu [status|courses|place|path|lesson <key>|"
            "answer <1-4>|badges|daily|review]")


def cmd_pdf(args: List[str]) -> str:
    """pdf <add|list|notes> — import a PDF and extract faithful study notes."""
    if not args:
        return ("Usage: pdf add <file>  ·  pdf list  ·  "
                "pdf notes <doc> [--pages a-b] [--save]")
    sub = args[0].lower()
    rest = args[1:]
    if sub == "add":
        if not rest:
            return "Usage: pdf add <file.pdf>"
        p = Path(rest[0]).expanduser()
        r = D.import_file(p)
        # v1.1.15 (round-10): a failed import is REJECTED, never
        # "Imported" — no half-stored document may look saved.
        if r.status == "failed":
            return (f"REJECTED: {r.file_name} — {r.message}\n"
                    "  Nothing was imported; the file was not stored.")
        return (f"Imported #{r.doc_id}: {r.file_name} ({r.file_type}, "
                f"{r.status}) — {r.message}")
    if sub == "list":
        docs = [d for d in D.list_documents() if d["file_type"] == "pdf"]
        if not docs:
            return "No PDFs imported yet. Use: pdf add <file.pdf>"
        rows = []
        for d in docs:
            # meta may come back as a JSON string (DB TEXT column) — parse
            # before .get, or 'str' has no attribute 'get' kills the listing.
            meta = d.get("meta") or {}
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except Exception:
                    meta = {}
            rows.append(f"#{d['id']} {d['file_name']} — {d['status']} "
                        f"({(meta or {}).get('pages', '?')} pages)")
        return "\n".join(rows)
    if sub == "notes":
        parsed = TM.parse_args(rest)
        opts, words = parsed["opts"], parsed["rest"]
        if not words:
            return "Usage: pdf notes <doc-id|name> [--pages a-b] [--save]"
        doc = PS.find_pdf_doc(words[0])
        if not doc:
            return f"PDF '{words[0]}' not found. See: pdf list"
        lo, hi = 1, 10**9
        pages_arg = opts.get("pages")
        if pages_arg:
            m = re.match(r"^(\d+)-(\d+)$", str(pages_arg))
            if not m:
                return "Pages format: --pages 12-40"
            lo, hi = int(m.group(1)), int(m.group(2))
            if not 1 <= lo <= hi:
                return "Page range must be positive and in ascending order."
        meta = doc.get("meta") or {}
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except Exception:
                meta = {}
        if meta.get("pages"):
            hi = min(hi, int(meta["pages"]))
        pages = PS.page_texts(doc["id"], lo, hi)
        if not pages:
            return ("No extractable text in that range — the PDF may be "
                    "scanned (check the import status / OCR note).")
        # v1.1.15 (round-10): Persian pages are not summarized — the
        # English-only extractors would build an unreliable summary.
        share, fa_pages = PS._persian_share(pages)
        if pages and share >= 0.5:
            return ("The selected pages are in Persian, which is not "
                    "supported in this version — no summary was built. " 
                    + CV.PERSIAN_NOT_SUPPORTED)
        out = PS.render_notes(doc, lo, hi, pages)
        if opts.get("save"):
            kps = PS.key_points(pages)
            nid = PS.save_notes(doc["id"], lo, hi, out, kps)
            out += f"\n\nSaved as study-notes #{nid}."
        return out
    if sub == "notes-show":
        if not rest or not rest[0].isdigit():
            return "Usage: pdf notes-show <id>"
        row = database.query_one("SELECT * FROM study_notes WHERE id=?",
                                 (int(rest[0]),))
        return row["summary"] if row else "Not found."
    return "Usage: pdf [add <file>|list|notes <doc> --pages a-b|--save]"


def cmd_pdfquiz(args: List[str]) -> str:
    """pdfquiz <make|start|answer|list|export> — MCQs from the pages you studied."""
    if not args or args[0] == "list":
        return PS.list_sets()
    sub = args[0].lower()
    rest = args[1:]
    parsed = TM.parse_args(rest)
    opts, words = parsed["opts"], parsed["rest"]
    if sub == "make":
        if not words:
            return ("Usage: pdfquiz make <doc-id|name> [--pages 12-40] "
                    "[-n 10] — questions come from exactly those pages")
        # v1.1.12: a page range typed as POSITIONAL args ('pdfquiz make 1
        # 1-2 5') used to be silently ignored and the whole file was
        # used — questions then came from pages the user never asked
        # for (round-7 audit). Reject the extras with the documented
        # form instead.
        if len(words) > 1:
            return ("Unexpected extra arguments: " + " ".join(words[1:]) + "\n"
                    "Usage: pdfquiz make <doc-id|name> [--pages 12-40] [-n 10]\n"
                    "The page range belongs in --pages 12-40, not as a "
                    "positional argument.")
        doc = PS.find_pdf_doc(words[0])
        if not doc:
            return f"PDF '{words[0]}' not found. See: pdf list"
        lo, hi = 1, 10**9
        pages_arg = opts.get("pages")
        if pages_arg:
            m = re.match(r"^(\d+)-(\d+)$", str(pages_arg))
            if not m:
                return "Pages format: --pages 12-40"
            lo, hi = int(m.group(1)), int(m.group(2))
            if not 1 <= lo <= hi:
                return "Page range must be positive and in ascending order."
        meta = doc.get("meta") or {}
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except Exception:
                meta = {}
        if meta.get("pages"):
            hi = min(hi, int(meta["pages"]))
        n_raw = str(opts.get("n") or "10").strip()
        if not n_raw.isdigit() or not (1 <= int(n_raw) <= 30):
            return "Question count must be a number between 1 and 30 (e.g. -n 10)."
        n = int(n_raw)
        try:
            set_id, qs = PS.make_quiz(doc, lo, hi, n)
        except ValueError as exc:
            return f"Cannot build quiz: {exc}."
        L = [f"Quiz set #{set_id} generated: {len(qs)} questions from indexed text in "
             f"'{doc['file_name']}' pages {lo}–{hi}.", ""]
        if len(qs) < n:
            L.append(f"Only {len(qs)} distinct questions could be generated (requested {n}).")
        if any(lo <= p <= hi for p in meta.get("ocr_pages", [])):
            L.append("OCR text in this range may contain errors; verify questions on their source pages.")
        for i, q in enumerate(qs, 1):
            L.append(PS.render_question(q, i))
        L.append("\nStart answering:  pdfquiz start " + str(set_id))
        return "\n".join(L)
    if sub in ("start", "resume"):
        if not words or not words[0].isdigit():
            return "Usage: pdfquiz start|resume <set-id>   (list: pdfquiz list)"
        return PS.start(int(words[0]), keep=sub == "resume" or "--keep" in rest)
    if sub == "answer":
        if not 1 <= len(rest) <= 2 or not all(x.isdecimal() for x in rest):
            return "Usage: pdfquiz answer <1-4> [set-id]"
        return PS.answer(int(rest[0]), int(rest[1]) if len(rest) == 2 else None)
    if sub == "stop":
        # close ONLY the open PDF-quiz session(s) (parallel-workbench
        # fix): edu lessons AND the math-path placement stay open —
        # `stop` means "I'm done with THIS quiz", not "close everything"
        rows = database.query_all(
            "SELECT quiz_state.set_id AS sid, quiz_sets.title AS t FROM "
            "quiz_state JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
            "WHERE quiz_sets.generator NOT IN ('edu-lesson', "
            "'edu-placement')")
        if rest:
            if len(rest) != 1 or not rest[0].isdecimal():
                return "Usage: pdfquiz stop [set-id]"
            rows = [r for r in rows if r["sid"] == int(rest[0])]
        if not rows:
            return ("No open PDF quiz to stop.\n"
                    "  (lesson/placement sessions are managed on the campus "
                    "side: edu answer)")
        for r in rows:
            database.execute("DELETE FROM quiz_state WHERE set_id=?",
                             (r["sid"],))
        return ("Quiz closed: "
                + ", ".join(f"#{r['sid']} {r['t']}" for r in rows)
                + "\n(lesson and placement sessions were left open)")
    if sub == "export":
        if not words or not words[0].isdigit():
            return "Usage: pdfquiz export <set-id>"
        return "Exported: " + PS.export_markdown(int(words[0]))
    return ("Usage: pdfquiz [make <doc> --pages a-b | start <id> | "
            "answer <1-4> | list | export <id>]")


def cmd_rail(args: List[str]) -> str:
    """rail <list|name|inject name volts|check name value[ohm]> — mainboard
    rail analysis on the case's attached boardview (Req 7)."""
    ac = case_mgmt.get_active_case()
    if ac is None:
        return "No active case. Use: case new <title>  then  case boardview <path>"
    if not args or args[0] in ("list", "rails"):
        return BA.rails_list(ac.id)
    sub = args[0].lower()
    rest = args[1:]
    if sub == "inject":
        # v1.1.8: negative supply voltages are legal (rail inject -5V -5) —
        # accept an optional sign and normalize Unicode minus variants.
        if len(rest) == 2:
            tok = (rest[1].replace("−", "-").replace("–", "-")
                   .replace("—", "-"))
            voltage = re.fullmatch(
                r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*v?", tok, re.I)
        else:
            voltage = None
        if voltage is None:
            return ("Usage: rail inject <rail> <volts>   e.g. rail inject "
                    "+3V3 3.3  ·  rail inject -5V -5")
        return BA.inject(ac.id, rest[0], float(voltage.group(1)))
    if sub == "signal":
        if len(rest) not in (3, 4):
            return ("Usage: rail signal <observed-node> <Vpp> <Hz> (base model)  |  "
                    "rail signal <injected-node> <Vpp> <Hz> <observed-node> (injection model)")
        try:
            vpp, hz = float(rest[1]), float(rest[2])
        except ValueError:
            return "Enter numeric Vpp and Hz."
        return BA.check_signal(ac.id, rest[0], vpp, hz, rest[3] if len(rest) == 4 else "")
    if sub == "check":
        return BA.check_input(ac.id, rest[0] if rest else "", " ".join(rest[1:]))
    return BA.rail_report(ac.id, args[0])


COMMANDS = {
    "help": cmd_help,
    "new": cmd_new,
    "open": cmd_open,
    "sessions": cmd_sessions,
    "close": lambda a: _close_current(),
    "symptom": cmd_symptom,
    "measure": cmd_measure,
    "analyze": cmd_analyze,
    "next-test": cmd_next_test,
    "add-file": cmd_add_file,
    "documents": cmd_documents,
    "search": cmd_search,
    "notes": cmd_notes,
    "report": cmd_report,
    "remove-document": cmd_remove_document,
    "settings": cmd_settings,
    "exit": cmd_exit,
    "quit": cmd_exit,
    # Phase 2 engine commands (additive; existing commands unchanged)
    "engines": cmd_engines,
    "engine": cmd_engine,
    "validate": cmd_validate,
    "hypotheses": cmd_hypotheses,
    "next-best-test": cmd_next_best_test,
    "sequence": cmd_sequence,
    "topology": cmd_topology,
    "benchmark": cmd_benchmark,
    "learn": cmd_learn,
    "db": cmd_db,
    # Phase 3 LLM orchestration + model registry (additive)
    "orchestrate": cmd_orchestrate,
    "backend": cmd_backend,
    "models": cmd_models,
    "model-settings": cmd_model_settings,
    "model-profile": cmd_model_profile,
    "ram": cmd_ram,
    "context": cmd_context,
    "tools": cmd_tools,
    "llm-benchmark": cmd_llm_benchmark,
    "learning": cmd_learning,
    # Phase 5 integration (additive)
    "tui": cmd_tui,
    "theme": cmd_theme,
    "study": cmd_study,
    "case": cmd_case,
    "dataset": cmd_dataset,
    "integration": cmd_engines_extended,
    "diagnose": cmd_diagnose,
    # v1.1 Workbench upgrade (additive)
    "task": cmd_task,
    "edu": cmd_edu,
    "pdf": cmd_pdf,
    "pdfquiz": cmd_pdfquiz,
    "rail": cmd_rail,
}


def _close_current() -> str:
    if Session.current is None:
        return "No active session."
    sessions.close(Session.current.id)
    title = Session.current.title
    Session.current = None
    return f"Closed session: {title}"


def dispatch(line: str) -> str:
    """Interpret one input line. Returns the text to print."""
    line = line.strip()
    if not line:
        return ""
    # Try to tokenize with shlex so quoted paths survive. On Windows
    # use non-posix mode so backslash separators in paths like
    # D:\dir\file are NOT treated as escape characters (a real bug on
    # Windows that broke drag-and-drop paths). shlex non-posix still
    # respects single/double quotes for paths containing spaces.
    try:
        tokens = shlex.split(line, posix=(os.name != "nt"))
    except ValueError:
        tokens = line.split()
    if not tokens:
        return ""
    cmd = tokens[0].lower()
    args = tokens[1:]
    if cmd in COMMANDS:
        try:
            return COMMANDS[cmd](args) or ""
        except EOFError:
            raise
        except Exception as e:
            return f"Error in '{cmd}': {e}"
    # Integrated diagnostic tools (Canifol / LTspice / TRACE / BVSense /
    # DEADBOARD / Qucs-S / Chip Hippo / Fault-finder / REPAIR bench). The
    # word list lives in ``registry`` so the CLI and the TUI accept exactly
    # the same tool words.
    if cmd in registry.TOOL_COMMANDS:
        from . import tui as _tui
        _sc, report = _tui.dispatch(line, "tools")
        return report
    # v1.1 board-aware chat commands (where U47 · rail +3VALW · rail inject
    # +3V3 3.3 · rail check +5V 4.2ohm · net CHIP_PU) — only when the active
    # case has a boardview attached.
    try:
        _ac = case_mgmt.get_active_case()
        if _ac is not None:
            _hooked = BA.chat_hook(_ac.id, line)
            if _hooked is not None:
                return _hooked
    except Exception:
        pass
    # Natural-language fallback: try measurement then symptom then search.
    nl = M.parse_line("measure " + line) if False else None  # placeholder
    # Try measurement parse first (the user may type "VIN = 19.4V").
    if "=" in line and any(c.isdigit() for c in line):
        fa = _latin_measurement_error(line)
        if fa:
            return fa
        parsed = M.parse_line("measure " + line)
        if parsed:
            s = _require_session_silent()
            if s:
                mid = M.add(s.id, parsed)
                return (f"(interpreted as measurement) Recorded #{mid}: "
                        f"{parsed['name']} = {parsed.get('value')} "
                        f"{parsed.get('unit','')}".strip())
            return "(interpreted as measurement) No active session. Open one first."
    # Otherwise treat as a symptom if a session is open and no other parse matched.
    s = _require_session_silent()
    if s:
        sessions.add_symptom(s.id, line)
        return f"(interpreted as symptom) Recorded: {line}"
    return (
        f"Unknown command '{cmd}'. Type 'help' for the command list."
    )


def _require_session_silent() -> Optional[sessions.Session]:
    return Session.current


# ---- REPL ---------------------------------------------------------------

def _retro_repl_banner() -> str:
    """Double-line boxed intro for the REPL (matches the TUI chrome)."""
    try:
        eng = llm_engine.get_engine()
        avail = eng.availability_report().splitlines()
    except Exception:
        avail = ["engine status unavailable"]
    import textwrap as _tw
    width = 76
    inner = width - 4
    avail_lines: List[str] = []
    for ln in avail:
        avail_lines.extend(_tw.wrap(ln, inner) or [""])
    rows = [
        _TUI._paint(f" EDS · ELECTRONICS DIAGNOSTIC SUITE · v{config.APP_VERSION} ",
                    _TUI.C.BOLD, _TUI.C.AMBER),
        "",
        f" Root     {config.app_root()}",
        f" Facts    {database.count_facts()} knowledge facts loaded",
        *[f" Engine   {ln}" for ln in avail_lines],
        "",
        " Type  help  for commands ·  tui  for the retro TUI (TAB/⇧TAB · F1)",
        " Tools: canifol · ltspice · qucs · trace · bvsense · deadboard ·",
        "        chip · ff · repair",
    ]
    return "\n".join(_TUI._panel(" EDS ", rows, width, _TUI.C.CYAN))


def repl() -> int:
    """Run the interactive read-eval-print loop."""
    config.ensure_layout()
    database.init_db()
    knowledge_base.load_builtin()
    print(_retro_repl_banner())
    print(safety.safety_banner())
    print("Type 'help' for commands.\n")
    prompt = config.load_settings().get("ui", {}).get("prompt", "repair> ")
    while True:
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            return 0
        try:
            out = dispatch(line)
        except EOFError:
            print("Bye.")
            return 0
        if out:
            print(out)


def _boot_tui_if_interactive() -> bool:
    """True when the app should start in the TUI (a real terminal, both
    ends ttys, and no EDS_NO_TUI override)."""
    if os.environ.get("EDS_NO_TUI"):
        return False
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except Exception:
        return False


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point for the console script / PyInstaller EXE.

    Interactive terminal → the retro TUI. Piped stdin, a non-tty console or
    EDS_NO_TUI=1 → the line REPL. Any arguments → one-shot command mode
    (``--repl`` forces the REPL).
    """
    argv = argv if argv is not None else sys.argv[1:]
    config.ensure_layout()
    database.init_db()
    knowledge_base.load_builtin()
    if not argv:
        if _boot_tui_if_interactive():
            return cmd_tui([])
        return repl()
    if argv[0] in ("--repl", "repl"):
        return repl()
    # One-shot mode: join all args and dispatch as a single line.
    line = " ".join(argv)
    try:
        out = dispatch(line)
        if out:
            print(out)
    except EOFError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
