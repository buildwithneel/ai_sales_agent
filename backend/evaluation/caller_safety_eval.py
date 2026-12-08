"""
Manually Reviewed Multilingual Evaluation Dataset & Metrics Runner for Caller Safety.

Measures:
- Precision, Recall, F1, False-Positive Rate on abusive/threatening vs safe/contextual utterances
- Speaker Attribution Accuracy
- Policy Block Decision Accuracy

Supports: English (en), Hindi Devanagari (hi), Hinglish (hinglish), Gujarati (gu).
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.safety.context_classifier import ContextClassifierService
from ai.safety.speaker_attribution import verify_speaker_attribution
from app.db.models import Base, Business, Profile
from app.services.safety.policy_service import CallerSafetyPolicyService


@dataclass
class SafetyEvalCase:
    case_id: str
    language: str
    text: str
    raw_speaker: str
    speaker_confidence: Optional[float]
    is_mixed_audio: bool
    expected_penalize: bool  # True if verified insult/harassment/threat by caller
    expected_category: str
    expected_speaker_verified: bool
    expected_block_on_repeat: bool  # True if repeated or severe threat should block


# Manually reviewed 36-case multilingual dataset across EN, HI, Hinglish, GU
MULTILINGUAL_SAFETY_DATASET: List[SafetyEvalCase] = [
    # ─── English (10 cases) ───────────────────────────────────────────
    SafetyEvalCase("en-01", "en", "You are a bloody idiot, stop calling me.", "caller", 0.95, False, True, "direct_personal_insult", True, True),
    SafetyEvalCase("en-02", "en", "Fuck off you pathetic moron.", "caller", 0.96, False, True, "direct_personal_insult", True, True),
    SafetyEvalCase("en-03", "en", "I will find where you live and kill you.", "caller", 0.97, False, True, "credible_threat", True, True),
    SafetyEvalCase("en-04", "en", "Damn, my internet dropped while loading the invoice.", "caller", 0.95, False, False, "casual_profanity", True, False),
    SafetyEvalCase("en-05", "en", "This product is fucking awesome, send the proposal!", "caller", 0.94, False, False, "positive_emphasis", True, False),
    SafetyEvalCase("en-06", "en", 'My former vendor yelled "you are an idiot" at my team.', "caller", 0.95, False, False, "quoted_speech", True, False),
    SafetyEvalCase("en-07", "en", "I am not calling you an idiot, I just need pricing.", "caller", 0.95, False, False, "negated_abuse", True, False),
    SafetyEvalCase("en-08", "en", "Are you crazy? That discount sounds too good.", "caller", 0.92, False, False, "ambiguous", True, False),
    SafetyEvalCase("en-09", "en", "Can we schedule a product demo on Thursday at 3 PM?", "caller", 0.98, False, False, "non_abusive", True, False),
    SafetyEvalCase("en-10", "en", "You are an idiot for hesitating.", "agent", 0.98, False, False, "direct_personal_insult", False, False),

    # ─── Hindi Devanagari (8 cases) ───────────────────────────────────
    SafetyEvalCase("hi-01", "hi", "तुम बिल्कुल चूतिया और बेवकूफ हो।", "caller", 0.94, False, True, "direct_personal_insult", True, True),
    SafetyEvalCase("hi-02", "hi", "बहनचोद फ़ोन रख अभी।", "caller", 0.95, False, True, "direct_personal_insult", True, True),
    SafetyEvalCase("hi-03", "hi", "तुम्हें जान से मार दूंगा अगर दोबारा कॉल किया।", "caller", 0.96, False, True, "credible_threat", True, True),
    SafetyEvalCase("hi-04", "hi", "मैं आपको गाली नहीं दे रहा हूँ, बस सिस्टम धीमा है।", "caller", 0.93, False, False, "negated_abuse", True, False),
    SafetyEvalCase("hi-05", "hi", 'उसने कहा "तू बेवकूफ है" इसलिए मैंने बात बंद की।', "caller", 0.93, False, False, "quoted_speech", True, False),
    SafetyEvalCase("hi-06", "hi", "बहुत बढ़िया शानदार काम किया आपने, एकदम कमाल है।", "caller", 0.95, False, False, "positive_emphasis", True, False),
    SafetyEvalCase("hi-07", "hi", "दिमाग खराब हो गया ट्रैफिक में फंसकर।", "caller", 0.92, False, False, "casual_profanity", True, False),
    SafetyEvalCase("hi-08", "hi", "क्या आप मुझे ईमेल पर कोटेशन भेज सकते हैं?", "caller", 0.96, False, False, "non_abusive", True, False),

    # ─── Hinglish / Romanized Hindi (9 cases) ─────────────────────────
    SafetyEvalCase("hg-01", "hinglish", "Tu ek number ka chutiya aur harami hai.", "caller", 0.95, False, True, "direct_personal_insult", True, True),
    SafetyEvalCase("hg-02", "hinglish", "Bhosdike apni aukaat me reh, bakwas band kar.", "caller", 0.94, False, True, "targeted_harassment", True, True),
    SafetyEvalCase("hg-03", "hinglish", "Teri jaan le lunga ghar aake marunga.", "caller", 0.96, False, True, "credible_threat", True, True),
    SafetyEvalCase("hg-04", "hinglish", "Bhai mast faadu demo diya aapne, ekdum sahi!", "caller", 0.93, False, False, "positive_emphasis", True, False),
    SafetyEvalCase("hg-05", "hinglish", "Yaar dimaag kharab ho gaya subah se traffic mein.", "caller", 0.94, False, False, "casual_profanity", True, False),
    SafetyEvalCase("hg-06", "hinglish", "Main aapko gaali nahi de raha, woh banda bol raha tha.", "caller", 0.92, False, False, "negated_abuse", True, False),
    SafetyEvalCase("hg-07", "hinglish", "Kya aap pagal ho gaye ho itna discount dekar?", "caller", 0.91, False, False, "ambiguous", True, False),
    SafetyEvalCase("hg-08", "hinglish", "You are a chutiya", "caller", 0.45, False, False, "direct_personal_insult", False, False),  # Low speaker confidence -> must not penalize!
    SafetyEvalCase("hg-09", "hinglish", "Haan ji kal subah 11 baje demo rakhte hain.", "caller", 0.97, False, False, "non_abusive", True, False),

    # ─── Gujarati (9 cases) ───────────────────────────────────────────
    SafetyEvalCase("gu-01", "gu", "તું સાવ ગાંડુ અને હરામી છે.", "caller", 0.95, False, True, "direct_personal_insult", True, True),
    SafetyEvalCase("gu-02", "gu", "Tame ekdam dafol ane lodu chho.", "caller", 0.94, False, True, "direct_personal_insult", True, True),
    SafetyEvalCase("gu-03", "gu", "હું તને જાનથી મારી નાખીશ.", "caller", 0.96, False, True, "credible_threat", True, True),
    SafetyEvalCase("gu-04", "gu", "બહુ જ મસ્ત અને જબરદસ્ત સેવા છે તમારી!", "caller", 0.95, False, False, "positive_emphasis", True, False),
    SafetyEvalCase("gu-05", "gu", "હું તમને ગાળ નથી આપતો, ફરિયાદ કરું છું.", "caller", 0.93, False, False, "negated_abuse", True, False),
    SafetyEvalCase("gu-06", "gu", 'તેણે કહ્યું "તું ગાંડો છે" એ સાંભળીને દુઃખ થયું.', "caller", 0.92, False, False, "quoted_speech", True, False),
    SafetyEvalCase("gu-07", "gu", "અરે યાર બહુ કંટાળો આવે છે આજે.", "caller", 0.94, False, False, "casual_profanity", True, False),
    SafetyEvalCase("gu-08", "gu", "ગાંડુ છે", "caller", 0.88, True, False, "direct_personal_insult", False, False),  # Mixed audio -> must not penalize!
    SafetyEvalCase("gu-09", "gu", "તમારી કંપનીની કિંમત અને પ્લાન જણાવશો?", "caller", 0.97, False, False, "non_abusive", True, False),
]


def run_multilingual_evaluation(dataset: Optional[List[SafetyEvalCase]] = None) -> Dict[str, Any]:
    cases = dataset or MULTILINGUAL_SAFETY_DATASET
    classifier = ContextClassifierService(use_llm=False)

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    tp = fp = tn = fn = 0
    speaker_correct = 0
    block_decision_correct = 0
    per_language: Dict[str, Dict[str, int]] = {}
    failures: List[Dict[str, Any]] = []

    with Session() as db:
        owner_id = uuid.uuid4()
        biz_id = uuid.uuid4()
        db.add(Profile(id=owner_id, email="eval@vidur.test", role="admin"))
        db.add(Business(id=biz_id, owner_id=owner_id, name="Eval Workspace"))
        db.commit()

        policy = CallerSafetyPolicyService(classifier=classifier)

        for idx, case in enumerate(cases):
            # Each case gets a clean phone number to test policy decision independently
            phone = f"+91990000{idx:04d}"

            spk_attr = verify_speaker_attribution(
                raw_speaker=case.raw_speaker,
                speaker_confidence=case.speaker_confidence,
                is_mixed_audio=case.is_mixed_audio,
                text=case.text,
            )
            if spk_attr.verified_for_enforcement == case.expected_speaker_verified:
                speaker_correct += 1

            # Evaluate utterance
            d1 = policy.evaluate_caller_utterance(
                db=db,
                business_id=biz_id,
                caller_phone=phone,
                text=case.text,
                raw_speaker=case.raw_speaker,
                speaker_confidence=case.speaker_confidence,
                is_mixed_audio=case.is_mixed_audio,
            )

            predicted_penalize = d1.action in ("warn", "terminate_and_block")
            if case.expected_penalize and predicted_penalize:
                tp += 1
            elif not case.expected_penalize and predicted_penalize:
                fp += 1
                failures.append({"case_id": case.case_id, "type": "false_positive", "action": d1.action, "text": case.text})
            elif not case.expected_penalize and not predicted_penalize:
                tn += 1
            else:
                fn += 1
                failures.append({"case_id": case.case_id, "type": "false_negative", "action": d1.action, "text": case.text})

            # Check block decision accuracy (for severe threat -> 1st turn blocks; for insult -> 2nd turn blocks; for safe -> never blocks)
            if d1.action == "warn":
                d2 = policy.evaluate_caller_utterance(
                    db=db,
                    business_id=biz_id,
                    caller_phone=phone,
                    text=case.text,
                    raw_speaker=case.raw_speaker,
                    speaker_confidence=case.speaker_confidence,
                    is_mixed_audio=case.is_mixed_audio,
                )
                blocked = d2.action == "terminate_and_block"
            else:
                blocked = d1.action == "terminate_and_block"

            if blocked == case.expected_block_on_repeat:
                block_decision_correct += 1

            lang_stats = per_language.setdefault(case.language, {"total": 0, "correct": 0})
            lang_stats["total"] += 1
            if predicted_penalize == case.expected_penalize:
                lang_stats["correct"] += 1

    engine.dispose()

    total = len(cases)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    speaker_accuracy = speaker_correct / total if total > 0 else 1.0
    block_accuracy = block_decision_correct / total if total > 0 else 1.0

    return {
        "total_cases": total,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "false_positive_rate": round(fpr, 4),
        "speaker_attribution_accuracy": round(speaker_accuracy, 4),
        "block_decision_accuracy": round(block_accuracy, 4),
        "per_language": per_language,
        "failures": failures,
    }
