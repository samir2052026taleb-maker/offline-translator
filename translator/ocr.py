"""Reading text from images, including low-quality photos and scans.

Each image is cleaned up in several ways (enlarged, denoised, uneven light
removed, light-on-dark inverted, thresholded) and Tesseract reads every
version; the version Tesseract is most confident about wins.
"""
import csv
import difflib
import io
import os
import re
import subprocess
import sys
import tempfile
from typing import List, Optional, Tuple

import cv2
import numpy as np

from . import languages, models, paths

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


_ENV = dict(os.environ, OMP_THREAD_LIMIT="1")   # we run several Tesseracts side by side instead
_WORKERS = max(1, min(4, (os.cpu_count() or 2) - 1))


def _tesseract(args: List[str]) -> str:
    cmd = [paths.tesseract_exe()] + args
    res = subprocess.run(cmd, capture_output=True, creationflags=_NO_WINDOW, env=_ENV)
    return res.stdout.decode("utf-8", errors="replace")


def load_image(path_or_array) -> np.ndarray:
    if isinstance(path_or_array, np.ndarray):
        img = path_or_array
    else:
        data = np.fromfile(str(path_or_array), dtype=np.uint8)   # works with non-English file names
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Cannot open image: {path_or_array}")
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img


def _base(gray: np.ndarray) -> np.ndarray:
    # light text on a dark background -> make it dark text on light
    if np.mean(gray) < 110:
        gray = 255 - gray
    longest = max(gray.shape)
    if longest < 1800:          # small / low-resolution picture: enlarge so letters are big enough
        s = 1800 / longest
        gray = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    elif longest > 3500:        # huge photo: shrink, it only slows things down
        s = 3500 / longest
        gray = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return gray


def _deskew(img: np.ndarray) -> np.ndarray:
    inv = 255 - img
    coords = np.column_stack(np.where(inv > 128))
    if len(coords) < 500:
        return img
    angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
    angle = angle - 90 if angle > 45 else angle
    if abs(angle) < 0.5 or abs(angle) > 15:
        return img
    h, w = img.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)


def variants(gray: np.ndarray, deep: bool):
    g = _base(gray)
    d = cv2.fastNlMeansDenoising(g, h=10)
    flat = cv2.divide(d, cv2.medianBlur(d, 51), scale=255)       # removes shadows, paper texture
    _, otsu = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    out = {"otsu": otsu, "flat": flat}
    straight = _deskew(otsu)
    if straight is not otsu:
        out["straightened"] = straight
    if deep:
        out["adaptive"] = cv2.adaptiveThreshold(d, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                                cv2.THRESH_BINARY, 41, 15)
        out["gray"] = d
        sharp = cv2.addWeighted(d, 1.8, cv2.GaussianBlur(d, (0, 0), 3), -0.8, 0)
        out["sharp"] = sharp
    return out


def _is_fragment(line: str, others) -> bool:
    """True when a line is a broken duplicate of a longer neighbouring line."""
    a = re.sub(r"\W", "", line)
    if len(a) < 3:
        return False
    for other in others:
        b = re.sub(r"\W", "", other)
        if other is line or len(b) <= len(a):
            continue
        m = difflib.SequenceMatcher(None, a, b).find_longest_match(0, len(a), 0, len(b))
        if m.size >= 0.7 * len(a):
            return True
    return False


