import hmac
import hashlib
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from twilio.request_validator import RequestValidator

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "backend"))

import api_server
from app.api.routes.telephony import _ACTIVE_TWILIO_STREAMS, create_stream_token
from app.core.config import get_settings
from app.db.database import Base, get_db
from app.db.models.business import Business
from app.db.models.call import Call
from app.db.models.lead import Lead
from app.services.auth_service import register_user


class TestSecurityTelephony(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_telephony_sec.db")
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        api_server.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(api_server.app)

        with self.Session() as db:
            user = register_user(db, "tel-owner@example.com", "StrongTel!123", "Tel Owner", role="sales_rep")
            biz = Business(owner_id=user.id, name="Tel Biz", industry="SaaS")
            db.add(biz)
            db.flush()
            lead = Lead(business_id=biz.id, company_name="Tel Lead", contact_phone="+15551234567")
            db.add(lead)
            db.flush()
            self.active_call_id = uuid4()
            self.completed_call_id = uuid4()
            db.add(
                Call(
                    id=self.active_call_id,
                    lead_id=lead.id,
                    status="in_progress",
                    provider="twilio",
                    provider_call_id="CA_ACTIVE_0001",
                    language="en",
                )
            )
            db.add(
                Call(
                    id=self.completed_call_id,
                    lead_id=lead.id,
                    status="completed",
                    provider="twilio",
                    provider_call_id="CA_DONE_0002",
                    language="en",
                )
            )
            db.commit()

    def tearDown(self):
        _ACTIVE_TWILIO_STREAMS.clear()
        api_server.app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmpdir.cleanup()

    def test_forged_and_missing_twilio_signature_rejected_and_valid_accepted(self):
        auth_token = "twilio-test-auth-token-secret-xyz"
        url = f"http://testserver/api/telephony/twilio/status-callback?call_id={self.active_call_id}"
        params = {"CallSid": "CA_ACTIVE_0001", "CallStatus": "in-progress", "SequenceNumber": "1"}
        valid_sig = RequestValidator(auth_token).compute_signature(url, params)

        with patch.dict(os.environ, {"TWILIO_AUTH_TOKEN": auth_token}), \
             patch.object(get_settings(), "REQUIRE_TWILIO_SIGNATURE", True):
            # Missing signature -> 403
            r_missing = self.client.post(f"/api/telephony/twilio/status-callback?call_id={self.active_call_id}", data=params)
            self.assertEqual(r_missing.status_code, 403)

            # Forged signature -> 403
            r_bad = self.client.post(
                f"/api/telephony/twilio/status-callback?call_id={self.active_call_id}",
                data=params,
                headers={"X-Twilio-Signature": "forged-signature=="},
            )
            self.assertEqual(r_bad.status_code, 403)

            # Valid signature -> 200
            r_ok = self.client.post(
                f"/api/telephony/twilio/status-callback?call_id={self.active_call_id}",
                data=params,
                headers={"X-Twilio-Signature": valid_sig},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_replay_protection_callsid_mismatch_and_terminal_state_guard(self):
        auth_token = "twilio-test-auth-token-secret-xyz"
        url_done = f"http://testserver/api/telephony/twilio/status-callback?call_id={self.completed_call_id}"
        reopen_params = {"CallSid": "CA_DONE_0002", "CallStatus": "in-progress", "SequenceNumber": "2"}
        sig_reopen = RequestValidator(auth_token).compute_signature(url_done, reopen_params)

        with patch.dict(os.environ, {"TWILIO_AUTH_TOKEN": auth_token}), \
             patch.object(get_settings(), "REQUIRE_TWILIO_SIGNATURE", True):
            # Terminal completed call MUST NOT reopen to in_progress
            r_reopen = self.client.post(
                f"/api/telephony/twilio/status-callback?call_id={self.completed_call_id}",
                data=reopen_params,
                headers={"X-Twilio-Signature": sig_reopen},
            )
            self.assertEqual(r_reopen.status_code, 200)
            self.assertEqual(r_reopen.json()["current_status"], "completed")

            # Mismatched CallSid rejected with 403
            bad_sid_params = {"CallSid": "CA_WRONG_9999", "CallStatus": "completed", "SequenceNumber": "3"}
            sig_bad_sid = RequestValidator(auth_token).compute_signature(url_done, bad_sid_params)
            r_sid = self.client.post(
                f"/api/telephony/twilio/status-callback?call_id={self.completed_call_id}",
                data=bad_sid_params,
                headers={"X-Twilio-Signature": sig_bad_sid},
            )
            self.assertEqual(r_sid.status_code, 403)

            # Replayed completion callback runs post-call analysis at most ONCE
            url_active = f"http://testserver/api/telephony/twilio/status-callback?call_id={self.active_call_id}"
            comp_params = {"CallSid": "CA_ACTIVE_0001", "CallStatus": "completed", "SequenceNumber": "10"}
            sig_comp = RequestValidator(auth_token).compute_signature(url_active, comp_params)

            with patch("app.api.routes.telephony.TelephonyService.generate_call_analysis") as mock_analysis:
                def _post_complete(_):
                    return self.client.post(
                        f"/api/telephony/twilio/status-callback?call_id={self.active_call_id}",
                        data=comp_params,
                        headers={"X-Twilio-Signature": sig_comp},
                    )

                with ThreadPoolExecutor(max_workers=2) as pool:
                    res_list = list(pool.map(_post_complete, [1, 2]))

                statuses = sorted(r.json()["status"] for r in res_list)
                self.assertIn("ok", statuses)
                self.assertIn("duplicate", statuses)
                self.assertEqual(mock_analysis.call_count, 1)

    def test_twilio_media_stream_ws_auth_and_duplicate_stream_rejected(self):
        # Missing token -> rejected (WebSocket close 1008 -> raises / closes immediately)
        with self.assertRaises(Exception):
            with self.client.websocket_connect(f"/api/telephony/twilio/stream/{self.active_call_id}"):
                pass

        # Terminal call rejected even with valid token
        done_tok = create_stream_token(str(self.completed_call_id))
        with self.assertRaises(Exception):
            with self.client.websocket_connect(f"/api/telephony/twilio/stream/{self.completed_call_id}?token={done_tok}"):
                pass

        # Active call with valid stream token connects, rejects duplicate, and cleans up on close
        valid_tok = create_stream_token(str(self.active_call_id))
        with self.client.websocket_connect(f"/api/telephony/twilio/stream/{self.active_call_id}?token={valid_tok}") as ws:
            ws.send_json({"event": "start", "start": {"streamSid": "MZ_1", "callSid": "CA_ACTIVE_0001"}})
            with self.assertRaises(Exception):
                with self.client.websocket_connect(f"/api/telephony/twilio/stream/{self.active_call_id}?token={valid_tok}"):
                    pass
            ws.send_json({"event": "stop"})

    def test_generic_call_webhook_signature_enforced(self):
        secret = "call-webhook-hmac-secret-test"
        payload = b'{"event_id": "evt_1", "event_type": "call.ended", "status": "completed"}'
        sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

        with patch.object(get_settings(), "CALL_WEBHOOK_SECRET", secret):
            r_no = self.client.post(
                f"/api/calls/{self.active_call_id}/webhook",
                content=payload,
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(r_no.status_code, 403)

            r_ok = self.client.post(
                f"/api/calls/{self.active_call_id}/webhook",
                content=payload,
                headers={"Content-Type": "application/json", "X-Call-Webhook-Signature": sig},
            )
            self.assertEqual(r_ok.status_code, 200)


if __name__ == "__main__":
    unittest.main()
