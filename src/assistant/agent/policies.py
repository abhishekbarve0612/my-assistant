"""Policies: what the assistant is asked to do, at which tier, with which output shape.

A policy is the stable part of a model request. Its system blocks depend only on the
policy and the owner's delivery settings, so repeated calls reuse the provider's prompt
cache; everything per-call (About me, bookmark, retrieved material, the time) goes in the
slow and volatile layers that `request()` adds.

Conversation policies (tutor, coach, mentor) stream text. The others return JSON matching
`output_schema`; `parse_output` validates it, and `check_output` applies the deterministic
checks a schema cannot express (quotes that must appear in the owner's text, locations that
must be ones we gave). A model answer that fails either is rejected, never stored.

Context access: `context_role` is the role whose context the policy may see; personal (Me)
records reach only policies with `personal=True`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date

from assistant.agent import modes
from assistant.agent.contracts import Effort, ModelMessage, ModelRequest, SystemBlock, Tier
from assistant.agent.prompts import prompt, style
from assistant.agent.tools import check_schema, validate
from assistant.continuity.memory import MEMORY_KINDS
from assistant.core.contracts import DomainError
from assistant.drill.checks import GRADE_SCHEMA as DRILL_GRADE_SCHEMA
from assistant.drill.checks import SET_SCHEMA as DRILL_SET_SCHEMA
from assistant.drill.checks import grade_problems as drill_grade_problems
from assistant.drill.checks import set_problems as drill_set_problems
from assistant.learning.activity_schema import ACTIVITY_SCHEMA
from assistant.learning.activity_schema import problems as activity_problems
from assistant.letters.reply import SCHEMA as LETTER_SCHEMA
from assistant.mentor.rehearsal_feedback import SCHEMA as REHEARSAL_SCHEMA
from assistant.mentor.rehearsal_feedback import problems as rehearsal_problems
from assistant.notebooks.assistance_schema import SCHEMA as NOTEBOOK_ASSIST_SCHEMA
from assistant.notes.spec import SCHEMAS as NOTE_SCHEMAS
from assistant.notes.spec import problems as note_problems
from assistant.notes.workspace_schema import BRIEF as NOTES_BRIEF
from assistant.notes.workspace_schema import problems as notes_brief_problems


@dataclass(frozen=True)
class Policy:
    name: str
    tier: Tier
    system_blocks: list[SystemBlock]
    output_schema: dict | None = None
    max_output_tokens: int = 1_200
    context_role: str = "tutor"
    personal: bool = False
    # Owner-facing text follows the owner's directness and language settings.
    styled: bool = True
    effort: Effort | None = None
    extra: dict = field(default_factory=dict)

    def request(
        self,
        messages: list[ModelMessage],
        *,
        slow: str = "",
        volatile: str = "",
        attribution: dict | None = None,
        **kwargs,
    ) -> ModelRequest:
        system = list(self.system_blocks)
        if slow:
            system.append(SystemBlock(slow, "slow", cache=True))
        if volatile:
            system.append(SystemBlock(volatile, "volatile"))
        return ModelRequest(
            system=system,
            messages=messages,
            max_output_tokens=kwargs.pop("max_output_tokens", self.max_output_tokens),
            tier=self.tier,
            role=self.context_role,
            effort=kwargs.pop("effort", self.effort),
            output_schema=self.output_schema,
            attribution={**(attribution or {}), "policy": self.name},
            **kwargs,
        )


def _object(properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties),
        "additionalProperties": False,
    }


def _text(limit: int, minimum: int = 1) -> dict:
    return {"type": "string", "minLength": minimum, "maxLength": limit}


_ACTION = _object(
    {
        "title": _text(200),
        "reason": _text(500),
        "minutes": {"type": "integer", "minimum": 1, "maximum": 240},
        "finish_condition": _text(300),
        "smaller_version": _text(300),
        "smaller_minutes": {"type": "integer", "minimum": 1, "maximum": 120},
        # The active goal it serves, from the IDs given, or "" for a personal to-do.
        "goal_id": _text(64, 0),
    }
)

_DATE = {"type": "string", "minLength": 0, "maxLength": 10}
_STUDY_REPORT = _object(
    {
        "outcome": {"type": "string", "enum": ["done", "partial", "not_done", "unclear", "none"]},
        "reason": {
            "type": "string",
            "enum": [
                "time", "too_much", "difficulty", "understanding", "motivation",
                "circumstance", "other", "none",
            ],
        },
        "reason_text": _text(200, 0),
    },
    required=["outcome"],
)
# Absent typed values are "" or 0, since the schema subset has no null or union types.
_STUDY_REQUEST = _object(
    {
        "kind": {
            "type": "string",
            "enum": [
                "pause", "resume", "goal", "deadline", "pace", "tone", "availability",
                "time_cap", "workload", "topics", "other",
            ],
        },
        "detail": _text(300, 0),
        "explicit": {"type": "boolean"},
        "goal": _text(550, 0),
        "title": _text(160, 0),
        "date": _DATE,
        "pace": {"type": "string", "enum": ["", "sustainable", "balanced", "intensive"]},
        "tone": {"type": "string", "enum": ["", "warm", "direct"]},
        "minutes": {"type": "integer", "minimum": 0, "maximum": 4200},
        "weekday": {
            "type": "string", "enum": ["", "mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        },
    },
    required=["kind", "explicit"],
)
_MEMORY_PASS = _object(
    {
        "memories": {
            "type": "array",
            "maxItems": 5,
            "items": _object(
                {
                    "op": {"type": "string", "enum": ["add", "update", "retire"]},
                    "target_id": _text(64, 0),
                    "kind": {"type": "string", "enum": sorted(MEMORY_KINDS)},
                    "text": _text(300),
                    "basis": {"type": "string", "enum": ["stated", "inferred"]},
                    "about_others": {"type": "boolean"},
                    "scope": {"type": "string", "enum": ["everywhere", "this_workspace"]},
                    "event_on": _DATE,
                    "valid_until": _DATE,
                }
            ),
        },
        "follow_ups": {
            "type": "array",
            "maxItems": 3,
            "items": _object({"text": _text(200), "due_on": _DATE}),
        },
        "follow_ups_done": {
            "type": "array",
            "maxItems": 5,
            "items": _object({"id": _text(64), "outcome": _text(300, 0)}),
        },
        "summary": _object({"title": _text(80), "text": _text(800)}),
    },
)

_MEMORY_WEEK = _object(
    {
        "merge": {
            "type": "array",
            "maxItems": 5,
            "items": _object(
                {
                    "keep_id": _text(64),
                    "drop_ids": {"type": "array", "minItems": 1, "maxItems": 4,
                                 "items": _text(64)},
                    "text": _text(300),
                }
            ),
        },
        "insights": {
            "type": "array",
            "maxItems": 3,
            "items": _object(
                {
                    "text": _text(300),
                    "evidence": {"type": "array", "minItems": 2, "maxItems": 5,
                                 "items": _text(64)},
                }
            ),
        },
    }
)  # fmt: skip

SCHEMAS: dict[str, dict] = {
    "activity": ACTIVITY_SCHEMA,
    "rehearsal_debrief": REHEARSAL_SCHEMA,
    # Notes made from sources (notes/spec.py): points, outline, sections, finish, or all in one.
    **NOTE_SCHEMAS,
    "notes_brief": NOTES_BRIEF,
    "daily_proposal": _object(
        {
            "primary": _ACTION,
            "stretch": {"type": "array", "items": _ACTION, "maxItems": 1},
            "note": _text(300, 0),
        }
    ),
    "feedback": _object(
        {
            "gap": _text(200),
            "feedback": _text(1_200),
            "quote": _text(1_000, 0),
            "rubric": _text(600),
        }
    ),
    "repair": _object(
        {
            "gap": _text(200),
            "prompt": _text(1_500),
            "answer_hint": _text(600),
            "minutes": {"type": "integer", "minimum": 5, "maximum": 15},
        }
    ),
    "recall": _object(
        {
            "items": {
                "type": "array",
                "minItems": 3,
                "maxItems": 5,
                "items": _object(
                    {
                        "question": _text(300),
                        "answer_hint": _text(400),
                        "location_id": _text(200),
                    }
                ),
            }
        }
    ),
    "thread_summary": _object({"summary": _text(3_000)}),
    # The drill (drill/): the question set once, then one marking per answer.
    "drill_set": DRILL_SET_SCHEMA,
    "drill_grade": DRILL_GRADE_SCHEMA,
    # The end-of-session memory pass (continuity/consolidation.py, memory research R2).
    "memory_pass": _MEMORY_PASS,
    "memory_pass_me": _MEMORY_PASS,
    # The weekly tidy-up (continuity/weekly.py, R10): merges, and at most three insights.
    "memory_week": _MEMORY_WEEK,
    "memory_week_me": _MEMORY_WEEK,
    # Week and month chapters from session summaries (continuity/episodes.py, R11).
    "episode_rollup": _object({"title": _text(80), "summary": _text(600)}),
    "episode_rollup_me": _object({"title": _text(80), "summary": _text(600)}),
    # One context sentence per chunk (retrieval/enrich.py, R16).
    "chunk_context": _object(
        {
            "contexts": {
                "type": "array",
                "maxItems": 40,
                "items": _object({"location_id": _text(200), "context": _text(300)}),
            }
        }
    ),
    # Section and document summaries (retrieval/enrich.py, R20).
    "section_summaries": _object(
        {
            "document": _text(700),
            "sections": {
                "type": "array",
                "maxItems": 60,
                "items": _object({"location_id": _text(200), "summary": _text(400)}),
            },
        }
    ),
    "mail_extract": _object(
        {
            "items": {
                "type": "array",
                "maxItems": 3,
                "items": _object(
                    {
                        "kind": {
                            "type": "string",
                            "enum": ["bill", "renewal", "interview", "deadline"],
                        },
                        "title": _text(200),
                        "due_date": _text(10, 10),
                        "amount": _text(60, 0),
                        "quote": _text(400),
                    }
                ),
            }
        }
    ),
    # A few warm sentences over a day's or a week's record (the record stays the source).
    "day_note": _object({"note": _text(600)}),
    "week_note": _object({"note": _text(900)}),
    "bookmark": _object(
        {
            "resolved": {"type": "array", "items": _text(300), "maxItems": 5},
            "difficulty": _text(300, 0),
            "next_step": _text(500),
        }
    ),
    "study_guide": _object(
        {
            "title": _text(200),
            "html": _text(200_000),
            "citations": {
                "type": "array",
                "maxItems": 50,
                "items": _object({"source_id": _text(64), "location_id": _text(200)}),
            },
        }
    ),
    # A learning map from his sources, a goal or a missed question (maps/builder.py): topics
    # in teaching order, nested under a parent as deep as the subject needs.
    "map_outline": _object(
        {
            "title": _text(200),
            "summary": _text(600),
            "nodes": {
                "type": "array",
                "minItems": 3,
                "maxItems": 60,
                "items": _object(
                    {
                        "key": _text(60),
                        "title": _text(120),
                        "why": _text(300),
                        "parent": _text(60, 0),
                        "needs": {"type": "array", "maxItems": 6, "items": _text(60)},
                        "related": {"type": "array", "maxItems": 4, "items": _text(60)},
                        "match": {"type": "array", "maxItems": 8, "items": _text(60)},
                        "locations": {
                            "type": "array",
                            "maxItems": 4,
                            "items": _object({"source_id": _text(64), "location_id": _text(200)}),
                        },
                    }
                ),
            },
        }
    ),
    # The next level under one topic of a map (maps/breakdown.py).
    "map_expand": _object(
        {
            "children": {
                "type": "array",
                "minItems": 2,
                "maxItems": 12,
                "items": _object(
                    {
                        "key": _text(60),
                        "title": _text(120),
                        "why": _text(300),
                        "needs": {"type": "array", "maxItems": 6, "items": _text(60)},
                        "related": {"type": "array", "maxItems": 4, "items": _text(60)},
                        "match": {"type": "array", "maxItems": 8, "items": _text(60)},
                    }
                ),
            },
        }
    ),
    # A study guide written in sections (research/service.py): the outline first, then each
    # section from the material that matches it.
    "guide_outline": _object(
        {
            "title": _text(200),
            "sections": {
                "type": "array",
                "minItems": 2,
                "maxItems": 8,
                "items": _object({"heading": _text(120), "covers": _text(400)}),
            },
        }
    ),
    "guide_section": _object(
        {
            "html": _text(60_000),
            "citations": {
                "type": "array",
                "maxItems": 30,
                "items": _object({"source_id": _text(64), "location_id": _text(200)}),
            },
        }
    ),
    "note_review": _object(
        {
            "marks": {
                "type": "array",
                "maxItems": 40,
                "items": _object(
                    {
                        "kind": {
                            "type": "string",
                            "enum": ["mistake", "missed", "clarity", "good"],
                        },
                        "quote": _text(1_000),
                        "message": _text(600),
                        "suggestion": _text(1_000, 0),
                        "source_id": _text(64, 0),
                        "location_id": _text(200, 0),
                    }
                ),
            },
            # The polished note, in the note's own format (Markdown or HTML).
            "polished_html": _text(200_000),
            "rubric": _text(600),
        }
    ),
    "onboarding": _object(
        {
            "reply": _text(1_500),
            "proposals": {
                "type": "array",
                "maxItems": 5,
                "items": _object(
                    {
                        "field": {
                            "type": "string",
                            "enum": [
                                "work_hours",
                                "work_location",
                                "routine",
                                "weekly_availability",
                                "goals",
                                "directness",
                                "language",
                                "motivators",
                                "avoid_topics",
                            ],
                        },
                        # JSON text of the proposed value, as the owner said it.
                        "value": _text(2_000),
                        "reason": _text(300),
                    }
                ),
            },
        }
    ),
    "question_extract": _object(
        {
            "questions": {
                "type": "array",
                "maxItems": 150,
                "items": _object({"text": _text(600), "location_id": _text(200)}),
            }
        }
    ),
    "interview_feedback": _object(
        {
            "questions": {
                "type": "array",
                "maxItems": 6,
                "items": _object(
                    {
                        "question_id": _text(64),
                        "summary": _text(800),
                        "gap": _text(400, 0),
                        "recall_question": _text(500, 0),
                        "recall_answer_hint": _text(500, 0),
                        "scores": {
                            "type": "array",
                            "maxItems": 8,
                            "items": _object(
                                {
                                    "dimension": _text(40),
                                    "score": {"type": "integer", "minimum": 1, "maximum": 4},
                                    "quote": _text(500),
                                    "quote_from": {
                                        "type": "string",
                                        "enum": ["answer", "question"],
                                    },
                                    "note": _text(300),
                                }
                            ),
                        },
                    }
                ),
            }
        }
    ),
    "misconceptions": _object(
        {
            "patterns": {
                "type": "array",
                "maxItems": 3,
                "items": _object(
                    {
                        "statement": _text(300),
                        "topic": _text(100, 0),
                        "evidence": {
                            "type": "array",
                            "minItems": 2,
                            "maxItems": 8,
                            "items": _object({"id": _text(16), "quote": _text(300)}),
                        },
                    }
                ),
            }
        }
    ),
    "exercise": _object(
        {
            "format": {
                "type": "string",
                "enum": ["explain", "apply", "spot_mistake", "compare"],
            },
            "prompt": _text(3_000),
            "hint": _text(500),
            "expected_answer": _text(2_000),
            "rubric": {"type": "array", "minItems": 1, "maxItems": 5, "items": _text(300)},
            "source_id": _text(64, 0),
            "location_id": _text(200, 0),
        }
    ),
    "exercise_grade": _object(
        {
            "result": {"type": "string", "enum": ["correct", "partly", "wrong"]},
            "summary": _text(800),
            "marks": {
                "type": "array",
                "minItems": 1,
                "maxItems": 10,
                "items": _object(
                    {
                        "kind": {
                            "type": "string",
                            "enum": ["mistake", "missed", "clarity", "good"],
                        },
                        "quote": _text(500),
                        "message": _text(400),
                    }
                ),
            },
        }
    ),
    "answer_rewrite": _object(
        {
            "improved_answer": _text(20_000),
            "notes": {
                "type": "array",
                "minItems": 1,
                "maxItems": 8,
                "items": _object({"quote": _text(300), "change": _text(300)}),
            },
        }
    ),
    "workshop_plan": _object(
        {
            "steps": {
                "type": "array",
                "minItems": 2,
                "maxItems": 8,
                "items": _object(
                    {
                        "title": _text(120),
                        "task": _text(2_000),
                        "checks": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 6,
                            "items": _text(300),
                        },
                        "hints": {
                            "type": "array",
                            "minItems": 3,
                            "maxItems": 3,
                            "items": _text(800),
                        },
                        "reference": _text(4_000),
                        # Optional: files to create, for a step done in his editor.
                        "files": {
                            "type": "array",
                            "maxItems": 8,
                            "items": _object({"path": _text(200), "purpose": _text(200)}),
                        },
                    },
                    required=["title", "task", "checks", "hints", "reference"],
                ),
            }
        }
    ),
    # A project task the assistant writes for a practice module (practice/drafts.py).
    "practice_draft": _object(
        {
            "title": _text(120),
            "kind": {"type": "string", "enum": ["build", "refactor", "extend"]},
            "brief": _text(600),
            "minutes": {"type": "integer", "minimum": 10, "maximum": 120},
            "teaches": {"type": "array", "minItems": 1, "maxItems": 6, "items": _text(80)},
            # False when he is to build a different design than the original's.
            "original_is_answer": {"type": "boolean"},
            "edits": {
                "type": "array",
                "maxItems": 12,
                "items": _object(
                    {
                        "op": {"type": "string", "enum": ["blank", "remove", "cut", "replace"]},
                        "path": _text(200),
                        "step": {"type": "integer", "minimum": 1, "maximum": 8},
                        "method": _text(80),
                        "class": _text(80),
                        "todo": _text(600),
                        "text": _text(4_000),
                        "content": _text(12_000),
                    },
                    required=["op", "path", "step"],
                ),
            },
            "steps": {
                "type": "array",
                "minItems": 1,
                "maxItems": 8,
                "items": _object(
                    {
                        "title": _text(120),
                        "task": _text(1_500),
                        "files": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 8,
                            "items": _text(200),
                        },
                        "hints": {
                            "type": "array",
                            "minItems": 3,
                            "maxItems": 3,
                            "items": _text(800),
                        },
                        "checks": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 6,
                            "items": _text(300),
                        },
                    }
                ),
            },
            "ask": {"type": "array", "maxItems": 3, "items": _text(300)},
        }
    ),
    "ide_nudge": _object(
        {
            "question": _text(400),
            "rung": {"type": "string", "enum": ["nudge", "pointer"]},
        }
    ),
    "workshop_review": _object(
        {
            "summary": _text(800),
            "checks": {
                "type": "array",
                "minItems": 1,
                "maxItems": 6,
                "items": _object(
                    {
                        "index": {"type": "integer", "minimum": 0, "maximum": 5},
                        "result": {"type": "string", "enum": ["met", "partly", "not_met"]},
                        "quote": _text(500, 0),
                        "message": _text(400),
                    }
                ),
            },
        }
    ),
    "suggestion": _object(
        {
            "text": _text(300),
            "minutes": {"type": "integer", "minimum": 1, "maximum": 120},
            "smaller_version": _text(300),
            "adapted_for": {"type": "string", "enum": ["none", "pain", "tired", "unwell"]},
        }
    ),
    # DSA practice (dsa/): the private answer key for one problem, and a session's recap.
    "dsa_brief": _object(
        {
            "restatement": _text(500),
            "key_points": {
                "type": "array",
                "minItems": 1,
                "maxItems": 8,
                "items": _object({"id": _text(4), "text": _text(300)}),
            },
            "constraints": {
                "type": "array",
                "maxItems": 8,
                "items": _object({"quote": _text(300), "meaning": _text(300)}),
            },
            "edge_cases": {
                "type": "array",
                "minItems": 1,
                "maxItems": 8,
                "items": _object({"input": _text(300), "why": _text(300)}),
            },
            "brute_force": _object({"idea": _text(600), "time": _text(40), "space": _text(40)}),
            "approaches": {
                "type": "array",
                "minItems": 1,
                "maxItems": 3,
                "items": _object(
                    {
                        "name": _text(80),
                        "idea": _text(900),
                        "time": _text(40),
                        "space": _text(40),
                        "insight": _text(400),
                    }
                ),
            },
            "complexity_reasoning": _text(900),
            "pattern": _text(80),
            "pitfalls": {"type": "array", "maxItems": 6, "items": _text(300)},
        }
    ),
    "dsa_code_review": _object(
        {
            "verdict": {"type": "string", "enum": ["looks_correct", "issues_found", "uncertain"]},
            "summary": _text(500),
            "clue": {
                "type": "string",
                "enum": [
                    "boundary",
                    "duplicates",
                    "order",
                    "sign",
                    "arithmetic",
                    "state_update",
                    "general",
                ],
            },
            "time": _text(80),
            "space": _text(80),
            "issues": {
                "type": "array",
                "maxItems": 4,
                "items": _object(
                    {
                        "line": {"type": "integer", "minimum": 0},
                        "kind": {"type": "string", "enum": ["logic", "syntax", "complexity"]},
                        "detail": _text(400),
                    }
                ),
            },
            "cases": {
                "type": "array",
                "maxItems": 9,
                "items": _object(
                    {
                        "example": {"type": "integer", "minimum": 0, "maximum": 6},
                        "input": _text(320),
                        "expected": _text(200),
                        "predicted": _text(200),
                        "outcome": {"type": "string", "enum": ["match", "mismatch", "uncertain"]},
                        "why": _text(400),
                    }
                ),
            },
        }
    ),
    "dsa_code_guess": _object(
        {
            "feedback": _text(500),
            "verdict": {
                "type": "string",
                "enum": ["counterexample", "appears_to_pass", "invalid_input", "uncertain"],
            },
        }
    ),
    "dsa_starter": _object(
        {
            "method": _text(72),
            "returns": _text(100),
            "parameters": {
                "type": "array",
                "maxItems": 12,
                "items": _object({"name": _text(72), "type": _text(100)}),
            },
        }
    ),
    "dsa_recap": _object(
        {
            "summary": _text(900),
            "marks": _object(
                {
                    aspect: _object(
                        {
                            "verdict": {
                                "type": "string",
                                "enum": ["good", "shaky", "wrong", "not_reached"],
                            },
                            "note": _text(400),
                            "quote": _text(500, 0),
                        }
                    )
                    for aspect in ("solution", "reasoning", "explanation")
                }
            ),
            "found_alone": {"type": "array", "maxItems": 6, "items": _text(200)},
            "needed_help": {"type": "array", "maxItems": 6, "items": _text(200)},
            "next_time": _text(300, 0),
            "recall": {
                "type": "array",
                "maxItems": 3,
                "items": _object({"question": _text(300), "answer_hint": _text(400)}),
            },
        }
    ),
    # The daily debrief (debrief/): the model rewords checked findings, it doesn't make them.
    "debrief": _object(
        {
            "went_well": {
                "type": "array",
                "maxItems": 2,
                "items": _object({"id": _text(8), "text": _text(400)}),
            },
            "noticed": {
                "type": "array",
                "maxItems": 3,
                "items": _object({"id": _text(200), "text": _text(400)}),
            },
            "better": _object({"id": _text(200, 0), "text": _text(300, 0)}),
            "note": _text(300, 0),
            "tasks": {
                "type": "array",
                "maxItems": 3,
                "items": _object({"id": _text(300), "title": _text(200), "reason": _text(300)}),
            },
        }
    ),
    # The skills a job posting asks for (jobprep/): each quoted from the posting.
    "job_skills": _object(
        {
            "role": _text(200),
            "skills": {
                "type": "array",
                "minItems": 1,
                "maxItems": 12,
                "items": _object(
                    {
                        "name": _text(80),
                        "kind": {
                            "type": "string",
                            "enum": [
                                "dsa",
                                "java_spring",
                                "lld",
                                "hld",
                                "hr",
                                "screening",
                                "other",
                            ],
                        },  # fmt: skip
                        "must": {"type": "boolean"},
                        "keywords": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 6,
                            "items": _text(40),
                        },
                        "quote": _text(200),
                    }
                ),
            },
        }
    ),
    "study_milestone_extract": _object(
        {
            "items": {
                "type": "array",
                "minItems": 1,
                "maxItems": 12,
                "items": _object(
                    {
                        "title": _text(200),
                        "finish_condition": _text(500),
                        "smaller_version": _text(300, 0),
                        "why_now": _text(300),
                        "minutes": {"type": "integer", "minimum": 1, "maximum": 4200},
                        "target_date": _DATE,
                        "quote": _text(500),
                    }
                ),
            }
        }
    ),
    "study_coach_chat": _object(
        {
            "decision": {
                "type": "string",
                "enum": [
                    "discuss", "direction", "subscription", "new", "save", "send_note", "start",
                ],
            },
            "actions": {
                "type": "array",
                "maxItems": 2,
                "items": {"type": "string", "enum": ["send_note", "add_subscription"]},
            },
            "subscription": _object(
                {
                    "name": _text(120),
                    "provider": _text(120),
                    "subject": _text(160),
                    "url": _text(4000, 0),
                    "expires_on": _DATE,
                    "notes": _text(1000, 0),
                },
                required=[],
            ),
            "directions": {
                "type": "array",
                "maxItems": 1,
                "items": _object(
                    {
                        "title": _text(160),
                        "goal": _text(550),
                        "pace": {
                            "type": "string", "enum": ["sustainable", "balanced", "intensive"],
                        },
                        "target_date": _DATE,
                        "weekly_minutes": {"type": "integer", "minimum": 0, "maximum": 4200},
                        "study_preferences": _text(500, 0),
                        "topics": {"type": "array", "maxItems": 30, "items": _text(120)},
                    },
                    required=["title", "goal", "pace", "target_date", "weekly_minutes"],
                ),
            },
            "report": _object({
                **_STUDY_REPORT["properties"], "assignment_id": _text(64, 0),
            }, required=["outcome"]),
            "changes": {"type": "array", "maxItems": 6, "items": _STUDY_REQUEST},
            "reply": _text(4000),
        },
        required=["decision", "reply"],
    ),
    "study_reply_read": _object(
        {
            **_STUDY_REPORT["properties"],
            "requests": {"type": "array", "maxItems": 6, "items": _STUDY_REQUEST},
            "wants_conversation": {"type": "boolean"},
            "summary": _text(200, 0),
        },
        required=["outcome"],
    ),
    "study_request_read": _object(
        {
            "kind": {"type": "string", "enum": ["assignment", "note"]},
            "request": _text(550),
            "standing_guidance": {"type": "array", "maxItems": 15, "items": _text(300)},
            "recent_progress": _text(700),
            "completed_problem_ids": {"type": "array", "maxItems": 16, "items": _text(160)},
            "supersedes_id": _text(64),
            "supersedes_ref": _text(24),
            "time_limit": {"type": "integer", "minimum": 1, "maximum": 240},
            "time_limit_ref": _text(24),
            "note_request_ref": _text(24),
        },
        required=["kind", "request"],
    ),
    "study_note_review": _object(
        {
            "checks": _object({
                name: {"type": "boolean"} for name in (
                    "states_the_work", "fits_progress", "follows_preferences",
                    "keeps_responsibility", "grounded", "ends_with_follow_up",
                )
            }),
            "wanted_assignment": {"type": "boolean"},
            "revision": {"type": "string"},
        }
    ),
    "study_evening_grounding": _object({"unsupported_progress": {"type": "boolean"}}),
    "study_message_filter": _object(
        {"study_ids": {"type": "array", "maxItems": 200, "items": _text(64)}}
    ),
    "study_teacher": _object(
        {
            "move": {
                "type": "string",
                "enum": [
                    "new", "continue", "carry_over", "reframe", "step_back", "check_in", "skip",
                ],
            },
            "assignment": _object(
                {
                    "title": _text(200, 0),
                    "what": _text(800, 0),
                    "finish_condition": _text(400, 0),
                    "minutes": {"type": "integer", "minimum": 0, "maximum": 240},
                    "topic": _text(120, 0),
                    "carry_over_id": _text(64, 0),
                    "resource_ids": {"type": "array", "maxItems": 3, "items": _text(180)},
                    "problem_ids": {"type": "array", "maxItems": 6, "items": _text(160)},
                    "set_aside_ids": {"type": "array", "maxItems": 5, "items": _text(64)},
                },
                required=[],
            ),
            "outline": _object(
                {
                    "add": {"type": "array", "maxItems": 15, "items": _text(120)},
                    "drop": {"type": "array", "maxItems": 15, "items": _text(120)},
                    "mark": {
                        "type": "array",
                        "maxItems": 30,
                        "items": _object({
                            "topic": _text(120),
                            "status": {
                                "type": "string",
                                "enum": ["planned", "working", "covered", "set_aside"],
                            },
                        }),
                    },
                },
                required=[],
            ),
            "notebook": _text(800, 0),
            "letter": _object({"subject": _text(150), "body": _text(6000)}),
        },
        required=["move"],
    ),
}
for _schema in SCHEMAS.values():
    check_schema(_schema)

# name: (behavior prompt, tier, max output tokens, context role, personal records allowed)
_SPECS: dict[str, tuple[str, Tier, int, str, bool]] = {
    "study": ("study", "conversation", 1_500, "study", False),
    "tutor": ("tutor", "conversation", 1_500, "tutor", False),
    "coach": ("coach", "conversation", 1_500, "coach", False),
    "mentor": ("mentor", "conversation", 1_500, "mentor", True),
    "interviewer": ("interviewer", "conversation", 800, "interviewer", False),
    "thinking_partner": ("thinking_partner", "conversation", 1_500, "thinking_partner", False),
    "dsa_tutor": ("dsa_tutor", "conversation", 1_200, "dsa_tutor", False),
    "dsa_brief": ("dsa_brief", "conversation", 3_000, "dsa_tutor", False),
    "dsa_recap": ("dsa_recap", "conversation", 2_000, "dsa_tutor", False),
    "dsa_code_review": ("dsa_code_review", "grading", 3_000, "dsa_tutor", False),
    "dsa_code_guess": ("dsa_code_guess", "grading", 900, "dsa_tutor", False),
    "dsa_starter": ("dsa_starter", "grading", 700, "dsa_tutor", False),
    "daily_proposal": ("daily_proposal", "conversation", 800, "coach", False),
    "feedback": ("feedback", "conversation", 800, "tutor", False),
    "repair": ("repair", "conversation", 800, "tutor", False),
    "recall": ("recall", "light", 800, "tutor", False),
    "bookmark": ("bookmark", "light", 500, "tutor", False),
    "day_note": ("day_note", "light", 400, "mentor", True),
    "week_note": ("week_note", "light", 600, "mentor", True),
    "study_guide": ("study_guide", "conversation", 4_000, "tutor", False),
    "guide_outline": ("guide_outline", "conversation", 1_500, "tutor", False),
    # A learning map's topics and prerequisites from his sources (maps/builder.py).
    "map_outline": ("map_outline", "conversation", 8_000, "tutor", False),
    # The next level under one topic, when he asks to break it down (maps/breakdown.py).
    "map_expand": ("map_expand", "conversation", 2_500, "tutor", False),
    "guide_section": ("guide_section", "conversation", 4_000, "tutor", False),
    "note_review": ("note_review", "conversation", 2_500, "tutor", False),
    "onboarding": ("onboarding", "conversation", 800, "mentor", True),
    "suggestion": ("suggestion", "background", 300, "mentor", True),
    "question_extract": ("question_extract", "background", 4_000, "tutor", False),
    "interview_feedback": ("interview_feedback", "conversation", 3_000, "interviewer", False),
    "misconceptions": ("misconceptions", "light", 1_200, "tutor", False),
    "exercise": ("exercise", "background", 1_500, "tutor", False),
    "exercise_grade": ("exercise_grade", "conversation", 1_000, "tutor", False),
    "activity": ("activity", "background", 3_000, "tutor", False),
    "activity_grade": ("activity_grade", "conversation", 1_000, "tutor", False),
    "rehearsal_debrief": ("rehearsal_debrief", "conversation", 1_600, "mentor", True),
    "answer_rewrite": ("answer_rewrite", "conversation", 2_500, "tutor", False),
    "workshop_plan": ("workshop_plan", "background", 5_000, "tutor", False),
    "workshop_review": ("workshop_review", "conversation", 2_000, "tutor", False),
    # A question for him when he seems stuck in his editor; never code (ide/nudges.py).
    "ide_nudge": ("ide_nudge", "light", 300, "tutor", False),
    # Writes one project task from the codebase map and the module's files (practice/).
    "practice_draft": ("practice_draft", "conversation", 6_000, "tutor", False),
    # Sees only the thread's own messages, never other records.
    "thread_summary": ("thread_summary", "background", 800, "tutor", False),
    # Memory research round: the session memory pass (Me sessions see personal records),
    # the weekly tidy-up, chapters, and the import-time context sentences and summaries.
    "memory_pass": ("memory_pass", "light", 1_200, "tutor", False),
    "memory_pass_me": ("memory_pass", "light", 1_200, "mentor", True),
    "memory_week": ("memory_week", "light", 1_000, "coach", False),
    "memory_week_me": ("memory_week", "light", 1_000, "mentor", True),
    "episode_rollup": ("episode_rollup", "light", 500, "coach", False),
    "episode_rollup_me": ("episode_rollup", "light", 500, "mentor", True),
    "chunk_context": ("chunk_context", "light", 3_000, "tutor", False),
    "section_summaries": ("section_summaries", "light", 4_000, "tutor", False),
    # The owner's mail is personal; only extracted fields are kept (V4 task J).
    "mail_extract": ("mail_extract", "light", 800, "mentor", True),
    # Learning records only: personal (Me) records never reach the debrief.
    "debrief": ("debrief", "light", 1_200, "coach", False),
    # Reads one pasted job posting; sees no records (jobprep/jobs.py).
    "job_skills": ("job_skills", "light", 1_500, "coach", False),
    # Study-source curation and the encrypted study-only conversation.
    "study_milestone_extract": ("study_milestone_extract", "light", 2_500, "tutor", False),
    "study_coach_chat": ("study_coach_chat", "conversation", 2_000, "coach", False),
    "study_reply_read": ("study_reply_read", "light", 800, "coach", False),
    "study_request_read": ("study_request_read", "light", 1_900, "coach", False),
    "study_note_review": ("study_note_review", "light", 450, "coach", False),
    "study_evening_grounding": ("study_evening_grounding", "light", 250, "coach", False),
    "study_message_filter": ("study_message_filter", "light", 600, "coach", False),
    "study_teacher": ("study_teacher", "conversation", 3_000, "coach", False),
    # Notes from sources (notes/engine.py): points are read on the light tier and cached;
    # the writing calls are the conversation tier's.
    "note_points": ("note_points", "light", 3_000, "tutor", False),
    "notes_outline": ("notes_outline", "conversation", 3_000, "tutor", False),
    "notes_section": ("notes_section", "conversation", 5_000, "tutor", False),
    "notes_finish": ("notes_finish", "conversation", 2_500, "tutor", False),
    "notes_compose": ("notes_compose", "conversation", 12_000, "tutor", False),
    "notes_brief": ("notes_brief", "light", 3_000, "tutor", False),
    # The drill's question set (once) and its marking of each answer (drill/service.py).
    "drill_set": ("drill_set", "conversation", 3_000, "tutor", False),
    "drill_grade": ("drill_grade", "grading", 700, "tutor", False),
    # A reply to one of his letters (letters/): the conversation tier unless
    # ASSISTANT_POLICY_MODELS names a model for "letter". Personal records, never study.
    "letter": ("letter", "conversation", 6_000, "mentor", True),
}
# Reviews and grading think harder; everything else, chat included, stays at low (V4 H4).
_EFFORT: dict[str, Effort] = {
    "note_review": "medium",
    "workshop_review": "medium",
    "practice_draft": "medium",
    "interview_feedback": "medium",
    "exercise_grade": "medium",
    "dsa_brief": "medium",
    "dsa_code_guess": "medium",
    "dsa_recap": "medium",
    "letter": "medium",
}
_SPECS["notebook_assist"] = ("notebook_assist", "conversation", 6000, "tutor", False)
SCHEMAS["notebook_assist"] = NOTEBOOK_ASSIST_SCHEMA
POLICY_NAMES = tuple(_SPECS)
SCHEMAS["activity_grade"] = SCHEMAS["exercise_grade"]
SCHEMAS["letter"] = LETTER_SCHEMA
CONVERSATION_POLICIES = {
    "study", "tutor", "coach", "mentor", "interviewer", "thinking_partner", "dsa_tutor",
    "study_coach_chat", "study_teacher",
}  # fmt: skip
# The interviewer keeps a neutral tone, like a real interview.
VOICED_POLICIES = CONVERSATION_POLICIES - {"interviewer"}


def policy(name: str, settings: dict | None = None, mode: str | None = None) -> Policy:
    """The policy, with the owner's delivery settings in its stable layer. A study role in a
    mode (agent/modes.py) gets only that mode's capabilities and its mode page."""
    if name not in _SPECS:
        raise DomainError("invalid", f"Unknown policy: {name}.")
    behavior, tier, max_tokens, role, personal = _SPECS[name]
    conversation = name in CONVERSATION_POLICIES
    parts = [prompt("base")]
    if conversation and name not in {"study_coach_chat", "study_teacher"}:
        parts.append(prompt("code_narration"))
    if conversation and name not in {"interviewer", "study_coach_chat", "study_teacher"}:
        # One assistant across roles: who it is and how it talks (agent quality review).
        parts.append(prompt("companion"))
    chosen = modes.mode_of(name, mode)
    text = "\n\n".join([*parts, modes.behavior_text(prompt(behavior), chosen)])
    if not conversation:
        text += "\n\nOnly the JSON object, no other text."
    blocks = [SystemBlock(text, "stable", cache=False)]
    # One cache point closes the stable layer, after the owner's style line.
    voiced = name in VOICED_POLICIES
    line = style(settings or {}, voiced=voiced, conversation=conversation)
    blocks.append(SystemBlock(line, "stable", cache=True))
    return Policy(
        name=name,
        tier=tier,
        system_blocks=blocks,
        output_schema=SCHEMAS.get(name),
        max_output_tokens=max_tokens,
        context_role=role,
        personal=personal,
        effort=_EFFORT.get(name),
    )


