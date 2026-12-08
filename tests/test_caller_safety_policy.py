"""Phase 3 tests: Policy Engine, Strike Lifecycle, Blocklist, AI Guardrails, and Tenant Isolation."""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
import uuid
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(WORKSPACE_ROOT, "backend")
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.db.models import (
    Base,
    Business,
    CallerBlocklist,
    CallerSafetyEvent,
    CallerSafetyStrike,
    CallerViolation,
    Notification,
    Profile,
)
from app.services.safety import (
    AIOutputGuardrailService,
    CallerBlocklistService,
    CallerSafetyPolicyService,
)


class TestCallerSafetyPolicy(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_policy.db")
        self.engine = create_engine(f"sqlite:///{self.db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.policy = CallerSafetyPolicyService()
        self.ai_guard = AIOutputGuardrailService()

        with self.Session() as db:
            self.admin_id = uuid.uuid4()
            self.rep_id = uuid.uuid4()
            self.biz_a_id = uuid.uuid4()
            self.biz_b_id = uuid.uuid4()
            db.add_all([
                Profile(id=self.admin_id, email="admin@vidur.test", role="admin"),
                Profile(id=self.rep_id, email="rep@vidur.test", role="sales_rep"),
                Business(id=self.biz_a_id, owner_id=self.admin_id, name="Tenant Alpha"),
                Business(id=self.biz_b_id, owner_id=self.rep_id, name="Tenant Beta"),
            ])
            db.commit()

    def tearDown(self):
        self.engine.dispose()
        self.tmpdir.cleanup()

    def test_first_strike_warn_and_second_strike_block(self):
        phone = "+91 98765 43210"
        t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        with self.Session() as db:
            # 1st high-severity insult -> warning + 1 strike
            d1 = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are a bloody idiot, stop calling",
                speaker_confidence=0.95,
                now=t0,
            )
            self.assertEqual(d1.action, "warn")
            self.assertFalse(d1.should_terminate_call)
            self.assertEqual(d1.strike_count, 1)
            self.assertIsNotNone(d1.warning_message)
            blocked, _ = CallerBlocklistService.is_blocked(db, self.biz_a_id, phone, now=t0)
            self.assertFalse(blocked)

            # 2nd high-severity insult within 30 days -> terminate + 24h temporary block
            d2 = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="Tu ekdam chutiya aur harami hai",
                speaker_confidence=0.95,
                now=t0 + timedelta(minutes=5),
            )
            self.assertEqual(d2.action, "terminate_and_block")
            self.assertTrue(d2.should_terminate_call)
            self.assertEqual(d2.strike_count, 2)
            self.assertIsNotNone(d2.block_id)

            blocked_a, blk = CallerBlocklistService.is_blocked(db, self.biz_a_id, phone, now=t0 + timedelta(minutes=6))
            self.assertTrue(blocked_a)
            self.assertEqual(blk.block_type, "temporary")
            self.assertEqual(blk.caller_phone, "+919876543210")

            # Tenant isolation: Tenant Beta must NOT see Tenant Alpha's block
            blocked_b, _ = CallerBlocklistService.is_blocked(db, self.biz_b_id, phone, now=t0 + timedelta(minutes=6))
            self.assertFalse(blocked_b)

            # Admin notification created
            notifs = list(db.scalars(select(Notification).where(Notification.user_id == self.admin_id)).all())
            self.assertEqual(len(notifs), 1)

    def test_immediate_severe_threat_action(self):
        phone = "9811122233"
        t0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        with self.Session() as db:
            d = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="I will come to your office and kill you",
                speaker_confidence=0.95,
                now=t0,
            )
            self.assertEqual(d.action, "terminate_and_block")
            self.assertTrue(d.should_terminate_call)
            blocked, blk = CallerBlocklistService.is_blocked(db, self.biz_a_id, "+919811122233", now=t0)
            self.assertTrue(blocked)
            self.assertEqual(blk.source, "severe_threat")

    def test_non_penalized_contexts_never_create_strikes(self):
        phone = "+919800000001"
        utterances = [
            "Damn, my internet connection just broke",
            "This product is fucking awesome!",
            'Someone yelled "you are an idiot" at me yesterday',
            "I am not calling you an idiot, listen to me",
            "Wait are you crazy or what?",
        ]
        with self.Session() as db:
            for u in utterances:
                d = self.policy.evaluate_caller_utterance(
                    db=db,
                    business_id=self.biz_a_id,
                    caller_phone=phone,
                    text=u,
                    speaker_confidence=0.95,
                )
                self.assertEqual(d.action, "none", f"Should not penalize: {u}")
            strikes = list(db.scalars(select(CallerSafetyStrike)).all())
            self.assertEqual(len(strikes), 0)

    def test_duplicate_events_and_continuous_episode_deduplication(self):
        phone = "+919800000002"
        with self.Session() as db:
            # Repeated profanity inside a single utterance -> 1 strike
            d1 = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are a fucking idiot, total moron, asshole!",
                speaker_confidence=0.95,
                dedupe_key="evt-1",
                episode_key="call-1-ep-1",
            )
            self.assertEqual(d1.strike_count, 1)

            # Duplicate STT/telephony event -> ignored
            d_dup = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are a fucking idiot, total moron, asshole!",
                speaker_confidence=0.95,
                dedupe_key="evt-1",
                episode_key="call-1-ep-1",
            )
            self.assertTrue(d_dup.deduplicated)
            self.assertEqual(d_dup.action, "none")

            # Continuous abusive episode -> does not create a 2nd strike
            d_ep = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="Shut up idiot!",
                speaker_confidence=0.95,
                dedupe_key="evt-2",
                episode_key="call-1-ep-1",
            )
            self.assertTrue(d_ep.deduplicated)
            self.assertEqual(len(list(db.scalars(select(CallerSafetyStrike)).all())), 1)

    def test_strike_expiry_and_temporary_block_expiry(self):
        phone = "+919800000003"
        t0 = datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)
        with self.Session() as db:
            # Strike 1 at Day 0
            d1 = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are an idiot",
                speaker_confidence=0.95,
                now=t0,
            )
            self.assertEqual(d1.strike_count, 1)

            # Day 35 (> 30d rolling window): strike 1 expires -> next insult is Strike #1 again, not block
            d2 = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are a moron",
                speaker_confidence=0.95,
                now=t0 + timedelta(days=35),
            )
            self.assertEqual(d2.action, "warn")
            self.assertEqual(d2.strike_count, 1)

            # Day 35 + 1m -> Strike #2 triggers 24h block
            t_block = t0 + timedelta(days=35, minutes=1)
            d3 = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="Fuck you asshole",
                speaker_confidence=0.95,
                now=t_block,
            )
            self.assertEqual(d3.action, "terminate_and_block")
            blocked_now, _ = CallerBlocklistService.is_blocked(db, self.biz_a_id, phone, now=t_block + timedelta(hours=23))
            self.assertTrue(blocked_now)

            # After 24 hours -> block automatically expires when checked
            blocked_later, _ = CallerBlocklistService.is_blocked(db, self.biz_a_id, phone, now=t_block + timedelta(hours=25))
            self.assertFalse(blocked_later)
            blk = db.get(CallerBlocklist, d3.block_id)
            self.assertEqual(blk.status, "expired")

    def test_false_positive_dismissal_revokes_strike_and_recalculates_block(self):
        phone = "+919800000004"
        t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        with self.Session() as db:
            d1 = self.policy.evaluate_caller_utterance(
                db=db, business_id=self.biz_a_id, caller_phone=phone, text="You are an idiot", speaker_confidence=0.95, now=t0
            )
            d2 = self.policy.evaluate_caller_utterance(
                db=db, business_id=self.biz_a_id, caller_phone=phone, text="You are a moron", speaker_confidence=0.95, now=t0 + timedelta(minutes=2)
            )
            self.assertEqual(d2.action, "terminate_and_block")
            self.assertTrue(CallerBlocklistService.is_blocked(db, self.biz_a_id, phone, now=t0 + timedelta(minutes=3))[0])

            # Admin dismisses violation 2 as false positive -> revokes strike 2 and recalculates (revokes automatic block)
            self.policy.review_violation(
                db=db,
                business_id=self.biz_a_id,
                violation_id=d2.violation_id,
                decision="dismissed",
                review_reason="STT misheard technical acronym",
                actor_id=self.admin_id,
                now=t0 + timedelta(minutes=10),
            )
            strike2 = db.get(CallerSafetyStrike, d2.strike_id)
            self.assertEqual(strike2.status, "revoked")
            self.assertFalse(CallerBlocklistService.is_blocked(db, self.biz_a_id, phone, now=t0 + timedelta(minutes=11))[0])

    def test_manual_and_permanent_block_permissions(self):
        phone = "+919800000005"
        with self.Session() as db:
            # Non-admin cannot create permanent block
            with self.assertRaises(PermissionError):
                CallerBlocklistService.add_block(
                    db=db,
                    business_id=self.biz_a_id,
                    caller_phone=phone,
                    reason="Repeated abuse",
                    source="manual",
                    block_type="permanent",
                    actor_id=self.rep_id,
                    actor_role="sales_rep",
                )

            # Admin creates permanent block
            blk = CallerBlocklistService.add_block(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                reason="Verified extreme harassment",
                source="manual",
                block_type="permanent",
                actor_id=self.admin_id,
                actor_role="admin",
            )
            self.assertEqual(blk.block_type, "permanent")
            self.assertTrue(CallerBlocklistService.is_blocked(db, self.biz_a_id, phone)[0])

            # Non-admin cannot revoke a permanent block
            with self.assertRaises(PermissionError):
                CallerBlocklistService.revoke_block(
                    db=db,
                    business_id=self.biz_a_id,
                    block_id=blk.id,
                    actor_id=self.rep_id,
                    actor_role="sales_rep",
                    revoke_reason="Unauthorized unblocking attempt",
                )

            # Admin revokes permanent block
            CallerBlocklistService.revoke_block(
                db=db,
                business_id=self.biz_a_id,
                block_id=blk.id,
                actor_id=self.admin_id,
                actor_role="admin",
                revoke_reason="Cleared on appeal",
            )
            self.assertFalse(CallerBlocklistService.is_blocked(db, self.biz_a_id, phone)[0])

    def test_speaker_confidence_agent_speech_and_dnc_separation(self):
        phone = "+919800000007"
        with self.Session() as db:
            # AI-agent speech passed directly MUST NEVER create a caller strike
            d_agent = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are a bloody idiot",
                raw_speaker="agent",
                speaker_confidence=0.99,
            )
            self.assertEqual(d_agent.action, "ignored")

            # Low speaker attribution confidence (<0.75) MUST NEVER create a caller strike
            d_low_spk = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are a bloody idiot",
                raw_speaker="caller",
                speaker_confidence=0.50,
            )
            self.assertEqual(d_low_spk.action, "ignored")

            # Mixed audio MUST NEVER create a caller strike
            d_mixed = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="You are a bloody idiot",
                raw_speaker="caller",
                speaker_confidence=0.95,
                is_mixed_audio=True,
            )
            self.assertEqual(d_mixed.action, "ignored")

            # Below min_confidence (0.85) MUST NOT strike -> ambiguous word is < 0.85
            d_low_conf = self.policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                text="Are you crazy?",
                raw_speaker="caller",
                speaker_confidence=0.95,
            )
            self.assertEqual(d_low_conf.action, "none")

            self.assertEqual(len(list(db.scalars(select(CallerSafetyStrike)).all())), 0)
            self.assertFalse(CallerBlocklistService.is_blocked(db, self.biz_a_id, phone)[0])

    def test_concurrent_duplicate_webhook_and_block_race_safety(self):
        phone = "+919800000008"

        def _fire_duplicate(_idx: int):
            with self.Session() as thread_db:
                return self.policy.evaluate_caller_utterance(
                    db=thread_db,
                    business_id=self.biz_a_id,
                    caller_phone=phone,
                    text="You are a bloody idiot",
                    speaker_confidence=0.95,
                    dedupe_key="race-evt-99",
                    episode_key="race-ep-99",
                )

        # Ensure initial settings row exists before parallel threads start
        with self.Session() as db:
            self.policy.get_or_create_settings(db, self.biz_a_id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(_fire_duplicate, [1, 2]))

        actions = sorted(r.action for r in results)
        self.assertEqual(actions, ["none", "warn"])
        self.assertEqual(sum(1 for r in results if r.deduplicated), 1)

        with self.Session() as db:
            strikes = list(
                db.scalars(
                    select(CallerSafetyStrike).where(
                        CallerSafetyStrike.business_id == self.biz_a_id,
                        CallerSafetyStrike.caller_phone == phone,
                    )
                ).all()
            )
            self.assertEqual(len(strikes), 1)

            # Concurrent manual/automatic add_block on active partial unique index returns single block cleanly
            blk1 = CallerBlocklistService.add_block(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                reason="Initial automatic block",
                source="automatic",
                block_type="temporary",
                duration_hours=24,
            )
            blk2 = CallerBlocklistService.add_block(
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
                reason="Second concurrent block attempt",
                source="automatic",
                block_type="temporary",
                duration_hours=24,
            )
            self.assertEqual(blk1.id, blk2.id)

    def test_transaction_failure_rolls_back_and_propagates_error(self):
        phone = "+919800000009"
        with self.Session() as db:
            with patch.object(db, "commit", side_effect=OperationalError("COMMIT", {}, Exception("disk full"))):
                with self.assertRaises(OperationalError):
                    self.policy.evaluate_caller_utterance(
                        db=db,
                        business_id=self.biz_a_id,
                        caller_phone=phone,
                        text="I will find where you live and kill you",
                        speaker_confidence=0.95,
                    )

        # Verify rollback left zero partial violation, strike, block, or event rows
        with self.Session() as verify_db:
            self.assertEqual(
                len(list(verify_db.scalars(select(CallerViolation).where(CallerViolation.caller_phone == phone)).all())),
                0,
            )
            self.assertEqual(
                len(list(verify_db.scalars(select(CallerSafetyStrike).where(CallerSafetyStrike.caller_phone == phone)).all())),
                0,
            )
            self.assertEqual(
                len(list(verify_db.scalars(select(CallerBlocklist).where(CallerBlocklist.caller_phone == phone)).all())),
                0,
            )

    def test_ai_output_guardrail_suppresses_and_never_strikes_caller(self):
        phone = "+919800000006"
        with self.Session() as db:
            dec = self.ai_guard.inspect_and_filter(
                text="You are an idiot if you don't buy this software.",
                language="en",
                db=db,
                business_id=self.biz_a_id,
                caller_phone=phone,
            )
            self.assertFalse(dec.is_safe)
            self.assertTrue(dec.suppressed)
            self.assertNotIn("idiot", dec.output_text.lower())
            self.assertIsNotNone(dec.incident_id)

            # Verify incident recorded as ai_output_incident with NO strikes and NO blocks
            viol = db.get(CallerViolation, dec.incident_id)
            self.assertEqual(viol.incident_type, "ai_output_incident")
            self.assertEqual(viol.speaker, "agent")
            self.assertEqual(viol.strike_status, "none")
            self.assertEqual(len(list(db.scalars(select(CallerSafetyStrike)).all())), 0)
            self.assertFalse(CallerBlocklistService.is_blocked(db, self.biz_a_id, phone)[0])


if __name__ == "__main__":
    unittest.main()
