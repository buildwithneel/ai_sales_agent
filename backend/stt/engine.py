"""
STT Engine — Speech-to-Text using faster-whisper.
Supports auto language detection for English, Hindi, Marathi, Gujarati.
"""

import numpy as np
import time
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


class STTEngine:
    """STT engine supporting Groq Cloud Whisper, Sarvam Cloud API (saaras:v3), and local faster-whisper."""

    _LANG_NAME_TO_CODE = {
        "english": "en",
        "hindi": "hi",
        "hinglish": "hi",
        "marathi": "mr",
        "marathlish": "mr",
        "gujarati": "gu",
        "gujlish": "gu",
        "en": "en",
        "en-in": "en",
        "en-us": "en",
        "hi": "hi",
        "hi-in": "hi",
        "mr": "mr",
        "mr-in": "mr",
        "gu": "gu",
        "gu-in": "gu",
    }

    def __init__(self):
        self.model = None
        self._loaded = False

    @staticmethod
    def _get_groq_key() -> str:
        key = (os.getenv("GROQ_API_KEY") or getattr(config, "GROQ_API_KEY", "")).strip()
        if key.lower() in ("your_groq_api_key_here", "your_api_key_here", "none", "null"):
            return ""
        return key

    def load(self):
        """Load STT engine — uses Groq Whisper or Sarvam Cloud API when configured, else faster-whisper."""
        provider = (os.getenv("STT_PROVIDER") or getattr(config, "STT_PROVIDER", "groq")).strip().lower()
        if provider == "groq" and self._get_groq_key():
            stt_model = os.getenv("GROQ_STT_MODEL") or getattr(config, "GROQ_STT_MODEL", "whisper-large-v3-turbo")
            print(f"[STT] Groq Speech-to-Text ({stt_model}) ready")
            self._loaded = True
            return

        if provider == "sarvam" and getattr(config, "HAS_SARVAM_KEY", False):
            print(f"[STT] Sarvam Speech-to-Text ({config.SARVAM_STT_MODEL}) ready")
            self._loaded = True
            return

        if self._loaded and self.model is not None:
            return
        from faster_whisper import WhisperModel

        device = getattr(config, "STT_DEVICE", "cpu")
        compute_type = getattr(config, "STT_COMPUTE_TYPE", "int8")
        print(f"[STT] Cloud STT key not set or provider=whisper — loading faster-whisper '{config.STT_MODEL_SIZE}' on {device} ({compute_type})...")
        t0 = time.time()
        self.model = WhisperModel(
            config.STT_MODEL_SIZE,
            device=device,
            compute_type=compute_type,
        )
        self._loaded = True
        print(f"[STT] Model loaded in {time.time() - t0:.1f}s")

    def unload(self):
        """Unload model from GPU to free VRAM."""
        if not self._loaded or self.model is None:
            return
        import torch

        del self.model
        self.model = None
        self._loaded = False
        torch.cuda.empty_cache()
        print("[STT] Model unloaded from GPU")

    def _transcribe_groq(self, audio: np.ndarray, language: str = None) -> dict:
        import io
        import requests
        import soundfile as sf

        t0 = time.time()
        buf = io.BytesIO()
        sf.write(buf, audio, config.SAMPLE_RATE, format="WAV")
        buf.seek(0)

        api_key = self._get_groq_key()
        base_url = (os.getenv("GROQ_BASE_URL") or getattr(config, "GROQ_BASE_URL", "https://api.groq.com/openai/v1")).rstrip("/")
        stt_model = os.getenv("GROQ_STT_MODEL") or getattr(config, "GROQ_STT_MODEL", "whisper-large-v3-turbo")

        headers = {"Authorization": f"Bearer {api_key}"}
        files = {"file": ("audio.wav", buf.getvalue(), "audio/wav")}
        data = {
            "model": stt_model,
            "response_format": "verbose_json",
        }
        if language:
            data["language"] = self._LANG_NAME_TO_CODE.get(language.lower(), language)

        try:
            res = requests.post(
                f"{base_url}/audio/transcriptions",
                headers=headers,
                files=files,
                data=data,
                timeout=15.0,
            )
            res.raise_for_status()
            resp = res.json()
            raw_lang = str(resp.get("language") or language or "en").strip().lower()
            detected_lang = self._LANG_NAME_TO_CODE.get(raw_lang, raw_lang.split("-")[0] if "-" in raw_lang else raw_lang)
            text = (resp.get("text") or "").strip()
            raw_segments = resp.get("segments") or []
            segments = [
                {
                    "start": seg.get("start", 0),
                    "end": seg.get("end", len(audio) / config.SAMPLE_RATE),
                    "text": (seg.get("text") or "").strip(),
                }
                for seg in raw_segments
            ] or [{"start": 0, "end": len(audio) / config.SAMPLE_RATE, "text": text}]

            return {
                "text": text,
                "language": detected_lang,
                "confidence": 0.95,
                "duration_s": time.time() - t0,
                "segments": segments,
            }
        except Exception as e:
            print(f"[STT] Groq STT error ({e}), falling back to Whisper...")
            return self._transcribe_whisper(audio, language)

    def _transcribe_sarvam(self, audio: np.ndarray, language: str = None) -> dict:
        import io
        import requests
        import soundfile as sf

        t0 = time.time()
        buf = io.BytesIO()
        sf.write(buf, audio, config.SAMPLE_RATE, format="WAV")
        buf.seek(0)

        headers = {"api-subscription-key": config.SARVAM_API_KEY}
        files = {"file": ("audio.wav", buf.getvalue(), "audio/wav")}
        lang_code = config.SARVAM_LANG_MAP.get(language, "unknown") if language else "unknown"
        data = {
            "model": getattr(config, "SARVAM_STT_MODEL", "saaras:v3"),
            "language_code": lang_code,
        }

        try:
            res = requests.post(
                "https://api.sarvam.ai/speech-to-text",
                headers=headers,
                files=files,
                data=data,
                timeout=10.0,
            )
            res.raise_for_status()
            resp = res.json()
            raw_lang = resp.get("language_code", "en-IN")
            detected_lang = raw_lang.split("-")[0] if "-" in raw_lang else raw_lang
            confidence = resp.get("language_probability", 0.9)
            text = resp.get("transcript", "").strip()

            return {
                "text": text,
                "language": detected_lang,
                "confidence": confidence,
                "duration_s": time.time() - t0,
                "segments": [{"start": 0, "end": len(audio) / config.SAMPLE_RATE, "text": text}],
            }
        except Exception as e:
            print(f"[STT] Sarvam STT error ({e}), falling back to Whisper...")
            return self._transcribe_whisper(audio, language)

    def _transcribe_whisper(self, audio: np.ndarray, language: str = None) -> dict:
        if self.model is None:
            from faster_whisper import WhisperModel
            device = getattr(config, "STT_DEVICE", "cpu")
            compute_type = getattr(config, "STT_COMPUTE_TYPE", "int8")
            self.model = WhisperModel(
                config.STT_MODEL_SIZE,
                device=device,
                compute_type=compute_type,
            )

        t0 = time.time()
        segments, info = self.model.transcribe(
            audio,
            beam_size=config.STT_BEAM_SIZE,
            language=language or config.STT_LANGUAGE,
            vad_filter=config.STT_VAD_FILTER,
            vad_parameters=dict(
                min_silence_duration_ms=500,
                speech_pad_ms=200,
            ),
        )

        full_text = ""
        segment_list = []
        for seg in segments:
            full_text += seg.text
            segment_list.append({
                "start": seg.start,
                "end": seg.end,
                "text": seg.text.strip(),
            })

        elapsed = time.time() - t0
        detected_lang = info.language if info.language else "en"
        confidence = info.language_probability if info.language_probability else 0.0

        return {
            "text": full_text.strip(),
            "language": detected_lang,
            "confidence": confidence,
            "duration_s": elapsed,
            "segments": segment_list,
        }

    def transcribe(self, audio: np.ndarray, language: str = None) -> dict:
        """
        Transcribe audio to text using configured provider (groq / sarvam / whisper).
        """
        if not self._loaded:
            self.load()

        # Ensure float32 normalized to [-1, 1]
        if audio.dtype == np.int16:
            audio = audio.astype(np.float32) / 32768.0
        elif audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        provider = (os.getenv("STT_PROVIDER") or getattr(config, "STT_PROVIDER", "groq")).strip().lower()
        if provider == "groq" and self._get_groq_key():
            return self._transcribe_groq(audio, language)
        if provider == "sarvam" and getattr(config, "HAS_SARVAM_KEY", False):
            return self._transcribe_sarvam(audio, language)
        return self._transcribe_whisper(audio, language)

    def transcribe_file(self, filepath: str, language: str = None) -> dict:
        """Transcribe from an audio file."""
        import soundfile as sf

        audio, sr = sf.read(filepath, dtype="float32")
        # Resample if needed
        if sr != config.SAMPLE_RATE:
            import torchaudio
            import torch

            audio_tensor = torch.from_numpy(audio).unsqueeze(0)
            resampler = torchaudio.transforms.Resample(sr, config.SAMPLE_RATE)
            audio_tensor = resampler(audio_tensor)
            audio = audio_tensor.squeeze(0).numpy()

        # Convert to mono if stereo
        if audio.ndim > 1:
            audio = audio.mean(axis=1)

        return self.transcribe(audio, language)

    @property
    def is_loaded(self) -> bool:
        return self._loaded
