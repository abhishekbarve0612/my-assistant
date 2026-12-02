"""What happens to each table when the owner exports, deletes, or restores data.

Every table must be listed here: a test fails when a new one is not, so a later task cannot
add records that silently escape export or deletion. Deletion follows declared foreign keys
(see deletion.py), so a new child table is erased with its parent without being named here.
"""

from __future__ import annotations

import hashlib
import sqlite3

# Exported with `WHERE owner_id = ?`.
OWNER_TABLES = {
    "notebooks", "notebook_pages", "notebook_documents", "notebook_checkpoints",
    "notebook_drafts", "notebook_assistance", "notebook_assistance_events",
    "notebook_study_guides", "letter_commitments", "letter_settings",
    "audit_runs", "audit_sources", "audit_units", "audit_coverage", "audit_findings",
    "audit_reviews", "audit_charges",
    "teaching_boards", "teaching_board_events",
    "learning_mission_runs", "learning_mission_events", "learning_mission_activities",
    "learning_activity_runs", "learning_activity_events", "learning_task_exposures",
    "attempt_contexts",
    "stuck_episodes", "stuck_events",
    "note_revision_manifests", "note_learning_overlays",
    "habit_experiments", "habit_checkins",
    "communication_rehearsals", "communication_rehearsal_turns",
    "action_transitions", "actions", "attempt_feedback", "attempts", "bookmarks",
    "budget_discrepancies", "budget_policies", "budget_reservations", "catch_up_cards",
    "checkin_proposals", "continuity_settings", "daily_plans", "disputes", "goals",
    "library_nodes", "library_trees", "memory_records", "model_batches", "model_calls",
    "thread_summaries", "mentor_suggestions", "messages",
    "note_chunks", "note_revisions", "owner_settings", "personal_practices",
    "profile_proposals", "profiles", "provenance_links", "recall_items", "recall_reviews",
    "reflections", "reminder_settings", "research_settings", "reminders", "repair_proposals",
    "retrieval_misses",
    "routine_items", "source_chunks", "source_folders", "source_revisions", "sources",
    "study_session_workspaces", "study_sessions", "threads", "turn_calls", "turn_events",
    "turns", "usefulness_signals", "weekly_checkins", "wellbeing_signals", "workspaces",
    "deletions", "note_reviews", "review_marks", "onboarding_turns", "evening_summaries",
    "interview_questions", "interview_sessions", "interview_events", "interview_reviews",
    "interview_scores", "misconceptions", "misconception_evidence", "misconception_scans",
    "exercises", "thread_intentions", "parked_tangents", "explanation_preferences", "decisions",
    "attempt_rewrites", "workshops", "workshop_steps", "workshop_submissions", "preparations",
    "lookback_settings", "lookbacks", "mail_items", "mail_seen", "model_choices",
    "voice_settings", "memory_proposals", "lab_runs", "dsa_problems", "dsa_briefs",
    "dsa_sessions", "dsa_events", "dsa_revisits", "debriefs", "debrief_feedback",
    "debrief_settings", "ide_links", "ide_events", "ide_settings", "practice_sessions",
    "practice_wishes", "practice_drafts", "job_preps", "note_builds", "note_reads", "note_drafts",
    "interview_score_checks", "learning_maps", "map_nodes", "map_links", "learn_sessions",
    "learn_checks", "daily_sessions", "map_breakdowns", "map_node_notes",
    "study_rules", "engine_runs", "engine_steps", "memory_settings", "memory_passes",
    "message_memories", "follow_ups", "episodes", "study_vaults",
    "correspondents", "letters", "letter_messages", "letter_proposals", "letter_drafts",
    "session_recaps",
}  # fmt: skip

# Tables without an owner column, exported through their parent: (column, parent table).
CHILD_TABLES = {
    "daily_plan_revisions": ("plan_id", "daily_plans"),
    "source_folder_workspaces": ("folder_id", "source_folders"),
    "interview_question_versions": ("question_id", "interview_questions"),
    "interview_question_sources": ("question_id", "interview_questions"),
    "map_edges": ("map_id", "learning_maps"),
    "map_resources": ("node_id", "map_nodes"),
    "map_related": ("map_id", "learning_maps"),
}

