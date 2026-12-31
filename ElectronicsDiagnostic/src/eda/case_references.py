"""Case ↔ Studies / Knowledge references, with an approval gate.

Every repair case can link to articles, books/chapters, datasheets, technical
notes, forum references and learning materials. Links are typed and carry an
``approved`` flag.

Approval gate (the important rule):

  Educational content and case observations NEVER automatically become
  verified repair knowledge. A technician must explicitly approve the
  conversion of a case finding into a reusable knowledge-base record. Until
  approved, a finding stays a case-local reference. On approval it is
  written to the knowledge base with the ``technician-confirmed`` tier
  (distinct from ``verified-reference`` / ``manufacturer-spec``).

This keeps THEORETICAL KNOWLEDGE, PRACTICAL EXPERIENCE, VERIFIED REPAIR
OUTCOMES and UNVERIFIED OBSERVATIONS cleanly separated, and never silently
adds case data to the shared knowledge corpus.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import database
from . import sessions


# Reference kinds.
KIND_ARTICLE = "article"
KIND_BOOK_CHAPTER = "book_chapter"
KIND_DATASHEET = "datasheet"
KIND_TECHNICAL_NOTE = "technical_note"
KIND_FORUM = "forum"
KIND_LEARNING = "learning"          # a Studies resource
KIND_NOTE = "note"                  # a personal note
KIND_CASE = "case"                  # a related repair case
KINDS = frozenset({
    KIND_ARTICLE, KIND_BOOK_CHAPTER, KIND_DATASHEET, KIND_TECHNICAL_NOTE,
    KIND_FORUM, KIND_LEARNING, KIND_NOTE, KIND_CASE,
})


def add_reference(session_id: int, ref_kind: str, ref_title: str = "",
                  ref_location: str = "", ref_target_id: str = "",
                  relation: str = "links-to", approved: bool = False) -> int:
    """Link a reference to a case. Returns the reference id.

    ``approved=False`` by default: the reference is recorded but is NOT yet
    promoted into the shared knowledge base.
    """
    if ref_kind not in KINDS:
        raise ValueError(f"Unknown reference kind {ref_kind!r}; valid: {sorted(KINDS)}")
    if sessions.get(session_id) is None:
        raise ValueError(f"Case {session_id} does not exist")
    cur = database.execute(
        """INSERT INTO case_references(
            session_id, ref_kind, ref_title, ref_location, ref_target_id,
            relation, approved, created_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (session_id, ref_kind, ref_title, ref_location, ref_target_id,
         relation, 1 if approved else 0, database.now_iso()),
    )
    rid = int(cur.lastrowid)
    database.add_timeline(session_id, "reference",
                          f"Linked {ref_kind}: {ref_title}".strip())
    return rid


def list_for_case(session_id: int) -> List[Dict[str, Any]]:
    return database.query_all(
        """SELECT id, ref_kind, ref_title, ref_location, ref_target_id,
                  relation, approved, created_at
           FROM case_references WHERE session_id=? ORDER BY id""",
        (session_id,),
    )


def get_reference(ref_id: int) -> Optional[Dict[str, Any]]:
    return database.query_one("SELECT * FROM case_references WHERE id=?", (ref_id,))


def approve_reference(ref_id: int) -> bool:
    """Mark a case reference as technician-approved."""
    r = get_reference(ref_id)
    if r is None:
        return False
    database.execute(
        "UPDATE case_references SET approved=1 WHERE id=?", (ref_id,))
    database.add_timeline(int(r["session_id"]), "reference",
                          f"Approved reference #{ref_id}: {r['ref_title']}")
    return True


def remove_reference(ref_id: int) -> bool:
    r = get_reference(ref_id)
    if r is None:
        return False
    database.execute("DELETE FROM case_references WHERE id=?", (ref_id,))
    return True


# ---------------------------------------------------------------------------
# Approval-gated conversion of a case finding into a KB record
# ---------------------------------------------------------------------------

def convert_finding_to_kb(ref_id: int, *, category: str, topic: str,
                          fact: str, confidence: str = "technician-confirmed"
                          ) -> Dict[str, Any]:
    """Promote an APPROVED case finding into the shared knowledge base.

    Refuses if the reference is not approved — educational content and raw
    case observations never become verified repair knowledge automatically.

    Returns a dict describing the outcome (``promoted`` bool + reason).
    """
    r = get_reference(ref_id)
    if r is None:
        return {"promoted": False, "reason": f"Reference {ref_id} not found"}
    if not int(r.get("approved") or 0):
        return {"promoted": False,
                "reason": "Reference is not approved. Approve it first "
                          "(approve_reference); case findings are never "
                          "auto-promoted to the knowledge base."}
    provenance = (f"case #{r['session_id']} reference #{ref_id} "
                  f"({r['ref_kind']}: {r['ref_title']})")
    # Promote to the shared knowledge base with the technician-confirmed
    # tier (distinct from verified-reference / manufacturer-spec).
    database.import_fact(category=category, topic=topic, fact=fact,
                         provenance=provenance, confidence=confidence,
                         tier="technician-confirmed")
    database.add_timeline(int(r["session_id"]), "reference",
                          f"Promoted finding #{ref_id} to KB "
                          f"({category}/{topic}, technician-confirmed)")
    return {"promoted": True, "ref_id": ref_id, "category": category,
            "topic": topic, "tier": "technician-confirmed",
            "provenance": provenance}


# ---------------------------------------------------------------------------
# Studies ↔ case convenience helpers
# ---------------------------------------------------------------------------

def link_study(session_id: int, study_resource_id: str, title: str = "",
               location: str = "", approved: bool = False) -> int:
    """Link a Studies resource to a case (defaults to not-approved)."""
    return add_reference(session_id, KIND_LEARNING, title, location,
                         ref_target_id=str(study_resource_id),
                         relation="study-context", approved=approved)


def link_repair_case(session_id: int, other_case_id: int, note: str = "") -> int:
    """Link a related repair case (read-only context, never merges data)."""
    return add_reference(session_id, KIND_CASE, note or f"case #{other_case_id}",
                         ref_location=f"case:{other_case_id}",
                         ref_target_id=str(other_case_id),
                         relation="related-case", approved=False)


def find_cases_for_study(study_resource_id: str) -> List[Dict[str, Any]]:
    """Reverse lookup: which cases reference a Studies resource."""
    return database.query_all(
        """SELECT session_id, ref_title, relation, approved, created_at
           FROM case_references
           WHERE ref_kind=? AND ref_target_id=? ORDER BY id""",
        (KIND_LEARNING, str(study_resource_id)),
    )