def for_role(role: str, settings: dict | None = None, mode: str | None = None) -> Policy:
    return policy(role if role in CONVERSATION_POLICIES else "study", settings, mode)


# Room for a chat reply by the owner's detail setting. The prompt asks for the length the
# question needs; this only keeps a long answer from being cut off.
DETAIL_TOKENS = {"brief": 1_500, "balanced": 3_000, "deep": 6_000}


def reply_tokens(policy_: Policy, settings: dict | None) -> int:
    """Output room for a chat turn: the detail setting's, except for a structured or
    interview policy, which keeps its own."""
    if policy_.output_schema is not None or policy_.name == "interviewer":
        return policy_.max_output_tokens
    detail = (settings or {}).get("detail", "balanced")
    return max(policy_.max_output_tokens, DETAIL_TOKENS.get(detail, DETAIL_TOKENS["balanced"]))


def care_block() -> SystemBlock:
    """Added to the volatile layer when a message looks like a crisis (see agent/care.py)."""
    return SystemBlock(prompt("care"), "volatile")


class OutputRejected(DomainError):
    def __init__(self, policy_name: str, problems: list[str]) -> None:
        super().__init__(
            "output_rejected",
            f"The {policy_name} result did not match its contract.",
            retryable=True,
            details={"problems": problems[:10]},
        )


