"""Trackable, cancellable heavy operations (v1.1.15, round-10 audit).

Board solving, OCR-grade PDF extraction and large imports must not lock
the interface forever: they run as JOBS with progress notes, a cancel
flag and an optional deadline. Contract (what makes this safe):

- the operation must call ``job.tick(...)`` / ``job.check_cancel()`` at
  stage boundaries — the solver additionally checks at EVERY Newton
  iteration;
- results are written only AFTER a job reaches ``done`` — a cancelled
  or timed-out job writes NOTHING (imports are transactional and the
  solver is pure), so cancel/timeout can never corrupt previously
  stored data;
- one RUNNING heavy job per case — a second one is refused with an
  English message instead of racing the first.

CLI surface: ``task jobs`` lists, ``task cancel <id>`` cancels, and
``repair bench|probe|compare|ohm|diode --job`` / ``--timeout N`` run a
heavy command through this module.
"""
from __future__ import annotations

import itertools
import threading
import time
from typing import Callable, Dict, List, Optional

try:                                    # Python 3.12: prefer the real enum
    from enum import StrEnum
    class Status(StrEnum):
        RUNNING = "running"
        DONE = "done"
        FAILED = "failed"
        CANCELLED = "cancelled"
        TIMEOUT = "timeout"
except ImportError:                     # pragma: no cover - old Pythons
    Status = type("Status", (), {"RUNNING": "running", "DONE": "done",
                                 "FAILED": "failed",
                                 "CANCELLED": "cancelled",
                                 "TIMEOUT": "timeout"})


class JobCancelled(Exception):
    """Raised inside the operation when cancel/timeout fires."""


class Job:
    _slots = ("id", "kind", "label", "case_id", "status", "progress",
              "note", "result", "error", "_cancel", "deadline",
              "started", "ended")

    def __init__(self, jid: str, kind: str, label: str, case_id: str,
                 timeout: Optional[float] = None):
        self.id = jid
        self.kind = kind
        self.label = label
        self.case_id = case_id
        self.timeout = timeout
        self.status = Status.RUNNING
        self.progress = 0.0
        self.note = "started"
        self.result: Optional[str] = None
        self.error: Optional[str] = None
        self._cancel = threading.Event()
        self.deadline = (time.time() + timeout) if timeout else None
        self.started = time.time()
        self.ended: Optional[float] = None

    # ---- called BY the running operation --------------------------------
    def check_cancel(self) -> None:
        if self._cancel.is_set():
            raise JobCancelled("cancelled by user")
        if self.deadline and time.time() > self.deadline:
            raise JobCancelled(f"timeout after {self.timeout}s")

    def tick(self, progress: float, note: str = "") -> None:
        self.progress = max(self.progress, min(100.0, progress))
        if note:
            self.note = note
        self.check_cancel()

    # ---- called BY the controller ---------------------------------------
    def cancel(self) -> None:
        self._cancel.set()

    def line(self) -> str:
        age = (self.ended or time.time()) - self.started
        base = (f"{self.id} [{self.kind}] {self.label}"
                f" — {self.status} {self.progress:.0f}%"
                f" ({age:.0f}s) {self.note}")
        if self.status == Status.FAILED and self.error:
            base += f" — {self.error}"
        if self.status in (Status.CANCELLED, Status.TIMEOUT):
            base += f" — nothing was written ({self.error or 'cancelled'})"
        return base


_registry: Dict[str, Job] = {}
_lock = threading.Lock()
_counter = itertools.count(1)

# Per-thread cancel hook: a tracked job sets it in its worker thread, a
# synchronous --timeout wrapper sets it around the call. The solver and
# the DMM read it so EVERY nested solve is cancellable without threading
# a parameter through the whole call tree.
_tls = threading.local()


def current_hook() -> Optional[Callable[[], None]]:
    return getattr(_tls, "hook", None)


def set_hook(hook: Optional[Callable[[], None]]) -> None:
    _tls.hook = hook


def start(kind: str, label: str, case_id: str,
          fn: Callable[[Job], str], timeout: Optional[float] = None
          ) -> Job:
    """Run ``fn(job)`` in a daemon thread; ``fn`` ticks and must raise
    JobCancelled (via job.check_cancel) to stop early."""
    with _lock:
        for j in _registry.values():
            if (j.case_id == case_id and j.status == Status.RUNNING):
                raise RuntimeError(
                    f"case '{case_id}' already has a running job "
                    f"{j.id} ({j.label}) — wait for it or cancel it "
                    f"with 'task cancel {j.id}'")
        job = Job(f"J{next(_counter):03d}", kind, label, case_id, timeout)
        _registry[job.id] = job

    def run() -> None:
        set_hook(job.check_cancel)
        try:
            out = fn(job)
            job.result = out
            job.status = Status.DONE
            job.progress = 100.0
            job.note = "completed"
        except JobCancelled as e:
            job.status = (Status.TIMEOUT if "timeout" in str(e)
                          else Status.CANCELLED)
            job.error = str(e)
            job.note = "abandoned — nothing was written"
        except Exception as e:                     # noqa: BLE001 - surfaced
            job.status = Status.FAILED
            job.error = f"{type(e).__name__}: {e}"
            job.note = "failed — nothing was written"
        finally:
            job.ended = time.time()
            job.deadline = None
            set_hook(None)

    threading.Thread(target=run, name=f"job-{job.id}",
                     daemon=True).start()
    return job


def get(jid: str) -> Optional[Job]:
    return _registry.get(jid)


def cancel(jid: str) -> str:
    j = _registry.get(jid)
    if j is None:
        return f" no job '{jid}' — 'task jobs' lists jobs"
    if j.status != Status.RUNNING:
        return f" {j.id} is already {j.status} — nothing to cancel"
    j.cancel()
    return (f" {j.id} cancel requested — the operation abandons at its"
            f" next checkpoint; nothing is written")


def lines() -> List[str]:
    with _lock:
        jobs = sorted(_registry.values(), key=lambda j: j.started)
    return [j.line() for j in jobs] or [" no jobs yet — heavy commands"
                                        " run with --job create jobs"]
