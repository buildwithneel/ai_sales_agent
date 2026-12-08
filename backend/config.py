"""
Central configuration for the AI Sales Voice Agent pipeline.
Tuned for RTX 5050 Laptop GPU (8GB VRAM).
"""

import os
from dotenv import load_dotenv

# ─── Paths & Environment Loading ────────────────────────────────────
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
VOICE_PROFILES_DIR = os.path.join(PROJECT_ROOT, "voice_profiles")
SAMPLES_DIR = os.path.join(PROJECT_ROOT, "samples")
RECORDINGS_DIR = os.path.join(PROJECT_ROOT, "recordings")

# Ensure .env is loaded reliably from backend directory, parent directory, or cwd
_parent_dir = os.path.dirname(PROJECT_ROOT)
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
load_dotenv(os.path.join(_parent_dir, ".env"))
load_dotenv()

# Check for Sarvam API key availability
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "").strip()
HAS_SARVAM_KEY = bool(
    SARVAM_API_KEY
    and SARVAM_API_KEY.lower() not in ("your_sarvam_api_key_here", "your_api_key_here", "none", "null")
)

# Check for Groq API key availability (supports single key + comma-separated/numbered rotation keys)
from ai.core.key_rotator import parse_api_keys

GROQ_API_KEYS = parse_api_keys(
    env_var_names=("GROQ_API_KEYS", "GROQ_API_KEY"),
    numbered_prefixes=("GROQ_API_KEY_",),
)
GROQ_API_KEY = GROQ_API_KEYS[0] if GROQ_API_KEYS else ""
HAS_GROQ_KEY = bool(GROQ_API_KEYS)
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
GROQ_STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo").strip()
GROQ_TTS_MODEL = os.getenv("GROQ_TTS_MODEL", "canopylabs/orpheus-v1-english").strip()
GROQ_TTS_VOICE = os.getenv("GROQ_TTS_VOICE", "autumn").strip()
GROQ_TEMPERATURE = float(os.getenv("GROQ_TEMPERATURE", "0.5"))
GROQ_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "2048"))

# Check for Anthropic Claude API key availability (supports multi-key rotation)
CLAUDE_API_KEYS = parse_api_keys(
    env_var_names=("CLAUDE_API_KEYS", "ANTHROPIC_API_KEYS", "CLAUDE_API_KEY", "ANTHROPIC_API_KEY"),
    numbered_prefixes=("CLAUDE_API_KEY_", "ANTHROPIC_API_KEY_"),
)
CLAUDE_API_KEY = CLAUDE_API_KEYS[0] if CLAUDE_API_KEYS else ""
HAS_CLAUDE_KEY = bool(CLAUDE_API_KEYS)
CLAUDE_BASE_URL = os.getenv("CLAUDE_BASE_URL", "https://api.anthropic.com/v1").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514").strip()
CLAUDE_TEMPERATURE = float(os.getenv("CLAUDE_TEMPERATURE", "0.5"))
CLAUDE_MAX_TOKENS = int(os.getenv("CLAUDE_MAX_TOKENS", "2048"))

# ─── Audio Parameters ───────────────────────────────────────────────
SAMPLE_RATE = 16000          # 16kHz for STT input
TTS_SAMPLE_RATE = 24000      # 24kHz for TTS output (Sarvam & Edge TTS)
CHANNELS = 1                 # Mono
DTYPE = "int16"              # PCM16
CHUNK_DURATION_S = 0.3       # 300ms audio chunks — more responsive VAD
SILENCE_THRESHOLD_S = 0.6    # Seconds of silence before considering turn complete
VAD_THRESHOLD = 0.5          # Silero VAD confidence threshold

# ─── STT Config (Groq Whisper / Sarvam saaras:v3 with local Whisper fallback) ───
# Speech-to-Text uses Groq Cloud Whisper by default when GROQ_API_KEY is configured
STT_PROVIDER = os.getenv("STT_PROVIDER", "groq").strip().lower()
SARVAM_STT_MODEL = "saaras:v3"

