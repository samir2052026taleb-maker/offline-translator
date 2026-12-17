"""The Windows (desktop) window of Offline Translator."""
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QThread, Qt, Signal, Slot
from PySide6.QtGui import QAction, QFont, QGuiApplication, QIcon, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QRadioButton, QSplitter, QStatusBar, QTabWidget,
                               QVBoxLayout, QWidget)

from . import __version__, documents, engine, languages, models
from .detect import detect

APP = "Offline Translator"


# ---------------------------------------------------------------- background work
class Worker(QObject):
    progress = Signal(str, int, int)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args
        self.cancel = False

    def run(self):
        try:
            self.finished.emit(self.fn(self, *self.args))
        except InterruptedError:
            self.failed.emit("Cancelled.")
        except Exception as e:  # show any error to the user instead of crashing
            traceback.print_exc()
            self.failed.emit(str(e) or e.__class__.__name__)


class Relay(QObject):
    """Lives in the window's thread, so callbacks run safely on the UI thread."""

    def __init__(self, parent, on_done, on_progress, on_fail):
        super().__init__(parent)
        self.cbs = (on_done, on_progress, on_fail)

    @Slot(object)
    def done(self, result):
        if self.cbs[0]:
            self.cbs[0](result)

    @Slot(str, int, int)
    def progress(self, label, d, t):
        if self.cbs[1]:
            self.cbs[1](label, d, t)

    @Slot(str)
    def fail(self, msg):
        if self.cbs[2]:
            self.cbs[2](msg)


def start(owner, fn, *args, on_done=None, on_progress=None, on_fail=None):
    thread = QThread(owner)
    worker = Worker(fn, *args)
    worker.moveToThread(thread)
    relay = Relay(owner, on_done, on_progress, on_fail)
    thread.started.connect(worker.run)
    worker.finished.connect(relay.done)
    worker.progress.connect(relay.progress)
    worker.failed.connect(relay.fail)
    worker.finished.connect(thread.quit)
    worker.failed.connect(thread.quit)
    thread.finished.connect(thread.deleteLater)
    owner._jobs = [j for j in getattr(owner, "_jobs", []) if j[0].isRunning()] + [(thread, worker, relay)]
    thread.start()
    return worker


