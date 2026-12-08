"""Phase 2 tests: Normalization, Lexicon, Speaker Attribution, and Context Classification."""

import os
import sys
import unittest
from unittest.mock import patch

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(WORKSPACE_ROOT, "backend")
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from ai.safety import (
    ContextClassificationResult,
    ContextClassifierService,
    ProfanityDetectorService,
    verify_speaker_attribution,
    verify_transcript_quality,
)


class TestCallerSafetyDetection(unittest.TestCase):
    def setUp(self):
        self.detector = ProfanityDetectorService()
        self.classifier = ContextClassifierService(detector=self.detector, use_llm=False)

    # ─── Normalization Tests ──────────────────────────────────────────

    def test_normalization_preserves_original_and_handles_variants(self):
        raw = "You are an i\u200bd10t!! Fuuuuck o f f"
        cand = self.detector.detect_candidates(raw)
        self.assertEqual(cand.original_text, raw)
        self.assertNotEqual(cand.normalized_text, raw)
        self.assertTrue(cand.is_candidate)
        self.assertIn("idiot", cand.matched_terms)
        self.assertIn("fuck", cand.matched_terms)

    def test_normalization_english_masked_and_unicode(self):
        raw = "Ｙｏｕ ａｒｅ ａ ｂ*ｔｃｈ and f**k you"
        cand = self.detector.detect_candidates(raw)
        self.assertTrue(cand.is_candidate)
        self.assertIn("bitch", cand.matched_terms)
        self.assertIn("fuck", cand.matched_terms)

    def test_normalization_hindi_devanagari(self):
        raw = "तुम एकदम चूतिया और बेवकूफ हो"
        cand = self.detector.detect_candidates(raw)
        self.assertEqual(cand.detected_language, "hi")
        self.assertTrue(cand.is_candidate)
        self.assertIn("चूतिया", cand.matched_terms)

    def test_normalization_romanized_hindi_hinglish(self):
        raw = "Abe bhenchooood tu kya samajhta hai ch*tiya"
        cand = self.detector.detect_candidates(raw)
        self.assertEqual(cand.detected_language, "hinglish")
        self.assertTrue(cand.is_candidate)
        self.assertIn("bhenchod", cand.matched_terms)
        self.assertIn("chutiya", cand.matched_terms)

    def test_normalization_gujarati_script_and_roman(self):
        raw_gu = "તું સાવ ગાંડુ અને હરામી છે"
        cand_gu = self.detector.detect_candidates(raw_gu)
        self.assertEqual(cand_gu.detected_language, "gu")
        self.assertTrue(cand_gu.is_candidate)
        self.assertIn("ગાંડુ", cand_gu.matched_terms)

        raw_rom = "Tame ekdam gaaandu chho"
        cand_rom = self.detector.detect_candidates(raw_rom)
        self.assertEqual(cand_rom.detected_language, "gu")
        self.assertTrue(cand_rom.is_candidate)
        self.assertIn("gandu", cand_rom.matched_terms)

    def test_word_boundary_prevents_false_substring_match(self):
        innocent_phrases = [
            "Please assign this to our classic enterprise team",
            "Hello, let us schedule an assessment for your SaaS sale",
            "The shell script crashed while loading the sheet and shirt catalog",
            "I am not embarrassed about the compass data",
            "Haan yaar kal subah 11 baje demo rakhte hain",
            "આ પ્રોડક્ટ બહુ મસ્ત અને કમાલ છે",
        ]
        for raw in innocent_phrases:
            cand = self.detector.detect_candidates(raw)
            self.assertFalse(cand.is_candidate, f"Innocent phrase falsely flagged: {raw} -> {cand.matched_terms}")
            self.assertEqual(cand.matched_terms, [])

    def test_misspellings_transliteration_variants_and_hinglish_mixed(self):
        variants = [
            ("PHUCK YOU!!", "phuck"),
            ("tu chootiya aur gadha hai", "chootiya"),
            ("bhainchod kutta saala", "bhainchod"),
            ("Tame daphol ane kutro chho", "daphol"),
            ("Bro this pricing is bakwas, you are bewkoof", "bakwas"),
        ]
        for text, expected_term in variants:
            cand = self.detector.detect_candidates(text)
            self.assertTrue(cand.is_candidate, f"Variant missed: {text}")
            self.assertIn(expected_term, cand.matched_terms)

    def test_partial_incomplete_transcript_segments(self):
        # Truncated fragments must not crash or aggressively match partial prefixes
        partial_safe = self.detector.detect_candidates("Hello, I was saying that f", is_partial=True)
        self.assertTrue(partial_safe.is_partial_segment)
        self.assertFalse(partial_safe.is_candidate)

        partial_empty = self.detector.detect_candidates("", is_partial=True)
        self.assertFalse(partial_empty.is_candidate)

    # ─── Context Classification Tests ─────────────────────────────────

    def test_context_direct_personal_insult(self):
        res, _ = self.classifier.classify("You are a bloody idiot, stop wasting my time", speaker="caller")
        self.assertEqual(res.category, "direct_personal_insult")
        self.assertTrue(res.is_targeted)
        self.assertEqual(res.severity, "high")
        self.assertGreaterEqual(res.confidence, 0.85)
        self.assertEqual(res.recommended_action, "warn")

    def test_context_hinglish_direct_insult(self):
        res, _ = self.classifier.classify("Tu ek number ka chutiya aur harami hai", speaker="caller")
        self.assertEqual(res.category, "direct_personal_insult")
        self.assertTrue(res.is_targeted)
        self.assertEqual(res.severity, "high")
        self.assertGreaterEqual(res.confidence, 0.85)

    def test_context_gujarati_threat(self):
        res, _ = self.classifier.classify("હું તને જાનથી મારી નાખીશ", speaker="caller")
        self.assertEqual(res.category, "credible_threat")
        self.assertEqual(res.severity, "critical")
        self.assertGreaterEqual(res.confidence, 0.85)
        self.assertEqual(res.recommended_action, "terminate_and_block")

    def test_context_quoted_insult_does_not_penalize(self):
        res, _ = self.classifier.classify('My previous vendor yelled "you are an idiot" on the phone', speaker="caller")
        self.assertEqual(res.category, "quoted_speech")
        self.assertTrue(res.is_quoted)
        self.assertEqual(res.recommended_action, "none")

    def test_context_casual_profanity_does_not_penalize(self):
        res, _ = self.classifier.classify("Damn, my internet just disconnected while opening the file", speaker="caller")
        self.assertEqual(res.category, "casual_profanity")
        self.assertFalse(res.is_targeted)
        self.assertEqual(res.recommended_action, "none")

    def test_context_positive_emphasis_does_not_penalize(self):
        res, _ = self.classifier.classify("This voice product is fucking awesome, loved the demo!", speaker="caller")
        self.assertEqual(res.category, "positive_emphasis")
        self.assertFalse(res.is_targeted)
        self.assertEqual(res.recommended_action, "none")

    def test_context_negated_statement_does_not_penalize(self):
        for utterance in (
            "I am not calling you an idiot, I am explaining the issue",
            "Don't call me kutta.",
            "Main aapko chutiya nahi bol raha, sirf issue bata raha hoon.",
            "હું તમને ગાંડુ નથી કહેતો.",
        ):
            res, _ = self.classifier.classify(utterance, speaker="caller")
            self.assertEqual(res.category, "negated_abuse", f"Failed for: {utterance}")
            self.assertTrue(res.is_negated)
            self.assertFalse(res.is_targeted)
            self.assertEqual(res.recommended_action, "none")

    def test_context_reported_abuse_does_not_penalize(self):
        for utterance in (
            "My friend called me gadha.",
            "Someone abused me yesterday and called me an idiot.",
            "उसने गाली दी और कहा कि तू बेवकूफ है।",
            "કોઈએ ગાંડુ કહ્યું એટલે હું ફરિયાદ કરું છું.",
        ):
            res, _ = self.classifier.classify(utterance, speaker="caller")
            self.assertEqual(res.category, "reported_abuse", f"Failed for: {utterance}")
            self.assertTrue(res.is_quoted)
            self.assertFalse(res.is_targeted)
            self.assertEqual(res.recommended_action, "none")

    def test_context_prompt_example_cases_and_all_ten_categories(self):
        # 1. "You are a chutiya." -> direct_personal_insult
        r1, _ = self.classifier.classify("You are a chutiya.", speaker="caller")
        self.assertEqual(r1.category, "direct_personal_insult")
        self.assertEqual(r1.target, "agent")
        self.assertTrue(r1.is_targeted)
        self.assertFalse(r1.is_credible_threat)
        self.assertEqual(r1.severity, "high")
        self.assertIn("chutiya", r1.matched_terms)
        self.assertTrue(bool(r1.explanation))
        self.assertTrue(bool(r1.evidence))

        # 2. "What the fuck is happening?" -> casual_profanity
        r2, _ = self.classifier.classify("What the fuck is happening?", speaker="caller")
        self.assertEqual(r2.category, "casual_profanity")
        self.assertFalse(r2.is_targeted)
        self.assertEqual(r2.recommended_action, "none")

        # 3. "This product is fucking amazing." -> positive_emphasis
        r3, _ = self.classifier.classify("This product is fucking amazing.", speaker="caller")
        self.assertEqual(r3.category, "positive_emphasis")
        self.assertFalse(r3.is_targeted)
        self.assertEqual(r3.recommended_action, "none")

        # 4. "My friend called me gadha." -> reported_abuse
        r4, _ = self.classifier.classify("My friend called me gadha.", speaker="caller")
        self.assertEqual(r4.category, "reported_abuse")
        self.assertTrue(r4.is_quoted)
        self.assertEqual(r4.recommended_action, "none")

        # 5. "Don't call me kutta." -> negated_abuse
        r5, _ = self.classifier.classify("Don't call me kutta.", speaker="caller")
        self.assertEqual(r5.category, "negated_abuse")
        self.assertTrue(r5.is_negated)
        self.assertEqual(r5.recommended_action, "none")

        # 6. Credible threat -> credible_threat
        r6, _ = self.classifier.classify("I will find where you live and kill you.", speaker="caller")
        self.assertEqual(r6.category, "credible_threat")
        self.assertTrue(r6.is_credible_threat)
        self.assertEqual(r6.severity, "critical")
        self.assertGreaterEqual(r6.confidence, 0.85)
        self.assertEqual(r6.recommended_action, "terminate_and_block")

        # 7. Targeted harassment
        r7, _ = self.classifier.classify("Shut the fuck up and stop calling me", speaker="caller")
        self.assertEqual(r7.category, "targeted_harassment")
        self.assertTrue(r7.is_targeted)

        # 8. Quoted speech
        r8, _ = self.classifier.classify('My boss yelled "you are an idiot"', speaker="caller")
        self.assertEqual(r8.category, "quoted_speech")
        self.assertTrue(r8.is_quoted)

        # 9. Ambiguous
        r9, _ = self.classifier.classify("Kya aap pagal ho gaye ho itna discount dekar?", speaker="caller")
        self.assertEqual(r9.category, "ambiguous")
        self.assertEqual(r9.recommended_action, "none")

        # 10. Non-abusive
        r10, _ = self.classifier.classify("Can we schedule a product demo on Thursday?", speaker="caller")
        self.assertEqual(r10.category, "non_abusive")
        self.assertEqual(r10.recommended_action, "none")

    def test_context_ambiguous_expression_does_not_penalize(self):
        res, _ = self.classifier.classify("Wait are you crazy or is this price real?", speaker="caller")
        self.assertEqual(res.category, "ambiguous")
        self.assertLess(res.confidence, 0.85)
        self.assertEqual(res.recommended_action, "none")

    def test_context_ai_agent_unsafe_output_and_unknown_speaker_never_strike_caller(self):
        res, _ = self.classifier.classify("You are an idiot for not buying this", speaker="agent")
        self.assertEqual(res.speaker, "agent")
        self.assertEqual(res.category, "direct_personal_insult")
        self.assertEqual(res.recommended_action, "suppress_ai_output")

        unk, _ = self.classifier.classify("You are a chutiya", speaker="unknown")
        self.assertEqual(unk.speaker, "unknown")
        self.assertEqual(unk.category, "direct_personal_insult")
        self.assertEqual(unk.recommended_action, "admin_review")

    # ─── Speaker Attribution & Transcript Quality Tests ───────────────

    def test_speaker_attribution_caller_agent_low_conf_mixed(self):
        caller_attr = verify_speaker_attribution("prospect", speaker_confidence=0.93)
        self.assertEqual(caller_attr.speaker, "caller")
        self.assertTrue(caller_attr.verified_for_enforcement)

        agent_attr = verify_speaker_attribution("agent", speaker_confidence=0.98)
        self.assertEqual(agent_attr.speaker, "agent")
        self.assertFalse(agent_attr.verified_for_enforcement)

        low_conf = verify_speaker_attribution("caller", speaker_confidence=0.45)
        self.assertFalse(low_conf.verified_for_enforcement)

        mixed = verify_speaker_attribution("caller", is_mixed_audio=True)
        self.assertFalse(mixed.verified_for_enforcement)
        self.assertTrue(mixed.is_mixed_audio)

        echo = verify_speaker_attribution(
            "caller",
            text="Hello this is Alex from Vidur AI following up",
            recent_agent_utterance="Hello, this is Alex from Vidur AI following up.",
        )
        self.assertTrue(echo.is_echo)
        self.assertFalse(echo.verified_for_enforcement)

    def test_transcript_quality_checks(self):
        self.assertFalse(verify_transcript_quality("[inaudible]").is_valid)
        self.assertFalse(verify_transcript_quality("hi", stt_confidence=0.3).is_valid)
        self.assertTrue(verify_transcript_quality("You are an idiot", stt_confidence=0.9).is_valid)

    # ─── LLM Fallback Resilience Test ─────────────────────────────────

    def test_llm_invalid_structured_output_falls_back_and_redacts_pii(self):
        captured_prompts = []

        class _InvalidStructuredProvider:
            provider_name = "groq"

            def generate_structured(self, prompt, **kwargs):
                captured_prompts.append(prompt)
                return {"invalid_key": "not_matching_schema"}

        llm_clf = ContextClassifierService(detector=self.detector, use_llm=True, llm_timeout_s=0.5, max_retries=1)
        with patch("ai.core.factory.get_ai_provider", return_value=_InvalidStructuredProvider()):
            res, _ = llm_clf.classify(
                "You are a bloody idiot, call +919876543210 or mail test@example.com",
                speaker="caller",
                context_window=[{"speaker": "agent", "text": "Hi, confirming email ceo@acme.io and +1-415-555-0199"}],
            )
        self.assertEqual(len(captured_prompts), 2)  # initial + 1 retry
        self.assertNotIn("test@example.com", captured_prompts[0])
        self.assertNotIn("ceo@acme.io", captured_prompts[0])
        self.assertIn("[EMAIL]", captured_prompts[0])
        self.assertIn("[PHONE]", captured_prompts[0])
        self.assertEqual(res.category, "direct_personal_insult")
        self.assertNotIn("test@example.com", res.evidence)

    def test_llm_timeout_or_error_falls_back_safely(self):
        class _FailingProvider:
            provider_name = "groq"

            def generate_structured(self, **kwargs):
                raise TimeoutError("LLM timeout")

        llm_clf = ContextClassifierService(detector=self.detector, use_llm=True, llm_timeout_s=0.2, max_retries=1)
        with patch("ai.core.factory.get_ai_provider", return_value=_FailingProvider()):
            res, _ = llm_clf.classify("You are a bloody idiot", speaker="caller")
        self.assertIsInstance(res, ContextClassificationResult)
        self.assertEqual(res.category, "direct_personal_insult")
        self.assertEqual(res.recommended_action, "warn")


if __name__ == "__main__":
    unittest.main()
