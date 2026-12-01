"""Loads every feature module and connects the ones that read each other's records.

Feature modules register job handlers, reference resolvers, and periodic tasks when they
are imported. Both the app factory and the worker import this module, so a worker started
on its own (`python -m assistant worker`) knows every job kind the API can queue.
Cross-module hooks live here rather than in either module, so features stay independent.
"""

import logging

from assistant.agent import jobs as agent_jobs
from assistant.agent.providers import build_models
from assistant.audit import jobs as _audit_jobs  # noqa: F401 - manual feedback audit jobs
from assistant.calendar.google import build_calendar
from assistant.coaching import lookback
from assistant.coaching import service as coaching
from assistant.coaching.daily import DailyPlanner
from assistant.coaching.models import ActionDraft
from assistant.coaching.weekly import WeeklyCheckIns
from assistant.companion import summary as evening
from assistant.companion.push import PushChannel, build_push
from assistant.continuity import consolidation as _consolidation  # noqa: F401 - the memory pass
from assistant.continuity import followups, refs, tidy
from assistant.continuity import service as continuity
from assistant.continuity.profile import ProfileService
from assistant.conversations import summaries as _summaries  # noqa: F401 - the summary job
from assistant.core.contracts import OwnerContext
from assistant.debrief import jobs as debrief_jobs
from assistant.debrief import service as debrief
from assistant.ide import nudges as _ide_nudges  # noqa: F401 - the nudge job
from assistant.ide import watch as _ide_watch  # noqa: F401 - watched folders and retention
from assistant.interview import feedback
from assistant.interview import imports as _interview_imports  # noqa: F401 - the import job
from assistant.interview import sessions as interviews
from assistant.interview.bank import QuestionBank
from assistant.jobprep import jobs as _jobprep  # noqa: F401 - registers the job prep job
from assistant.jobs.service import JobService
from assistant.jobs.worker import WorkerContext, register_periodic, register_worker_start
from assistant.learning import activity_jobs as _activity_jobs  # noqa: F401 - companion jobs
from assistant.learning import exercises as _exercises  # noqa: F401 - exercise jobs
from assistant.learning import misconceptions
from assistant.learning import recall as _recall  # noqa: F401 - registers its resolver
from assistant.learning import revisions as _revisions  # noqa: F401 - the rewrite job
from assistant.learning import service as _learning  # noqa: F401 - registers its resolvers
from assistant.learning import workshops as _workshops  # noqa: F401 - workshop jobs
from assistant.learning.recall import RecallService
from assistant.letters import jobs as _letter_jobs  # noqa: F401 - the letter reply job
from assistant.library import review
from assistant.library.blobs import BlobStore
from assistant.library.service import note_ref_available
from assistant.lifecycle import export as _export  # noqa: F401 - registers the export job
from assistant.lifecycle import nightly
from assistant.lifecycle.maintenance import sweep_orphan_blobs
from assistant.mail import jobs as mail_jobs
from assistant.mail.service import build_mail
from assistant.maps import breakdown as _map_breakdown  # noqa: F401 - the breakdown job
from assistant.maps import builder as _map_builder  # noqa: F401 - the map build job
from assistant.mentor import ports as mentor_ports
from assistant.mentor import rehearsal_jobs as _rehearsal_jobs  # noqa: F401 - opt-in feedback
from assistant.mentor.service import MentorService
from assistant.notebooks import jobs as _notebook_jobs  # noqa: F401
from assistant.notes import engine as _notes_engine  # noqa: F401 - the make_notes job
from assistant.notes import workspace as _notes_workspace
from assistant.practice import drafts as _practice_drafts  # noqa: F401 - the draft job
from assistant.prep import service as prep
from assistant.reminders.channels import BrowserNotificationChannel, InAppChannel
from assistant.reminders.scheduler import MentorRoutine, morning_plans, tick_all
from assistant.research import service as _research  # noqa: F401 - the study guide job
from assistant.retrieval import embeddings, enrich, rerank
from assistant.retrieval.citations import location_ref_available
from assistant.sources import folders as _source_folders  # noqa: F401 - scan job and schedule
from assistant.sources import reextract as _source_reextract  # noqa: F401 - re-read old sources
from assistant.sources.service import source_ref_available
from assistant.study_coach import jobs as _study_coach_jobs  # noqa: F401 - course-plan extraction
from assistant.study_coach.delivery import StudyCoachDeliveries, study_app_url
from assistant.study_coach.email import build_study_email
from assistant.study_coach.service import StudyCoachService
from assistant.telegram import digests as telegram_digests
from assistant.telegram.digests import TelegramDigests
from assistant.telegram.service import TelegramChannel, build_bot
from assistant.usage.service import StudySessions
from assistant.usage.traces import wrap_models
from assistant.workspaces.service import SettingsService, WorkspaceService