def parse_output(policy_: Policy, text: str) -> dict:
    """Parse and schema-check a structured result. Raises OutputRejected."""
    if policy_.output_schema is None:
        raise ValueError(f"{policy_.name} has no structured output")
    if policy_.name.startswith("study_"):
        # Some providers wrap JSON in one Markdown fence in prompt-only mode.
        lines = text.strip().splitlines()
        if len(lines) >= 3 and lines[0] in {"```json", "```"} and lines[-1] == "```":
            text = "\n".join(lines[1:-1])
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise OutputRejected(policy_.name, ["not valid JSON"]) from None
    if policy_.name == "study_note_review" and isinstance(data, dict):
        # A provider in JSON-object mode can omit the empty approval feedback.
        data.setdefault("revision", "")
    problems = validate(data, policy_.output_schema)
    if problems:
        raise OutputRejected(policy_.name, problems)
    return data


def check_output(policy_: Policy, data: dict, inputs: dict) -> dict:
    """Checks a schema cannot express, against what the policy was given. Raises
    OutputRejected; returns `data` (unchanged) when it holds.

    inputs keys by policy: question_extract {sections: {location_id: squashed text}};
    interview_feedback {dimensions, questions: {id: {answer, question}}} (squashed text);
    misconceptions {evidence: {label: squashed text}}; exercise {format, citable};
    exercise_grade {answer} (squashed); answer_rewrite {answer} (squashed);
    workshop_plan {}; workshop_review {submission (squashed), checks (count)}; ide_nudge {};
    practice_draft {scope, files, methods: {path: [Class.method]}} (see practice/drafts.py);
    feedback {answer}; recall {location_ids}; note_review {note_text,
    location_ids?}; study_guide and guide_section {citable: [(source_id, location_id)]};
    daily_proposal {available_minutes, goal_ids}; suggestion {minutes?, signal?};
    dsa_brief {text (squashed statement and constraints), memory}; dsa_recap {owner_text}
    (squashed); debrief {strengths, findings, better, tasks} (see debrief/writer.py);
    job_skills {posting} (squashed); study_milestone_extract {source_text};
    study_coach_chat {can_save_reviewed_subscription};
    study_teacher {resource_ids, problem_ids, assignment_ids, session_minutes, needs_assignment};
    map_outline {locations: [(source_id, location_id)]};
    map_expand {keys: existing map keys, above: keys the topic sits under} (maps/breakdown.py);
    memory_pass {targets: memory ids, follow_ups: follow-up ids} (continuity/consolidation.py).
    """
    problems: list[str] = []
    name = policy_.name
    if name in {"study_coach_chat", "study_reply_read"}:
        report = data if name == "study_reply_read" else data.get("report")
        if report is not None:
            report.setdefault("reason", "none")
            report.setdefault("reason_text", "")
        for change in data.get("requests", []) + data.get("changes", []):
            change.setdefault("detail", "")
    if name == "debrief":
        from assistant.debrief.writer import problems as debrief_problems

        problems += debrief_problems(data, inputs)
    elif name == "letter":
        from assistant.letters.reply import problems as letter_problems

        problems += letter_problems(data, inputs)
    elif name in ("memory_pass", "memory_pass_me"):
        from assistant.continuity.consolidation import problems as pass_problems

        problems += pass_problems(data, inputs)
    elif name == "mail_extract":
        body = inputs["body"]
        for i, item in enumerate(data["items"]):
            if " ".join(item["quote"].split()) not in body:
                problems.append(f"items[{i}] quotes a line that is not in the email")
            try:
                date.fromisoformat(item["due_date"])
            except ValueError:
                problems.append(f"items[{i}] due_date is not a YYYY-MM-DD date")
    elif name == "feedback":
        if data["quote"] and data["quote"] not in inputs["answer"]:
            problems.append("quote is not in the owner's answer")
    elif name == "job_skills":
        posting = inputs["posting"]
        for i, skill in enumerate(data["skills"]):
            if squash(skill["quote"]) not in posting:
                problems.append(f"skills[{i}] quotes words that are not in the posting")
    elif name == "study_milestone_extract":
        source_text = squash(inputs["source_text"])
        for i, item in enumerate(data["items"]):
            if squash(item["quote"]) not in source_text:
                problems.append(f"items[{i}] quotes words that are not in the captured page")
            if item["target_date"]:
                try:
                    if date.fromisoformat(item["target_date"]).isoformat() != item["target_date"]:
                        raise ValueError
                except ValueError:
                    problems.append(f"items[{i}] target_date is not a YYYY-MM-DD date")
    elif name == "study_coach_chat":
        data.setdefault("directions", [])
        data.setdefault("subscription", {})
        if not data["reply"].strip():
            problems.append("Write a reply that responds to the owner's latest message.")
        if (assignment_id := (data.get("report") or {}).get("assignment_id")) and (
            assignment_id not in inputs.get("assignment_ids", [])
        ):
            problems.append("Use an assignment ID from the supplied study records or omit it.")
        if data["decision"] == "direction" and not data["directions"]:
            problems.append("Put the proposed study direction in the directions array.")
        if data["decision"] == "save" and not inputs.get("can_save_reviewed_subscription"):
            problems.append(
                "Save requires a complete draft already shown to the owner. Prepare the "
                "subscription for review if the details are available."
            )
    elif name == "study_message_filter":
        unknown = set(data["study_ids"]) - set(inputs.get("ids", []))
        if unknown:
            problems.append(f"Use only the given message ids, not {sorted(unknown)[:3]}.")
    elif name == "study_request_read":
        if not data["request"].strip():
            problems.append("Summarize the actual request.")
        if data["kind"] == "note" and data.get("note_request_ref") not in inputs.get(
            "current_request_refs", [],
        ):
            problems.append(
                "A note without work requires a current owner request. Otherwise use assignment."
            )
    elif name == "study_teacher":
        from assistant.study_coach.teaching import teacher_problems

        problems += teacher_problems(data, inputs)
    elif name == "map_outline":
        from assistant.maps.seeds import check_graph

        allowed = {tuple(x) for x in inputs["locations"]}
        keys = {n["key"] for n in data["nodes"]}
        for i, node in enumerate(data["nodes"]):
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", node["key"]):
                problems.append(f"nodes[{i}].key is not lowercase words joined by hyphens")
            for loc in node["locations"]:
                if (loc["source_id"], loc["location_id"]) not in allowed:
                    problems.append(f"nodes[{i}] cites a section that was not given")
            for other in node["related"]:
                if other not in keys or other == node["key"]:
                    problems.append(f"nodes[{i}] is related to {other}, not another topic")
        problems += check_graph(
            [{"key": n["key"], "needs": n["needs"], "parent": n["parent"]} for n in data["nodes"]]
        )
    elif name == "map_expand":
        from assistant.maps.breakdown import expand_problems

        problems += expand_problems(data, inputs)
    elif name == "drill_set":
        problems += drill_set_problems(data, inputs)
    elif name == "drill_grade":
        problems += drill_grade_problems(data, inputs)
    elif name == "recall":
        allowed = set(inputs["location_ids"])
        for i, item in enumerate(data["items"]):
            if item["location_id"] not in allowed:
                problems.append(f"items[{i}] cites a location that was not given")
    elif name == "note_review":
        allowed = set(inputs.get("location_ids", []))
        for i, mark in enumerate(data["marks"]):
            if mark["quote"] not in inputs["note_text"]:
                problems.append(f"marks[{i}] quote is not in the note")
            if mark["location_id"] and mark["location_id"] not in allowed:
                problems.append(f"marks[{i}] cites a location that was not given")
            if mark["kind"] == "clarity" and not mark["suggestion"]:
                problems.append(f"marks[{i}] is a clarity mark without a suggestion")
    elif name == "question_extract":
        sections = inputs["sections"]
        for i, item in enumerate(data["questions"]):
            text = sections.get(item["location_id"])
            if text is None:
                problems.append(f"questions[{i}] cites a location that was not given")
            elif not item["text"].strip() or squash(item["text"]) not in text:
                problems.append(f"questions[{i}] is not in the file's words")
    elif name == "interview_feedback":
        problems += _interview_problems(data, inputs)
    elif name == "misconceptions":
        problems += _misconception_problems(data, inputs)
    elif name == "exercise":
        if data["format"] != inputs["format"]:
            problems.append(f"the exercise is not in the {inputs['format']} format asked for")
        if squash(data["expected_answer"]) in squash(data["prompt"]):
            problems.append("the prompt gives away the expected answer")
        if not all(point.strip() for point in data["rubric"]):
            problems.append("a rubric point is empty")
        if data["location_id"] and (data["source_id"], data["location_id"]) not in {
            tuple(c) for c in inputs.get("citable", [])
        }:
            problems.append("the exercise cites a location that was not given")
    elif name == "workshop_plan":
        problems += _workshop_plan_problems(data)
    elif name == "workshop_review":
        problems += _workshop_review_problems(data, inputs)
    elif name == "practice_draft":
        from assistant.practice.drafts import draft_problems

        problems += draft_problems(data, inputs)
    elif name == "ide_nudge":
        problems += _ide_nudge_problems(data)
    elif name == "answer_rewrite":
        if squash(data["improved_answer"]) == inputs["answer"]:
            problems.append("the improved answer is the same as the original")
        for i, note in enumerate(data["notes"]):
            quote = squash(note["quote"])
            if not quote or quote not in inputs["answer"]:
                problems.append(f"notes[{i}] quote is not in the original answer")
    elif name == "rehearsal_debrief":
        problems += rehearsal_problems(data, inputs)
    elif name == "activity":
        problems += activity_problems(data, inputs)
    elif name in {"exercise_grade", "activity_grade"}:
        for i, mark in enumerate(data["marks"]):
            quote = squash(mark["quote"])
            if not quote or quote not in inputs["answer"]:
                problems.append(f"marks[{i}] quote is not in the owner's answer")
    elif name == "notes_brief":
        problems += notes_brief_problems(data, inputs)
    elif name in NOTE_SCHEMAS:
        problems += note_problems(name, data, inputs)
    elif name in {"study_guide", "guide_section"}:
        allowed = {tuple(c) for c in inputs.get("citable", [])}
        for i, citation in enumerate(data["citations"]):
            if (citation["source_id"], citation["location_id"]) not in allowed:
                problems.append(f"citations[{i}] does not resolve")
    elif name == "daily_proposal":
        goals = set(inputs.get("goal_ids", []))
        actions = [data["primary"], *data["stretch"]]
        if data["primary"]["minutes"] > inputs["available_minutes"]:
            problems.append("the primary action does not fit the available minutes")
        for i, action in enumerate(actions):
            if action["goal_id"] and action["goal_id"] not in goals:
                problems.append(f"action {i} names a goal that was not given")
            if action["smaller_minutes"] >= action["minutes"]:
                problems.append(f"action {i}'s smaller version is not smaller")
    elif name == "suggestion":
        if "minutes" in inputs and data["minutes"] > inputs["minutes"]:
            problems.append("the suggestion does not fit the stated minutes")
        if inputs.get("signal") in {"pain", "tired", "unwell"} and data["adapted_for"] == "none":
            problems.append("the owner reported how they feel and the suggestion ignores it")
    elif name == "dsa_brief":
        problems += _brief_problems(data, inputs)
    elif name == "dsa_code_review":
        cases = data["cases"]
        outcomes = {case["outcome"] for case in cases}
        examples = sorted(case["example"] for case in cases if case["example"])
        if examples != list(range(1, inputs["example_count"] + 1)):
            problems.append("include each numbered problem example exactly once")
        if sum(case["example"] == 0 for case in cases) > 3:
            problems.append("include at most three additional edge cases")
        if data["verdict"] == "looks_correct" and (data["issues"] or outcomes != {"match"}):
            problems.append(
                "looks_correct requires a matching case and no issues or uncertain cases"
            )
        if data["verdict"] == "issues_found" and not data["issues"] and "mismatch" not in outcomes:
            problems.append("issues_found requires an issue or a concrete predicted mismatch")
    elif name == "dsa_recap":
        for aspect, mark in data["marks"].items():
            quote = squash(mark["quote"])
            if mark["verdict"] != "not_reached" and not quote:
                problems.append(f"marks.{aspect} gives a verdict without quoting the owner")
            if quote and quote not in inputs["owner_text"]:
                problems.append(f"marks.{aspect} quote is not in the owner's messages")
    if problems:
        raise OutputRejected(name, problems)
    return data