# Never exported. Backups (whole-database copies) still contain them.
EXCLUDED = {
    "owners": "exported as the manifest's owner entry",
    "auth_sessions": "sign-in sessions are credentials",
    "owner_credentials": "the passphrase hash is a credential",
    "login_failures": "rate-limit bookkeeping",
    "calendar_links": "calendar access is not carried by exports or restores",
    "calendar_events": "a mirror of events in the owner's Google calendar",
    "capture_tokens": "capture tokens are credentials; make new ones after a restore",
    "mail_links": "mail access (and its sign-in state) is not carried by exports or restores",
    "study_mail_links": "study mail OAuth state is reconnected after a restore",
    "operation_receipts": "retry bookkeeping",
    "jobs": "queue bookkeeping; results live in their own records",
    "schema_version": "recorded in the manifest",
    "push_subscriptions": "a device's push address; the phone subscribes again after a restore",
    "chunk_embeddings": "derived vectors; the embed task rebuilds them after a restore",
    "telegram_links": "a chat link is like a sign-in; link the chat again after a restore",
    "telegram_codes": "one-time link codes are credentials",
    "telegram_state": "the bot's poll position",
    "telegram_sent": "which daily Telegram messages went out; bookkeeping",
    "leetcode_index": "LeetCode's public problem list; fetched again when needed",
    "leetcode_state": "LeetCode fetch bookkeeping (daily count, back-off, list age)",
    "ide_devices": "editor keys are credentials; pair the editor again after a restore",
    "ide_files": "short-lived copies of files that live in his own project folder",
    "connection_checks": "the latest connection test results; run the tests again",
    "note_points": "points read from source chunks; read again when a note is next made",
    "chunk_contexts": "derived context sentences; the contextualize job writes them again",
    "section_summaries": "derived summaries; the summaries job writes them again",
    "context_sizes": "per-turn context size diagnostics",
    "turn_traces": "debug copies of whole prompts, kept 30 days; removed with their turn",
    "study_traces": "sealed debug copies of Study Coach prompts, kept 30 days",
}

# Derived full-text indexes that are not exported and are rebuilt by their jobs.
DERIVED_FTS = ("chunk_contexts_fts", "section_summaries_fts")

# Full-text indexes rebuilt from source_chunks and note_chunks, with their shadow tables.
FTS_INDEXES = ("source_chunks_fts", "source_chunks_tri", "note_chunks_fts", "note_chunks_tri")
FTS_SHADOWS = ("", "_config", "_data", "_docsize", "_idx", "_content")
FTS_TABLES = {
    f"{index}{suffix}" for index in FTS_INDEXES + DERIVED_FTS for suffix in FTS_SHADOWS
}

# Kept when a workspace or record is deleted: spending records without prompt text.
LEDGER = {"budget_reservations", "budget_discrepancies", "budget_policies"}


def unclassified(names: set[str]) -> set[str]:
    known = OWNER_TABLES | set(CHILD_TABLES) | set(EXCLUDED) | FTS_TABLES
    return {name for name in names if name not in known and not name.startswith("sqlite_")}


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def workspace_tables(conn: sqlite3.Connection) -> list[str]:
    """Ordinary tables with a workspace_id column."""
    names = [
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
        if row[0] not in FTS_TABLES and not row[0].startswith("sqlite_")
    ]
    return [name for name in names if "workspace_id" in columns(conn, name)]


def blob_columns(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """(table, column) pairs that hold blob digests."""
    found = []
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
        if name in FTS_TABLES:
            continue
        for column in columns(conn, name):
            if column == "blob_digest" or column.endswith("_blob_digest"):
                found.append((name, column))
    return found


def referenced_digests(conn: sqlite3.Connection) -> set[str]:
    digests: set[str] = set()
    for table, column in blob_columns(conn):
        digests.update(
            row[0]
            for row in conn.execute(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL")
        )
    return digests


def rebuild_indexes(conn: sqlite3.Connection, bases: set[str]) -> None:
    """Rebuild the full-text indexes over source_chunks and/or note_chunks."""
    for index in FTS_INDEXES:
        if any(index.startswith(base) for base in bases):
            conn.execute(f"INSERT INTO {index}({index}) VALUES ('rebuild')")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
