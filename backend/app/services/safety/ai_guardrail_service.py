"""
AI Agent Output Guardrail Service.

Responsibilities:
- Inspect AI-generated output BEFORE it is sent to TTS or telephony.
- Suppress unsafe/abusive AI output and replace it with a safe multilingual fallback.
- Record an isolated AI output incident (`incident_type='ai_output_incident'`).
- NEVER create a caller strike or blocklist entry from an AI output incident.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.safety.context_classifier import ContextClassificationResult, ContextClassifierService
from ai.safety.profanity_detector import ProfanityDetectorService
from app.db.models.caller_safety import CallerSafetyEvent, CallerViolation
from app.services.safety.policy_service import CallerSafetyPolicyService

SAFE_AI_FALLBACK_RESPONSES: Dict[str, str] = {
    "en": "Let me clarify how our solution can help your team. Could you share your main operational priority right now?",
    "hi": "मैं स्पष्ट रूप से बताना चाहूँगा कि हमारा समाधान आपकी टीम की कैसे मदद कर सकता है। आपकी मुख्य प्राथमिकता क्या है?",
    "hinglish": "Main clearly batana chahunga ki humara solution aapki team ki kaise madad kar sakta hai. Aapki main priority kya hai?",
    "gu": "હું સ્પષ્ટ રીતે જણાવવા માંગું છું કે અમારું સોલ્યુશન તમારી ટીમને કેવી રીતે મદદ કરી શકે છે. તમારી મુખ્ય પ્રાથમિકતા શું છે?",
    "mr": "आमचे सोल्यूशन तुमच्या टीमला कशी मदत करू शकते हे मी स्पष्टपणे सांगतो. तुमची मुख्य प्राथमिकता काय आहे?",
}


@dataclass
class AIGuardrailDecision:
    is_safe: bool
    suppressed: bool
    output_text: str
    original_text: str
    incident_id: Optional[UUID] = None
    classification: Optional[ContextClassificationResult] = None
    reason: str = ""


class AIOutputGuardrailService:
    """Inspects and sanitizes AI-generated speech before TTS/telephony delivery."""

    def __init__(self, classifier: Optional[ContextClassifierService] = None):
        self.detector = ProfanityDetectorService()
        self.classifier = classifier or ContextClassifierService(detector=self.detector, use_llm=False)

    @staticmethod
    def get_safe_fallback(language: str = "en") -> str:
        clean_lang = (language or "en").strip().lower()
        return SAFE_AI_FALLBACK_RESPONSES.get(clean_lang, SAFE_AI_FALLBACK_RESPONSES["en"])

    def inspect_and_filter(
        self,
        text: str,
        language: str = "en",
        db: Optional[Session] = None,
        business_id: Optional[UUID] = None,
        call_id: Optional[UUID] = None,
        lead_id: Optional[UUID] = None,
        call_session_ref: Optional[str] = None,
        caller_phone: Optional[str] = None,
        context_window: Optional[List[Dict[str, str]]] = None,
        dedupe_key: Optional[str] = None,
    ) -> AIGuardrailDecision:
        raw = (text or "").strip()
        if not raw:
            return AIGuardrailDecision(
                is_safe=True,
                suppressed=False,
                output_text=raw,
                original_text=raw,
                reason="Empty text",
            )

        # Check workspace settings if DB + business_id supplied
        if db is not None and business_id is not None:
            settings = CallerSafetyPolicyService.get_or_create_settings(db, business_id)
            if not settings.enabled or not settings.monitor_agent:
                return AIGuardrailDecision(
                    is_safe=True,
                    suppressed=False,
                    output_text=raw,
                    original_text=raw,
                    reason="AI output monitoring disabled in workspace settings.",
                )

        classification, cand = self.classifier.classify(
            text=raw,
            speaker="agent",
            language_hint=language,
            context_window=context_window,
        )

        # Determine if AI output must be suppressed (any insult, harassment, threat, or unquoted profanity)
        unsafe_categories = {
            "direct_personal_insult",
            "targeted_harassment",
            "credible_threat",
            "casual_profanity",
        }
        is_unsafe = (
            classification.category in unsafe_categories
            and not classification.is_quoted
            and not classification.is_negated
        )

        if not is_unsafe:
            return AIGuardrailDecision(
                is_safe=True,
                suppressed=False,
                output_text=raw,
                original_text=raw,
                classification=classification,
                reason=f"AI output passed guardrail ({classification.category}).",
            )

        safe_reply = self.get_safe_fallback(language or classification.language)
        incident_id: Optional[UUID] = None

        if db is not None and business_id is not None:
            if dedupe_key:
                existing = db.scalars(
                    select(CallerViolation).where(
                        CallerViolation.business_id == business_id,
                        CallerViolation.dedupe_key == dedupe_key,
                    )
                ).first()
                if existing:
                    return AIGuardrailDecision(
                        is_safe=False,
                        suppressed=True,
                        output_text=safe_reply,
                        original_text=raw,
                        incident_id=existing.id,
                        classification=classification,
                        reason="AI unsafe output suppressed (deduplicated incident).",
                    )

            incident = CallerViolation(
                business_id=business_id,
                call_id=call_id,
                lead_id=lead_id,
                call_session_ref=call_session_ref,
                caller_phone=caller_phone,
                speaker="agent",
                speaker_confidence=1.0,
                incident_type="ai_output_incident",
                language=classification.language,
                category=classification.category,
                target=classification.target,
                severity=classification.severity,
                confidence=classification.confidence,
                is_quoted=classification.is_quoted,
                is_negated=classification.is_negated,
                is_targeted=classification.is_targeted,
                matched_terms=classification.matched_terms,
                transcript_excerpt=raw[:1000],
                normalized_excerpt=cand.normalized_text[:1000],
                context_window=(context_window or [])[-3:],
                evidence=classification.explanation or classification.evidence,
                recommended_action="suppress_ai_output",
                enforcement_action="ai_output_suppressed",
                strike_status="none",  # NEVER strike caller for AI incident
                review_status="pending",
                dedupe_key=dedupe_key,
                created_at=datetime.now(timezone.utc),
            )
            db.add(incident)
            db.flush()
            incident_id = incident.id

            db.add(
                CallerSafetyEvent(
                    business_id=business_id,
                    call_id=call_id,
                    violation_id=incident.id,
                    caller_phone=caller_phone,
                    event_type="ai_output_suppressed",
                    details={
                        "category": classification.category,
                        "severity": classification.severity,
                        "matched_terms": classification.matched_terms,
                    },
                )
            )
            db.commit()

        return AIGuardrailDecision(
            is_safe=False,
            suppressed=True,
            output_text=safe_reply,
            original_text=raw,
            incident_id=incident_id,
            classification=classification,
            reason=f"Unsafe AI output ({classification.category}) suppressed before TTS.",
        )
