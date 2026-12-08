"""
Profanity Detection & Multilingual Normalization Service.

Responsibilities:
- Normalize Unicode (NFKC), strip zero-width/control chars, punctuation, casing, leetspeak,
  spaced characters, and repeated characters.
- Handle English, Hindi (Devanagari), Romanized Hindi / Hinglish, and Gujarati.
- Preserve the original transcript verbatim and produce normalized text separately.
- Detect candidate expressions and spelling variants for downstream Context Classification.
- NEVER treat a keyword match as proof of abuse.
"""

from dataclasses import dataclass, field
import re
import unicodedata
from typing import Dict, List, Optional, Tuple

from ai.safety.lexicon import (
    MULTILINGUAL_LEXICON,
    SUPPORTED_SAFETY_LANGUAGES,
)

# Zero-width & invisible formatting characters often used to evade filters
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad]")

# Repeated characters: collapse 3+ repeats to 1, and also prepare a 2-char collapsed form
_REPEAT_3PLUS_RE = re.compile(r"(.)\1{2,}", re.UNICODE)
_REPEAT_2PLUS_RE = re.compile(r"(.)\1+", re.UNICODE)

# Basic leetspeak substitutions for Latin tokens
_LEET_MAP = str.maketrans({
    "0": "o",
    "1": "i",
    "3": "e",
    "4": "a",
    "5": "s",
    "7": "t",
    "8": "b",
    "@": "a",
    "$": "s",
    "!": "i",
})

# Common masked profanity patterns like f*ck, f**k, b*tch, s**t, ch*tiya
_MASKED_PATTERNS: List[Tuple[str, str, str, str]] = [
    # (regex, canonical_term, language, bucket)
    (r"\bf[\W_*]+u?[\W_*]*c[\W_*]*k(?:ing|er|ed|s)?\b", "fuck", "en", "casual_profanity"),
    (r"\bf[\W_*]{1,3}k(?:ing|er|ed)?\b", "fuck", "en", "casual_profanity"),
    (r"\bb[\W_*]+i?[\W_*]*t[\W_*]*c[\W_*]*h\b", "bitch", "en", "severe_insult"),
    (r"\bs[\W_*]+h[\W_*]*i?[\W_*]*t\b", "shit", "en", "casual_profanity"),
    (r"\ba[\W_*]+s[\W_*]*s[\W_*]*h[\W_*]*o?[\W_*]*l[\W_*]*e\b", "asshole", "en", "severe_insult"),
    (r"\bi[\W_*]+d[\W_*]+i[\W_*]+o[\W_*]+t\b", "idiot", "en", "severe_insult"),
    (r"\bc[\W_*]*h[\W_*]*u?[\W_*]*t[\W_*]*i?[\W_*]*y[\W_*]*a\b", "chutiya", "hinglish", "severe_insult"),
    (r"\bb[\W_*]*h[\W_*]*e?[\W_*]*n[\W_*]*c[\W_*]*h[\W_*]*o?[\W_*]*d\b", "bhenchod", "hinglish", "severe_insult"),
    (r"\bm[\W_*]*a?[\W_*]*d[\W_*]*a[\W_*]*r[\W_*]*c[\W_*]*h[\W_*]*o?[\W_*]*d\b", "madarchod", "hinglish", "severe_insult"),
    (r"\bg[\W_*]*a?[\W_*]*n[\W_*]*d[\W_*]*u?\b", "gandu", "hinglish", "severe_insult"),
    (r"\bk[\W_*]*u[\W_*]*t[\W_*]*t[\W_*]*a\b", "kutta", "hinglish", "severe_insult"),
]

# Indic diacritics / nukta normalization for Devanagari & Gujarati
_INDIC_NUKTA_RE = re.compile(r"[\u093c\u0abc]")

# Combining diacritics used to evade Latin filters (e.g. f\u0301u\u0301ck)
# Kept strictly outside Indic Devanagari (\u0900-\u097F) and Gujarati (\u0A80-\u0AFF) ranges.
_LATIN_COMBINING_MARKS_RE = re.compile(r"[\u0300-\u036f\u034f\ufe20-\ufe2f\u1dc0-\u1dff]")