# ---------------------------------------------------------------- first-run model download
class ModelDialog(QDialog):
    def __init__(self, parent=None, current=None):
        super().__init__(parent)
        self.setWindowTitle("Download the translation model")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("The translator needs a one-time download. After that it works fully offline.\n"
                             "Choose the model:"))
        self.radios = {}
        for key, info in models.MODELS.items():
            r = QRadioButton(info.title + ("  (installed)" if models.is_model_ready(key) else ""))
            self.radios[key] = r
            lay.addWidget(r)
        self.radios[current or "large"].setChecked(True)
        self.bar = QProgressBar()
        self.bar.hide()
        self.label = QLabel("")
        lay.addWidget(self.bar)
        lay.addWidget(self.label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Download / Use")
        self.buttons.accepted.connect(self.go)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.choice = None

    def go(self):
        key = next(k for k, r in self.radios.items() if r.isChecked())
        self.choice = key
        if models.is_model_ready(key):
            self.accept()
            return
        self.buttons.setEnabled(False)
        self.bar.show()

        def job(w):
            models.download_model(key, lambda label, d, t: w.progress.emit(label, d, t))
            models.ensure_tessdata(["osd", "eng", "ara", "fas"],
                                   lambda label, d, t: w.progress.emit(label, d, t))
            return key

        start(self, job, on_done=lambda _: self.accept(), on_progress=self.show_progress, on_fail=self.fail)

    def show_progress(self, label, done, total):
        self.label.setText(f"{label}  {done / 1e6:.0f} / {total / 1e6:.0f} MB")
        self.bar.setMaximum(max(total, 1))
        self.bar.setValue(done)

    def fail(self, msg):
        self.buttons.setEnabled(True)
        QMessageBox.warning(self, APP, f"Download failed (check the internet connection):\n{msg}\n\n"
                                       "Press Download again to continue where it stopped.")


# ---------------------------------------------------------------- main window
class TextPane(QPlainTextEdit):
    """Text box that switches to right-to-left for Arabic, Farsi and Urdu."""

    def __init__(self, placeholder, read_only=False):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setReadOnly(read_only)
        f = QFont("Segoe UI", 12)
        self.setFont(f)
        self.textChanged.connect(self._direction)

    def set_rtl(self, rtl: bool):
        opt = self.document().defaultTextOption()
        opt.setTextDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        opt.setAlignment(Qt.AlignRight if rtl else Qt.AlignLeft)
        self.document().setDefaultTextOption(opt)

    def _direction(self):
        t = self.toPlainText()[:500]
        rtl = sum("\u0590" <= c <= "\u06FF" for c in t) > len(t.replace(" ", "")) * 0.3 if t else False
        self.set_rtl(rtl)


class DropFrame(QFrame):
    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.StyledPanel)
        self.setObjectName("drop")
        lay = QVBoxLayout(self)
        self.label = QLabel("Drop a PDF, Word file or image here\nor click “Open file…”")
        self.label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.label)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.dropped.emit(urls[0].toLocalFile())


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("OfflineTranslator", "OfflineTranslator")
        self.translator = None
        self.model_key = self.settings.value("model", "")
        self.setWindowTitle(f"{APP} {__version__}")
        self.resize(1100, 700)

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)

        # language bar
        bar = QHBoxLayout()
        self.src = QComboBox()
        self.src.addItem("Detect language", languages.AUTO)
        self.tgt = QComboBox()
        for lang in languages.LANGUAGES:
            label = f"{lang.name} — {lang.native}" if lang.native != lang.name else lang.name
            self.src.addItem(label, lang.key)
            self.tgt.addItem(label, lang.key)
        self.src.setCurrentIndex(max(0, self.src.findData(self.settings.value("src", languages.AUTO))))
        self.tgt.setCurrentIndex(max(0, self.tgt.findData(self.settings.value("tgt", "en"))))
        swap = QPushButton("⇄")
        swap.setToolTip("Swap languages")
        swap.setFixedWidth(40)
        swap.clicked.connect(self.swap)
        self.translate_btn = QPushButton("Translate  (Ctrl+Enter)")
        self.translate_btn.setDefault(True)
        self.translate_btn.clicked.connect(self.translate)
        self.cancel_btn = QPushButton("Stop")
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
        lay.addLayout(bar)

        # file row
        frow = QHBoxLayout()
        self.drop = DropFrame()
        self.drop.dropped.connect(self.open_path)
        open_btn = QPushButton("Open file…")
        open_btn.clicked.connect(self.open_file)
        paste_img = QPushButton("Paste image")
        paste_img.setToolTip("Read text from a screenshot or image you copied (Ctrl+Shift+V)")
        paste_img.clicked.connect(self.paste_image)
        self.deep = QCheckBox("Deep scan for poor images (slower)")
        self.deep.setChecked(self.settings.value("deep", "true") == "true")
        side = QVBoxLayout()
        side.addWidget(open_btn)
        side.addWidget(paste_img)
        side.addWidget(self.deep)
        frow.addWidget(self.drop, 1)
        frow.addLayout(side)
        lay.addLayout(frow)

        # text panes
        split = QSplitter()
        self.input = TextPane("Type or paste text here — or open a file above.\n"
                              "Text read from images appears here so you can fix mistakes before translating.")
        self.output = TextPane("Translation appears here.", read_only=True)
        left, right = QWidget(), QWidget()
        ll, rl = QVBoxLayout(left), QVBoxLayout(right)
        ll.setContentsMargins(0, 0, 0, 0)
        rl.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.input)
        clear = QPushButton("Clear")
        clear.clicked.connect(lambda: (self.input.clear(), self.output.clear()))
        ll.addWidget(clear)
        rl.addWidget(self.output)
        rb = QHBoxLayout()
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.output.toPlainText()))
        save = QPushButton("Save as…")
        save.clicked.connect(self.save)
        rb.addWidget(copy)
        rb.addWidget(save)
        rl.addLayout(rb)
        split.addWidget(left)
        split.addWidget(right)
        lay.addWidget(split, 1)

        self.progress = QProgressBar()
        self.progress.setMaximumWidth(250)
        self.progress.hide()
        self.setStatusBar(QStatusBar())
        self.statusBar().addPermanentWidget(self.progress)

        # menu
        m = self.menuBar().addMenu("&Settings")
        a = QAction("Translation model…", self)
        a.triggered.connect(self.choose_model)
        m.addAction(a)
        h = self.menuBar().addMenu("&Help")
        about = QAction("About", self)
        about.triggered.connect(self.about)
        h.addAction(about)
        for seq, fn in (("Ctrl+Return", self.translate), ("Ctrl+O", self.open_file),
                        ("Ctrl+Shift+V", self.paste_image)):
            act = QAction(self)
            act.setShortcut(QKeySequence(seq))
            act.triggered.connect(fn)
            self.addAction(act)

        self.setStyleSheet("""
            QFrame#drop { border: 2px dashed #8a8a8a; border-radius: 8px; min-height: 70px; }
            QPushButton { padding: 6px 12px; }
            QPlainTextEdit { padding: 6px; }
        """)
        self.status("Ready. Everything runs on this computer, no internet needed.")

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

    def on_progress(self, label, done, total):
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)
        if label:
            self.status(label)

    def on_fail(self, msg):
        self.busy(False)
        self.status(msg)
        if msg != "Cancelled.":
            QMessageBox.warning(self, APP, msg)

    def stop(self):
        for _, w, _ in getattr(self, "_jobs", []):
            w.cancel = True

    def swap(self):
        s, t = self.src.currentData(), self.tgt.currentData()
        if s == languages.AUTO:
            s = detect(self.input.toPlainText()) if self.input.toPlainText().strip() else "en"
        self.src.setCurrentIndex(self.src.findData(t))
        self.tgt.setCurrentIndex(self.tgt.findData(s))
        if self.output.toPlainText():
            self.input.setPlainText(self.output.toPlainText())
            self.output.clear()

    def ensure_model(self) -> bool:
        if self.model_key and models.is_model_ready(self.model_key):
            return True
        ready = models.installed_models()
        if ready:
            self.model_key = ready[0]
            return True
        return self.choose_model()

    def choose_model(self) -> bool:
        dlg = ModelDialog(self, self.model_key or None)
        if dlg.exec() == QDialog.Accepted and dlg.choice:
            if dlg.choice != self.model_key:
                self.translator = None
            self.model_key = dlg.choice
            self.settings.setValue("model", self.model_key)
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
        src, tgt = self.src.currentData(), self.tgt.currentData()
        self.settings.setValue("src", src)
        self.settings.setValue("tgt", tgt)
        self.busy(True, "Translating…")

        def job(w):
            if self.translator is None or self.translator.model_key != self.model_key:
                w.progress.emit("Loading the translation model (first time takes a few seconds)…", 0, 0)
                self.translator = engine.Translator(self.model_key)
            detected = detect(text) if src == languages.AUTO else src
            out = self.translator.translate(text, detected, tgt,
                                            progress=lambda d, t: w.progress.emit("Translating…", d, t),
                                            cancelled=lambda: w.cancel)
            return detected, out

        def done(res):
            detected, out = res
            self.busy(False)
            self.output.setPlainText(out)
            self.output.set_rtl(languages.get(tgt).rtl)
            name = languages.get(detected).name
            self.status(f"Translated from {name} to {languages.get(tgt).name}.")

        start(self, job, on_done=done, on_progress=self.on_progress, on_fail=self.on_fail)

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
        self.drop.label.setText(f"{Path(path).name}")
        self.busy(True, f"Reading {Path(path).name}…")

        def job(w):
            return documents.extract_text(path, src, deep, lambda l, d, t: w.progress.emit(l, d, t))

        def done(text):
            self.busy(False)
            self.input.setPlainText(text)
            self.output.clear()
            if not text.strip():
                self.status("No text found in this file.")
                return
            self.status("Text read. Check it, then translating…")
            self.translate()

        start(self, job, on_done=done, on_progress=self.on_progress, on_fail=self.on_fail)

    def paste_image(self):
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            self.status("The clipboard has no image. Copy a screenshot or picture first.")
            return
        import tempfile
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
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
