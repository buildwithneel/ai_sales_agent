"""Phase 4 tests: Telephony, PipelineOrchestrator, Outbound, Campaign, Retry, and Recall Safety Integration."""

import os
import sys
import uuid
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(WORKSPACE_ROOT, "backend")
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import api_server
from app.core.security import AuthenticatedUser, get_current_user
from app.db.database import get_db
from app.db.models import (
    Base,
    Business,
    CalendlyTracking,
    Call,
    CallerBlocklist,
    CallerSafetyStrike,
    CallerViolation,
    Campaign,
    CampaignLead,
    Lead,
    Profile,
)
from app.schemas.call import CallCreate, CallStatus
from app.services.calendly_service import CalendlyService
from app.services.call_service import CallService
from app.services.campaign_service import CampaignService
from app.services.safety import CallerBlockedError, CallerBlocklistService
from app.services.telephony_service import TelephonyService
from pipeline.orchestrator import PipelineOrchestrator


class TestCallerSafetyTelephonyIntegration(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_telephony_safety.db")
        self.engine = create_engine(f"sqlite:///{self.db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        with self.Session() as db:
            self.owner_id = uuid.uuid4()
            self.biz_id = uuid.uuid4()
            self.blocked_lead_id = uuid.uuid4()
            self.clean_lead_id = uuid.uuid4()

            db.add_all([
                Profile(id=self.owner_id, email="owner@telephony.test", role="admin"),
                Business(id=self.biz_id, owner_id=self.owner_id, name="Telephony Safety Org"),
                Lead(
                    id=self.blocked_lead_id,
                    business_id=self.biz_id,
                    company_name="Blocked Co",
                    contact_name="Rude Caller",
                    contact_phone="+919811111111",
                    status="new",
                ),
                Lead(
                    id=self.clean_lead_id,
                    business_id=self.biz_id,
                    company_name="Clean Co",
                    contact_name="Nice Prospect",
                    contact_phone="+919822222222",
                    status="new",
                ),
            ])
            db.commit()

            CallerBlocklistService.add_block(
                db=db,
                business_id=self.biz_id,
                caller_phone="+919811111111",
                reason="Repeated personal insults",
                source="automatic",
                block_type="temporary",
                duration_hours=24,
            )

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        def override_user():
            return AuthenticatedUser(id=self.owner_id, email="owner@telephony.test", role="admin")

        api_server.app.dependency_overrides[get_db] = override_get_db
        api_server.app.dependency_overrides[get_current_user] = override_user
        self.client = TestClient(api_server.app)

    def tearDown(self):
        api_server.app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmpdir.cleanup()

    def test_manual_outbound_dial_blocks_blocked_caller(self):
        res = self.client.post(
            "/api/telephony/dial",
            json={
                "lead_id": str(self.blocked_lead_id),
                "to_phone": "+919811111111",
                "language": "en",
                "custom_pitch": "Hello, following up from Vidur AI.",
            },
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("blocked", res.json()["detail"].lower())

        # Clean caller succeeds
        with patch("app.services.telephony_service.synthesize_speech_to_wav", return_value=("aud-1", b"RIFF0000WAVE")):
            res_ok = self.client.post(
                "/api/telephony/dial",
                json={
                    "lead_id": str(self.clean_lead_id),
                    "to_phone": "+919822222222",
                    "language": "en",
                    "custom_pitch": "Hello, following up from Vidur AI.",
                },
            )
        self.assertEqual(res_ok.status_code, 201)

    def test_campaign_dial_skips_blocked_and_dials_eligible(self):
        with self.Session() as db:
            camp = Campaign(
                owner_id=self.owner_id,
                business_id=self.biz_id,
                name="Safety Filter Campaign",
                objective="BOOK_MEETINGS",
                status="READY",
            )
            db.add(camp)
            db.flush()
            db.add_all([
                CampaignLead(campaign_id=camp.id, lead_id=self.blocked_lead_id, status="QUEUED"),
                CampaignLead(campaign_id=camp.id, lead_id=self.clean_lead_id, status="QUEUED"),
            ])
            db.commit()

            with patch("app.services.telephony_service.synthesize_speech_to_wav", return_value=("aud-2", b"RIFF0000WAVE")):
                result = CampaignService.dial_campaign_leads(
                    db=db,
                    campaign_id=camp.id,
                    owner_id=self.owner_id,
                )

            self.assertEqual(result["dialed_count"], 1)
            self.assertEqual(result["skipped_count"], 1)
            self.assertEqual(result["failed_count"], 0)
            self.assertEqual(result["dialed"][0]["lead_id"], str(self.clean_lead_id))
            self.assertEqual(result["skipped"][0]["lead_id"], str(self.blocked_lead_id))
            self.assertEqual(result["skipped"][0]["status"], "skipped_blocked")

            # Verify DB CampaignLead state persisted as SKIPPED_BLOCKED and zero failed Call rows created
            cl_blocked = db.scalars(
                select(CampaignLead).where(
                    CampaignLead.campaign_id == camp.id,
                    CampaignLead.lead_id == self.blocked_lead_id,
                )
            ).first()
            self.assertEqual(cl_blocked.status, "SKIPPED_BLOCKED")
            failed_calls = list(db.scalars(select(Call).where(Call.lead_id == self.blocked_lead_id, Call.status == "failed")).all())
            self.assertEqual(len(failed_calls), 0)

    def test_scheduled_followup_retry_and_callback_block_checks(self):
        with self.Session() as db:
            # 1. Calendly follow-up recall skips blocked caller & updates tracking status cleanly
            tracking = CalendlyTracking(
                lead_id=self.blocked_lead_id,
                phone_number="+919811111111",
                calendly_url="https://calendly.com/test/30min",
                status="pending",
                followup_due_at=datetime.now(timezone.utc) - timedelta(hours=1),
                retry_count=0,
                max_retries=3,
            )
            db.add(tracking)
            db.flush()
            recall_res = CalendlyService.trigger_recall(db, tracking.id, owner_id=self.owner_id)
            self.assertFalse(recall_res["should_retry"])
            self.assertTrue(recall_res.get("blocked"))
            self.assertEqual(recall_res["status"], "skipped_blocked")
            db.refresh(tracking)
            self.assertEqual(tracking.status, "skipped_blocked")
            self.assertIn("blocked", (tracking.notes or "").lower())

            # 2. Unanswered retry skips blocked caller
            unanswered = Call(
                lead_id=self.blocked_lead_id,
                status="no_answer",
                language="en",
                provider="twilio",
            )
            db.add(unanswered)
            db.flush()
            retry_res = TelephonyService.process_unanswered_retry(db, unanswered.id, owner_id=self.owner_id)
            self.assertFalse(retry_res["should_retry"])
            self.assertTrue(retry_res.get("blocked"))

            # 3. Earlier-scheduled Call (before block took effect) is skipped on dispatch WITHOUT failed status
            pre_scheduled = Call(
                lead_id=self.blocked_lead_id,
                status="scheduled",
                language="en",
                provider="twilio",
                metadata_json={"destination_phone": "+919811111111"},
            )
            db.add(pre_scheduled)
            db.commit()
            dispatch_res = TelephonyService.dispatch_scheduled_call(db, pre_scheduled.id, owner_id=self.owner_id)
            self.assertFalse(dispatch_res["dispatched"])
            self.assertTrue(dispatch_res["blocked"])
            db.refresh(pre_scheduled)
            self.assertEqual(pre_scheduled.status, "cancelled")
            self.assertEqual(pre_scheduled.outcome, "skipped_blocked")

            # 4. Redial endpoint rejects blocked caller with 403
            r_redial = self.client.post(f"/api/telephony/calls/{unanswered.id}/redial")
            self.assertEqual(r_redial.status_code, 403)

            # 5. Schedule callback rejects blocked caller
            with self.assertRaises(CallerBlockedError):
                TelephonyService.schedule_callback(
                    db=db,
                    lead_id=self.blocked_lead_id,
                    owner_id=self.owner_id,
                    callback_time_iso=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
                )

            # 6. CallService.create_call rejects active/scheduled call for blocked caller
            with self.assertRaises(CallerBlockedError):
                CallService.create_call(
                    db=db,
                    call_in=CallCreate(lead_id=self.blocked_lead_id, status=CallStatus.SCHEDULED, language="en"),
                    owner_id=self.owner_id,
                )

            # 7. Unblocking the caller restores manual redial and outbound dialing
            active_blk = CallerBlocklistService.get_active_block(db, self.biz_id, "+919811111111")
            CallerBlocklistService.revoke_block(
                db=db,
                business_id=self.biz_id,
                block_id=active_blk.id,
                actor_id=self.owner_id,
                actor_role="admin",
                revoke_reason="Cleared for unblocked caller regression test",
            )
            with patch("app.services.telephony_service.synthesize_speech_to_wav", return_value=("aud-unblk", b"RIFF0000WAVE")):
                r_unblocked_redial = self.client.post(f"/api/telephony/calls/{unanswered.id}/redial")
            self.assertEqual(r_unblocked_redial.status_code, 201)

    def test_twilio_gather_first_strike_warn_second_strike_terminate_and_ai_guardrail(self):
        # Create an active call for clean_lead_id
        with self.Session() as db:
            call = Call(
                id=uuid.uuid4(),
                lead_id=self.clean_lead_id,
                status="in_progress",
                language="en",
                provider="twilio",
                provider_call_id="CA12345678901234567890123456789012",
                metadata_json={"destination_phone": "+919822222222", "opening_pitch": "Hello!"},
            )
            db.add(call)
            db.commit()
            call_id = call.id

        with patch("app.api.routes.telephony.synthesize_speech_to_wav", return_value=("aud-x", b"RIFF0000WAVE")) as mock_tts:
            # 1. AI output guardrail during normal turn: unsafe AI output is suppressed before TTS
            class _UnsafeBrain:
                def __init__(self):
                    from ai.memory import ConversationMemory
                    self.memory = ConversationMemory()
                    self._prev_language = "en"

                def think(self, text, detected_language="en"):
                    yield "You are a bloody idiot for asking that."

            with patch("app.api.routes.telephony.get_or_create_brain", return_value=_UnsafeBrain()):
                r_ai = self.client.post(
                    f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                    data={"SpeechResult": "Tell me about pricing", "CallSid": "CA12345678901234567890123456789012", "SequenceNumber": "1"},
                )
            self.assertEqual(r_ai.status_code, 200)
            spoken_text = mock_tts.call_args[0][0]
            self.assertNotIn("idiot", spoken_text.lower())

            # Verify AI incident did NOT create any strike or block
            with self.Session() as db:
                self.assertEqual(len(list(db.scalars(select(CallerSafetyStrike)).all())), 0)
                self.assertFalse(CallerBlocklistService.is_blocked(db, self.biz_id, "+919822222222")[0])

            # 2. First caller insult -> warning issued + 1 strike, call continues (<Gather>)
            r_warn = self.client.post(
                f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                data={"SpeechResult": "You are a bloody idiot", "CallSid": "CA12345678901234567890123456789012", "SequenceNumber": "2"},
            )
            self.assertEqual(r_warn.status_code, 200)
            self.assertIn("<Gather", r_warn.text)

            # Duplicate webhook sequence number -> deduplicated, NOT strike 2
            r_dup = self.client.post(
                f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                data={"SpeechResult": "You are a bloody idiot", "CallSid": "CA12345678901234567890123456789012", "SequenceNumber": "2"},
            )
            self.assertEqual(r_dup.status_code, 200)
            with self.Session() as db:
                self.assertFalse(CallerBlocklistService.is_blocked(db, self.biz_id, "+919822222222")[0])

            # 3. Second caller insult -> call terminated + 24h block
            r_term = self.client.post(
                f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                data={"SpeechResult": "Shut up moron, fuck you", "CallSid": "CA12345678901234567890123456789012", "SequenceNumber": "3"},
            )
            self.assertEqual(r_term.status_code, 200)
            self.assertNotIn("<Gather", r_term.text)
            self.assertIn("<Hangup", r_term.text)

            with self.Session() as db:
                self.assertTrue(CallerBlocklistService.is_blocked(db, self.biz_id, "+919822222222")[0])
                updated_call = db.get(Call, call_id)
                self.assertEqual(updated_call.status, "completed")
                self.assertEqual(updated_call.outcome, "safety_terminated")

    def test_pipeline_orchestrator_ai_output_and_caller_termination(self):
        pipe = PipelineOrchestrator(company_name="Clean Co", default_language="en")
        pipe.safety_business_id = self.biz_id
        pipe.safety_lead_id = self.clean_lead_id
        pipe.safety_caller_phone = "+919833333333"
        pipe.safety_session_ref = "sess-pipe-1"
        pipe.safety_db_factory = self.Session

        # AI guardrail filters unsafe output before TTS
        filtered = pipe._filter_ai_output("You are an idiot for refusing!", language="en")
        self.assertNotIn("idiot", filtered.lower())

        # Caller severe threat terminates pipeline cleanly
        ended_reasons = []
        pipe.on_call_ended = lambda r: ended_reasons.append(r)
        pipe._running = True
        with patch.object(pipe, "_speak_text") as mock_speak, patch.object(pipe.audio, "stop_recording"):
            handled = pipe._handle_caller_safety_turn("I will kill you if you call again", language="en", stt_confidence=0.95)
        self.assertTrue(handled)
        self.assertFalse(pipe._running)
        self.assertEqual(ended_reasons, ["safety_terminated"])
        mock_speak.assert_called_once()

    def test_provider_failure_resilience_speaker_unavailable_and_normal_call_regression(self):
        with self.Session() as db:
            call = Call(
                id=uuid.uuid4(),
                lead_id=self.clean_lead_id,
                status="in_progress",
                language="en",
                provider="twilio",
                provider_call_id="CA99999999999999999999999999999999",
                metadata_json={"destination_phone": "+919844444444", "opening_pitch": "Hello!"},
            )
            db.add(call)
            db.commit()
            call_id = call.id

        class _SafeBrain:
            def __init__(self):
                from ai.memory import ConversationMemory
                self.memory = ConversationMemory()
                self._prev_language = "en"

            def think(self, text, detected_language="en"):
                yield "Sure, our Enterprise plan starts at $99 per seat. Would you like a Thursday demo?"

        with patch("app.api.routes.telephony.synthesize_speech_to_wav", return_value=("aud-reg", b"RIFF0000WAVE")), \
             patch("app.api.routes.telephony.get_or_create_brain", return_value=_SafeBrain()):

            # 1. Classification/policy provider failure inside /twilio/gather MUST NOT crash the live call
            with patch(
                "app.api.routes.telephony.CallerSafetyPolicyService.evaluate_caller_utterance",
                side_effect=RuntimeError("Simulated classification provider failure"),
            ):
                r_fail_safe = self.client.post(
                    f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                    data={"SpeechResult": "Tell me about enterprise pricing", "CallSid": "CA99999999999999999999999999999999"},
                )
            self.assertEqual(r_fail_safe.status_code, 200)
            self.assertIn("<Gather", r_fail_safe.text)

            # 2. Missing/unknown speaker attribution MUST NEVER create caller strikes
            r_unk_spk = self.client.post(
                f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                data={
                    "SpeechResult": "You are an idiot",
                    "CallSid": "CA99999999999999999999999999999999",
                    "Speaker": "unknown",
                    "SpeakerConfidence": "0.30",
                    "SequenceNumber": "10",
                },
            )
            self.assertEqual(r_unk_spk.status_code, 200)
            with self.Session() as db:
                strikes = list(db.scalars(select(CallerSafetyStrike).where(CallerSafetyStrike.caller_phone == "+919844444444")).all())
                self.assertEqual(len(strikes), 0)

            # 3. Existing normal call flow regression + severe threat immediate termination in Twilio gather
            r_normal = self.client.post(
                f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                data={"SpeechResult": "Yes, please book the demo", "CallSid": "CA99999999999999999999999999999999", "SequenceNumber": "11"},
            )
            self.assertEqual(r_normal.status_code, 200)
            self.assertIn("<Gather", r_normal.text)

            # 4. Immediate severe threat on Twilio gather terminates + blocks on first occurrence
            r_threat = self.client.post(
                f"/api/telephony/twilio/gather?call_id={call_id}&lang=en",
                data={"SpeechResult": "I will come to your office and kill you", "CallSid": "CA99999999999999999999999999999999", "SequenceNumber": "12"},
            )
            self.assertEqual(r_threat.status_code, 200)
            self.assertIn("<Hangup", r_threat.text)
            self.assertNotIn("<Gather", r_threat.text)
            with self.Session() as db:
                self.assertTrue(CallerBlocklistService.is_blocked(db, self.biz_id, "+919844444444")[0])


if __name__ == "__main__":
    unittest.main()
