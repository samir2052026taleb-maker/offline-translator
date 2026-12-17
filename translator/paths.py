"""Where the app keeps its downloaded models and settings."""
import os
import sys
from pathlib import Path


def data_dir() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = Path(os.environ.get("OFFLINE_TRANSLATOR_DATA", root / "OfflineTranslator"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def bundle_dir() -> Path:
    """Folder of the program itself (inside the PyInstaller bundle when frozen)."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def tesseract_exe() -> str:
    """The Tesseract program: the bundled copy on Windows, otherwise the system one."""
    for candidate in (bundle_dir() / "tesseract" / "tesseract.exe",
                      Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")):
        if candidate.exists():
            return str(candidate)
    return "tesseract"


def tessdata_dir() -> Path:
    path = data_dir() / "tessdata"
    (path / "script").mkdir(parents=True, exist_ok=True)
    return path


def models_dir() -> Path:
    path = data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path
