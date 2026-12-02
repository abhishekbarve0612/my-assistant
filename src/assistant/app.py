"""The FastAPI application factory. Domain services hang off app.state.services."""

import asyncio
import contextlib
import logging
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

# Feature modules register job handlers and cross-module hooks when imported.
from assistant import features  # noqa: F401
from assistant.agent import jobs as agent_jobs
from assistant.agent import model_routes
from assistant.agent.catalog import Catalog
from assistant.agent.context import ContextPacker
from assistant.agent.loop import agent_runner
from assistant.agent.providers import ModelChoices, build_models
from assistant.agent.rules import StudyRules
from assistant.agent.tools import default_registry
from assistant.calendar import routes as calendar_routes
from assistant.calendar.google import build_calendar
from assistant.capture import routes as capture_routes
from assistant.capture.service import CaptureService
from assistant.coaching import lookback_routes, session_routes
from assistant.coaching import routes as coaching_routes
from assistant.coaching.daily import DailyPlanner
from assistant.coaching.lookback import LookBacks
from assistant.coaching.service import CoachingService
from assistant.coaching.session import DailySessions
from assistant.coaching.weekly import WeeklyCheckIns
from assistant.companion import routes as companion_routes
from assistant.companion.push import PushChannel, build_push
from assistant.companion.summary import EveningSummaries
from assistant.config import Settings
from assistant.connections import routes as connection_routes
from assistant.continuity import routes as continuity_routes
from assistant.continuity.memory import MemoryService
from assistant.continuity.profile import ProfileService
from assistant.continuity.service import ContinuityService
from assistant.conversations import routes as conversation_routes
from assistant.conversations.service import ConversationService
from assistant.conversations.summaries import ThreadSummaries
from assistant.core.clock import Clock, SystemClock
from assistant.core.contracts import DomainError
from assistant.core.db import Database
from assistant.core.migrations import migrate
from assistant.debrief import routes as debrief_routes
from assistant.debrief.service import Debriefs
from assistant.drill import routes as drill_routes
from assistant.drill.engine import Engine
from assistant.drill.service import DrillService
from assistant.dsa import jobs as dsa_jobs  # noqa: F401 - registers the DSA job handlers
from assistant.dsa import routes as dsa_routes
from assistant.dsa.leetcode import LeetCodeClient
from assistant.dsa.problems import ProblemService
from assistant.dsa.sessions import DsaSessions
from assistant.focus import routes as focus_routes
from assistant.focus.decisions import Decisions
from assistant.focus.preferences import Preferences
from assistant.focus.service import FocusService
from assistant.ide import routes as ide_routes
from assistant.ide.actions import IdeActions
from assistant.ide.nudges import Nudges
from assistant.ide.service import IdeService
from assistant.identity import routes as identity_routes
from assistant.identity.service import IdentityService
from assistant.interview import routes as interview_routes
from assistant.interview.bank import QuestionBank
from assistant.interview.feedback import InterviewFeedback
from assistant.interview.readiness import InterviewReadiness
from assistant.interview.sessions import InterviewSessions
from assistant.jobprep import routes as jobprep_routes
from assistant.jobprep.service import JobPreps
from assistant.jobs import routes as job_routes
from assistant.jobs.service import JobService
from assistant.labs import routes as lab_routes
from assistant.labs.service import LabService
from assistant.learning import adaptive_routes
from assistant.learning import companion_routes as learning_companion_routes
from assistant.learning import routes as learning_routes
from assistant.learning.activities import ActivityService
from assistant.learning.assistance import AssistancePlanner
from assistant.learning.boards import routes as board_routes
from assistant.learning.boards.service import BoardService
from assistant.learning.exercises import Exercises
from assistant.learning.misconceptions import Misconceptions
from assistant.learning.missions import routes as mission_routes
from assistant.learning.missions.service import MissionService
from assistant.learning.recall import RecallService
from assistant.learning.recall_from import RecallFrom
from assistant.learning.revisions import Revisions
from assistant.learning.service import LearningService
from assistant.learning.stuck import StuckService
from assistant.learning.workshops import Workshops
from assistant.letters import routes as letter_routes
from assistant.letters.follow_through import FollowThrough
from assistant.letters.service import Letters
from assistant.library import review
from assistant.library import routes as library_routes
from assistant.library.blobs import BlobStore
from assistant.library.review import ReviewService
from assistant.library.service import LibraryService
from assistant.lifecycle import routes as lifecycle_routes
from assistant.lifecycle.deletion import DeletionService
from assistant.lifecycle.export import ExportService
from assistant.lifecycle.maintenance import startup_checks
from assistant.mail import jobs as mail_jobs
from assistant.mail import routes as mail_routes
from assistant.mail.service import build_mail
from assistant.maps import routes as map_routes
from assistant.maps.breakdown import Breakdowns
from assistant.maps.learn import LearnService
from assistant.maps.service import MapService
from assistant.maps.topic_notes import TopicNotes
from assistant.mentor import coaching_routes as personal_coaching_routes
from assistant.mentor import routes as mentor_routes
from assistant.mentor.habits import HabitService
from assistant.mentor.onboarding import Onboarding
from assistant.mentor.rehearsals import RehearsalService
from assistant.mentor.service import MentorService
from assistant.mentor.wording import SuggestionWording
from assistant.notebooks import routes as notebook_routes
from assistant.notebooks.assistance import NotebookAssistance
from assistant.notebooks.service import NotebookService
from assistant.notebooks.study import NotebookStudy
from assistant.notes import learning_routes as note_learning_routes
from assistant.notes import routes as notes_routes
from assistant.notes.overlays import OverlayService
from assistant.notes.service import NotesService
from assistant.practice import routes as practice_routes
from assistant.practice.service import PracticeService
from assistant.prep import routes as prep_routes
from assistant.prep.returning import ReturnBrief
from assistant.prep.service import Preparation
from assistant.reminders import routes as reminder_routes
from assistant.reminders.channels import BrowserNotificationChannel, InAppChannel
from assistant.reminders.scheduler import (
    CombinedRoutine,
    MentorRoutine,
    ReminderScheduler,
    morning_plans,
)
from assistant.research import routes as research_routes
from assistant.research.brave import BraveSearch
from assistant.research.engines import SearxngSearch, TavilySearch
from assistant.research.service import ResearchService
from assistant.research.web import WebResearch
from assistant.retrieval import embeddings, rerank
from assistant.retrieval import routes as retrieval_routes
from assistant.retrieval.citations import Citations
from assistant.retrieval.service import RetrievalService
from assistant.sources import routes as source_routes
from assistant.sources.service import SourceService
from assistant.study_coach import routes as study_coach_routes
from assistant.study_coach.chat import StudyCoachChat
from assistant.study_coach.delivery import StudyCoachDeliveries, study_app_url
from assistant.study_coach.email import build_study_email
from assistant.study_coach.service import StudyCoachService
from assistant.telegram import routes as telegram_routes
from assistant.telegram.service import TelegramBridge, TelegramLinks, build_bot
from assistant.telegram.service import poll as telegram_poll
from assistant.usage import routes as usage_routes
from assistant.usage.service import BudgetService, StudySessions
from assistant.usage.traces import Traces, wrap_models
from assistant.voice import routes as voice_routes
from assistant.voice.settings import VoiceSettings
from assistant.voice.speech import SpeechConfig, SpeechServer
from assistant.workspaces import routes as workspace_routes
from assistant.workspaces.service import SettingsService, WorkspaceService

