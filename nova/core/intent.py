"""Intent detection: choose the simplest agent that can do the job."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum


class Intent(StrEnum):
    CHAT = "chat"
    CODING = "coding"
    RESEARCH = "research"
    FILES = "files"
    AUTOMATION = "automation"
    WORKFLOW = "workflow"
    SYSTEM = "system"
    MEMORY = "memory"


@dataclass(slots=True)
class IntentResult:
    intent: Intent
    agent: str
    confidence: float
    matched: list[str]


# Order matters: the first intent with a match wins.
RULES: list[tuple[Intent, str, list[str]]] = [
    (
        Intent.WORKFLOW,
        "workflow",
        [
            r"\bworkflow\b", r"\bautomation rule\b", r"\bschedul(e|ed|ing)\b", r"\bevery (day|hour|morning|night)\b",
            r"\btrigger(ed)? when\b", r"\bwebhook\b",
        ],
    ),
    (
        Intent.AUTOMATION,
        "automation",
        [
            r"\bclick\b", r"\btype (into|text)\b", r"\bkeyboard\b", r"\bpress (the )?(key|shortcut)\b",
            r"\bopen (the )?app", r"\bswitch (to|window)\b", r"\bwindow\b", r"\bscreenshot\b",
            r"\bdesktop automation\b", r"\bcontrol (my|the) (computer|desktop)\b",
        ],
    ),
    (
        Intent.CODING,
        "coding",
        [
            r"\bcode\b", r"\bpython\b", r"\bjavascript\b", r"\btypescript\b", r"\brefactor\b",
            r"\bbug(s)?\b", r"\bdebug\b", r"\brepository\b", r"\brepo\b", r"\bcommit\b",
            r"\btests?\b", r"\bpytest\b", r"\bbuild (the|a) (app|project|site)\b",
            r"\bimplement\b", r"\bfunction\b", r"\bclass\b", r"\bapi\b", r"\bstack trace\b",
            r"\bcompile\b", r"\bfix (the|my|all)\b",
        ],
    ),
    (
        Intent.FILES,
        "files",
        [
            r"\borgani[sz]e\b", r"\bdownloads folder\b", r"\bduplicate\b", r"\brename\b",
            r"\bfiles?\b", r"\bfolders?\b", r"\bdirectory\b", r"\bclean ?up\b", r"\bmove\b",
        ],
    ),
    (
        Intent.RESEARCH,
        "research",
        [
            r"\bresearch\b", r"\bsearch (the )?(web|internet|online)\b", r"\bfind out\b",
            r"\blook up\b", r"\bsources?\b", r"\bcompare\b", r"\bwhat is the best\b",
            r"\bnews\b", r"\barticles?\b", r"\bmarket\b",
        ],
    ),
    (
        Intent.SYSTEM,
        "assistant",
        [
            r"\bcpu\b", r"\bmemory usage\b", r"\bram\b", r"\bdisk\b", r"\brunning slow\b",
            r"\bslow(ness)?\b", r"\bperformance\b", r"\bprocess(es)?\b", r"\bmonitor\b",
            r"\bresource(s)?\b", r"\bbattery\b",
        ],
    ),
    (
        Intent.MEMORY,
        "assistant",
        [
            r"\bremember\b", r"\bforget\b", r"\bmemory\b", r"\bmy preferences?\b", r"\bnote that\b",
        ],
    ),
]

COMPILED = [(intent, agent, re.compile("|".join(patterns), re.I)) for intent, agent, patterns in RULES]

CODE_STRONG = re.compile(r"\b(repository|refactor|pytest|stack trace|compile|unit tests?)\b", re.I)


def detect(text: str) -> IntentResult:
    cleaned = " ".join(text.split())
    if not cleaned:
        return IntentResult(Intent.CHAT, "assistant", 0.3, [])
    scores: list[tuple[Intent, str, list[str]]] = []
    for intent, agent, pattern in COMPILED:
        matches = sorted({m.group(0).lower() for m in pattern.finditer(cleaned)})
        if matches:
            scores.append((intent, agent, matches))
    if not scores:
        return IntentResult(Intent.CHAT, "assistant", 0.4, [])
    intent, agent, matches = scores[0]
    confidence = min(0.55 + 0.1 * len(matches), 0.95)
    # "fix ..." near code words is a coding job even if "file" also appears.
    if intent is not Intent.CODING and CODE_STRONG.search(cleaned):
        return IntentResult(Intent.CODING, "coding", 0.7, matches + ["code-context"])
    return IntentResult(intent, agent, confidence, matches)


def requires_planning(intent: Intent) -> bool:
    return intent in {
        Intent.CODING,
        Intent.RESEARCH,
        Intent.FILES,
        Intent.AUTOMATION,
        Intent.WORKFLOW,
    }