log = logging.getLogger(__name__)

# The bookmark fallback lists the workspace's open actions, which coaching owns.
refs.register_open_actions(coaching.open_actions)
refs.register("action", coaching.action_ref_available)
refs.register("study_guide", note_ref_available)
refs.register("my_note", note_ref_available)
refs.register("source", source_ref_available)
refs.register("source_location", location_ref_available)


def _personal_goals(conn, ctx) -> list[dict]:
    """The mentor suggests only for the owner's personal goals, and only active ones."""
    rows = conn.execute(
        "SELECT id, state FROM goals WHERE owner_id = ? AND personal = 1", (ctx.owner_id,)
    ).fetchall()
    return [{"id": row["id"], "state": row["state"]} for row in rows]


def _accept_suggestion(db, clock, ctx, suggestion: dict, request_id: str) -> str | None:
    """An accepted mentor suggestion becomes an accepted action on its goal."""
    if suggestion["kind"] == "rest":
        return None  # rest is not a task
    with db.read() as conn:
        goal = conn.execute(
            "SELECT workspace_id FROM goals WHERE id = ? AND owner_id = ?",
            (suggestion["goal_id"], ctx.owner_id),
        ).fetchone()
    if goal is None:
        return None
    draft = ActionDraft(
        kind="commitment",
        goal_id=suggestion["goal_id"],
        title=suggestion["text"],
        reason="You accepted this suggestion from your mentor.",
        minutes=max(1, suggestion["minutes"]),
        finish_condition="Done once today.",
        smaller_version=suggestion["smaller_version"],
        origin_message_id=None,
    )
    action = coaching.CoachingService(db, clock).create(
        ctx, goal["workspace_id"], draft, request_id
    )
    return action["id"]


mentor_ports.register_personal_goals(_personal_goals)
mentor_ports.register_accept_suggestion(_accept_suggestion)


def _sweep_closed_sessions(ctx: WorkerContext) -> None:
    """Queue bookmark jobs for study sessions that went idle since the last sweep."""
    profiles = ProfileService(ctx.db, ctx.clock, SettingsService(ctx.db, ctx.clock))
    continuity.ContinuityService(
        ctx.db,
        ctx.clock,
        StudySessions(ctx.db, ctx.clock),
        JobService(ctx.db, ctx.clock),
        profiles,
    ).sweep_all()


register_periodic("continuity.sweep_closed_sessions", 60, _sweep_closed_sessions)


def _study_coach_delivery(ctx: WorkerContext) -> None:
    coach = StudyCoachService(ctx.db, ctx.clock, jobs=JobService(ctx.db, ctx.clock))
    service = StudyCoachDeliveries(
        ctx.db,
        ctx.clock,
        coach,
        build_study_email(ctx.db, ctx.clock, ctx.settings, coach),
        build_bot(ctx.settings),
        study_app_url(ctx.settings),
    )
    service.tick_all(ctx.clock.now())


register_periodic("study_coach.delivery", 60, _study_coach_delivery)


def _memory_week(ctx: WorkerContext) -> None:
    """On Sunday, queue each owner's weekly memory tidy-up (memory research R10-R12)."""
    tidy.queue_due(ctx.db, ctx.clock, JobService(ctx.db, ctx.clock))


register_periodic("memory.weekly", 60 * 60, _memory_week)


def _enrich(ctx: WorkerContext) -> None:
    """With a live light model, write context sentences and section summaries for newly
    imported documents (memory research R16, R20)."""
    enrich.tick(ctx.db, ctx.clock, JobService(ctx.db, ctx.clock))


register_periodic("retrieval.enrich", 10 * 60, _enrich)


def _telegram_channels(ctx: WorkerContext) -> list:
    bot = build_bot(ctx.settings)
    return [TelegramChannel(ctx.db, bot)] if bot is not None else []


def _telegram_morning(ctx: WorkerContext):
    bot = build_bot(ctx.settings)
    return TelegramDigests(ctx.db, ctx.clock, bot).morning if bot is not None else None