# Local Whisper fallback settings
STT_MODEL_SIZE = os.getenv("STT_MODEL_SIZE", "base")  # tiny, base, small, medium, large
STT_DEVICE = os.getenv("STT_DEVICE", "cpu")  # cpu or cuda
STT_COMPUTE_TYPE = os.getenv("STT_COMPUTE_TYPE", "int8")  # int8, float16, float32
STT_LANGUAGE = None  # Auto-detect by default
STT_BEAM_SIZE = 3    # Beam search size for better accuracy
STT_VAD_FILTER = True  # Enable VAD filtering to remove silence

# ─── TTS Config (Sarvam Bulbul v4 / Optional Groq PlayAI / Edge-TTS fallback) ───
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "sarvam").strip().lower()
SARVAM_TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v4")
SARVAM_WS_URL = "wss://api.sarvam.ai/text-to-speech/ws"

TTS_DEFAULT_LANGUAGE = "en"
TTS_SPEED = float(os.getenv("TTS_SPEED", "1.25"))  # Speech playback speed multiplier (1.0 = default, 1.25 = natural fast)

# Speaker voice — pick one from the 30+ Sarvam voices (e.g. ishita, kabir, shubh, priya).
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "ishita")

# Sarvam language codes — maps our internal codes to BCP-47
SARVAM_LANG_MAP = {
    "en": "en-IN",
    "hi": "hi-IN",
    "mr": "mr-IN",
    "gu": "gu-IN",
}

# ─── LLM & AI Provider Config ─────────────────────────────────────────
# Primary AI Provider across Voice & Non-Call Tasks: Groq Cloud (with Claude/Sarvam fallback)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
AI_PROVIDER = os.getenv("AI_PROVIDER", "groq").strip().lower()
SARVAM_LLM_MODEL = os.getenv("SARVAM_LLM_MODEL", "sarvam-105b")

# Optional Ollama configuration (only used if AI_PROVIDER=ollama and OLLAMA_MODEL is explicitly set)
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "").strip()
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_TEMPERATURE = float(os.getenv("OLLAMA_TEMPERATURE", "0.5"))
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
OLLAMA_NUM_GPU = int(os.getenv("OLLAMA_NUM_GPU", "99"))

# AI Model defaults to Groq openai/gpt-oss-120b when AI_PROVIDER=groq
if AI_PROVIDER == "groq":
    _default_ai_model = GROQ_MODEL
elif AI_PROVIDER in ("claude", "anthropic"):
    _default_ai_model = CLAUDE_MODEL
elif AI_PROVIDER == "sarvam":
    _default_ai_model = SARVAM_LLM_MODEL
elif AI_PROVIDER == "ollama" and OLLAMA_MODEL:
    _default_ai_model = OLLAMA_MODEL
else:
    _default_ai_model = GROQ_MODEL
AI_MODEL = os.getenv("AI_MODEL", _default_ai_model)
AI_TEMPERATURE = float(os.getenv("AI_TEMPERATURE", "0.5"))
AI_TIMEOUT = float(os.getenv("AI_TIMEOUT", "60.0"))

# Param-1-7B HuggingFace Model ID (alternative local model)
PARAM_MODEL_ID = "arunvenkat17/Param-1-7B-GodMode-4bit"

# ─── Streaming Pipeline ──────────────────────────────────────────────
# Enables LLM → TTS sentence-level streaming:
# Sentences are synthesized and played as they arrive from the LLM,
# dramatically reducing time-to-first-audio.
STREAMING_PIPELINE = True

# Minimum characters before flushing a partial sentence to TTS.
# Lower = more responsive but more TTS requests; higher = fewer requests but
# waits longer before playing the first chunk.
STREAM_MIN_CHARS = 40

# ─── Language Support ────────────────────────────────────────────────
SUPPORTED_LANGUAGES = {
    "en": "English",
    "hi": "Hindi",
    "mr": "Marathi",
    "gu": "Gujarati",
}

# ─── Pipeline ────────────────────────────────────────────────────────
MAX_CONVERSATION_TURNS = 20
MAX_RESPONSE_TOKENS = 400    # Short responses for conversational pace — 1-3 sentences (leaves headroom for reasoning tokens)