def _brief_problems(data: dict, inputs: dict) -> list[str]:
    """Key point ids are k1, k2, ... once each; every constraint quoted is in the problem
    (a problem from memory quotes none)."""
    problems: list[str] = []
    ids = [point["id"] for point in data["key_points"]]
    if ids != [f"k{i}" for i in range(1, len(ids) + 1)]:
        problems.append("key point ids are not k1, k2, ... in order")
    for i, item in enumerate(data["constraints"]):
        if inputs.get("memory"):
            problems.append("a problem from memory quotes constraints it cannot check")
            break
        quote = squash(item["quote"])
        if not quote or quote not in inputs["text"]:
            problems.append(f"constraints[{i}] quote is not in the problem")
    return problems


def _interview_problems(data: dict, inputs: dict) -> list[str]:
    """Every question given is scored once, on exactly the kind's dimensions, and every
    score quotes the owner's answer (or the question, for something left out)."""
    problems: list[str] = []
    given, dimensions = inputs["questions"], list(inputs["dimensions"])
    seen = [q["question_id"] for q in data["questions"]]
    if sorted(seen) != sorted(given):
        problems.append("the questions scored are not the questions given")
    for i, question in enumerate(data["questions"]):
        texts = given.get(question["question_id"])
        if texts is None:
            continue
        if sorted(s["dimension"] for s in question["scores"]) != sorted(dimensions):
            problems.append(f"questions[{i}] is not scored on exactly {', '.join(dimensions)}")
        for j, point in enumerate(question["scores"]):
            quote = squash(point["quote"])
            if not quote or quote not in texts[point["quote_from"]]:
                where = "the transcript" if point["quote_from"] == "answer" else "the question"
                problems.append(f"questions[{i}].scores[{j}] quote is not in {where}")
    return problems