def _telegram_evening(ctx: WorkerContext) -> None:
    """Send the evening summary to the linked chat, with its note once that is written."""
    bot = build_bot(ctx.settings)
    if bot is None:
        return
    digests = TelegramDigests(ctx.db, ctx.clock, bot)
    live_note = agent_jobs.live_model("light", "day_note") is not None
    with ctx.db.read() as conn:
        owners = [row[0] for row in conn.execute("SELECT owner_id FROM telegram_links")]
    for owner_id in owners:
        try:
            digests.evening(
                OwnerContext(owner_id=owner_id, auth_session_id="worker:telegram"), live_note
            )
        except Exception:  # noqa: BLE001 - one owner's failure must not stop the others
            log.exception("telegram evening message failed")


register_periodic("telegram.evening", 60, _telegram_evening)


def _telegram_weekly(ctx: WorkerContext) -> None:
    """On Sunday evening, send the week's check-in and numbers to the linked chat."""
    bot = build_bot(ctx.settings)
    if bot is None:
        return
    digests = TelegramDigests(ctx.db, ctx.clock, bot)
    live_note = agent_jobs.live_model("light", "week_note") is not None
    jobs = JobService(ctx.db, ctx.clock) if live_note else None
    checkins = WeeklyCheckIns(ctx.db, ctx.clock, jobs)
    with ctx.db.read() as conn:
        owners = [row[0] for row in conn.execute("SELECT owner_id FROM telegram_links")]
    for owner_id in owners:
        try:
            digests.weekly(
                OwnerContext(owner_id=owner_id, auth_session_id="worker:telegram"),
                checkins,
                live_note,
            )
        except Exception:  # noqa: BLE001 - one owner's failure must not stop the others
            log.exception("telegram weekly message failed")


register_periodic("telegram.weekly", 5 * 60, _telegram_weekly)


def _tick_reminders(ctx: WorkerContext) -> None:
    """Deliver due reminders, collect missed ones into a catch-up card, and sync the calendar."""
    profiles = ProfileService(ctx.db, ctx.clock, SettingsService(ctx.db, ctx.clock))
    planner = DailyPlanner(
        ctx.db, ctx.clock, availability=profiles, recall=RecallService(ctx.db, ctx.clock)
    )
    tick_all(
        ctx.db,
        ctx.clock,
        ctx.clock.now(),
        channels=[
            InAppChannel(ctx.clock),
            BrowserNotificationChannel(ctx.clock),
            PushChannel(ctx.db, build_push(ctx.db, ctx.clock, ctx.settings)),
            *_telegram_channels(ctx),
        ],
        calendar=build_calendar(ctx.db, ctx.clock, ctx.settings),
        on_morning=morning_plans(
            WorkspaceService(ctx.db, ctx.clock), planner, then=_telegram_morning(ctx)
        ),
        routine=MentorRoutine(ctx.db, MentorService(ctx.db, ctx.clock, profiles)),
    )


register_periodic("reminders.tick", 60, _tick_reminders)


def _evening_summaries(ctx: WorkerContext) -> None:
    """Write and send each owner's evening summary once its time has come."""
    push = build_push(ctx.db, ctx.clock, ctx.settings)
    summaries = evening.EveningSummaries(ctx.db, ctx.clock, push, JobService(ctx.db, ctx.clock))
    evening.tick_all(summaries, ctx.clock.now())


register_periodic("companion.evening_summary", 60, _evening_summaries)


def _expire_interviews(ctx: WorkerContext) -> None:
    """End interviews whose timebox ran out, even if no message arrives after."""
    bank = QuestionBank(ctx.db, ctx.clock)
    interviews.tick_all(interviews.InterviewSessions(ctx.db, ctx.clock, bank))


register_periodic("interview.expire_sessions", 30, _expire_interviews)


def _queue_interview_feedback(ctx: WorkerContext) -> None:
    """Review finished interviews (and finished practice answers) that aren't queued yet."""
    feedback.tick_all(feedback.InterviewFeedback(ctx.db, ctx.clock, JobService(ctx.db, ctx.clock)))


register_periodic("interview.queue_feedback", 30, _queue_interview_feedback)


def _scan_misconceptions(ctx: WorkerContext) -> None:
    """Look for repeated mistakes in workspaces with new weak points since their last scan."""
    misconceptions.tick_all(
        misconceptions.Misconceptions(ctx.db, ctx.clock, JobService(ctx.db, ctx.clock))
    )


register_periodic("learning.scan_misconceptions", 10 * 60, _scan_misconceptions)


