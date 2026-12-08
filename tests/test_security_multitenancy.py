import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "backend"))

import api_server
from app.db.database import Base, get_db
from app.db.models import Business, CalendlyTracking, Call, Lead
from app.services.auth_service import register_user


class TestSecurityMultiTenancy(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_tenant_sec.db")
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
            self.user_a = register_user(db, "tenant-a@example.com", "StrongTenA!123", "Tenant A", role="sales_rep")
            self.user_b = register_user(db, "tenant-b@example.com", "StrongTenB!123", "Tenant B", role="sales_rep")
            self.admin = register_user(db, "admin-mt@example.com", "StrongAdmin!123", "Admin MT", role="sales_rep")
            self.admin.role = "admin"

            self.biz_a = Business(id=uuid4(), owner_id=self.user_a.id, name="Alpha Corp", industry="SaaS")
            self.biz_b = Business(id=uuid4(), owner_id=self.user_b.id, name="Beta Corp", industry="FinTech")
            db.add_all([self.biz_a, self.biz_b])
            db.flush()

            self.lead_a = Lead(
                id=uuid4(),
                business_id=self.biz_a.id,
                company_name="Alpha Prospect",
                contact_name="Alice",
                contact_phone="+15551112222",
                contact_email="alice@alpha.example",
                source="Discovery",
            )
            db.add(self.lead_a)
            db.flush()

            self.call_a = Call(
                id=uuid4(),
                lead_id=self.lead_a.id,
                status="completed",
                provider="twilio",
                outcome="interested",
                language="en",
            )
            self.cal_a = CalendlyTracking(
                id=uuid4(),
                lead_id=self.lead_a.id,
                phone_number="+15551112222",
                calendly_url="https://calendly.com/vidur/30min",
                status="pending",
                followup_due_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            db.add_all([self.call_a, self.cal_a])
            db.commit()

        self.tok_a = self._login("tenant-a@example.com", "StrongTenA!123")
        self.tok_b = self._login("tenant-b@example.com", "StrongTenB!123")
        self.tok_admin = self._login("admin-mt@example.com", "StrongAdmin!123")

    def tearDown(self):
        api_server.active_sessions.clear()
        api_server.app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmpdir.cleanup()

    def _login(self, email: str, password: str) -> str:
        res = self.client.post("/api/auth/login", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 200)
        return res.json()["access_token"]

    def test_cross_tenant_idor_blocked_across_discovery_crm_calendly_and_csv(self):
        # 1. Discovery requires authentication & isolates leads by owner
        self.assertEqual(self.client.get("/api/discovery/leads").status_code, 401)
        r_disc_b = self.client.get("/api/discovery/leads", headers={"Authorization": f"Bearer {self.tok_b}"})
        self.assertEqual(r_disc_b.status_code, 200)
        self.assertFalse(any(l["company_name"] == "Alpha Prospect" for l in r_disc_b.json()))

        # 2. CRM sync lead & call enforce ownership (returns success=False, never syncs other tenant's lead/call)
        r_crm_lead = self.client.post(
            f"/api/crm/sync/lead/{self.lead_a.id}",
            headers={"Authorization": f"Bearer {self.tok_b}"},
        )
        self.assertEqual(r_crm_lead.status_code, 200)
        self.assertFalse(r_crm_lead.json()["success"])

        r_crm_call = self.client.post(
            f"/api/crm/sync/call/{self.call_a.id}",
            headers={"Authorization": f"Bearer {self.tok_b}"},
        )
        self.assertEqual(r_crm_call.status_code, 200)
        self.assertFalse(r_crm_call.json()["success"])

        # 3. Calendly trackings, simulate-booking, dispatch-sms enforce ownership
        r_cal_list = self.client.get("/api/calendly/trackings", headers={"Authorization": f"Bearer {self.tok_b}"})
        self.assertEqual(r_cal_list.status_code, 200)
        self.assertEqual(r_cal_list.json(), {"items": [], "total": 0})

        r_cal_sim = self.client.post(
            f"/api/calendly/simulate-booking/{self.cal_a.id}",
            headers={"Authorization": f"Bearer {self.tok_b}"},
        )
        self.assertEqual(r_cal_sim.status_code, 404)

        r_cal_sms = self.client.post(
            "/api/calendly/dispatch-sms",
            json={"lead_id": str(self.lead_a.id), "contact_phone": "+15551112222"},
            headers={"Authorization": f"Bearer {self.tok_b}"},
        )
        self.assertIn(r_cal_sms.status_code, (400, 403, 404))

        # 4. CSV import to another user's business_id fails closed
        r_csv = self.client.post(
            f"/api/leads/import?business_id={self.biz_a.id}",
            files={"file": ("leads.csv", b"company_name,contact_email\nEvil,evil@example.com\n", "text/csv")},
            headers={"Authorization": f"Bearer {self.tok_b}"},
        )
        self.assertEqual(r_csv.status_code, 400)

        # 5. OAuth unallowlisted redirect URI rejected
        r_oauth = self.client.get(
            "/api/crm/oauth/authorize?crm_type=hubspot&redirect_uri=https://evil.example/steal",
            headers={"Authorization": f"Bearer {self.tok_b}"},
        )
        self.assertEqual(r_oauth.status_code, 400)

    def test_sessions_and_call_endpoints_and_admin_ml_endpoints_enforced(self):
        # Unauthenticated session listing rejected
        self.assertEqual(self.client.get("/api/sessions").status_code, 401)

        # Seed in-memory session owned by User A
        sid = str(uuid4())
        api_server.active_sessions.set(
            sid,
            {
                "ownerId": str(self.user_a.id),
                "leadId": str(self.lead_a.id),
                "companyName": "Alpha Corp",
                "contactName": "Alice",
                "status": "ready",
                "transcript": [],
                "duration": 0,
            },
        )

        # User B cannot see A's session in /api/sessions or mutate/delete it
        r_sess_b = self.client.get("/api/sessions", headers={"Authorization": f"Bearer {self.tok_b}"})
        self.assertEqual(r_sess_b.status_code, 200)
        self.assertEqual(r_sess_b.json()["count"], 0)
        self.assertEqual(
            self.client.get(f"/api/call/{sid}/status", headers={"Authorization": f"Bearer {self.tok_b}"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/call/{sid}", headers={"Authorization": f"Bearer {self.tok_b}"}).status_code,
            403,
        )

        # WebSocket rejects unauthenticated or wrong-tenant connection with 1008
        with self.assertRaises(Exception):
            with self.client.websocket_connect(f"/ws/call/{sid}"):
                pass
        with self.assertRaises(Exception):
            with self.client.websocket_connect(f"/ws/call/{sid}?token={self.tok_b}"):
                pass

        # Fine-tuning and evaluation require admin role and block adapterPath traversal
        self.assertEqual(
            self.client.get("/api/fine-tuning/adapters", headers={"Authorization": f"Bearer {self.tok_b}"}).status_code,
            403,
        )
        r_trav = self.client.post(
            "/api/evaluation/run",
            json={"adapterPath": "../../etc/passwd", "useMockProvider": True, "maxCases": 1},
            headers={"Authorization": f"Bearer {self.tok_admin}"},
        )
        self.assertEqual(r_trav.status_code, 403)


if __name__ == "__main__":
    unittest.main()
