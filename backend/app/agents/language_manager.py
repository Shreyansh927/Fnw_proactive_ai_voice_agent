from __future__ import annotations

import re
from dataclasses import dataclass, field

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
LATIN_RE = re.compile(r"[A-Za-z]")

# Strong Hinglish/Roman-Hindi markers (kept small to avoid false positives)
HINGLISH_MARKERS = {
    "yaar", "acha", "accha", "theek", "thik", "hai", "hain", "kya", "kyun", "kyu",
    "kaise", "kaisa", "kaisi", "mujhe", "mera", "meri", "mere", "tum", "aap",
    "nahi", "nahin", "haan", "han", "abhi", "kal", "aaj", "kar", "karo", "karna",
    "samjha", "samjhao", "samajh", "batao", "bata", "dekho", "dekh", "chahiye",
    "wala", "wali", "wale", "mein", "mai", "ho", "raha", "rahi", "rahe", "tha",
    "thi", "the", "ga", "gi", "ge", "ko", "se", "pe", "par", "aur", "lekin",
    "matlab", "bhai", "please", "plz", "hota", "hoti", "hote",
}


def _normalize_lang_code(lang: str | None) -> str | None:
    if not lang:
        return None
    l = str(lang).strip().lower().replace("_", "-")
    if not l:
        return None
    if l in {"hi", "hin", "hindi"}:
        return "hi"
    if l in {"en", "eng", "english"}:
        return "en"
    if l in {"mr", "mar", "marathi"}:
        return "mr"
    if "-" in l:
        base = l.split("-", 1)[0]
        if base in {"hi", "en", "mr"}:
            return base
        return base
    return l


def detect_script_language(text: str) -> str | None:
    t = (text or "").strip()
    if not t:
        return None
    has_dev = bool(DEVANAGARI_RE.search(t))
    has_lat = bool(LATIN_RE.search(t))
    if has_dev and has_lat:
        return "mixed"
    if has_dev:
        # Devanagari is used by Hindi/Marathi and others; without dictionary, treat as hi-family.
        # STT language hint can refine to mr.
        return "hi"
    if has_lat:
        tokens = re.findall(r"[A-Za-z']+", t.lower())
        marker_hits = sum(1 for tok in tokens if tok in HINGLISH_MARKERS)
        if marker_hits >= 2 or (marker_hits >= 1 and len(tokens) <= 8):
            return "mixed"
        return "en"
    return None


@dataclass
class LanguageState:
    default_language: str = "auto"  # auto|en|hi|mixed|mr
    supported_languages: set[str] = field(default_factory=lambda: {"en", "hi", "mr"})
    enable_code_switching: bool = True
    detected_language: str | None = None
    preferred_response_language: str = "auto"  # auto|en|hi|mixed|mr
    last_user_text: str = ""
    last_tts_language: str | None = None

    def note_user_utterance(self, text: str, stt_language: str | None = None) -> str:
        text = (text or "").strip()
        self.last_user_text = text
        explicit = self._explicit_language_instruction(text)
        stt_norm = _normalize_lang_code(stt_language)
        script_lang = detect_script_language(text)

        if explicit:
            self.preferred_response_language = explicit
            self.detected_language = explicit
            return explicit

        resolved = "en"
        if self.default_language in {"en", "hi", "mixed", "mr"} and self.preferred_response_language == "auto" and not text:
            resolved = self.default_language
        elif script_lang == "mixed":
            resolved = "mixed" if self.enable_code_switching else (stt_norm or self.detected_language or "en")
        elif script_lang == "hi":
            # If STT reports Marathi for Devanagari text, honor it.
            resolved = "mr" if stt_norm == "mr" else "hi"
        elif script_lang == "en":
            resolved = "en"
            if stt_norm in {"hi", "mr"} and self.enable_code_switching:
                resolved = "mixed"
        elif stt_norm in {"hi", "en", "mr"}:
            resolved = stt_norm
        elif self.detected_language:
            resolved = self.detected_language
        elif self.default_language in {"en", "hi", "mixed", "mr"}:
            resolved = self.default_language
        else:
            resolved = "en"

        if resolved not in {"en", "hi", "mixed", "mr"}:
            resolved = "en"
        if resolved in {"hi", "en", "mr"} and resolved not in self.supported_languages:
            resolved = "en"

        self.detected_language = resolved
        return resolved

    def response_language(self) -> str:
        if self.preferred_response_language in {"en", "hi", "mixed", "mr"}:
            return self.preferred_response_language
        return self.detected_language or (self.default_language if self.default_language in {"en", "hi", "mixed", "mr"} else "en")

    def tts_language_code(self) -> str:
        lang = self.response_language()
        if lang == "hi":
            code = "hi-IN"
        elif lang == "mr":
            code = "mr-IN"
        elif lang == "mixed":
            txt = self.last_user_text or ""
            if DEVANAGARI_RE.search(txt):
                code = "hi-IN"
            else:
                code = "en-IN" if not self.enable_code_switching else "hi-IN"
        else:
            code = "en-IN"
        self.last_tts_language = code
        return code

    @staticmethod
    def _explicit_language_instruction(text: str) -> str | None:
        raw = text or ""
        t = raw.lower()
        if "अंग्रेजी में" in raw or "english में" in t:
            return "en"
        if "हिंदी में" in raw or "hindi में" in t:
            return "hi"
        if "मराठी" in raw or "marathi" in t:
            if re.search(r"\b(reply|respond|answer|speak|talk|switch|explain|in)\b|में|बोला|बोल", t):
                return "mr"
        if re.search(r"\b(reply|respond|answer|speak|talk|switch|explain)\b.*\b(in\s+)?english\b", t) or re.search(r"\bin english\b", t):
            return "en"
        if re.search(r"\b(reply|respond|answer|speak|talk|switch|explain)\b.*\b(in\s+)?hindi\b", t) or re.search(r"\bin hindi\b", t):
            return "hi"
        if re.search(r"\b(reply|respond|answer|speak|talk|switch|explain)\b.*\b(in\s+)?marathi\b", t) or re.search(r"\bin marathi\b", t):
            return "mr"
        if re.search(r"\b(hinglish)\b", t):
            return "mixed"
        return None
