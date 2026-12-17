"""The 15 supported languages and their codes for NLLB (translation) and Tesseract (OCR)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    key: str        # short id used in the app
    name: str       # English name
    native: str     # name in the language itself
    nllb: str       # NLLB-200 language code
    tess: str       # Tesseract language model
    script: str     # Tesseract script model (used for automatic detection)
    rtl: bool = False


LANGUAGES = [
    Language("ar", "Arabic", "العربية", "arb_Arab", "ara", "Arabic", True),
    Language("en", "English", "English", "eng_Latn", "eng", "Latin"),
    Language("fr", "French", "Français", "fra_Latn", "fra", "Latin"),
    Language("de", "German", "Deutsch", "deu_Latn", "deu", "Latin"),
    Language("tr", "Turkish", "Türkçe", "tur_Latn", "tur", "Latin"),
    Language("fa", "Farsi", "فارسی", "pes_Arab", "fas", "Arabic", True),
    Language("ru", "Russian", "Русский", "rus_Cyrl", "rus", "Cyrillic"),
    Language("zh", "Chinese", "中文", "zho_Hans", "chi_sim", "HanS"),
    Language("es", "Spanish", "Español", "spa_Latn", "spa", "Latin"),
    Language("it", "Italian", "Italiano", "ita_Latn", "ita", "Latin"),
    Language("pt", "Portuguese", "Português", "por_Latn", "por", "Latin"),
    Language("ur", "Urdu", "اردو", "urd_Arab", "urd", "Arabic", True),
    Language("hi", "Hindi", "हिन्दी", "hin_Deva", "hin", "Devanagari"),
    Language("ja", "Japanese", "日本語", "jpn_Jpan", "jpn", "Japanese"),
    Language("ko", "Korean", "한국어", "kor_Hang", "kor", "Hangul"),
]

BY_KEY = {lang.key: lang for lang in LANGUAGES}
AUTO = "auto"


def get(key: str) -> Language:
    return BY_KEY[key]