def _misconception_problems(data: dict, inputs: dict) -> list[str]:
    """Each pattern rests on at least two different pieces of evidence we gave, each quoted
    from its own text, and no piece of evidence supports two patterns."""
    problems: list[str] = []
    texts, used = inputs["evidence"], set()
    for i, pattern in enumerate(data["patterns"]):
        ids = [e["id"] for e in pattern["evidence"]]
        if len(set(ids)) < 2:
            problems.append(f"patterns[{i}] does not rest on two different pieces of evidence")
        for j, item in enumerate(pattern["evidence"]):
            text = texts.get(item["id"])
            if text is None:
                problems.append(f"patterns[{i}].evidence[{j}] names evidence that was not given")
                continue
            quote = squash(item["quote"])
            if not quote or quote not in text:
                problems.append(f"patterns[{i}].evidence[{j}] quote is not in that evidence")
        if used & set(ids):
            problems.append(f"patterns[{i}] reuses evidence from another pattern")
        used |= set(ids)
    return problems


# A check that needs his code run, compiled or measured can't be confirmed by reading it.
_RUN_WORDS = re.compile(
    r"\b(run(ning)? (it|the|your|this)|execut\w*|compil\w*|benchmark\w*|tests? pass\w*"
    r"|pass\w* (the|all|its) tests|measur\w*|profil\w*|at runtime)\b",
    re.IGNORECASE,
)


