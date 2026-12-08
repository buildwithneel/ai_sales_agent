"""Database foundation tests: Caller Safety SQLAlchemy models, relationships, constraints, tenant isolation, and Alembic migrations."""

import os
import sys
import uuid
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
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
    Call,
    CallerBlocklist,
    CallerSafetyEvent,
    CallerSafetySetting,
    CallerSafetyStrike,
    CallerViolation,
    Lead,
    Profile,
)


class TestCallerSafetyDatabaseFoundation(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_safety.db")
        self.db_url = f"sqlite:///{self.db_path}"
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        with self.Session() as db:
            owner_id = uuid.uuid4()
            owner_b_id = uuid.uuid4()
            business_id = uuid.uuid4()
            business_b_id = uuid.uuid4()
            lead_id = uuid.uuid4()
            call_id = uuid.uuid4()

            db.add_all([
                Profile(id=owner_id, email="owner@safety.test", role="admin"),
                Profile(id=owner_b_id, email="ownerb@safety.test", role="admin"),
                Business(id=business_id, owner_id=owner_id, name="Safety Corp A"),
                Business(id=business_b_id, owner_id=owner_b_id, name="Safety Corp B"),
                Lead(id=lead_id, business_id=business_id, company_name="Prospect Co", contact_phone="+919876543210"),
                Call(id=call_id, lead_id=lead_id, status="in_progress", language="en"),
            ])
            db.commit()
            self.owner_id = owner_id
            self.owner_b_id = owner_b_id
            self.business_id = business_id
            self.business_b_id = business_b_id
            self.lead_id = lead_id
            self.call_id = call_id

    def tearDown(self):
        self.engine.dispose()
        self.tmpdir.cleanup()

    def test_tables_and_indexes_exist(self):
        insp = inspect(self.engine)
        tables = set(insp.get_table_names())
        for expected in (
            "caller_safety_settings",
            "caller_violations",
            "caller_safety_strikes",
            "caller_blocklist",
            "caller_safety_events",
        ):
            self.assertIn(expected, tables)

        strike_indexes = {idx["name"] for idx in insp.get_indexes("caller_safety_strikes")}
        self.assertIn("ix_caller_safety_strikes_biz_phone_status", strike_indexes)
        self.assertIn("ix_caller_safety_strikes_biz_phone_issued", strike_indexes)
        self.assertIn("ix_caller_safety_strikes_biz_created", strike_indexes)

        block_indexes = {idx["name"] for idx in insp.get_indexes("caller_blocklist")}
        self.assertIn("ix_caller_blocklist_biz_phone_status", block_indexes)
        self.assertIn("ix_caller_blocklist_biz_status_created", block_indexes)
        self.assertIn("ix_caller_blocklist_biz_created", block_indexes)
        self.assertIn("uq_caller_blocklist_active_phone", block_indexes)

        violation_indexes = {idx["name"] for idx in insp.get_indexes("caller_violations")}
        self.assertIn("ix_caller_violations_biz_created", violation_indexes)
        self.assertIn("ix_caller_violations_biz_call", violation_indexes)

        event_indexes = {idx["name"] for idx in insp.get_indexes("caller_safety_events")}
        self.assertIn("ix_caller_safety_events_biz_created", event_indexes)
        self.assertIn("ix_caller_safety_events_biz_call", event_indexes)

    def test_model_creation_defaults_relationships_and_e164_normalization(self):
        with self.Session() as db:
            setting = CallerSafetySetting(business_id=self.business_id, updated_by=self.owner_id)
            db.add(setting)
            db.flush()

            self.assertTrue(setting.monitor_caller)
            self.assertTrue(setting.monitor_agent)
            self.assertEqual(setting.supported_languages, ["en", "hi", "hinglish", "gu"])
            self.assertEqual(setting.warning_threshold, 1)
            self.assertEqual(setting.block_threshold, 2)
            self.assertEqual(setting.strike_window_days, 30)
            self.assertEqual(setting.default_block_hours, 24)
            self.assertEqual(setting.min_confidence, 0.85)
            self.assertTrue(setting.severe_threat_immediate_block)
            self.assertEqual(setting.business.name, "Safety Corp A")
            self.assertEqual(setting.updated_by_user.email, "owner@safety.test")

            v = CallerViolation(
                business_id=self.business_id,
                call_id=self.call_id,
                lead_id=self.lead_id,
                caller_phone="098765-43210",
                speaker="caller",
                language="en",
                category="direct_personal_insult",
                severity="high",
                confidence=0.92,
                is_targeted=True,
                matched_terms=["idiot"],
                transcript_excerpt="You are an idiot",
            )
            db.add(v)
            db.flush()
            self.assertEqual(v.caller_phone, "+919876543210")
            self.assertEqual(v.call.id, self.call_id)
            self.assertEqual(v.lead.id, self.lead_id)

            exp = datetime.now(timezone.utc) + timedelta(days=30)
            strike = CallerSafetyStrike(
                business_id=self.business_id,
                violation_id=v.id,
                caller_phone="9876543210",
                call_id=self.call_id,
                strike_number=1,
                severity="high",
                status="active",
                expires_at=exp,
            )
            db.add(strike)
            db.flush()
            self.assertEqual(strike.caller_phone, "+919876543210")
            self.assertEqual(v.strike.id, strike.id)
            self.assertEqual(strike.violation.id, v.id)
            self.assertIsNotNone(strike.expires_at)

            blk = CallerBlocklist(
                business_id=self.business_id,
                caller_phone="+91 98765 43210",
                block_type="temporary",
                status="active",
                source="automatic",
                reason="Test expiry field",
                violation_id=v.id,
                created_by=self.owner_id,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            db.add(blk)
            db.flush()
            self.assertEqual(blk.caller_phone, "+919876543210")
            self.assertIsNotNone(blk.expires_at)

            ev = CallerSafetyEvent(
                business_id=self.business_id,
                call_id=self.call_id,
                violation_id=v.id,
                block_id=blk.id,
                actor_id=self.owner_id,
                caller_phone="9876543210",
                event_type="caller_blocked",
                details={"hours": 24},
            )
            db.add(ev)
            db.commit()
            self.assertEqual(ev.caller_phone, "+919876543210")
            self.assertEqual(ev.block.id, blk.id)

            with self.assertRaises(ValueError):
                CallerBlocklist(
                    business_id=self.business_id,
                    caller_phone="invalid-phone",
                    reason="Bad",
                )

    def test_unique_violation_id_and_dedupe_key(self):
        with self.Session() as db:
            v = CallerViolation(
                business_id=self.business_id,
                caller_phone="+919876543210",
                speaker="caller",
                language="en",
                category="direct_personal_insult",
                severity="high",
                confidence=0.95,
                is_targeted=True,
                matched_terms=["idiot"],
                transcript_excerpt="You are an idiot",
                dedupe_key="twilio:CA123:1",
            )
            db.add(v)
            db.flush()

            v_dup = CallerViolation(
                business_id=self.business_id,
                caller_phone="+919876543210",
                speaker="caller",
                language="en",
                category="direct_personal_insult",
                severity="high",
                confidence=0.95,
                is_targeted=True,
                matched_terms=["idiot"],
                transcript_excerpt="You are an idiot",
                dedupe_key="twilio:CA123:1",
            )
            db.add(v_dup)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            v2 = CallerViolation(
                business_id=self.business_id,
                caller_phone="+919876543210",
                speaker="caller",
                language="en",
                category="direct_personal_insult",
                severity="high",
                confidence=0.95,
                is_targeted=True,
                matched_terms=["idiot"],
                transcript_excerpt="You are an idiot",
            )
            db.add(v2)
            db.flush()

            s1 = CallerSafetyStrike(
                business_id=self.business_id,
                violation_id=v2.id,
                caller_phone="+919876543210",
                strike_number=1,
                severity="high",
                status="active",
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
            db.add(s1)
            db.commit()

            s2 = CallerSafetyStrike(
                business_id=self.business_id,
                violation_id=v2.id,
                caller_phone="+919876543210",
                strike_number=2,
                severity="high",
                status="active",
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
            db.add(s2)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_blocklist_uniqueness_and_tenant_isolation(self):
        with self.Session() as db:
            b1 = CallerBlocklist(
                business_id=self.business_id,
                caller_phone="+919876543210",
                block_type="temporary",
                status="active",
                source="automatic",
                reason="Repeated personal abuse",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            db.add(b1)
            db.commit()

            b2 = CallerBlocklist(
                business_id=self.business_id,
                caller_phone="+919876543210",
                block_type="temporary",
                status="active",
                source="manual",
                reason="Duplicate active",
            )
            db.add(b2)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            b_other_tenant = CallerBlocklist(
                business_id=self.business_b_id,
                caller_phone="+919876543210",
                block_type="temporary",
                status="active",
                source="manual",
                reason="Tenant B independent block",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            db.add(b_other_tenant)
            db.commit()

            tenant_a_blocks = list(
                db.scalars(
                    select(CallerBlocklist).where(CallerBlocklist.business_id == self.business_id)
                ).all()
            )
            self.assertEqual(len(tenant_a_blocks), 1)
            self.assertEqual(tenant_a_blocks[0].business_id, self.business_id)

            b1_ref = db.get(CallerBlocklist, b1.id)
            b1_ref.status = "revoked"
            b1_ref.revoked_at = datetime.now(timezone.utc)
            b1_ref.revoke_reason = "Appeal accepted"
            db.commit()

            b3 = CallerBlocklist(
                business_id=self.business_id,
                caller_phone="+919876543210",
                block_type="permanent",
                status="active",
                source="manual",
                reason="Re-blocked",
                expires_at=None,
            )
            db.add(b3)
            db.commit()
            self.assertIsNone(b3.expires_at)

    def test_dismissed_violation_revokes_strike_and_preserves_audit_history(self):
        with self.Session() as db:
            v = CallerViolation(
                business_id=self.business_id,
                caller_phone="+919876543210",
                speaker="caller",
                language="en",
                category="direct_personal_insult",
                severity="high",
                confidence=0.90,
                is_targeted=True,
                matched_terms=["idiot"],
                transcript_excerpt="You are an idiot",
                strike_status="active",
            )
            db.add(v)
            db.flush()

            s = CallerSafetyStrike(
                business_id=self.business_id,
                violation_id=v.id,
                caller_phone="+919876543210",
                strike_number=1,
                severity="high",
                status="active",
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
            ev1 = CallerSafetyEvent(
                business_id=self.business_id,
                violation_id=v.id,
                caller_phone="+919876543210",
                event_type="strike_recorded",
            )
            db.add_all([s, ev1])
            db.commit()

            v.review_status = "dismissed"
            v.strike_status = "revoked"
            v.reviewed_by = self.owner_id
            v.reviewed_at = datetime.now(timezone.utc)
            v.review_reason = "False positive"
            s.status = "revoked"
            s.revoked_at = datetime.now(timezone.utc)
            s.revoked_by = self.owner_id
            s.revoke_reason = "False positive"
            ev2 = CallerSafetyEvent(
                business_id=self.business_id,
                violation_id=v.id,
                caller_phone="+919876543210",
                actor_id=self.owner_id,
                event_type="strike_revoked",
            )
            db.add(ev2)
            db.commit()

            events = list(
                db.scalars(
                    select(CallerSafetyEvent).where(CallerSafetyEvent.violation_id == v.id)
                ).all()
            )
            self.assertEqual({e.event_type for e in events}, {"strike_recorded", "strike_revoked"})
            self.assertEqual(db.get(CallerSafetyStrike, s.id).status, "revoked")

    def test_alembic_upgrade_and_downgrade(self):
        alembic_db_path = os.path.join(self.tmpdir.name, "alembic_test.db")
        alembic_url = f"sqlite:///{alembic_db_path}"
        alembic_engine = create_engine(alembic_url)

        Profile.__table__.create(alembic_engine)
        Business.__table__.create(alembic_engine)
        Lead.__table__.create(alembic_engine)
        Call.__table__.create(alembic_engine)

        cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
        cfg.set_main_option("sqlalchemy.url", alembic_url)

        old_env = os.environ.get("ALEMBIC_DATABASE_URL")
        os.environ["ALEMBIC_DATABASE_URL"] = alembic_url
        try:
            command.upgrade(cfg, "head")
            insp = inspect(alembic_engine)
            for table in (
                "caller_safety_settings",
                "caller_violations",
                "caller_safety_strikes",
                "caller_blocklist",
                "caller_safety_events",
            ):
                self.assertIn(table, insp.get_table_names())

            command.downgrade(cfg, "base")
            insp2 = inspect(alembic_engine)
            self.assertNotIn("caller_safety_settings", insp2.get_table_names())
            self.assertIn("businesses", insp2.get_table_names())
        finally:
            if old_env is None:
                os.environ.pop("ALEMBIC_DATABASE_URL", None)
            else:
                os.environ["ALEMBIC_DATABASE_URL"] = old_env
            alembic_engine.dispose()


if __name__ == "__main__":
    unittest.main()
