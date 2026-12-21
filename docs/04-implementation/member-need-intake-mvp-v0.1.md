# MEM-001 会员口述需求采集与周期化管理 MVP

## Purpose
Convert member-authored speech or text about body, daily life, and training into traceable profile facts and independently managed recurring needs.

## Domain boundary
- MemberProfile stores member-confirmed, relatively durable context.
- IntakeRecord preserves the original utterance and its capture metadata.
- NeedDraft is an unconfirmed interpretation and cannot trigger service dispatch.
- CustomerNeed is created only after explicit member confirmation.
- NeedCycle tracks a time-bounded goal, measures, review cadence, and append-only progress snapshots.

## Intake contract
Each extracted field must carry source evidence and distinguish explicit statements, inference, and unknowns. The current deterministic extractor is a contract/test scaffold, not a language model and not suitable for production semantic interpretation.

## Confirmation and safety
- Never turn inference into a profile fact without member confirmation.
- Do not infer diagnoses or prescribe treatment/training intensity.
- Capture only information needed for the stated purpose.
- Consent for service, education/case use, and brand/publicity remains separate.
- Withdrawal must stop processing for the withdrawn purpose.
- Synthetic fixtures only; no production member data or database migration in this MVP.

## First vertical slice
Raw text -> categorized drafts with source evidence -> member confirmation -> CustomerNeed -> NeedCycle -> append-only review snapshots.

## Deferred
Voice transcription provider, real LLM extraction, authenticated member UI, persistence/API integration, reminder delivery, consent ledger integration, and production deployment.
