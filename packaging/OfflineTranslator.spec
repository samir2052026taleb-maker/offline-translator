# PyInstaller build recipe: python -m PyInstaller packaging/OfflineTranslator.spec
import os
from PyInstaller.utils.hooks import collect_dynamic_libs

root = os.path.abspath(os.path.join(SPECPATH, ".."))
tess = os.environ.get("TESSERACT_DIR", r"C:\Program Files\Tesseract-OCR")
datas = [(tess, "tesseract")] if os.path.isdir(tess) else []

a = Analysis(
    [os.path.join(root, "app.py")],
    pathex=[root],
    binaries=collect_dynamic_libs("ctranslate2"),
    datas=datas,
    hiddenimports=["sentencepiece", "docx", "fitz", "pymupdf"],
    excludes=["tkinter", "matplotlib", "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtMultimedia", "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtPdf"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="OfflineTranslator", console=False,
          icon=os.path.join(root, "packaging", "icon.ico") if os.path.exists(os.path.join(root, "packaging", "icon.ico")) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="OfflineTranslator")
