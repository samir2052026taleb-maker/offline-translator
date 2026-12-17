"""Offline translation with Meta's NLLB-200 model running on CTranslate2."""
import os
import re
import threading
from typing import Callable, List, Optional

from . import languages, models
from .detect import detect


def normalize(text: str, src: str) -> str:
    """Fix common OCR artefacts before translating."""
    text = re.sub(r"\s*\.\s*\.(\s*\.)*", "..", text)          # ". ." -> ".."
    if src in ("fa", "ur"):                                   # Arabic letter forms -> Persian
        text = text.replace("ي", "ی").replace("ك", "ک")
    return text


def tidy(text: str) -> str:
    """Remove tokenizer spacing artefacts such as "I 'm" or "word ."."""
    text = re.sub(r" (['’])(s|m|re|ve|ll|d|t)\b", r"\1\2", text)
    text = re.sub(r"(\w) n't\b", r"\1n't", text)
    text = re.sub(r" +([.,!?;:%)])", r"\1", text)
    text = re.sub(r"([(]) +", r"\1", text)
    return text


class Translator:
    def __init__(self, model_key: str):
        import ctranslate2
        import sentencepiece as spm
        folder = str(models.model_path(model_key))
        self.model_key = model_key
        self.sp = spm.SentencePieceProcessor(model_file=os.path.join(folder, "sentencepiece.bpe.model"))
        threads = max(1, (os.cpu_count() or 2) - 1)
        self.tr = ctranslate2.Translator(folder, device="cpu", compute_type="int8", intra_threads=threads)
        self.lock = threading.Lock()

    # ---- splitting text into pieces the model handles well ----
    @staticmethod
    def segments(text: str):
        """Split text into paragraphs, each a list of sentences.

        Short lines (poems, lists, titles) are kept line by line; long wrapped
        lines are joined back into sentences.
        """
        result = []
        for para in re.split(r"\n\s*\n", text.strip()):
            lines = [ln.strip() for ln in para.splitlines() if ln.strip()]
            if not lines:
                continue
            short = sum(len(ln.split()) <= 7 or bool(re.search(r"[.!?؟:…]\s*$", ln)) for ln in lines)
            if short / len(lines) > 0.6:
                result.append((lines, True))
                continue
            joined = " ".join(lines)
            sents = re.split(r"(?<=[.!?؟。！？])\s+|(?<=[،,;؛])\s+(?=\S{2,}\s+\S+\s+\S+\s+\S+)", joined)
            pieces, buf = [], ""
            for s in sents:            # merge tiny fragments, keep pieces < ~60 words
                buf = f"{buf} {s}".strip()
                if len(buf.split()) >= 6:
                    pieces.append(buf)
                    buf = ""
            if buf:
                pieces.append(buf)
            result.append((pieces, False))
        return result

    def translate(self, text: str, src: str, tgt: str,
                  progress: Optional[Callable[[int, int], None]] = None,
                  cancelled: Optional[Callable[[], bool]] = None) -> str:
        if not text.strip():
            return ""
        if src == languages.AUTO:
            src = detect(text)
        if src == tgt:
            return text
        text = normalize(text, src)
        s, t = languages.get(src).nllb, languages.get(tgt).nllb
        paras = self.segments(text)
        flat = [p for para, _ in paras for p in para]
        out, batch = [], 8
        for i in range(0, len(flat), batch):
            if cancelled and cancelled():
                raise InterruptedError
            chunk = flat[i:i + batch]
            toks = [[s] + self.sp.encode(c, out_type=str)[:400] + ["</s>"] for c in chunk]
            with self.lock:
                res = self.tr.translate_batch(toks, target_prefix=[[t]] * len(toks), beam_size=4,
                                              no_repeat_ngram_size=4, repetition_penalty=1.2,
                                              max_decoding_length=512)
            out += [self.sp.decode(r.hypotheses[0][1:]) for r in res]
            if progress:
                progress(min(i + batch, len(flat)), len(flat))
        # rebuild paragraphs
        lines, k = [], 0
        for para, by_line in paras:
            joiner = "\n" if by_line else " "
            lines.append(joiner.join(out[k:k + len(para)]))
            k += len(para)
        return tidy("\n\n".join(lines))
