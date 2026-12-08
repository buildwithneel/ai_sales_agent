import os
import sys
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "backend"))

import api_server
from ai.safety.speaker_attribution import verify_speaker_attribution
from app.db.database import Base, get_db
from app.db.models.business import Business
from app.db.models.caller_safety import CallerBlocklist, CallerSafetyStrike
from app.db.models.call import Call
from app.db.models.lead import Lead
from app.services.auth_service import register_user
from app.services.safety.policy_service import CallerSafetyPolicyService


class TestSecurityCallerSafety(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_safety_sec.db")
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine, expire_on_commit=False)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        api_server.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(api_server.app)

        with self.Session() as db:
            self.user = register_user(db, "safety-sec@example.com", "StrongSafety!123", "Safety Owner", role="sales_rep")
            self.biz = Business(id=uuid4(), owner_id=self.user.id, name="Safety Biz", industry="SaaS")
            db.add(self.biz)
            db.flush()
            self.lead = Lead(business_id=self.biz.id, company_name="Target", contact_phone="+919822223333")
            db.add(self.lead)
            db.flush()
            self.call = Call(
                id=uuid4(),
                lead_id=self.lead.id,
                status="in_progress",
                provider="twilio",
                provider_call_id="CA_SEC_SAFE_01",
                language="en",
            )
            db.add(self.call)
            db.commit()

    def tearDown(self):
        api_server.app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmpdir.cleanup()

    def test_missing_speaker_confidence_never_fabricates_095_or_auto_strikes(self):
        res_none = verify_speaker_attribution(None, speaker_confidence=None)
        self.assertFalse(res_none.verified_for_enforcement)
        self.assertEqual(res_none.confidence, 0.0)

        res_caller_no_conf = verify_speaker_attribution("caller", speaker_confidence=None)
        self.assertFalse(res_caller_no_conf.verified_for_enforcement)
        self.assertEqual(res_caller_no_conf.confidence, 0.0)

        # Even explicit abuse with missing speaker confidence on a non-deterministic channel MUST NOT strike
        policy = CallerSafetyPolicyService()
        with self.Session() as db:
            dec = policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz.id,
                caller_phone="+919822223333",
                text="You are a bloody idiot and I will kill you",
                raw_speaker="caller",
                speaker_confidence=None,
            )
            self.assertEqual(dec.action, "ignored")
            self.assertEqual(len(list(db.scalars(select(CallerSafetyStrike)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(CallerBlocklist)).all())), 0)

    def test_gather_unknown_low_conf_or_mixed_speaker_never_penalizes(self):
        for form_extra in (
            {"Speaker": "unknown"},
            {"Speaker": "caller", "SpeakerConfidence": "0.35"},
            {"Speaker": "caller", "IsMixedAudio": "true"},
            {"Speaker": "agent", "SpeakerConfidence": "0.99"},
        ):
            payload = {
                "SpeechResult": "You are a bloody idiot and moron",
                "CallSid": "CA_SEC_SAFE_01",
                **form_extra,
            }
            r = self.client.post(f"/api/telephony/twilio/gather?call_id={self.call.id}&lang=en", data=payload)
            self.assertEqual(r.status_code, 200)

        with self.Session() as db:
            self.assertEqual(len(list(db.scalars(select(CallerSafetyStrike)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(CallerBlocklist)).all())), 0)


if __name__ == "__main__":
    unittest.main()