def _run(img: np.ndarray, lang: str, psm: int) -> Tuple[float, str]:
    with tempfile.TemporaryDirectory() as tmp:
        f = os.path.join(tmp, "page.png")
        cv2.imwrite(f, img)
        tsv = _tesseract([f, "stdout", "--tessdata-dir", str(paths.tessdata_dir()), "-l", lang,
                          "--psm", str(psm), "-c", "tessedit_create_tsv=1", "-c", "preserve_interword_spaces=1"])
    rows = [r for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
            if r.get("text") and r["text"].strip() and float(r.get("conf", -1)) >= 0]
    grouped = {}
    for r in rows:
        key = (int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))
        grouped.setdefault(key, []).append((r["text"], float(r["conf"])))
    lines = []   # (block/par, text, confidences)
    for (block, par, _), words in grouped.items():
        text = " ".join(w for w, _ in words)
        if len(re.findall(r"[^\W\d_]", text)) < 2:      # drop specks read as stray symbols
            continue
        lines.append(((block, par), text, [c for _, c in words]))
    texts = [t for _, t, _ in lines]
    kept = [ln for ln in lines if not _is_fragment(ln[1], texts)]
    dropped = len(lines) - len(kept)
    confs = [c for _, _, cs in kept for c in cs]
    if not confs:
        return 0.0, ""
    score = float(np.mean(confs)) * min(1.0, len(confs) / 8) - 6 * dropped
    out, last = [], None
    for bp, text, _ in kept:
        if last is not None and bp != last:
            out.append("")
        out.append(text)
        last = bp
    return score, "\n".join(out)


def detect_script(img: np.ndarray) -> Optional[str]:
    models.ensure_tessdata(["osd"])
    with tempfile.TemporaryDirectory() as tmp:
        f = os.path.join(tmp, "page.png")
        cv2.imwrite(f, img)
        out = _tesseract([f, "stdout", "--tessdata-dir", str(paths.tessdata_dir()), "--psm", "0"])
    for line in out.splitlines():
        if line.startswith("Script:"):
            return line.split(":", 1)[1].strip()
    return None


_SCRIPT_MAP = {"Arabic": "Arabic", "Latin": "Latin", "Cyrillic": "Cyrillic", "Han": "HanS",
               "Japanese": "Japanese", "Katakana": "Japanese", "Hiragana": "Japanese",
               "Hangul": "Hangul", "Devanagari": "Devanagari"}


# language models used when the source language is "Auto"; the specific
# models read better than the generic script models where we have them
_SCRIPT_LANGS = {"Arabic": ["ara", "fas"], "Cyrillic": ["rus", "eng"], "HanS": ["chi_sim", "eng"],
                 "Japanese": ["jpn", "eng"], "Hangul": ["kor", "eng"], "Devanagari": ["hin", "eng"],
                 "Latin": ["script/Latin"]}


def ocr_languages(src: str, sample: np.ndarray) -> str:
    """Tesseract language string for the chosen source language."""
    if src != languages.AUTO:
        lang = languages.get(src)
        names = [lang.tess] + ([] if lang.tess == "eng" else ["eng"])
        models.ensure_tessdata(names)
        return "+".join(names)
    small = _base(sample)
    if max(small.shape) > 2000:
        f = 2000 / max(small.shape)
        small = cv2.resize(small, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    script = _SCRIPT_MAP.get(detect_script(small) or "", None) or "Latin"
    names = _SCRIPT_LANGS.get(script, [f"script/{script}"])
    models.ensure_tessdata(names)
    return "+".join(names)


def read_image(image, src: str = languages.AUTO, deep: bool = False,
               lang: Optional[str] = None, cancelled=None) -> Tuple[str, float]:
    """OCR one image. Returns (text, confidence 0-100).

    Quick path first (two clean-ups read side by side). Only if the result looks
    unsure, or Deep scan is on, more clean-ups and layouts are tried.
    """
    from concurrent.futures import ThreadPoolExecutor
    gray = load_image(image)
    lang = lang or ocr_languages(src, gray)
    vs = variants(gray, True)
    first = ["otsu", "flat"]
    rest = [k for k in vs if k not in first]

    def attempt(jobs):
        with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
            futs = [(name, psm, pool.submit(_run, vs[name], lang, psm)) for name, psm in jobs]
            return [(f.result()[0], f.result()[1], name, psm) for name, psm, f in futs]

    results = attempt([(n, 6) for n in first])
    best = max(results)
    good_enough = best[0] >= 75
    if cancelled and cancelled():
        raise InterruptedError
    if deep or not good_enough:
        results += attempt([(n, 6) for n in rest] + [(best[2], 4)])
        best = max(results)
    return best[1].strip(), max(0.0, best[0])
