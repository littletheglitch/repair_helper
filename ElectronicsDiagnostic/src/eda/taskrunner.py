"""Parallel task runner — actually EXECUTE task workbenches concurrently
(v1.1.6, Req 4).

The v1.1.5 task manager (``taskmgr.py``) is a cross-feature dashboard:
it SHOWS what is open everywhere but runs nothing. This module closes
that gap: a task whose detail carries an executable line starting with
``$`` (e.g. ``$ python -m eda diagnose``) can be run with

    task run               # run every open task that has a $ command
    task run 3 7 --jobs 2  # run the given tasks, 2 at a time

Design notes:
  * Each command executes in its OWN subprocess (``subprocess.run``),
    so worker threads never share the SQLite connection — the package's
    single-connection-per-thread assumption is respected by design.
  * A ``ThreadPoolExecutor`` fans the subprocesses out; ``--jobs``
    bounds the concurrency (default 4).
  * Outcomes are written back through the normal taskmgr API: the
    command's exit status, duration and the tail of stdout/stderr are
    appended as task notes, and the task moves to ``done`` (rc 0) or
    ``blocked`` (non-zero / timeout). Failures are never silent.
  * Deterministic and offline; no LLM, no engines imported.
"""
from __future__ import annotations

import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from . import taskmgr as TM

DEFAULT_JOBS = 4
DEFAULT_TIMEOUT_S = 120
OUT_TAIL = 600          # stdout chars kept in the task note
ERR_TAIL = 300          # stderr chars kept in the task note


def task_command(row: Dict[str, Any]) -> Optional[str]:
    """The ``$``-prefixed command line inside a task's detail, or None."""
    for line in (row.get("detail") or "").splitlines():
        s = line.strip()
        if s.startswith("$ ") and len(s) > 2:
            return s[2:].strip()
        if s == "$":
            continue
    return None


def _run_one(task_id: int, cmd: str,
             timeout: int) -> Dict[str, Any]:
    """Run one command in a subprocess. Never raises."""
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True,
                           text=True, timeout=timeout)
        return {"task_id": task_id, "cmd": cmd, "rc": p.returncode,
                "out": (p.stdout or "")[-OUT_TAIL:],
                "err": (p.stderr or "")[-ERR_TAIL:],
                "seconds": time.monotonic() - t0, "timed_out": False}
    except subprocess.TimeoutExpired:
        return {"task_id": task_id, "cmd": cmd, "rc": None,
                "out": "", "err": f"timed out after {timeout}s",
                "seconds": time.monotonic() - t0, "timed_out": True}
    except Exception as e:                       # spawn failure etc.
        return {"task_id": task_id, "cmd": cmd, "rc": None,
                "out": "", "err": f"{type(e).__name__}: {e}",
                "seconds": time.monotonic() - t0, "timed_out": False}


def run_parallel(task_ids: Optional[List[int]] = None,
                 jobs: int = DEFAULT_JOBS,
                 timeout: int = DEFAULT_TIMEOUT_S,
                 dry_run: bool = False) -> str:
    """Run the selected tasks' commands concurrently and record outcomes.

    ``task_ids=None`` selects every OPEN task that carries a ``$``
    command. Returns a human-readable report (also suitable for the
    TUI status line).
    """
    jobs = max(1, min(int(jobs), 16))
    timeout = max(1, int(timeout))

    # ---- select the tasks ------------------------------------------------
    if task_ids:
        rows: List[Dict[str, Any]] = []
        missing = []
        for tid in task_ids:
            row = TM.get(int(tid))
            (rows if row else missing).append(row if row else int(tid))
        if missing:
            return f"task(s) not found: {', '.join(str(m) for m in missing)}"
    else:
        rows = [r for r in TM.list_tasks("open")]

    jobs_to_run = [(r["id"], r["title"], task_command(r)) for r in rows]
    runnable = [j for j in jobs_to_run if j[2]]
    skipped = [j for j in jobs_to_run if not j[2]]

    if not runnable:
        msg = ("no task carries a '$ <command>' line — add one with:  "
               "task note <id> '$ python -m eda diagnose'")
        if skipped:
            msg += f"  ({len(skipped)} task(s) skipped: no command)"
        return msg

    if dry_run:
        lines = [f"DRY RUN — {len(runnable)} command(s), jobs={jobs}, "
                 f"timeout={timeout}s:"]
        lines += [f"  #{tid}  {cmd}" for tid, _t, cmd in runnable]
        if skipped:
            lines.append(f"skipped (no '$' command): "
                         + ", ".join(f"#{tid}" for tid, _t, _c in skipped))
        return "\n".join(lines)

    # ---- execute concurrently --------------------------------------------
    results: Dict[int, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = {tid: ex.submit(_run_one, tid, cmd, timeout)
                for tid, _t, cmd in runnable}
        for tid, fut in futs.items():
            results[tid] = fut.result()

    # ---- write outcomes back through the taskmgr API ----------------------
    ok = fail = 0
    lines = [f"ran {len(runnable)} task command(s) "
             f"(jobs={jobs}, timeout={timeout}s):"]
    for tid, title, cmd in runnable:
        r = results[tid]
        dur = f"{r['seconds']:.1f}s"
        if r["rc"] == 0:
            ok += 1
            TM.set_status(tid, "done")
            verdict = "OK"
        else:
            fail += 1
            TM.set_status(tid, "blocked")
            verdict = ("TIMEOUT" if r["timed_out"] else f"rc={r['rc']}")
        tail = (r["out"].strip() or r["err"].strip()).replace("\n", " ⏎ ")
        TM.note(tid, f"$ {cmd} → {verdict} ({dur})"
                + (f"  |  {tail[:OUT_TAIL]}" if tail else ""))
        lines.append(f"  #{tid} {verdict:<8} {dur:>7}  "
                     f"{title[:36]}  ·  {cmd[:48]}")
    if skipped:
        lines.append(f"skipped (no '$' command): "
                     + ", ".join(f"#{tid}" for tid, _t, _c in skipped))
    lines.append(f"summary: {ok} done, {fail} blocked "
                 f"(results stored in the task notes)")
    return "\n".join(lines)
