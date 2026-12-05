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
from ai.core.key_rotator import APIKeyRotator, parse_api_keys
from ai.core.providers.groq import GroqProvider, GroqProviderError
from ai.core.providers.claude import ClaudeProvider, ClaudeProviderError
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

    def test_factory_routes_all_ai_to_groq_by_default(self):
        """All AI workloads (LLM_PROVIDER, STT_PROVIDER, AI_PROVIDER) route to Groq Cloud by default."""
        self.assertEqual(config.LLM_PROVIDER, "groq")
        self.assertEqual(config.STT_PROVIDER, "groq")
        self.assertEqual(config.AI_PROVIDER, "groq")
        self.assertEqual(config.AI_MODEL, config.GROQ_MODEL)
        groq_provider = get_ai_provider(force_new=True)
        self.assertIsInstance(groq_provider, GroqProvider)
        self.assertEqual(groq_provider.provider_name, "groq")
        self.assertEqual(groq_provider.model, config.GROQ_MODEL)

        claude_provider = get_ai_provider("claude", force_new=True)
        self.assertIsInstance(claude_provider, ClaudeProvider)
        self.assertEqual(claude_provider.provider_name, "claude")
        self.assertEqual(claude_provider.model, config.CLAUDE_MODEL)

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

    def test_api_key_rotator_round_robin_and_cooldowns(self):
        """APIKeyRotator parses multi-key env formats, rotates round-robin, and skips rate-limited/invalid keys."""
        with patch.dict(
            os.environ,
            {
                "TEST_ROT_KEYS": "sk-key-one, sk-key-two;your_api_key_here\nsk-key-one",
                "TEST_ROT_KEY_1": "sk-key-three",
                "TEST_ROT_KEY_2": "none",
            },
            clear=False,
        ):
            parsed = parse_api_keys(
                env_var_names=("TEST_ROT_KEYS",),
                numbered_prefixes=("TEST_ROT_KEY_",),
            )
        self.assertEqual(parsed, ["sk-key-one", "sk-key-two", "sk-key-three"])

        rotator = APIKeyRotator(["k1", "k2", "k3"])
        self.assertEqual(rotator.next_key(), "k1")
        self.assertEqual(rotator.next_key(), "k2")
        rotator.mark_rate_limited("k3", retry_after=30.0)
        rotator.mark_invalid("k1")
        self.assertEqual(rotator.iter_keys(), ["k2", "k3", "k1"])
        rotator.reset_health()
        self.assertEqual(len(rotator.iter_keys()), 3)

    def test_groq_provider_rotates_keys_on_rate_limit(self):
        """GroqProvider should fail over to the next key when the active key returns 429."""
        provider = GroqProvider(api_keys=["gsk_key_1", "gsk_key_2"])

        failing_client = MagicMock()
        failing_client.chat.completions.create.side_effect = RuntimeError("Error code: 429 - rate_limit_exceeded")

        ok_client = MagicMock()
        ok_client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Rotated Groq OK"))]
        )

        provider._clients["gsk_key_1"] = failing_client
        provider._clients["gsk_key_2"] = ok_client

        result = provider.generate(prompt="Hello")
        self.assertEqual(result, "Rotated Groq OK")
        self.assertEqual(failing_client.chat.completions.create.call_count, 1)
        self.assertEqual(ok_client.chat.completions.create.call_count, 1)

    def test_claude_provider_rotates_keys_streams_and_structures_json(self):
        """ClaudeProvider supports multi-key failover (429 -> next key), SSE streaming, and structured JSON."""
        provider = ClaudeProvider(api_keys=["sk-ant-1", "sk-ant-2"])

        resp_429 = MagicMock(status_code=429, text="rate_limit_error")
        resp_ok = MagicMock(status_code=200)
        resp_ok.json.return_value = {
            "content": [{"type": "text", "text": '{"company": "Razorpay", "intent_score": 88}'}]
        }

        with patch("httpx.post", side_effect=[resp_429, resp_ok]) as post_mock:
            parsed = provider.generate_structured("Analyze Razorpay", schema=_SampleIntelSchema)

        self.assertEqual(post_mock.call_count, 2)
        self.assertEqual(post_mock.call_args_list[0].kwargs["headers"]["x-api-key"], "sk-ant-1")
        self.assertEqual(post_mock.call_args_list[1].kwargs["headers"]["x-api-key"], "sk-ant-2")
        self.assertEqual(parsed.company, "Razorpay")
        self.assertEqual(parsed.intent_score, 88)

        stream_cm = MagicMock()
        stream_res = MagicMock(status_code=200)
        stream_res.iter_lines.return_value = [
            'event: content_block_delta',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Hello "}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"from Claude"}}',
            'data: {"type":"message_stop"}',
        ]
        stream_cm.__enter__.return_value = stream_res
        stream_cm.__exit__.return_value = False

        with patch("httpx.stream", return_value=stream_cm):
            chunks = list(provider.generate_stream("Say hi"))

        self.assertEqual("".join(chunks), "Hello from Claude")

    def test_stt_engine_rotates_groq_keys_on_429(self):
        """STTEngine retries the next Groq key on HTTP 429 before falling back to local Whisper."""
        stt = STTEngine()
        audio = np.zeros(1600, dtype=np.float32)

        resp_429 = MagicMock(status_code=429, headers={})
        resp_ok = MagicMock(status_code=200)
        resp_ok.raise_for_status.return_value = None
        resp_ok.json.return_value = {
            "text": "Yes let us schedule",
            "language": "english",
            "segments": [{"start": 0.0, "end": 1.0, "text": "Yes let us schedule"}],
        }

        with patch.dict(os.environ, {"STT_PROVIDER": "groq", "GROQ_API_KEYS": "gsk_a,gsk_b"}):
            with patch("requests.post", side_effect=[resp_429, resp_ok]) as post_mock:
                result = stt.transcribe(audio)

        self.assertEqual(post_mock.call_count, 2)
        self.assertEqual(post_mock.call_args_list[0].kwargs["headers"]["Authorization"], "Bearer gsk_a")
        self.assertEqual(post_mock.call_args_list[1].kwargs["headers"]["Authorization"], "Bearer gsk_b")
        self.assertEqual(result["text"], "Yes let us schedule")

    def test_aibrain_supports_claude_provider(self):
        """AIBrain routes pitch and streaming turns to ClaudeProvider when LLM_PROVIDER=claude."""
        brain = AIBrain(agent_name="Alex", company_name="Vidur AI")
        mock_claude = MagicMock()
        mock_claude.generate.return_value = "Hi Priya, this is Alex from Vidur AI calling about your outbound demo."
        mock_claude.generate_stream.return_value = iter(["Sure thing, ", "happy to share pricing."])

        with patch.dict(os.environ, {"LLM_PROVIDER": "claude", "CLAUDE_API_KEY": "sk-ant-test"}):
            with patch.object(brain, "_get_claude_provider", return_value=mock_claude):
                pitch = brain.generate_dynamic_opening_pitch(
                    prospect_name="Priya",
                    company_name="Razorpay",
                    language="en",
                )
                streamed = list(brain._stream_raw_tokens([{"role": "user", "content": "Tell me more"}]))

        self.assertIn("Alex", pitch)
        self.assertEqual("".join(streamed), "Sure thing, happy to share pricing.")


if __name__ == "__main__":
    unittest.main()