# Common Cyrillic and Greek homoglyphs -> ASCII Latin lookalikes (for Latin-mixed evasion)
_HOMOGLYPH_MAP = str.maketrans({
    "\u0430": "a",  # Cyrillic а
    "\u0435": "e",  # Cyrillic е
    "\u0451": "e",  # Cyrillic ё
    "\u0456": "i",  # Cyrillic і
    "\u04cf": "i",  # Cyrillic ӏ
    "\u04c0": "i",  # Cyrillic Ӏ
    "\u0458": "j",  # Cyrillic ј
    "\u043a": "k",  # Cyrillic к
    "\u043c": "m",  # Cyrillic м
    "\u043e": "o",  # Cyrillic о
    "\u0440": "p",  # Cyrillic р
    "\u0441": "c",  # Cyrillic с
    "\u0455": "s",  # Cyrillic ѕ
    "\u0442": "t",  # Cyrillic т
    "\u0443": "y",  # Cyrillic у
    "\u0445": "x",  # Cyrillic х
    "\u04bb": "h",  # Cyrillic һ
    "\u0501": "d",  # Cyrillic ԁ
    "\u03b1": "a",  # Greek α
    "\u03b2": "b",  # Greek β
    "\u03b5": "e",  # Greek ε
    "\u03b9": "i",  # Greek ι
    "\u03ba": "k",  # Greek κ
    "\u03bd": "v",  # Greek ν
    "\u03bf": "o",  # Greek ο
    "\u03c1": "p",  # Greek ρ
    "\u03c4": "t",  # Greek τ
    "\u03c5": "u",  # Greek υ
    "\u03c7": "x",  # Greek χ
})

# Hinglish marker vocabulary when text is Latin script
_HINGLISH_MARKERS = {
    "bhai", "yaar", "tum", "tu", "tera", "teri", "aap", "kya", "hai", "ho",
    "nahi", "mat", "kar", "karo", "dunga", "dega", "bol", "bolo", "abe",
    "saala", "chutiya", "bhenchod", "madarchod", "harami", "kamina", "gandu",
    "bakwas", "mast", "faadu", "jaan", "maar", "aukat", "pagal",
}

_GUJARATI_ROMAN_MARKERS = {
    "tame", "tamne", "tane", "tari", "taro", "nathi", "chhe", "che",
    "gandu", "gando", "bhosdina", "lodu", "dafol", "gadhedo", "nakhish",
    "marish", "maari", "shu", "kem", "cho",
}


@dataclass
class CandidateDetectionResult:
    original_text: str
    normalized_text: str
    collapsed_text: str
    detected_language: str
    is_candidate: bool
    matched_terms: List[str] = field(default_factory=list)
    matched_buckets: Dict[str, List[str]] = field(default_factory=dict)
    highest_lexicon_severity: str = "none"  # none | low | medium | high | critical
    is_partial_segment: bool = False

    def to_dict(self) -> dict:
        return {
            "original_text": self.original_text,
            "normalized_text": self.normalized_text,
            "collapsed_text": self.collapsed_text,
            "detected_language": self.detected_language,
            "is_candidate": self.is_candidate,
            "matched_terms": list(self.matched_terms),
            "matched_buckets": {k: list(v) for k, v in self.matched_buckets.items()},
            "highest_lexicon_severity": self.highest_lexicon_severity,
            "is_partial_segment": self.is_partial_segment,
        }


# Innocent words that 2-char repeat collapsing must never turn into profanity candidates
_COLLAPSE_EXCLUSIONS = {
    "sale", "sales", "sala", "book", "cool", "pass", "hello", "shell",
    "sheet", "shirt", "good", "food", "wood", "look", "took", "room",
    "soon", "tool", "pool", "foot", "root", "boot", "loop", "noon",
}