def _prepare(ctx: WorkerContext) -> None:
    """Prepare one useful thing for an active goal with work coming up (at most two a day)."""
    prep.tick_all(prep.Preparation(ctx.db, ctx.clock, JobService(ctx.db, ctx.clock)))


register_periodic("prep.tick", 15 * 60, _prepare)


def _lookbacks(ctx: WorkerContext) -> None:
    """Make each owner's scheduled look-back when it is due."""
    lookback.tick_all(lookback.LookBacks(ctx.db, ctx.clock))


register_periodic("coaching.lookbacks", 60 * 60, _lookbacks)


def _debriefs(ctx: WorkerContext) -> None:
    """Write each owner's morning debrief once their write time has passed."""
    debrief.tick_all(debrief_jobs.service(ctx.db, ctx.clock, JobService(ctx.db, ctx.clock)))


register_periodic("debrief.tick", 10 * 60, _debriefs)


def _letter_telegram_lines(conn, ctx, clock):
    from assistant.letters.follow_through import telegram_lines

    return telegram_lines(conn, ctx, clock)


def _letter_follow_ups(ctx: WorkerContext) -> None:
    """At most one short follow-up note a day, about a step he accepted from a letter."""
    from assistant.coaching.service import CoachingService
    from assistant.letters.follow_through import FollowThrough, tick_all

    tick_all(FollowThrough(ctx.db, ctx.clock, CoachingService(ctx.db, ctx.clock)))


register_periodic("letters.follow_ups", 10 * 60, _letter_follow_ups)
# The morning Telegram message carries the debrief's first strength and main task.
telegram_digests.MORNING_LINES.append(debrief.telegram_lines)
telegram_digests.MORNING_LINES.append(followups.telegram_lines)
# A check-in waiting from a letter: one line, never letter text.
telegram_digests.MORNING_LINES.append(_letter_telegram_lines)


def _sweep_orphan_blobs(ctx: WorkerContext) -> None:
    """Remove blob files no record has referenced for seven days."""
    sweep_orphan_blobs(ctx.db, BlobStore(ctx.settings.data_dir / "blobs"), ctx.clock.now())


register_periodic("lifecycle.sweep_orphan_blobs", 24 * 60 * 60, _sweep_orphan_blobs)


def _prune_notebook_checkpoints(ctx: WorkerContext) -> None:
    """Keep notebook draft history bounded; committed revisions stay untouched."""
    from assistant.notebooks.lifecycle import prune_checkpoints

    prune_checkpoints(ctx.db, ctx.clock.now())


register_periodic("notebooks.prune_checkpoints", 24 * 60 * 60, _prune_notebook_checkpoints)


def _nightly_backup(ctx: WorkerContext) -> None:
    """Back up once a day at or after ASSISTANT_BACKUP_HOUR, keeping the newest few."""
    now = ctx.clock.now()
    if nightly.due(ctx.settings, now):
        nightly.run(ctx.settings, now)


register_periodic("lifecycle.nightly_backup", 10 * 60, _nightly_backup)

# With a live model, the bookmark policy writes session bookmarks; the fallback stays for
# demo mode and refused budgets.
continuity.set_bookmark_writer(agent_jobs.write_bookmark)


def _worker_models(ctx: WorkerContext) -> None:
    """A worker started on its own gets the same models as the app: the live note reviewer
    and the policy jobs."""
    models = wrap_models(build_models(ctx.settings, ctx.db, clock=ctx.clock), ctx.db, ctx.clock)
    _notes_workspace.configure_worker(ctx)
    review.set_reviewer(review.PolicyReviewer(models))
    if not agent_jobs.configured():
        agent_jobs.configure(models, ctx.settings.data_dir)
        mail_jobs.configure(build_mail(ctx.db, ctx.clock, ctx.settings).port_factory)
    if rerank.current() is None:
        rerank.configure(rerank.build(ctx.settings.reranker_url))


register_worker_start(_worker_models)


def _embed(ctx: WorkerContext) -> None:
    """Give new chunks and messages a vector, a few batches at a time (search by meaning)."""
    embedder = embeddings.current()
    if embedder is None:
        embedder = embeddings.build(ctx.settings)
        if embedder is None:
            return
        embeddings.configure(embedder)
    for _ in range(EMBED_BATCHES):
        if not embeddings.index_some(ctx.db, ctx.clock, embedder):
            return


EMBED_BATCHES = 4
register_periodic("retrieval.embed", 30, _embed)
