"""One-time download of the offline models (translation + OCR).

After the first download everything runs without internet.
"""
import os
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import paths

HF = "https://huggingface.co/{repo}/resolve/{rev}/{file}"
TESS_REPO = ("IrieDinamik/ocr-tessdata-best", "1fb855ea745f5b6001a575c698f74f02c8b66818")
TOKENIZER = ("JustFrederik/nllb-200-distilled-600M-ct2-int8", "302d78f00e6fdb50a1064059df7c392b735e9d05",
             "sentencepiece.bpe.model")


@dataclass(frozen=True)
class ModelInfo:
    key: str
    title: str
    size_mb: int
    repo: str
    rev: str
    files: tuple


MODELS = {
    "large": ModelInfo("large", "Best quality (1.4 GB)", 1400,
                       "OpenNMT/nllb-200-distilled-1.3B-ct2-int8", "70f572adafa4794890ce7826156a4209717855af",
                       ("config.json", "shared_vocabulary.json", "model.bin")),
    "small": ModelInfo("small", "Smaller and faster (600 MB)", 620,
                       "JustFrederik/nllb-200-distilled-600M-ct2-int8", "302d78f00e6fdb50a1064059df7c392b735e9d05",
                       ("config.json", "shared_vocabulary.txt", "model.bin")),
}

Progress = Optional[Callable[[str, int, int], None]]  # (label, done_bytes, total_bytes)


def model_path(key: str) -> Path:
    return paths.models_dir() / f"nllb-{key}"


def is_model_ready(key: str) -> bool:
    folder = model_path(key)
    return (folder / ".complete").exists()


def installed_models():
    return [k for k in MODELS if is_model_ready(k)]


def _download(url: str, dest: Path, label: str, progress: Progress) -> None:
    """Download with resume support into dest (atomic rename at the end)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    done = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(url, headers={"User-Agent": "OfflineTranslator/0.1"})
    if done:
        req.add_header("Range", f"bytes={done}-")
    with urllib.request.urlopen(req, timeout=60) as resp:
        if done and resp.status != 206:      # server ignored the range: start again
            done = 0
        total = int(resp.headers.get("Content-Length", 0)) + done
        with open(part, "ab" if done else "wb") as out:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(label, done, total)
    os.replace(part, dest)


def download_model(key: str, progress: Progress = None) -> Path:
    info = MODELS[key]
    folder = model_path(key)
    for f in info.files:
        if not (folder / f).exists():
            _download(HF.format(repo=info.repo, rev=info.rev, file=f), folder / f, f"{info.title}: {f}", progress)
    tok = folder / "sentencepiece.bpe.model"
    if not tok.exists():
        _download(HF.format(repo=TOKENIZER[0], rev=TOKENIZER[1], file=TOKENIZER[2]), tok, "Tokenizer", progress)
    (folder / ".complete").write_text("ok")
    return folder


def delete_model(key: str) -> None:
    shutil.rmtree(model_path(key), ignore_errors=True)


def ensure_tessdata(names, progress: Progress = None) -> None:
    """Make sure the OCR files (e.g. 'ara', 'script/Arabic', 'osd') are present."""
    td = paths.tessdata_dir()
    for name in names:
        dest = td / f"{name}.traineddata"
        if not dest.exists():
            url = HF.format(repo=TESS_REPO[0], rev=TESS_REPO[1], file=f"{name}.traineddata")
            _download(url, dest, f"OCR data: {name}", progress)
