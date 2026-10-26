"""The skills a job description asks for, found without a model (scope review item 21).

A fixed list of backend-interview skills, each with the words that name it in a posting and
the interview kind that practises it. A skill under a "nice to have" heading, or on a line
saying it is preferred, is optional; everything else is required. With a live model the
`job_skills` policy reads the posting instead (jobprep/jobs.py), and this list is the
fallback and the demo-mode answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Skill:
    key: str
    label: str
    kind: str  # an interview kind (interview/sessions.py TITLES), or "other"
    pattern: str  # how a posting names it
    keywords: tuple[str, ...]  # word starts in the owner's own records, for evidence


SKILLS = [
    Skill("dsa", "Data structures and algorithms", "dsa",
          r"data structures?|algorithms?|problem[- ]solving|\bdsa\b|leetcode|competitive"
          r" programming",
          ("algorithm", "array", "linked list", "binary search", "graph", "dynamic programming")),
    Skill("java", "Core Java", "java_spring", r"\bjava\b(?!\s*script)|\bjvm\b|\bj2ee\b",
          ("java", "jvm", "hashmap", "collections", "garbage collect")),
    Skill("concurrency", "Java concurrency", "java_spring",
          r"multi-?thread|concurren|parallel processing",
          ("thread", "concurren", "lock", "executor", "synchroniz")),
    Skill("spring", "Spring Boot", "java_spring", r"spring\s*boot|\bspring\b",
          ("spring", "bean", "dependency injection", "autowir")),
    Skill("jpa", "JPA and Hibernate", "java_spring", r"\bjpa\b|hibernate|\borm\b",
          ("jpa", "hibernate", "entity", "lazy load")),
    Skill("rest", "REST API design", "java_spring", r"\brest(ful)?\b|api design|\bapis?\b",
          ("rest", "http", "endpoint", "status code", "idempoten")),
    Skill("microservices", "Microservices", "hld", r"micro-?services?|service-oriented",
          ("microservice", "service discovery", "circuit breaker", "saga")),
    Skill("sql", "SQL and relational databases", "java_spring",
          r"\bsql\b|postgres|mysql|oracle|rdbms|relational databases?",
          ("sql", "index", "join", "transaction", "normaliz")),
    Skill("nosql", "NoSQL databases", "hld", r"no-?sql|mongo|cassandra|dynamo ?db|couchbase",
          ("nosql", "mongo", "cassandra", "dynamo")),
    Skill("messaging", "Kafka and messaging", "hld",
          r"kafka|rabbit ?mq|message (queue|broker)s?|event[- ]driven|\bsqs\b|pub/?sub",
          ("kafka", "queue", "consumer", "partition", "broker")),
    Skill("caching", "Caching and Redis", "hld", r"redis|memcache|cach(e|ing)",
          ("cache", "redis", "eviction")),
    Skill("system_design", "System design", "hld",
          r"system design|distributed systems?|scalab|high[- ]availability|large[- ]scale|"
          r"low[- ]latency|high[- ]throughput",
          ("system design", "scal", "load balanc", "shard", "replica", "consisten")),
    Skill("lld", "Object-oriented and low-level design", "lld",
          r"low[- ]level design|object[- ]oriented|\boop\b|\booad\b|design patterns?|\bsolid\b",
          ("design pattern", "solid", "interface", "class diagram", "polymorph")),
    Skill("containers", "Docker and Kubernetes", "other", r"docker|kubernetes|\bk8s\b|container",
          ("docker", "kubernetes", "container")),
    Skill("cloud", "Cloud (AWS, GCP or Azure)", "other",
          r"\baws\b|azure|\bgcp\b|google cloud|cloud",
          ("aws", "azure", "gcp", "cloud")),
    Skill("testing", "Testing (JUnit, Mockito)", "java_spring",
          r"junit|mockito|unit test|integration test|\btdd\b|test[- ]driven",
          ("junit", "mockito", "unit test", "integration test")),
    Skill("cicd", "CI/CD and Git", "other", r"ci/?cd|jenkins|github actions|gitlab|\bgit\b",
          ("ci/cd", "pipeline", "jenkins", "github actions")),
    Skill("observability", "Monitoring and observability", "other",
          r"monitoring|observability|prometheus|grafana|logging|\belk\b|tracing",
          ("monitor", "metric", "logging", "tracing", "alert")),
    Skill("security", "Security (auth, OAuth, JWT)", "java_spring",
          r"oauth|\bjwt\b|authenticat|authoriz|spring security|security",
          ("oauth", "jwt", "authenticat", "authoriz")),
    Skill("frontend", "Frontend (React, TypeScript)", "other",
          r"react|angular|typescript|javascript|frontend|front-end",
          ("react", "typescript", "javascript", "component")),
    Skill("python", "Python", "other", r"\bpython\b|django|flask|fastapi",
          ("python", "django", "flask")),
    Skill("communication", "Communication and ownership", "hr",
          r"communicat|stakeholder|ownership|collaborat|mentor|leadership|team player",
          ("stakeholder", "conflict", "ownership", "star method")),
]  # fmt: skip
BY_KEY = {skill.key: skill for skill in SKILLS}
_PATTERNS = {skill.key: re.compile(skill.pattern, re.IGNORECASE) for skill in SKILLS}

# A heading or line that makes what follows optional, and one that makes it required again.
OPTIONAL = re.compile(
    r"nice[- ]to[- ]have|good[- ]to[- ]have|preferred|bonus|\ba plus\b|is a plus|desirable",
    re.IGNORECASE,
)
REQUIRED = re.compile(
    r"requirements?|must[- ]have|required|qualifications|responsibilit|what you.ll do|"
    r"you (will|should) have|skills",
    re.IGNORECASE,
)
MAX_SKILLS = 12


def find(description: str) -> list[dict]:
    """Skills named in a posting, required ones first, each with where it was named."""
    found: dict[str, dict] = {}
    optional_section = False
    for raw in description.splitlines():
        line = raw.strip()
        if not line:
            continue
        heading = len(line) < 60 and (line.endswith(":") or not re.search(r"[.,;]", line))
        if heading and OPTIONAL.search(line):
            optional_section = True
        elif heading and REQUIRED.search(line):
            optional_section = False
        optional = optional_section or bool(OPTIONAL.search(line))
        for skill in SKILLS:
            if not _PATTERNS[skill.key].search(line):
                continue
            current = found.get(skill.key)
            if current is None:
                found[skill.key] = {
                    "key": skill.key,
                    "label": skill.label,
                    "kind": skill.kind,
                    "must": not optional,
                    "keywords": list(skill.keywords),
                    "quote": line[:200],
                }
            elif current["must"] is False and not optional:
                current.update(must=True, quote=line[:200])
    skills = sorted(found.values(), key=lambda s: (not s["must"], _order(s["key"])))
    return skills[:MAX_SKILLS]


def _order(key: str) -> int:
    return next(i for i, skill in enumerate(SKILLS) if skill.key == key)
