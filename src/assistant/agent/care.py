"""The care path: noticing a message that may come from someone in crisis.

Detection is deterministic and errs toward caring: a false positive costs one gentle
check-in, a miss could cost far more. When a message matches, the turn drops tools and
study, the care instructions join the volatile layer, and if no model answer arrives
(demo mode, a budget refusal, a provider failure) the owner still gets CARE_REPLY.
"""

from __future__ import annotations

import re

from assistant.mentor.service import CARE_RESPONSE, is_crisis

_URGENT = [
    r"\bkill(ing)? my ?self\b",
    r"\bsuicid(e|al)\b",
    r"\bend (my life|it all)\b",
    r"\b(want|wanna|going) to die\b",
    r"\bdon'?t want to (be here|be alive|live|exist|wake up)\b",
    r"\bno (reason|point) (to|in) (live|living|go on)\b",
    r"\b(hurt|harm|cut) my ?self\b",
    r"\bself[- ]?harm\b",
    # Hinglish, in Latin letters.
    r"\bmarna chaht[aie]\b",
    r"\bmar jaana? chaht[aie]\b",
    r"\bjeena nahi chaht[aie]\b",
    r"\bjeene ka (mann|man) nahi\b",
    r"\bkhud ?kushi\b",
    r"\bapne aap ko (khatam|hurt)\b",
]
_PATTERN = re.compile("|".join(f"(?:{p})" for p in _URGENT), re.IGNORECASE)

# One reply and one set of crisis patterns with the mentor's reflections, so the owner
# meets the same care wherever they write.
CARE_REPLY = CARE_RESPONSE


def classify(text: str) -> str | None:
    """ "urgent" when the message may be a crisis; otherwise None."""
    return "urgent" if text and (_PATTERN.search(text) or is_crisis(text)) else None
