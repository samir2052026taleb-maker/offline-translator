# Offline Translator

Translate text, images, PDF and Word files between 15 languages, **fully offline and free**.

Languages: Arabic, English, French, German, Turkish, Farsi, Russian, Chinese, Spanish, Italian,
Portuguese, Urdu, Hindi, Japanese, Korean.

## Windows

1. Open the **Releases** page of this repository and download `OfflineTranslator-Setup-x.y.z.exe`.
2. Run it. Windows may show "Windows protected your PC" because the app is not signed:
   click **More info → Run anyway**.
3. On first start, choose a model and let it download once (1.4 GB or 600 MB).
   After that no internet is needed.

How to use:
- Type or paste text on the left, choose the languages, press **Translate** (Ctrl+Enter).
- Drop a PDF, Word (.docx) or image file on the dashed box, or click **Open file…**.
- Copied a screenshot? Click **Paste image** (Ctrl+Shift+V).
- Text read from images appears on the left so you can fix mistakes, then press Translate again.
- **Deep scan** tries more image clean-ups: slower, but better for blurry or dark photos.
- Need more speed? Pick **⚡ Faster** in the top-right box (about twice as fast as Best quality).
- **Stop** (or Esc) cancels at once. Changing the target language re-translates automatically.

## Android

Coming in the next step.

## How it works

- Text reading (OCR): [Tesseract](https://github.com/tesseract-ocr/tesseract) with the high-accuracy
  "best" models, after automatic image clean-up (enlarge, denoise, remove shadows/texture, invert
  white-on-black, straighten).
- Translation: Meta's [NLLB-200](https://huggingface.co/facebook/nllb-200-distilled-1.3B) running on
  [CTranslate2](https://github.com/OpenNMT/CTranslate2). The NLLB model is licensed CC-BY-NC 4.0
  (personal / non-commercial use).
- Models are stored in `%LOCALAPPDATA%\OfflineTranslator`.

## Run from source

```
pip install -r requirements.txt
python app.py
```
On Linux/macOS also install Tesseract (`apt install tesseract-ocr`).
