"""The Windows (desktop) window of Offline Translator."""
import queue
import sys
import tempfile
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QGuiApplication, QKeySequence, QPalette
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QRadioButton, QSplitter, QStatusBar,
                               QVBoxLayout, QWidget)

from . import __version__, documents, engine, languages, models
from .detect import detect

APP = "Offline Translator"


# ---------------------------------------------------------------- background work
class Job:
    """One piece of background work. The window only accepts results of its current job,
    so a stopped or replaced job can never overwrite newer results."""
    _next = 0

    def __init__(self, fn, on_done=None, on_progress=None, on_partial=None, on_fail=None):
        Job._next += 1
        self.id = Job._next
        self.fn = fn
        self.on_done, self.on_progress, self.on_partial, self.on_fail = on_done, on_progress, on_partial, on_fail
        self.cancel = False


class Bridge(QObject):
    """Carries results from background threads to the window (Qt queues them to the UI thread)."""
    done = Signal(object, object)
    progress = Signal(object, str, int, int)
    partial = Signal(object, str)
    failed = Signal(object, str)

    def __init__(self):
        super().__init__()
        self.done.connect(lambda job, r: job.on_done and job.on_done(r))
        self.progress.connect(lambda job, l, d, t: job.on_progress and job.on_progress(l, d, t))
        self.partial.connect(lambda job, text: job.on_partial and job.on_partial(text))
        self.failed.connect(lambda job, msg: job.on_fail and job.on_fail(msg))


class Runner:
    """A single long-lived background thread that runs jobs one after another.

    The translation model is created and always used on the same thread, and a new
    request simply queues behind (and cancels) the previous one, so nothing can hang.
    """

    def __init__(self, bridge: Bridge, name: str):
        self.bridge = bridge
        self.q = queue.Queue()
        self.current = None
        threading.Thread(target=self._loop, name=name, daemon=True).start()

    def submit(self, job: Job) -> Job:
        if self.current is not None:
            self.current.cancel = True
        self.q.put(job)
        return job

    def _loop(self):
        while True:
            job = self.q.get()
            if job.cancel:
                continue
            self.current = job
            try:
                result = job.fn(job, self.bridge)
                if not job.cancel:
                    self.bridge.done.emit(job, result)
            except InterruptedError:
                pass
            except Exception as e:  # show any error to the user instead of crashing
                traceback.print_exc()
                if not job.cancel:
                    self.bridge.failed.emit(job, str(e) or e.__class__.__name__)
            finally:
                self.current = None


# ---------------------------------------------------------------- colours
ACCENT = "#4F46E5"       # indigo
ACCENT_DARK = "#4338CA"
ACCENT2 = "#0EA5E9"      # sky blue
OK = "#10B981"           # green
WARN = "#F43F5E"         # rose

STYLE = f"""
QMainWindow, QDialog {{ background: #F4F6FB; }}
QWidget {{ font-family: "Segoe UI"; font-size: 10.5pt; color: #1F2937; }}
QFrame#header {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:0.6 #7C3AED, stop:1 {ACCENT2});
    border-radius: 14px;
}}
QFrame#header QLabel {{ color: white; background: transparent; }}
QLabel#title {{ font-size: 17pt; font-weight: 600; }}
QLabel#subtitle {{ font-size: 9.5pt; color: #E0E7FF; }}
QFrame#card {{ background: white; border: 1px solid #E5E7EB; border-radius: 14px; }}
QFrame#drop {{
    background: #EEF2FF; border: 2px dashed #A5B4FC; border-radius: 12px; min-height: 64px;
}}
QFrame#drop[hover="true"] {{ background: #E0E7FF; border-color: {ACCENT}; }}
QFrame#drop QLabel {{ color: {ACCENT_DARK}; background: transparent; font-size: 10.5pt; }}
QComboBox {{
    background: white; border: 1px solid #C7D2FE; border-radius: 8px; padding: 6px 10px; min-height: 22px;
}}
QComboBox:hover {{ border-color: {ACCENT}; }}
QPushButton {{
    background: white; border: 1px solid #C7D2FE; border-radius: 8px; padding: 7px 14px; color: {ACCENT_DARK};
}}
QPushButton:hover {{ background: #EEF2FF; }}
QPushButton:disabled {{ color: #9CA3AF; border-color: #E5E7EB; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 #7C3AED);
    color: white; border: none; font-weight: 600; padding: 8px 20px;
}}
QPushButton#primary:hover {{ background: {ACCENT_DARK}; }}
QPushButton#primary:disabled {{ background: #A5B4FC; }}
QPushButton#stop {{ background: {WARN}; color: white; border: none; font-weight: 600; }}
QPushButton#stop:hover {{ background: #E11D48; }}
QPushButton#swap {{ font-size: 13pt; padding: 4px; border-radius: 18px; min-width: 36px; min-height: 30px; }}
QPlainTextEdit {{
    background: white; border: none; border-radius: 10px; padding: 8px; font-size: 12.5pt;
    selection-background-color: #C7D2FE; selection-color: #111827;
}}
QLabel#paneTitle {{ font-weight: 600; color: {ACCENT_DARK}; padding: 2px 4px; }}
QLabel#paneTitleOut {{ font-weight: 600; color: #059669; padding: 2px 4px; }}
QCheckBox {{ color: #374151; }}
QProgressBar {{ border: none; background: #E5E7EB; border-radius: 5px; height: 10px; text-align: center; }}
QProgressBar::chunk {{ border-radius: 5px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT2}, stop:1 {ACCENT}); }}
QStatusBar {{ background: transparent; color: #4B5563; }}
QMenuBar {{ background: transparent; }}
QMenuBar::item:selected {{ background: #E0E7FF; border-radius: 6px; }}
QSplitter::handle {{ background: transparent; width: 10px; }}
"""


