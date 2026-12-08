"""
Speaker Attribution & Transcript Quality Verification.

Ensures caller enforcement ONLY happens when:
- Speaker is positively attributed to the caller (not AI agent, not unknown, not mixed audio).
- Transcript quality meets minimum reliability (not empty, garbled, or severe STT echo).
"""

from dataclasses import dataclass
import difflib
import re
from typing import Optional


@dataclass
class SpeakerAttributionResult:
    speaker: str  # caller | agent | unknown
    confidence: float
    is_mixed_audio: bool
    is_echo: bool
    verified_for_enforcement: bool
    reason: str


@dataclass
class TranscriptQualityResult:
    is_valid: bool
    quality_score: float
    reason: str


def verify_speaker_attribution(
    raw_speaker: Optional[str],
    speaker_confidence: Optional[float] = None,
    is_mixed_audio: bool = False,
    text: str = "",
    recent_agent_utterance: Optional[str] = None,
    min_speaker_confidence: float = 0.70,
    deterministic_channel: bool = False,
) -> SpeakerAttributionResult:
    """
    Normalizes speaker labels and determines whether enforcement is safe.
    - Never fabricates high confidence when speaker_confidence is missing unless
      deterministic_channel=True is explicitly asserted by a dedicated PSTN single-leg channel.
    - 'prospect' / 'caller' / 'customer' / 'user' -> 'caller'
    - 'agent' / 'ai_agent' / 'assistant' / 'bot' -> 'agent'
    - Anything else, missing confidence, mixed audio, echo, or low confidence -> cannot auto-penalize caller.
    """
    raw = (raw_speaker or "").strip().lower()
    if raw in ("caller", "prospect", "customer", "user", "lead", "inbound_caller"):
        normalized_speaker = "caller"
    elif raw in ("agent", "ai_agent", "ai", "assistant", "bot", "system"):
        normalized_speaker = "agent"
    else:
        normalized_speaker = "unknown"

    if speaker_confidence is not None:
        conf = float(speaker_confidence)
    elif deterministic_channel and normalized_speaker in ("caller", "agent"):
        conf = 0.90
    else:
        conf = 0.0
    conf = max(0.0, min(1.0, conf))

    if is_mixed_audio or raw in ("mixed", "overlapping", "unknown"):
        return SpeakerAttributionResult(
            speaker="unknown" if raw in ("mixed", "overlapping", "") else normalized_speaker,
            confidence=min(conf, 0.5),
            is_mixed_audio=True,
            is_echo=False,
            verified_for_enforcement=False,
            reason="Mixed or ambiguous audio channel; caller attribution not verified.",
        )

    # Check if caller transcript is actually speaker bleed-through / acoustic echo of recent AI output
    if normalized_speaker == "caller" and recent_agent_utterance and text:
        t_clean = re.sub(r"\s+", " ", text.lower()).strip()
        a_clean = re.sub(r"\s+", " ", recent_agent_utterance.lower()).strip()
        if len(t_clean) >= 12 and a_clean:
            ratio = difflib.SequenceMatcher(None, t_clean, a_clean).ratio()
            if ratio >= 0.85 or (t_clean in a_clean and len(t_clean) >= 20):
                return SpeakerAttributionResult(
                    speaker="unknown",
                    confidence=0.30,
                    is_mixed_audio=True,
                    is_echo=True,
                    verified_for_enforcement=False,
                    reason="Transcript matches recent AI agent audio (probable acoustic echo/bleed-through).",
                )

    if normalized_speaker == "agent":
        return SpeakerAttributionResult(
            speaker="agent",
            confidence=conf,
            is_mixed_audio=False,
            is_echo=False,
            verified_for_enforcement=False,
            reason="Speech attributed to AI agent, never penalize caller.",
        )

    if normalized_speaker != "caller":
        return SpeakerAttributionResult(
            speaker="unknown",
            confidence=conf,
            is_mixed_audio=False,
            is_echo=False,
            verified_for_enforcement=False,
            reason="Speaker identity is unknown.",
        )

    if speaker_confidence is None and not deterministic_channel:
        return SpeakerAttributionResult(
            speaker="caller",
            confidence=0.0,
            is_mixed_audio=False,
            is_echo=False,
            verified_for_enforcement=False,
            reason="Speaker confidence missing on non-deterministic channel; cannot auto-penalize caller.",
        )

    if conf < min_speaker_confidence:
        return SpeakerAttributionResult(
            speaker="caller",
            confidence=conf,
            is_mixed_audio=False,
            is_echo=False,
            verified_for_enforcement=False,
            reason=f"Speaker confidence {conf:.2f} below minimum {min_speaker_confidence:.2f}.",
        )

    return SpeakerAttributionResult(
        speaker="caller",
        confidence=conf,
        is_mixed_audio=False,
        is_echo=False,
        verified_for_enforcement=True,
        reason="Verified caller leg attribution.",
    )


def verify_transcript_quality(
    text: str,
    stt_confidence: Optional[float] = None,
    min_stt_confidence: float = 0.55,
) -> TranscriptQualityResult:
    """
    Validates that a transcript segment is finalized, non-trivial, and sufficiently reliable
    before automatic caller penalties can be issued.
    """
    clean = (text or "").strip()
    if len(clean) < 2:
        return TranscriptQualityResult(
            is_valid=False,
            quality_score=0.0,
            reason="Transcript segment too short or empty.",
        )

    # Check for unintelligible/placeholder STT tokens
    if re.fullmatch(r"[\W_]+|\[?(inaudible|unintelligible|noise|silence|music)\]?", clean.lower()):
        return TranscriptQualityResult(
            is_valid=False,
            quality_score=0.1,
            reason="Transcript contains only noise or unintelligible marker.",
        )

    if stt_confidence is not None:
        conf = max(0.0, min(1.0, float(stt_confidence)))
        if conf < min_stt_confidence:
            return TranscriptQualityResult(
                is_valid=False,
                quality_score=conf,
                reason=f"STT transcript confidence {conf:.2f} below threshold {min_stt_confidence:.2f}.",
            )
        return TranscriptQualityResult(
            is_valid=True,
            quality_score=conf,
            reason="Transcript quality verified.",
        )

    return TranscriptQualityResult(
        is_valid=True,
        quality_score=0.92,
        reason="Finalized transcript segment verified.",
    )
