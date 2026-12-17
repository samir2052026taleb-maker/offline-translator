"""Light-weight, offline language detection for the 15 supported languages.

It looks at which alphabet the text uses, then at letters and common words that
are special to one language. Good enough to pick the source language of a
paragraph; the user can always choose the language by hand.
"""
import re
from collections import Counter

_RANGES = {
    "arabic": r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]",
    "cyrillic": r"[\u0400-\u04FF]",
    "devanagari": r"[\u0900-\u097F]",
    "hangul": r"[\uAC00-\uD7AF\u1100-\u11FF]",
    "kana": r"[\u3040-\u30FF]",
    "han": r"[\u4E00-\u9FFF]",
    "latin": r"[A-Za-z\u00C0-\u024F]",
}

_LATIN_WORDS = {
    "en": "the and is are of to in that it you was for with this have not be".split(),
    "fr": "le la les et est des une un que pas pour dans ce qui sur avec je vous".split(),
    "de": "der die das und ist nicht ich ein eine zu mit den sie es auf für".split(),
    "tr": "ve bir bu da de için ile çok ama gibi ne var değil ben sen olarak".split(),
    "es": "el la los las y es en que un una por con no para del se lo".split(),
    "it": "il la di che e è un una per non con sono del della gli le".split(),
    "pt": "o a os as e é de que um uma não para com do da em se".split(),
}
_LATIN_CHARS = {"tr": "ğışİŞ", "de": "äöüßÄÖÜ", "fr": "çèêëàâîïôœùû", "es": "ñ¿¡áíóú", "pt": "ãõç", "it": "àèìòù"}


def detect(text: str) -> str:
    """Return the key of the most likely language (defaults to English)."""
    sample = text[:4000]
    counts = {name: len(re.findall(rx, sample)) for name, rx in _RANGES.items()}
    script = max(counts, key=counts.get)
    if counts[script] == 0:
        return "en"
    if script == "arabic":
        if re.search(r"[ٹڈڑںےۓھ]", sample):
            return "ur"
        persian = len(re.findall(r"[پچژگ]", sample)) * 2 + len(re.findall(r"[کی]", sample))
        arabic = len(re.findall(r"[ةإأؤ]", sample)) * 2
        words = re.findall(r"[\u0600-\u06FF]+", sample)
        fa_words = {"است", "این", "را", "که", "من", "می", "نمی", "خیلی", "برای", "هم", "میخواد", "دیگه", "بود", "شد"}
        ar_words = {"في", "من", "على", "إلى", "الذي", "التي", "هذا", "كان", "لا", "ما", "أن", "إن", "لك", "عن"}
        persian += 3 * sum(w in fa_words or w.startswith(("می", "نمی")) for w in words)
        arabic += 3 * sum(w in ar_words for w in words) + 2 * sum(w.startswith("ال") for w in words)
        return "fa" if persian > arabic else "ar"
    if script == "cyrillic":
        return "ru"
    if script == "devanagari":
        return "hi"
    if script == "hangul":
        return "ko"
    if script in ("kana", "han"):
        return "ja" if counts["kana"] > 0 else "zh"
    words = Counter(re.findall(r"[a-zà-ÿğışçœ]+", sample.lower()))
    scores = {k: sum(words[w] for w in ws) for k, ws in _LATIN_WORDS.items()}
    for k, chars in _LATIN_CHARS.items():
        scores[k] += sum(sample.count(c) for c in chars) * 0.5
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "en"
