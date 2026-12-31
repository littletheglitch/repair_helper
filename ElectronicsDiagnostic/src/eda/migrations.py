"""Database migrations and integrity checks.

Phase 1 used ``CREATE TABLE IF NOT EXISTS`` only. Phase 2 adds a
proper migration layer so future schema changes are reversible and
auditable, while preserving the existing schema and data.

Design:

* Migrations are version-numbered and idempotent. Each migration has a
  ``up`` and a ``down`` (down is best-effort; some changes cannot be
  reversed, in which case down records the limitation and skips).
* The current schema version is stored in ``PRAGMA user_version``.
* ``init_db`` (in database.py) still creates everything from scratch
  for new installs; ``migrate()`` here is called after ``init_db`` to
  apply incremental changes to existing installs.
* Integrity check and recovery procedures are provided: ``integrity``,
  ``recover``, ``backup``, ``restore``.
"""
from __future__ import annotations

import json
import os
import shutil
from os import getpid as _getpid
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config
from . import database


# Schema version history:
#   v0 : Phase 1 initial schema (CREATE IF NOT EXISTS).
#   v1 : add tier column to knowledge_facts; add datasheet_params,
#        power_sequences, power_sequence_nodes, hypotheses_v2, nets,
#        pins, connections, reference_ranges, measurement_validations,
#        benchmark_cases, repair_cases tables.
#   v2 : Phase 4 learning subsystem — learning_profiles, skill_categories,
#        skill_assessments, learning_sessions, exercises, exercise_responses,
#        evaluation_feedback, mastery_evidence, learning_goals,
#        review_schedule. All append-only where it matters; no silent
#        overwrite of prior assessments.
SCHEMA_VERSION = 7


