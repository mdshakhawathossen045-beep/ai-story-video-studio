"""
Multi-language support.

detect_language() figures out the script's language from character ranges +
common-word scoring, so the app can pick a matching Edge-TTS voice, use the
right caption font, and tell the AI director what language the script is in.

`auto` in the UI means: detect from the script text automatically.
"""

from __future__ import annotations

import re

# (ISO code -> common stopwords) used for Latin / similar scripts.
_STOPWORDS: dict[str, set[str]] = {
    "en": {"the", "and", "is", "are", "was", "were", "of", "to", "in", "for",
           "with", "on", "it", "that", "this", "you", "he", "she", "not", "as"},
    "es": {"el", "la", "los", "las", "y", "es", "son", "de", "en", "un", "una",
           "que", "por", "para", "con", "se", "no", "al", "del"},
    "de": {"der", "die", "das", "und", "ist", "sind", "ein", "eine", "von",
           "mit", "auf", "fuer", "für", "ueber", "über", "den", "dem", "zu",
           "zur", "zum", "ich", "nicht", "auch", "es", "war", "wurde", "er",
           "sie", "wir", "dass", "aber", "im", "am", "an"},
    "fr": {"le", "la", "les", "et", "est", "sont", "de", "un", "une", "avec",
           "pour", "dans", "sur", "qui", "que", "ne", "pas", "ce", "cette"},
    "it": {"il", "lo", "la", "i", "gli", "e", "sono", "di", "un", "una", "con",
           "per", "in", "che", "non", "del", "ella", "ma"},
    "pt": {"o", "a", "os", "as", "e", "sao", "de", "um", "uma", "com", "para",
           "em", "que", "nao", "por", "do", "da", "mas", "mais"},
    "nl": {"de", "het", "en", "is", "zijn", "een", "van", "met", "voor", "op",
           "dat", "niet", "ik", "wij", "het", "als", "wordt"},
    "sv": {"och", "ar", "att", "det", "en", "ett", "pa", "i", "som", "for",
           "med", "inte", "den", "de", "under", "av"},
    "no": {"og", "er", "a", "det", "en", "et", "pa", "i", "som", "for", "med",
           "ikke", "den", "de", "han", "hun"},
    "da": {"og", "er", "at", "det", "en", "et", "pa", "i", "som", "for", "med",
           "ikke", "den", "de", "jeg", "har"},
    "fi": {"ja", "on", "ovat", "etta", "se", "tassa", "mina", "ei", "ole",
           "kuin", "myos", "joka", "hän", "hänen"},
    "pl": {"i", "jest", "sa", "w", "na", "z", "do", "ze", "to", "nie", "sie",
           "dla", "jak", "ale", "po", "przez"},
    "cs": {"a", "je", "jsou", "v", "na", "z", "do", "ze", "to", "ne", "se",
           "pro", "jako", "ale", "po"},
    "tr": {"ve", "bir", "bu", "da", "de", "ben", "sen", "icin", "gibi", "mi",
           "ne", "ile", "cok", "olmak", "olan"},
    "id": {"dan", "adalah", "itu", "ini", "yang", "dengan", "untuk", "di",
           "ke", "dari", "tidak", "saya", "kami", "itu"},
    "vi": {"và", "là", "cua", "trong", "mot", "nhung", "khong", "rang", "cho",
           "duoc", "nay", "cac", "den", "moi"},
    "ro": {"si", "este", "sunt", "de", "un", "o", "cu", "pentru", "in", "care",
           "nu", "din", "pe", "la", "mai"},
    "hu": {"es", "van", "vannak", "a", "az", "egy", "nem", "hogy", "ez",
           "mert", "de", "ben", "még"},
}

# Cyrillic / Greek-specific stopwords (same script, different language).
_CYRILLIC = {
    "ru": {"и", "не", "что", "это", "он", "она", "в", "на", "с", "по", "для",
           "как", "так", "но", "мы", "вы", "его", "ее", "который", "уже"},
    "uk": {"і", "не", "що", "це", "він", "вона", "в", "на", "з", "по", "для",
           "як", "так", "але", "ми", "ви", "його", "було", "уже", "та"},
    "sr": {"и", "не", "што", "ово", "она", "у", "на", "са", "по", "за", "како",
           "тако", "али", "ми", "ви", "било"},
    "bg": {"и", "не", "че", "това", "той", "тя", "в", "на", "с", "по", "за",
           "как", "така", "но", "ние", "вие"},
}

_GREEK = {"και", "είναι", "σε", "να", "για", "με", "από", "που", "δεν", "το",
           "η", "τον", "την", "μας"}