# ---------------------------------------------------------------- first-run model download
class ModelDialog(QDialog):
    def __init__(self, parent, bridge, current=None):
        super().__init__(parent)
        self.setWindowTitle("Translation model")
        self.setMinimumWidth(500)
        self.bridge = bridge
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("The translator needs a one-time download. After that it works fully offline.\n"
                             "Choose the model:"))
        self.radios = {}
        for key, info in models.MODELS.items():
            r = QRadioButton(info.title + ("  ✓ installed" if models.is_model_ready(key) else ""))
            self.radios[key] = r
            lay.addWidget(r)
        lay.addWidget(QLabel("Tip: “Faster” is about twice as fast; “Best quality” is a little more accurate."))
        self.radios[current or "small"].setChecked(True)
        self.bar = QProgressBar()
        self.bar.hide()
        self.label = QLabel("")
        lay.addWidget(self.bar)
        lay.addWidget(self.label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok = self.buttons.button(QDialogButtonBox.Ok)
        ok.setText("Download / Use")
        ok.setObjectName("primary")
        self.buttons.accepted.connect(self.go)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.choice = None
        self.runner = None

    def go(self):
        key = next(k for k, r in self.radios.items() if r.isChecked())
        self.choice = key
        if models.is_model_ready(key):
            self.accept()
            return
        self.buttons.setEnabled(False)
        self.bar.show()

        def job(j, bridge):
            report = lambda label, d, t: bridge.progress.emit(j, label, d, t)
            models.download_model(key, report)
            models.ensure_tessdata(["osd", "eng", "ara", "fas"], report)
            return key

        self.runner = Runner(self.bridge, "download")
        self.runner.submit(Job(job, on_done=lambda _: self.accept(), on_progress=self.show_progress,
                               on_fail=self.fail))

    def show_progress(self, label, done, total):
        self.label.setText(f"{label}  {done / 1e6:.0f} / {total / 1e6:.0f} MB")
        self.bar.setMaximum(max(total, 1))
        self.bar.setValue(done)

    def fail(self, msg):
        self.buttons.setEnabled(True)
        QMessageBox.warning(self, APP, f"Download failed (check the internet connection):\n{msg}\n\n"
                                       "Press Download again to continue where it stopped.")


# ---------------------------------------------------------------- widgets
class TextPane(QPlainTextEdit):
    """Text box that switches to right-to-left for Arabic, Farsi and Urdu."""

    def __init__(self, placeholder, read_only=False):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setReadOnly(read_only)
        self.textChanged.connect(self._direction)

    def set_rtl(self, rtl: bool):
        opt = self.document().defaultTextOption()
        opt.setTextDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        opt.setAlignment(Qt.AlignRight if rtl else Qt.AlignLeft)
        self.document().setDefaultTextOption(opt)

    def _direction(self):
        t = self.toPlainText()[:500]
        letters = [c for c in t if c.isalpha()]
        self.set_rtl(bool(letters) and sum("\u0590" <= c <= "\u06FF" for c in letters) > len(letters) * 0.3)


class DropFrame(QFrame):
    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setObjectName("drop")
        lay = QVBoxLayout(self)
        self.label = QLabel("📄  Drop a PDF, Word file or image here — or click “Open file…”")
        self.label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.label)

    def _hover(self, on):
        self.setProperty("hover", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hover(True)

    def dragLeaveEvent(self, e):
        self._hover(False)

    def dropEvent(self, e):
        self._hover(False)
        urls = e.mimeData().urls()
        if urls:
            self.dropped.emit(urls[0].toLocalFile())


def card(*widgets, layout=QVBoxLayout):
    f = QFrame()
    f.setObjectName("card")
    lay = layout(f)
    lay.setContentsMargins(10, 10, 10, 10)
    for w in widgets:
        if isinstance(w, (QHBoxLayout, QVBoxLayout)):
            lay.addLayout(w)
        else:
            lay.addWidget(w)
    return f


# ---------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("OfflineTranslator", "OfflineTranslator")
        self.bridge = Bridge()
        self.tr_runner = Runner(self.bridge, "translate")   # owns the translation model
        self.ocr_runner = Runner(self.bridge, "read-files")
        self.translator = None
        self.job = None
        self.model_key = self.settings.value("model", "")
        self.setWindowTitle(f"{APP} {__version__}")
        self.resize(1150, 740)

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(14, 10, 14, 6)
        lay.setSpacing(10)

        # colourful header
        header = QFrame()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 10, 18, 10)
        tl = QVBoxLayout()
        title = QLabel("🌍  Offline Translator")
        title.setObjectName("title")
        sub = QLabel("15 languages · text, PDF, Word and images · works without internet")
        sub.setObjectName("subtitle")
        tl.addWidget(title)
        tl.addWidget(sub)
        hl.addLayout(tl)
        hl.addStretch(1)
        self.model_box = QComboBox()
        self.model_box.setToolTip("Translation model: Faster or Best quality")
        for key, info in models.MODELS.items():
            self.model_box.addItem(("⚡ " if key == "small" else "★ ") + info.title, key)
        self.model_box.activated.connect(self.model_changed)
        hl.addWidget(self.model_box)
        lay.addWidget(header)

        # language bar
        bar = QHBoxLayout()
        self.src = QComboBox()
        self.src.addItem("✨ Detect language", languages.AUTO)
        self.tgt = QComboBox()
        for lang in languages.LANGUAGES:
            label = f"{lang.name} — {lang.native}" if lang.native != lang.name else lang.name
            self.src.addItem(label, lang.key)
            self.tgt.addItem(label, lang.key)
        self.src.setCurrentIndex(max(0, self.src.findData(self.settings.value("src", languages.AUTO))))
        self.tgt.setCurrentIndex(max(0, self.tgt.findData(self.settings.value("tgt", "en"))))
        self.tgt.currentIndexChanged.connect(self.target_changed)
        swap = QPushButton("⇄")
        swap.setObjectName("swap")
        swap.setToolTip("Swap languages")
        swap.clicked.connect(self.swap)
        self.translate_btn = QPushButton("Translate  ➜")
        self.translate_btn.setObjectName("primary")
        self.translate_btn.setToolTip("Ctrl+Enter")
        self.translate_btn.clicked.connect(self.translate)
        self.cancel_btn = QPushButton("■  Stop")
        self.cancel_btn.setObjectName("stop")
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.stop)
        bar.addWidget(QLabel("From"))
        bar.addWidget(self.src, 2)
        bar.addWidget(swap)
        bar.addWidget(QLabel("To"))
        bar.addWidget(self.tgt, 2)
        bar.addStretch(1)
        bar.addWidget(self.translate_btn)
        bar.addWidget(self.cancel_btn)
        lay.addWidget(card(bar, layout=QHBoxLayout))

        # file row
        frow = QHBoxLayout()
        self.drop = DropFrame()
        self.drop.dropped.connect(self.open_path)
        open_btn = QPushButton("📂  Open file…")
        open_btn.clicked.connect(self.open_file)
        paste_img = QPushButton("🖼  Paste image")
        paste_img.setToolTip("Read text from a screenshot or picture you copied (Ctrl+Shift+V)")
        paste_img.clicked.connect(self.paste_image)
        self.deep = QCheckBox("Deep scan for poor images (slower)")
        self.deep.setChecked(self.settings.value("deep", "false") == "true")
        side = QVBoxLayout()
        side.addWidget(open_btn)
        side.addWidget(paste_img)
        side.addWidget(self.deep)
        frow.addWidget(self.drop, 1)
        frow.addLayout(side)
        lay.addWidget(card(frow, layout=QHBoxLayout))

        # text panes
        split = QSplitter()
        self.input = TextPane("Type or paste text here — or open a file above.\n"
                              "Text read from images appears here so you can fix mistakes before translating.")
        self.output = TextPane("Translation appears here.", read_only=True)
        in_title = QLabel("✏️  Original")
        in_title.setObjectName("paneTitle")
        out_title = QLabel("✅  Translation")
        out_title.setObjectName("paneTitleOut")
        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear)
        copy = QPushButton("📋  Copy")
        copy.clicked.connect(self.copy)
        save = QPushButton("💾  Save as…")
        save.clicked.connect(self.save)
        ib, ob = QHBoxLayout(), QHBoxLayout()
        ib.addStretch(1)
        ib.addWidget(clear)
        ob.addStretch(1)
        ob.addWidget(copy)
        ob.addWidget(save)
        split.addWidget(card(in_title, self.input, ib))
        split.addWidget(card(out_title, self.output, ob))
        lay.addWidget(split, 1)

        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.setStatusBar(QStatusBar())
        self.statusBar().addPermanentWidget(self.progress)

        # menu
        m = self.menuBar().addMenu("&Settings")
        a = QAction("Download / change translation model…", self)
        a.triggered.connect(self.choose_model)
        m.addAction(a)
        h = self.menuBar().addMenu("&Help")
        about = QAction("About", self)
        about.triggered.connect(self.about)
        h.addAction(about)
        for seq, fn in (("Ctrl+Return", self.translate), ("Ctrl+O", self.open_file),
                        ("Ctrl+Shift+V", self.paste_image), ("Escape", self.stop)):
            act = QAction(self)
            act.setShortcut(QKeySequence(seq))
            act.triggered.connect(fn)
            self.addAction(act)

        self.setStyleSheet(STYLE)
        self.sync_model_box()
        self.status("Ready. Everything runs on this computer, no internet needed.")
        self.preload()

    # ---- helpers
    def status(self, text):
        self.statusBar().showMessage(text)

    def busy(self, on: bool, text: str = ""):
        self.translate_btn.setEnabled(not on)
        self.cancel_btn.setVisible(on)
        self.progress.setVisible(on)
        self.progress.setRange(0, 0)
        if text:
            self.status(text)

    def mine(self, job):
        return job is self.job

    def guard(self, job, fn):
        """Wrap a callback so it only runs for the current job."""
        return lambda *a: fn(*a) if self.mine(job) else None

    def run(self, runner, fn, on_done, on_partial=None):
        job = Job(fn)
        job.on_done = self.guard(job, on_done)
        job.on_progress = self.guard(job, self.on_progress)
        job.on_partial = self.guard(job, on_partial) if on_partial else None
        job.on_fail = self.guard(job, self.on_fail)
        if self.job is not None:
            self.job.cancel = True
        self.job = job
        runner.submit(job)
        return job

    def on_progress(self, label, done, total):
        if total:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
        if label:
            self.status(label)

    def on_fail(self, msg):
        self.job = None
        self.busy(False)
        self.status(msg)
        QMessageBox.warning(self, APP, msg)

    def stop(self):
        if self.job is None:
            return
        self.job.cancel = True
        self.job = None
        self.busy(False)
        self.status("Stopped.")

    def clear(self):
        self.stop()
        self.input.clear()
        self.output.clear()

    def copy(self):
        QGuiApplication.clipboard().setText(self.output.toPlainText())
        self.status("Translation copied.")

    def swap(self):
        s, t = self.src.currentData(), self.tgt.currentData()
        if s == languages.AUTO:
            s = detect(self.input.toPlainText()) if self.input.toPlainText().strip() else "en"
        self.src.setCurrentIndex(self.src.findData(t))
        self.tgt.blockSignals(True)
        self.tgt.setCurrentIndex(self.tgt.findData(s))
        self.tgt.blockSignals(False)
        if self.output.toPlainText():
            self.input.setPlainText(self.output.toPlainText())
            self.output.clear()
            self.translate()

    def target_changed(self):
        # changing the target language re-translates straight away
        if self.input.toPlainText().strip() and self.output.toPlainText().strip():
            self.translate()

    # ---- model
    def sync_model_box(self):
        self.model_box.blockSignals(True)
        i = self.model_box.findData(self.model_key)
        self.model_box.setCurrentIndex(i if i >= 0 else self.model_box.findData("small"))
        self.model_box.blockSignals(False)

    def model_changed(self):
        key = self.model_box.currentData()
        if key == self.model_key:
            return
        if not models.is_model_ready(key):
            self.sync_model_box()
            if not self.choose_model(key):
                return
            return
        self.set_model(key)

    def set_model(self, key):
        self.model_key = key
        self.settings.setValue("model", key)
        self.sync_model_box()
        self.preload()

    def preload(self):
        """Load the model in the background at start-up, so the first translation is quick."""
        if not (self.model_key and models.is_model_ready(self.model_key)):
            return
        key = self.model_key

        def job(j, bridge):
            self._load(key)

        self.tr_runner.q.put(Job(job))   # runs quietly, never shown as busy

    def _load(self, key):
        # always called on the translation thread
        if self.translator is None or self.translator.model_key != key:
            self.translator = None
            self.translator = engine.Translator(key)
        return self.translator

    def ensure_model(self) -> bool:
        if self.model_key and models.is_model_ready(self.model_key):
            return True
        ready = models.installed_models()
        if ready:
            self.set_model(ready[0])
            return True
        return self.choose_model()

    def choose_model(self, preselect=None) -> bool:
        dlg = ModelDialog(self, self.bridge, preselect or self.model_key or None)
        if dlg.exec() == QDialog.Accepted and dlg.choice:
            self.set_model(dlg.choice)
            return True
        return False

    # ---- actions
    def translate(self):
        text = self.input.toPlainText()
        if not text.strip():
            self.status("Type, paste or open something to translate first.")
            return
        if not self.ensure_model():
            return
        src, tgt, key = self.src.currentData(), self.tgt.currentData(), self.model_key
        self.settings.setValue("src", src)
        self.settings.setValue("tgt", tgt)
        self.output.clear()
        self.output.set_rtl(languages.get(tgt).rtl)
        self.busy(True, "Translating…")

        def job(j, bridge):
            if self.translator is None or self.translator.model_key != key:
                bridge.progress.emit(j, "Loading the translation model (only the first time)…", 0, 0)
            tr = self._load(key)
            detected = detect(text) if src == languages.AUTO else src
            out = tr.translate(text, detected, tgt,
                               progress=lambda d, t: bridge.progress.emit(j, "Translating…", d, t),
                               cancelled=lambda: j.cancel,
                               partial=lambda p: bridge.partial.emit(j, p))
            return detected, out

        def done(res):
            detected, out = res
            self.job = None
            self.busy(False)
            self.output.setPlainText(out)
            self.output.set_rtl(languages.get(tgt).rtl)
            self.status(f"Translated from {languages.get(detected).name} to {languages.get(tgt).name}.")

        def partial(text_so_far):
            self.output.setPlainText(text_so_far)
            self.output.set_rtl(languages.get(tgt).rtl)

        self.run(self.tr_runner, job, done, partial)

    def open_file(self):
        exts = " ".join(f"*{e}" for e in sorted(documents.SUPPORTED))
        path, _ = QFileDialog.getOpenFileName(self, "Open a file to translate",
                                              self.settings.value("dir", str(Path.home())),
                                              f"Supported files ({exts});;All files (*)")
        if path:
            self.open_path(path)

    def open_path(self, path):
        self.settings.setValue("dir", str(Path(path).parent))
        self.settings.setValue("deep", "true" if self.deep.isChecked() else "false")
        src, deep = self.src.currentData(), self.deep.isChecked()
        self.drop.label.setText(f"📄  {Path(path).name}")
        self.output.clear()
        self.busy(True, f"Reading {Path(path).name}…")

        def job(j, bridge):
            return documents.extract_text(path, src, deep, lambda l, d, t: bridge.progress.emit(j, l, d, t),
                                          cancelled=lambda: j.cancel)

        def done(text):
            self.job = None
            self.busy(False)
            self.input.setPlainText(text)
            if not text.strip():
                self.status("No text found in this file.")
                return
            self.translate()

        self.run(self.ocr_runner, job, done)

    def paste_image(self):
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            self.status("The clipboard has no image. Copy a screenshot or picture first.")
            return
        tmp = Path(tempfile.gettempdir()) / "offline_translator_clipboard.png"
        img.save(str(tmp))
        self.open_path(str(tmp))

    def save(self):
        text = self.output.toPlainText()
        if not text:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save translation",
                                              str(Path(self.settings.value("dir", str(Path.home()))) / "translation.docx"),
                                              "Word document (*.docx);;Text file (*.txt)")
        if path:
            documents.save_result(text, path, languages.get(self.tgt.currentData()).rtl)
            self.status(f"Saved {path}")

    def about(self):
        QMessageBox.information(self, APP, f"{APP} {__version__}\n\nWorks fully offline.\n"
                                "Translation: Meta NLLB-200 (non-commercial license).\n"
                                "Text reading (OCR): Tesseract.")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setStyle("Fusion")
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor("#F4F6FB"))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    app.setPalette(pal)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
