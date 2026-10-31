"""Small reviewed activities. Content review is distinct from JSON validation."""

from copy import deepcopy

BASE = {
    "version": 1,
    "source_refs": [],
    "task_family": "companion-starters-v1",
    "reviewed": True,
    "hints": [],
}

CATALOG = {
    "queue-order": {
        "task_family": "fifo-v1",
        "kind": "choose",
        "prompt": "Which queue processes the oldest arrival first?",
        "choices": [{"id": "fifo", "text": "FIFO"}, {"id": "lifo", "text": "LIFO"}],
        "solution": "fifo",
        "rubric": "FIFO serves the first arrival first.",
        "hints": ["Imagine joining the back of a line."],
    },
    "queue-arrivals": {
        "task_family": "fifo-v1",
        "kind": "choose",
        "prompt": "Mira joins a FIFO support queue, then Ravi, then Lee. Who is served first?",
        "choices": [
            {"id": "lee", "text": "Lee"},
            {"id": "mira", "text": "Mira"},
            {"id": "ravi", "text": "Ravi"},
        ],
        "solution": "mira",
        "rubric": "Mira arrived first, so FIFO serves Mira first.",
    },
    "handshake": {
        "kind": "order",
        "prompt": "Put the TCP three-way handshake in order.",
        "items": [
            {"id": "ack", "text": "Client sends ACK"},
            {"id": "syn", "text": "Client sends SYN"},
            {"id": "synack", "text": "Server sends SYN-ACK"},
        ],
        "solution": ["syn", "synack", "ack"],
        "rubric": "The client initiates; the server acknowledges; the client acknowledges.",
    },
    "request-count": {
        "kind": "predict",
        "prompt": "One worker completes 4 requests each second."
        " With no idle time, how many requests complete in 3 seconds?",
        "unit": "requests",
        "solution": 12,
        "rubric": "4 requests per second × 3 seconds = 12 requests.",
    },
    "correlation": {
        "kind": "spot_mistake",
        "prompt": "A report says umbrella sales and road accidents"
        " rise together, so umbrellas cause accidents. What is missing from that reasoning?",
        "solution": "Rain can influence both; correlation alone does not establish causation.",
        "rubric": "Identify a possible common cause and distinguish association from causation.",
    },
    "teach-photosynthesis": {
        "kind": "teach_back",
        "prompt": "Explain to a beginner what photosynthesis does,"
        " including where the energy comes from. Use your own words.",
        "solution": "Plants use light energy to make sugars from carbon dioxide and water.",
        "rubric": "Connect light energy, carbon dioxide/water and stored chemical energy.",
    },
    "feedback-options": {
        "kind": "compare",
        "prompt": "Compare 'You are careless' with 'This report omitted"
        " the dates; can you add them?' Which gives the person a clearer next action, and why?",
        "solution": "The second describes observable work and a specific change.",
        "rubric": "Compare observable behavior and an actionable request with a general label.",
    },
    "cache-explanation": {
        "kind": "explain",
        "prompt": "Why might caching make repeated reads faster?"
        " Describe one situation where a cached value needs care.",
        "solution": "A cache reuses a stored result; it can become stale after source changes.",
        "rubric": "Explain reuse and identify a stale-data or invalidation concern.",
    },
    "request-diagram": {
        "kind": "complete_diagram",
        "prompt": "Label the two missing parts of this web"
        " request: the browser sends a request to A, which reads persistent records from B.",
        "nodes": [
            {"id": "a", "text": "A: request handler"},
            {"id": "b", "text": "B: persistent records"},
        ],
        "edges": [{"from": "a", "to": "b"}],
        "solution": {"a": "application server", "b": "database"},
        "rubric": (
            "Identify the application/server and persistent storage; equivalent labels count."
        ),
    },
}

# Reviewed relevance is deliberately narrow. A global starter remains usable outside
# these topics, but cannot certify an arbitrary currently open lesson.
REVIEWED_TOPICS = {
    "queue-order": {"queues", "fifo queues", "stacks and queues"},
    "queue-arrivals": {"queues", "fifo queues", "stacks and queues"},
    "handshake": {"tcp three-way handshake", "tcp handshake"},
    "cache-explanation": {"caching", "cache invalidation"},
    "teach-photosynthesis": {"photosynthesis"},
}


def relevant(fixture_id, topic_title):
    return topic_title.strip().casefold() in REVIEWED_TOPICS.get(fixture_id, set())


def fixture(fixture_id):
    if fixture_id not in CATALOG:
        return None
    return {
        **deepcopy(BASE),
        "task_family": f"starter:{fixture_id}:v1",
        **deepcopy(CATALOG[fixture_id]),
        "variant_id": fixture_id,
    }


def catalog():
    return [
        {
            "id": key,
            "kind": value["kind"],
            "prompt": value["prompt"],
            "review": "Authored starter, version 1",
        }
        for key, value in CATALOG.items()
    ]