# Status codes for DomainError codes (spec §6). Anything unlisted is a 400.
logger = logging.getLogger(__name__)

STATUS_BY_CODE = {
    "unauthenticated": 401,
    "forbidden": 403,
    "not_found": 404,
    "conflict": 409,
    "stale_revision": 409,
    "request_id_conflict": 409,
    "too_large": 413,
    "invalid": 422,
    "request_id_required": 422,
    "too_many_attempts": 429,
    "budget_exceeded": 429,
    "budget_not_configured": 429,
    "budget_blocked": 429,
    "session_ended": 409,
    "unpriced": 422,
    "calendar_not_configured": 422,
    "mail_not_configured": 422,
    "model_not_configured": 503,
    "model_unavailable": 409,
    "voice_not_configured": 409,
    "voice_unavailable": 503,
    "voice_failed": 502,
    "url_invalid": 422,
    "url_blocked": 422,
    "fetch_failed": 502,
    "fetch_timeout": 504,
    "fetch_too_large": 413,
    "fetch_unsupported_type": 415,
}


def create_app(settings: Settings, clock: Clock | None = None) -> FastAPI:
    logging.getLogger("uvicorn.access").addFilter(study_coach_routes.redact_callback_query)
    clock = clock or SystemClock()
    db = Database(settings.data_dir / "assistant.sqlite3")
    migrate(db)

    for part in settings.cloud_switched_off:
        logger.info("cloud host: switched off %s", part)
    identity = IdentityService(db, clock, settings)
    if settings.is_loopback:
        identity.ensure_local_owner()
    if settings.owner_passphrase:
        passphrase_val = settings.owner_passphrase.get_secret_value().strip()
        if passphrase_val and not identity.is_initialised():
            identity.initialize(passphrase_val)
    if settings.phone_host and not identity.is_initialised():
        raise RuntimeError(
            f"Phone access through {settings.phone_host} needs an owner passphrase. "
            "Set ASSISTANT_OWNER_PASSPHRASE or initialise with `python -m assistant init`."
        )
    if not settings.is_loopback and not identity.is_initialised():
        if settings.cloud:
            raise RuntimeError(
                "No owner passphrase is set. In the Render dashboard, open the service's "
                "Environment tab and add ASSISTANT_OWNER_PASSPHRASE (12+ characters), then "
                "redeploy. You sign in to the app with it."
            )
        raise RuntimeError(
            f"Binding to {settings.bind_host} needs an owner passphrase. "
            "Set ASSISTANT_OWNER_PASSPHRASE or initialise with `python -m assistant init`."
        )

    blobs = BlobStore(settings.data_dir / "blobs")
    app = FastAPI(title="Assistant", docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.clock = clock
    app.state.db = db
    # Tests replace entries here to inject fakes; later tasks register their services.
    app.state.services = SimpleNamespace(
        identity=identity,
        workspaces=WorkspaceService(db, clock),
        settings=SettingsService(db, clock),
        study_sessions=StudySessions(db, clock),
        budgets=BudgetService(db, clock),
        jobs=JobService(db, clock),
        job_preps=JobPreps(db, clock, JobService(db, clock)),
        library=LibraryService(db, clock, blobs),
        coaching=CoachingService(db, clock),
        weekly_checkins=WeeklyCheckIns(db, clock, JobService(db, clock)),
        sources=SourceService(db, clock, blobs, data_dir=settings.data_dir),
        retrieval=RetrievalService(db, clock),
        citations=Citations(db),
    )
    services = app.state.services
    # The models the owner can pick from, and their pick (agent/catalog.py, migration 900).
    model_catalog = Catalog.from_settings(settings)
    services.model_catalog = model_catalog
    services.model_choices = ModelChoices(db, clock)
    # Voice mode: the local speech server and the owner's voice settings.
    services.speech = SpeechServer(SpeechConfig.from_settings(settings))
    services.voice_settings = VoiceSettings(db, clock)
    services.conversations = ConversationService(
        db,
        clock,
        models=wrap_models(build_models(settings, db, model_catalog, clock), db, clock),
        study_sessions=services.study_sessions,
        budgets=services.budgets,
        settings=services.settings,
        # A chat-only study session still gets its bookmark (continuity is set up below).
        on_turn_start=lambda ctx, workspace_id: services.continuity.note_use(ctx, workspace_id),
    )
    services.rehearsals = RehearsalService(db, clock, services.conversations, services.workspaces)
    agent_jobs.configure(services.conversations.models, settings.data_dir)
    # Search by meaning when a local embedding model is set (retrieval/embeddings.py).
    embeddings.configure(embeddings.build(settings))
    rerank.configure(rerank.build(settings.reranker_url))
    # Turns a previous process left running are closed before any new one starts.
    services.conversations.recover_interrupted()
    services.profiles = ProfileService(db, clock, services.settings)
    services.traces = Traces(db, clock, services.conversations.models)
    services.memory = MemoryService(db, clock)
    services.continuity = ContinuityService(
        db, clock, services.study_sessions, services.jobs, services.profiles
    )
    services.learning = LearningService(db, clock, services.continuity)
    services.activities = ActivityService(db, clock, services.jobs)
    services.boards = BoardService(db, clock)
    services.missions = MissionService(db, clock, services.activities)
    services.stuck = StuckService(db, clock, settings.companion_visual_enabled)
    services.assistance = AssistancePlanner(db, clock)
    services.companion_learning_enabled = settings.companion_learning_enabled
    services.companion_visual_enabled = settings.companion_visual_enabled
    services.companion_personal_enabled = settings.companion_personal_enabled
    # Scenario labs: exact what-if models; a prediction before a run counts as practice.
    services.labs = LabService(db, clock, services.learning)
    # Learning maps: a subject's topics in teaching order, the spine the study modes share.
    services.maps = MapService(db, clock, services.retrieval)
    # Learn mode: a tutor thread teaching one topic in fixed steps the server keeps.
    services.learn = LearnService(db, clock, services.maps, services.workspaces)
    services.learn.companion_enabled = settings.companion_learning_enabled
    # Break this down: the next level under one topic, kept as a proposal for his OK.
    services.breakdowns = Breakdowns(db, clock, services.jobs)
    services.research = ResearchService(services.sources, services.jobs)
    services.notes = NotesService(db, clock, services.jobs)
    services.note_overlays = OverlayService(db, clock, services.library, services.notes)
    brave, tavily = settings.brave_api_key, settings.tavily_api_key
    services.web_research = WebResearch(
        db,
        clock,
        BraveSearch(brave.get_secret_value()) if brave else None,
        searxng=SearxngSearch(settings.searxng_url) if settings.searxng_url else None,
        tavily=TavilySearch(tavily.get_secret_value()) if tavily else None,
    )
    # Notes for one map topic: its sources, or pages he picks, then the notes engine.
    from assistant.notes.workspace import configure as configure_notes_workspace

    configure_notes_workspace(services.research, services.web_research)
    services.topic_notes = TopicNotes(
        db, services.maps, services.notes, services.research, services.web_research
    )
    # Session purpose: an intention per thread, tangents parked for later (V3 task D1).
    services.focus = FocusService(db, clock)
    services.continuity.intentions = services.focus.session_intentions
    services.preferences = Preferences(db, clock)
    services.rules = StudyRules(db, clock)
    services.summaries = ThreadSummaries(db, clock, services.jobs)
    services.decisions = Decisions(db, clock)
    # DSA practice: LeetCode problems opened on request, tutor and interview sessions. The
    # interview service joins below, once it exists.
    problems = ProblemService(
        db,
        clock,
        services.jobs,
        LeetCodeClient(),
        enabled=settings.leetcode == "on",
        daily_limit=settings.leetcode_daily_limit,
    )
    services.notebooks = NotebookService(db, clock, services.library)
    services.notebook_assistance = NotebookAssistance(db, clock, services.library, services.jobs)
    services.notebook_study = NotebookStudy(
        db,
        clock,
        services.notebooks,
        services.sources,
        services.notes,
        RecallFrom(db, clock, services.jobs),
    )
    services.dsa = SimpleNamespace(
        problems=problems,
        sessions=DsaSessions(db, clock, problems, services.jobs, sources=services.sources),
    )
    services.conversations.before_turn.append(services.dsa.sessions.before_turn)
    # The IDE link: editors paired with a key, one linked folder per practice session, read
    # by the tutor and interviewer, never written (ide/).
    services.ide = IdeService(db, clock)
    services.ide_nudges = Nudges(services.ide, services.jobs)
    services.ide_actions = IdeActions(services.ide, services)
    services.workshops = Workshops(db, clock, services.jobs)
    # Project tasks: a practice codebase copied with a module's code taken out, worked as a
    # workshop in a watched folder (practice/). The originals are only ever read.
    services.practice = PracticeService(
        db,
        clock,
        services.workshops,
        services.ide,
        base_dir=settings.practice_dir,
        data_dir=settings.data_dir,
        catalog_root=settings.practice_catalog,
    )
    # The assistant's tools cover every service registered above.
    services.conversations.runner = agent_runner(
        default_registry(services), web=services.web_research, ide=services.ide
    )
    services.conversations.context_layers = ContextPacker(services)
    # Which remembered items each reply was shown and used (memory research R6).
    services.conversations.after_reply.append(services.conversations.context_layers.after_reply)
    services.recall = RecallService(db, clock)
    # Drill me: the server asks, marks and moves on (drill/).
    services.drill = DrillService(Engine(db, clock), services.retrieval, services.learning)
    services.conversations.drill = services.drill
    services.mentor = MentorService(db, clock, services.profiles)
    services.habits = HabitService(db, clock)
    services.onboarding = Onboarding(
        db,
        clock,
        services.profiles,
        services.conversations.models,
        services.study_sessions,
        services.budgets,
    )
    services.suggestion_wording = SuggestionWording(
        db, clock, services.conversations.models, services.study_sessions, services.budgets
    )
    services.reviews = ReviewService(
        db, clock, services.library, services.jobs, services.continuity
    )
    # Note reviews ask the conversation-tier model (paid models only; demo stays empty).
    review.set_reviewer(review.PolicyReviewer(services.conversations.models))
    # Daily commissions fit About me's weekly availability and leave room for due recall.
    services.daily_plans = DailyPlanner(
        db, clock, availability=services.profiles, recall=services.recall
    )
    # Reminders: the worker ticks them each minute; the app answers catch-up on demand.
    services.calendar = build_calendar(db, clock, settings)
    # Gmail, one label, read-only (V4 task J): its own sign-in, separate from the calendar's.
    services.mail = build_mail(db, clock, settings, services.jobs)
    mail_jobs.configure(services.mail.port_factory)
    services.study_coach = StudyCoachService(db, clock, jobs=services.jobs)
    services.study_coach_chat = StudyCoachChat(
        services.study_coach, services.conversations.models, services.budgets
    )
    services.study_email = build_study_email(db, clock, settings, services.study_coach)
    services.study_deliveries = StudyCoachDeliveries(
        db, clock, services.study_coach, services.study_email, build_bot(settings),
        study_app_url(settings), models=services.conversations.models,
    )
    # The bookmarklet's capture page saves pages as sources with a revocable token (V4 K).
    services.capture = CaptureService(db, clock, services.sources)
    services.exports = ExportService(db, clock, services.jobs)
    services.deletions = DeletionService(db, clock, blobs)
    # Reports (and logs) damage or missing files; it never repairs or resets data.
    app.state.health = startup_checks(db, blobs, settings)
    # Phones that turned notifications on; signing out stops them on that device.
    services.push = build_push(db, clock, settings)
    services.identity.on_logout.append(services.push.forget_session)
    services.evening_summaries = EveningSummaries(db, clock, services.push, services.jobs)
    services.question_bank = QuestionBank(db, clock)
    # Interviews left running while the app was stopped resume paused, their time kept.
    services.interviews = InterviewSessions(db, clock, services.question_bank)
    services.interviews.pause_interrupted()
    services.conversations.before_turn.append(services.interviews.before_turn)
    services.dsa.sessions.interviews = services.interviews
    services.interview_feedback = InterviewFeedback(db, clock, services.jobs)
    # V3: repeated mistakes, proposed from evidence and confirmed by the owner.
    services.misconceptions = Misconceptions(db, clock, services.jobs)
    services.exercises = Exercises(db, clock, services.jobs)
    services.revisions = Revisions(db, clock, services.learning, services.jobs)
    services.preparation = Preparation(db, clock, services.jobs)
    services.lookbacks = LookBacks(db, clock)
    # The daily debrief: yesterday's practice read across every mode, tasks into today's plan.
    services.debriefs = Debriefs(db, clock, services.jobs, services.daily_plans)
    # Letters: write it down, send it, get a considered reply (letters design, revision 2).
    services.letters = Letters(
        db,
        clock,
        services.jobs,
        settings=services.settings,
        workspaces=services.workspaces,
        coaching=services.coaching,
        study_sessions=services.study_sessions,
        habits=services.habits,
    )
    services.letter_follow_through = FollowThrough(db, clock, services.coaching)
    # Today's session: warm-up, one topic in Learn mode, one practice item, a closing line.
    services.daily_sessions = DailySessions(db, clock, services.maps, services.debriefs)
    services.return_brief = ReturnBrief(
        db, clock, services.continuity, services.focus, services.recall, services.preparation
    )
    services.interview_readiness = InterviewReadiness(
        db, clock, services.coaching, services.retrieval
    )
    services.reminders = ReminderScheduler(
        db,
        clock,
        channels=[
            InAppChannel(clock),
            BrowserNotificationChannel(clock),
            PushChannel(db, services.push),
        ],
        calendar=services.calendar,
        on_morning=morning_plans(services.workspaces, services.daily_plans),
        routine=(
            CombinedRoutine(MentorRoutine(db, services.mentor), services.habits)
            if settings.companion_personal_enabled
            else MentorRoutine(db, services.mentor)
        ),
    )
    # Sessions that closed while the app was not running still get their bookmark jobs.
    services.continuity.sweep_all()

    # The last middleware added runs first: unknown hosts are refused before anything else.
    app.add_middleware(identity_routes.MutationGuard, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        if request.url.path == "/api/v1/study-coach/deliveries/send-now":
            logger = logging.getLogger("assistant.api.responses")
            logger.error("API response method=%s path=%s status=%s body=%s", request.method, request.url.path, STATUS_BY_CODE.get(exc.code, 400), exc.to_json())
        return JSONResponse(exc.to_json(), status_code=STATUS_BY_CODE.get(exc.code, 400))

    api = APIRouter(prefix="/api/v1")

    @api.get("/health")
    def health() -> dict:
        return {"ok": True, "provider_mode": settings.provider_mode}

    api.include_router(identity_routes.router)
    api.include_router(workspace_routes.router)
    api.include_router(drill_routes.router)
    api.include_router(usage_routes.router)
    api.include_router(model_routes.router)
    api.include_router(voice_routes.router)
    api.include_router(job_routes.router)
    from assistant.audit.routes import router as audit_router

    api.include_router(audit_router)
    api.include_router(library_routes.router)
    api.include_router(coaching_routes.router)
    api.include_router(conversation_routes.router)
    api.include_router(learning_routes.router)
    api.include_router(learning_companion_routes.router)
    api.include_router(board_routes.router)
    api.include_router(mission_routes.router)
    api.include_router(continuity_routes.router)
    api.include_router(source_routes.router)
    api.include_router(mentor_routes.router)
    api.include_router(personal_coaching_routes.router)
    api.include_router(reminder_routes.router)
    api.include_router(calendar_routes.router)
    api.include_router(lifecycle_routes.router)
    api.include_router(retrieval_routes.router)
    api.include_router(research_routes.router)
    api.include_router(notebook_routes.router)
    api.include_router(notes_routes.router)
    api.include_router(note_learning_routes.router)
    api.include_router(mail_routes.router)
    api.include_router(capture_routes.router)
    api.include_router(study_coach_routes.router)
    api.include_router(ide_routes.router)
    api.include_router(companion_routes.router)
    api.include_router(interview_routes.router)
    api.include_router(adaptive_routes.router)
    api.include_router(focus_routes.router)
    api.include_router(prep_routes.router)
    api.include_router(lookback_routes.router)
    api.include_router(session_routes.router)
    api.include_router(telegram_routes.router)
    api.include_router(lab_routes.router)
    api.include_router(map_routes.router)
    api.include_router(dsa_routes.router)
    api.include_router(debrief_routes.router)
    api.include_router(letter_routes.router)
    api.include_router(practice_routes.router)
    api.include_router(connection_routes.router)
    api.include_router(jobprep_routes.router)
    app.include_router(api)
    _serve_web(app, settings.web_dist)
    _start_telegram(app)
    return app


def _start_telegram(app: FastAPI) -> None:
    """With a bot token, read the bot's messages for as long as the server runs."""
    services = app.state.services
    services.telegram_links = TelegramLinks(app.state.db, app.state.clock)
    services.telegram_bot = build_bot(app.state.settings)
    if services.telegram_bot is None:
        return
    bridge = TelegramBridge(
        services.telegram_bot, services.telegram_links, services.conversations,
        services.workspaces, services.study_coach,
    )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop = asyncio.Event()
        task = asyncio.create_task(telegram_poll(bridge, stop))
        try:
            yield
        finally:
            stop.set()
            task.cancel()

    app.router.lifespan_context = lifespan


def _serve_web(app: FastAPI, dist: Path) -> None:
    """Serve the built web app, with index.html for client-side routes like /library/..."""
    index = dist / "index.html"
    if not index.is_file():
        return
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            # The same bare 404 an unknown API route gets without the web build.
            raise HTTPException(status_code=404)
        candidate = (root / path).resolve()
        if path and candidate.is_relative_to(root) and candidate.is_file():
            return _web_file(candidate)
        return _web_file(index)


# The installable app's files: browsers need these types, and the page and service worker
# must be checked for a new build every time (hashed assets can be cached normally).
_WEB_TYPES = {".webmanifest": "application/manifest+json", ".js": "text/javascript"}
_ALWAYS_FRESH = {"index.html", "sw.js", "manifest.webmanifest"}


def _web_file(path: Path) -> FileResponse:
    headers = {"Cache-Control": "no-cache"} if path.name in _ALWAYS_FRESH else None
    return FileResponse(path, media_type=_WEB_TYPES.get(path.suffix), headers=headers)
