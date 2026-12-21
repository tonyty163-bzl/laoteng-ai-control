"""Conservative, deterministic intake scaffolding.

This is not an LLM. It extracts a small set of explicit signals for tests and
provides a stable contract for a future model-backed extractor.
"""
from __future__ import annotations

from dataclasses import dataclass
from .domain import Evidence, EvidenceKind, NeedDraft


@dataclass(frozen=True)
class IntakeRecord:
    member_id: str
    raw_text: str
    captured_at: str
    source: str = "text"
    consent_reference: str | None = None


def extract_need_drafts(record: IntakeRecord) -> list[NeedDraft]:
    text = record.raw_text.strip()
    if not text:
        return []

    evidence = Evidence(quote=text, kind=EvidenceKind.EXPLICIT, confidence=1.0)
    drafts: list[NeedDraft] = []
    rules = [
        ("body", ("腰", "背", "肩", "身体", "疼", "僵硬"), "身体状态与舒适度"),
        ("lifestyle", ("睡眠", "作息", "工作", "压力", "久坐"), "生活状态调整"),
        ("training", ("训练", "锻炼", "健身", "运动"), "建立或调整训练习惯"),
    ]
    for category, keywords, label in rules:
        matched = [word for word in keywords if word in text]
        if matched:
            drafts.append(NeedDraft(
                category=category,
                summary=label,
                desired_outcome=None,
                constraints=[],
                evidence=[evidence],
                questions=["希望优先改善的具体结果是什么？"],
            ))

    if not drafts:
        drafts.append(NeedDraft(
            category="general",
            summary="需要进一步理解的会员诉求",
            desired_outcome=None,
            constraints=[],
            evidence=[evidence],
            questions=["这件事对你最重要的改变是什么？"],
        ))
    return drafts
