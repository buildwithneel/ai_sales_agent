"""
Shared Multilingual Language Detection & Mid-Call Language Switch Resolver.
Supports seamless switching between English (en), Hindi (hi), Gujarati (gu), and Marathi (mr)
across both browser voice calls (PipelineOrchestrator) and Twilio PSTN calls (telephony.py).
"""

import re
from typing import Optional

SUPPORTED_LANG_CODES = {"en", "hi", "gu", "mr"}

# Distinct Marathi words in Devanagari (vs Hindi)
_MARATHI_WORDS = {
    "आहे", "आहेत", "नाही", "नाहीत", "मला", "तुम्ही", "तुम्हाला", "आमच्या", "आमचे",
    "तुमच्या", "तुमचे", "माझ्या", "माझे", "सांगा", "बोला", "पाहिजे", "माहिती", "बद्दल",
    "मध्ये", "नको", "कसे", "कसा", "कशी", "काय", "होय", "करतो", "करते", "करतात",
    "ठेवा", "पाठवा", "समजले", "बरोबर", "ठिक", "ठीक", "आम्ही", "त्यांना", "कधी",
}

# Distinct Hindi words in Devanagari (vs Marathi)
_HINDI_WORDS = {
    "हूँ", "हूं", "हैं", "है", "नहीं", "मुझे", "आप", "आपको", "हमारी", "हमारे",
    "तुम्हारी", "मेरा", "मेरी", "कैसे", "कैसा", "कैसी", "बताइए", "बताओ", "चाहिए",
    "बोलो", "बोलिए", "बोलना", "करते", "करता", "सकते", "सकता", "सकती", "में",
    "क्या", "जी", "हाँ", "हां", "हम", "कब", "कहाँ", "क्यों", "समझा", "समझिए",
}

# Short English acknowledgments that should NOT accidentally flip a HI/GU/MR call to English
_SHORT_BACKCHANNELS = {
    "ok", "okay", "yes", "yeah", "yep", "no", "nope", "hmm", "hm", "uh",
    "uh-huh", "right", "sure", "hello", "hi", "hey", "thanks", "thank", "good",
}

# Explicit language switch requests (checked in priority order across all scripts)
_SWITCH_PATTERNS = [
    (
        "gu",
        [
            r"(?:in|to|speak|talk|switch(?:\s+to)?|reply\s+in|respond\s+in|use)\s+gujarati",
            r"gujarati\s+(?:please|ma|maa|mein|me|madhe|bol|bolo|vaat|vat|baat|में|માં|મા|બોલો|વાત|बोलो|बात)",
            r"gujaratima",
            r"ગુજરાતી",
            r"गुजराती",
        ],
    ),
    (
        "mr",
        [
            r"(?:in|to|speak|talk|switch(?:\s+to)?|reply\s+in|respond\s+in|use)\s+marathi",
            r"marathi\s+(?:please|madhe|madhye|mein|me|bol|bola|baat|मध्ये|मधे|में|बोला|सांगा|बोलो|बात)",
            r"marathit",
            r"मराठी",
            r"મરાઠી",
        ],
    ),
    (
        "hi",
        [
            r"(?:in|to|speak|talk|switch(?:\s+to)?|reply\s+in|respond\s+in|use)\s+hindi",
            r"hindi\s+(?:please|mein|me|mai|ma|madhe|bol|bolo|baat|batao|में|मे|बोला|बोलो|बोलिए|बात|बताओ|बताइए)",
            r"hindime",
            r"हिंदी",
            r"हिन्दी",
            r"હિન્દી",
        ],
    ),
    (
        "en",
        [
            r"(?:in|to|speak|talk|switch(?:\s+to)?|reply\s+in|respond\s+in|use)\s+english",
            r"english\s+(?:please|mein|me|mai|ma|madhe|bol|bolo|bola|baat|vat|में|मे|मध्ये|मधे|માં|મા|बोलो|बोलिए|बोला|बात|बताओ|बताइए|બોલો|વાત)",
            r"अंग्रेजी",
            r"अंग्रेज़ी",
            r"इंग्लिश",
            r"इंगलिश",
            r"इंग्रजी",
            r"અંગ્રેજી",
            r"ઈંગ્લિશ",
            r"ઇંગ્લિશ",
        ],
    ),
]

# Romanized casual phrases when STT outputs Latin script for Indic speech
_ROMAN_HINTS = {
    "gu": ("kem cho", "su thayu", "gujarati ma", "mane samjavo", "tame ", "shu ", "nathi", "tamne"),
    "mr": ("kasa kay", "kashi ahes", "kay mhanta", "mala sanga", "tumhi ", "aahe", "nahi", "pahije"),
    "hi": ("kya haal", "kaise ho", "mujhe batao", "aap ", "nahi", "chahiye", "samjhao", "boliye"),
}


