"""Canifol: integrated repair-shop workflow (queue + customer/job tracking).

A lightweight shop-management layer that persists to JSON in the EDS data
dir. Each job has: customer, device, fault summary, status, intake date,
and the linked EDS case id (if a diagnostic case was opened).

Statuses: intake → diagnosing → awaiting_parts → repairing → qa →
repaired → delivered (or cancelled). The TUI shows the active queue with
status badges; the technician advances a job with ``canifol advance <id>``.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from .. import config

_STATUS_ORDER = ["intake", "diagnosing", "awaiting_parts", "repairing",
                 "qa", "repaired", "delivered", "cancelled"]


def _file() -> str:
    return str(config.runtime_dir() / "canifol_jobs.json")


def _load() -> List[Dict[str, Any]]:
    if not os.path.exists(_file()):
        return []
    try:
        with open(_file(), "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def _save(jobs: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(_file()), exist_ok=True)
    with open(_file(), "w", encoding="utf-8") as f:
        json.dump(jobs, f, ensure_ascii=False, indent=2)


def _next_id(jobs: List[Dict[str, Any]]) -> int:
    return (max((j["id"] for j in jobs), default=0) + 1)


def add(customer: str, device: str, fault: str = "",
        case_id: Optional[int] = None) -> Dict[str, Any]:
    jobs = _load()
    job = {"id": _next_id(jobs), "customer": customer, "device": device,
           "fault": fault, "status": "intake",
           "intake_ts": time.strftime("%Y-%m-%d %H:%M"),
           "case_id": case_id, "history": [{"ts": time.strftime("%Y-%m-%d %H:%M"),
                                            "status": "intake"}]}
    jobs.append(job)
    _save(jobs)
    return job


def advance(job_id: int) -> Optional[Dict[str, Any]]:
    jobs = _load()
    for j in jobs:
        if j["id"] == job_id:
            cur = j["status"]
            if cur in ("delivered", "cancelled"):
                return j
            idx = _STATUS_ORDER.index(cur)
            nxt = _STATUS_ORDER[min(idx + 1, len(_STATUS_ORDER) - 3)]
            j["status"] = nxt
            j["history"].append({"ts": time.strftime("%Y-%m-%d %H:%M"),
                                 "status": nxt})
            _save(jobs)
            return j
    return None


def set_status(job_id: int, status: str) -> Optional[Dict[str, Any]]:
    if status not in _STATUS_ORDER:
        return None
    jobs = _load()
    for j in jobs:
        if j["id"] == job_id:
            j["status"] = status
            j["history"].append({"ts": time.strftime("%Y-%m-%d %H:%M"),
                                 "status": status})
            _save(jobs)
            return j
    return None


def list_jobs(status: Optional[str] = None) -> List[Dict[str, Any]]:
    jobs = _load()
    if status:
        jobs = [j for j in jobs if j["status"] == status]
    return sorted(jobs, key=lambda j: j["id"])


def render(status: Optional[str] = None) -> str:
    jobs = list_jobs(status)
    L = [" CANIFOL · REPAIR SHOP QUEUE"]
    L.append("  " + "─" * 54)
    if not jobs:
        L.append("  (no jobs" + (f" with status '{status}'" if status else "") + ")")
        L.append("  add with: canifol add <customer>:<device>:<fault>")
        return "\n".join(L)
    L.append(f"  {'#':>3} {'status':<14} {'customer':<14} {'device':<14} fault")
    for j in jobs:
        L.append(f"  {j['id']:>3} {j['status']:<14} "
                 f"{j['customer'][:13]:<14} {j['device'][:13]:<14} "
                 f"{j['fault'][:24]}")
    L.append("")
    L.append(f"  {len(jobs)} job(s) · advance with: canifol advance <id>")
    return "\n".join(L)