_HAN_RANGES = [(0x4E00, 0x9FFF), (0x3400, 0x4DBF)]
_HIRAGANA = (0x3040, 0x309F)
_KATAKANA = (0x30A0, 0x30FF)
_HANGUL = (0xAC00, 0xD7AF)
_ARABIC = (0x0600, 0x06FF)
_DEVANAGARI = (0x0900, 0x097F)
_THAI = (0x0E00, 0x0E7F)
_HEBREW = (0x0590, 0x05FF)
_GREEK_R = (0x0370, 0x03FF)
_CYRILLIC_R = (0x0400, 0x04FF)

_NONLETTER = re.compile(r"[^A-Za-zÀ-ÖØ-öø-ÿ]")


def detect_language(text: str | None) -> str:
    """Return an ISO-639-1-ish code for the given text ('auto' resolution)."""
    text = (text or "").strip()
    if not text:
        return "en"
    sample = text[:6000]

    def in_range(ch: str, *ranges: tuple[int, int]) -> bool:
        o = ord(ch)
        return any(a <= o <= b for a, b in ranges)

    def count(cond) -> int:
        return sum(1 for ch in sample if cond(ch))

    han = count(lambda c: in_range(c, *_HAN_RANGES))
    hira = count(lambda c: in_range(c, _HIRAGANA))
    kata = count(lambda c: in_range(c, _KATAKANA))
    hangul = count(lambda c: in_range(c, _HANGUL))
    arab = count(lambda c: in_range(c, _ARABIC))
    deva = count(lambda c: in_range(c, _DEVANAGARI))
    thai = count(lambda c: in_range(c, _THAI))
    hebr = count(lambda c: in_range(c, _HEBREW))
    greek = count(lambda c: in_range(c, _GREEK_R))
    cyr = count(lambda c: in_range(c, _CYRILLIC_R))

    if hira + kata > han and hira + kata > hangul and hira + kata >= 3:
        return "ja"
    if hangul >= 3:
        return "ko"
    if han >= 3:
        return "zh"
    if arab >= 3:
        return "ar"
    if deva >= 3:
        return "hi"
    if thai >= 3:
        return "th"
    if hebr >= 3:
        return "he"
    if greek >= 3:
        return "el"
    if cyr >= 3:
        return _score_stopwords(sample, _CYRILLIC, default="ru")

    return _score_stopwords(sample, _STOPWORDS, default="en")


def _score_stopwords(text: str, table: dict[str, set[str]], default: str) -> str:
    toks = [t.lower() for t in _NONLETTER.split(text) if t]
    best, best_n = default, -1
    for lang, words in table.items():
        n = sum(1 for w in words if w in toks)
        if n > best_n:
            best, best_n = lang, n
    if best_n <= 0:
        return default
    return best


# ISO code -> human label (UI dropdown, ordered).
LANG_LABELS: dict[str, str] = {
    "auto": "Auto (detect from script)",
    "en": "English",
    "es": "Spanish",
    "de": "German",
    "fr": "French",
    "it": "Italian",
    "pt": "Portuguese",
    "ru": "Russian",
    "ar": "Arabic",
    "hi": "Hindi",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "tr": "Turkish",
    "nl": "Dutch",
    "pl": "Polish",
    "vi": "Vietnamese",
    "id": "Indonesian",
    "sv": "Swedish",
    "el": "Greek",
    "uk": "Ukrainian",
    "cs": "Czech",
    "ro": "Romanian",
    "hu": "Hungarian",
}


# ISO code -> preferred Edge-TTS locale prefix.
LOCALES: dict[str, str] = {
    "en": "en-US", "es": "es-MX", "de": "de-DE", "fr": "fr-FR", "it": "it-IT",
    "pt": "pt-BR", "ru": "ru-RU", "ar": "ar-EG", "hi": "hi-IN", "zh": "zh-CN",
    "ja": "ja-JP", "ko": "ko-KR", "tr": "tr-TR", "nl": "nl-NL", "pl": "pl-PL",
    "vi": "vi-VN", "id": "id-ID", "sv": "sv-SE", "el": "el-GR", "uk": "uk-UA",
    "cs": "cs-CZ", "ro": "ro-RO", "hu": "hu-HU", "bn": "bn-IN", "ta": "ta-IN",
    "te": "te-IN", "mr": "mr-IN", "gu": "gu-IN", "kn": "kn-IN", "ms": "ms-MY",
    "th": "th-TH", "he": "he-IL", "fa": "fa-IR", "sw": "sw-KE", "ur": "ur-PK",
    "da": "da-DK", "no": "nb-NO", "sv": "sv-SE", "fi": "fi-FI", "bg": "bg-BG",
    "sr": "sr-RS",
}


def locale_for_lang(lang: str | None) -> str:
    return LOCALES.get((lang or "en").lower(), "en-US")


def font_for_lang(lang: str | None) -> str:
    """Pick a Windows caption font that fully covers the script's script."""
    if lang in ("zh", "ja", "ko"):
        return "Microsoft YaHei"
    return "Segoe UI"