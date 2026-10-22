"""Loads every feature module and connects the ones that read each other's records.

Feature modules register job handlers, reference resolvers, and periodic tasks when they
are imported. Both the app factory and the worker import this module, so a worker started
on its own (`python -m assistant worker`) knows every job kind the API can queue.
Cross-module hooks live here rather than in either module, so features stay independent.
"""

from assistant.calendar.google import build_calendar
from assistant.coaching import service as coaching
from assistant.coaching.daily import DailyPlanner
from assistant.continuity import refs
from assistant.continuity import service as continuity
from assistant.continuity.profile import ProfileService
from assistant.jobs.service import JobService
from assistant.jobs.worker import WorkerContext, register_periodic
from assistant.learning import recall as _recall  # noqa: F401 - registers its resolver
from assistant.learning import service as _learning  # noqa: F401 - registers its resolvers
from assistant.learning.recall import RecallService
from assistant.reminders.scheduler import morning_plans, tick_all
from assistant.usage.service import StudySessions
from assistant.workspaces.service import SettingsService, WorkspaceService

# The bookmark fallback lists the workspace's open actions, which coaching owns.
refs.register_open_actions(coaching.open_actions)
refs.register("action", coaching.action_ref_available)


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
        calendar=build_calendar(ctx.db, ctx.clock, ctx.settings),
        on_morning=morning_plans(WorkspaceService(ctx.db, ctx.clock), planner),
    )


register_periodic("reminders.tick", 60, _tick_reminders)
