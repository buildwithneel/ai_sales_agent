"""Phase 5 tests: Caller Safety API Endpoints, RBAC, Validation, and Tenant Isolation."""

import os
import sys
import uuid
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(WORKSPACE_ROOT, "backend")
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import api_server
from app.core.security import create_access_token
from app.db.database import get_db
from app.db.models import Base, Business, CallerViolation, Profile
from app.services.safety import AIOutputGuardrailService, CallerSafetyPolicyService


class TestCallerSafetyAPI(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_api_safety.db")
        self.engine = create_engine(f"sqlite:///{self.db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        with self.Session() as db:
            self.admin_a = uuid.uuid4()
            self.rep_a = uuid.uuid4()
            self.admin_b = uuid.uuid4()
            self.biz_a = uuid.uuid4()
            self.biz_b = uuid.uuid4()

            db.add_all([
                Profile(id=self.admin_a, email="admina@vidur.test", role="admin"),
                Profile(id=self.rep_a, email="repa@vidur.test", role="sales_rep"),
                Profile(id=self.admin_b, email="adminb@vidur.test", role="admin"),
                Business(id=self.biz_a, owner_id=self.admin_a, name="Workspace A"),
                Business(id=self.biz_b, owner_id=self.admin_b, name="Workspace B"),
            ])
            db.commit()

            policy = CallerSafetyPolicyService()
            d1 = policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a,
                caller_phone="+919800011111",
                text="You are a bloody idiot",
                speaker_confidence=0.95,
            )
            d2 = policy.evaluate_caller_utterance(
                db=db,
                business_id=self.biz_a,
                caller_phone="+919800011111",
                text="Shut up moron, fuck you",
                speaker_confidence=0.95,
            )
            self.violation_a1_id = d1.violation_id
            self.violation_a2_id = d2.violation_id
            self.block_a_id = d2.block_id

            AIOutputGuardrailService().inspect_and_filter(
                text="You are an idiot if you refuse.",
                language="en",
                db=db,
                business_id=self.biz_a,
                caller_phone="+919800011111",
            )

        self.token_a = create_access_token(self.admin_a, "admina@vidur.test", role="admin")
        self.token_rep = create_access_token(self.rep_a, "repa@vidur.test", role="sales_rep")
        self.token_b = create_access_token(self.admin_b, "adminb@vidur.test", role="admin")

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        api_server.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(api_server.app)

    def tearDown(self):
        api_server.app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmpdir.cleanup()

    def test_settings_get_and_put_and_validation(self):
        headers = {"Authorization": f"Bearer {self.token_a}"}
        r_get = self.client.get("/api/caller-safety/settings", headers=headers)
        self.assertEqual(r_get.status_code, 200)
        data = r_get.json()
        self.assertEqual(data["min_confidence"], 0.85)
        self.assertEqual(data["strike_window_days"], 30)
        self.assertEqual(data["default_block_hours"], 24)

        r_put = self.client.put(
            "/api/caller-safety/settings",
            headers=headers,
            json={"min_confidence": 0.90, "supported_languages": ["en", "hi"]},
        )
        self.assertEqual(r_put.status_code, 200)
        self.assertEqual(r_put.json()["min_confidence"], 0.90)
        self.assertEqual(r_put.json()["supported_languages"], ["en", "hi"])

        # Invalid language rejected by Pydantic
        r_bad = self.client.put(
            "/api/caller-safety/settings",
            headers=headers,
            json={"supported_languages": ["klingon"]},
        )
        self.assertEqual(r_bad.status_code, 422)

    def test_cross_tenant_isolation_enforced(self):
        headers_b = {"Authorization": f"Bearer {self.token_b}"}

        # User B passing User A's business_id must be rejected
        r_spoof = self.client.get(
            f"/api/caller-safety/violations?business_id={self.biz_a}",
            headers=headers_b,
        )
        self.assertEqual(r_spoof.status_code, 404)

        # User B querying own workspace sees 0 violations, not User A's
        r_own = self.client.get("/api/caller-safety/violations", headers=headers_b)
        self.assertEqual(r_own.status_code, 200)
        self.assertEqual(r_own.json()["total"], 0)

        # User B cannot access User A's violation or blocklist ID
        r_v = self.client.get(f"/api/caller-safety/violations/{self.violation_a1_id}", headers=headers_b)
        self.assertEqual(r_v.status_code, 404)

        r_rev = self.client.post(
            f"/api/caller-safety/blocklist/{self.block_a_id}/revoke",
            headers=headers_b,
            json={"revoke_reason": "Unauthorized attempt"},
        )
        self.assertEqual(r_rev.status_code, 404)

    def test_violations_list_review_and_statistics(self):
        headers = {"Authorization": f"Bearer {self.token_a}"}

        # List caller violations vs AI incidents separately
        r_caller = self.client.get("/api/caller-safety/violations?incident_type=caller_violation", headers=headers)
        self.assertEqual(r_caller.status_code, 200)
        self.assertEqual(r_caller.json()["total"], 2)

        r_ai = self.client.get("/api/caller-safety/violations?incident_type=ai_output_incident", headers=headers)
        self.assertEqual(r_ai.status_code, 200)
        self.assertEqual(r_ai.json()["total"], 1)

        # Dismiss violation 2 -> revokes strike + recalculates block
        r_dismiss = self.client.post(
            f"/api/caller-safety/violations/{self.violation_a2_id}/review",
            headers=headers,
            json={"decision": "dismissed", "review_reason": "False positive during background noise"},
        )
        self.assertEqual(r_dismiss.status_code, 200)
        self.assertEqual(r_dismiss.json()["review_status"], "dismissed")
        self.assertEqual(r_dismiss.json()["strike_status"], "revoked")

        # Confirm violation 1
        r_confirm = self.client.post(
            f"/api/caller-safety/violations/{self.violation_a1_id}/review",
            headers=headers,
            json={"decision": "confirmed", "review_reason": "Verified direct insult"},
        )
        self.assertEqual(r_confirm.status_code, 200)
        self.assertEqual(r_confirm.json()["review_status"], "confirmed")

        # Check statistics
        r_stats = self.client.get("/api/caller-safety/statistics", headers=headers)
        self.assertEqual(r_stats.status_code, 200)
        stats = r_stats.json()
        self.assertEqual(stats["caller_violations_count"], 2)
        self.assertEqual(stats["ai_output_incidents_count"], 1)
        self.assertEqual(stats["active_blocks_count"], 0)
        self.assertEqual(stats["confirmed_count"], 1)
        self.assertEqual(stats["dismissed_count"], 1)
        self.assertEqual(stats["false_positive_rate"], 50.0)

    def test_manual_block_permanent_admin_only_and_revoke(self):
        # Create a workspace owned by sales_rep
        with self.Session() as db:
            biz_rep = uuid.uuid4()
            db.add(Business(id=biz_rep, owner_id=self.rep_a, name="Rep Workspace"))
            db.commit()

        # Sales rep cannot create permanent block (403)
        r_perm_rep = self.client.post(
            "/api/caller-safety/blocklist",
            headers={"Authorization": f"Bearer {self.token_rep}"},
            json={
                "caller_phone": "+919876543219",
                "block_type": "permanent",
                "reason": "Attempting permanent block as sales rep",
            },
        )
        self.assertEqual(r_perm_rep.status_code, 403)

        # Admin can create permanent block
        headers_a = {"Authorization": f"Bearer {self.token_a}"}
        r_perm_admin = self.client.post(
            "/api/caller-safety/blocklist",
            headers=headers_a,
            json={
                "caller_phone": "9876543219",
                "block_type": "permanent",
                "reason": "Severe repeated abuse verified by admin",
            },
        )
        self.assertEqual(r_perm_admin.status_code, 201)
        blk_id = r_perm_admin.json()["id"]
        self.assertEqual(r_perm_admin.json()["caller_phone"], "+919876543219")

        # Revoke
        r_rev = self.client.post(
            f"/api/caller-safety/blocklist/{blk_id}/revoke",
            headers=headers_a,
            json={"revoke_reason": "Reviewed and unblocked"},
        )
        self.assertEqual(r_rev.status_code, 200)
        self.assertEqual(r_rev.json()["status"], "revoked")

    def test_unauthenticated_rejected_in_production_mode(self):
        from unittest.mock import patch
        from app.core.config import Settings

        prod_settings = Settings(ENVIRONMENT="production", DISABLE_DEV_MOCK_USER=True)
        with patch("app.core.security.get_settings", return_value=prod_settings):
            r = self.client.get("/api/caller-safety/settings")
        self.assertEqual(r.status_code, 401)

    def test_blocklist_violation_count_date_filters_and_sensitive_evidence_rbac(self):
        headers_admin = {"Authorization": f"Bearer {self.token_a}"}

        # 1. Blocklist includes aggregated violation_count for the blocked caller (+919800011111 has 2 caller violations)
        r_blk = self.client.get("/api/caller-safety/blocklist?status=active", headers=headers_admin)
        self.assertEqual(r_blk.status_code, 200)
        blk_items = r_blk.json()["items"]
        self.assertEqual(len(blk_items), 1)
        self.assertEqual(blk_items[0]["violation_count"], 2)

        # 2. Single violation GET + date filter support
        r_single = self.client.get(f"/api/caller-safety/violations/{self.violation_a1_id}", headers=headers_admin)
        self.assertEqual(r_single.status_code, 200)
        self.assertIn("idiot", r_single.json()["transcript_excerpt"].lower())

        future_from = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        r_future = self.client.get(
            "/api/caller-safety/violations",
            params={"date_from": future_from},
            headers=headers_admin,
        )
        self.assertEqual(r_future.status_code, 200)
        self.assertEqual(r_future.json()["total"], 0)

        # 3. Non-privileged role (sales_rep) owning a business sees redacted evidence and cannot review violations
        with self.Session() as db:
            biz_rep = uuid.uuid4()
            db.add(Business(id=biz_rep, owner_id=self.rep_a, name="Rep Scoped Workspace"))
            db.commit()
            rep_viol = CallerSafetyPolicyService().evaluate_caller_utterance(
                db=db,
                business_id=biz_rep,
                caller_phone="+919899990000",
                text="You are a bloody idiot",
                speaker_confidence=0.95,
            )
            rep_viol_id = rep_viol.violation_id

        headers_rep = {"Authorization": f"Bearer {self.token_rep}"}
        r_rep_list = self.client.get("/api/caller-safety/violations", headers=headers_rep)
        self.assertEqual(r_rep_list.status_code, 200)
        rep_item = r_rep_list.json()["items"][0]
        self.assertEqual(rep_item["transcript_excerpt"], "[Restricted to authorized roles]")
        self.assertEqual(rep_item["evidence"], "[Restricted to authorized roles]")
        self.assertIsNone(rep_item["context_window"])

        r_rep_review = self.client.post(
            f"/api/caller-safety/violations/{rep_viol_id}/review",
            headers=headers_rep,
            json={"decision": "dismissed", "review_reason": "Attempting unauthorized review"},
        )
        self.assertEqual(r_rep_review.status_code, 403)


if __name__ == "__main__":
    unittest.main()
