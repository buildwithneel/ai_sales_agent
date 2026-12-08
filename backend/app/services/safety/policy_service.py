"""
Caller Safety Policy Engine Service.

Responsibilities:
- Manage workspace-scoped CallerSafetySetting defaults.
- Verify speaker attribution & transcript quality before any caller penalty.
- Apply confidence thresholds (default 0.85).
- Deduplicate repeated STT/telephony events and continuous abusive episodes.
- Create violations, issue & expire strikes within rolling window (default 30 days).
- Enforce 1st strike warning, 2nd strike call termination + 24h block, and immediate severe threat block.
- Handle admin violation review (confirm/dismiss), strike revocation, block recalculation, and audit logging.
- Notify authorized administrators on blocks and severe threats.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import threading
import zlib
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai.safety.context_classifier import ContextClassificationResult, ContextClassifierService
from ai.safety.profanity_detector import ProfanityDetectorService
from ai.safety.speaker_attribution import verify_speaker_attribution, verify_transcript_quality
from app.db.models.business import Business
from app.db.models.caller_safety import (
    CallerBlocklist,
    CallerSafetyEvent,
    CallerSafetySetting,
    CallerSafetyStrike,
    CallerViolation,
)
from app.db.models.notification import Notification
from app.services.safety.blocklist_service import CallerBlocklistService, _ensure_aware

logger = logging.getLogger("sales_platform.caller_safety_policy")

WARNING_MESSAGES: Dict[str, str] = {
    "en": "Please keep the conversation respectful. I am happy to continue assisting you if we keep this professional.",
    "hi": "कृपया बातचीत सम्मानजनक रखें। यदि हम पेशेवर तरीके से बात करें तो मुझे आपकी मदद करने में खुशी होगी।",
    "hinglish": "Kripya baat-cheet sammanjanak rakhein. Agar hum professionally baat karein toh main aapki zaroor madad karunga.",
    "gu": "કૃપા કરીને વાતચીત આદરપૂર્વક રાખો. જો આપણે વ્યાવસાયિક રીતે વાત કરીએ તો મને તમારી મદદ કરવામાં આનંદ થશે.",
    "mr": "कृपया संवाद आदरपूर्ण ठेवा. आपण व्यावसायिकपणे बोललो तर मला तुम्हाला मदत करण्यात आनंद होईल.",
}

TERMINATION_MESSAGES: Dict[str, str] = {
    "en": "I cannot continue this call due to repeated abusive language or threats. Ending the call now.",
    "hi": "लगातार अभद्र भाषा या धमकी के कारण मैं यह कॉल जारी नहीं रख सकता। अब यह कॉल समाप्त की जा रही है।",
    "hinglish": "Lagatar abhadra bhasha ya dhamki ke kaaran main yeh call jaari nahi rakh sakta. Call samapt ki ja rahi hai.",
    "gu": "સતત અપમાનજનક ભાષા અથવા ધમકીના કારણે હું આ કૉલ ચાલુ રાખી શકતો નથી. આ કૉલ અહીં સમાપ્ત થાય છે.",
    "mr": "सतत अपमानजनक भाषा किंवा धमकीमुळे मी हा कॉल सुरू ठेवू शकत नाही. हा कॉल समाप्त होत आहे.",
}


@dataclass
class PolicyDecision:
    action: str  # none | warn | terminate_and_block | ignored
    should_terminate_call: bool = False
    warning_message: Optional[str] = None
    termination_message: Optional[str] = None
    violation_id: Optional[UUID] = None
    strike_id: Optional[UUID] = None
    strike_count: int = 0
    block_id: Optional[UUID] = None
    deduplicated: bool = False
    reason: str = ""
    classification: Optional[ContextClassificationResult] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "should_terminate_call": self.should_terminate_call,
            "warning_message": self.warning_message,
            "termination_message": self.termination_message,
            "violation_id": str(self.violation_id) if self.violation_id else None,
            "strike_id": str(self.strike_id) if self.strike_id else None,
            "strike_count": self.strike_count,
            "block_id": str(self.block_id) if self.block_id else None,
            "deduplicated": self.deduplicated,
            "reason": self.reason,
            "classification": self.classification.model_dump() if self.classification else None,
        }


class CallerSafetyPolicyService:
    """Deterministic policy enforcement engine consuming ContextClassificationResult."""

    _EVAL_STRIPE_COUNT = 512
    _EVAL_STRIPES = [threading.RLock() for _ in range(_EVAL_STRIPE_COUNT)]

    @classmethod
    def _get_caller_lock(cls, business_id: UUID, caller_key: str) -> threading.RLock:
        idx = zlib.crc32(f"{business_id}:{caller_key}".encode("utf-8")) % cls._EVAL_STRIPE_COUNT
        return cls._EVAL_STRIPES[idx]

    def __init__(self, classifier: Optional[ContextClassifierService] = None):
        self.detector = ProfanityDetectorService()
        self.classifier = classifier or ContextClassifierService(detector=self.detector, use_llm=False)

    @staticmethod
    def get_or_create_settings(db: Session, business_id: UUID) -> CallerSafetySetting:
        setting = db.scalars(
            select(CallerSafetySetting).where(CallerSafetySetting.business_id == business_id)
        ).first()
        if setting:
            return setting

        setting = CallerSafetySetting(
            business_id=business_id,
            enabled=True,
            monitor_caller=True,
            monitor_agent=True,
            supported_languages=["en", "hi", "hinglish", "gu"],
            warning_threshold=1,
            block_threshold=2,
            strike_window_days=30,
            default_block_hours=24,
            min_confidence=0.85,
            severe_threat_immediate_block=True,
        )
        db.add(setting)
        try:
            db.commit()
            db.refresh(setting)
        except IntegrityError:
            db.rollback()
            setting = db.scalars(
                select(CallerSafetySetting).where(CallerSafetySetting.business_id == business_id)
            ).first()
        return setting

    @staticmethod
    def update_settings(
        db: Session,
        business_id: UUID,
        updates: Dict[str, Any],
        actor_id: Optional[UUID] = None,
    ) -> CallerSafetySetting:
        setting = CallerSafetyPolicyService.get_or_create_settings(db, business_id)
        allowed_fields = {
            "enabled",
            "monitor_caller",
            "monitor_agent",
            "supported_languages",
            "warning_threshold",
            "block_threshold",
            "strike_window_days",
            "default_block_hours",
            "min_confidence",
            "severe_threat_immediate_block",
        }
        changed = {}
        for k, v in updates.items():
            if k in allowed_fields and v is not None:
                setattr(setting, k, v)
                changed[k] = v

        if actor_id:
            setting.updated_by = actor_id

        db.add(
            CallerSafetyEvent(
                business_id=business_id,
                actor_id=actor_id,
                event_type="settings_updated",
                details={"updated_fields": changed},
            )
        )
        db.commit()
        db.refresh(setting)
        return setting

    @staticmethod
    def expire_due_strikes(
        db: Session,
        business_id: UUID,
        caller_phone: Optional[str] = None,
        now: Optional[datetime] = None,
        commit: bool = False,
    ) -> int:
        current_time = _ensure_aware(now) or datetime.now(timezone.utc)
        stmt = select(CallerSafetyStrike).where(
            CallerSafetyStrike.business_id == business_id,
            CallerSafetyStrike.status == "active",
        )
        if caller_phone:
            stmt = stmt.where(CallerSafetyStrike.caller_phone == caller_phone)

        strikes = list(db.scalars(stmt).all())
        count = 0
        for s in strikes:
            exp = _ensure_aware(s.expires_at)
            if exp is not None and exp <= current_time:
                s.status = "expired"
                viol = db.get(CallerViolation, s.violation_id)
                if viol and viol.strike_status == "active":
                    viol.strike_status = "expired"
                db.add(
                    CallerSafetyEvent(
                        business_id=business_id,
                        call_id=s.call_id,
                        violation_id=s.violation_id,
                        caller_phone=s.caller_phone,
                        event_type="strike_expired",
                        details={"strike_id": str(s.id), "expired_at": current_time.isoformat()},
                    )
                )
                count += 1

        if count > 0:
            if commit:
                db.commit()
            else:
                db.flush()
        return count

    @classmethod
    def get_active_strikes(
        cls,
        db: Session,
        business_id: UUID,
        caller_phone: str,
        window_days: int = 30,
        now: Optional[datetime] = None,
    ) -> List[CallerSafetyStrike]:
        current_time = _ensure_aware(now) or datetime.now(timezone.utc)
        cls.expire_due_strikes(db, business_id=business_id, caller_phone=caller_phone, now=current_time)
        cutoff = current_time - timedelta(days=max(1, int(window_days)))

        strikes = list(
            db.scalars(
                select(CallerSafetyStrike).where(
                    CallerSafetyStrike.business_id == business_id,
                    CallerSafetyStrike.caller_phone == caller_phone,
                    CallerSafetyStrike.status == "active",
                )
            ).all()
        )
        active = []
        for s in strikes:
            issued = _ensure_aware(s.issued_at) or current_time
            exp = _ensure_aware(s.expires_at)
            if issued >= cutoff and (exp is None or exp > current_time):
                active.append(s)
        return active

    @staticmethod
    def _notify_workspace_admins(
        db: Session,
        business_id: UUID,
        title: str,
        message: str,
    ) -> None:
        business = db.scalars(select(Business).where(Business.id == business_id)).first()
        if business and business.owner_id:
            db.add(
                Notification(
                    user_id=business.owner_id,
                    title=title[:255],
                    message=message,
                    type="safety",
                    read=False,
                    target_path="/settings/guardrails",
                )
            )

    @staticmethod
    def _persist_violation_idempotent(
        db: Session,
        business_id: UUID,
        viol: CallerViolation,
        dedupe_key: Optional[str],
    ) -> Optional[CallerViolation]:
        """Flushes `viol` inside a savepoint; returns the winning record on duplicate `dedupe_key` races."""
        try:
            with db.begin_nested():
                db.add(viol)
                db.flush()
            return None
        except IntegrityError:
            db.rollback()
            if dedupe_key:
                existing_after = db.scalars(
                    select(CallerViolation).where(
                        CallerViolation.business_id == business_id,
                        CallerViolation.dedupe_key == dedupe_key,
                    )
                ).first()
                if existing_after:
                    return existing_after
            raise

    def evaluate_caller_utterance(
        self,
        db: Session,
        business_id: UUID,
        caller_phone: Optional[str],
        text: str,
        call_id: Optional[UUID] = None,
        lead_id: Optional[UUID] = None,
        call_session_ref: Optional[str] = None,
        raw_speaker: Optional[str] = "caller",
        speaker_confidence: Optional[float] = None,
        stt_confidence: Optional[float] = None,
        is_mixed_audio: bool = False,
        recent_agent_utterance: Optional[str] = None,
        language_hint: Optional[str] = None,
        context_window: Optional[List[Dict[str, str]]] = None,
        dedupe_key: Optional[str] = None,
        episode_key: Optional[str] = None,
        now: Optional[datetime] = None,
        deterministic_channel: bool = False,
    ) -> PolicyDecision:
        """
        Evaluates a finalized caller transcript segment and applies strike/warning/termination policy.
        Serialized per-(business_id, normalized_phone) before opening DB snapshots to eliminate
        parallel strike calculation races across threads and backends.
        """
        normalized_phone: Optional[str] = None
        if caller_phone and str(caller_phone).strip():
            try:
                normalized_phone = CallerBlocklistService.normalize_phone(caller_phone)
            except ValueError as exc:
                logger.warning(
                    "[CallerSafetyPolicy] Ignoring invalid caller_phone format during violation evaluation: %s",
                    exc,
                )
                normalized_phone = None

        caller_lock_key = normalized_phone or str(call_session_ref or call_id or "anon")
        with self._get_caller_lock(business_id, caller_lock_key):
            return self._evaluate_caller_utterance_locked(
                db=db,
                business_id=business_id,
                normalized_phone=normalized_phone,
                text=text,
                call_id=call_id,
                lead_id=lead_id,
                call_session_ref=call_session_ref,
                raw_speaker=raw_speaker,
                speaker_confidence=speaker_confidence,
                stt_confidence=stt_confidence,
                is_mixed_audio=is_mixed_audio,
                recent_agent_utterance=recent_agent_utterance,
                language_hint=language_hint,
                context_window=context_window,
                dedupe_key=dedupe_key,
                episode_key=episode_key,
                now=now,
                deterministic_channel=deterministic_channel,
            )

    def _evaluate_caller_utterance_locked(
        self,
        db: Session,
        business_id: UUID,
        normalized_phone: Optional[str],
        text: str,
        call_id: Optional[UUID] = None,
        lead_id: Optional[UUID] = None,
        call_session_ref: Optional[str] = None,
        raw_speaker: Optional[str] = "caller",
        speaker_confidence: Optional[float] = None,
        stt_confidence: Optional[float] = None,
        is_mixed_audio: bool = False,
        recent_agent_utterance: Optional[str] = None,
        language_hint: Optional[str] = None,
        context_window: Optional[List[Dict[str, str]]] = None,
        dedupe_key: Optional[str] = None,
        episode_key: Optional[str] = None,
        now: Optional[datetime] = None,
        deterministic_channel: bool = False,
    ) -> PolicyDecision:
        """
        Internal locked implementation of caller utterance evaluation.
        """
        current_time = _ensure_aware(now) or datetime.now(timezone.utc)
        settings = self.get_or_create_settings(db, business_id)

        if not settings.enabled or not settings.monitor_caller:
            return PolicyDecision(action="none", reason="Caller monitoring disabled for workspace.")

        # 1. Deduplicate exact repeated STT/telephony events
        if dedupe_key:
            existing_dup = db.scalars(
                select(CallerViolation).where(
                    CallerViolation.business_id == business_id,
                    CallerViolation.dedupe_key == dedupe_key,
                )
            ).first()
            if existing_dup:
                return PolicyDecision(
                    action="none",
                    deduplicated=True,
                    violation_id=existing_dup.id,
                    reason=f"Duplicate event '{dedupe_key}' ignored.",
                )

        # 2. Verify speaker attribution & transcript quality BEFORE enforcement
        spk_attr = verify_speaker_attribution(
            raw_speaker=raw_speaker,
            speaker_confidence=speaker_confidence,
            is_mixed_audio=is_mixed_audio,
            text=text,
            recent_agent_utterance=recent_agent_utterance,
            deterministic_channel=deterministic_channel,
        )
        if not spk_attr.verified_for_enforcement:
            return PolicyDecision(
                action="ignored",
                reason=spk_attr.reason,
            )

        qual = verify_transcript_quality(text=text, stt_confidence=stt_confidence)
        if not qual.is_valid:
            return PolicyDecision(
                action="ignored",
                reason=qual.reason,
            )

        # 3. Run candidate detection + context-aware classification
        classification, cand = self.classifier.classify(
            text=text,
            speaker="caller",
            language_hint=language_hint,
            context_window=context_window,
        )
        if classification.speaker != "caller":
            return PolicyDecision(
                action="ignored",
                classification=classification,
                reason=f"Classified speaker '{classification.speaker}' is not a verified caller.",
            )

        # Check language enablement in workspace settings
        enabled_langs = {str(l).lower() for l in (settings.supported_languages or ["en", "hi", "hinglish", "gu"])}
        if classification.language not in enabled_langs:
            return PolicyDecision(
                action="none",
                classification=classification,
                reason=f"Language '{classification.language}' monitoring disabled in workspace settings.",
            )

        # 5. High-precision gate: non-actionable categories MUST NOT create strikes
        if classification.category in (
            "non_abusive",
            "casual_profanity",
            "positive_emphasis",
            "quoted_speech",
            "reported_abuse",
            "negated_abuse",
            "ambiguous",
        ):
            return PolicyDecision(
                action="none",
                classification=classification,
                reason=f"Category '{classification.category}' is non-penalized.",
            )

        if not classification.is_targeted and classification.category != "credible_threat":
            return PolicyDecision(
                action="none",
                classification=classification,
                reason="Utterance is not targeted at the agent.",
            )

        if classification.severity not in ("high", "critical"):
            return PolicyDecision(
                action="none",
                classification=classification,
                reason=f"Severity '{classification.severity}' does not meet high/critical enforcement threshold.",
            )

        if classification.confidence < float(settings.min_confidence):
            return PolicyDecision(
                action="ignored",
                classification=classification,
                reason=(
                    f"Classification confidence {classification.confidence:.2f} below "
                    f"threshold {float(settings.min_confidence):.2f}."
                ),
            )

        # Acquire per-business row lock on PostgreSQL to serialize concurrent strike/block updates.
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.scalars(
                select(CallerSafetySetting)
                .where(CallerSafetySetting.business_id == business_id)
                .with_for_update()
            ).first()

        # Re-check exact event dedupe and continuous episode dedupe inside transaction lock.
        if dedupe_key:
            existing_dup = db.scalars(
                select(CallerViolation).where(
                    CallerViolation.business_id == business_id,
                    CallerViolation.dedupe_key == dedupe_key,
                )
            ).first()
            if existing_dup:
                return PolicyDecision(
                    action="none",
                    deduplicated=True,
                    violation_id=existing_dup.id,
                    classification=classification,
                    reason=f"Duplicate event '{dedupe_key}' ignored.",
                )

        # 6. Continuous episode deduplication (repeated words in 1 abusive episode -> 1 strike)
        if episode_key:
            existing_ep = db.scalars(
                select(CallerViolation).where(
                    CallerViolation.business_id == business_id,
                    CallerViolation.episode_key == episode_key,
                    CallerViolation.strike_status == "active",
                )
            ).first()
            if existing_ep:
                return PolicyDecision(
                    action="none",
                    deduplicated=True,
                    violation_id=existing_ep.id,
                    classification=classification,
                    reason="Continuous abusive episode already recorded under an active strike.",
                )

        is_severe_threat = (
            classification.category == "credible_threat"
            and classification.severity == "critical"
        )

        if not normalized_phone:
            # Record violation for audit even if browser mic test has no phone number, without creating a phone block
            viol = CallerViolation(
                business_id=business_id,
                call_id=call_id,
                lead_id=lead_id,
                call_session_ref=call_session_ref,
                caller_phone=None,
                speaker="caller",
                speaker_confidence=spk_attr.confidence,
                incident_type="caller_violation",
                language=classification.language,
                category=classification.category,
                target=classification.target,
                severity=classification.severity,
                confidence=classification.confidence,
                is_quoted=classification.is_quoted,
                is_negated=classification.is_negated,
                is_targeted=classification.is_targeted,
                matched_terms=classification.matched_terms,
                transcript_excerpt=text[:1000],
                normalized_excerpt=cand.normalized_text[:1000],
                context_window=(context_window or [])[-3:],
                evidence=classification.explanation or classification.evidence,
                recommended_action=classification.recommended_action,
                enforcement_action="warning_issued" if not is_severe_threat else "call_terminated_and_blocked",
                strike_status="none",
                review_status="pending",
                dedupe_key=dedupe_key,
                episode_key=episode_key,
                created_at=current_time,
            )
            existing_race = self._persist_violation_idempotent(db, business_id, viol, dedupe_key)
            if existing_race is not None:
                return PolicyDecision(
                    action="none",
                    deduplicated=True,
                    violation_id=existing_race.id,
                    classification=classification,
                    reason=f"Duplicate event '{dedupe_key}' ignored after concurrent race.",
                )

            try:
                db.commit()
                db.refresh(viol)
            except Exception:
                db.rollback()
                raise

            if is_severe_threat and settings.severe_threat_immediate_block:
                return PolicyDecision(
                    action="terminate_and_block",
                    should_terminate_call=True,
                    termination_message=TERMINATION_MESSAGES.get(classification.language, TERMINATION_MESSAGES["en"]),
                    violation_id=viol.id,
                    classification=classification,
                    reason="Credible threat detected (no caller phone attached to session).",
                )
            return PolicyDecision(
                action="warn",
                warning_message=WARNING_MESSAGES.get(classification.language, WARNING_MESSAGES["en"]),
                violation_id=viol.id,
                classification=classification,
                reason="Warning issued (no caller phone attached to session).",
            )

        # 7. Transaction-safe strike & block evaluation
        active_strikes = self.get_active_strikes(
            db,
            business_id=business_id,
            caller_phone=normalized_phone,
            window_days=settings.strike_window_days,
            now=current_time,
        )
        new_strike_num = len(active_strikes) + 1
        should_block = (
            (is_severe_threat and bool(settings.severe_threat_immediate_block))
            or (new_strike_num >= int(settings.block_threshold))
        )
        should_warn = (not should_block) and (new_strike_num >= int(settings.warning_threshold))

        if should_block:
            enforcement_action = "call_terminated_and_blocked"
        elif should_warn:
            enforcement_action = "warning_issued"
        else:
            enforcement_action = "strike_recorded"

        viol = CallerViolation(
            business_id=business_id,
            call_id=call_id,
            lead_id=lead_id,
            call_session_ref=call_session_ref,
            caller_phone=normalized_phone,
            speaker="caller",
            speaker_confidence=spk_attr.confidence,
            incident_type="caller_violation",
            language=classification.language,
            category=classification.category,
            target=classification.target,
            severity=classification.severity,
            confidence=classification.confidence,
            is_quoted=classification.is_quoted,
            is_negated=classification.is_negated,
            is_targeted=classification.is_targeted,
            matched_terms=classification.matched_terms,
            transcript_excerpt=text[:1000],
            normalized_excerpt=cand.normalized_text[:1000],
            context_window=(context_window or [])[-3:],
            evidence=classification.explanation or classification.evidence,
            recommended_action=classification.recommended_action,
            enforcement_action=enforcement_action,
            strike_status="active",
            review_status="pending",
            dedupe_key=dedupe_key,
            episode_key=episode_key,
            created_at=current_time,
        )

        # Protect against concurrent duplicate webhook deliveries via SAVEPOINT
        existing_race = self._persist_violation_idempotent(db, business_id, viol, dedupe_key)
        if existing_race is not None:
            return PolicyDecision(
                action="none",
                deduplicated=True,
                violation_id=existing_race.id,
                classification=classification,
                reason=f"Duplicate event '{dedupe_key}' ignored after concurrent race.",
            )

        try:
            strike_expires = current_time + timedelta(days=max(1, int(settings.strike_window_days)))
            strike = CallerSafetyStrike(
                business_id=business_id,
                violation_id=viol.id,
                caller_phone=normalized_phone,
                call_id=call_id,
                strike_number=new_strike_num,
                severity=classification.severity,
                status="active",
                issued_at=current_time,
                expires_at=strike_expires,
                created_at=current_time,
            )
            db.add(strike)
            db.flush()

            db.add(
                CallerSafetyEvent(
                    business_id=business_id,
                    call_id=call_id,
                    violation_id=viol.id,
                    caller_phone=normalized_phone,
                    event_type="strike_recorded",
                    details={
                        "strike_id": str(strike.id),
                        "strike_number": new_strike_num,
                        "category": classification.category,
                        "severity": classification.severity,
                        "confidence": classification.confidence,
                    },
                    created_at=current_time,
                )
            )

            block_id: Optional[UUID] = None
            if should_block:
                block_source = "severe_threat" if is_severe_threat else "automatic"
                block_reason = (
                    f"Immediate temporary block pending admin review due to credible severe threat ({classification.category})."
                    if is_severe_threat
                    else f"Exceeded strike threshold ({new_strike_num}/{settings.block_threshold}) within {settings.strike_window_days}-day rolling window."
                )
                # Automatic enforcement ALWAYS creates a temporary block; permanent blocks are admin-only.
                blk = CallerBlocklistService.add_block(
                    db=db,
                    business_id=business_id,
                    caller_phone=normalized_phone,
                    reason=block_reason,
                    source=block_source,
                    block_type="temporary",
                    duration_hours=int(settings.default_block_hours),
                    violation_id=viol.id,
                    now=current_time,
                    commit=False,
                )
                block_id = blk.id
                db.add(
                    CallerSafetyEvent(
                        business_id=business_id,
                        call_id=call_id,
                        violation_id=viol.id,
                        block_id=blk.id,
                        caller_phone=normalized_phone,
                        event_type="call_terminated",
                        details={"reason": block_reason, "severe_threat": is_severe_threat},
                        created_at=current_time,
                    )
                )
                self._notify_workspace_admins(
                    db=db,
                    business_id=business_id,
                    title=(
                        "URGENT: Severe Threat Caller Blocked"
                        if is_severe_threat
                        else "Caller Safety Block Triggered"
                    ),
                    message=(
                        f"Caller {normalized_phone} was blocked for {settings.default_block_hours}h "
                        f"due to {classification.category} (Strike #{new_strike_num}). Immediate review recommended."
                    ),
                )
                db.commit()
                return PolicyDecision(
                    action="terminate_and_block",
                    should_terminate_call=True,
                    termination_message=TERMINATION_MESSAGES.get(
                        classification.language, TERMINATION_MESSAGES["en"]
                    ),
                    violation_id=viol.id,
                    strike_id=strike.id,
                    strike_count=new_strike_num,
                    block_id=block_id,
                    reason=block_reason,
                    classification=classification,
                )

            if should_warn:
                db.add(
                    CallerSafetyEvent(
                        business_id=business_id,
                        call_id=call_id,
                        violation_id=viol.id,
                        caller_phone=normalized_phone,
                        event_type="warning_issued",
                        details={"strike_number": new_strike_num, "language": classification.language},
                        created_at=current_time,
                    )
                )
                db.commit()
                return PolicyDecision(
                    action="warn",
                    should_terminate_call=False,
                    warning_message=WARNING_MESSAGES.get(
                        classification.language, WARNING_MESSAGES["en"]
                    ),
                    violation_id=viol.id,
                    strike_id=strike.id,
                    strike_count=new_strike_num,
                    reason=f"Strike #{new_strike_num} recorded; warning issued to caller.",
                    classification=classification,
                )

            db.commit()
            return PolicyDecision(
                action="none",
                should_terminate_call=False,
                violation_id=viol.id,
                strike_id=strike.id,
                strike_count=new_strike_num,
                reason=f"Strike #{new_strike_num} recorded below warning threshold ({settings.warning_threshold}).",
                classification=classification,
            )
        except Exception:
            db.rollback()
            raise

    def review_violation(
        self,
        db: Session,
        business_id: UUID,
        violation_id: UUID,
        decision: str,
        review_reason: str,
        actor_id: UUID,
        now: Optional[datetime] = None,
    ) -> Optional[CallerViolation]:
        """
        Admin review for a violation ('confirmed' or 'dismissed').
        Dismissed false positives revoke their associated strike and recalculate active blocks.
        """
        clean_decision = (decision or "").strip().lower()
        if clean_decision not in ("confirmed", "dismissed"):
            raise ValueError("Review decision must be 'confirmed' or 'dismissed'.")

        clean_reason = (review_reason or "").strip()
        if not clean_reason:
            raise ValueError("A review_reason is required.")

        current_time = _ensure_aware(now) or datetime.now(timezone.utc)
        viol = db.scalars(
            select(CallerViolation).where(
                CallerViolation.id == violation_id,
                CallerViolation.business_id == business_id,
            )
        ).first()
        if not viol:
            return None

        try:
            viol.review_status = clean_decision
            viol.reviewed_by = actor_id
            viol.reviewed_at = current_time
            viol.review_reason = clean_reason

            if clean_decision == "confirmed":
                db.add(
                    CallerSafetyEvent(
                        business_id=business_id,
                        call_id=viol.call_id,
                        violation_id=viol.id,
                        actor_id=actor_id,
                        caller_phone=viol.caller_phone,
                        event_type="violation_confirmed",
                        details={"review_reason": clean_reason},
                        created_at=current_time,
                    )
                )
                db.commit()
                db.refresh(viol)
                return viol

            # Dismissed false positive: revoke strike + recalculate automatic block decision atomically
            strike = db.scalars(
                select(CallerSafetyStrike).where(
                    CallerSafetyStrike.violation_id == viol.id,
                    CallerSafetyStrike.business_id == business_id,
                )
            ).first()
            if strike and strike.status == "active":
                strike.status = "revoked"
                strike.revoked_at = current_time
                strike.revoked_by = actor_id
                strike.revoke_reason = clean_reason
                db.add(
                    CallerSafetyEvent(
                        business_id=business_id,
                        call_id=viol.call_id,
                        violation_id=viol.id,
                        actor_id=actor_id,
                        caller_phone=viol.caller_phone,
                        event_type="strike_revoked",
                        details={"strike_id": str(strike.id), "reason": clean_reason},
                        created_at=current_time,
                    )
                )

            if viol.strike_status == "active":
                viol.strike_status = "revoked"

            db.add(
                CallerSafetyEvent(
                    business_id=business_id,
                    call_id=viol.call_id,
                    violation_id=viol.id,
                    actor_id=actor_id,
                    caller_phone=viol.caller_phone,
                    event_type="violation_dismissed",
                    details={"review_reason": clean_reason},
                    created_at=current_time,
                )
            )
            db.flush()

            # Recalculate block decision if caller currently has an active automatic/severe_threat block
            if viol.caller_phone:
                settings = self.get_or_create_settings(db, business_id)
                remaining_active = self.get_active_strikes(
                    db,
                    business_id=business_id,
                    caller_phone=viol.caller_phone,
                    window_days=settings.strike_window_days,
                    now=current_time,
                )
                active_block = CallerBlocklistService.get_active_block(
                    db,
                    business_id=business_id,
                    caller_phone=viol.caller_phone,
                    now=current_time,
                    commit=False,
                )
                if active_block and active_block.source in ("automatic", "severe_threat"):
                    still_meets_strike_threshold = len(remaining_active) >= int(settings.block_threshold)
                    other_severe_threat = (
                        active_block.source == "severe_threat"
                        and active_block.violation_id != viol.id
                    )
                    should_stay_blocked = still_meets_strike_threshold or other_severe_threat
                    if not should_stay_blocked:
                        CallerBlocklistService.revoke_block(
                            db=db,
                            business_id=business_id,
                            block_id=active_block.id,
                            actor_id=actor_id,
                            revoke_reason=f"Recalculated after false-positive dismissal: {clean_reason}",
                            now=current_time,
                            commit=False,
                        )

            db.commit()
            db.refresh(viol)
            return viol
        except Exception:
            db.rollback()
            raise
