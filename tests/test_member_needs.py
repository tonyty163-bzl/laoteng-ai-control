import unittest
from datetime import date

from member_needs.domain import (
    Confirmation, CustomerNeed, Evidence, MemberProfile, NeedCycle,
    NeedDraft, ProfileFact,
)
from member_needs.intake import IntakeRecord, extract_need_drafts


class MemberNeedTests(unittest.TestCase):
    def test_intake_extracts_multiple_categories_with_source_evidence(self):
        record = IntakeRecord(
            member_id="synthetic-001",
            raw_text="最近久坐腰背僵硬，睡眠不好，想重新开始训练。",
            captured_at="2026-12-21T00:00:00Z",
        )
        drafts = extract_need_drafts(record)
        self.assertEqual({d.category for d in drafts}, {"body", "lifestyle", "training"})
        self.assertTrue(all(d.evidence[0].quote == record.raw_text for d in drafts))
        self.assertTrue(all(d.confirmation is Confirmation.DRAFT for d in drafts))

    def test_unconfirmed_draft_cannot_become_customer_need(self):
        draft = NeedDraft("training", "训练习惯", None, [], [Evidence("想训练")])
        with self.assertRaises(ValueError):
            CustomerNeed.confirm("synthetic-001", draft)

    def test_member_confirmation_creates_need(self):
        draft = NeedDraft("training", "训练习惯", "每周规律运动", ["每周最多两次"], [Evidence("每周最多两次训练")], confirmation=Confirmation.CONFIRMED)
        need = CustomerNeed.confirm("synthetic-001", draft)
        self.assertEqual(need.member_id, "synthetic-001")
        self.assertEqual(need.status.value, "active")

    def test_profile_only_accepts_confirmed_facts(self):
        profile = MemberProfile("synthetic-001")
        fact = ProfileFact("training_frequency", "每周两次", Evidence("我每周只能训练两次"), confirmed=False)
        with self.assertRaises(ValueError):
            profile.add_confirmed_fact(fact)
        fact.confirmed = True
        profile.add_confirmed_fact(fact)
        self.assertEqual(profile.version, 2)

    def test_cycle_records_immutable_history_and_advances_review(self):
        cycle = NeedCycle.create(
            "need-1", date(2026, 12, 1), date(2027, 1, 31), 14,
            ["会员自评", "训练执行次数"],
        )
        cycle.record_review(date(2026, 12, 15), {"member_rating": 3})
        cycle.record_review(date(2026, 12, 29), {"member_rating": 4})
        self.assertEqual(len(cycle.progress_snapshots), 2)
        self.assertEqual(cycle.next_review_on, date(2027, 1, 12))


if __name__ == "__main__":
    unittest.main()
