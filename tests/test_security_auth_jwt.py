import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "backend"))

import api_server
from app.core.config import Settings, get_settings, validate_production_config
from app.core.security import create_access_token
from app.db.database import Base, get_db
from app.db.models.activity_log import ActivityLog
from app.db.models.profile import Profile
from app.db.models.security import RefreshSession
from app.services.auth_service import hash_password, register_user


class TestSecurityAuthJWT(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_auth_sec.db")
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
            self.rep = register_user(db, "rep-sec@example.com", "StrongPass!123", "Rep User", role="sales_rep")
            self.admin = register_user(db, "admin-sec@example.com", "StrongAdmin!123", "Admin User", role="admin")
            # Directly create another sales_rep and promote admin properly
            self.admin.role = "admin"
            db.commit()
            db.refresh(self.rep)
            db.refresh(self.admin)

    def tearDown(self):
        api_server.app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmpdir.cleanup()

    def _login(self, email: str, password: str):
        return self.client.post("/api/auth/login", json={"email": email, "password": password})

    def test_forged_modified_role_expired_issuer_audience_and_alg_none_rejected(self):
        settings = get_settings()
        secret = settings.SECRET_KEY

        # 1. Forged wrong signature
        forged = jwt.encode(
            {
                "sub": str(self.rep.id),
                "email": self.rep.email,
                "role": "admin",
                "typ": "access",
                "iss": settings.JWT_ISSUER,
                "aud": settings.JWT_AUDIENCE,
                "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            },
            "wrong-signing-secret-00000000000000000",
            algorithm="HS256",
        )
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code, 401)

        # 2. Tampered/elevated role in JWT claim does NOT grant admin privileges (DB role wins)
        tampered_role_tok = create_access_token(
            self.rep.id,
            email=self.rep.email,
            role="admin",
            token_version=self.rep.token_version,
        )
        r_admin = self.client.get("/api/admin/users", headers={"Authorization": f"Bearer {tampered_role_tok}"})
        self.assertEqual(r_admin.status_code, 403)
        r_sub = self.client.put(
            "/api/auth/subscription",
            json={"subscription_tier": "Enterprise"},
            headers={"Authorization": f"Bearer {tampered_role_tok}"},
        )
        self.assertEqual(r_sub.status_code, 403)

        # 3. Expired token
        expired = jwt.encode(
            {
                "sub": str(self.rep.id),
                "typ": "access",
                "iss": settings.JWT_ISSUER,
                "aud": settings.JWT_AUDIENCE,
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code, 401)

        # 4. Wrong issuer & wrong audience
        wrong_iss = jwt.encode(
            {
                "sub": str(self.rep.id),
                "typ": "access",
                "iss": "evil-issuer",
                "aud": settings.JWT_AUDIENCE,
                "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
            },
            secret,
            algorithm="HS256",
        )
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_iss}"}).status_code, 401)

        wrong_aud = jwt.encode(
            {
                "sub": str(self.rep.id),
                "typ": "access",
                "iss": settings.JWT_ISSUER,
                "aud": "other-service",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
            },
            secret,
            algorithm="HS256",
        )
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_aud}"}).status_code, 401)

        # 5. Unsigned alg=none token rejected
        unsigned = jwt.encode(
            {"sub": str(self.rep.id), "typ": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
            key=None,
            algorithm="none",
        )
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {unsigned}"}).status_code, 401)

    def test_missing_header_and_prod_mock_disabled_and_weak_secret_rejected(self):
        # Missing auth header rejected when DISABLE_DEV_MOCK_USER=True
        prod_settings = Settings(ENVIRONMENT="production", DISABLE_DEV_MOCK_USER=False, SECRET_KEY="weak-secret")
        with self.assertRaises(RuntimeError):
            validate_production_config(prod_settings)

        # Even if DISABLE_DEV_MOCK_USER were misconfigured False in production, mock fallback MUST NOT engage
        with patch("app.core.security.get_settings", return_value=prod_settings):
            r = self.client.get("/api/auth/me")
            self.assertEqual(r.status_code, 401)

    def test_session_logout_refresh_rotation_reuse_and_password_change_invalidation(self):
        login_res = self._login("rep-sec@example.com", "StrongPass!123")
        self.assertEqual(login_res.status_code, 200)
        body = login_res.json()
        access_1 = body["access_token"]
        refresh_1 = body["refresh_token"]
        self.assertTrue(refresh_1)

        # Refresh token cannot be used as Bearer access token
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {refresh_1}"}).status_code, 401)

        # Rotate refresh token
        ref_res = self.client.post("/api/auth/refresh", json={"refresh_token": refresh_1})
        self.assertEqual(ref_res.status_code, 200)
        access_2 = ref_res.json()["access_token"]
        refresh_2 = ref_res.json()["refresh_token"]
        self.assertNotEqual(refresh_1, refresh_2)

        # Refresh token reuse attempt MUST fail and revoke active refresh sessions + session tokens for user
        reuse_res = self.client.post("/api/auth/refresh", json={"refresh_token": refresh_1})
        self.assertEqual(reuse_res.status_code, 401)
        reuse_2 = self.client.post("/api/auth/refresh", json={"refresh_token": refresh_2})
        self.assertEqual(reuse_2.status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_2}"}).status_code, 401)

        # Fresh login + Logout revokes access token immediately
        login_res_b = self._login("rep-sec@example.com", "StrongPass!123")
        access_2b = login_res_b.json()["access_token"]
        out_res = self.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {access_2b}"})
        self.assertEqual(out_res.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_2b}"}).status_code, 401)

        # Re-login, verify old_password required on password change, and confirm old token invalidated
        re_login = self._login("rep-sec@example.com", "StrongPass!123")
        access_3 = re_login.json()["access_token"]
        bad_pw_chg = self.client.post(
            "/api/auth/change-password",
            json={"new_password": "NewStrongPass!456"},
            headers={"Authorization": f"Bearer {access_3}"},
        )
        self.assertEqual(bad_pw_chg.status_code, 400)

        good_pw_chg = self.client.post(
            "/api/auth/change-password",
            json={"old_password": "StrongPass!123", "new_password": "NewStrongPass!456"},
            headers={"Authorization": f"Bearer {access_3}"},
        )
        self.assertEqual(good_pw_chg.status_code, 200)
        new_access = good_pw_chg.json()["access_token"]

        # Pre-password-change token MUST be invalid now
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_3}"}).status_code, 401)
        # Newly issued token works
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"}).status_code, 200)

    def test_bruteforce_login_throttling_and_admin_delete_preserves_audit_log(self):
        # Register disposable user for lockout & delete tests
        with self.Session() as db:
            temp_u = register_user(db, "brute@example.com", "InitialPass!123", "Brute Target", role="sales_rep")
            db.add(ActivityLog(user_id=temp_u.id, action_type="login_success", resource="auth"))
            db.commit()
            temp_id = temp_u.id

        for _ in range(4):
            r = self.client.post("/api/auth/login", json={"email": "brute@example.com", "password": "WrongPassword!"})
            self.assertEqual(r.status_code, 401)

        # 5th failure triggers lockout throttling (429) and blocks subsequent valid credentials
        r_5 = self.client.post("/api/auth/login", json={"email": "brute@example.com", "password": "WrongPassword!"})
        self.assertEqual(r_5.status_code, 429)

        locked = self.client.post("/api/auth/login", json={"email": "brute@example.com", "password": "InitialPass!123"})
        self.assertEqual(locked.status_code, 429)

        # Admin delete removes profile but preserves ActivityLog audit entry
        admin_tok = self._login("admin-sec@example.com", "StrongAdmin!123").json()["access_token"]
        del_res = self.client.delete(
            f"/api/admin/users/{temp_id}",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        self.assertEqual(del_res.status_code, 200)
        with self.Session() as db:
            logs = db.scalars(select(ActivityLog).where(ActivityLog.action_type == "login_success")).all()
            self.assertGreaterEqual(len(logs), 1)


if __name__ == "__main__":
    unittest.main()