class ProfanityDetectorService:
    """
    Normalizes multilingual transcripts and identifies candidate profanity/harassment/threat terms.
    Does NOT make enforcement or blocklist decisions.
    """

    def __init__(self, custom_lexicon: Optional[Dict[str, Dict[str, List[str]]]] = None):
        self.lexicon = custom_lexicon if custom_lexicon is not None else MULTILINGUAL_LEXICON

    @staticmethod
    def _fold_homoglyphs_and_diacritics(text: str) -> str:
        """
        Strips Latin combining diacritics (including precomposed Latin accents like 'ú')
        and folds Cyrillic/Greek confusable homoglyphs while preserving Devanagari and Gujarati.
        """
        if not text:
            return ""
        out_chars: List[str] = []
        for ch in unicodedata.normalize("NFKC", text):
            cp = ord(ch)
            # Preserve Devanagari and Gujarati scripts intact
            if 0x0900 <= cp <= 0x097F or 0x0A80 <= cp <= 0x0AFF:
                out_chars.append(ch)
                continue
            # Decompose precomposed Latin-extended characters to strip diacritics (e.g., ú -> u)
            decomposed = unicodedata.normalize("NFD", ch)
            stripped = _LATIN_COMBINING_MARKS_RE.sub("", decomposed)
            out_chars.append(stripped)
        return "".join(out_chars).lower().translate(_HOMOGLYPH_MAP)

    @staticmethod
    def normalize_text(text: str) -> Tuple[str, str]:
        """
        Preserves original text elsewhere and returns (normalized_text, collapsed_text).
        - NFKC Unicode normalization + Cyrillic/Greek homoglyph folding + Latin diacritic stripping
        - Removes zero-width evasion characters and Indic nuktas
        - Lowercases
        - Applies basic leetspeak normalization on alphanumeric tokens
        - Collapses spaced single characters (e.g. 'i d i o t' -> 'idiot')
        - Collapses 3+ repeated characters -> 1 char, plus 2+ repeats -> 1 char
        """
        if not text:
            return "", ""

        # 1. Unicode NFKC, fold confusables/Latin diacritics, strip invisible chars
        cleaned = _ZERO_WIDTH_RE.sub("", text)
        cleaned = ProfanityDetectorService._fold_homoglyphs_and_diacritics(cleaned)
        cleaned = _INDIC_NUKTA_RE.sub("", cleaned).strip()

        # 2. Keep a punctuation-stripped version for token matching (preserve Indic scripts & quotes info separately)
        # Replace separators inside words like i.d.i.o.t or f-u-c-k when surrounded by letters
        spaced_collapsed = re.sub(
            r"(?<=\b[a-z0-9])\s+(?=[a-z0-9]\b)",
            "",
            cleaned,
        )
        # Also remove inline dots/hyphens/underscores between single letters (i.d.i.o.t -> idiot)
        dot_collapsed = re.sub(
            r"(?<=[a-z0-9])[._\-]+(?=[a-z0-9](?:[._\-]+|$|\s))",
            "",
            spaced_collapsed,
        )

        # 3. Apply leetspeak map only to tokens that contain letters (avoid corrupting plain phone numbers)
        tokens = re.findall(r"[\w\u0900-\u097F\u0A80-\u0AFF]+|[^\w\s]", dot_collapsed)
        norm_tokens: List[str] = []
        for tok in tokens:
            if re.search(r"[a-z]", tok) and any(ch in tok for ch in "0134578@$!"):
                norm_tokens.append(tok.translate(_LEET_MAP))
            else:
                norm_tokens.append(tok)

        normalized = re.sub(r"\s+", " ", " ".join(norm_tokens)).strip()
        # Collapse 3+ repeated characters (e.g., "idddiiiooottt" -> "idiot", "fuuuuck" -> "fuck")
        # and 2+ repeated characters in collapsed_text (handles "fuuck", "gaaandu", "idiiot")
        normalized_3 = _REPEAT_3PLUS_RE.sub(r"\1", normalized)
        collapsed = _REPEAT_2PLUS_RE.sub(r"\1", normalized_3)

        # Normalize spaces around punctuation back to clean spacing
        normalized_3 = re.sub(r"\s+", " ", normalized_3).strip()
        collapsed = re.sub(r"\s+", " ", collapsed).strip()
        return normalized_3, collapsed

    @staticmethod
    def detect_language(text: str, language_hint: Optional[str] = None) -> str:
        """Detects en / hi / hinglish / gu from script and lexical markers."""
        raw = (text or "").strip()
        hint = (language_hint or "").strip().lower()
        if hint in ("hi-in", "hindi"):
            hint = "hi"
        elif hint in ("gu-in", "gujarati"):
            hint = "gu"
        elif hint in ("en-in", "en-us", "english"):
            hint = "en"

        if not raw:
            return hint if hint in SUPPORTED_SAFETY_LANGUAGES else "en"

        non_space = re.sub(r"\s+", "", raw)
        total = max(len(non_space), 1)
        gu_chars = sum(1 for c in non_space if "\u0A80" <= c <= "\u0AFF")
        hi_chars = sum(1 for c in non_space if "\u0900" <= c <= "\u097F")

        if gu_chars / total > 0.12 or gu_chars >= 2:
            return "gu"
        if hi_chars / total > 0.12 or hi_chars >= 2:
            return "hi"

        # Latin script: check Gujarati Romanized vs Hinglish vs English
        words = set(re.findall(r"[a-z]+", raw.lower()))
        if words & _GUJARATI_ROMAN_MARKERS:
            return "gu"
        if len(words & _HINGLISH_MARKERS) >= 1 and (
            any(w in words for w in ("tu", "tum", "tera", "teri", "aap", "bhai", "yaar", "kya", "hai", "nahi", "chutiya", "bhenchod", "madarchod", "harami", "kamina", "gandu", "dunga", "maar", "jaan"))
        ):
            return "hinglish"

        if hint in SUPPORTED_SAFETY_LANGUAGES:
            return hint
        return "en"

    @staticmethod
    def _contains_term(haystack: str, term: str) -> bool:
        """Boundary-aware term matching supporting both Latin and Indic scripts."""
        if not haystack or not term:
            return False
        t = term.lower().strip()
        if not t:
            return False
        # For ASCII terms, require word boundaries so 'ass' doesn't match 'class' or 'pass'
        if all(ord(c) < 128 for c in t):
            pattern = r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])"
            return bool(re.search(pattern, haystack))
        # For Indic Unicode terms, match bounded by whitespace/punctuation/string edges (never raw substrings)
        pattern = r"(?<![\w\u0900-\u097F\u0A80-\u0AFF])" + re.escape(t) + r"(?![\w\u0900-\u097F\u0A80-\u0AFF])"
        return bool(re.search(pattern, haystack))

    def detect_candidates(
        self,
        text: str,
        language_hint: Optional[str] = None,
        is_partial: bool = False,
    ) -> CandidateDetectionResult:
        """
        Normalizes `text` while preserving `original_text`, and returns candidate matches.
        """
        original = text or ""
        normalized, collapsed = self.normalize_text(original)
        detected_lang = self.detect_language(original, language_hint=language_hint)

        # Also prepare an alphanumeric-only variant of collapsed & normalized to catch punctuation-split words
        alpha_norm = re.sub(r"[^\w\s\u0900-\u097F\u0A80-\u0AFF]", " ", normalized)
        alpha_norm = re.sub(r"\s+", " ", alpha_norm).strip()
        alpha_collapsed = re.sub(r"[^\w\s\u0900-\u097F\u0A80-\u0AFF]", " ", collapsed)
        alpha_collapsed = re.sub(r"\s+", " ", alpha_collapsed).strip()

        matched_terms: List[str] = []
        matched_buckets: Dict[str, List[str]] = {
            "threat": [],
            "harassment": [],
            "severe_insult": [],
            "casual_profanity": [],
        }

        search_spaces = [
            original.lower(),
            normalized,
            alpha_norm,
        ]

        # 1. Check masked obfuscation patterns (f*ck, b*tch, etc.) on folded NFKC and normalized text
        nfkc_lower = ProfanityDetectorService._fold_homoglyphs_and_diacritics(
            _ZERO_WIDTH_RE.sub("", original)
        )
        for pat, canonical, _, bucket in _MASKED_PATTERNS:
            if re.search(pat, nfkc_lower) or re.search(pat, normalized):
                if canonical not in matched_terms:
                    matched_terms.append(canonical)
                if canonical not in matched_buckets[bucket]:
                    matched_buckets[bucket].append(canonical)

        # 2. Check configured multilingual lexicon across all supported languages
        for lang_key, buckets in self.lexicon.items():
            for bucket_name, terms in buckets.items():
                if bucket_name not in matched_buckets:
                    matched_buckets[bucket_name] = []
                for term in terms:
                    _, term_collapsed = self.normalize_text(term)
                    matched = any(self._contains_term(space, term) for space in search_spaces)
                    if not matched:
                        # Controlled 2-repeat match only when collapsed token is >= 4 chars and not an innocent word
                        if (
                            term not in _COLLAPSE_EXCLUSIONS
                            and self._contains_term(alpha_collapsed, term)
                            and not any(
                                self._contains_term(alpha_norm, excl)
                                for excl in _COLLAPSE_EXCLUSIONS
                                if _REPEAT_2PLUS_RE.sub(r"\1", excl) == term
                            )
                        ):
                            matched = True
                        elif (
                            term_collapsed
                            and term_collapsed != term
                            and len(term_collapsed) >= 5
                            and term_collapsed not in _COLLAPSE_EXCLUSIONS
                        ):
                            matched = self._contains_term(alpha_collapsed, term_collapsed)
                    if matched:
                        if term not in matched_terms:
                            matched_terms.append(term)
                        if term not in matched_buckets[bucket_name]:
                            matched_buckets[bucket_name].append(term)

        # Determine highest lexicon severity hint
        if matched_buckets.get("threat"):
            highest = "critical"
        elif matched_buckets.get("severe_insult") or matched_buckets.get("harassment"):
            highest = "high"
        elif matched_buckets.get("casual_profanity"):
            highest = "low"
        else:
            highest = "none"

        # Prune empty buckets for clean output
        clean_buckets = {k: v for k, v in matched_buckets.items() if v}

        return CandidateDetectionResult(
            original_text=original,
            normalized_text=normalized,
            collapsed_text=collapsed,
            detected_language=detected_lang,
            is_candidate=bool(matched_terms),
            matched_terms=matched_terms,
            matched_buckets=clean_buckets,
            highest_lexicon_severity=highest,
            is_partial_segment=bool(is_partial),
        )