def _workshop_plan_problems(data: dict) -> list[str]:
    problems: list[str] = []
    for i, step in enumerate(data["steps"]):
        for j, check in enumerate(step["checks"]):
            if not check.strip():
                problems.append(f"steps[{i}].checks[{j}] is empty")
            elif _RUN_WORDS.search(check):
                problems.append(f"steps[{i}].checks[{j}] needs the code run, not read")
        hints = [squash(h) for h in step["hints"]]
        if len(set(hints)) != len(hints) or not all(hints):
            problems.append(f"steps[{i}] hints are not three different hints")
        for j, item in enumerate(step.get("files", [])):
            if item["path"].startswith(("/", "~")) or ".." in item["path"].split("/"):
                problems.append(f"steps[{i}].files[{j}] is not a path inside the project")
        reference = squash(step["reference"])
        if len(reference) >= 40 and (reference in squash(step["task"]) or reference in hints[0]):
            problems.append(f"steps[{i}] gives the reference away before he asks")
    return problems


def _workshop_review_problems(data: dict, inputs: dict) -> list[str]:
    problems: list[str] = []
    indexes = sorted(c["index"] for c in data["checks"])
    if indexes != list(range(inputs["checks"])):
        problems.append("the review does not cover each check exactly once")
    quoted = 0
    for i, check in enumerate(data["checks"]):
        quote = squash(check["quote"])
        if quote and quote not in inputs["submission"]:
            problems.append(f"checks[{i}] quote is not in the submission")
        elif quote:
            quoted += 1
        elif check["result"] != "not_met":
            problems.append(f"checks[{i}] is {check['result']} without a quote")
    if not quoted:
        problems.append("the review quotes nothing from the submission")
    return problems


# Code in a nudge: a fenced block, or an inline span long enough to be a line of solution.
_CODE = re.compile(r"```|`[^`]{30,}`|[;{}]\s*$", re.MULTILINE)


def _ide_nudge_problems(data: dict) -> list[str]:
    question = data["question"]
    problems = []
    if _CODE.search(question):
        problems.append("the nudge contains code; ask a question instead")
    if len([line for line in question.splitlines() if line.strip()]) > 3:
        problems.append("the nudge is longer than a short question")
    if "?" not in question:
        problems.append("the nudge does not ask him anything")
    return problems


def squash(text: str) -> str:
    """Lowercase letters and digits only, for checking that extracted words are the file's."""
    return "".join(ch for ch in text.lower() if ch.isalnum())
