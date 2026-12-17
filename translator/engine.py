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
        threads = max(1, min(8, (os.cpu_count() or 2) - 1))
        self.tr = ctranslate2.Translator(folder, device="cpu", compute_type="int8", intra_threads=threads, inter_threads=1)
        self.lock = threading.Lock()
        self.cache = {}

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
                  cancelled: Optional[Callable[[], bool]] = None,
                  partial: Optional[Callable[[str], None]] = None) -> str:
        """Translate text. `partial` receives the translation so far after each small batch,
        so the window can show results while the rest is still being translated."""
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
        out = [None] * len(flat)
        todo = []
        for i, seg in enumerate(flat):
            hit = self.cache.get((seg, s, t))
            if hit is not None:
                out[i] = hit
            else:
                todo.append(i)
        # big batches are much faster on a CPU (9 sentences: 5 s together vs 21 s one by one);
        # results are still shown batch by batch for long documents
        groups = [todo[n:n + 12] for n in range(0, len(todo), 12)]
        done_count = 0
        for idx in groups:
            if cancelled and cancelled():
                raise InterruptedError
            toks = [[s] + self.sp.encode(flat[i], out_type=str)[:400] + ["</s>"] for i in idx]
            longest = max(len(tk) for tk in toks)
            with self.lock:
                res = self.tr.translate_batch(toks, target_prefix=[[t]] * len(toks), beam_size=2,
                                              no_repeat_ngram_size=4, repetition_penalty=1.2,
                                              max_decoding_length=min(512, int(longest * 2) + 20))
            for i, r in zip(idx, res):
                out[i] = tidy(self.sp.decode(r.hypotheses[0][1:]))
                self.cache[(flat[i], s, t)] = out[i]
            done_count += len(idx)
            if progress:
                progress(done_count, len(todo))
            if partial:
                partial(self._join(paras, out))
        return self._join(paras, out)

    @staticmethod
    def _join(paras, out) -> str:
        lines, k = [], 0
        for para, by_line in paras:
            done = [o for o in out[k:k + len(para)] if o is not None]
            if done:
                lines.append(("\n" if by_line else " ").join(done))
            k += len(para)
        return tidy("\n\n".join(lines))