def normalize_lang_code(lang: Optional[str], default: str = "en") -> str:
    """Normalize language names/BCP-47 tags to 'en', 'hi', 'gu', or 'mr'."""
    if not lang:
        return default
    clean = str(lang).strip().lower()
    mapping = {
        "en": "en",
        "en-in": "en",
        "en-us": "en",
        "english": "en",
        "hi": "hi",
        "hi-in": "hi",
        "hindi": "hi",
        "hinglish": "hi",
        "gu": "gu",
        "gu-in": "gu",
        "gujarati": "gu",
        "gujlish": "gu",
        "mr": "mr",
        "mr-in": "mr",
        "marathi": "mr",
        "marathlish": "mr",
    }
    if clean in mapping:
        return mapping[clean]
    prefix = clean.split("-")[0]
    return prefix if prefix in SUPPORTED_LANG_CODES else default


def _disambiguate_devanagari(
    transcript: str,
    stt_lang: Optional[str],
    fallback_lang: str,
) -> str:
    """Disambiguate Hindi vs Marathi when Devanagari script is detected."""
    words = set(re.findall(r"[\u0900-\u097F]+", transcript))
    mr_hits = len(words & _MARATHI_WORDS)
    hi_hits = len(words & _HINDI_WORDS)

    if mr_hits > hi_hits:
        return "mr"
    if hi_hits > mr_hits:
        return "hi"
    if stt_lang in ("mr", "hi"):
        return stt_lang
    if fallback_lang in ("mr", "hi"):
        return fallback_lang
    return "hi"


def resolve_turn_language(
    transcript: str,
    stt_language: Optional[str] = None,
    fallback_language: str = "en",
) -> str:
    """
    Determine the effective conversation language for a turn across EN, HI, GU, MR.

    Priority:
    1. Explicit user switch directive in any script (e.g. 'Speak in Gujarati', 'हिंदी में बोलो', 'मराठीत बोला', 'English please')
    2. Unicode script detection (Gujarati -> 'gu', Devanagari -> disambiguated 'hi' vs 'mr')
    3. STT-detected language (respecting short non-English backchannel protection)
    4. Romanized phrase hints
    5. Fallback session language
    """
    text = (transcript or "").strip()
    fallback = normalize_lang_code(fallback_language, default="en")
    if not text:
        return fallback

    lower = text.lower()
    stt_norm = normalize_lang_code(stt_language, default="") if stt_language else ""

    # 1. Explicit language switch requests
    for target_lang, patterns in _SWITCH_PATTERNS:
        for pat in patterns:
            if re.search(pat, lower):
                return target_lang

    # Standalone single/two-word switch command like "Gujarati", "Hindi", "Marathi", "English"
    stripped_words = re.sub(r"[^\w\s]", "", lower).split()
    if len(stripped_words) <= 2:
        for w in stripped_words:
            if w in ("hindi", "हिन्दी", "हिंदी"):
                return "hi"
            if w in ("gujarati", "gujrati", "ગુજરાતી"):
                return "gu"
            if w in ("marathi", "मराठी"):
                return "mr"
            if w in ("english", "अंग्रेजी", "इंग्लिश", "इंग्रजी", "અંગ્રેજી"):
                return "en"

    # 2. Script detection (count against non-whitespace chars so mixed turns still trigger)
    non_space = re.sub(r"\s+", "", text)
    total = max(len(non_space), 1)
    gujarati_chars = sum(1 for c in non_space if "\u0A80" <= c <= "\u0AFF")
    devanagari_chars = sum(1 for c in non_space if "\u0900" <= c <= "\u097F")

    if gujarati_chars / total > 0.15:
        return "gu"
    if devanagari_chars / total > 0.15:
        return _disambiguate_devanagari(text, stt_norm, fallback)

    # 3. Romanized phrase hints (e.g., when STT outputs Latin script for Indic phrases)
    for lang_code, markers in _ROMAN_HINTS.items():
        if any(m in lower for m in markers):
            return lang_code

    # 4. STT-detected language
    if stt_norm in SUPPORTED_LANG_CODES:
        if stt_norm == "en" and fallback in ("hi", "gu", "mr"):
            # Guard against accidental flips on 1-word backchannels like "ok" / "yes"
            latin_words = re.findall(r"[a-zA-Z']+", lower)
            if len(latin_words) <= 1 and (not latin_words or latin_words[0] in _SHORT_BACKCHANNELS):
                return fallback
        return stt_norm

    return fallback
