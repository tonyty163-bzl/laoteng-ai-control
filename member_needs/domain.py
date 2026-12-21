from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Confirmation(str, Enum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class EvidenceKind(str, Enum):
    EXPLICIT = "explicit"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class NeedStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    CLOSED = "closed"


@dataclass(frozen=True)
class Evidence:
    quote: str
    kind: EvidenceKind = EvidenceKind.EXPLICIT
    confidence: float = 1.0


@dataclass
class ProfileFact:
    key: str
    value: str
    evidence: Evidence
    confirmed: bool = False
    recorded_at: datetime = field(default_factory=utc_now)


@dataclass
class MemberProfile:
    member_id: str
    facts: list[ProfileFact] = field(default_factory=list)
    version: int = 1

    def add_confirmed_fact(self, fact: ProfileFact) -> None:
        if not fact.confirmed:
            raise ValueError("only member-confirmed facts can update the profile")
        self.facts.append(fact)
        self.version += 1


@dataclass
class NeedDraft:
    category: str
    summary: str
    desired_outcome: str | None
    constraints: list[str]
    evidence: list[Evidence]
    questions: list[str] = field(default_factory=list)
    confirmation: Confirmation = Confirmation.DRAFT


@dataclass
class CustomerNeed:
    need_id: str
    member_id: str
    category: str
    summary: str
    desired_outcome: str | None
    constraints: list[str]
    status: NeedStatus = NeedStatus.ACTIVE
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)

    @classmethod
    def confirm(cls, member_id: str, draft: NeedDraft) -> "CustomerNeed":
        if draft.confirmation is not Confirmation.CONFIRMED:
            raise ValueError("member confirmation is required")
        return cls(
            need_id=str(uuid4()), member_id=member_id,
            category=draft.category, summary=draft.summary,
            desired_outcome=draft.desired_outcome,
            constraints=list(draft.constraints),
        )


@dataclass
class NeedCycle:
    cycle_id: str
    need_id: str
    starts_on: date
    ends_on: date
    review_every_days: int
    next_review_on: date
    measures: list[str]
    progress_snapshots: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def create(
        cls, need_id: str, starts_on: date, ends_on: date,
        review_every_days: int, measures: list[str],
    ) -> "NeedCycle":
        if ends_on < starts_on:
            raise ValueError("cycle end must not precede start")
        if review_every_days < 1:
            raise ValueError("review interval must be positive")
        return cls(
            cycle_id=str(uuid4()), need_id=need_id,
            starts_on=starts_on, ends_on=ends_on,
            review_every_days=review_every_days,
            next_review_on=min(date.fromordinal(starts_on.toordinal() + review_every_days), ends_on),
            measures=list(measures),
        )

    def record_review(self, reviewed_on: date, observations: dict[str, Any]) -> None:
        if reviewed_on < self.starts_on or reviewed_on > self.ends_on:
            raise ValueError("review date must be inside the cycle")
        self.progress_snapshots.append({
            "reviewed_on": reviewed_on.isoformat(),
            "observations": dict(observations),
        })
        next_date = date.fromordinal(reviewed_on.toordinal() + self.review_every_days)
        self.next_review_on = min(next_date, self.ends_on)