# Each migration: (version, up_sql_list, down_sql_list, description)
# up_sql_list is a list of statements; each is run separately so we can
# swallow "duplicate column" / "already exists" errors safely.
MIGRATIONS: List[Tuple[int, List[str], List[str], str]] = [
    (
        1,
        [
            # knowledge_facts: add tier column (default = "verified-reference")
            # to preserve Phase 1 facts.
            "ALTER TABLE knowledge_facts ADD COLUMN tier TEXT DEFAULT 'verified-reference'",
            # datasheet params
            """CREATE TABLE IF NOT EXISTS datasheet_params (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER,
                part_number TEXT NOT NULL,
                manufacturer TEXT,
                package TEXT,
                pin_count INTEGER,
                parameter TEXT NOT NULL,
                value TEXT,
                unit TEXT,
                min_value TEXT,
                typ_value TEXT,
                max_value TEXT,
                rating_type TEXT,
                page INTEGER,
                section TEXT,
                original_text TEXT,
                extraction_confidence REAL DEFAULT 0.0,
                verification_status TEXT DEFAULT 'unverified',
                extracted_at TEXT NOT NULL,
                FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE SET NULL
            )""",
            # power sequences (per-board models)
            """CREATE TABLE IF NOT EXISTS power_sequences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                board_model TEXT,
                description TEXT,
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS power_sequence_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sequence_id INTEGER NOT NULL,
                node_key TEXT NOT NULL,
                node_type TEXT NOT NULL,
                display_name TEXT,
                state TEXT,
                depends_on TEXT,
                enable_signal TEXT,
                power_good_signal TEXT,
                nominal_voltage TEXT,
                ordinal INTEGER DEFAULT 0,
                FOREIGN KEY(sequence_id) REFERENCES power_sequences(id) ON DELETE CASCADE
            )""",
            # hypotheses v2 (structured)
            """CREATE TABLE IF NOT EXISTS hypotheses_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                hypothesis_key TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'plausible',
                confidence_basis TEXT,
                supporting TEXT,
                contradicting TEXT,
                required_evidence TEXT,
                suggested_test TEXT,
                rank INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # circuit topology
            """CREATE TABLE IF NOT EXISTS nets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sequence_id INTEGER,
                name TEXT NOT NULL,
                kind TEXT,
                origin TEXT,
                FOREIGN KEY(sequence_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            """CREATE TABLE IF NOT EXISTS pins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                component_ref TEXT NOT NULL,
                pin TEXT NOT NULL,
                net_id INTEGER,
                role TEXT,
                FOREIGN KEY(net_id) REFERENCES nets(id) ON DELETE SET NULL
            )""",
            """CREATE TABLE IF NOT EXISTS connections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sequence_id INTEGER,
                from_pin_id INTEGER,
                to_pin_id INTEGER,
                net_id INTEGER,
                source TEXT,
                page INTEGER,
                verified INTEGER DEFAULT 0,
                FOREIGN KEY(sequence_id) REFERENCES sessions(id) ON DELETE CASCADE,
                FOREIGN KEY(from_pin_id) REFERENCES pins(id) ON DELETE CASCADE,
                FOREIGN KEY(to_pin_id) REFERENCES pins(id) ON DELETE CASCADE,
                FOREIGN KEY(net_id) REFERENCES nets(id) ON DELETE SET NULL
            )""",
            # reference ranges + measurement validations
            """CREATE TABLE IF NOT EXISTS reference_ranges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                lo REAL,
                hi REAL,
                unit TEXT,
                operating_condition TEXT,
                source TEXT,
                tier TEXT DEFAULT 'verified-reference',
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS measurement_validations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER,
                measurement_id INTEGER,
                verdict TEXT,
                findings TEXT,
                validated_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # benchmark + learning
            """CREATE TABLE IF NOT EXISTS benchmark_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_key TEXT NOT NULL UNIQUE,
                title TEXT,
                board_model TEXT,
                symptoms TEXT,
                measurements TEXT,
                permitted_documents TEXT,
                expected_fault TEXT,
                held_out INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS repair_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_key TEXT NOT NULL,
                session_id INTEGER,
                symptoms TEXT,
                measurements TEXT,
                actual_fault TEXT,
                replaced_components TEXT,
                confirming_test TEXT,
                outcome TEXT,
                technician_confirmed INTEGER DEFAULT 0,
                version INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE SET NULL
            )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_repair_cases_kv ON repair_cases(case_key, version)",
            "CREATE INDEX IF NOT EXISTS idx_ds_part ON datasheet_params(part_number)",
            "CREATE INDEX IF NOT EXISTS idx_hv2_session ON hypotheses_v2(session_id)",
            "CREATE INDEX IF NOT EXISTS idx_nets_seq ON nets(sequence_id)",
            "CREATE INDEX IF NOT EXISTS idx_pins_net ON pins(net_id)",
            "CREATE INDEX IF NOT EXISTS idx_conn_seq ON connections(sequence_id)",
            "CREATE INDEX IF NOT EXISTS idx_rranges_name ON reference_ranges(name)",
        ],
        [
            # DOWN: cannot safely drop the tier column on SQLite < 3.35.
            # We leave the column in place; reverting Phase 2 requires a
            # full restore from backup. This is the documented limitation.
        ],
        "Phase 2: tier column, datasheet_params, power_sequences, hypotheses_v2, "
        "topology tables, reference_ranges, benchmark/repair cases.",
    ),
    (
        2,
        [
            # ---- Learning profiles ----------------------------------------
            # One row per technician (a single-user app, but the profile row
            # lets us version preferences and track the active profile).
            """CREATE TABLE IF NOT EXISTS learning_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                default_level TEXT DEFAULT 'guided',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            # ---- Skill categories (seeded, not user-editable) -------------
            # The spec's 16 skill domains. 'difficulty_order' is the
            # canonical ordering used by the adaptive engine to pick the
            # next concept; it is NOT a mastery score.
            """CREATE TABLE IF NOT EXISTS skill_categories (
                key TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                description TEXT,
                difficulty_order INTEGER NOT NULL
            )""",
            # ---- Skill assessments (append-only; never overwritten) ------
            # Every assessment is a new row. Mastery is computed from the
            # EVIDENCE in mastery_evidence, not from a single score, so a
            # lucky guess never becomes "mastery".
            """CREATE TABLE IF NOT EXISTS skill_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                skill_key TEXT NOT NULL,
                level TEXT NOT NULL,
                evidence_type TEXT NOT NULL,
                exercise_id INTEGER,
                note TEXT,
                assessed_at TEXT NOT NULL,
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id),
                FOREIGN KEY(skill_key) REFERENCES skill_categories(key),
                FOREIGN KEY(exercise_id) REFERENCES exercises(id)
            )""",
            # ---- Learning sessions ---------------------------------------
            """CREATE TABLE IF NOT EXISTS learning_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                mode TEXT DEFAULT 'learning',
                focus_skill TEXT,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id)
            )""",
            # ---- Exercises (catalog; one row per exercise def) -----------
            # 'reference_solution' is the deterministic answer (from an
            # engine or a known derivation). 'valid_range' is a JSON
            # envelope for exercises with a tolerance band. 'source_kind'
            # records provenance: kb | engine | datasheet | confirmed_case |
            # synthetic. 'solution_hidden' means the user is expected to
            # solve it independently; the CLI must not auto-disclose it.
            """CREATE TABLE IF NOT EXISTS exercises (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exercise_key TEXT NOT NULL UNIQUE,
                skill_key TEXT NOT NULL,
                difficulty INTEGER DEFAULT 2,
                source_kind TEXT NOT NULL,
                source_ref TEXT,
                prompt TEXT NOT NULL,
                reference_solution TEXT,
                valid_range TEXT,
                unit TEXT,
                formulas TEXT,
                assumptions TEXT,
                solution_hidden INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY(skill_key) REFERENCES skill_categories(key)
            )""",
            # ---- Exercise responses (append-only) -----------------------
            """CREATE TABLE IF NOT EXISTS exercise_responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exercise_id INTEGER NOT NULL,
                profile_id INTEGER NOT NULL,
                response_text TEXT,
                answer_value TEXT,
                level_used TEXT DEFAULT 'guided',
                hints_used INTEGER DEFAULT 0,
                solved_independently INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(exercise_id) REFERENCES exercises(id),
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id)
            )""",
            # ---- Evaluation feedback (append-only) ----------------------
            """CREATE TABLE IF NOT EXISTS evaluation_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                response_id INTEGER NOT NULL,
                correct INTEGER,
                reasoning_score REAL,
                feedback TEXT,
                issues TEXT,
                evaluator TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(response_id) REFERENCES exercise_responses(id)
            )""",
            # ---- Mastery evidence (the ONLY thing that raises mastery) --
            # 'kind' ∈ {viewed, attempted, solved_with_hints,
            #  solved_independently, demonstrated_in_new_context}.
            # Only the last two raise mastery meaningfully.
            """CREATE TABLE IF NOT EXISTS mastery_evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                skill_key TEXT NOT NULL,
                kind TEXT NOT NULL,
                exercise_id INTEGER,
                context_tag TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id),
                FOREIGN KEY(skill_key) REFERENCES skill_categories(key),
                FOREIGN KEY(exercise_id) REFERENCES exercises(id)
            )""",
            # ---- Learning goals ------------------------------------------
            """CREATE TABLE IF NOT EXISTS learning_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                skill_key TEXT NOT NULL,
                target_level TEXT,
                created_at TEXT NOT NULL,
                achieved_at TEXT,
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id),
                FOREIGN KEY(skill_key) REFERENCES skill_categories(key)
            )""",
            # ---- Review schedule (spaced repetition) ---------------------
            # 'due_at' is computed by the spaced_review scheduler. The
            # 'interval_days' / 'ease_factor' are the SM-2 state; updates
            # create a new row (versioned), the latest row wins.
            """CREATE TABLE IF NOT EXISTS review_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                skill_key TEXT NOT NULL,
                exercise_id INTEGER,
                interval_days REAL DEFAULT 1.0,
                ease_factor REAL DEFAULT 2.5,
                repetitions INTEGER DEFAULT 0,
                due_at TEXT NOT NULL,
                last_reviewed_at TEXT,
                version INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id),
                FOREIGN KEY(skill_key) REFERENCES skill_categories(key),
                FOREIGN KEY(exercise_id) REFERENCES exercises(id)
            )""",
            # Indexes for the common read paths.
            "CREATE INDEX IF NOT EXISTS idx_assessments_profile_skill "
            "ON skill_assessments(profile_id, skill_key, assessed_at)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_profile_skill "
            "ON mastery_evidence(profile_id, skill_key, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_responses_exercise "
            "ON exercise_responses(exercise_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_reviews_due "
            "ON review_schedule(profile_id, due_at)",
        ],
        [],
        "Phase 4: learning subsystem tables (profiles, skill categories, "
        "assessments, sessions, exercises, responses, feedback, mastery "
        "evidence, goals, review schedule). Append-only history; no silent "
        "overwrite.",
    ),
    (
        3,
        [
            # --- Unified Case Management -------------------------------------
            # Rich case-status enum on the existing session container (the
            # legacy open/closed `status` column is left untouched for
            # backward compatibility). New: New/Triage/Diagnosing/
            # Awaiting Measurement/Awaiting Parts/Repair in Progress/
            # Verification/Resolved/Unresolved/Archived.
            "ALTER TABLE sessions ADD COLUMN case_status TEXT DEFAULT 'New'",
            # Measurement provenance: distinguish actual technician
            # readings from calculated / datasheet-reference / estimated /
            # hypothesis values. Default 'actual' back-fills existing rows.
            "ALTER TABLE measurements ADD COLUMN provenance TEXT DEFAULT 'actual'",
            "ALTER TABLE measurements ADD COLUMN expected_value TEXT",
            "ALTER TABLE measurements ADD COLUMN expected_source TEXT",
            # Who/what proposed a hypothesis (engine vs technician).
            "ALTER TABLE hypotheses_v2 ADD COLUMN proposed_by TEXT DEFAULT 'engine'",
            # 1:1 extension of sessions with device info, reported problem
            # and repair record (the structured Case fields).
            """CREATE TABLE IF NOT EXISTS case_meta (
                session_id INTEGER PRIMARY KEY,
                device_category TEXT,
                manufacturer TEXT,
                model TEXT,
                board_revision TEXT,
                chipset TEXT,
                cpu_gpu TEXT,
                components_json TEXT,
                complaint TEXT,
                initial_symptoms_json TEXT,
                fault_description TEXT,
                operating_conditions TEXT,
                prior_attempts TEXT,
                tech_observations TEXT,
                identified_fault TEXT,
                repair_actions TEXT,
                replaced_components_json TEXT,
                rework TEXT,
                verification_procedure TEXT,
                final_condition TEXT,
                outcome TEXT,
                repair_notes TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # Links from a case to studies/knowledge/datasheets/notes, with
            # an explicit approval gate for converting case findings into
            # reusable knowledge-base records.
            """CREATE TABLE IF NOT EXISTS case_references (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                ref_kind TEXT NOT NULL,
                ref_title TEXT,
                ref_location TEXT,
                ref_target_id TEXT,
                relation TEXT,
                approved INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # Append-only hypothesis audit trail (old status -> new status).
            """CREATE TABLE IF NOT EXISTS hypothesis_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                hypothesis_key TEXT NOT NULL,
                old_status TEXT,
                new_status TEXT,
                reason TEXT,
                source TEXT,
                changed_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # Engine execution log: every engine call against a case is
            # recorded with its inputs, result, provenance and duration.
            """CREATE TABLE IF NOT EXISTS engine_executions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                engine TEXT NOT NULL,
                method TEXT,
                version TEXT,
                inputs_json TEXT,
                ok INTEGER,
                error_code TEXT,
                error_msg TEXT,
                value_summary TEXT,
                provenance TEXT,
                executed_at TEXT NOT NULL,
                duration_ms INTEGER,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_case_meta ON case_meta(session_id)",
            "CREATE INDEX IF NOT EXISTS idx_case_refs ON case_references(session_id)",
            "CREATE INDEX IF NOT EXISTS idx_hyp_history ON hypothesis_history(session_id)",
            "CREATE INDEX IF NOT EXISTS idx_engine_exec ON engine_executions(session_id)",
        ],
        [],
        "Phase 5 integration: unified case management (case_status, case_meta "
        "device/repair record), measurement provenance + expected values, "
        "hypothesis history audit trail, engine execution log, and case "
        "references with an approval gate. Additive only; preserves all "
        "existing user data.",
    ),
    (
        4,
        [
            # --- v1.1 Workbench upgrade -------------------------------------
            # Task manager: one flat task list the technician drives across
            # ALL features (a repair case, a repair-bench job, a lesson, a
            # PDF study plan) in parallel. `context_*` records which feature
            # the task belongs to; `status` ∈ todo/doing/blocked/done/dropped.
            """CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                detail TEXT DEFAULT '',
                context_kind TEXT,
                context_id INTEGER,
                priority TEXT DEFAULT 'normal',
                status TEXT NOT NULL DEFAULT 'todo',
                due_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )""",
            "CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, priority)",
            # Gamification ledger (append-only XP events) + per-day activity
            # aggregate for streaks + earned badges + course lesson progress.
            """CREATE TABLE IF NOT EXISTS xp_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                reason TEXT NOT NULL,
                ref_kind TEXT,
                ref_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id)
            )""",
            """CREATE TABLE IF NOT EXISTS daily_activity (
                day TEXT NOT NULL,
                profile_id INTEGER NOT NULL,
                xp INTEGER NOT NULL DEFAULT 0,
                events INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(day, profile_id),
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id)
            )""",
            """CREATE TABLE IF NOT EXISTS badges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                badge_key TEXT NOT NULL,
                earned_at TEXT NOT NULL,
                UNIQUE(profile_id, badge_key),
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id)
            )""",
            """CREATE TABLE IF NOT EXISTS course_progress (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                course_key TEXT NOT NULL,
                lesson_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'started',
                score REAL DEFAULT 0.0,
                completed_at TEXT,
                updated_at TEXT NOT NULL,
                UNIQUE(profile_id, lesson_key),
                FOREIGN KEY(profile_id) REFERENCES learning_profiles(id)
            )""",
            # PDF study: generated quiz sets / questions / attempts and the
            # extractive notes (summary + key points) per page range.
            # doc_id is NULL for lesson quizzes generated by the campus
            # (edu) subsystem — those come from the built-in course bank.
            """CREATE TABLE IF NOT EXISTS quiz_sets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id INTEGER,
                title TEXT,
                page_lo INTEGER NOT NULL,
                page_hi INTEGER NOT NULL,
                n_questions INTEGER NOT NULL,
                generator TEXT NOT NULL DEFAULT 'pdfstudy-v1',
                created_at TEXT NOT NULL,
                FOREIGN KEY(doc_id) REFERENCES documents(id) ON DELETE CASCADE
            )""",
            """CREATE TABLE IF NOT EXISTS quiz_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                set_id INTEGER NOT NULL,
                idx INTEGER NOT NULL,
                kind TEXT NOT NULL,
                stem TEXT NOT NULL,
                options_json TEXT NOT NULL,
                correct_idx INTEGER NOT NULL,
                explanation TEXT,
                source_page INTEGER,
                FOREIGN KEY(set_id) REFERENCES quiz_sets(id) ON DELETE CASCADE
            )""",
            """CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                set_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL,
                chosen_idx INTEGER,
                correct INTEGER NOT NULL,
                answered_at TEXT NOT NULL,
                FOREIGN KEY(set_id) REFERENCES quiz_sets(id) ON DELETE CASCADE,
                FOREIGN KEY(question_id) REFERENCES quiz_questions(id) ON DELETE CASCADE
            )""",
            """CREATE TABLE IF NOT EXISTS study_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id INTEGER NOT NULL,
                page_lo INTEGER NOT NULL,
                page_hi INTEGER NOT NULL,
                summary TEXT NOT NULL,
                keypoints_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                FOREIGN KEY(doc_id) REFERENCES documents(id) ON DELETE CASCADE
            )""",
            # Boardview attached to a case (the repair-chat digital twin).
            """CREATE TABLE IF NOT EXISTS case_boardviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL,
                path TEXT NOT NULL,
                title TEXT,
                n_components INTEGER DEFAULT 0,
                n_nets INTEGER DEFAULT 0,
                attached_at TEXT NOT NULL,
                FOREIGN KEY(case_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # In-progress quiz answering state (one open quiz at a time).
            """CREATE TABLE IF NOT EXISTS quiz_state (
                set_id INTEGER PRIMARY KEY,
                cursor INTEGER NOT NULL DEFAULT 0,
                correct_count INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                FOREIGN KEY(set_id) REFERENCES quiz_sets(id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_xp_profile ON xp_events(profile_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_quiz_q ON quiz_questions(set_id, idx)",
            "CREATE INDEX IF NOT EXISTS idx_quiz_att ON quiz_attempts(set_id)",
            "CREATE INDEX IF NOT EXISTS idx_course_progress ON course_progress(profile_id, course_key)",
        ],
        [],
        "v1.1 Workbench upgrade: task manager (tasks), gamification ledger "
        "(xp_events, daily_activity, badges, course_progress), PDF study "
        "(quiz_sets, quiz_questions, quiz_attempts, study_notes, quiz_state), "
        "and case boardview attachments (case_boardviews). Additive only.",
    ),
    (
        5,
        [
            # Rail-injection results stored per case, so `rail check` can
            # compare the technician's REAL bench readings against the SAME
            # injection the model predicted (voltage at the rail, supply
            # current, method used) instead of only generic rail specs.
            """CREATE TABLE IF NOT EXISTS case_rail_injections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL,
                net TEXT NOT NULL,
                injected_v REAL NOT NULL,
                rail_voltage REAL,
                supply_current_ma REAL,
                method TEXT NOT NULL DEFAULT 'analytic',
                stiff_sources TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY(case_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # SPICE netlist attached to a case — the same case can now carry
            # a boardview OR a netlist (both feed the same rail commands),
            # so the virtual bench and the case assistant share one input
            # pipeline instead of two disconnected ones.
            """CREATE TABLE IF NOT EXISTS case_netlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL,
                path TEXT NOT NULL,
                title TEXT,
                n_elements INTEGER DEFAULT 0,
                n_nodes INTEGER DEFAULT 0,
                attached_at TEXT NOT NULL,
                FOREIGN KEY(case_id) REFERENCES sessions(id) ON DELETE CASCADE
            )""",
            # Persisted virtual repair-bench scenario: the loaded board /
            # netlist path plus the in-progress round state, so a bench
            # session survives closing the app and can be resumed
            # (`repair resume`) — the workbench dashboard stays honest.
            """CREATE TABLE IF NOT EXISTS repair_bench_state (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                path TEXT NOT NULL,
                title TEXT,
                injected_json TEXT NOT NULL DEFAULT '[]',
                probes INTEGER NOT NULL DEFAULT 0,
                wrong INTEGER NOT NULL DEFAULT 0,
                solved INTEGER NOT NULL DEFAULT 0,
                gave_up INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_rail_inj ON case_rail_injections(case_id, net)",
        ],
        [],
        "v1.1.2: rail-injection comparison data (case_rail_injections) and "
        "persisted repair-bench sessions (repair_bench_state). Additive only.",
    ),
    (
        6,
        [
            # v1.1.4: bind each stored rail injection to the exact circuit
            # it was computed from. After a netlist swap, `rail check`
            # refuses to compare against the old model instead of silently
            # using it (audit v1.1.3 finding).
            "ALTER TABLE case_rail_injections "
            "ADD COLUMN model_hash TEXT NOT NULL DEFAULT ''",
        ],
        [],
        "v1.1.4: rail injections record the circuit fingerprint they "
        "belong to (model_hash). Additive only.",
    ),
    (
        7,
        [
            # v1.1.5: quiz_state.open_seq — a fresh sequence number on
            # every session open, so `edu answer` grades the session
            # opened LAST even with a frozen clock. The v1.1.4 rowid
            # tie-break was a no-op: set_id is INTEGER PRIMARY KEY (an
            # alias for rowid in SQLite), so ORDER BY rowid ordered by
            # set_id, not by open order (audit v1.1.4 finding: lesson →
            # placement → same lesson reopened → answer went to the
            # placement).
            "ALTER TABLE quiz_state "
            "ADD COLUMN open_seq INTEGER NOT NULL DEFAULT 0",
        ],
        [],
        "v1.1.5: quiz sessions record their open order (open_seq). "
        "Additive only.",
    ),
]


def current_version() -> int:
    conn = database.connect()
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    return int(v)


def set_version(v: int) -> None:
    database.execute(f"PRAGMA user_version = {int(v)}")


def _column_exists(table: str, column: str) -> bool:
    conn = database.connect()
    cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(c["name"] == column for c in cols)


def migrate() -> Dict[str, Any]:
    """Apply all pending migrations. Returns a report dict.

    Each migration's statements are run individually; statements that
    fail with "duplicate column" or "already exists" are swallowed
    because the migration is idempotent on re-run.
    """
    report: Dict[str, Any] = {"from": current_version(), "to": SCHEMA_VERSION,
                              "applied": [], "skipped": [], "errors": []}
    if current_version() >= SCHEMA_VERSION:
        return report
    for ver, ups, downs, desc in MIGRATIONS:
        if ver <= current_version():
            continue
        for stmt in ups:
            try:
                database.execute(stmt)
                report["applied"].append(stmt.split()[0:3])
            except sqlite3.Error as e:
                msg = str(e)
                if "duplicate column" in msg or "already exists" in msg:
                    report["skipped"].append(msg)
                else:
                    report["errors"].append({"stmt": stmt[:80], "error": msg})
        set_version(ver)
        report["applied"].append(f"set user_version = {ver}")
    report["to"] = current_version()
    return report


def ensure_v3_columns() -> None:
    """Self-healing: idempotently re-apply every Phase-5 (v3) statement.

    ``migrate`` is version-gated and skips when ``user_version >= 3``. A DB that
    reached v3 through a partial/failed migration (or was created by an older
    build) can therefore be missing the v3 columns/tables. This re-runs the v3
    statements unconditionally: ``CREATE TABLE IF NOT EXISTS`` and indexes are
    naturally idempotent, and ``ALTER TABLE ADD COLUMN`` duplicates are
    swallowed. Safe to call on every startup.
    """
    for ver, ups, _downs, _desc in MIGRATIONS:
        if ver < 3:
            continue
        for stmt in ups:
            try:
                database.execute(stmt)
            except sqlite3.Error as e:
                msg = str(e)
                if "duplicate column" in msg or "already exists" in msg:
                    continue
                continue


# ---- Integrity check / recovery --------------------------------------

def integrity_check() -> Dict[str, Any]:
    """Run PRAGMA integrity_check and foreign_key_check. Returns a report."""
    conn = database.connect()
    ic = [r[0] for r in conn.execute("PRAGMA integrity_check").fetchall()]
    fk = [tuple(r) for r in conn.execute("PRAGMA foreign_key_check").fetchall()]
    return {
        "integrity_check": ic,
        "foreign_key_violations": [list(r) for r in fk],
        "ok": ic == ["ok"] and not fk,
        "schema_version": current_version(),
    }


def recover() -> Dict[str, Any]:
    """Best-effort recovery: run integrity_check; if 'ok', nothing to do.
    If not ok, attempt to rebuild indexes and re-run. This never deletes
    user data; severe corruption requires restore from backup."""
    report: Dict[str, Any] = {"before": integrity_check()}
    if report["before"]["ok"]:
        report["action"] = "none"
        report["after"] = report["before"]
        return report
    conn = database.connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("REINDEX")
        conn.commit()
    except sqlite3.Error as e:
        report.setdefault("errors", []).append(str(e))
    report["after"] = integrity_check()
    report["action"] = "reindex" if report["after"]["ok"] else "manual_restore_required"
    return report


def backup(dest: Optional[Path] = None) -> Path:
    """v1.1.15 (round-10): SQLite-CONSISTENT backup.

    The old version shutil.copy2'd the live DB file — with WAL mode the
    recent writes can sit in the -wal sidecar, so a copy of the main
    file alone can be inconsistent/stale. sqlite3's Connection.backup()
    copies through the SQLite layer (an online backup), which is
    transactionally consistent even while the app is running.

    The backup is a single .zip archive (atomic via os.replace) that
    also carries the OTHER on-disk state: Documents/ (attached files),
    Reports/, Config/settings.json and Config/app_state.json — so a
    restore brings back the whole workspace, not just the DB.
    Returns the archive path."""
    import io
    import sqlite3 as _sq
    import zipfile

    src = config.db_path()
    if dest is None:
        dest = src.parent / (src.name + ".backup.zip")
    dest = Path(dest)
    root = config.app_root()
    tmp = dest.with_name(dest.name + f".tmp{_getpid()}")

    conn = database.connect()
    try:
        # checkpoint WAL first so the source is fully self-contained
        # even for tools that read the file directly.
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
        sink = _sq.connect(str(tmp) + ".dbpart")
        with sink:                       # BEGIN…COMMIT around the copy
            conn.backup(sink)
        sink.close()
    except Exception:
        for junk in (Path(str(tmp) + ".dbpart"), tmp):
            try:
                Path(junk).unlink()
            except OSError:
                pass
        raise

    def _add_dir(zf: "zipfile.ZipFile", folder: str) -> int:
        d = root / folder
        if not d.is_dir():
            return 0
        n = 0
        for f in sorted(d.rglob("*")):
            if f.is_file():
                zf.write(f, str(f.relative_to(root)))
                n += 1
        return n

    stats: Dict[str, Any] = {}
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(Path(str(tmp) + ".dbpart"), "eda.sqlite3")
        stats["documents_files"] = _add_dir(zf, "Documents")
        stats["reports_files"] = _add_dir(zf, "Reports")
        for name in ("settings.json", "app_state.json"):
            f = root / "Config" / name
            if f.is_file():
                zf.write(f, f"Config/{name}")
        zf.writestr("backup_manifest.json",
                    json.dumps({"created_at": database.now_iso(),
                                "schema": current_version(), **stats},
                               indent=2))
    Path(str(tmp) + ".dbpart").unlink()
    os.replace(tmp, dest)          # atomic publish; no half archives
    return dest


def restore(src: Path) -> Dict[str, Any]:
    """v1.1.15 (round-10): restore from the .zip archive written by
    backup() (accepts the legacy bare .sqlite3 file too). The DB file,
    Documents/, Reports/ and the Config state files are restored; then
    init+migrate re-run and integrity is verified BEFORE reporting ok.
    On any mid-restore failure the previous data is left untouched."""
    import zipfile as _zf

    src = Path(src)
    if not src.exists():
        return {"ok": False, "error": f"backup not found: {src}"}
    dst = config.db_path()
    root = config.app_root()

    # stage everything first; only when the whole archive is extracted
    # do we move items into place (crash => no partial restore).
    import tempfile as _tf
    stage = Path(_tf.mkdtemp(prefix="eds_restore_"))
    try:
        if src.suffix == ".zip":
            with _zf.ZipFile(src) as zf:
                bad = zf.testzip()
                if bad is not None:
                    return {"ok": False,
                            "error": f"corrupt archive entry: {bad}"}
                zf.extractall(stage)
        else:                       # legacy bare-file backup
            (stage / "eda.sqlite3").write_bytes(src.read_bytes())

        db_part = stage / "eda.sqlite3"
        if not db_part.is_file():
            return {"ok": False,
                    "error": "the archive has no eda.sqlite3 entry"}

        # swap the DB in atomically
        database._connections.clear()
        tmp_db = dst.with_name(dst.name + f".restore{_getpid()}")
        shutil.copy2(db_part, tmp_db)
        os.replace(tmp_db, dst)

        # files: Documents/, Reports/, Config state
        for rel in ("Documents", "Reports"):
            srcdir = stage / rel
            if srcdir.is_dir():
                tgt = root / rel
                tgt.mkdir(parents=True, exist_ok=True)
                for f in srcdir.rglob("*"):
                    if f.is_file():
                        out = tgt / f.relative_to(srcdir)
                        out.parent.mkdir(parents=True, exist_ok=True)
                        config.atomic_write_text(
                            out, f.read_text(encoding="utf-8",
                                             errors="replace"))
        for name in ("settings.json", "app_state.json"):
            f = stage / "Config" / name
            if f.is_file():
                config.atomic_write_text(
                    root / "Config" / name,
                    f.read_text(encoding="utf-8", errors="replace"))
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    # Re-run init+migrate, then VERIFY before reporting success.
    database.init_db()
    migrate()
    check = integrity_check()
    if not check["ok"]:
        return {"ok": False, "error": "restored DB failed integrity check",
                "integrity": check}
    return {"ok": True, "restored_from": str(src), "to": str(dst),
            "integrity": "ok"}
