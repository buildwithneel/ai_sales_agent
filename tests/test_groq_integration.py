"""
test_groq_integration.py — Unit and integration tests for Groq Cloud across all
AI sales intelligence services, AIBrain voice/pitch engine, STTEngine, TTSEngine,
and FastAPI config/intelligence endpoints.
"""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import numpy as np
from pydantic import BaseModel

backend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

import config
from ai.core.factory import get_ai_provider, reset_default_ai_provider
from ai.core.providers.groq import GroqProvider, GroqProviderError
from ai.brain import AIBrain
from stt.engine import STTEngine
from tts.engine import TTSEngine


class _SampleIntelSchema(BaseModel):
    company: str
    intent_score: int


class TestGroqIntegration(unittest.TestCase):
    def setUp(self):
        reset_default_ai_provider()

    def tearDown(self):
        reset_default_ai_provider()

    def test_factory_supports_split_groq_and_ollama_routing(self):
        """Calls (LLM_PROVIDER/STT_PROVIDER) use Groq while non-call AI_PROVIDER uses local Ollama."""
        self.assertEqual(config.LLM_PROVIDER, "groq")
        self.assertEqual(config.STT_PROVIDER, "groq")
        self.assertEqual(config.AI_PROVIDER, "ollama")
        groq_provider = get_ai_provider("groq", force_new=True)
        self.assertIsInstance(groq_provider, GroqProvider)
        self.assertEqual(groq_provider.provider_name, "groq")
        self.assertEqual(groq_provider.model, config.GROQ_MODEL)

    def test_groq_provider_missing_key_raises_clear_error(self):
        """GroqProvider should fail cleanly with an actionable error if GROQ_API_KEY is unset."""
        provider = GroqProvider(api_key="your_groq_api_key_here")
        with self.assertRaises(GroqProviderError) as ctx:
            provider.generate("Hello")
        self.assertIn("GROQ_API_KEY", str(ctx.exception))

    def test_groq_provider_generate_stream_and_structured(self):
        """Verify sync, stream, and structured Pydantic output against mocked Groq OpenAI client."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            # 1. generate()
            SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Hello from Groq!"))]
            ),
            # 2. generate_stream()
            iter([
                SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Fast "))]),
                SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="stream."))]),
            ]),
            # 3. generate_structured()
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content='{"company": "Razorpay", "intent_score": 92}')
                    )
                ]
            ),
        ]

        provider = GroqProvider(api_key="gsk_test_dummy_key")
        provider._client = mock_client

        text = provider.generate("Say hello", system_prompt="Be concise")
        self.assertEqual(text, "Hello from Groq!")

        tokens = list(provider.generate_stream("Stream hello"))
        self.assertEqual("".join(tokens), "Fast stream.")

        structured = provider.generate_structured("Analyze Razorpay", _SampleIntelSchema)
        self.assertIsInstance(structured, _SampleIntelSchema)
        self.assertEqual(structured.company, "Razorpay")
        self.assertEqual(structured.intent_score, 92)

    def test_ai_brain_uses_groq_for_pitch_and_streaming(self):
        """AIBrain should warm up, generate opening pitches, and stream tokens via Groq."""
        brain = AIBrain(company_name="Acme Corp", default_language="en")
        mock_groq = MagicMock(spec=GroqProvider)
        mock_groq.generate.side_effect = [
            "pong",
            "Hi Priya, this is Alex from Vidur AI calling about Acme Corp. Do you have a quick minute?",
        ]
        mock_groq.generate_stream.return_value = iter([
            "Absolutely, ",
            "we help sales teams automate outreach. ",
            "Can we schedule a brief demo?",
        ])
        brain._groq_provider = mock_groq

        with patch.dict(os.environ, {"LLM_PROVIDER": "groq", "GROQ_API_KEY": "gsk_test_dummy"}):
            brain.warm_up()
            self.assertTrue(brain._model_warmed)

            pitch = brain.generate_dynamic_opening_pitch(
                prospect_name="Priya",
                company_name="Acme Corp",
                language="en",
                requirement="Outbound automation",
            )
            self.assertIn("Acme Corp", pitch)

            sentences = list(brain.generate_response_streaming("Tell me more", language="en"))
            self.assertGreaterEqual(len(sentences), 1)
            self.assertIn("automate outreach", " ".join(sentences))

    def test_stt_engine_groq_whisper_transcription(self):
        """STTEngine should call Groq Whisper /audio/transcriptions when STT_PROVIDER=groq."""
        stt = STTEngine()
        audio = np.zeros(1600, dtype=np.float32)

        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "text": "Haan, please send the demo link.",
            "language": "hindi",
            "segments": [{"start": 0.0, "end": 1.2, "text": "Haan, please send the demo link."}],
        }

        with patch.dict(os.environ, {"STT_PROVIDER": "groq", "GROQ_API_KEY": "gsk_test_dummy"}):
            with patch("requests.post", return_value=mock_resp) as post_mock:
                result = stt.transcribe(audio)

        self.assertTrue(post_mock.called)
        self.assertIn("/audio/transcriptions", post_mock.call_args[0][0])
        self.assertEqual(result["text"], "Haan, please send the demo link.")
        self.assertEqual(result["language"], "hi")

    def test_tts_engine_routes_hindi_away_from_groq_english_tts(self):
        """When TTS_PROVIDER=groq, Hindi should route to multilingual gTTS/Edge fallback instead of Groq English TTS."""
        tts = TTSEngine()
        fake_audio = np.ones(2400, dtype=np.float32)

        with patch.dict(os.environ, {"TTS_PROVIDER": "groq", "GROQ_API_KEY": "gsk_test_dummy"}):
            with patch.object(tts, "_synthesize_groq_tts") as groq_tts_mock, \
                 patch.object(tts, "_synthesize_multilingual_fallback", return_value=fake_audio) as multi_mock, \
                 patch.object(config, "HAS_SARVAM_KEY", False):
                out = tts.synthesize("नमस्ते, क्या आपके पास एक मिनट है?", language="hi")

        groq_tts_mock.assert_not_called()
        multi_mock.assert_called_once()
        self.assertEqual(len(out), 2400)


if __name__ == "__main__":
    unittest.main()
