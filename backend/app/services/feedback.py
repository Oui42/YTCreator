"""Learning from the creator's decisions on ideas: what they keep, script or reject (and why)."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

from sqlmodel import Session, col, select

from app.db.models import Idea, utcnow

WINDOW_DAYS = 120
MIN_DECISIONS = 3  # per format, before its weight is adjusted
BIAS_RANGE = 0.5  # format multiplier goes from 1 - range to 1 + range

# reject_reason codes sent by the UI (older rows may hold free text)
REASON_DONE = "done"  # "already made that"
REASON_OFF = "off"  # "does not fit the channel"
REASON_BORING = "boring"
REASON_HARD = "hard"
TOPIC_REASONS = {REASON_DONE, REASON_OFF, REASON_BORING}

REASON_LABELS = {
    REASON_DONE: "już nagrane",
    REASON_OFF: "nie pasuje do kanału",
    REASON_BORING: "nieciekawy temat",
    REASON_HARD: "za trudny do zrobienia",
}


@dataclass
class Feedback:
    format_bias: dict[str, float] = field(default_factory=dict)
    effort_bias: dict[str, float] = field(default_factory=dict)
    rejected_topics: list[Idea] = field(default_factory=list)  # rejected for topic reasons
    decisions: int = 0


def format_multiplier(accepted: int, rejected: int) -> float:
    """Smoothed acceptance rate mapped to 0.5–1.5; neutral (1.0) until there are enough decisions."""
    n = accepted + rejected
    if n < MIN_DECISIONS:
        return 1.0
    rate = (accepted + 1) / (n + 2)  # Laplace smoothing
    confidence = min(1.0, math.sqrt(n / 10))
    return round(1 + BIAS_RANGE * confidence * (2 * rate - 1), 3)


def learn(session: Session, profile_id: int) -> Feedback:
    since = utcnow() - timedelta(days=WINDOW_DAYS)
    ideas = list(
        session.exec(
            select(Idea).where(
                Idea.profile_id == profile_id,
                col(Idea.created_at) >= since,
                col(Idea.status).in_(["saved", "scripted", "rejected"]),
            )
        )
    )
    accepted: Counter[str] = Counter()
    rejected: Counter[str] = Counter()
    hard: Counter[str] = Counter()
    efforts: Counter[str] = Counter()
    fb = Feedback(decisions=len(ideas))
    for idea in ideas:
        efforts[idea.effort] += 1
        if idea.status == "rejected":
            reason = idea.reject_reason or ""
            # a "too hard" rejection says nothing about the format or the topic
            if reason == REASON_HARD:
                hard[idea.effort] += 1
                continue
            rejected[idea.format] += 1
            if reason in TOPIC_REASONS:
                fb.rejected_topics.append(idea)
        else:
            accepted[idea.format] += 1
    for fmt in set(accepted) | set(rejected):
        fb.format_bias[fmt] = format_multiplier(accepted[fmt], rejected[fmt])
    for effort, n in hard.items():
        if n >= 2:
            fb.effort_bias[effort] = round(max(0.6, 1 - 0.1 * n), 2)
    fb.rejected_topics.sort(key=lambda i: i.created_at, reverse=True)
    return fb


def reason_label(reason: str | None) -> str:
    return REASON_LABELS.get(reason or "", reason or "bez podanego powodu")
