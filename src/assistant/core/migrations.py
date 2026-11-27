"""Schema migrations. Each step runs once, in order, inside one transaction.

Later plan tasks append their own steps; a step is never edited after it ships.
Parallel workstreams own separate version ranges (see docs/build/workstreams.md), so a
database can be missing a lower version than its highest one: every unapplied step runs,
in version order.
"""

import sqlite3

from assistant.core.db import Database, UnsupportedSchemaError

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE owners (
            id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            timezone TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE auth_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            revoked_at TEXT
        );
        CREATE TABLE study_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            started_at TEXT NOT NULL,
            last_foreground_at TEXT NOT NULL,
            closed_at TEXT
        );
        CREATE INDEX study_sessions_open ON study_sessions(owner_id, closed_at);
        CREATE TABLE workspaces (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            archived_at TEXT
        );
        CREATE INDEX workspaces_owner ON workspaces(owner_id);
        CREATE TABLE threads (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'tutor',
            created_at TEXT NOT NULL
        );
        CREATE INDEX threads_scope ON threads(owner_id, workspace_id);
        CREATE TABLE operation_receipts (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            request_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, request_id)
        );
        CREATE TABLE provenance_links (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            from_kind TEXT NOT NULL,
            from_id TEXT NOT NULL,
            to_kind TEXT NOT NULL,
            to_id TEXT NOT NULL,
            relation TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX provenance_from ON provenance_links(owner_id, from_kind, from_id);
        CREATE INDEX provenance_to ON provenance_links(owner_id, to_kind, to_id);
        """,
    ),
    (
        2,
        """
        CREATE TABLE owner_credentials (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            passphrase_hash TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE login_failures (
            id INTEGER PRIMARY KEY,
            failed_at TEXT NOT NULL
        );
        CREATE TABLE owner_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            directness TEXT NOT NULL,
            initiative TEXT NOT NULL,
            detail TEXT NOT NULL,
            language TEXT NOT NULL,
            timezone TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        3,
        """
        CREATE TABLE budget_policies (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            session_limit_microusd INTEGER NOT NULL CHECK (session_limit_microusd > 0),
            day_limit_microusd INTEGER NOT NULL CHECK (day_limit_microusd > 0),
            updated_at TEXT NOT NULL
        );
        CREATE TABLE budget_reservations (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            study_session_id TEXT NOT NULL REFERENCES study_sessions(id),
            local_day TEXT NOT NULL,
            request_id TEXT NOT NULL,
            purpose TEXT NOT NULL,
            held_microusd INTEGER NOT NULL CHECK (held_microusd >= 0),
            charged_microusd INTEGER NOT NULL CHECK (charged_microusd >= 0),
            actual_microusd INTEGER,
            state TEXT NOT NULL CHECK (state IN ('held', 'observed', 'missing', 'released')),
            price_as_of TEXT,
            usage_json TEXT,
            created_at TEXT NOT NULL,
            reconciled_at TEXT,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX budget_reservations_day ON budget_reservations(owner_id, local_day);
        CREATE INDEX budget_reservations_session
            ON budget_reservations(owner_id, study_session_id);
        CREATE TABLE budget_discrepancies (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            reservation_id TEXT NOT NULL REFERENCES budget_reservations(id),
            held_microusd INTEGER NOT NULL,
            actual_microusd INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            acknowledged_at TEXT
        );
        """,
    ),
    (
        4,
        """
        CREATE TABLE jobs (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            request_id TEXT NOT NULL,
            input_revision TEXT,
            study_session_id TEXT REFERENCES study_sessions(id),
            origin_turn_id TEXT,
            reservation_id TEXT REFERENCES budget_reservations(id),
            state TEXT NOT NULL CHECK (state IN (
                'queued', 'running', 'succeeded', 'failed', 'cancelled', 'needs_reconciliation'
            )),
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 2,
            lease_owner TEXT,
            lease_expires_at TEXT,
            dispatched_at TEXT,
            result_json TEXT,
            error_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX jobs_queue ON jobs(state, created_at);
        CREATE INDEX jobs_owner ON jobs(owner_id, workspace_id);
        """,
    ),
    # Workstream B (200-299): the library.
    (
        200,
        """
        CREATE TABLE library_trees (
            workspace_id TEXT PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            revision TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE library_nodes (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            parent_id TEXT REFERENCES library_nodes(id),
            kind TEXT NOT NULL CHECK (kind IN ('folder', 'study_guide', 'my_note')),
            title TEXT NOT NULL,
            name_key TEXT NOT NULL,
            position INTEGER NOT NULL,
            current_revision_id TEXT,
            trashed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX library_nodes_children
            ON library_nodes(owner_id, workspace_id, parent_id, position);
        CREATE TABLE note_revisions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
            number INTEGER NOT NULL,
            title TEXT NOT NULL,
            format TEXT NOT NULL CHECK (format IN ('html', 'markdown')),
            blob_digest TEXT NOT NULL,
            size INTEGER NOT NULL,
            author TEXT NOT NULL CHECK (author IN ('owner', 'assistant')),
            review_id TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (note_id, number)
        );
        """,
    ),
    # Workstream C (coaching and reminders) owns versions 300-399.
    (
        300,
        """
        CREATE TABLE goals (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            personal INTEGER NOT NULL DEFAULT 0,
            state TEXT NOT NULL CHECK (state IN ('active', 'paused', 'achieved', 'dropped')),
            revision TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX goals_scope ON goals(owner_id, workspace_id);
        CREATE TABLE actions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            goal_id TEXT REFERENCES goals(id),
            kind TEXT NOT NULL CHECK (
                kind IN ('suggestion', 'commitment', 'open_question', 'todo')
            ),
            title TEXT NOT NULL,
            reason TEXT NOT NULL,
            minutes INTEGER NOT NULL CHECK (minutes >= 0),
            finish_condition TEXT NOT NULL,
            smaller_version TEXT,
            smaller_minutes INTEGER,
            origin_message_id TEXT,
            created_by TEXT NOT NULL CHECK (created_by IN ('assistant', 'owner')),
            personal INTEGER NOT NULL DEFAULT 0,
            state TEXT NOT NULL CHECK (state IN (
                'suggested', 'accepted', 'in_progress', 'completed', 'deferred', 'dropped'
            )),
            deferred_until TEXT,
            due_at TEXT,
            refs_json TEXT NOT NULL DEFAULT '[]',
            planned_on TEXT,
            revision TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX actions_scope ON actions(owner_id, workspace_id, state);
        CREATE INDEX actions_goal ON actions(owner_id, goal_id);
        CREATE TABLE action_transitions (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            action_id TEXT NOT NULL REFERENCES actions(id) ON DELETE CASCADE,
            from_state TEXT NOT NULL,
            to_state TEXT NOT NULL,
            at TEXT NOT NULL
        );
        CREATE INDEX action_transitions_time ON action_transitions(owner_id, at);
        CREATE TABLE daily_plans (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            local_date TEXT NOT NULL,
            revision TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, workspace_id, local_date)
        );
        CREATE TABLE daily_plan_revisions (
            plan_id TEXT NOT NULL REFERENCES daily_plans(id) ON DELETE CASCADE,
            revision TEXT NOT NULL,
            available_minutes INTEGER NOT NULL CHECK (available_minutes >= 0),
            items_json TEXT NOT NULL,
            missed_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (plan_id, revision)
        );
        CREATE TABLE weekly_checkins (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            week_start TEXT NOT NULL,
            summary_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (owner_id, week_start)
        );
        CREATE TABLE checkin_proposals (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            checkin_id TEXT NOT NULL REFERENCES weekly_checkins(id) ON DELETE CASCADE,
            goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
            change TEXT NOT NULL,
            reason TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('suggested', 'accepted', 'declined')),
            decided_at TEXT
        );
        """,
    ),
    # 100-199: conversations (workstream A).
    (
        100,
        """
        CREATE TABLE turns (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            request_id TEXT NOT NULL,
            role TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('running', 'completed', 'stopped', 'failed')),
            study_session_id TEXT REFERENCES study_sessions(id),
            user_message_id TEXT NOT NULL,
            assistant_message_id TEXT,
            last_seq INTEGER NOT NULL DEFAULT 0,
            error_json TEXT,
            created_at TEXT NOT NULL,
            finished_at TEXT,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX turns_thread ON turns(owner_id, thread_id, created_at);
        CREATE UNIQUE INDEX turns_one_running ON turns(thread_id) WHERE state = 'running';
        CREATE TABLE messages (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
            turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            text TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('complete', 'partial')),
            answered_as TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (thread_id, ordinal)
        );
        CREATE TABLE turn_events (
            turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (turn_id, seq)
        );
        CREATE TABLE turn_calls (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
            round INTEGER NOT NULL,
            model TEXT NOT NULL,
            reservation_id TEXT REFERENCES budget_reservations(id),
            state TEXT NOT NULL CHECK (state IN ('reserved', 'dispatched', 'settled')),
            dispatched INTEGER NOT NULL DEFAULT 0,
            usage_json TEXT,
            charged_microusd INTEGER,
            created_at TEXT NOT NULL,
            settled_at TEXT,
            UNIQUE (turn_id, round)
        );
        CREATE INDEX turn_calls_open ON turn_calls(state);
        """,
    ),
    # 400-499: learning and continuity (workstream D).
    (
        400,
        """
        CREATE TABLE attempts (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            study_session_id TEXT REFERENCES study_sessions(id),
            action_id TEXT,
            prompt TEXT NOT NULL,
            answer TEXT NOT NULL,
            hints_used INTEGER NOT NULL CHECK (hints_used >= 0),
            evidence_type TEXT NOT NULL CHECK (evidence_type IN (
                'self_report', 'artifact_submitted', 'rubric_reviewed', 'execution_checked'
            )),
            source_refs_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX attempts_scope ON attempts(owner_id, workspace_id, created_at);
        CREATE TABLE attempt_feedback (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
            text TEXT NOT NULL,
            rubric TEXT,
            origin TEXT NOT NULL CHECK (origin IN ('model', 'owner', 'rule')),
            created_at TEXT NOT NULL
        );
        CREATE INDEX attempt_feedback_attempt ON attempt_feedback(attempt_id);
        CREATE TABLE repair_proposals (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            attempt_id TEXT NOT NULL UNIQUE REFERENCES attempts(id) ON DELETE CASCADE,
            feedback_id TEXT NOT NULL REFERENCES attempt_feedback(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            prompt TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('suggested', 'accepted', 'dismissed')),
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE TABLE disputes (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            target_kind TEXT NOT NULL,
            target_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX disputes_target ON disputes(owner_id, target_kind, target_id);
        CREATE TABLE usefulness_signals (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            target_kind TEXT NOT NULL,
            target_id TEXT NOT NULL,
            useful INTEGER NOT NULL CHECK (useful IN (0, 1)),
            updated_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, target_kind, target_id)
        );
        CREATE TABLE recall_items (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            question TEXT NOT NULL,
            answer_hint TEXT NOT NULL,
            origin_json TEXT NOT NULL,
            interval_days INTEGER NOT NULL,
            due_on TEXT,
            state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'dismissed')),
            personal INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX recall_items_due ON recall_items(owner_id, state, due_on);
        CREATE TABLE recall_reviews (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            item_id TEXT NOT NULL REFERENCES recall_items(id) ON DELETE CASCADE,
            passed INTEGER NOT NULL,
            interval_before INTEGER NOT NULL,
            interval_after INTEGER NOT NULL,
            reviewed_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE study_session_workspaces (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            study_session_id TEXT NOT NULL REFERENCES study_sessions(id),
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            first_used_at TEXT NOT NULL,
            bookmark_job_id TEXT,
            swept_at TEXT,
            PRIMARY KEY (study_session_id, workspace_id)
        );
        CREATE INDEX study_session_workspaces_pending
            ON study_session_workspaces(owner_id, swept_at);
        CREATE TABLE bookmarks (
            seq INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            revision TEXT NOT NULL UNIQUE,
            parent_revision TEXT,
            resolved_json TEXT NOT NULL,
            difficulty TEXT,
            next_step TEXT NOT NULL,
            refs_json TEXT NOT NULL,
            origin TEXT NOT NULL CHECK (origin IN ('owner', 'assistant', 'fallback')),
            study_session_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX bookmarks_scope ON bookmarks(owner_id, workspace_id, seq);
        CREATE TABLE profiles (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            data_json TEXT NOT NULL,
            revision TEXT NOT NULL,
            onboarded_at TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE profile_proposals (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            field TEXT NOT NULL,
            value_json TEXT NOT NULL,
            reason TEXT NOT NULL,
            origin_message_id TEXT,
            refs_json TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('proposed', 'accepted', 'dismissed')),
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE INDEX profile_proposals_open ON profile_proposals(owner_id, state);
        CREATE TABLE memory_records (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            text TEXT NOT NULL,
            refs_json TEXT NOT NULL,
            personal INTEGER NOT NULL DEFAULT 0,
            origin TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('active', 'forgotten')),
            revision TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            forgotten_at TEXT
        );
        CREATE INDEX memory_records_scope ON memory_records(owner_id, state);
        CREATE TABLE continuity_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            memory_enabled INTEGER NOT NULL,
            personal_in_learning INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        201,
        """
        CREATE TABLE source_folders (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            path TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('web_notes', 'plain')),
            scan_interval_s INTEGER NOT NULL CHECK (scan_interval_s >= 60),
            last_scan_at TEXT,
            last_scan_job_id TEXT,
            last_report_json TEXT,
            created_at TEXT NOT NULL,
            removed_at TEXT
        );
        CREATE UNIQUE INDEX source_folders_path ON source_folders(owner_id, path)
            WHERE removed_at IS NULL;
        CREATE TABLE source_folder_workspaces (
            folder_id TEXT NOT NULL REFERENCES source_folders(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            PRIMARY KEY (folder_id, workspace_id)
        );
        CREATE TABLE sources (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            folder_id TEXT REFERENCES source_folders(id),
            folder_key TEXT,
            kind TEXT NOT NULL CHECK (kind IN ('html', 'markdown', 'text', 'pdf')),
            name TEXT NOT NULL,
            origin_json TEXT NOT NULL,
            current_revision_id TEXT,
            state TEXT NOT NULL CHECK (state IN ('active', 'inactive', 'deleted')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK ((workspace_id IS NULL) != (folder_id IS NULL))
        );
        CREATE UNIQUE INDEX sources_folder_key ON sources(folder_id, folder_key)
            WHERE folder_id IS NOT NULL;
        CREATE UNIQUE INDEX sources_upload_name ON sources(owner_id, workspace_id, name)
            WHERE workspace_id IS NOT NULL AND state != 'deleted';
        CREATE TABLE source_revisions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            number INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            blob_digest TEXT NOT NULL,
            size INTEGER NOT NULL,
            extraction_version INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (source_id, number)
        );
        CREATE TABLE source_chunks (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            revision_id TEXT NOT NULL REFERENCES source_revisions(id) ON DELETE CASCADE,
            location_id TEXT NOT NULL,
            heading TEXT NOT NULL,
            text TEXT NOT NULL,
            page INTEGER,
            ordinal INTEGER NOT NULL,
            UNIQUE (revision_id, location_id)
        );
        CREATE INDEX source_chunks_source ON source_chunks(source_id, revision_id);
        """,
    ),
    (
        401,
        """
        CREATE TABLE routine_items (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN (
                'eye_break', 'stretch', 'lunch', 'wind_down', 'custom'
            )),
            title TEXT NOT NULL,
            schedule_json TEXT NOT NULL,
            enabled INTEGER NOT NULL,
            personal INTEGER NOT NULL DEFAULT 1,
            revision TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX routine_items_built_in ON routine_items(owner_id, kind)
            WHERE kind != 'custom';
        CREATE TABLE personal_practices (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            goal_id TEXT NOT NULL,
            title TEXT NOT NULL,
            minutes INTEGER NOT NULL,
            smaller_version TEXT NOT NULL,
            smaller_minutes INTEGER NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('active', 'paused')),
            personal INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE mentor_suggestions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            practice_id TEXT REFERENCES personal_practices(id) ON DELETE CASCADE,
            goal_id TEXT NOT NULL,
            local_date TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('practice', 'rest')),
            text TEXT NOT NULL,
            minutes INTEGER NOT NULL,
            smaller_version TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN (
                'suggested', 'accepted', 'done', 'skipped', 'withdrawn'
            )),
            action_id TEXT,
            signal_mark INTEGER NOT NULL DEFAULT 0,
            personal INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE INDEX mentor_suggestions_day ON mentor_suggestions(owner_id, local_date);
        CREATE TABLE wellbeing_signals (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('tired', 'pain', 'illness', 'stop')),
            goal_id TEXT,
            note TEXT,
            local_date TEXT NOT NULL,
            personal INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE INDEX wellbeing_signals_day ON wellbeing_signals(owner_id, local_date);
        CREATE TABLE reflections (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            summary TEXT NOT NULL,
            next_step TEXT,
            crisis INTEGER NOT NULL DEFAULT 0,
            personal INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE INDEX reflections_owner ON reflections(owner_id, created_at)
        """,
    ),
    (
        402,
        """
        CREATE TABLE note_reviews (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
            note_revision TEXT NOT NULL REFERENCES note_revisions(id) ON DELETE CASCADE,
            format TEXT NOT NULL CHECK (format IN ('html', 'markdown')),
            rubric TEXT NOT NULL,
            summary TEXT,
            polished TEXT,
            against_json TEXT NOT NULL,
            attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
            state TEXT NOT NULL CHECK (state IN ('ready', 'accepted')),
            accepted_revision TEXT,
            accept_request_id TEXT,
            accept_result_json TEXT,
            created_at TEXT NOT NULL,
            accepted_at TEXT
        );
        CREATE INDEX note_reviews_note ON note_reviews(owner_id, note_id, created_at);
        CREATE TABLE review_marks (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES note_reviews(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('mistake', 'missed', 'clarity', 'good')),
            start_at INTEGER NOT NULL,
            end_at INTEGER NOT NULL,
            quote TEXT NOT NULL,
            message TEXT NOT NULL,
            suggestion TEXT,
            source_ref_json TEXT
        );
        CREATE INDEX review_marks_review ON review_marks(review_id, position)
        """,
    ),
    (
        403,
        """
        CREATE TABLE onboarding_turns (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            request_id TEXT NOT NULL,
            topic TEXT,
            message TEXT NOT NULL,
            reply TEXT NOT NULL,
            care INTEGER NOT NULL DEFAULT 0,
            proposals_json TEXT NOT NULL,
            personal INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX onboarding_turns_owner ON onboarding_turns(owner_id, created_at);
        ALTER TABLE mentor_suggestions ADD COLUMN worded INTEGER NOT NULL DEFAULT 0;
        CREATE TABLE bookmarks_next (
            seq INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            revision TEXT NOT NULL UNIQUE,
            parent_revision TEXT,
            resolved_json TEXT NOT NULL,
            difficulty TEXT,
            next_step TEXT NOT NULL,
            refs_json TEXT NOT NULL,
            origin TEXT NOT NULL CHECK (origin IN ('owner', 'assistant', 'fallback', 'model')),
            study_session_id TEXT,
            created_at TEXT NOT NULL
        );
        INSERT INTO bookmarks_next SELECT * FROM bookmarks;
        DROP TABLE bookmarks;
        ALTER TABLE bookmarks_next RENAME TO bookmarks;
        CREATE INDEX bookmarks_scope ON bookmarks(owner_id, workspace_id, seq)
        """,
    ),
    (
        301,
        """
        CREATE TABLE reminder_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            settings_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE reminders (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            target_kind TEXT NOT NULL CHECK (
                target_kind IN ('action', 'routine', 'weekly_checkin', 'morning_prompt')
            ),
            target_id TEXT NOT NULL,
            occurrence TEXT NOT NULL,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            is_action INTEGER NOT NULL,
            on_calendar INTEGER NOT NULL,
            due_at TEXT NOT NULL,
            original_due_at TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN (
                'scheduled', 'delivered', 'snoozed', 'skipped', 'missed', 'held', 'withdrawn'
            )),
            channel_refs_json TEXT NOT NULL DEFAULT '{}',
            delivered_at TEXT,
            catch_up_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, target_kind, target_id, occurrence)
        );
        CREATE INDEX reminders_due ON reminders(owner_id, state, due_at);
        CREATE TABLE catch_up_cards (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            items_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            dismissed_at TEXT
        );
        CREATE TABLE calendar_links (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            state TEXT NOT NULL CHECK (state IN ('pending', 'connected', 'disconnected')),
            calendar_name TEXT NOT NULL,
            calendar_id TEXT,
            oauth_state TEXT,
            code_verifier TEXT,
            connected_at TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE calendar_events (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            key TEXT NOT NULL,
            calendar_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            title TEXT NOT NULL,
            start_at TEXT NOT NULL,
            end_at TEXT,
            synced_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, key)
        );
        """,
    ),
    (
        202,
        """
        CREATE TABLE note_chunks (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
            revision_id TEXT NOT NULL REFERENCES note_revisions(id) ON DELETE CASCADE,
            location_id TEXT NOT NULL,
            heading TEXT NOT NULL,
            text TEXT NOT NULL,
            ordinal INTEGER NOT NULL,
            UNIQUE (revision_id, location_id)
        );
        CREATE INDEX note_chunks_note ON note_chunks(note_id, revision_id);
        CREATE VIRTUAL TABLE source_chunks_fts USING fts5(
            heading, text, content='source_chunks', content_rowid='id',
            tokenize='unicode61 remove_diacritics 2'
        );
        CREATE VIRTUAL TABLE source_chunks_tri USING fts5(
            heading, text, content='source_chunks', content_rowid='id', tokenize='trigram'
        );
        CREATE VIRTUAL TABLE note_chunks_fts USING fts5(
            heading, text, content='note_chunks', content_rowid='id',
            tokenize='unicode61 remove_diacritics 2'
        );
        CREATE VIRTUAL TABLE note_chunks_tri USING fts5(
            heading, text, content='note_chunks', content_rowid='id', tokenize='trigram'
        );
        INSERT INTO source_chunks_fts(source_chunks_fts) VALUES ('rebuild');
        INSERT INTO source_chunks_tri(source_chunks_tri) VALUES ('rebuild');
        CREATE TABLE retrieval_misses (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            query TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """,
    ),
    (
        302,
        """
        CREATE TABLE deletions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            target_kind TEXT NOT NULL,
            target_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX deletions_target ON deletions(owner_id, target_kind, target_id);
        """,
    ),
    # V2 phone companion owns versions 500-599.
    (
        500,
        """
        CREATE TABLE push_subscriptions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            endpoint TEXT NOT NULL,
            p256dh TEXT NOT NULL,
            auth TEXT NOT NULL,
            vapid_public_key TEXT NOT NULL,
            auth_session_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_success_at TEXT,
            failure_count INTEGER NOT NULL DEFAULT 0,
            UNIQUE (owner_id, endpoint)
        );
        """,
    ),
    (
        501,
        """
        CREATE TABLE evening_summaries (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            local_date TEXT NOT NULL,
            done_json TEXT NOT NULL,
            moved_json TEXT NOT NULL,
            next_action_id TEXT,
            created_at TEXT NOT NULL,
            dismissed_at TEXT,
            UNIQUE (owner_id, workspace_id, local_date)
        );
        CREATE INDEX evening_summaries_day ON evening_summaries(owner_id, local_date);
        """,
    ),
    # V2 interview practice owns versions 600-699.
    (
        600,
        """
        CREATE TABLE interview_questions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN (
                'dsa', 'java_spring', 'lld', 'hld', 'hr', 'screening', 'unsorted'
            )),
            topic TEXT NOT NULL,
            level TEXT NOT NULL CHECK (level IN ('basic', 'intermediate', 'advanced')),
            state TEXT NOT NULL CHECK (state IN ('pending', 'approved', 'retired')),
            current_version INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX interview_questions_pick ON interview_questions(owner_id, state, kind);
        CREATE TABLE interview_question_versions (
            question_id TEXT NOT NULL REFERENCES interview_questions(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            text TEXT NOT NULL,
            normalized TEXT NOT NULL,
            rubric_notes TEXT NOT NULL DEFAULT '',
            reference_notes TEXT NOT NULL DEFAULT '',
            origin TEXT NOT NULL CHECK (origin IN ('import', 'manual', 'model')),
            state TEXT NOT NULL CHECK (state IN ('pending', 'approved', 'rejected')),
            source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
            location_id TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (question_id, version)
        );
        CREATE TABLE interview_question_sources (
            question_id TEXT NOT NULL REFERENCES interview_questions(id) ON DELETE CASCADE,
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            location_id TEXT NOT NULL,
            first_seen_at TEXT NOT NULL,
            PRIMARY KEY (question_id, source_id, location_id)
        );
        """,
    ),
    (
        601,
        """
        CREATE TABLE interview_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT NOT NULL UNIQUE REFERENCES threads(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            topic TEXT,
            level TEXT NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('interviewer', 'practice', 'retrospective')),
            hint_policy TEXT NOT NULL CHECK (hint_policy IN ('none', 'on_request', 'guided')),
            include_pending INTEGER NOT NULL DEFAULT 0,
            timebox_minutes INTEGER NOT NULL CHECK (timebox_minutes BETWEEN 5 AND 180),
            state TEXT NOT NULL CHECK (state IN (
                'running', 'paused', 'ended', 'switched_to_tutoring'
            )),
            deadline_at TEXT,
            remaining_seconds INTEGER,
            last_seen_at TEXT NOT NULL,
            question_ids_json TEXT NOT NULL,
            current_index INTEGER NOT NULL DEFAULT 0,
            reviewed_session_id TEXT REFERENCES interview_sessions(id) ON DELETE SET NULL,
            end_reason TEXT,
            created_at TEXT NOT NULL,
            ended_at TEXT
        );
        CREATE INDEX interview_sessions_scope
            ON interview_sessions(owner_id, workspace_id, created_at);
        CREATE TABLE interview_events (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN (
                'question', 'hint', 'clarification', 'help', 'pause', 'resume', 'switch', 'end'
            )),
            question_id TEXT,
            detail TEXT NOT NULL DEFAULT '',
            at TEXT NOT NULL
        );
        CREATE INDEX interview_events_session ON interview_events(session_id, id);
        """,
    ),
    (
        602,
        """
        ALTER TABLE interview_events ADD COLUMN after_ordinal INTEGER NOT NULL DEFAULT 0;
        CREATE TABLE interview_reviews (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            position INTEGER NOT NULL,
            job_id TEXT,
            state TEXT NOT NULL CHECK (state IN (
                'queued', 'ready', 'rejected', 'no_model', 'unanswered'
            )),
            summary TEXT,
            gap TEXT,
            help_json TEXT NOT NULL DEFAULT '{}',
            problem TEXT,
            attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
            feedback_id TEXT,
            recall_item_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (session_id, question_id)
        );
        CREATE INDEX interview_reviews_owner ON interview_reviews(owner_id, session_id);
        CREATE TABLE interview_scores (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES interview_reviews(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            topic TEXT,
            dimension TEXT NOT NULL,
            position INTEGER NOT NULL,
            score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 4),
            quote TEXT NOT NULL,
            quote_from TEXT NOT NULL CHECK (quote_from IN ('answer', 'question')),
            note TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX interview_scores_readiness ON interview_scores(owner_id, kind, topic);
        """,
    ),
    (
        700,
        """
        CREATE TABLE misconceptions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            statement TEXT NOT NULL,
            topic TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL CHECK (state IN (
                'proposed', 'open', 'repairing', 'resolved', 'dismissed'
            )),
            origin TEXT NOT NULL CHECK (origin IN ('model', 'owner')),
            job_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            opened_at TEXT,
            resolved_at TEXT
        );
        CREATE INDEX misconceptions_scope ON misconceptions(owner_id, workspace_id, state);
        CREATE TABLE misconception_evidence (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            misconception_id TEXT NOT NULL REFERENCES misconceptions(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('feedback', 'review_mark', 'interview_score')),
            feedback_id TEXT REFERENCES attempt_feedback(id) ON DELETE CASCADE,
            mark_id TEXT REFERENCES review_marks(id) ON DELETE CASCADE,
            score_id TEXT REFERENCES interview_scores(id) ON DELETE CASCADE,
            attempt_id TEXT REFERENCES attempts(id) ON DELETE CASCADE,
            quote TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX misconception_evidence_feedback
            ON misconception_evidence(feedback_id) WHERE feedback_id IS NOT NULL;
        CREATE UNIQUE INDEX misconception_evidence_mark
            ON misconception_evidence(mark_id) WHERE mark_id IS NOT NULL;
        CREATE UNIQUE INDEX misconception_evidence_score
            ON misconception_evidence(score_id) WHERE score_id IS NOT NULL;
        CREATE INDEX misconception_evidence_parent
            ON misconception_evidence(misconception_id);
        CREATE TABLE misconception_scans (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            scanned_through TEXT NOT NULL,
            PRIMARY KEY (owner_id, workspace_id)
        );
        """,
    ),
    (
        701,
        """
        CREATE TABLE exercises (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            misconception_id TEXT REFERENCES misconceptions(id) ON DELETE CASCADE,
            recall_item_id TEXT REFERENCES recall_items(id) ON DELETE CASCADE,
            format TEXT NOT NULL CHECK (format IN (
                'explain', 'apply', 'spot_mistake', 'compare', 'teach_back'
            )),
            state TEXT NOT NULL CHECK (state IN (
                'preparing', 'ready', 'rejected', 'no_model', 'answered', 'graded', 'retired'
            )),
            prompt TEXT NOT NULL DEFAULT '',
            hint TEXT NOT NULL DEFAULT '',
            expected TEXT NOT NULL DEFAULT '',
            rubric_json TEXT NOT NULL DEFAULT '[]',
            source_ref_json TEXT,
            problem TEXT,
            job_id TEXT,
            answer TEXT,
            hints_used INTEGER NOT NULL DEFAULT 0,
            answered_on TEXT,
            attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
            grade_state TEXT CHECK (grade_state IN ('queued', 'ready', 'no_model', 'rejected')),
            grade_job_id TEXT,
            grade_problem TEXT,
            result TEXT CHECK (result IN ('correct', 'partly', 'wrong')),
            result_origin TEXT CHECK (result_origin IN ('model', 'owner')),
            summary TEXT,
            marks_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK ((misconception_id IS NULL) != (recall_item_id IS NULL))
        );
        CREATE INDEX exercises_scope ON exercises(owner_id, workspace_id, created_at);
        CREATE INDEX exercises_misconception ON exercises(misconception_id, created_at);
        CREATE INDEX exercises_recall ON exercises(recall_item_id, created_at);
        """,
    ),
    (
        702,
        """
        ALTER TABLE recall_items ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE recall_items ADD COLUMN retired_at TEXT;
        ALTER TABLE recall_reviews ADD COLUMN result TEXT
            CHECK (result IS NULL OR result IN ('right', 'partly', 'wrong'));
        ALTER TABLE recall_reviews ADD COLUMN hints INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE recall_reviews ADD COLUMN confidence TEXT
            CHECK (confidence IS NULL OR confidence IN ('low', 'ok', 'high'))
        """,
    ),
    (
        710,
        """
        CREATE TABLE thread_intentions (
            thread_id TEXT PRIMARY KEY REFERENCES threads(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            study_session_id TEXT,
            text TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('open', 'met', 'partly', 'not_met')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            closed_at TEXT
        );
        CREATE TABLE parked_tangents (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
            message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
            text TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN (
                'proposed', 'parked', 'dismissed', 'done', 'converted'
            )),
            origin TEXT NOT NULL CHECK (origin IN ('assistant', 'owner')),
            converted_kind TEXT CHECK (converted_kind IN ('todo', 'thread')),
            converted_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX parked_tangents_scope ON parked_tangents(owner_id, workspace_id, state)
        """,
    ),
    (
        711,
        """
        CREATE TABLE explanation_preferences (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            preset TEXT,
            text TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'dismissed', 'removed')),
            origin TEXT NOT NULL CHECK (origin IN ('owner', 'assistant')),
            message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX explanation_preferences_scope
            ON explanation_preferences(owner_id, workspace_id, state)
        """,
    ),
    (
        712,
        """
        CREATE TABLE decisions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT REFERENCES threads(id) ON DELETE SET NULL,
            question TEXT NOT NULL,
            assumptions_json TEXT NOT NULL,
            options_json TEXT NOT NULL,
            chosen TEXT NOT NULL,
            experiment TEXT NOT NULL DEFAULT '',
            expected TEXT NOT NULL DEFAULT '',
            review_on TEXT,
            review_action_id TEXT REFERENCES actions(id) ON DELETE SET NULL,
            outcome TEXT,
            assumptions_held_json TEXT,
            state TEXT NOT NULL CHECK (state IN ('decided', 'reviewed')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            reviewed_at TEXT
        );
        CREATE INDEX decisions_scope ON decisions(owner_id, workspace_id, created_at)
        """,
    ),
    (
        713,
        """
        ALTER TABLE attempts ADD COLUMN revises_id TEXT REFERENCES attempts(id) ON DELETE SET NULL;
        CREATE TABLE attempt_rewrites (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
            state TEXT NOT NULL CHECK (state IN ('queued', 'ready', 'no_model', 'rejected')),
            after TEXT NOT NULL CHECK (after IN ('tried', 'asked')),
            text TEXT,
            notes_json TEXT NOT NULL DEFAULT '[]',
            problem TEXT,
            job_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX attempt_rewrites_attempt ON attempt_rewrites(attempt_id, created_at)
        """,
    ),
    (
        720,
        """
        CREATE TABLE workshops (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            brief TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL CHECK (state IN (
                'preparing', 'no_model', 'rejected', 'active', 'finished', 'archived'
            )),
            origin TEXT NOT NULL CHECK (origin IN ('model', 'owner')),
            problem TEXT,
            job_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            finished_at TEXT
        );
        CREATE INDEX workshops_scope ON workshops(owner_id, workspace_id, created_at);
        CREATE TABLE workshop_steps (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workshop_id TEXT NOT NULL REFERENCES workshops(id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL,
            title TEXT NOT NULL,
            task TEXT NOT NULL,
            checks_json TEXT NOT NULL,
            hints_json TEXT NOT NULL DEFAULT '[]',
            reference TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL CHECK (state IN ('locked', 'current', 'done')),
            hints_used INTEGER NOT NULL DEFAULT 0,
            reference_shown INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            done_at TEXT,
            UNIQUE (workshop_id, ordinal)
        );
        CREATE TABLE workshop_submissions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workshop_id TEXT NOT NULL REFERENCES workshops(id) ON DELETE CASCADE,
            step_id TEXT NOT NULL REFERENCES workshop_steps(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('paste', 'file', 'diff')),
            filename TEXT,
            content TEXT NOT NULL,
            hints_used INTEGER NOT NULL,
            attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
            state TEXT NOT NULL CHECK (state IN (
                'queued', 'reviewed', 'no_model', 'rejected', 'self_checked'
            )),
            results_json TEXT NOT NULL DEFAULT '[]',
            summary TEXT,
            problem TEXT,
            job_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX workshop_submissions_step ON workshop_submissions(step_id, created_at)
        """,
    ),
    (
        730,
        """
        CREATE TABLE preparations (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
            action_id TEXT REFERENCES actions(id) ON DELETE SET NULL,
            kind TEXT NOT NULL CHECK (kind IN ('exercise', 'reference')),
            target_id TEXT NOT NULL,
            inputs_hash TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN (
                'queued', 'ready', 'empty', 'cancelled', 'skipped', 'dismissed'
            )),
            reason TEXT,
            result_json TEXT NOT NULL DEFAULT '{}',
            job_id TEXT,
            local_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX preparations_day ON preparations(owner_id, local_date);
        CREATE INDEX preparations_target ON preparations(owner_id, kind, target_id)
        """,
    ),
    (
        731,
        """
        CREATE TABLE lookback_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            every_days INTEGER NOT NULL CHECK (every_days IN (0, 7, 14, 30)),
            updated_at TEXT NOT NULL
        );
        CREATE TABLE lookbacks (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            body_json TEXT NOT NULL,
            origin TEXT NOT NULL CHECK (origin IN ('owner', 'schedule')),
            created_at TEXT NOT NULL
        );
        CREATE INDEX lookbacks_owner ON lookbacks(owner_id, created_at)
        """,
    ),
    (
        732,
        """
        ALTER TABLE owner_settings ADD COLUMN voice TEXT NOT NULL DEFAULT 'plain'
        """,
    ),
    # 800-899: V4 agent tuning, research, Gmail and capture.
    (
        800,
        """
        CREATE TABLE model_calls (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT,
            turn_id TEXT,
            job_id TEXT,
            round INTEGER NOT NULL DEFAULT 0,
            tier TEXT NOT NULL,
            role TEXT NOT NULL,
            policy TEXT,
            model TEXT NOT NULL,
            system_bytes INTEGER NOT NULL,
            tools_bytes INTEGER NOT NULL,
            messages_bytes INTEGER NOT NULL,
            tool_count INTEGER NOT NULL,
            message_count INTEGER NOT NULL,
            outcome TEXT NOT NULL CHECK (outcome IN ('ok', 'failed', 'cancelled')),
            input_tokens INTEGER,
            output_tokens INTEGER,
            cache_read_tokens INTEGER,
            cache_write_tokens INTEGER,
            charged_microusd INTEGER,
            started_at TEXT NOT NULL,
            duration_ms INTEGER NOT NULL
        );
        CREATE INDEX model_calls_owner ON model_calls(owner_id, started_at);
        CREATE INDEX model_calls_turn ON model_calls(turn_id)
        """,
    ),
    (
        801,
        """
        ALTER TABLE jobs ADD COLUMN not_before TEXT;
        CREATE TABLE model_batches (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            job_id TEXT,
            call_key TEXT NOT NULL,
            custom_id TEXT NOT NULL,
            model TEXT NOT NULL,
            provider_batch_id TEXT,
            state TEXT NOT NULL CHECK (state IN ('submitted', 'ended')),
            reservation_id TEXT,
            events_json TEXT,
            reconciled INTEGER NOT NULL DEFAULT 0,
            polls INTEGER NOT NULL DEFAULT 0,
            submitted_at TEXT NOT NULL,
            ended_at TEXT,
            UNIQUE (owner_id, call_key)
        );
        CREATE TABLE thread_summaries (
            thread_id TEXT PRIMARY KEY REFERENCES threads(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            upto INTEGER NOT NULL,
            text TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        802,
        """
        CREATE TABLE research_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            mode TEXT NOT NULL CHECK (mode IN ('auto', 'provider', 'brave', 'off')),
            brave_price_microusd INTEGER CHECK (brave_price_microusd >= 0),
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        803,
        # V4 task J: one Gmail label, read-only. Only extracted fields are kept, never bodies.
        """
        CREATE TABLE mail_links (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            state TEXT NOT NULL CHECK (state IN ('pending', 'connected', 'needs_reconnect')),
            label_name TEXT NOT NULL,
            label_id TEXT,
            oauth_state TEXT,
            code_verifier TEXT,
            last_scan_at TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE mail_seen (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            message_id TEXT NOT NULL,
            seen_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, message_id)
        );
        CREATE TABLE mail_items (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            message_id TEXT NOT NULL,
            link TEXT NOT NULL,
            received_at TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('bill', 'renewal', 'interview', 'deadline')),
            title TEXT NOT NULL,
            due_date TEXT NOT NULL,
            amount TEXT NOT NULL DEFAULT '',
            quote TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('suggested', 'accepted', 'dismissed')),
            action_id TEXT REFERENCES actions(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX mail_items_owner_state ON mail_items (owner_id, state, due_date)
        """,
    ),
    (
        804,
        # V4 task K: capture tokens for the bookmarklet. Only a hash of each is kept.
        """
        CREATE TABLE capture_tokens (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            last_used_at TEXT,
            revoked_at TEXT
        )
        """,
    ),
    (
        900,
        # Model providers: the primary chat model the owner picked in the app (a catalog id
        # or a provider:model spec). No row: the .env default.
        """
        CREATE TABLE model_choices (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            primary_model TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        901,
        # Voice mode, phase 1: the owner's voice settings. Audio is never stored.
        """
        CREATE TABLE voice_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            enabled INTEGER NOT NULL DEFAULT 0,
            voice TEXT,
            speed REAL NOT NULL DEFAULT 1.0,
            auto_read INTEGER NOT NULL DEFAULT 0,
            language TEXT,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        902,
        # V1 completion: one hidden personal (Me) workspace per owner, with its mentor thread;
        # and the guides/sources (with revisions) a note was written beside, for its reviews.
        """
        ALTER TABLE workspaces ADD COLUMN personal INTEGER NOT NULL DEFAULT 0;
        CREATE UNIQUE INDEX workspaces_one_personal ON workspaces(owner_id) WHERE personal = 1;
        ALTER TABLE library_nodes ADD COLUMN against_json TEXT NOT NULL DEFAULT '[]'
        """,
    ),
    (
        903,
        # Free search: the app's own search tries SearXNG, Tavily and Brave, so the mode
        # "brave" becomes "search" and Tavily gets its own price.
        """
        CREATE TABLE research_settings_new (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            mode TEXT NOT NULL CHECK (mode IN ('auto', 'provider', 'search', 'off')),
            brave_price_microusd INTEGER CHECK (brave_price_microusd >= 0),
            tavily_price_microusd INTEGER CHECK (tavily_price_microusd >= 0),
            updated_at TEXT NOT NULL
        );
        INSERT INTO research_settings_new
            (owner_id, mode, brave_price_microusd, tavily_price_microusd, updated_at)
            SELECT owner_id, CASE mode WHEN 'brave' THEN 'search' ELSE mode END,
                brave_price_microusd, NULL, updated_at
            FROM research_settings;
        DROP TABLE research_settings;
        ALTER TABLE research_settings_new RENAME TO research_settings
        """,
    ),
    (
        1000,
        # Agent quality (2026-10-23): memory the assistant proposes and the owner confirms,
        # and a short note of what a reply's tools did, sent back with the history.
        """
        CREATE TABLE memory_proposals (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            text TEXT NOT NULL,
            personal INTEGER NOT NULL DEFAULT 0,
            origin TEXT NOT NULL CHECK (origin IN ('conversation', 'session')),
            thread_id TEXT REFERENCES threads(id) ON DELETE SET NULL,
            message_id TEXT,
            state TEXT NOT NULL CHECK (state IN ('proposed', 'accepted', 'dismissed')),
            memory_id TEXT REFERENCES memory_records(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE INDEX memory_proposals_open ON memory_proposals(owner_id, state);
        ALTER TABLE messages ADD COLUMN actions_json TEXT;
        ALTER TABLE evening_summaries ADD COLUMN note TEXT;
        ALTER TABLE weekly_checkins ADD COLUMN note TEXT
        """,
    ),
    (
        # Search by meaning (retrieval/embeddings.py): one vector per current chunk and
        # finished message, keyed by what it describes. Vectors are derived data.
        1010,
        """
        CREATE TABLE chunk_embeddings (
            kind TEXT NOT NULL CHECK (kind IN ('source', 'note', 'message')),
            item_key TEXT NOT NULL,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            vector BLOB NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (kind, item_key, model)
        );
        CREATE INDEX chunk_embeddings_owner ON chunk_embeddings(owner_id, kind)
        """,
    ),
    (
        # Telegram (telegram/service.py): the owner's one linked chat, one-time link codes
        # (stored hashed), and the bot's long-poll offset.
        1020,
        """
        CREATE TABLE telegram_links (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            chat_id INTEGER NOT NULL UNIQUE,
            username TEXT,
            linked_at TEXT NOT NULL
        );
        CREATE TABLE telegram_codes (
            code_hash TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL
        );
        CREATE TABLE telegram_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            update_offset INTEGER
        )
        """,
    ),
    (
        # Scenario labs (labs/): each run's settings and results, and a prediction made
        # before it (recorded as an attempt when it was made in a workspace).
        1030,
        """
        CREATE TABLE lab_runs (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            lab_id TEXT NOT NULL,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            params_json TEXT NOT NULL,
            outputs_json TEXT NOT NULL,
            verdicts_json TEXT NOT NULL,
            prediction_json TEXT,
            attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX lab_runs_owner ON lab_runs(owner_id, created_at)
        """,
    ),
    (
        # Telegram digests (telegram/digests.py): the morning plan and evening summary each
        # go to the linked chat at most once a day.
        1040,
        """
        CREATE TABLE telegram_sent (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('morning', 'evening')),
            local_date TEXT NOT NULL,
            sent_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, kind, local_date)
        )
        """,
    ),
    (
        # DSA practice partner (dsa/): problems opened by number, link, paste, capture or
        # memory; the hidden answer key per problem; tutor and interview sessions and what
        # happened in them; re-solve dates. LeetCode's public problem list and the fetch
        # bookkeeping are shared, not owner data.
        1050,
        """
        CREATE TABLE dsa_problems (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            origin TEXT NOT NULL CHECK (origin IN ('leetcode', 'capture', 'paste', 'memory')),
            number INTEGER,
            slug TEXT,
            title TEXT NOT NULL,
            difficulty TEXT,
            statement TEXT NOT NULL,
            examples_json TEXT NOT NULL DEFAULT '[]',
            constraints_json TEXT NOT NULL DEFAULT '[]',
            tags_json TEXT NOT NULL DEFAULT '[]',
            hints_json TEXT NOT NULL DEFAULT '[]',
            similar_json TEXT NOT NULL DEFAULT '[]',
            starter_json TEXT NOT NULL DEFAULT '{}',
            premium INTEGER NOT NULL DEFAULT 0,
            url TEXT,
            question_id TEXT REFERENCES interview_questions(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX dsa_problems_slug ON dsa_problems(owner_id, slug)
            WHERE slug IS NOT NULL;
        CREATE TABLE dsa_briefs (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            problem_id TEXT NOT NULL REFERENCES dsa_problems(id) ON DELETE CASCADE,
            state TEXT NOT NULL CHECK (state IN ('ready', 'rejected', 'no_model')),
            brief_json TEXT,
            problem TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX dsa_briefs_problem ON dsa_briefs(problem_id, created_at);
        CREATE TABLE dsa_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT NOT NULL UNIQUE REFERENCES threads(id) ON DELETE CASCADE,
            problem_id TEXT NOT NULL REFERENCES dsa_problems(id) ON DELETE CASCADE,
            mode TEXT NOT NULL CHECK (mode IN ('tutor', 'interview')),
            style TEXT CHECK (style IN ('live', 'real')),
            guidance TEXT NOT NULL CHECK (guidance IN ('ask_first', 'direct')),
            pen_paper INTEGER NOT NULL DEFAULT 0,
            language TEXT NOT NULL,
            step INTEGER NOT NULL DEFAULT 1,
            state TEXT NOT NULL CHECK (state IN ('active', 'ended')),
            interview_session_id TEXT REFERENCES interview_sessions(id) ON DELETE SET NULL,
            source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
            recap_state TEXT NOT NULL DEFAULT 'none'
                CHECK (recap_state IN ('none', 'pending', 'ready', 'no_model', 'rejected')),
            recap_json TEXT,
            created_at TEXT NOT NULL,
            ended_at TEXT
        );
        CREATE INDEX dsa_sessions_owner ON dsa_sessions(owner_id, created_at);
        CREATE TABLE dsa_events (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES dsa_sessions(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN (
                'step', 'skip', 'back', 'hint', 'flag', 'check', 'note', 'code', 'verdict',
                'case', 'case_result', 'end'
            )),
            step INTEGER,
            category TEXT,
            detail TEXT NOT NULL DEFAULT '',
            data_json TEXT NOT NULL DEFAULT '{}',
            after_ordinal INTEGER NOT NULL DEFAULT 0,
            at TEXT NOT NULL
        );
        CREATE INDEX dsa_events_session ON dsa_events(session_id, id);
        CREATE TABLE dsa_revisits (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            problem_id TEXT NOT NULL REFERENCES dsa_problems(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            stage INTEGER NOT NULL,
            due_on TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('active', 'done', 'dismissed')),
            last_session_id TEXT REFERENCES dsa_sessions(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, problem_id)
        );
        CREATE TABLE leetcode_index (
            number INTEGER PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            premium INTEGER NOT NULL
        );
        CREATE TABLE leetcode_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """,
    ),
    # The daily debrief (debrief/): one record per morning (and per on-demand look), the
    # owner's taps on it, and their settings.
    (
        1060,
        """
        CREATE TABLE debriefs (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            local_date TEXT NOT NULL,
            covers_date TEXT NOT NULL,
            revision INTEGER NOT NULL,
            origin TEXT NOT NULL CHECK (origin IN ('schedule', 'owner')),
            state TEXT NOT NULL CHECK (state IN ('writing', 'ready', 'skipped', 'dismissed')),
            wording TEXT CHECK (wording IN ('model', 'template')),
            tone TEXT NOT NULL,
            counts_json TEXT NOT NULL DEFAULT '{}',
            went_well_json TEXT NOT NULL DEFAULT '[]',
            noticed_json TEXT NOT NULL DEFAULT '[]',
            better_json TEXT,
            tasks_json TEXT NOT NULL DEFAULT '[]',
            note TEXT,
            reason TEXT,
            job_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, local_date, revision)
        );
        CREATE INDEX debriefs_owner_day ON debriefs(owner_id, local_date);
        CREATE TABLE debrief_feedback (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            debrief_id TEXT NOT NULL REFERENCES debriefs(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN (
                'not_right', 'not_now', 'too_much', 'too_soft', 'too_harsh'
            )),
            target TEXT,
            refs_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE INDEX debrief_feedback_owner ON debrief_feedback(owner_id, kind);
        CREATE TABLE debrief_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            enabled INTEGER NOT NULL DEFAULT 1,
            write_after TEXT NOT NULL DEFAULT '04:00',
            tone TEXT NOT NULL DEFAULT 'direct' CHECK (tone IN ('gentle', 'direct', 'blunt')),
            max_tasks INTEGER NOT NULL DEFAULT 3 CHECK (max_tasks BETWEEN 1 AND 3),
            telegram INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    # The IDE link (ide/): editors paired with a key, folders linked to a practice session,
    # the text of their files (a few versions each), what happened in them, and settings.
    # Workshop steps may name the files to create.
    (
        1070,
        """
        CREATE TABLE ide_devices (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            editor TEXT NOT NULL DEFAULT '',
            token_hash TEXT UNIQUE,
            pair_hash TEXT UNIQUE,
            pair_expires_at TEXT,
            created_at TEXT NOT NULL,
            paired_at TEXT,
            last_used_at TEXT,
            revoked_at TEXT
        );
        CREATE TABLE ide_links (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            device_id TEXT REFERENCES ide_devices(id) ON DELETE SET NULL,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT REFERENCES threads(id) ON DELETE SET NULL,
            label TEXT NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('extension', 'watch')),
            root_path TEXT,
            target_kind TEXT NOT NULL CHECK (target_kind IN (
                'workshop', 'dsa', 'interview', 'thread'
            )),
            target_id TEXT NOT NULL,
            view TEXT NOT NULL DEFAULT 'shared' CHECK (view IN ('shared', 'at_end')),
            revealed INTEGER NOT NULL DEFAULT 1,
            state TEXT NOT NULL CHECK (state IN ('linked', 'paused', 'ended')),
            excludes_json TEXT NOT NULL DEFAULT '[]',
            active_path TEXT,
            active_line INTEGER,
            problems_json TEXT NOT NULL DEFAULT '[]',
            notes_json TEXT NOT NULL DEFAULT '[]',
            last_sync_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            ended_at TEXT
        );
        CREATE INDEX ide_links_owner ON ide_links(owner_id, state);
        CREATE INDEX ide_links_thread ON ide_links(thread_id);
        CREATE TABLE ide_files (
            link_id TEXT NOT NULL REFERENCES ide_links(id) ON DELETE CASCADE,
            path TEXT NOT NULL,
            revision INTEGER NOT NULL,
            content BLOB,
            content_hash TEXT NOT NULL,
            size INTEGER NOT NULL,
            deleted INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            PRIMARY KEY (link_id, path, revision)
        );
        CREATE TABLE ide_events (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            link_id TEXT NOT NULL REFERENCES ide_links(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            data_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX ide_events_link ON ide_events(link_id, created_at);
        CREATE INDEX ide_events_owner ON ide_events(owner_id, kind, created_at);
        CREATE TABLE ide_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            nudges INTEGER NOT NULL DEFAULT 1,
            stuck_minutes INTEGER NOT NULL DEFAULT 5 CHECK (stuck_minutes BETWEEN 2 AND 30),
            hourly_cap INTEGER NOT NULL DEFAULT 3 CHECK (hourly_cap BETWEEN 1 AND 6),
            excludes_json TEXT NOT NULL DEFAULT '[]',
            keep_days INTEGER NOT NULL DEFAULT 30 CHECK (keep_days BETWEEN 0 AND 365),
            updated_at TEXT NOT NULL
        );
        ALTER TABLE workshop_steps ADD COLUMN files_json TEXT NOT NULL DEFAULT '[]'
        """,
    ),
    (
        # Project tasks (practice/): a copy of a practice codebase with parts taken out,
        # worked through as a workshop in a watched folder. One open at a time.
        1080,
        """
        CREATE TABLE practice_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            workshop_id TEXT REFERENCES workshops(id) ON DELETE SET NULL,
            link_id TEXT REFERENCES ide_links(id) ON DELETE SET NULL,
            thread_id TEXT REFERENCES threads(id) ON DELETE SET NULL,
            project_id TEXT NOT NULL,
            module_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            folder TEXT NOT NULL,
            written_for TEXT NOT NULL,
            request_id TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('active', 'finished', 'ended')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            ended_at TEXT,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX practice_sessions_owner ON practice_sessions(owner_id, state, created_at);
        CREATE INDEX practice_sessions_task ON practice_sessions(owner_id, task_id, created_at);
        CREATE TABLE practice_wishes (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            text TEXT NOT NULL,
            closest_task_id TEXT,
            state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'done', 'dropped')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        # Project tasks the assistant writes itself from the codebase map (practice/drafts.py).
        1090,
        """
        CREATE TABLE practice_drafts (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            module_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            ask TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN (
                'preparing', 'ready', 'rejected', 'no_model', 'dropped'
            )),
            card_json TEXT,
            original_is_answer INTEGER NOT NULL DEFAULT 1,
            written_for TEXT,
            problem TEXT,
            job_id TEXT,
            request_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, request_id),
            UNIQUE (owner_id, task_id)
        );
        CREATE INDEX practice_drafts_owner ON practice_drafts(owner_id, state, created_at)
        """,
    ),
    (
        # Why mail checks stopped, when Google refuses for a reason only the owner can fix.
        1100,
        """
        ALTER TABLE mail_links ADD COLUMN problem TEXT;
        ALTER TABLE mail_links ADD COLUMN problem_at TEXT
        """,
    ),
    (
        # Live voice mode: turns the owner spoke, and how the live loop listens (voice/live).
        1110,
        """
        ALTER TABLE turns ADD COLUMN spoken INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE voice_settings ADD COLUMN live_pause_ms INTEGER NOT NULL DEFAULT 1400;
        ALTER TABLE voice_settings ADD COLUMN live_idle_seconds INTEGER NOT NULL DEFAULT 35;
        ALTER TABLE voice_settings ADD COLUMN live_interview_idle_seconds INTEGER NOT NULL
            DEFAULT 90;
        ALTER TABLE voice_settings ADD COLUMN live_interrupt INTEGER NOT NULL DEFAULT 1
        """,
    ),
    (
        # Connections health (connections/): the latest result of each on-demand test.
        1120,
        """
        CREATE TABLE connection_checks (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            key TEXT NOT NULL,
            ok_at TEXT,
            error_at TEXT,
            error TEXT,
            PRIMARY KEY (owner_id, key)
        )
        """,
    ),
    (
        # The Sunday week message (telegram/weekly.py) is sent once a week, like the others.
        1130,
        """
        CREATE TABLE telegram_sent_new (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('morning', 'evening', 'weekly')),
            local_date TEXT NOT NULL,
            sent_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, kind, local_date)
        );
        INSERT INTO telegram_sent_new SELECT owner_id, kind, local_date, sent_at FROM telegram_sent;
        DROP TABLE telegram_sent;
        ALTER TABLE telegram_sent_new RENAME TO telegram_sent
        """,
    ),
    (
        # Interview delivery notes (interview/delivery.py): how long a spoken turn was said for.
        1140,
        "ALTER TABLE turns ADD COLUMN spoken_seconds REAL",
    ),
    (
        # Prep for a specific job (jobprep/): a posting, its gap map, and a 1-3 week plan.
        1150,
        """
        CREATE TABLE job_preps (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            company TEXT,
            description TEXT NOT NULL,
            weeks INTEGER NOT NULL CHECK (weeks BETWEEN 1 AND 3),
            state TEXT NOT NULL CHECK (state IN ('analysing', 'ready', 'failed')),
            found_by TEXT CHECK (found_by IN ('model', 'list')),
            role TEXT,
            skills_json TEXT NOT NULL DEFAULT '[]',
            plan_json TEXT NOT NULL DEFAULT '[]',
            goal_id TEXT REFERENCES goals(id) ON DELETE SET NULL,
            problem TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX job_preps_owner ON job_preps (owner_id, created_at)
        """,
    ),
    (
        # Notes made from sources (notes/): points read from each chunk, kept so a chunk is
        # read once, and each made note's structured form and its coverage report.
        1160,
        """
        CREATE TABLE note_points (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            revision_id TEXT NOT NULL REFERENCES source_revisions(id) ON DELETE CASCADE,
            location_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            points_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (revision_id, location_id, version)
        );
        CREATE TABLE note_builds (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
            note_revision TEXT NOT NULL,
            job_id TEXT,
            spec_json TEXT NOT NULL,
            points_json TEXT NOT NULL,
            report_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX note_builds_note ON note_builds (note_id, created_at);
        CREATE TABLE note_drafts (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            note_id TEXT PRIMARY KEY REFERENCES library_nodes(id) ON DELETE CASCADE,
            folder_id TEXT NOT NULL REFERENCES source_folders(id) ON DELETE CASCADE,
            page_id TEXT NOT NULL,
            path TEXT NOT NULL,
            written_at TEXT NOT NULL
        );
        CREATE TABLE note_reads (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            note_id TEXT PRIMARY KEY REFERENCES library_nodes(id) ON DELETE CASCADE,
            revision_id TEXT NOT NULL,
            read_at TEXT NOT NULL
        )
        """,
    ),
    (
        # Whole-app plan R2: DSA re-solves are spaced by the FSRS memory model, so the gap is
        # stored instead of read from a fixed ladder by stage.
        1170,
        """
        ALTER TABLE dsa_revisits ADD COLUMN interval_days INTEGER
        """,
    ),
    (
        # Whole-app plan R8: the owner's own scores for some of the judge's interview scores,
        # to see whether the judge can be trusted.
        1180,
        """
        CREATE TABLE interview_score_checks (
            score_id TEXT PRIMARY KEY REFERENCES interview_scores(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            owner_score INTEGER NOT NULL CHECK (owner_score BETWEEN 1 AND 4),
            created_at TEXT NOT NULL
        )
        """,
    ),
    (
        # Whole-app plan R3: learning maps. A map is a subject's topics (nodes) with what each
        # needs first; nodes carry his own status, resources, and links to the records that
        # are evidence about them (recall items, DSA problems, interview questions, labs).
        1190,
        """
        CREATE TABLE learning_maps (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            origin TEXT NOT NULL CHECK (origin IN ('seed', 'built', 'headings')),
            seed_id TEXT,
            job_id TEXT,
            state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'dismissed')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX learning_maps_workspace ON learning_maps (owner_id, workspace_id, state);
        CREATE TABLE map_nodes (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            map_id TEXT NOT NULL REFERENCES learning_maps(id) ON DELETE CASCADE,
            key TEXT NOT NULL,
            title TEXT NOT NULL,
            why TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL,
            match_json TEXT NOT NULL DEFAULT '[]',
            labs_json TEXT NOT NULL DEFAULT '[]',
            general INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'learning', 'solid', 'skip')),
            status_at TEXT,
            UNIQUE (map_id, key)
        );
        CREATE TABLE map_edges (
            map_id TEXT NOT NULL REFERENCES learning_maps(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            needs_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            PRIMARY KEY (node_id, needs_id)
        );
        CREATE TABLE map_resources (
            node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('location', 'link')),
            source_id TEXT,
            location_id TEXT,
            url TEXT,
            label TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (node_id, position)
        );
        CREATE TABLE map_links (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            target_kind TEXT NOT NULL CHECK (target_kind IN (
                'recall_item', 'dsa_problem', 'interview_question', 'lab', 'misconception'
            )),
            target_id TEXT NOT NULL,
            linked_by TEXT NOT NULL CHECK (linked_by IN ('match', 'owner')),
            created_at TEXT NOT NULL,
            PRIMARY KEY (node_id, target_kind, target_id)
        );
        CREATE INDEX map_links_target ON map_links (owner_id, target_kind, target_id)
        """,
    ),
    (
        1200,
        """
        CREATE TABLE learn_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            step TEXT NOT NULL CHECK (step IN ('warm_up', 'explain', 'check', 'wrap', 'done')),
            explains INTEGER NOT NULL DEFAULT 0,
            notes_json TEXT NOT NULL DEFAULT '[]',
            state TEXT NOT NULL CHECK (state IN ('active', 'ended')),
            request_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            ended_at TEXT,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX learn_sessions_thread ON learn_sessions (owner_id, thread_id, state);
        CREATE TABLE learn_checks (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES learn_sessions(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            question TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK (outcome IN ('right', 'partly', 'wrong')),
            created_at TEXT NOT NULL
        );
        CREATE INDEX learn_checks_node ON learn_checks (node_id);
        CREATE TABLE daily_sessions (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            day TEXT NOT NULL,
            minutes INTEGER NOT NULL,
            plan_json TEXT NOT NULL,
            step INTEGER NOT NULL DEFAULT 0,
            state TEXT NOT NULL CHECK (state IN ('planned', 'active', 'closed')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            closed_at TEXT,
            UNIQUE (owner_id, workspace_id, day)
        )
        """,
    ),
    (
        # Maps from a goal (map-from-a-goal plan): topics nest under a parent as deep as the
        # subject needs; topics anywhere in a map can be related; "Break this down" proposes
        # the next level under one topic for his OK; notes made for a topic stay linked to it.
        1210,
        """
        ALTER TABLE map_nodes ADD COLUMN parent_id TEXT REFERENCES map_nodes(id) ON DELETE CASCADE;
        ALTER TABLE map_nodes ADD COLUMN depth INTEGER NOT NULL DEFAULT 0;
        CREATE INDEX map_nodes_parent ON map_nodes (parent_id);
        ALTER TABLE learning_maps ADD COLUMN made_from TEXT NOT NULL DEFAULT 'sources';
        ALTER TABLE learning_maps ADD COLUMN instruction TEXT NOT NULL DEFAULT '';
        CREATE TABLE map_related (
            map_id TEXT NOT NULL REFERENCES learning_maps(id) ON DELETE CASCADE,
            a_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            b_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            linked_by TEXT NOT NULL CHECK (linked_by IN ('model', 'match')),
            PRIMARY KEY (a_id, b_id),
            CHECK (a_id < b_id)
        );
        CREATE INDEX map_related_b ON map_related (b_id);
        CREATE TABLE map_breakdowns (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            map_id TEXT NOT NULL REFERENCES learning_maps(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            instruction TEXT NOT NULL DEFAULT '',
            job_id TEXT,
            state TEXT NOT NULL CHECK (state IN (
                'building', 'proposed', 'accepted', 'dismissed', 'failed'
            )),
            children_json TEXT NOT NULL DEFAULT '[]',
            problem TEXT NOT NULL DEFAULT '',
            request_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (owner_id, request_id)
        );
        CREATE INDEX map_breakdowns_node ON map_breakdowns (node_id, created_at);
        CREATE TABLE map_node_notes (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
            note_id TEXT NOT NULL REFERENCES library_nodes(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (node_id, note_id)
        );
        CREATE INDEX map_node_notes_note ON map_node_notes (note_id)
        """,
    ),
    (
        # Live voice mode evolution (voice phase 3): rich vs conversational response mode.
        1300,
        """
        ALTER TABLE voice_settings ADD COLUMN live_mode TEXT NOT NULL DEFAULT 'rich'
        """,
    ),
    (
        # Memory and retrieval round (memory research plan, 2026-10-29), on top of companion
        # C1 (1270: basis, review time, source thread and message, update proposals).
        # Memories gain dates: when the fact is about (event_on), when it stops
        # mattering (valid_until), and retiring instead of deleting when a newer fact replaces
        # it (retired_at, replaced_by). Owner returns and uses rank the always-on sketch.
        1310,
        """
        ALTER TABLE memory_records ADD COLUMN event_on TEXT;
        ALTER TABLE memory_records ADD COLUMN valid_until TEXT;
        ALTER TABLE memory_records ADD COLUMN retired_at TEXT;
        ALTER TABLE memory_records ADD COLUMN replaced_by TEXT;
        ALTER TABLE memory_records ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE memory_records ADD COLUMN returns INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE memory_records ADD COLUMN last_return_session TEXT;
        ALTER TABLE memory_records ADD COLUMN uses INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE memory_records ADD COLUMN last_used_at TEXT;
        ALTER TABLE memory_records ADD COLUMN node_id TEXT;
        ALTER TABLE memory_records ADD COLUMN study_session_id TEXT;
        ALTER TABLE memory_proposals ADD COLUMN op TEXT NOT NULL DEFAULT 'add'
            CHECK (op IN ('add', 'update', 'retire'));
        ALTER TABLE memory_proposals ADD COLUMN event_on TEXT;
        ALTER TABLE memory_proposals ADD COLUMN valid_until TEXT;
        ALTER TABLE memory_proposals ADD COLUMN source TEXT NOT NULL DEFAULT '';
        CREATE TABLE memory_settings (
            owner_id TEXT PRIMARY KEY REFERENCES owners(id) ON DELETE CASCADE,
            sketch_json TEXT NOT NULL DEFAULT '[]',
            sketch_at TEXT,
            follow_ups INTEGER NOT NULL DEFAULT 1,
            follow_ups_telegram INTEGER NOT NULL DEFAULT 1,
            insights INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE memory_passes (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            study_session_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            origin TEXT NOT NULL CHECK (origin IN ('model', 'rules', 'skipped')),
            added INTEGER NOT NULL DEFAULT 0,
            updated INTEGER NOT NULL DEFAULT 0,
            retired INTEGER NOT NULL DEFAULT 0,
            proposed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            PRIMARY KEY (study_session_id, workspace_id)
        );
        CREATE TABLE message_memories (
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            item_kind TEXT NOT NULL CHECK (item_kind IN ('memory', 'follow_up', 'episode')),
            item_id TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            direct INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (message_id, item_kind, item_id)
        );
        CREATE INDEX message_memories_item ON message_memories (item_kind, item_id);
        CREATE TABLE follow_ups (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            personal INTEGER NOT NULL DEFAULT 0,
            text TEXT NOT NULL,
            due_on TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('open', 'asked', 'done', 'dismissed')),
            outcome TEXT NOT NULL DEFAULT '',
            study_session_id TEXT,
            asked_at TEXT,
            revision TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX follow_ups_due ON follow_ups (owner_id, state, due_on);
        CREATE TABLE episodes (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            personal INTEGER NOT NULL DEFAULT 0,
            level TEXT NOT NULL CHECK (level IN ('session', 'week', 'month')),
            study_session_id TEXT,
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL,
            origin TEXT NOT NULL CHECK (origin IN ('model', 'rules')),
            sources_json TEXT NOT NULL DEFAULT '{}',
            rolled_into TEXT,
            revision TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX episodes_session ON episodes (owner_id, study_session_id, workspace_id)
            WHERE level = 'session';
        CREATE INDEX episodes_when ON episodes (owner_id, level, starts_on)
        """,
    ),
    (
        # Retrieval round: vectors for memories, chat exchanges, episodes and small pieces of
        # chunks (search small, read the whole section); a context sentence per chunk;
        # section and document summaries. All of it is derived and rebuilt by its jobs.
        1320,
        """
        CREATE TABLE chunk_embeddings_new (
            kind TEXT NOT NULL CHECK (kind IN (
                'source', 'note', 'message', 'memory', 'exchange', 'episode', 'piece', 'summary'
            )),
            item_key TEXT NOT NULL,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            vector BLOB NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (kind, item_key, model)
        );
        INSERT INTO chunk_embeddings_new SELECT kind, item_key, owner_id, model, vector, created_at
            FROM chunk_embeddings;
        DROP TABLE chunk_embeddings;
        ALTER TABLE chunk_embeddings_new RENAME TO chunk_embeddings;
        CREATE INDEX chunk_embeddings_owner ON chunk_embeddings(owner_id, kind);
        CREATE TABLE chunk_contexts (
            kind TEXT NOT NULL CHECK (kind IN ('source', 'note')),
            chunk_id INTEGER NOT NULL,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            revision_id TEXT NOT NULL,
            context TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (kind, chunk_id)
        );
        CREATE INDEX chunk_contexts_revision ON chunk_contexts (revision_id);
        CREATE VIRTUAL TABLE chunk_contexts_fts USING fts5(
            context, kind UNINDEXED, chunk_id UNINDEXED,
            tokenize='unicode61 remove_diacritics 2'
        );
        CREATE TABLE section_summaries (
            id INTEGER PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('source', 'note')),
            doc_id TEXT NOT NULL,
            revision_id TEXT NOT NULL,
            level TEXT NOT NULL CHECK (level IN ('section', 'document')),
            heading TEXT NOT NULL,
            location_id TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (revision_id, level, location_id)
        );
        CREATE VIRTUAL TABLE section_summaries_fts USING fts5(
            heading, text, content='section_summaries', content_rowid='id',
            tokenize='unicode61 remove_diacritics 2'
        );
        CREATE TABLE context_sizes (
            turn_id TEXT PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            blocks_json TEXT NOT NULL,
            dropped_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        ALTER TABLE retrieval_misses ADD COLUMN kind TEXT NOT NULL DEFAULT 'none';
        ALTER TABLE retrieval_misses ADD COLUMN best_score REAL
        """,
    ),
]

from assistant.continuity.memory_schema import MIGRATIONS as MEMORY_MIGRATIONS  # noqa: E402
from assistant.learning.companion_schema import MIGRATIONS as COMPANION_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(COMPANION_MIGRATIONS)
MIGRATIONS.extend(MEMORY_MIGRATIONS)
from assistant.mentor.habit_schema import MIGRATIONS as HABIT_MIGRATIONS  # noqa: E402
from assistant.notes.overlay_schema import MIGRATIONS as OVERLAY_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(OVERLAY_MIGRATIONS)
MIGRATIONS.extend(HABIT_MIGRATIONS)
from assistant.mentor.rehearsal_schema import MIGRATIONS as REHEARSAL_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(REHEARSAL_MIGRATIONS)
from assistant.learning.boards.schema import MIGRATIONS as BOARD_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(BOARD_MIGRATIONS)
from assistant.learning.missions.schema import MIGRATIONS as MISSION_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(MISSION_MIGRATIONS)
from assistant.audit.schema import MIGRATIONS as AUDIT_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(AUDIT_MIGRATIONS)
from assistant.agent.trace_schema import MIGRATIONS as TRACE_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(TRACE_MIGRATIONS)
from assistant.agent.modes_schema import MIGRATIONS as MODE_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(MODE_MIGRATIONS)
from assistant.drill.schema import MIGRATIONS as DRILL_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(DRILL_MIGRATIONS)
from assistant.letters.schema import MIGRATIONS as LETTER_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(LETTER_MIGRATIONS)
from assistant.notebooks.schema import MIGRATIONS as NOTEBOOK_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(NOTEBOOK_MIGRATIONS)
from assistant.conversations.sources_schema import MIGRATIONS as SOURCE_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(SOURCE_MIGRATIONS)
from assistant.jobs.tidy_schema import MIGRATIONS as TIDY_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(TIDY_MIGRATIONS)
from assistant.continuity.recaps import MIGRATIONS as RECAP_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(RECAP_MIGRATIONS)
from assistant.study_coach.schema import MIGRATIONS as STUDY_COACH_MIGRATIONS  # noqa: E402

MIGRATIONS.extend(STUDY_COACH_MIGRATIONS)
LATEST_VERSION = max(version for version, _ in MIGRATIONS)


def migrate(db: Database) -> None:
    with db.write() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            " version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
        # Gemini's independently used branch assigned its voice column to 1220, the
        # companion branch's activity-table step. Recognize that exact old shape and
        # reclassify only its migration marker, preserving settings and applied_at.
        # The missing companion step then runs normally in this same transaction.
        if 1220 in applied and not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='learning_activity_runs'"
        ).fetchone():
            if _voice_mode_exists(conn) and 1300 not in applied:
                conn.execute("UPDATE schema_version SET version=1300 WHERE version=1220")
                applied.remove(1220)
                applied.add(1300)
            else:
                raise UnsupportedSchemaError(
                    "schema step 1220 has an unrecognized shape; the database was not changed"
                )
        unknown = applied - {version for version, _ in MIGRATIONS}
        if unknown:
            raise UnsupportedSchemaError(
                f"database has schema steps {sorted(unknown)} that this app does not know"
            )
        for version, sql in sorted(MIGRATIONS):
            if version in applied:
                continue
            # A legacy voice column may already exist even when its new marker does
            # not. Recording the new step must not add the column a second time.
            if version != 1300 or not _voice_mode_exists(conn):
                for statement in _statements(sql):
                    conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, datetime('now'))",
                (version,),
            )


def _voice_mode_exists(conn) -> bool:
    return any(row[1] == "live_mode" for row in conn.execute("PRAGMA table_info(voice_settings)"))


def _statements(sql: str) -> list[str]:
    # executescript() commits implicitly. complete_statement also understands trigger
    # bodies and quoted semicolons, so each statement stays in our transaction.
    statements, pending = [], ""
    for fragment in sql.split(";"):
        pending += fragment + ";"
        if sqlite3.complete_statement(pending):
            if pending.strip().strip(";").strip():
                statements.append(pending.strip())
            pending = ""
    if pending.strip().strip(";").strip():
        statements.append(pending.rstrip(";"))
    return statements
