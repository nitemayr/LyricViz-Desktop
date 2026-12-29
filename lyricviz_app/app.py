"""LyricViz desktop app: drop an MP3 + lyrics, sync, preview, export a square video."""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QProcess, QProcessEnvironment, QRectF, QSize, QStandardPaths, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QScrollArea,
                               QSizePolicy, QSlider, QSpinBox, QSplitter, QStackedWidget, QStatusBar, QTableWidget, QTableWidgetItem, QTabWidget,
                               QToolButton, QVBoxLayout, QWidget)

from . import core, stickers
from . import crowd as crowd_lib
from . import scribbles as scribble_lib
from . import cover as cover_lib
from . import spectrum as spectrum_lib
from . import themes as themes_lib
from . import performers as perf_lib
from . import tags as tags_lib
from . import whisper_env
from .core import PALETTES, SCENES, Settings
from .exporter import CODECS, ExportJob, probe_encoders
from .renderer import DEFAULT_FONT, FrameRenderer, bundled_fonts, make_font

AUDIO_EXT = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".opus"}
PREVIEW_SIZE = 720
# export sizes: label, (width, height), frame. Square first (social feeds), then standard 16:9 video
SIZES = [("1080 × 1080  square (Instagram / TikTok feed)", (1080, 1080), "square"),
         ("720 × 720  square", (720, 720), "square"),
         ("1440 × 1440  square", (1440, 1440), "square"),
         ("2160 × 2160  square", (2160, 2160), "square"),
         ("1920 × 1080  1080p widescreen (YouTube, TV)", (1920, 1080), "wide"),
         ("1280 × 720  720p widescreen", (1280, 720), "wide"),
         ("854 × 480  480p widescreen", (854, 480), "wide"),
         ("1080 × 1920  vertical 9:16 (TikTok, Reels, Shorts)", (1080, 1920), "tall"),
         ("720 × 1280  vertical 9:16", (720, 1280), "tall")]
# (label, max seconds); None = unlimited, -1 = custom
LENGTHS = [("Unlimited (whole song)", None), ("1 min  (Imgur)", 60), ("2 min", 120),
           ("3 min  (Bluesky)", 180), ("4 min", 240), ("5 min", 300), ("Custom…", -1)]
ACCENT = "#e8251a"
ICONS = (Path(__file__).resolve().parent / "icons").as_posix()

# Status kinds: a symbol and a word carry the meaning; colour is only a secondary cue (colour-blind friendly).
STATUS = {
    "ok":    ("✔", "OK", "#4cd07d"),
    "warn":  ("⚠", "Warning", "#ffb020"),
    "error": ("✖", "Problem", "#ff6a5a"),
    "info":  ("ℹ", "", "#9aa3ab"),
}


def set_status(label, kind: str, text: str):
    sym, word, col = STATUS[kind]
    prefix = f"{sym}  {word}: " if word else f"{sym}  "
    label.setText(prefix + text)
    weight = "600" if kind in ("warn", "error") else "400"
    label.setStyleSheet(f"color: {col}; font-weight: {weight};")

STYLE = f"""
* {{ font-size: 13px; }}
QMainWindow, QWidget {{ background: #16191c; color: #e7eaed; }}
QTabWidget::pane {{ border: 1px solid #2a2f34; border-radius: 6px; top: -1px; }}
QTabBar::tab {{ background: #1d2125; color: #9aa3ab; padding: 8px 16px; border: 1px solid #2a2f34;
  border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }}
QTabBar::tab:selected {{ background: #23282d; color: #fff; }}
QGroupBox {{ border: 1px solid #2a2f34; border-radius: 6px; margin-top: 14px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #9aa3ab; }}
QPushButton, QToolButton {{ background: #262b31; border: 1px solid #343a41; border-radius: 5px;
  padding: 6px 12px; min-height: 20px; }}
QPushButton:hover, QToolButton:hover {{ background: #2e343b; }}
QPushButton:pressed {{ background: #1d2125; }}
QPushButton:checked {{ background: {ACCENT}; border: 2px solid #ffffff; color: white; font-weight: 700; }}
QPushButton:disabled {{ color: #5b636b; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: #ff3a2c; }}
QPushButton#primary:disabled {{ background: #4a2421; border-color: #4a2421; color: #a07a77; }}
QLineEdit, QPlainTextEdit, QComboBox, QDoubleSpinBox, QListWidget, QTableWidget {{
  background: #0f1113; border: 1px solid #2a2f34; border-radius: 5px; padding: 4px;
  selection-background-color: {ACCENT}; }}
QListWidget::item:selected {{ border: 2px solid #ffffff; border-radius: 4px; background: {ACCENT}; color: white; }}
QTableWidget::item:selected {{ background: {ACCENT}; color: white; font-weight: 600; }}
QHeaderView::section {{ background: #1d2125; color: #9aa3ab; border: none; padding: 4px; }}
QTableWidget {{ gridline-color: #23282d; }}
QSlider::groove:horizontal {{ height: 4px; background: #2a2f34; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #fff; width: 14px; margin: -6px 0; border-radius: 7px; }}
QProgressBar {{ background: #0f1113; border: 1px solid #2a2f34; border-radius: 5px; text-align: center; height: 18px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QLabel#muted {{ color: #8a939b; }}
QLabel#title {{ font-size: 18px; font-weight: 700; }}
QSplitter::handle {{ background: #16191c; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid #5b636b;
  background: #0f1113; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: #ffffff; image: url("{ICONS}/check.svg"); }}
QRadioButton::indicator:checked {{ background: {ACCENT}; border-color: #ffffff; image: url("{ICONS}/dot.svg"); }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: #9aa3ab; }}
"""


def fmt(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{t % 60:05.2f}"


def parse_time(s: str) -> float | None:
    s = s.strip()
    try:
        if ":" in s:
            m, sec = s.split(":", 1)
            return int(m) * 60 + float(sec)
        return float(s)
    except ValueError:
        return None


def mark_when_checked(btn):
    """Checkable buttons show a ✓ when on, so the state doesn't depend on colour."""
    base = btn.text()
    btn.toggled.connect(lambda on: btn.setText(("✓ " + base) if on else base))
    if btn.isChecked():
        btn.setText("✓ " + base)


FROZEN = bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Folder holding LICENSE / THIRD_PARTY_NOTICES.md / licenses (source checkout or packaged build)."""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def logs_dir() -> Path:
    d = data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def data_dir() -> Path:
    d = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or Path.home() / ".lyricviz")
    (d / "projects").mkdir(parents=True, exist_ok=True)
    return d


# ───────────────────────────── helpers ─────────────────────────────

class LoadJob(QThread):
    loaded = Signal(object, object, object)   # samples, analysis, tags
    failed = Signal(str)

    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def run(self):
        try:
            y = core.decode_mono(Path(self.path))
            if len(y) < core.SR:
                raise RuntimeError("That audio file is empty or too short.")
            try:
                found = tags_lib.read_tags(self.path)
            except Exception:
                found = {}
            try:   # embedded cover art, saved where projects can find it again
                import hashlib
                pth = Path(self.path)
                key = hashlib.sha1(f"{pth.resolve()}|{pth.stat().st_mtime}".encode()).hexdigest()[:16]
                dest = data_dir() / "covers" / f"{key}.png"
                if dest.exists() or tags_lib.extract_cover(pth, dest):
                    found["cover"] = str(dest)
            except Exception:
                pass
            self.loaded.emit(y, core.analyze(y, 30), found)
        except Exception as e:
            self.failed.emit(str(e))


STICKER_MIME = "application/x-lyricviz-sticker"


class TimelineSlider(QSlider):
    """Seek slider that marks when stickers are on screen (white bars under the groove)."""

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.marks: list[tuple[float, float]] = []   # (start, end) as fractions of the song
        self.setMinimumHeight(30)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.marks:
            return
        p = QPainter(self)
        x0, w = 7, self.width() - 14
        y = self.height() - 7
        for a, b in self.marks:
            p.fillRect(int(x0 + a * w), y, max(3, int((b - a) * w)), 4, QColor(255, 255, 255, 210))
        p.end()


class StickerGrid(QListWidget):
    """Icon grid: click a sticker to add it, or drag it onto the preview to drop it in place."""

    def startDrag(self, actions):
        it = self.currentItem()
        if not it:
            return
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        md = QMimeData()
        md.setData(STICKER_MIME, it.data(Qt.UserRole).encode())
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.setPixmap(it.icon().pixmap(72, 72))
        drag.setHotSpot(drag.pixmap().rect().center())
        drag.exec(Qt.CopyAction)


class PreviewView(QLabel):
    """Preview that scales the rendered frame (square or widescreen), accepts drops, and lets stickers be dragged."""
    pressed = Signal(float, float)
    moved = Signal(float, float)
    released = Signal()
    wheeled = Signal(int, bool)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(False)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(360, 360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: #0b0d0f; border-radius: 8px; color: #8a939b; font-size: 16px;")
        self._pix: QPixmap | None = None
        self.show_hint()

    def show_hint(self):
        self._pix = None
        logo = (Path(__file__).resolve().parent / "icons" / "logo.png").as_posix()
        self.setTextFormat(Qt.RichText)
        self.setText(f'<div align="center"><img src="{logo}" width="260"><br><br>'
                     f'<span style="font-size:18px; color:#e7eaed;">Drop an MP3 here</span><br>'
                     f'plus a lyrics .txt or a timed .lrc<br>(or use the buttons on the right)</div>')

    def set_image(self, img):
        self._pix = QPixmap.fromImage(img)
        self._rescale()

    def _shown(self):
        """(x0, y0, w, h) of the frame as shown in the widget, whatever its shape."""
        a = self._pix.width() / max(self._pix.height(), 1) if self._pix else 1.0
        w = min(self.width(), self.height() * a)
        h = w / a
        return (self.width() - w) / 2, (self.height() - h) / 2, w, h

    def _rescale(self):
        if self._pix:
            _x, _y, w, h = self._shown()
            self.setPixmap(self._pix.scaled(int(w), int(h), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale()

    def _norm(self, pos):
        x0, y0, w, h = self._shown()
        return (pos.x() - x0) / max(w, 1), (pos.y() - y0) / max(h, 1)

    def mousePressEvent(self, e):
        if self._pix and e.button() == Qt.LeftButton:
            self.pressed.emit(*self._norm(e.position()))

    def mouseMoveEvent(self, e):
        if self._pix and e.buttons() & Qt.LeftButton:
            self.moved.emit(*self._norm(e.position()))

    def mouseReleaseEvent(self, e):
        self.released.emit()

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if d:
            self.wheeled.emit(1 if d > 0 else -1, bool(e.modifiers() & Qt.ShiftModifier))


# ───────────────────────────── main window ─────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        from . import version_string
        self.setWindowTitle(f"LyricViz {version_string()}")
        self.resize(1400, 860)
        self.setAcceptDrops(True)

        self.audio_path: str = ""
        self.samples = None
        self.analysis: core.Analysis | None = None
        self.settings = Settings()
        self.lines: list[dict] = []
        self.lyrics_text = ""
        self.t = 0.0
        self.playing = False
        self.tap_mode = False
        self.tap_index = 0
        self._rough = False
        self._updating = False
        self._dirty = True
        self.export_job: ExportJob | None = None
        self.align_proc: QProcess | None = None
        self.renderer: FrameRenderer | None = None

        self._init_audio()
        self._build_ui()
        self._shortcuts()

        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.save_timer = QTimer(self, singleShot=True, interval=800)
        self.save_timer.timeout.connect(self._save_project)
        QTimer.singleShot(0, self._restore_last)

    # ── audio playback ──
    def _init_audio(self):
        self.player = None
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self.audio_out = QAudioOutput(self)
            self.player = QMediaPlayer(self)
            self.player.setAudioOutput(self.audio_out)
        except Exception as e:  # pragma: no cover
            print("Audio playback unavailable:", e)

    # ── UI ──
    def _build_ui(self):
        split = QSplitter(Qt.Horizontal)
        self.setCentralWidget(split)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(14, 14, 8, 14)
        self.view = PreviewView()
        self.view.pressed.connect(self._preview_press)
        self.view.moved.connect(self._preview_move)
        self.view.released.connect(self._preview_release)
        self.view.wheeled.connect(self._preview_wheel)
        lv.addWidget(self.view, 1)
        trans = QHBoxLayout()
        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setObjectName("primary")
        self.play_btn.setFixedWidth(110)
        self.play_btn.clicked.connect(self.toggle_play)
        self.time_lbl = QLabel("0:00.00 / 0:00.00")
        self.time_lbl.setObjectName("muted")
        self.time_lbl.setMinimumWidth(150)
        self.scrub = TimelineSlider()
        self.scrub.setRange(0, 1000)
        self.scrub.sliderMoved.connect(lambda v: self.seek(v / 1000 * self._dur()))
        self.scrub.sliderPressed.connect(lambda: self.seek(self.scrub.value() / 1000 * self._dur()))
        trans.addWidget(self.play_btn)
        trans.addWidget(self.scrub, 1)
        trans.addWidget(self.time_lbl)
        lv.addLayout(trans)
        hint = QLabel("Space play/pause  ·  ←/→ seek 5 s  ·  M switch synthwave mode  ·  T tap-sync next line  ·  S set selected line to playhead")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lv.addWidget(hint)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 14, 14, 14)
        head = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(QPixmap(str(Path(__file__).resolve().parent / "icons" / "icon_64.png")).scaled(
            40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        mark.setToolTip("LyricViz")
        head.addWidget(mark)
        self.song_lbl = QLabel("No song loaded")
        self.song_lbl.setObjectName("title")
        head.addWidget(self.song_lbl, 1)
        demo_btn = QPushButton("Demo song")
        demo_btn.setToolTip("Load a short demo song (already timed) to try everything out")
        demo_btn.clicked.connect(self.load_demo)
        head.addWidget(demo_btn)
        open_btn = QPushButton("Open audio…")
        open_btn.clicked.connect(self.pick_audio)
        head.addWidget(open_btn)
        about_btn = QToolButton()
        about_btn.setText("ℹ")
        about_btn.setToolTip("About LyricViz, licences and crash logs")
        about_btn.clicked.connect(self.show_about)
        head.addWidget(about_btn)
        rv.addLayout(head)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_song(), "Lyrics")
        self.tabs.addTab(self._tab_sync(), "Sync")
        look = QScrollArea()
        look.setWidgetResizable(True)
        look.setFrameShape(QFrame.NoFrame)
        look.setWidget(self._tab_look())
        self.tabs.addTab(look, "Look")
        stk = QScrollArea()
        stk.setWidgetResizable(True)
        stk.setFrameShape(QFrame.NoFrame)
        stk.setWidget(self._tab_stickers())
        self._stickers_tab = stk
        self.tabs.addTab(stk, "Stickers")
        prf = QScrollArea()
        prf.setWidgetResizable(True)
        prf.setFrameShape(QFrame.NoFrame)
        prf.setWidget(self._tab_performers())
        self._perf_tab = prf
        self.tabs.addTab(prf, "Performers")
        self._perf_tab_state()
        fin = QScrollArea()
        fin.setWidgetResizable(True)
        fin.setFrameShape(QFrame.NoFrame)
        fin.setWidget(self._tab_finish())
        self.tabs.addTab(fin, "Finish")
        self.tabs.addTab(self._tab_export(), "Export")
        self.tabs.currentChanged.connect(lambda _i: setattr(self, "_dirty", True))
        rv.addWidget(self.tabs, 1)
        split.addWidget(right)
        split.setSizes([820, 580])
        sb = QStatusBar()
        sb.setStyleSheet("QStatusBar { color: #8a939b; } QStatusBar::item { border: none; }")
        self.sb_render = QLabel("Render: starting…")
        self.sb_whisper = QLabel("Whisper: checking…")
        self.sb_encoder = QLabel("Encoder: checking…")
        for w_ in (self.sb_render, self.sb_whisper, self.sb_encoder):
            sb.addWidget(w_)
            sb.addWidget(QLabel("·"))
        self.setStatusBar(sb)
        self._enable(False)
        QTimer.singleShot(200, self.probe_whisper)
        QTimer.singleShot(300, self.probe_codecs)

    def _tab_song(self):
        w = QWidget()
        v = QVBoxLayout(w)
        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Song title (title card + credit)")
        self.artist_edit = QLineEdit()
        self.artist_edit.setPlaceholderText("Artist")
        self.title_edit.textChanged.connect(lambda s: self._set("title", s))
        self.artist_edit.textChanged.connect(lambda s: self._set("artist", s))
        form.addRow("Title", self.title_edit)
        form.addRow("Artist", self.artist_edit)
        v.addLayout(form)
        more_row = QHBoxLayout()
        self.more_btn = QToolButton()
        self.more_btn.setText("More song details")
        self.more_btn.setCheckable(True)
        self.more_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.more_btn.setArrowType(Qt.RightArrow)
        more_row.addWidget(self.more_btn)
        more_row.addStretch(1)
        reread = QPushButton("Read from file tags")
        reread.setToolTip("Fill the song details (and an empty lyric sheet) from the audio file's tags again")
        reread.clicked.connect(lambda: self._apply_tags(overwrite=True, use_lyrics=True))
        more_row.addWidget(reread)
        v.addLayout(more_row)
        self.details = QWidget()
        dform = QFormLayout(self.details)
        dform.setContentsMargins(0, 0, 0, 0)
        self.detail_edits = {}
        hints = {"featuring": "Featured artists (title card + credits)", "album": "Album or EP", "year": "Year",
                 "genre": "Genre (also picks the sticker genre)", "writers": "Songwriters",
                 "producers": "Producers", "label": "Record label"}
        for key, label in self.DETAIL_FIELDS:
            e = QLineEdit()
            e.setPlaceholderText(hints[key])
            e.textChanged.connect(lambda txt, k=key: self._set(k, txt))
            dform.addRow(label, e)
            self.detail_edits[key] = e
        self.details.setVisible(False)
        v.addWidget(self.details)
        self.more_btn.toggled.connect(lambda on: (self.details.setVisible(on),
                                                  self.more_btn.setArrowType(Qt.DownArrow if on else Qt.RightArrow)))
        self.tags_lbl = QLabel("")
        self.tags_lbl.setWordWrap(True)
        v.addWidget(self.tags_lbl)
        lab = QLabel("Lyric sheet: one sung line per line. Blank lines and [Chorus]-style tags are ignored. "
                     "Write repeated choruses out each time they're sung.")
        lab.setWordWrap(True)
        lab.setObjectName("muted")
        v.addWidget(lab)
        self.lyrics_edit = QPlainTextEdit()
        self.lyrics_edit.setPlaceholderText("Paste lyrics here, or drop a .txt / .lrc file on the window")
        self.lyrics_edit.textChanged.connect(self._lyrics_changed)
        v.addWidget(self.lyrics_edit, 1)
        row = QHBoxLayout()
        b = QPushButton("Load lyrics file…")
        b.clicked.connect(self.pick_lyrics)
        row.addWidget(b)
        self.detect_btn = QPushButton("Detect lyrics (Whisper)")
        self.detect_btn.setToolTip("No lyric sheet? Whisper listens to the song and writes down the words with their "
                                   "timing.\nTreat it as a draft: fix any misheard words, then Auto-align the "
                                   "corrected text for the best timing.")
        self.detect_btn.clicked.connect(self.detect_lyrics)
        row.addWidget(self.detect_btn)
        row.addStretch(1)
        go = QPushButton("Next: sync timing  →")
        go.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        row.addWidget(go)
        v.addLayout(row)
        return w

    def _tab_sync(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Auto-align with Whisper")
        gl = QGridLayout(g)
        self.model_combo = QComboBox()
        self.model_combo.addItems(["tiny", "base", "small", "medium", "large-v3"])
        self.model_combo.setCurrentText("medium")
        self.lang_edit = QLineEdit("en")
        self.lang_edit.setMaximumWidth(60)
        self.demucs_chk = QCheckBox("Isolate vocals first (Demucs)")
        self.demucs_chk.setToolTip("Much better on dense mixes. Needs: pip install demucs")
        self.align_btn = QPushButton("Auto-align lyrics")
        self.align_btn.setObjectName("primary")
        self.align_btn.clicked.connect(self.start_align)
        self.realign_btn = QPushButton("Re-align from selected")
        self.realign_btn.setToolTip("Fix the first wrong line by hand (S or ±0.1 s), select it, then re-run Whisper "
                                    "on just that line and everything after it.\nSelect several lines to re-align "
                                    "only that stretch.")
        self.realign_btn.clicked.connect(self.realign_selected)
        self.align_bar = QProgressBar()
        self.align_bar.setRange(0, 0)
        self.align_bar.setVisible(False)
        self.align_lbl = QLabel("Uses your lyric sheet as the text and Whisper to find when each word is sung.")
        self.align_lbl.setObjectName("muted")
        self.align_lbl.setWordWrap(True)
        gl.addWidget(QLabel("Model"), 0, 0)
        gl.addWidget(self.model_combo, 0, 1)
        gl.addWidget(QLabel("Language"), 0, 2)
        gl.addWidget(self.lang_edit, 0, 3)
        gl.addWidget(self.demucs_chk, 0, 4)
        gl.addWidget(self.align_btn, 1, 0, 1, 2)
        gl.addWidget(self.realign_btn, 1, 2, 1, 2)
        gl.addWidget(self.align_bar, 1, 4)
        gl.addWidget(self.align_lbl, 2, 0, 1, 5)
        gl.addWidget(QLabel("Device"), 3, 0)
        self.device_combo = QComboBox()
        self.device_combo.addItem("Auto", None)
        self.device_combo.addItem("GPU (CUDA)", "cuda")
        self.device_combo.addItem("CPU", "cpu")
        gl.addWidget(self.device_combo, 3, 1)
        self.device_lbl = QLabel("Checking for Whisper and GPU…")
        self.device_lbl.setWordWrap(True)
        gl.addWidget(self.device_lbl, 4, 0, 1, 5)
        self.gpu_btn = QPushButton("Enable GPU")
        self.gpu_btn.setToolTip("Installs the CUDA build of PyTorch so Whisper runs on your NVIDIA GPU")
        self.gpu_btn.setVisible(False)
        self.gpu_btn.clicked.connect(self.enable_gpu)
        gl.addWidget(self.gpu_btn, 3, 2)
        self.wh_install_btn = QPushButton("Install Whisper")
        self.wh_install_btn.setToolTip("Downloads a private copy of Python with Whisper, PyTorch and Demucs into "
                                       "LyricViz's data folder.\nAbout 0.5 GB, or about 3 GB with NVIDIA GPU support.")
        self.wh_install_btn.setVisible(False)
        self.wh_install_btn.clicked.connect(self.install_whisper)
        gl.addWidget(self.wh_install_btn, 3, 3)
        self.wh_pick_btn = QPushButton("Use existing Python…")
        self.wh_pick_btn.setToolTip("Already have Whisper (stable-ts) in a Python? Pick that python.exe, for example "
                                    "the .venv\\Scripts\\python.exe of an earlier LyricViz install.")
        self.wh_pick_btn.setVisible(FROZEN)
        self.wh_pick_btn.clicked.connect(self.pick_whisper_python)
        gl.addWidget(self.wh_pick_btn, 3, 4)
        v.addWidget(g)

        self.stale_lbl = QLabel("")
        self.stale_lbl.setWordWrap(True)
        v.addWidget(self.stale_lbl)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Start", "Line"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._table_edited)
        self.table.cellDoubleClicked.connect(lambda r, c: c == 0 and self._jump_to_line(r))
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.tap_btn = QPushButton("Tap sync")
        self.tap_btn.setCheckable(True)
        self.tap_btn.setToolTip("Play the song and press T at the start of each line, from the selected row")
        self.tap_btn.toggled.connect(self._tap_toggled)
        mark_when_checked(self.tap_btn)
        set_btn = QPushButton("Set start ← playhead")
        set_btn.clicked.connect(self.set_selected_to_playhead)
        m = QPushButton("−0.1 s")
        m.clicked.connect(lambda: self.nudge(-0.1))
        p = QPushButton("+0.1 s")
        p.clicked.connect(lambda: self.nudge(0.1))
        spread = QPushButton("Spread evenly")
        spread.setToolTip("Rough timing without Whisper: spreads the lines over the song")
        spread.clicked.connect(self.spread_evenly)
        for b in (self.tap_btn, set_btn, m, p, spread):
            row.addWidget(b)
        v.addLayout(row)
        row2 = QHBoxLayout()
        imp = QPushButton("Import .lrc…")
        imp.clicked.connect(self.import_lrc)
        exp = QPushButton("Save .lrc…")
        exp.clicked.connect(self.export_lrc)
        row2.addWidget(imp)
        row2.addWidget(exp)
        row2.addStretch(1)
        row2.addWidget(QLabel("Global offset"))
        self.offset_spin = QDoubleSpinBox()
        self.offset_spin.setRange(-5, 5)
        self.offset_spin.setSingleStep(0.05)
        self.offset_spin.setSuffix(" s")
        self.offset_spin.valueChanged.connect(lambda x: self._set("lyric_offset", x))
        row2.addWidget(self.offset_spin)
        v.addLayout(row2)
        return w

    def _check(self, key, label):
        chk = QCheckBox(label)
        chk.setChecked(bool(getattr(self.settings, key)))
        chk.toggled.connect(lambda b: self._set(key, b))
        self._checks.append((key, chk))
        return chk

    def _slider(self, key, lo, hi, scale=100, name=None):
        s = QSlider(Qt.Horizontal)
        s.setRange(int(lo * scale), int(hi * scale))
        s.setValue(int(getattr(self.settings, key) * scale))
        s.valueChanged.connect(lambda v: self._set(key, v / scale))
        self._sliders.append((key, s, scale))
        return s

    def _tab_look(self):
        self._sliders = []
        self._checks = []
        w = QWidget()
        v = QVBoxLayout(w)
        g0 = QGroupBox("Scene")
        h = QGridLayout(g0)
        self.scene_btns = {}
        grp = QButtonGroup(w)
        grp.setExclusive(True)
        for key, (label, _) in SCENES.items():
            b = QPushButton(label)
            b.setCheckable(True)
            b.setMinimumHeight(34)
            b.clicked.connect(lambda _=False, k=key: self.set_scene(k))
            grp.addButton(b)
            h.addWidget(b, len(self.scene_btns) // 3, len(self.scene_btns) % 3)
            mark_when_checked(b)
            self.scene_btns[key] = b
        self.scene_btns["synthwave"].setChecked(True)
        v.addWidget(g0)

        self.scene_stack = QStackedWidget()
        # synthwave
        g = QGroupBox("Synthwave plane")
        gl = QGridLayout(g)
        self.mode_wf = QRadioButton("Waterfall  (spectrum rows scroll away)")
        self.mode_tr = QRadioButton("Terrain  (fly over hills that swell with the bass)")
        self.mode_wf.setChecked(True)
        mg = QButtonGroup(w)
        mg.addButton(self.mode_wf)
        mg.addButton(self.mode_tr)
        self.mode_wf.toggled.connect(lambda on: on and self._set("mode", "waterfall"))
        self.mode_tr.toggled.connect(lambda on: on and self._set("mode", "terrain"))
        gl.addWidget(self.mode_wf, 0, 0, 1, 3)
        gl.addWidget(self.mode_tr, 1, 0, 1, 3)
        gl.addWidget(QLabel("Mode switches (cross-fade to the other mode at these times)"), 2, 0, 1, 3)
        self.switch_list = QListWidget()
        self.switch_list.setMaximumHeight(80)
        gl.addWidget(self.switch_list, 3, 0, 2, 2)
        add = QPushButton("Add at playhead")
        add.clicked.connect(self.add_switch)
        rem = QPushButton("Remove")
        rem.clicked.connect(self.remove_switch)
        gl.addWidget(add, 3, 2)
        gl.addWidget(rem, 4, 2)
        gl.addWidget(QLabel("Plane reacts (height)"), 5, 0)
        gl.addWidget(self._slider("height_scale", 0.3, 2.0), 5, 1, 1, 2)
        self.scene_stack.addWidget(g)
        # starfield
        g = QGroupBox("Starfield")
        gl = QGridLayout(g)
        gl.addWidget(QLabel("Stars react to music"), 0, 0)
        gl.addWidget(self._slider("reactivity", 0.0, 2.0), 0, 1)
        gl.addWidget(QLabel("Warp speed"), 1, 0)
        gl.addWidget(self._slider("speed", 0.2, 3.0), 1, 1)
        note = QLabel("Stars streak faster with the song's energy. Each star belongs to a frequency band and "
                      "flares when that band hits; the nebula breathes with the bass.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        gl.addWidget(note, 2, 0, 1, 2)
        self.scene_stack.addWidget(g)
        # graveyard
        g = QGroupBox("Graveyard")
        gl = QGridLayout(g)
        gl.addWidget(QLabel("Ground reacts to music"), 0, 0)
        gl.addWidget(self._slider("reactivity", 0.0, 2.0), 0, 1)
        hint = QLabel("0 = still ground. Higher = the bass rolls through the hills and the path.")
        hint.setObjectName("muted")
        gl.addWidget(hint, 1, 0, 1, 2)
        gl.addWidget(QLabel("Drift speed"), 2, 0)
        gl.addWidget(self._slider("speed", 0.0, 3.0), 2, 1)
        gl.addWidget(self._check("headstones", "Headstones, crosses and obelisks"), 3, 0, 1, 2)
        gl.addWidget(self._check("wisps", "Will-o'-wisps (flicker with the highs)"), 4, 0, 1, 2)
        self.scene_stack.addWidget(g)
        pages = {}
        for title, rows in (
                ("Mushrooms", [("slider", "reactivity", "Mushrooms react to music", 0.0, 2.0),
                               ("hint", "0 = still. Higher = caps squash and glow on the beat, each on its own "
                                        "frequency band, and the forest floor rolls with the bass."),
                               ("slider", "speed", "Walk speed", 0.0, 3.0),
                               ("check", "headstones", "Mushrooms"),
                               ("check", "wisps", "Rising spores (glow with the highs)")]),
                ("Flowers", [("slider", "reactivity", "Flowers open with the music", 0.0, 2.0),
                             ("hint", "Each flower opens and closes with its own frequency band. 0 = all half open, "
                                      "swaying in the breeze. Moonflowers is the night version."),
                             ("slider", "speed", "Drift speed", 0.0, 3.0),
                             ("check", "headstones", "Flowers"),
                             ("check", "wisps", "Pollen on the breeze")]),
                ("Endless Road", [("slider", "reactivity", "Mountains react to music", 0.0, 2.0),
                                  ("hint", "The mountains on both sides rise with the spectrum and the road edges "
                                           "and lamps flash on the beat."),
                                  ("slider", "speed", "Driving speed", 0.0, 3.0),
                                  ("check", "headstones", "Street lamps")]),
                ("Speaker Stacks", [("slider", "reactivity", "Cones pump with the music", 0.0, 2.0),
                                    ("hint", "Subs pump with the bass, mid speakers with the low-mids and mids, "
                                             "horns light up with the highs. The stacks hop on the beat "
                                             "(Beat punch) and lean slightly (Camera drift)."),
                                    ("slider", "height_scale", "Stack size", 0.7, 1.25),
                                    ("check", "headstones", "Stage light beams"),
                                    ("check", "wisps", "Sound rings from the subs"),
                                    ("hint", "Put a band in front of the stacks on the Performers tab.")]),
                ("3D Speaker Stacks", [("hint", "Two 3D sound-system stacks: every cone pushes out with its own "
                                                "part of the music (subs buzz on heavy bass), the festoon bulbs "
                                                "chase, the neon trims flash, and the stacks hop on the beat. Camera "
                                                "drift slowly moves round them."),
                                       ("slider", "reactivity", "Cones pump with the music", 0.0, 2.0),
                                       ("slider", "height_scale", "Stack size", 0.7, 1.25),
                                       ("check", "headstones", "Stage light beams"),
                                       ("check", "wisps", "Sound rings from the subs"),
                                       ("hint", "Put a band in front of the stacks on the Performers tab.")]),
                ("Etherwave Storm", [("hint", "The Synthwave ground under a storm: lightning strikes on the song's "
                                              "biggest beats and the rain gets heavier when the music is louder."),
                                     ("slider", "reactivity", "Ground reacts to the music", 0.0, 2.0),
                                     ("slider", "height_scale", "Wave height", 0.3, 2.0),
                                     ("slider", "speed", "Rain speed", 0.2, 2.5),
                                     ("check", "headstones", "Lightning on the biggest beats"),
                                     ("check", "wisps", "Rain")]),
                ("Stage", [("hint", "A stage with a lighting truss, the speaker stacks pushed back to the corners, "
                                    "and room for performers: add them on the Performers tab."),
                           ("check", "stacks_3d", "3D speaker stacks (off: the ink drawings)"),
                           ("slider", "reactivity", "Cones pump with the music", 0.0, 2.0),
                           ("slider", "height_scale", "Stack size", 0.7, 1.25),
                           ("check", "headstones", "Light beams from the truss"),
                           ("check", "wisps", "Sound rings from the subs")]),
                ("Seasonal", [("season",),
                              ("hint", ""),
                              ("slider", "reactivity", "Scenery reacts to music", 0.0, 2.0),
                              ("slider", "speed", "Drift speed", 0.0, 3.0),
                              ("check", "headstones", "Scenery (trees, eggs, hearts, presents, buildings)"),
                              ("check", "wisps", "In the air (snow, petals, leaves, hearts, fireflies, fireworks)")]),
                ("Weed Style", [("hint", "Rows of fan-leaf plants that sway and glow with their own frequency bands, "
                                         "under a hazy sky with drifting smoke."),
                                ("slider", "reactivity", "Plants react to music", 0.0, 2.0),
                                ("slider", "speed", "Drift speed", 0.0, 3.0),
                                ("check", "headstones", "Plants"),
                                ("check", "wisps", "Drifting smoke")]),
                ("Palm Trees Miami", [("hint", "Palm-lined beach at sunset with a neon sea. The palms glow at the "
                                               "edges with the music and the waves flash on the beat."),
                                      ("slider", "reactivity", "Palms and sea react to music", 0.0, 2.0),
                                      ("slider", "speed", "Cruise speed", 0.0, 3.0),
                                      ("check", "headstones", "Palm trees")]),
                ("Branching Tunnel", [("hint", "Race down a glowing tunnel that keeps forking. The track climbs as the "
                                               "music builds, dives when it drops and banks with the mids. Wall "
                                               "panels light up by frequency band; the biggest hits flash deep ahead and send rings "
                                               "of light rushing towards you."),
                                      ("slider", "reactivity", "Walls react to music", 0.0, 2.0),
                                      ("slider", "speed", "Speed", 0.0, 3.0),
                                      ("slider", "tunnel_curve", "Ride (climbs, dives and banks with the music)", 0.0, 2.5),
                                      ("slider", "tunnel_twist", "Spiral", 0.0, 3.0),
                                      ("check", "headstones", "Branches (forks in the tunnel)"),
                                      ("check", "wisps", "Flashes on big hits"),
                                      ("check", "vehicles", "Vehicles on the floor all the way round")])):
            g = QGroupBox(title)
            gl = QGridLayout(g)
            for r, row in enumerate(rows):
                if row[0] == "season":
                    gl.addWidget(QLabel("Season"), r, 0)
                    self.season_combo = QComboBox()
                    for k, label in themes_lib.SEASONS.items():
                        self.season_combo.addItem(label, k)
                    self.season_combo.currentIndexChanged.connect(
                        lambda _i: self.set_season(self.season_combo.currentData()))
                    gl.addWidget(self.season_combo, r, 1)
                elif row[0] == "hint" and not row[1]:
                    self.season_hint = QLabel("")
                    self.season_hint.setObjectName("muted")
                    self.season_hint.setWordWrap(True)
                    gl.addWidget(self.season_hint, r, 0, 1, 2)
                elif row[0] == "slider":
                    gl.addWidget(QLabel(row[2]), r, 0)
                    gl.addWidget(self._slider(row[1], row[3], row[4]), r, 1)
                elif row[0] == "hint":
                    lab = QLabel(row[1])
                    lab.setObjectName("muted")
                    lab.setWordWrap(True)
                    gl.addWidget(lab, r, 0, 1, 2)
                else:
                    gl.addWidget(self._check(row[1], row[2]), r, 0, 1, 2)
            pages[title] = g
        for key in list(SCENES)[3:]:                 # pages in the same order as the looks, matched by name
            self.scene_stack.addWidget(pages[SCENES[key][0]])
        v.addWidget(self.scene_stack)
        self._show_scene_page(self.settings.scene)

        gm = QGroupBox("What moves with the music")
        m = QGridLayout(gm)
        m.addWidget(QLabel("Background reacts"), 0, 0)
        m.addWidget(self._slider("bg_react", 0.0, 2.0), 0, 1)
        m.addWidget(QLabel("Camera beat kick"), 1, 0)
        m.addWidget(self._slider("cam_kick", 0.0, 2.0), 1, 1)
        m.addWidget(QLabel("Camera drift"), 2, 0)
        m.addWidget(self._slider("camera_motion", 0.0, 2.0), 2, 1)
        self.bganim_chk = QCheckBox("Background animates (clouds, twinkle, sun stripes)")
        self.bganim_chk.setChecked(True)
        self.bganim_chk.toggled.connect(lambda b: self._set("bg_anim", b))
        self.pulse_chk = QCheckBox("Lyrics pulse on the beat")
        self.pulse_chk.setChecked(True)
        self.pulse_chk.toggled.connect(lambda b: self._set("text_pulse", b))
        m.addWidget(self.bganim_chk, 3, 0, 1, 2)
        m.addWidget(self.pulse_chk, 4, 0, 1, 2)
        hint = QLabel("The scene's own slider above sets how much the plane, stars or ground react. "
                      "Set Background reacts to 0 and untick Background animates for a fixed backdrop.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        m.addWidget(hint, 5, 0, 1, 2)
        v.addWidget(gm)

        gc = QGroupBox("Crowd")
        c = QGridLayout(gc)
        c.addWidget(self._check("crowd", "Crowd along the bottom, bopping to the music"), 0, 0, 1, 2)
        self.crowd_style = QComboBox()
        for k, label in crowd_lib.STYLES:
            self.crowd_style.addItem(label, k)
        self.crowd_style.currentIndexChanged.connect(lambda _i: self._set("crowd_style", self.crowd_style.currentData()))
        self.crowd_rows = QComboBox()
        for n, label in ((1, "1 row"), (2, "2 rows"), (3, "3 rows (most depth)")):
            self.crowd_rows.addItem(label, n)
        self.crowd_rows.currentIndexChanged.connect(lambda _i: self._set("crowd_rows", self.crowd_rows.currentData()))
        self.crowd_col = QComboBox()
        for k, label in crowd_lib.COLOURS:
            self.crowd_col.addItem(label, k)
        self.crowd_col.currentIndexChanged.connect(lambda _i: self._set("crowd_color", self.crowd_col.currentData()))
        c.addWidget(QLabel("Style"), 1, 0)
        c.addWidget(self.crowd_style, 1, 1)
        c.addWidget(QLabel("Rows"), 2, 0)
        c.addWidget(self.crowd_rows, 2, 1)
        c.addWidget(QLabel("Colour"), 3, 0)
        c.addWidget(self.crowd_col, 3, 1)
        c.addWidget(QLabel("Height"), 4, 0)
        c.addWidget(self._slider("crowd_height", 0.12, 0.45), 4, 1)
        c.addWidget(QLabel("Bop"), 5, 0)
        c.addWidget(self._slider("crowd_bop", 0.0, 2.0), 5, 1)
        v.addWidget(gc)

        gcv = QGroupBox("Cover art")
        cv = QGridLayout(gcv)
        self.cover_thumb = QLabel("No cover")
        self.cover_thumb.setFixedSize(96, 96)
        self.cover_thumb.setAlignment(Qt.AlignCenter)
        self.cover_thumb.setStyleSheet("border: 1px solid #3a4046; border-radius: 6px;")
        cv.addWidget(self.cover_thumb, 0, 0, 4, 1)
        self.cover_mp3_btn = QPushButton("Use the song's cover")
        self.cover_mp3_btn.setToolTip("The cover art embedded in the MP3's tags")
        self.cover_mp3_btn.clicked.connect(self.use_mp3_cover)
        self.cover_pick_btn = QPushButton("Choose image…")
        self.cover_pick_btn.clicked.connect(self.pick_cover)
        self.cover_rm_btn = QPushButton("Remove")
        self.cover_rm_btn.clicked.connect(self.remove_cover)
        bl = QHBoxLayout()
        for b in (self.cover_mp3_btn, self.cover_pick_btn, self.cover_rm_btn):
            bl.addWidget(b)
        cv.addLayout(bl, 0, 1, 1, 2)
        self.cover_lbl = QLabel("")
        self.cover_lbl.setWordWrap(True)
        cv.addWidget(self.cover_lbl, 1, 1, 1, 2)
        self.cover_chk = self._check("cover", "Show the cover in the middle")
        cv.addWidget(self.cover_chk, 2, 1, 1, 2)
        cv.addWidget(self._check("cover_hide_lyrics", "Instead of the lyrics (off: lyrics above it)"), 3, 1, 1, 2)
        self.cover_motion = QComboBox()
        for k, label in cover_lib.MOTIONS:
            self.cover_motion.addItem(label, k)
        self.cover_motion.currentIndexChanged.connect(lambda _i: self._set("cover_motion", self.cover_motion.currentData()))
        self.cover_outline = QComboBox()
        for k, label in cover_lib.OUTLINES:
            self.cover_outline.addItem(label, k)
        self.cover_outline.currentIndexChanged.connect(
            lambda _i: self._set("cover_outline", self.cover_outline.currentData()))
        cv.addWidget(QLabel("Motion"), 4, 0)
        cv.addWidget(self.cover_motion, 4, 1, 1, 2)
        cv.addWidget(QLabel("Outline"), 5, 0)
        cv.addWidget(self.cover_outline, 5, 1, 1, 2)
        cv.addWidget(QLabel("Size"), 6, 0)
        cv.addWidget(self._slider("cover_size", 0.2, 0.8), 6, 1, 1, 2)
        v.addWidget(gcv)

        gsp = QGroupBox("Spectrum bars")
        sp = QGridLayout(gsp)
        sp.addWidget(self._check("spectrum", "On the edges of the frame"), 0, 0, 1, 2)
        note = QLabel("Style and colours here also set the bars around the cover (Cover art → Outline).")
        note.setWordWrap(True)
        sp.addWidget(note, 9, 0, 1, 2)
        self.spec_combos = {}
        for row, (key, label, items) in enumerate((("spectrum_layout", "Layout", spectrum_lib.LAYOUTS),
                                                  ("spectrum_style", "Style", spectrum_lib.STYLES),
                                                  ("spectrum_colors", "Colours", spectrum_lib.COLOURS)), start=1):
            cb = QComboBox()
            for k, text in items:
                cb.addItem(text, k)
            cb.currentIndexChanged.connect(lambda _i, cb=cb, key=key: self._set(key, cb.currentData()))
            self.spec_combos[key] = cb
            sp.addWidget(QLabel(label), row, 0)
            sp.addWidget(cb, row, 1)
        self.spec_bars = QSpinBox()
        self.spec_bars.setRange(12, 128)
        self.spec_bars.setSingleStep(4)
        self.spec_bars.valueChanged.connect(lambda v: self._set("spectrum_bars", int(v)))
        sp.addWidget(QLabel("Bars"), 4, 0)
        sp.addWidget(self.spec_bars, 4, 1)
        for row, (key, label, lo, hi) in enumerate((("spectrum_height", "Reach", 0.06, 0.4),
                                                   ("spectrum_opacity", "Opacity", 0.2, 1.0),
                                                   ("spectrum_react", "Beat pulse", 0.0, 2.0)), start=5):
            sp.addWidget(QLabel(label), row, 0)
            sp.addWidget(self._slider(key, lo, hi), row, 1)
        sp.addWidget(self._check("spectrum_glow", "Glow"), 8, 0, 1, 2)
        self.spec_custom = QWidget()
        cl = QHBoxLayout(self.spec_custom)
        cl.setContentsMargins(0, 0, 0, 0)
        self.spec_c_btns = {}
        for key, label in (("spectrum_c1", "Lows"), ("spectrum_c2", "Highs")):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, key=key: self._pick_spec_colour(key))
            self.spec_c_btns[key] = b
            cl.addWidget(b)
        sp.addWidget(self.spec_custom, 10, 0, 1, 2)
        self.spec_combos["spectrum_colors"].currentIndexChanged.connect(lambda _i: self._spec_custom_ui())
        v.addWidget(gsp)

        gs = QGroupBox("Scribbles")
        sc = QGridLayout(gs)
        sc.addWidget(self._check("scribbles", "Scribble layers behind everything (crazy nonsense)"), 0, 0, 1, 2)
        self.scribble_style = QComboBox()
        for k, label in scribble_lib.STYLES:
            self.scribble_style.addItem(label, k)
        self.scribble_style.currentIndexChanged.connect(
            lambda _i: self._set("scribble_style", self.scribble_style.currentData()))
        self.scribble_layers = QComboBox()
        for n, label in ((1, "1 layer"), (2, "2 layers"), (3, "3 layers (most depth)")):
            self.scribble_layers.addItem(label, n)
        self.scribble_layers.setCurrentIndex(2)
        self.scribble_layers.currentIndexChanged.connect(
            lambda _i: self._set("scribble_layers", self.scribble_layers.currentData()))
        sc.addWidget(QLabel("Style"), 1, 0)
        sc.addWidget(self.scribble_style, 1, 1)
        sc.addWidget(QLabel("Layers"), 2, 0)
        sc.addWidget(self.scribble_layers, 2, 1)
        sc.addWidget(QLabel("Strength"), 3, 0)
        sc.addWidget(self._slider("scribble_opacity", 0.0, 3.0), 3, 1)
        sc.addWidget(QLabel("Drift"), 4, 0)
        sc.addWidget(self._slider("scribble_speed", 0.0, 4.0), 4, 1)
        sc.addWidget(QLabel("Flash with the music"), 5, 0)
        sc.addWidget(self._slider("scribble_react", 0.0, 2.0), 5, 1)
        hint = QLabel("Layers at different depths: the far one faint and slow, the near one stronger. They wobble "
                      "like hand-drawn animation and flash with the bass, the mids and the beat.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        sc.addWidget(hint, 6, 0, 1, 2)
        v.addWidget(gs)

        g2 = QGroupBox("Colours and text")
        f = QGridLayout(g2)
        self.pal_combo = QComboBox()
        self.pal_combo.currentIndexChanged.connect(
            lambda i: i >= 0 and self.pal_combo.itemData(i) and self._set("palette", self.pal_combo.itemData(i)))
        f.addWidget(QLabel("Palette"), 0, 0)
        f.addWidget(self.pal_combo, 0, 1)
        f.addWidget(QLabel("Glow"), 2, 0)
        f.addWidget(self._slider("bloom", 0.0, 2.5), 2, 1)
        f.addWidget(QLabel("Font"), 3, 0)
        self.font_combo = QComboBox()
        self.font_combo.setMaxVisibleItems(16)
        self._fill_fonts()
        self.font_combo.activated.connect(self._font_chosen)
        f.addWidget(self.font_combo, 3, 1)
        f.addWidget(QLabel("Text size"), 4, 0)
        f.addWidget(self._slider("text_scale", 0.6, 1.5), 4, 1)
        self.card_chk = QCheckBox("Title card at the start")
        self.card_chk.setChecked(True)
        self.card_chk.toggled.connect(lambda b: self._set("title_card", b))
        self.bar_chk = QCheckBox("Progress bar")
        self.bar_chk.setChecked(True)
        self.bar_chk.toggled.connect(lambda b: self._set("progress_bar", b))
        hb = QHBoxLayout()
        hb.addWidget(self.card_chk)
        hb.addWidget(self.bar_chk)
        f.addLayout(hb, 5, 0, 1, 2)
        self.under_chk = QCheckBox("Underline the word being sung")
        self.under_chk.setToolTip("A bar grows under each word while it's sung, so you can follow the karaoke "
                                  "timing without relying on the highlight colour.")
        self.under_chk.toggled.connect(lambda b: self._set("underline_word", b))
        f.addWidget(self.under_chk, 6, 0, 1, 2)
        v.addWidget(g2)
        v.addStretch(1)
        self._fill_palettes()
        return w

    def _fill_palettes(self):
        scene = self.settings.scene if self.settings.scene in SCENES else "synthwave"
        mine = core.scene_palettes(scene, self.settings.season)
        self.pal_combo.blockSignals(True)
        self.pal_combo.clear()
        names = mine + [p for p in PALETTES if p not in mine]
        for i, name in enumerate(names):
            if i == len(mine):
                self.pal_combo.insertSeparator(self.pal_combo.count())
            pal = PALETTES[name]
            pm = QPixmap(48, 14)
            pm.fill(QColor(pal["sky_horizon"]))
            qp = QPainter(pm)
            for j, k in enumerate(("mid", "high", "highlight")):
                qp.fillRect(12 + j * 12, 0, 12, 14, QColor(pal[k]))
            qp.end()
            self.pal_combo.addItem(QIcon(pm), name, name)
        idx = self.pal_combo.findData(self.settings.palette)
        self.pal_combo.setCurrentIndex(max(idx, 0))
        self.pal_combo.blockSignals(False)

    def _fill_fonts(self):
        self.font_combo.blockSignals(True)
        self.font_combo.clear()
        for label, key in bundled_fonts():
            self.font_combo.addItem(label, key)
            self.font_combo.setItemData(self.font_combo.count() - 1, make_font(key, 15), Qt.FontRole)
        cur = self.settings.font_path or DEFAULT_FONT
        if self.font_combo.findData(cur) < 0 and Path(cur).exists():
            self.font_combo.addItem(Path(cur).stem + "  (your file)", cur)
            self.font_combo.setItemData(self.font_combo.count() - 1, make_font(cur, 15), Qt.FontRole)
        self.font_combo.addItem("Choose a font file…", "__custom__")
        self.font_combo.setCurrentIndex(max(self.font_combo.findData(cur), 0))
        self.font_combo.blockSignals(False)

    def _font_chosen(self, i):
        key = self.font_combo.itemData(i)
        if key == "__custom__":
            p, _ = QFileDialog.getOpenFileName(self, "Choose font", "", "Fonts (*.ttf *.otf)")
            if p:
                self.settings.font_path = p
                self._changed()
            self._fill_fonts()
            return
        self.settings.font_path = "" if key == DEFAULT_FONT else key
        self._changed()

    def _show_scene_page(self, key):
        idx = list(SCENES).index(key)
        for i in range(self.scene_stack.count()):
            pol = QSizePolicy.Preferred if i == idx else QSizePolicy.Ignored
            self.scene_stack.widget(i).setSizePolicy(QSizePolicy.Preferred, pol)
        self.scene_stack.setCurrentIndex(idx)
        self.scene_stack.updateGeometry()

    def set_scene(self, key):
        self.settings.scene = key
        self.scene_btns[key].setChecked(True)
        self._show_scene_page(key)
        self._perf_tab_state()
        self._frame_notes()
        note = core.frame_note(key, self.settings.frame)
        if note and note[0] == "warn":
            self.statusBar().showMessage("⚠ " + note[1], 12000)
        if self.settings.palette not in core.scene_palettes(key, self.settings.season):
            self.settings.palette = core.scene_palettes(key, self.settings.season)[0]
        self._fill_palettes()
        self._changed()

    SEASON_HINTS = {
        "newyear": "A snowy night by the city: lit windows flicker with the music and fireworks burst on the "
                   "song's biggest beats, with gold confetti in the air.",
        "valentines": "Floating hearts that spin and beat with the music, pink trees and rising hearts.",
        "easter": "Painted eggs across a spring meadow that rock with their own frequency bands, falling petals.",
        "spring": "Cherry blossom trees on rolling hills, petals drifting down.",
        "summer": "Green hills and full trees under a high sun; at dusk, fireflies that flash with the highs.",
        "fall": "Orange, red and gold trees, a carpet of leaves and leaves tumbling down.",
        "winter": "Bare trees and snowy pines, falling snow and the northern lights pulsing with the bass.",
        "christmas": "Pines with twinkling lights that flash on the beat, presents that hop, snowmen and snow.",
    }

    def set_season(self, key):
        if key not in themes_lib.SEASONS:
            return
        self.settings.season = key
        self.season_hint.setText(self.SEASON_HINTS.get(key, ""))
        if self.settings.scene == "seasonal" and self.settings.palette not in core.scene_palettes("seasonal", key):
            self.settings.palette = core.scene_palettes("seasonal", key)[0]
            self._fill_palettes()
        self._changed()

    def _tab_export(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Video")
        f = QFormLayout(g)
        self.size_combo = QComboBox()
        for label, wh, frame in SIZES:
            self.size_combo.addItem(label, (wh, frame))
        self.size_combo.insertSeparator(4)
        self.size_combo.insertSeparator(8)
        self.frame_note = QLabel("")
        self.frame_note.setWordWrap(True)
        self.frame_note.setVisible(False)
        self.size_combo.currentIndexChanged.connect(self._size_changed)
        self.fps_combo = QComboBox()
        self.fps_combo.addItems(["30 fps", "60 fps"])
        self.q_combo = QComboBox()
        self.q_combo.addItems(["Standard", "High", "Small file"])
        self.codec_combo = QComboBox()
        for cid, (label, *_rest) in CODECS.items():
            self.codec_combo.addItem(label + "  (checking…)", cid)
        self.codec_combo.currentIndexChanged.connect(self._codec_changed)
        self.codec_note = QLabel("")
        self.codec_note.setObjectName("muted")
        self.codec_note.setWordWrap(True)
        f.addRow("Size", self.size_combo)
        f.addRow("", self.frame_note)
        f.addRow("Frame rate", self.fps_combo)
        f.addRow("Encoder", self.codec_combo)
        f.addRow("", self.codec_note)
        f.addRow("Quality", self.q_combo)
        v.addWidget(g)

        g2 = QGroupBox("Length")
        gl = QGridLayout(g2)
        self.len_combo = QComboBox()
        for label, secs in LENGTHS:
            self.len_combo.addItem(label, secs)
        self.len_combo.currentIndexChanged.connect(self._range_changed)
        self.len_combo.currentIndexChanged.connect(lambda *_: self.save_timer.start())
        self.custom_spin = QDoubleSpinBox()
        self.custom_spin.setDecimals(1)
        self.custom_spin.setRange(1, 3600)
        self.custom_spin.setValue(90)
        self.custom_spin.setSuffix(" s")
        self.custom_spin.valueChanged.connect(self._range_changed)
        self.custom_spin.valueChanged.connect(lambda *_: self.save_timer.start())
        self.start_spin = QDoubleSpinBox()
        self.start_spin.setDecimals(2)
        self.start_spin.setSuffix(" s")
        self.start_spin.setRange(0, 0)
        self.start_spin.valueChanged.connect(self._range_changed)
        self.start_spin.valueChanged.connect(lambda *_: self.save_timer.start())
        bs = QPushButton("← playhead")
        bs.clicked.connect(lambda: self.start_spin.setValue(self.t))
        bl = QPushButton("First lyric")
        bl.setToolTip("Start 2 seconds before the first sung line")
        bl.clicked.connect(lambda: self.lines and self.start_spin.setValue(
            max(0.0, self.lines[0]["start"] + self.settings.lyric_offset - 2.0)))
        self.range_lbl = QLabel("")
        self.range_lbl.setWordWrap(True)
        gl.addWidget(QLabel("Max length"), 0, 0)
        gl.addWidget(self.len_combo, 0, 1, 1, 2)
        self.custom_lbl = QLabel("Custom length")
        gl.addWidget(self.custom_lbl, 1, 0)
        gl.addWidget(self.custom_spin, 1, 1, 1, 2)
        gl.addWidget(QLabel("Start at"), 2, 0)
        gl.addWidget(self.start_spin, 2, 1)
        sb = QHBoxLayout()
        sb.addWidget(bs)
        sb.addWidget(bl)
        gl.addLayout(sb, 2, 2)
        gl.addWidget(self.range_lbl, 3, 0, 1, 3)
        v.addWidget(g2)
        self._range_changed()

        g3 = QGroupBox("Output")
        ol = QHBoxLayout(g3)
        self.out_edit = QLineEdit()
        ob = QPushButton("Browse…")
        ob.clicked.connect(self.pick_output)
        ol.addWidget(self.out_edit, 1)
        ol.addWidget(ob)
        v.addWidget(g3)

        self.export_btn = QPushButton("Export video")
        self.export_btn.setObjectName("primary")
        self.export_btn.setMinimumHeight(40)
        self.export_btn.clicked.connect(self.start_export)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(lambda: self.export_job and self.export_job.cancel())
        row = QHBoxLayout()
        row.addWidget(self.export_btn, 1)
        row.addWidget(self.cancel_btn)
        v.addLayout(row)
        self.exp_bar = QProgressBar()
        self.exp_bar.setRange(0, 1000)
        self.exp_bar.setVisible(False)
        v.addWidget(self.exp_bar)
        self.exp_lbl = QLabel("")
        self.exp_lbl.setObjectName("muted")
        self.exp_lbl.setWordWrap(True)
        v.addWidget(self.exp_lbl)
        self.reveal_btn = QPushButton("Show in folder")
        self.reveal_btn.setVisible(False)
        self.reveal_btn.clicked.connect(self._reveal)
        v.addWidget(self.reveal_btn)
        v.addStretch(1)
        return w

    def _shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.setContext(Qt.WindowShortcut)
            s.activated.connect(lambda: None if self._typing() else fn())
        sc("Space", self.toggle_play)
        sc("Left", lambda: self.seek(self.t - 5))
        sc("Right", lambda: self.seek(self.t + 5))
        sc("M", self.flip_mode)
        sc("T", self.tap)
        sc("S", self.set_selected_to_playhead)
        sc("Delete", lambda: self.tabs.currentWidget() is self._stickers_tab and self.delete_sticker())

    def _typing(self) -> bool:
        fw = QApplication.focusWidget()
        return isinstance(fw, (QLineEdit, QPlainTextEdit)) or (
            isinstance(fw, QTableWidget) and fw.state() == QAbstractItemView.EditingState)

    def _enable(self, on: bool):
        for wdg in (self.play_btn, self.scrub, self.align_btn, self.export_btn, self.realign_btn, self.detect_btn):
            wdg.setEnabled(on)

    # ── drag & drop / files ──
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(STICKER_MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(STICKER_MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        if e.mimeData().hasFormat(STICKER_MIME):
            sid = bytes(e.mimeData().data(STICKER_MIME)).decode()
            pos = self.view.mapFrom(self, e.position().toPoint())
            nx, ny = self.view._norm(pos)
            if 0 <= nx <= 1 and 0 <= ny <= 1:
                self.add_sticker(sid, nx, ny)
            else:
                self.add_sticker(sid)
            e.acceptProposedAction()
            return
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        audio = [p for p in paths if Path(p).suffix.lower() in AUDIO_EXT]
        others = [p for p in paths if p not in audio]
        if audio:
            self.load_audio(audio[0], then_files=others)
        else:
            for p in others:
                self.load_text_file(p)

    def load_demo(self):
        """Copy the bundled demo into the user data folder (writable, stable path) and load it, pre-timed."""
        src = Path(__file__).resolve().parent / "demo"
        dst = data_dir() / "demo"
        dst.mkdir(parents=True, exist_ok=True)
        import shutil
        for name in ("demo_song.mp3", "demo_song.lrc"):
            if not (dst / name).exists():
                shutil.copyfile(src / name, dst / name)
        self.load_audio(str(dst / "demo_song.mp3"), then_files=[str(dst / "demo_song.lrc")])

    def show_about(self):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser
        from . import version_string
        dlg = QDialog(self)
        dlg.setWindowTitle("About LyricViz")
        dlg.resize(720, 640)
        v = QVBoxLayout(dlg)
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(Path(__file__).resolve().parent / "icons" / "icon_128.png")))
        top.addWidget(logo)
        info = QLabel(f"<h2>LyricViz {version_string()}</h2>"
                      + (f"<small>{version_string(long=True)}</small><br>" if "commit" in version_string(True) else "") +
                      "Turns a song and its lyrics into a square, audio-reactive lyric video.<br>"
                      "Released under the MIT licence. Bundled components keep their own licences (below). "
                      "The Uncle Skullface character art is © NiteMayr: free to use in videos made with LyricViz, "
                      "CC BY-SA 4.0 for anything else.")
        info.setWordWrap(True)
        top.addWidget(info, 1)
        v.addLayout(top)
        text = QTextBrowser()
        text.setOpenExternalLinks(True)
        parts = []
        for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            f = resource_root() / name
            if f.exists():
                body = f.read_text(encoding="utf-8")
                parts.append(body if name.endswith(".md") else f"## LyricViz licence\n\n```\n{body}\n```")
        text.setMarkdown("\n\n".join(parts) or "Licence files not found.")
        v.addWidget(text, 1)
        row = QHBoxLayout()
        logs = QPushButton("Open crash logs folder")
        logs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(logs_dir()))))
        lic = QPushButton("Open licence texts folder")
        lic.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(resource_root() / "licenses"))))
        row.addWidget(logs)
        row.addWidget(lic)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        row.addWidget(bb)
        v.addLayout(row)
        dlg.exec()

    def pick_audio(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open audio", "", "Audio (*.mp3 *.wav *.flac *.m4a *.ogg *.aac *.opus)")
        if p:
            self.load_audio(p)

    def pick_lyrics(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open lyrics", "", "Lyrics (*.txt *.lrc)")
        if p:
            self.load_text_file(p)

    def load_text_file(self, p: str):
        try:
            text = Path(p).read_text(encoding="utf-8-sig")
        except Exception as e:
            QMessageBox.warning(self, "LyricViz", f"Couldn't read {p}:\n{e}")
            return
        if Path(p).suffix.lower() == ".lrc" or core.LRC_LINE_RE.search(text):
            self._apply_lrc(text)
        else:
            self.lyrics_edit.setPlainText(text)
            self.tabs.setCurrentIndex(0)

    def load_audio(self, path: str, then_files=()):
        self._user_loaded = True
        self.stop()
        self.song_lbl.setText(f"Loading {Path(path).name}…")
        self._enable(False)
        self._pending_files = list(then_files)
        self._load_gen = getattr(self, "_load_gen", 0) + 1
        gen = self._load_gen
        job = LoadJob(path)
        self._jobs = [j for j in getattr(self, "_jobs", []) if j.isRunning()] + [job]  # keep refs alive
        job.loaded.connect(lambda y, a, tg: gen == self._load_gen and self._audio_loaded(path, y, a, tg))
        job.failed.connect(lambda m: gen == self._load_gen and (
            QMessageBox.warning(self, "LyricViz", f"Couldn't load audio:\n{m}"),
            self.song_lbl.setText("No song loaded")))
        job.start()

    def _audio_loaded(self, path, y, a, found=None):
        self.audio_path, self.samples, self.analysis = path, y, a
        self.song_lbl.setText(Path(path).stem)
        self.t = 0.0
        if self.player:
            self.player.setSource(QUrl.fromLocalFile(path))
        self.start_spin.setRange(0, a.duration)
        self.start_spin.setValue(0.0)
        self.out_edit.setText(str(Path(path).with_name(Path(path).stem + "_lyricviz.mp4")))
        self._enable(True)
        self.file_tags = found or {}
        is_new = not self._load_project()
        if is_new:
            self.settings = Settings()
            self.lines = []
            self._sync_widgets_from_state()
            self.lyrics_edit.setPlainText("")
        self._apply_tags(overwrite=False, use_lyrics=is_new)
        self._song_cover(is_new)
        for p in getattr(self, "_pending_files", []):
            self.load_text_file(p)
        self._pending_files = []
        self._save_last()
        self._dirty = True

    # ── cover art ──
    def _song_cover(self, is_new: bool):
        """After a song loads: keep a cover from its tags up to date, or offer it."""
        mp3 = (getattr(self, "file_tags", {}) or {}).get("cover", "")
        st = self.settings
        if st.cover_from_mp3:                     # the project uses the song's cover: point at this song's copy
            st.cover_file = mp3
            if not mp3:
                st.cover = False
        elif is_new and mp3 and not st.cover_file:
            st.cover_file, st.cover_from_mp3 = mp3, True     # ready to use, but off until they turn it on
        self._cover_ui()
        if mp3 and not st.cover:
            self.statusBar().showMessage("ℹ This song has cover art: show it from Look → Cover art.", 10000)

    def _cover_ui(self):
        st = self.settings
        mp3 = (getattr(self, "file_tags", {}) or {}).get("cover", "")
        f = st.cover_file if st.cover_file and Path(st.cover_file).is_file() else ""
        if f:
            img = QImage(f)
            self.cover_thumb.setPixmap(QPixmap.fromImage(img.scaled(94, 94, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
        else:
            self.cover_thumb.clear()
            self.cover_thumb.setText("No cover")
        self.cover_mp3_btn.setEnabled(bool(mp3) and not (st.cover_from_mp3 and f == mp3))
        self.cover_rm_btn.setEnabled(bool(f))
        self.cover_chk.setEnabled(bool(f))
        if not f:
            set_status(self.cover_lbl, "info", "This song has no cover art in its tags. Choose an image instead."
                       if self.audio_path and not mp3 else "Load a song, or choose an image.")
        elif st.cover_from_mp3:
            set_status(self.cover_lbl, "ok", "Using the cover from the song's tags."
                       + ("" if st.cover else " Tick Show the cover to put it in the video."))
        else:
            set_status(self.cover_lbl, "ok", f"Using {Path(f).name}."
                       + ("" if st.cover else " Tick Show the cover to put it in the video."))

    def _pick_spec_colour(self, key):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(getattr(self.settings, key)), self, "Spectrum colour")
        if c.isValid():
            self._set(key, c.name())
            self._spec_custom_ui()

    def _spec_custom_ui(self):
        st = self.settings
        self.spec_custom.setVisible(st.spectrum_colors == "custom")
        for key, b in self.spec_c_btns.items():
            c = QColor(getattr(st, key))
            fg = "#000000" if c.lightnessF() > 0.55 else "#ffffff"
            b.setStyleSheet(f"background: {c.name()}; color: {fg};")

    def use_mp3_cover(self):
        mp3 = (getattr(self, "file_tags", {}) or {}).get("cover", "")
        if not mp3:
            return
        self.settings.cover_file, self.settings.cover_from_mp3 = mp3, True
        self._set_cover_on()

    def pick_cover(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose cover art", str(Path(self.audio_path or Path.home()).parent),
                                           "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not p:
            return
        if QImage(p).isNull():
            QMessageBox.warning(self, "LyricViz", "That image couldn't be opened.")
            return
        self.settings.cover_file, self.settings.cover_from_mp3 = p, False
        self._set_cover_on()

    def _set_cover_on(self):
        self.settings.cover = True
        self.cover_chk.blockSignals(True)
        self.cover_chk.setChecked(True)
        self.cover_chk.blockSignals(False)
        self._cover_ui()
        self._changed()

    def remove_cover(self):
        self.settings.cover, self.settings.cover_file, self.settings.cover_from_mp3 = False, "", False
        self.cover_chk.blockSignals(True)
        self.cover_chk.setChecked(False)
        self.cover_chk.blockSignals(False)
        self._cover_ui()
        self._changed()

    DETAIL_FIELDS = [("featuring", "Featuring"), ("album", "Album"), ("year", "Year"), ("genre", "Genre"),
                     ("writers", "Written by"), ("producers", "Produced by"), ("label", "Label")]

    def _apply_tags(self, overwrite: bool, use_lyrics: bool):
        """Fill song details (and, for a new song, the lyric sheet) from the file's tags."""
        tg = getattr(self, "file_tags", {}) or {}
        got = []
        for key in ("title", "artist") + tuple(k for k, _ in self.DETAIL_FIELDS):
            val = tg.get(key, "")
            if val and (overwrite or not getattr(self.settings, key)):
                setattr(self.settings, key, val)
                got.append(key)
        lyr = tg.get("lyrics", "")
        took_lyrics = False
        if use_lyrics and lyr and not self.lyrics_text.strip():
            if core.LRC_LINE_RE.search(lyr):
                self._apply_lrc(lyr)
            else:
                self.lyrics_edit.setPlainText(lyr)
            took_lyrics = True
        self._updating = True
        self.title_edit.setText(self.settings.title)
        self.artist_edit.setText(self.settings.artist)
        for key, edit in self.detail_edits.items():
            edit.setText(getattr(self.settings, key))
        self._updating = False
        gid = stickers.genre_from_tag(self.settings.genre) if self.settings.genre else None
        if gid and self.genre_combo.findData(gid) >= 0:
            self.genre_combo.setCurrentIndex(self.genre_combo.findData(gid))
        if got or took_lyrics:
            names = [{"title": "title", "artist": "artist", "featuring": "featured artist", "album": "album",
                      "year": "year", "genre": "genre", "writers": "writers", "producers": "producers",
                      "label": "label"}[k] for k in got] + (["the lyrics"] if took_lyrics else [])
            msg = "Read from the file's tags: " + ", ".join(names) + "."
            if took_lyrics:
                msg += " The lyrics aren't timed yet: use Auto-align on the Sync tab."
            if gid:
                msg += f" Sticker genre set to {self.genre_combo.currentText().split('  (')[0]}."
            set_status(self.tags_lbl, "ok", msg)
            if got:
                self.more_btn.setChecked(True)
            self._changed()
        elif overwrite:
            set_status(self.tags_lbl, "info", "This file has no song details in its tags.")
        else:
            self.tags_lbl.setText("")

    def _apply_lrc(self, text: str):
        lines, tags = core.parse_lrc(text)
        if not lines:
            QMessageBox.information(self, "LyricViz", "No timed lines found in that .lrc file.")
            return
        self.lines = lines
        self._updating = True
        self.lyrics_edit.setPlainText("\n".join(l["text"] for l in lines))
        self._updating = False
        self.lyrics_text = self.lyrics_edit.toPlainText()
        if tags.get("ti") and not self.settings.title:
            self.title_edit.setText(tags["ti"])
        if tags.get("ar") and not self.settings.artist:
            self.artist_edit.setText(tags["ar"])
        self._lines_changed()
        self.tabs.setCurrentIndex(1)

    # ── state ──
    def _set(self, key, value):
        if self._updating:
            return
        setattr(self.settings, key, value)
        self._updating = True
        for k, sl, scale in getattr(self, "_sliders", []):
            if k == key and sl.value() != int(value * scale) and not isinstance(value, (str, bool)):
                sl.setValue(int(value * scale))
        for k, chk in getattr(self, "_checks", []):
            if k == key and isinstance(value, bool) and chk.isChecked() != value:
                chk.setChecked(value)
        self._updating = False
        self._changed()

    def _changed(self):
        self._dirty = True
        self.save_timer.start()

    def _lyrics_changed(self):
        if self._updating:
            return
        self.lyrics_text = self.lyrics_edit.toPlainText()
        sheet = core.sheet_lines(self.lyrics_text)
        if not self.lines and sheet and self.analysis:
            self.lines = core.spread_lines(sheet, self.analysis.duration)
            self._rough = True
            self._refresh_table()
        self._update_stale()
        self._changed()

    def _update_stale(self):
        sheet = core.sheet_lines(self.lyrics_text)
        if self.lines and sheet != [l["text"] for l in self.lines]:
            set_status(self.stale_lbl, "warn", "The lyric sheet has changed since these timings were made. "
                                               "Run Auto-align or Spread evenly to use the new text.")
        elif self.lines and getattr(self, "_rough", False):
            set_status(self.stale_lbl, "info", "These are rough, evenly spread timings. Run Auto-align, or use Tap sync.")
        else:
            self.stale_lbl.setText("")

    def _lines_changed(self, refresh=True):
        self.lines = core.finalize_lines(self.lines)
        if refresh:
            self._refresh_table()
        self._update_stale()
        self._changed()

    def _refresh_table(self):
        self._updating = True
        self.table.setRowCount(len(self.lines))
        for i, ln in enumerate(self.lines):
            a = QTableWidgetItem(fmt(ln["start"]))
            a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, 0, a)
            self.table.setItem(i, 1, QTableWidgetItem(ln["text"]))
        self._updating = False

    def _table_edited(self, item):
        if self._updating:
            return
        r, c = item.row(), item.column()
        ln = self.lines[r]
        if c == 0:
            v = parse_time(item.text())
            if v is None:
                self._refresh_table()
                return
            core.shift_line(ln, self._clamp_line(r, v))
        else:
            ln["text"] = item.text().strip()
            ln["words"] = []
        self._lines_changed()
        self.table.selectRow(r)

    def _clamp_line(self, r, v):
        lo = self.lines[r - 1]["start"] + 0.05 if r > 0 else 0.0
        hi = self.lines[r + 1]["start"] - 0.05 if r + 1 < len(self.lines) else self._dur()
        return min(max(v, lo), hi)

    def _sel_rows(self):
        return sorted({i.row() for i in self.table.selectedIndexes()})

    def _jump_to_line(self, r):
        self.seek(self.lines[r]["start"] + self.settings.lyric_offset - 0.5)

    def set_selected_to_playhead(self):
        rows = self._sel_rows()
        if not rows:
            return
        r = rows[0]
        core.shift_line(self.lines[r], self._clamp_line(r, self.t - self.settings.lyric_offset))
        self._lines_changed()
        self.table.selectRow(min(r + 1, len(self.lines) - 1))

    def nudge(self, d):
        rows = self._sel_rows()
        for r in rows:
            core.shift_line(self.lines[r], self._clamp_line(r, self.lines[r]["start"] + d))
        if rows:
            self._lines_changed()
            self.table.selectRow(rows[0])

    def spread_evenly(self):
        sheet = core.sheet_lines(self.lyrics_text)
        if not sheet or not self.analysis:
            return
        self.lines = core.spread_lines(sheet, self.analysis.duration)
        self._rough = True
        self._lines_changed()

    def _tap_toggled(self, on):
        self.tap_mode = on
        if on:
            if not self.lines:
                self.spread_evenly()
            rows = self._sel_rows()
            self.tap_index = rows[0] if rows else 0
            self.table.selectRow(self.tap_index)
            self.align_lbl.setText("Tap sync: play, then press T as each line starts.")
            if not self.playing:
                self.seek(max(0, self.lines[self.tap_index]["start"] - 3) if self.tap_index else 0)
                self.toggle_play()

    def tap(self):
        if not self.tap_mode or self.tap_index >= len(self.lines):
            return
        t = self.t - self.settings.lyric_offset
        i = self.tap_index
        d = t - self.lines[i]["start"]
        for j in range(i, len(self.lines)):
            core.shift_line(self.lines[j], self.lines[j]["start"] + d)
        for w in self.lines[i]["words"][1:]:
            w["t0"] = w["t1"] = None
        self.lines[i]["end"] = None
        if i > 0 and self.lines[i - 1].get("end", 0) > t - 0.05:
            self.lines[i - 1]["end"] = t - 0.05
        self._rough = False
        self._lines_changed()
        self.tap_index += 1
        if self.tap_index >= len(self.lines):
            self.tap_btn.setChecked(False)
            self.align_lbl.setText("Tap sync finished. Fine-tune with ±0.1 s or Auto-align.")
        else:
            self.table.selectRow(self.tap_index)

    def import_lrc(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import LRC", "", "LRC (*.lrc);;All files (*)")
        if p:
            self._apply_lrc(Path(p).read_text(encoding="utf-8-sig"))

    def export_lrc(self):
        if not self.lines:
            return
        default = str(Path(self.audio_path).with_suffix(".lrc")) if self.audio_path else "lyrics.lrc"
        p, _ = QFileDialog.getSaveFileName(self, "Save LRC", default, "LRC (*.lrc)")
        if p:
            Path(p).write_text(core.to_lrc(self.lines, self.settings.title, self.settings.artist), encoding="utf-8")

    # ── whisper ──
    def detect_lyrics(self):
        if not self.analysis or self.align_proc:
            return
        if self.lyrics_text.strip() and QMessageBox.question(
                self, "Detect lyrics", "This replaces the lyric sheet and timings you have now with what Whisper "
                                       "hears. Continue?") != QMessageBox.Yes:
            return
        self.tabs.setCurrentIndex(1)   # progress shows on the Sync tab
        self.start_align(sheet=["(detect)"], mode="transcribe")

    def realign_selected(self):
        rows = self._sel_rows()
        if not rows or not self.lines:
            QMessageBox.information(self, "LyricViz", "Select the first line that's wrong (fix its start with S "
                                    "or ±0.1 s first), then press Re-align from selected.")
            return
        r0 = rows[0]
        r1 = rows[-1] if len(rows) > 1 else len(self.lines) - 1
        prev_start = self.lines[r0 - 1]["start"] + 0.1 if r0 > 0 else 0.0
        start = max(prev_start, self.lines[r0]["start"] - 0.6, 0.0)
        end = self.lines[r1 + 1]["start"] if r1 + 1 < len(self.lines) else None
        sheet = [ln["text"] for ln in self.lines[r0:r1 + 1]]
        self.start_align(sheet=sheet, rng=(r0, r1), start=start, end=end)

    def start_align(self, sheet=None, rng=None, start=0.0, end=None, mode="align"):
        if self.align_proc:
            self.align_proc.kill()
            return
        if getattr(self, "_wh_job", None):
            return
        if not self.whisper_python():
            self.offer_whisper_install()
            return
        self._align_range = rng
        self._align_mode = mode
        sheet = sheet or core.sheet_lines(self.lyrics_text)
        if not sheet and self.analysis:
            if QMessageBox.question(self, "No lyrics yet",
                                    "There's no lyric sheet yet.\n\nDetect the lyrics from the song with Whisper? "
                                    "You can fix any misheard words afterwards.") == QMessageBox.Yes:
                self.detect_lyrics()
            return
        if not sheet:
            QMessageBox.information(self, "LyricViz", "Paste the lyric sheet in the Lyrics tab first.")
            self.tabs.setCurrentIndex(0)
            return
        tmp = Path(tempfile.mkdtemp(prefix="lyricviz_"))
        job, out = tmp / "job.json", tmp / "result.json"
        job.write_text(json.dumps({"mode": mode, "audio": self.audio_path, "lines": sheet,
                                   "model": self.model_combo.currentText(),
                                   "language": self.lang_edit.text().strip() or ("" if mode == "transcribe" else "en"),
                                   "demucs": self.demucs_chk.isChecked(), "device": self.device_combo.currentData(),
                                   "start": start, "end": end}), encoding="utf-8")
        self._align_sheet, self._align_out = sheet, out
        proc = self._whisper_process([str(whisper_env.WORKER), str(job), str(out)])
        proc.readyReadStandardOutput.connect(self._align_output)
        proc.finished.connect(self._align_finished)
        self.align_proc = proc
        self.align_bar.setVisible(True)
        self.align_lbl.setStyleSheet("")
        self.align_btn.setText("Cancel alignment")
        self.realign_btn.setEnabled(False)
        self.align_lbl.setText("Starting…")
        self._align_t0 = time.time()
        proc.start()

    def _align_output(self):
        txt = bytes(self.align_proc.readAllStandardOutput()).decode(errors="replace")
        for part in txt.replace("\r", "\n").splitlines():
            part = part.strip()
            if part.startswith("STAGE "):
                self.align_lbl.setText(part[6:])
            elif "%" in part and len(part) < 200:
                self.align_lbl.setText(part[-120:])

    def _align_finished(self, code, _status):
        self.align_bar.setVisible(False)
        self.align_btn.setText("Auto-align lyrics")
        self.realign_btn.setEnabled(True)
        self.align_proc = None
        try:
            res = json.loads(Path(self._align_out).read_text(encoding="utf-8"))
        except Exception:
            self.align_lbl.setText("Alignment stopped.")
            return
        if "error" in res:
            if "isn't installed" in res["error"]:
                self.align_lbl.setText("Whisper isn't installed yet.")
                ans = QMessageBox.question(
                    self, "Install Whisper?",
                    "Auto-align needs Whisper (stable-ts), which isn't installed in this Python yet.\n\n"
                    "Install it now? It downloads PyTorch and takes a few minutes (about 1–3 GB).\n"
                    "Demucs (vocal isolation) is included.")
                if ans == QMessageBox.Yes:
                    self.install_whisper()
                return
            set_status(self.align_lbl, "error", "Alignment failed. See the message for details.")
            QMessageBox.warning(self, "Whisper alignment", res["error"])
            return
        if getattr(self, "_align_mode", "align") == "transcribe":
            self._detected(res)
            return
        words = [tuple(w) for w in res["words"]]
        new_lines, matched, total = core.map_alignment(self._align_sheet, words)
        rng = getattr(self, "_align_range", None)
        if rng and len(new_lines) == rng[1] - rng[0] + 1:
            r0, r1 = rng
            floor = self.lines[r0 - 1]["start"] + 0.05 if r0 > 0 else 0.0
            for ln in new_lines:
                if ln["start"] < floor:
                    core.shift_line(ln, floor)
            self.lines[r0:r1 + 1] = new_lines
            what = f"Re-aligned lines {r0 + 1}–{r1 + 1}"
        else:
            self.lines = new_lines
            what = "Aligned"
        self._rough = False
        self._lines_changed()
        el = time.time() - self._align_t0
        pct = 100 * matched / max(total, 1)
        msg = (f"{what} in {el:.0f}s on {res.get('device', '?')}: {matched} of {total} lyric words "
               f"({pct:.0f}%) matched the vocals; the rest were placed between them.")
        if pct < 70:
            set_status(self.align_lbl, "warn", msg + "  Low match: try Demucs or a bigger model.")
        else:
            set_status(self.align_lbl, "ok", msg)

    # ── Whisper runs in a separate Python: this one (source), or a private/existing one (packaged app) ──
    def whisper_python(self) -> str | None:
        custom = whisper_env.chosen_python(data_dir())
        if custom:
            return custom
        return None if FROZEN else sys.executable

    def _whisper_process(self, args, start=False) -> QProcess:
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.setProgram(self.whisper_python() or sys.executable)
        if args[:2] == ["-m", "lyricviz_app.align_worker"]:
            args = [str(whisper_env.WORKER), *args[2:]]
        proc.setArguments(args)
        env = QProcessEnvironment.systemEnvironment()
        try:
            import imageio_ffmpeg
            env.insert("LYRICVIZ_FFMPEG", imageio_ffmpeg.get_ffmpeg_exe())
        except Exception:  # noqa: BLE001
            pass
        env.insert("PYTHONUNBUFFERED", "1")
        if FROZEN:   # the packaged app's own Python settings mustn't leak into the other Python
            for k in ("PYTHONHOME", "PYTHONPATH"):
                env.remove(k)
        proc.setProcessEnvironment(env)
        if start:
            proc.start()
        return proc

    def _python_proc(self, args, on_line=None, on_done=None):
        proc = self._whisper_process(args)
        buf = []
        def read():
            txt = bytes(proc.readAllStandardOutput()).decode(errors="replace")
            buf.append(txt)
            if on_line:
                for part in txt.replace("\r", "\n").splitlines():
                    if part.strip():
                        on_line(part.strip())
        proc.readyReadStandardOutput.connect(read)
        if on_done:
            proc.finished.connect(lambda code, _st: on_done(code, "".join(buf)))
        proc.start()
        return proc

    def probe_whisper(self):
        if not self.whisper_python():
            self.whisper_info = {}
            self.gpu_btn.setVisible(False)
            self.wh_install_btn.setVisible(True)
            set_status(self.device_lbl, "info", "Whisper (Auto-align and Detect lyrics) isn't installed yet. Press "
                                                "Install Whisper to download it (about 0.5 GB, or about 3 GB with "
                                                "NVIDIA GPU support), or Use existing Python if you already have it.")
            self.sb_whisper.setText("Whisper: ℹ not installed")
            return
        set_status(self.device_lbl, "info", "Checking for Whisper and GPU…")
        self._probe_proc = self._python_proc(["-m", "lyricviz_app.align_worker", "--probe"],
                                             on_done=self._probe_done)

    def _probe_done(self, code, out):
        info = {}
        for line in out.splitlines():
            if line.startswith("PROBE "):
                info = json.loads(line[6:])
        self.whisper_info = info
        nv = info.get("nvidia", {})
        self.gpu_btn.setVisible(False)
        extra = "  Demucs (vocal isolation) isn't installed." if info.get("stable_ts") and not info.get("demucs") else ""
        self.wh_install_btn.setVisible(not info.get("stable_ts"))
        if not info.get("stable_ts"):
            set_status(self.device_lbl, "info", "Whisper isn't installed in this Python yet. Press Install Whisper.")
        elif info.get("cuda"):
            set_status(self.device_lbl, "ok", f"GPU {info.get('cuda_gpu')} (CUDA). Whisper runs on the GPU." + extra)
        elif nv.get("gpu"):
            set_status(self.device_lbl, "warn", f"CPU only. {nv['gpu']} found, but this PyTorch has no CUDA, so "
                                                f"Whisper runs on the CPU (much slower). Press Enable GPU." + extra)
            self.gpu_btn.setVisible(True)
        else:
            set_status(self.device_lbl, "info", "CPU. No NVIDIA GPU found, so Whisper runs on the CPU (slower, but works)."
                       + extra)
        self.sb_whisper.setText("Whisper: " + ("✔ GPU (CUDA)" if info.get("cuda") else
                                               "⚠ CPU only" if info.get("stable_ts") and nv.get("gpu") else
                                               "CPU" if info.get("stable_ts") else "ℹ not installed"))

    def enable_gpu(self):
        nv = getattr(self, "whisper_info", {}).get("nvidia", {})
        try:
            drv = float(nv.get("driver_cuda") or 0)
        except ValueError:
            drv = 0.0
        tag = "cu130" if drv >= 13.0 else "cu126"
        url = f"https://download.pytorch.org/whl/{tag}"
        ans = QMessageBox.question(
            self, "Enable GPU for Whisper",
            f"This replaces PyTorch in LyricViz's own Python with the CUDA build ({tag}, picked from your "
            f"driver: {nv.get('gpu', 'NVIDIA GPU')}, driver {nv.get('driver', '?')}, supports CUDA "
            f"{nv.get('driver_cuda', '?')}).\n\nIt downloads about 2–3 GB and takes a few minutes. Continue?")
        if ans != QMessageBox.Yes:
            return
        self.gpu_btn.setEnabled(False)
        self.align_bar.setVisible(True)
        self.align_btn.setEnabled(False)
        self.device_lbl.setText("Installing CUDA PyTorch…")
        self._pip = self._python_proc(
            ["-m", "pip", "install", "--upgrade", "--force-reinstall", "torch", "torchaudio", "--index-url", url],
            on_line=lambda l: self.device_lbl.setText("Installing CUDA PyTorch…  " + l[-110:]),
            on_done=self._gpu_done)

    def _gpu_done(self, code, out):
        self.gpu_btn.setEnabled(True)
        self.align_bar.setVisible(False)
        self.align_btn.setEnabled(True)
        if code != 0:
            QMessageBox.warning(self, "Enable GPU", "The CUDA PyTorch install failed. The last output was:\n\n"
                                + out.strip()[-1200:])
        self.probe_whisper()

    def _detected(self, res):
        segs = res.get("segments", [])
        if not segs:
            set_status(self.align_lbl, "warn", "Whisper didn't hear any lyrics. Try Demucs (vocal isolation), a bigger "
                                               "model, or set the language.")
            return
        lines = [{"start": sg["words"][0][1], "text": " ".join(w[0] for w in sg["words"]),
                  "words": [{"w": w[0], "t0": w[1], "t1": w[2]} for w in sg["words"]]} for sg in segs]
        self.lines = core.finalize_lines(lines)
        self._updating = True
        self.lyrics_edit.setPlainText("\n".join(l["text"] for l in self.lines))
        self._updating = False
        self.lyrics_text = self.lyrics_edit.toPlainText()
        self._rough = False
        self._lines_changed()
        el = time.time() - self._align_t0
        lang = res.get("language") or "?"
        set_status(self.align_lbl, "ok", f"Detected {len(self.lines)} lines in {el:.0f}s (language: {lang}) on "
                                         f"{res.get('device', '?')}. Whisper often mishears sung words: check them in the "
                                         f"Lyrics tab, then press Auto-align to re-time your corrected text.")

    def offer_whisper_install(self):
        box = QMessageBox(self)
        box.setWindowTitle("Whisper isn't installed")
        box.setIcon(QMessageBox.Information)
        box.setText("Auto-align and Detect lyrics use Whisper, which isn't part of the download because of its size.")
        box.setInformativeText("Install it now? LyricViz downloads its own copy of Python with Whisper into its data "
                               "folder (about 0.5 GB, or about 3 GB with NVIDIA GPU support).\n\nAlready have it from "
                               "an earlier install? Choose Use existing Python and pick that python.exe.")
        b_inst = box.addButton("Install Whisper", QMessageBox.AcceptRole)
        b_pick = box.addButton("Use existing Python…", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is b_inst:
            self.install_whisper()
        elif box.clickedButton() is b_pick:
            self.pick_whisper_python()

    def pick_whisper_python(self):
        filt = "Python (python.exe pythonw.exe)" if sys.platform == "win32" else "Python (python python3 python3.*)"
        p, _ = QFileDialog.getOpenFileName(self, "Choose the Python that has Whisper", str(Path.home()), filt)
        if not p:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ok, msg = whisper_env.check_python(p)
        finally:
            QApplication.restoreOverrideCursor()
        if ok:
            whisper_env.set_custom_python(p)
            set_status(self.align_lbl, "ok", f"Whisper found: {msg}. Auto-align and Detect lyrics will use {p}")
            self.probe_whisper()
            return
        if "doesn't have Whisper" in msg and QMessageBox.question(
                self, "Use existing Python", msg + "\n\nInstall Whisper (stable-ts and Demucs) into that Python now?") \
                == QMessageBox.Yes:
            whisper_env.set_custom_python(p)
            self.install_whisper()
            return
        if "doesn't have Whisper" not in msg:
            QMessageBox.warning(self, "Use existing Python", "That file couldn't be used as Python:\n\n" + msg)

    def _managed_install(self):
        nv = {}
        try:
            from .align_worker import nvidia_info
            nv = nvidia_info()
        except Exception:  # noqa: BLE001
            pass
        tag = None
        if nv.get("gpu") and sys.platform != "darwin":
            try:
                tag = "cu130" if float(nv.get("driver_cuda") or 0) >= 13.0 else "cu126"
            except ValueError:
                tag = "cu126"
        where = whisper_env.env_dir(data_dir())
        size = f"about 3 GB, with GPU support for your {nv['gpu']}" if tag else "about 0.5 GB"
        if QMessageBox.question(self, "Install Whisper",
                                f"Download and install Whisper ({size})?\n\nIt goes into LyricViz's data folder:\n"
                                f"{where}\n\nThis takes a few minutes. Delete that folder to remove it again.") \
                != QMessageBox.Yes:
            return
        job = whisper_env.InstallJob(data_dir(), tag)
        def prog(msg):
            self.align_lbl.setStyleSheet("")
            self.align_lbl.setText(msg)
        def done(ok, msg):
            self._wh_job = None
            self.align_bar.setVisible(False)
            self.align_btn.setEnabled(True)
            self.detect_btn.setEnabled(True)
            self.wh_install_btn.setText("Install Whisper")
            if ok:
                set_status(self.align_lbl, "ok", f"Whisper installed ({msg}). Press Auto-align lyrics.")
            else:
                set_status(self.align_lbl, "error", "Whisper install stopped.")
                if msg != "Cancelled.":
                    QMessageBox.warning(self, "Install Whisper", "The install failed:\n\n" + msg[-1500:])
            self.probe_whisper()
        job.progress.connect(prog)
        job.finished_ok.connect(done)
        self._wh_job = job
        self.align_bar.setVisible(True)
        self.align_btn.setEnabled(False)
        self.detect_btn.setEnabled(False)
        self.wh_install_btn.setText("Cancel install")
        job.start()

    def install_whisper(self):
        job = getattr(self, "_wh_job", None)
        if job:
            job.stop()
            return
        if not self.whisper_python():
            self._managed_install()
            return
        proc = self._whisper_process(["-m", "pip", "install", "-U", "stable-ts", "demucs"])
        proc.readyReadStandardOutput.connect(lambda: self.align_lbl.setText(
            "Installing Whisper…  " + bytes(proc.readAllStandardOutput()).decode(errors="replace").strip()[-140:]))
        def done(code, _st):
            self.align_bar.setVisible(False)
            self.align_btn.setEnabled(True)
            self.align_lbl.setText("Whisper installed. Press Auto-align lyrics." if code == 0 else
                                   "Install failed. In a terminal, run:  pip install -U stable-ts demucs")
            self.probe_whisper()
        proc.finished.connect(done)
        self.align_bar.setVisible(True)
        self.align_btn.setEnabled(False)
        self.align_lbl.setText("Installing Whisper…")
        self._pip = proc
        proc.start()

    # ── finish: filters + credits ──
    def _tab_finish(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Filters (applied to the finished frame, lyrics and stickers included)")
        f = QGridLayout(g)
        self.fx_preset = QComboBox()
        self.fx_preset.addItem("Choose a preset…", None)
        self.fx_preset.addItem("None (clear all)", "None")
        for name in core.FX_PRESETS:
            self.fx_preset.addItem(name, name)
        self.fx_preset.activated.connect(self._apply_fx_preset)
        f.addWidget(QLabel("Preset"), 0, 0)
        f.addWidget(self.fx_preset, 0, 1)
        rows = [("fx_grain", "Film grain"), ("fx_vignette", "Vignette"), ("fx_glow", "Soft glow"),
                ("fx_aberration", "Colour split (kicks on the beat)"), ("fx_vhs", "VHS (scanlines, jitter)"),
                ("fx_flash", "Beat flash")]
        for r, (key, label) in enumerate(rows, 1):
            f.addWidget(QLabel(label), r, 0)
            f.addWidget(self._slider(key, 0.0, 1.0), r, 1)
        self.grade_combo = QComboBox()
        for k, label in core.GRADES:
            self.grade_combo.addItem(label, k)
        self.grade_combo.currentIndexChanged.connect(lambda _i: self._set("fx_grade", self.grade_combo.currentData()))
        r = len(rows) + 1
        f.addWidget(QLabel("Colour grade"), r, 0)
        f.addWidget(self.grade_combo, r, 1)
        f.addWidget(QLabel("Grade strength"), r + 1, 0)
        f.addWidget(self._slider("fx_grade_amt", 0.0, 1.0), r + 1, 1)
        v.addWidget(g)

        g2 = QGroupBox("Credits roll")
        c = QGridLayout(g2)
        c.addWidget(self._check("credits", "Roll credits over the end of the video"), 0, 0, 1, 3)
        tip = QLabel("One credit per line. 'Produced by: Name' shows a small role over a big name (left out if the "
                     "name is empty), '# Text' is a heading, and a blank line adds a gap. The roll uses the last "
                     "seconds of the export, so it stays inside your length limit.")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        c.addWidget(tip, 1, 0, 1, 3)
        self.credits_edit = QPlainTextEdit()
        self.credits_edit.setMinimumHeight(150)
        self.credits_edit.textChanged.connect(self._credits_changed)
        c.addWidget(self.credits_edit, 2, 0, 1, 3)
        self.credits_secs = QDoubleSpinBox()
        self.credits_secs.setRange(3, 60)
        self.credits_secs.setSuffix(" s")
        self.credits_secs.setDecimals(1)
        self.credits_secs.valueChanged.connect(lambda x: self._set("credits_secs", x))
        c.addWidget(QLabel("Length"), 3, 0)
        c.addWidget(self.credits_secs, 3, 1)
        c.addWidget(QLabel("Darken the scene"), 4, 0)
        c.addWidget(self._slider("credits_dim", 0.0, 1.0), 4, 1, 1, 2)
        fill = QPushButton("Fill in a template")
        fill.clicked.connect(lambda: self.credits_edit.setPlainText(
            core.default_credits(self.settings)))
        prev = QPushButton("Preview the credits")
        prev.clicked.connect(self._preview_credits)
        c.addWidget(fill, 5, 0, 1, 2)
        c.addWidget(prev, 5, 2)
        v.addWidget(g2)
        v.addStretch(1)
        return w

    def _apply_fx_preset(self, i):
        name = self.fx_preset.itemData(i)
        if not name:
            return
        vals = core.FX_PRESETS.get(name, {})
        for k in core.FX_KEYS:
            setattr(self.settings, k, vals.get(k, 0.0))
        self.settings.fx_grade = vals.get("fx_grade", "none")
        self.settings.fx_grade_amt = vals.get("fx_grade_amt", 1.0)
        self._sync_widgets_from_state()
        self.fx_preset.setCurrentIndex(0)
        self._changed()

    def _credits_changed(self):
        if self._updating:
            return
        self.settings.credits_text = self.credits_edit.toPlainText()
        if self.settings.credits_text.strip() and not self.settings.credits:
            for k, chk in self._checks:
                if k == "credits":
                    chk.setChecked(True)
        self._changed()

    def _preview_credits(self):
        if not self.analysis:
            return
        if not self.settings.credits_text.strip():
            self.credits_edit.setPlainText(core.default_credits(self.settings))
        if not self.settings.credits:
            for k, chk in self._checks:
                if k == "credits":
                    chk.setChecked(True)
        s, e = self._range()
        self.seek(max(s, e - min(self.settings.credits_secs, (e - s) * 0.6) - 1.0))
        if not self.playing:
            self.toggle_play()

    # ── stickers ──
    def _tab_stickers(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Sticker library")
        gl = QGridLayout(g)
        self.genre_combo = QComboBox()
        self.genre_combo.addItem("All genres", None)
        for gid, name, n in stickers.genre_counts():
            if n:
                self.genre_combo.addItem(f"{name}  ({n} set{'s' if n != 1 else ''})", gid)
        self.era_combo = QComboBox()
        self.era_combo.addItem("All eras", None)
        for pk in stickers.library()["packs"]:
            self.era_combo.addItem(pk["era"], pk["era"])
        self.genre_combo.currentIndexChanged.connect(self._fill_sets)
        self.era_combo.currentIndexChanged.connect(self._fill_sets)
        gl.addWidget(QLabel("Genre"), 0, 0)
        gl.addWidget(self.genre_combo, 0, 1)
        gl.addWidget(QLabel("Era"), 0, 2)
        gl.addWidget(self.era_combo, 0, 3)
        self.set_list = QListWidget()
        self.set_list.setIconSize(QSize(34, 34))
        self.set_list.setMinimumHeight(150)
        self.set_list.currentRowChanged.connect(self._fill_set_stickers)
        gl.addWidget(self.set_list, 1, 0, 1, 4)
        how = QLabel("Click a sticker to add it at the playhead, or drag it onto the preview to drop it where you "
                      "want. Then drag it on the preview to move it, scroll to resize, Shift+scroll to rotate.")
        how.setObjectName("muted")
        how.setWordWrap(True)
        gl.addWidget(how, 4, 0, 1, 4)
        self.stk_grid = StickerGrid()
        self.stk_grid.setDragEnabled(True)
        self.stk_grid.setViewMode(QListWidget.IconMode)
        self.stk_grid.setIconSize(QSize(64, 64))
        self.stk_grid.setGridSize(QSize(76, 76))
        self.stk_grid.setResizeMode(QListWidget.Adjust)
        self.stk_grid.setMovement(QListWidget.Static)
        self.stk_grid.setFixedHeight(170)
        self.stk_grid.itemClicked.connect(lambda it: self.add_sticker(it.data(Qt.UserRole)))
        self.stk_grid.setCursor(Qt.PointingHandCursor)
        gl.addWidget(self.stk_grid, 2, 0, 1, 4)
        b1 = QPushButton("Add selected sticker again")
        b1.setObjectName("primary")
        b1.setToolTip("Adds another copy of the selected sticker at the playhead")
        b1.clicked.connect(self.add_sticker)
        b2 = QPushButton("Add whole set at playhead")
        b2.setToolTip("All eight stickers of the set pop in one after another around the edges, clear of the lyrics")
        b2.clicked.connect(self.add_sticker_set)
        gl.addWidget(b1, 3, 0, 1, 2)
        gl.addWidget(b2, 3, 2, 1, 2)
        self.stk_status = QLabel("")
        self.stk_status.setWordWrap(True)
        gl.addWidget(self.stk_status, 5, 0, 1, 4)
        v.addWidget(g)

        g2 = QGroupBox("Stickers in the video")
        pl = QVBoxLayout(g2)
        self.placed = QTableWidget(0, 3)
        self.placed.setHorizontalHeaderLabels(["In", "Out", "Sticker"])
        self.placed.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.placed.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.placed.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.placed.verticalHeader().setVisible(False)
        self.placed.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.placed.setSelectionMode(QAbstractItemView.SingleSelection)
        self.placed.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.placed.setMinimumHeight(130)
        self.placed.itemSelectionChanged.connect(self._sticker_selected)
        self.placed.cellDoubleClicked.connect(lambda r, c: self.seek(self.settings.stickers[r]["start"]))
        pl.addWidget(self.placed)
        tip = QLabel("Select a sticker, then drag it on the preview to move it and use the mouse wheel to resize "
                     "(hold Shift and scroll to rotate). Double-click a row to jump to it.")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        pl.addWidget(tip)

        ed = QGridLayout()
        self.st_start = QDoubleSpinBox()
        self.st_len = QDoubleSpinBox()
        for sp, lo, hi in ((self.st_start, 0, 36000), (self.st_len, 0.3, 600)):
            sp.setRange(lo, hi)
            sp.setDecimals(2)
            sp.setSuffix(" s")
            sp.setSingleStep(0.1)
        self.st_start.valueChanged.connect(lambda v: self._edit_sticker(start=v))
        self.st_len.valueChanged.connect(lambda v: self._edit_sticker(length=v))
        st_here = QPushButton("← playhead")
        st_here.clicked.connect(lambda: self.st_start.setValue(self.t))
        self.st_size = QSlider(Qt.Horizontal)
        self.st_size.setRange(4, 70)
        self.st_size.valueChanged.connect(lambda v: self._edit_sticker(size=v / 100))
        self.st_rot = QSlider(Qt.Horizontal)
        self.st_rot.setRange(-180, 180)
        self.st_rot.valueChanged.connect(lambda v: self._edit_sticker(rot=float(v)))
        self.st_in, self.st_motion, self.st_out = QComboBox(), QComboBox(), QComboBox()
        for combo, opts, key in ((self.st_in, stickers.IN_STYLES, "in"), (self.st_motion, stickers.MOTIONS, "motion"),
                                 (self.st_out, stickers.OUT_STYLES, "out")):
            for k, label in opts:
                combo.addItem(label, k)
            combo.currentIndexChanged.connect(lambda _i, c=combo, k=key: self._edit_sticker(**{k: c.currentData()}))
        self.st_beat = QSlider(Qt.Horizontal)
        self.st_beat.setRange(0, 200)
        self.st_beat.valueChanged.connect(lambda v: self._edit_sticker(beat=v / 100))
        self.st_dir = QComboBox()
        for k, label in stickers.DIRECTIONS:
            self.st_dir.addItem(label, k)
        self.st_dir.currentIndexChanged.connect(lambda _i: self._edit_sticker(dir=self.st_dir.currentData()))
        self.st_anim_note = QLabel("")
        self.st_anim_note.setObjectName("muted")
        self.st_anim_note.setWordWrap(True)
        ed.addWidget(QLabel("Appears at"), 0, 0)
        ed.addWidget(self.st_start, 0, 1)
        ed.addWidget(st_here, 0, 2)
        ed.addWidget(QLabel("On screen for"), 1, 0)
        ed.addWidget(self.st_len, 1, 1)
        ed.addWidget(QLabel("Size"), 2, 0)
        ed.addWidget(self.st_size, 2, 1, 1, 2)
        ed.addWidget(QLabel("Rotation"), 3, 0)
        ed.addWidget(self.st_rot, 3, 1, 1, 2)
        ed.addWidget(QLabel("In"), 4, 0)
        ed.addWidget(self.st_in, 4, 1, 1, 2)
        ed.addWidget(QLabel("Motion"), 5, 0)
        ed.addWidget(self.st_motion, 5, 1, 1, 2)
        ed.addWidget(QLabel("Out"), 6, 0)
        ed.addWidget(self.st_out, 6, 1, 1, 2)
        self.st_beat_lbl = QLabel("Bounce on beat")
        ed.addWidget(self.st_beat_lbl, 7, 0)
        ed.addWidget(self.st_beat, 7, 1, 1, 2)
        self.st_dir_lbl = QLabel("Direction")
        ed.addWidget(self.st_dir_lbl, 8, 0)
        ed.addWidget(self.st_dir, 8, 1, 1, 2)
        ed.addWidget(self.st_anim_note, 9, 0, 1, 3)
        self.st_editor = QWidget()
        self.st_editor.setLayout(ed)
        pl.addWidget(self.st_editor)
        row = QHBoxLayout()
        dup = QPushButton("Duplicate")
        dup.clicked.connect(self.duplicate_sticker)
        dele = QPushButton("Delete")
        dele.clicked.connect(self.delete_sticker)
        clr = QPushButton("Delete all…")
        clr.clicked.connect(self.clear_stickers)
        row.addWidget(dup)
        row.addWidget(dele)
        row.addStretch(1)
        row.addWidget(clr)
        pl.addLayout(row)
        v.addWidget(g2)
        v.addStretch(1)
        self._fill_sets()
        self._sticker_selected()
        return w

    def _fill_sets(self, *_):
        genre, era = self.genre_combo.currentData(), self.era_combo.currentData()
        self.set_list.blockSignals(True)
        self.set_list.clear()
        for s in stickers.sets_for(genre, era):
            general = "any" in s["genres"] and genre and genre not in s["genres"]
            label = f"{s['title']}   ·  {s['era']}" + ("   ·  works with anything" if general else "")
            icon = QIcon(QPixmap.fromImage(stickers.image(s["stickers"][0]["id"]))) if s["stickers"] else QIcon()
            it = QListWidgetItem(icon, label)
            it.setData(Qt.UserRole, s["id"])
            if s.get("note"):
                it.setToolTip(s["note"])
            self.set_list.addItem(it)
        self.set_list.blockSignals(False)
        self.set_list.setCurrentRow(0)
        self._fill_set_stickers()

    def _current_set(self):
        it = self.set_list.currentItem()
        sid = it.data(Qt.UserRole) if it else None
        return next((s for s in stickers.library()["sets"] if s["id"] == sid), None)

    def _fill_set_stickers(self, *_):
        self.stk_grid.clear()
        s = self._current_set()
        if not s:
            return
        for st in s["stickers"]:
            it = QListWidgetItem(QIcon(QPixmap.fromImage(stickers.image(st["id"]))), "")
            it.setData(Qt.UserRole, st["id"])
            it.setToolTip(stickers.sticker_label(st["id"]))
            self.stk_grid.addItem(it)
        self.stk_grid.setCurrentRow(0)

    def add_sticker(self, sid=None, x=None, y=None):
        if sid is None:
            it = self.stk_grid.currentItem()
            sid = it.data(Qt.UserRole) if it else None
        if not sid or not self.analysis:
            return
        # start just before the playhead so the sticker is fully in (not mid pop-in) on the frame you're looking at
        start = max(0.0, self.t - stickers.IN_DUR - 0.05)
        length = min(6.0, max(0.8, self._dur() - start))
        dropped = x is not None
        if x is None:
            x, y = self._free_spot(self.t)
        # dropped on the preview: walk along where it was dropped; clicked: along the bottom
        st = stickers.new_sticker(sid, start, x, y if (dropped or not stickers.is_animated(sid)) else None, length=length)
        if stickers.is_animated(sid):
            st["start"] = round(max(0.0, self.t - 0.6), 2)    # already walking in at the playhead
            st["end"] = round(min(st["start"] + 8.0, self._dur()), 2)
        self.settings.stickers.append(st)
        self._stickers_changed(select=st)
        set_status(self.stk_status, "ok", f"Added {stickers.sticker_label(sid)}, on screen {fmt(st['start'])} → "
                                          f"{fmt(st['end'])}. Drag it on the preview to move it; Delete removes it.")
        self._dirty = True

    def _free_spot(self, t):
        """The scatter spot furthest from any sticker already on screen at t."""
        busy = [stickers.transform(s_, t, 0, 0, self.analysis, self._aspect(), self._fh()) for s_ in self.settings.stickers]
        busy = [(b[0], b[1]) for b in busy if b]
        spots = stickers.SCATTER[:6] + [(0.5, 0.72)]
        if not busy:
            return spots[0]
        return max(spots, key=lambda p_: min((p_[0] - bx) ** 2 + (p_[1] - by) ** 2 for bx, by in busy))

    def add_sticker_set(self):
        s = self._current_set()
        if not s or not self.analysis:
            return
        new = stickers.scatter_set(s["id"], max(0.0, self.t - stickers.IN_DUR - 0.05), length=6.0)
        self.settings.stickers.extend(new)
        self._stickers_changed(select=new[0] if new else None)
        if new and s.get("animated"):
            set_status(self.stk_status, "ok", f"Added the {s['title']} set: {len(new)} characters walking across one "
                                              f"after another from {fmt(new[0]['start'])}. Press Play to watch.")
        elif new:
            set_status(self.stk_status, "ok", f"Added the {s['title']} set ({len(new)} stickers), popping in from "
                                              f"{fmt(new[0]['start'])}. Press Play to see them arrive.")
        self._dirty = True

    def _sel_sticker(self) -> int:
        rows = self.placed.selectionModel().selectedRows() if self.placed.selectionModel() else []
        return rows[0].row() if rows else -1

    def _stickers_changed(self, select=None):
        self.settings.stickers.sort(key=lambda d: (d["start"], d["id"]))
        cur = select if select is not None else (
            self.settings.stickers[self._sel_sticker()] if 0 <= self._sel_sticker() < len(self.settings.stickers) else None)
        self.placed.blockSignals(True)
        self.placed.setRowCount(len(self.settings.stickers))
        for i, st in enumerate(self.settings.stickers):
            for c, txt in enumerate((fmt(st["start"]), fmt(st["end"]), stickers.sticker_label(st["id"]))):
                item = QTableWidgetItem(txt)
                if c == 2:
                    item.setIcon(QIcon(QPixmap.fromImage(stickers.image(st["id"]))))
                self.placed.setItem(i, c, item)
        self.placed.blockSignals(False)
        self._update_marks()
        if cur is not None and cur in self.settings.stickers:
            self.placed.selectRow(self.settings.stickers.index(cur))
        self._sticker_selected()
        self._changed()

    def _update_marks(self):
        d = max(self._dur(), 1e-3)
        self.scrub.marks = [(st["start"] / d, min(st["end"], d) / d) for st in self.settings.stickers]
        self.scrub.update()

    def _sticker_selected(self):
        i = self._sel_sticker()
        on = 0 <= i < len(self.settings.stickers)
        self.st_editor.setEnabled(on)
        self.sticker_sel = i if on else -1
        if not on:
            return
        st = self.settings.stickers[i]
        self._loading_sticker = True
        self.st_start.setValue(st["start"])
        self.st_len.setValue(st["end"] - st["start"])
        self.st_size.setValue(int(st.get("size", 0.2) * 100))
        self.st_rot.setValue(int(st.get("rot", 0)))
        for combo, key in ((self.st_in, "in"), (self.st_motion, "motion"), (self.st_out, "out")):
            combo.setCurrentIndex(max(combo.findData(st.get(key)), 0))
        self.st_beat.setValue(int(st.get("beat", 1.0) * 100))
        self.st_dir.setCurrentIndex(max(self.st_dir.findData(st.get("dir", "right")), 0))
        self._loading_sticker = False
        self._sticker_motion_ui(st)
        self._dirty = True

    def _sticker_motion_ui(self, st):
        """Direction and an explanation only where they apply: crossing motions and animated characters."""
        m = st.get("motion")
        crossing = m in stickers.CROSSING
        self.st_dir_lbl.setVisible(crossing or m in ("dance", "act"))
        self.st_dir.setVisible(crossing or m in ("dance", "act"))
        self.st_dir.setToolTip({"dance": "Dance in place: which way it faces first",
                                "act": "Act it out: which way it faces"}.get(m, ""))
        self.st_beat_lbl.setText("Hop and bop height" if m in ("hop", "dance", "act") else
                                 "Steps lock to the beat" if m in ("walk", "run") else "Bounce on beat")
        notes = {"walk": "Walks across the screen once while it's on screen: a longer time on screen walks slower. "
                         "Its steps lock to the song's beat (slider at 0 turns that off).",
                 "run": "Runs across the screen once while it's on screen: a longer time on screen runs slower. "
                        "Characters without running frames run with their walk.",
                 "hop": "Hops across the screen once, one hop per beat, landing on the beat. The song's biggest beats "
                        "get the biggest hops.",
                 "dance": "Stays where you put it, turns to face the other way every beat and bops; on the song's "
                          "biggest beats, characters with a jump pose jump.",
                 "act": "Stays where you put it and plays its animation on the beat, facing the way Direction says. "
                        "One-off moves (like falling over) play once from the sticker's start and then hold."}
        txt = notes.get(m, "")
        if not txt and stickers.is_animated(st["id"]):
            txt = "ℹ An animated character: pick Walk across, Run across, Hop across to the beat or Dance in place " \
                  "to bring it to life."
        hit = stickers.library()["by_id"].get(st["id"])
        if hit and hit[1].get("note"):                       # e.g. Uncle Skullface's terms of use
            txt = (txt + "\n\n" if txt else "") + "ℹ " + hit[1]["note"]
        self.st_anim_note.setText(txt)
        self.st_anim_note.setVisible(bool(txt))

    def _edit_sticker(self, **kw):
        if getattr(self, "_loading_sticker", False):
            return
        i = self._sel_sticker()
        if not (0 <= i < len(self.settings.stickers)):
            return
        st = self.settings.stickers[i]
        if "length" in kw:
            st["end"] = round(st["start"] + kw.pop("length"), 2)
        if "start" in kw:
            d = kw.pop("start") - st["start"]
            st["start"], st["end"] = round(st["start"] + d, 2), round(st["end"] + d, 2)
            st.update(kw)
            self._stickers_changed(select=st)
            return
        st.update(kw)
        if "motion" in kw:
            self._sticker_motion_ui(st)
        r = self.settings.stickers.index(st)
        self.placed.item(r, 1).setText(fmt(st["end"]))
        self._update_marks()
        self._changed()

    def duplicate_sticker(self):
        i = self._sel_sticker()
        if i < 0:
            return
        st = dict(self.settings.stickers[i])
        st["x"] = min(st["x"] + 0.05, 0.95)
        st["y"] = min(st["y"] + 0.05, 0.95)
        self.settings.stickers.append(st)
        self._stickers_changed(select=st)

    def delete_sticker(self):
        i = self._sel_sticker()
        if i >= 0:
            del self.settings.stickers[i]
            self._stickers_changed()

    def clear_stickers(self):
        if not self.settings.stickers:
            return
        if QMessageBox.question(self, "LyricViz", f"Remove all {len(self.settings.stickers)} stickers from this "
                                                  f"video?") == QMessageBox.Yes:
            self.settings.stickers.clear()
            self._stickers_changed()

    # ── performers (Stage and Speaker Stacks looks) ──
    def _tab_performers(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.perf_off = QLabel("ℹ Performers appear in the Stage and Speaker Stacks looks. Pick one of those on the "
                               "Look tab to use this tab.")
        self.perf_off.setWordWrap(True)
        v.addWidget(self.perf_off)

        g = QGroupBox("Add performers")
        gl = QGridLayout(g)
        gl.addWidget(QLabel("Band"), 0, 0)
        self.perf_band = QComboBox()
        for name, members in perf_lib.library()["groups"]:
            self.perf_band.addItem(f"{name}  ({len(members)})", name)
        self.perf_band.currentIndexChanged.connect(self._perf_fill_grid)
        gl.addWidget(self.perf_band, 0, 1)
        b_band = QPushButton("Add whole band")
        b_band.setObjectName("primary")
        b_band.setToolTip("Puts every member of this band on stage: drummers, DJs and keyboards at the back, "
                          "everyone else spread across the front")
        b_band.clicked.connect(self.add_band)
        gl.addWidget(b_band, 0, 2)
        self.perf_grid = QListWidget()
        self.perf_grid.setViewMode(QListWidget.IconMode)
        self.perf_grid.setIconSize(QSize(60, 104))
        self.perf_grid.setGridSize(QSize(78, 136))
        self.perf_grid.setResizeMode(QListWidget.Adjust)
        self.perf_grid.setMovement(QListWidget.Static)
        self.perf_grid.setWordWrap(True)
        self.perf_grid.setFixedHeight(150)
        self.perf_grid.setCursor(Qt.PointingHandCursor)
        self.perf_grid.itemClicked.connect(lambda it: self.add_performer(it.data(Qt.UserRole)))
        gl.addWidget(self.perf_grid, 1, 0, 1, 3)
        how = QLabel("Click a performer to put them on stage. Then drag them on the preview: left and right, and up "
                     "or down to move them to the back or front of the stage. Scroll on the preview to resize.")
        how.setObjectName("muted")
        how.setWordWrap(True)
        gl.addWidget(how, 2, 0, 1, 3)
        v.addWidget(g)

        g2 = QGroupBox("On stage")
        pl = QVBoxLayout(g2)
        self.perf_table = QTableWidget(0, 2)
        self.perf_table.setHorizontalHeaderLabels(["Performer", "Move"])
        self.perf_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.perf_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.perf_table.verticalHeader().setVisible(False)
        self.perf_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.perf_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.perf_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.perf_table.setMinimumHeight(120)
        self.perf_table.itemSelectionChanged.connect(self._perf_selected)
        pl.addWidget(self.perf_table)
        ed = QGridLayout()
        self.pf_move = QComboBox()
        self.pf_move.currentIndexChanged.connect(lambda _i: self._perf_edit(move=self.pf_move.currentData()))
        self.pf_energy = QSlider(Qt.Horizontal); self.pf_energy.setRange(0, 200)
        self.pf_size = QSlider(Qt.Horizontal); self.pf_size.setRange(50, 170)
        self.pf_x = QSlider(Qt.Horizontal); self.pf_x.setRange(-5, 105)
        self.pf_depth = QSlider(Qt.Horizontal); self.pf_depth.setRange(0, 100)
        self.pf_offset = QSlider(Qt.Horizontal); self.pf_offset.setRange(-25, 25)
        self.pf_vals = {}
        rows = [("Move", self.pf_move, None), ("Energy", self.pf_energy, ("energy", 100.0, "{:.0f}%", 100)),
                ("Size", self.pf_size, ("size", 100.0, "{:.0f}%", 100)),
                ("Left ↔ right", self.pf_x, ("x", 100.0, "{:.0f}%", 100)),
                ("Back ↔ front", self.pf_depth, ("depth", 100.0, "{:.0f}%", 100)),
                ("Early ↔ late", self.pf_offset, ("offset", 100.0, "{:+.2f} beat", 1))]
        for r, (label, wdg, spec) in enumerate(rows):
            ed.addWidget(QLabel(label), r, 0)
            ed.addWidget(wdg, r, 1)
            if spec:
                key, div, fmt_, mul = spec
                val = QLabel("")
                val.setMinimumWidth(70)
                self.pf_vals[key] = (val, fmt_, mul)
                ed.addWidget(val, r, 2)
                wdg.valueChanged.connect(lambda n, k=key, d=div: self._perf_edit(**{k: n / d}))
        self.pf_flip = QCheckBox("Mirror (face the other way)")
        self.pf_flip.toggled.connect(lambda b: self._perf_edit(flip=b))
        ed.addWidget(self.pf_flip, len(rows), 0, 1, 2)
        pl.addLayout(ed)
        bl = QHBoxLayout()
        b_rm = QPushButton("Remove")
        b_rm.clicked.connect(self.remove_performer)
        b_all = QPushButton("Remove all")
        b_all.clicked.connect(self.clear_performers)
        b_same = QPushButton("Same move for everyone")
        b_same.setToolTip("Gives everyone on stage the selected performer's move (drummers and DJs keep moves "
                          "that suit them)")
        b_same.clicked.connect(self.perf_same_move)
        for b in (b_rm, b_all, b_same):
            bl.addWidget(b)
        pl.addLayout(bl)
        v.addWidget(g2)

        g3 = QGroupBox("Timing and look")
        tl = QGridLayout(g3)
        self.pf_music = QRadioButton("Move to the song's beat")
        self.pf_fixed = QRadioButton("Fixed tempo (ignore the music)")
        self.pf_music.setChecked(True)
        self.pf_music.toggled.connect(lambda b: b and self._set("perf_timing", "music"))
        self.pf_fixed.toggled.connect(lambda b: b and self._set("perf_timing", "bpm"))
        mark_when_checked(self.pf_music)
        mark_when_checked(self.pf_fixed)
        self.pf_bpm = QSpinBox()
        self.pf_bpm.setRange(40, 220)
        self.pf_bpm.setValue(120)
        self.pf_bpm.setSuffix(" BPM")
        self.pf_bpm.valueChanged.connect(lambda n: self._set("perf_bpm", float(n)))
        tl.addWidget(self.pf_music, 0, 0, 1, 2)
        tl.addWidget(self.pf_fixed, 1, 0)
        tl.addWidget(self.pf_bpm, 1, 1)
        note = QLabel("To the song's beat, moves also get calmer in quiet parts. A fixed tempo keeps the same "
                      "steady pace all the way through.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        tl.addWidget(note, 2, 0, 1, 2)
        tl.addWidget(QLabel("Drawn as"), 3, 0)
        self.pf_style = QComboBox()
        for k, lbl in perf_lib.STYLES:
            self.pf_style.addItem(lbl, k)
        self.pf_style.currentIndexChanged.connect(lambda _i: self._set("perf_style", self.pf_style.currentData()))
        tl.addWidget(self.pf_style, 3, 1)
        v.addWidget(g3)
        v.addStretch(1)
        self._perf_fill_grid()
        self._perf_selected()
        return w

    def _perf_tab_state(self):
        on = self.settings.scene in perf_lib.SCENES
        i = self.tabs.indexOf(self._perf_tab)
        self.tabs.setTabText(i, "Performers" if on else "Performers (Stage looks)")
        self.tabs.setTabToolTip(i, "" if on else "Performers appear in the Stage and Speaker Stacks looks")
        self.perf_off.setVisible(not on)
        for gb in self._perf_tab.widget().findChildren(QGroupBox):
            gb.setEnabled(on)

    @staticmethod
    def _perf_icon(pid):
        img = QImage(str(perf_lib.DIR / f"{pid}.png"))
        return QIcon(QPixmap.fromImage(img.scaled(60, 104, Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def _perf_fill_grid(self, *_):
        self.perf_grid.clear()
        members = dict(perf_lib.library()["groups"]).get(self.perf_band.currentData(), [])
        for m in members:
            it = QListWidgetItem(self._perf_icon(m["id"]), m["name"])
            it.setData(Qt.UserRole, m["id"])
            it.setToolTip(m["name"] + ("  (stays behind their gear)" if m["kind"] == "kit" else ""))
            self.perf_grid.addItem(it)

    def _sel_perf(self) -> int:
        rows = self.perf_table.selectionModel().selectedRows() if self.perf_table.selectionModel() else []
        i = rows[0].row() if rows else -1
        return i if 0 <= i < len(self.settings.performers) else -1

    def _perf_refresh(self, select=None):
        perf = self.settings.performers
        lib = perf_lib.library()["by_id"]
        labels = dict((k, lbl) for k, lbl, _w in perf_lib.MOVES)
        keep = self._sel_perf() if select is None else select
        self.perf_table.blockSignals(True)
        self.perf_table.setRowCount(len(perf))
        for r, pf in enumerate(perf):
            meta = lib.get(pf["id"], {"name": pf["id"]})
            it = QTableWidgetItem(self._perf_icon(pf["id"]) if pf["id"] in lib else QIcon(), meta["name"])
            self.perf_table.setItem(r, 0, it)
            self.perf_table.setItem(r, 1, QTableWidgetItem(labels.get(pf.get("move"), pf.get("move", ""))))
        self.perf_table.setIconSize(QSize(18, 32))
        self.perf_table.blockSignals(False)
        if 0 <= keep < len(perf):
            self.perf_table.selectRow(keep)
        else:
            self.perf_table.clearSelection()
        self._perf_selected()
        st = self.settings
        self._updating = True
        (self.pf_fixed if st.perf_timing == "bpm" else self.pf_music).setChecked(True)
        self.pf_bpm.setValue(int(st.perf_bpm))
        k = self.pf_style.findData(st.perf_style)
        self.pf_style.setCurrentIndex(max(k, 0))
        self._updating = False

    def _perf_selected(self):
        i = self._sel_perf()
        pf = self.settings.performers[i] if i >= 0 else None
        for wdg in (self.pf_move, self.pf_energy, self.pf_size, self.pf_x, self.pf_depth, self.pf_offset, self.pf_flip):
            wdg.setEnabled(pf is not None)
        if pf:
            self._perf_editor_from(pf)
        self._dirty = True

    def _perf_editor_from(self, pf):
        kind = perf_lib.library()["by_id"].get(pf["id"], {}).get("kind", "stand")
        self._perf_loading = True
        self.pf_move.clear()
        for k, lbl in perf_lib.moves_for(kind):
            self.pf_move.addItem(lbl, k)
        self.pf_move.setCurrentIndex(max(self.pf_move.findData(pf.get("move")), 0))
        for key, wdg, mul in (("energy", self.pf_energy, 100), ("size", self.pf_size, 100), ("x", self.pf_x, 100),
                              ("depth", self.pf_depth, 100), ("offset", self.pf_offset, 100)):
            wdg.setValue(int(round(float(pf.get(key, 0)) * mul)))
            val, fmt_, m2 = self.pf_vals[key]
            val.setText(fmt_.format(float(pf.get(key, 0)) * m2))
        self.pf_flip.setChecked(bool(pf.get("flip")))
        self._perf_loading = False

    def _perf_edit(self, **kw):
        if getattr(self, "_perf_loading", False):
            return
        i = self._sel_perf()
        if i < 0:
            return
        pf = self.settings.performers[i]
        for k, val in kw.items():
            if val is None:
                continue
            pf[k] = round(val, 3) if isinstance(val, float) else val
            if k in self.pf_vals:
                lab, fmt_, m2 = self.pf_vals[k]
                lab.setText(fmt_.format(float(pf[k]) * m2))
        if "move" in kw:
            labels = dict((k, lbl) for k, lbl, _w in perf_lib.MOVES)
            item = self.perf_table.item(i, 1)
            if item:
                item.setText(labels.get(pf["move"], pf["move"]))
        self._changed()

    def _perf_spot(self) -> float:
        xs = [p["x"] for p in self.settings.performers]
        for x in (0.5, 0.3, 0.7, 0.18, 0.82, 0.4, 0.6):
            if all(abs(x - o) > 0.09 for o in xs):
                return x
        return 0.5

    def add_performer(self, pid):
        if self.settings.scene not in perf_lib.SCENES or not pid:
            return
        meta = perf_lib.library()["by_id"].get(pid, {"kind": "stand"})
        pf = perf_lib.new_performer(pid, self._perf_spot(), 0.25 if meta["kind"] == "kit" else 0.65)
        self.settings.performers.append(pf)
        self._perf_refresh(select=len(self.settings.performers) - 1)
        self._changed()

    def add_band(self):
        if self.settings.scene not in perf_lib.SCENES:
            return
        group = self.perf_band.currentData()
        if self.settings.performers and QMessageBox.question(
                self, "Add whole band", f"Replace the {len(self.settings.performers)} performer(s) on stage with "
                                        f"the {group} band?") != QMessageBox.Yes:
            return
        self.settings.performers[:] = perf_lib.lineup(group)
        self._perf_refresh(select=0)
        self._changed()

    def remove_performer(self):
        i = self._sel_perf()
        if i >= 0:
            del self.settings.performers[i]
            self._perf_refresh(select=min(i, len(self.settings.performers) - 1))
            self._changed()

    def clear_performers(self):
        if self.settings.performers and QMessageBox.question(
                self, "LyricViz", f"Take all {len(self.settings.performers)} performers off the stage?") == QMessageBox.Yes:
            self.settings.performers.clear()
            self._perf_refresh()
            self._changed()

    def perf_same_move(self):
        i = self._sel_perf()
        if i < 0:
            return
        mv = self.settings.performers[i]["move"]
        lib = perf_lib.library()["by_id"]
        for pf in self.settings.performers:
            kind = lib.get(pf["id"], {}).get("kind", "stand")
            ok = [k for k, _l in perf_lib.moves_for(kind)]
            pf["move"] = mv if mv in ok else perf_lib.DEFAULT_MOVE.get(kind, "bounce")
        self._perf_refresh(select=i)
        self._changed()

    def _outline_performer(self, img):
        """Dashed box round the selected performer (preview only, never exported)."""
        if not hasattr(self, "_perf_tab") or self.tabs.currentWidget() is not self._perf_tab:
            return
        i = self._sel_perf()
        if i < 0 or self.settings.scene not in perf_lib.SCENES:
            return
        pf = self.settings.performers[i]
        meta = perf_lib.library()["by_id"].get(pf["id"])
        if not meta:
            return
        S = min(img.width(), img.height())
        feet_y = perf_lib.frame_y(perf_lib.stage_place(self.settings.scene, pf["depth"])[0], self._fh())
        h = perf_lib.figure_height(pf["id"], S, pf["depth"], pf.get("size", 1.0), self.settings.scene)
        wpx = h * meta["w"] / meta["h"]
        S_w = img.width()
        S = img.height()
        p = QPainter(img)
        pen = QPen(QColor(255, 255, 255, 230), max(2.0, S / 360))
        pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawRect(QRectF(pf["x"] * S_w - wpx / 2 - 4, feet_y * S - h - 4, wpx + 8, h + 8))
        p.end()

    # preview interaction
    def _preview_press(self, x, y):
        if self.tabs.currentWidget() is self._perf_tab and self.settings.scene in perf_lib.SCENES:
            i = perf_lib.hit_test(1, x, y, self.settings, self._aspect(), self._fh())
            if i >= 0:
                self.perf_table.selectRow(i)
                pf = self.settings.performers[i]
                feet_y = perf_lib.frame_y(perf_lib.stage_place(self.settings.scene, pf["depth"])[0], self._fh())
                self._drag = ("perf", i, x - pf["x"], y - feet_y)
            else:
                self._drag = None
            return
        sts = self.settings.stickers
        hits = []
        for i, st in enumerate(sts):
            tr = stickers.transform(st, self.t, 0.0, 0.0, self.analysis, self._aspect(), self._fh())
            if tr and abs(tr[0] - x) < st.get("size", 0.2) * 0.5 / self._aspect() and \
                    abs(tr[1] - y) < st.get("size", 0.2) * 0.5 / self._fh():
                hits.append(i)
        if hits:
            i = hits[-1]  # topmost
            self.placed.selectRow(i)
            self.tabs.setCurrentWidget(self._stickers_tab)
            st = sts[i]
            self._drag = (i, x - st["x"], y - st["y"])
        else:
            self._drag = None

    def _preview_move(self, x, y):
        d = getattr(self, "_drag", None)
        if d and d[0] == "perf":
            if d[1] < len(self.settings.performers):
                pf = self.settings.performers[d[1]]
                pf["x"] = round(min(max(x - d[2], -0.05), 1.05), 3)
                pf["depth"] = round(perf_lib.depth_from_y(self.settings.scene, y - d[3], self._fh()), 3)
                self._perf_editor_from(pf)
                self._dirty = True
            return
        if not d or d[0] >= len(self.settings.stickers):
            return
        st = self.settings.stickers[d[0]]
        st["x"] = min(max(x - d[1], -0.1), 1.1)
        st["y"] = min(max(y - d[2], -0.1), 1.1)
        self._dirty = True

    def _preview_release(self):
        if getattr(self, "_drag", None):
            self._drag = None
            self._changed()

    def _preview_wheel(self, steps, shift):
        if self.tabs.currentWidget() is self._perf_tab:
            if self._sel_perf() >= 0:
                self.pf_size.setValue(self.pf_size.value() + steps * 5)
            return
        i = self._sel_sticker()
        if i < 0:
            return
        if shift:
            self.st_rot.setValue(int(self.st_rot.value() + steps * 5))
        else:
            self.st_size.setValue(int(self.st_size.value() + steps))

    # ── look ──
    def flip_mode(self):
        if self.settings.scene != "synthwave":
            return
        (self.mode_tr if self.settings.mode == "waterfall" else self.mode_wf).setChecked(True)

    def add_switch(self):
        self.settings.switch_at = sorted(set(self.settings.switch_at + [round(self.t, 2)]))
        self._refresh_switches()
        self._changed()

    def remove_switch(self):
        r = self.switch_list.currentRow()
        if r >= 0:
            del self.settings.switch_at[r]
            self._refresh_switches()
            self._changed()

    def _refresh_switches(self):
        self.switch_list.clear()
        for ts in self.settings.switch_at:
            self.switch_list.addItem(fmt(ts))

    def _sync_widgets_from_state(self):
        st = self.settings
        if st.scene not in SCENES:
            st.scene = "synthwave"
        self._updating = True
        self.title_edit.setText(st.title)
        self.artist_edit.setText(st.artist)
        for key, edit in self.detail_edits.items():
            edit.setText(getattr(st, key))
        (self.mode_tr if st.mode == "terrain" else self.mode_wf).setChecked(True)
        self.scene_btns[st.scene].setChecked(True)
        self._show_scene_page(st.scene)
        cur = self.size_combo.currentData()
        if not cur or list(cur[0]) != list(st.export_size) or cur[1] != st.frame:   # reopen at the saved size
            exact = [k for k in range(self.size_combo.count()) if self.size_combo.itemData(k)
                     and list(self.size_combo.itemData(k)[0]) == list(st.export_size)]
            for k in exact + list(range(self.size_combo.count())):
                d = self.size_combo.itemData(k)
                if d and d[1] == st.frame:
                    self.size_combo.blockSignals(True)
                    self.size_combo.setCurrentIndex(k)
                    self.size_combo.blockSignals(False)
                    break
        self._frame_notes()
        if hasattr(self, "cover_thumb"):
            self._cover_ui()
        if hasattr(self, "_perf_tab"):
            self._perf_tab_state()
            self._perf_refresh()
        for key, sl, scale in self._sliders:
            sl.setValue(int(getattr(st, key) * scale))
        self.card_chk.setChecked(st.title_card)
        self.bar_chk.setChecked(st.progress_bar)
        for key, chk in self._checks:
            chk.setChecked(bool(getattr(st, key)))
        self.grade_combo.setCurrentIndex(max(self.grade_combo.findData(st.fx_grade), 0))
        self.credits_edit.setPlainText(st.credits_text)
        self.credits_secs.setValue(st.credits_secs)
        for combo, key in ((self.crowd_style, "crowd_style"), (self.crowd_rows, "crowd_rows"),
                           (self.crowd_col, "crowd_color"), (self.scribble_style, "scribble_style"),
                           (self.scribble_layers, "scribble_layers"), (self.cover_motion, "cover_motion"),
                           (self.cover_outline, "cover_outline"),
                           *((cb, k) for k, cb in self.spec_combos.items())):
            combo.setCurrentIndex(max(combo.findData(getattr(st, key)), 0))
        self.spec_bars.setValue(int(st.spectrum_bars))
        self.season_combo.blockSignals(True)
        self.season_combo.setCurrentIndex(max(0, self.season_combo.findData(st.season)))
        self.season_combo.blockSignals(False)
        self.season_hint.setText(self.SEASON_HINTS.get(st.season, ""))
        self._spec_custom_ui()
        self.bganim_chk.setChecked(st.bg_anim)
        self.pulse_chk.setChecked(st.text_pulse)
        self.under_chk.setChecked(st.underline_word)
        self.offset_spin.setValue(st.lyric_offset)
        self._updating = False
        self._fill_palettes()
        self._fill_fonts()
        self._refresh_switches()
        self._refresh_table()
        self._update_stale()
        self._stickers_changed()

    # ── transport ──
    def _dur(self):
        return self.analysis.duration if self.analysis else 0.0

    def toggle_play(self):
        if not self.analysis:
            return
        if self.playing:
            self.stop()
        else:
            if self.t >= self._dur() - 0.05:
                self.t = 0.0
            self.playing = True
            self._t0 = self.t
            self.clock.restart()
            if self.player:
                self.player.setPosition(int(self.t * 1000))
                self.player.play()
            self.play_btn.setText("❚❚  Pause")

    def stop(self):
        if self.playing and self.player:
            self.player.pause()
        self.playing = False
        self.play_btn.setText("▶  Play")
        self._dirty = True

    def seek(self, t):
        if not self.analysis:
            return
        self.t = min(max(t, 0.0), self._dur())
        self._t0 = self.t
        self.clock.restart()
        if self.player:
            self.player.setPosition(int(self.t * 1000))
        self._dirty = True

    def _tick(self):
        if not self.analysis:
            return
        if self.playing:
            self.t = self._t0 + self.clock.elapsed() / 1000.0
            if self.player and self.player.playbackState() == self.player.PlaybackState.PlayingState:
                pos = self.player.position() / 1000.0
                if abs(pos - self.t) > 0.12:  # resync to the audio clock if we drift
                    self._t0, self.t = pos, pos
                    self.clock.restart()
            if self.t >= self._dur():
                self.t = self._dur()
                self.stop()
            self._dirty = True
            self._follow_line()
        if not self._dirty:
            return
        self._dirty = False
        if self.renderer is None:
            try:
                self.renderer = FrameRenderer(PREVIEW_SIZE)
                gl = self.renderer.gl.ctx.info.get("GL_RENDERER", "?")
                soft = any(k in gl.lower() for k in ("llvmpipe", "software", "swiftshader", "microsoft basic"))
                self.sb_render.setText(f"Render: ⚠ Warning: {gl} is software rendering (slow)" if soft
                                       else f"Render: ✔ {gl}")
                if soft:
                    self.sb_render.setStyleSheet(f"color: {STATUS['warn'][2]}; font-weight: 600;")
            except Exception as e:
                self.view.setText(f"OpenGL 3.3 is required for the preview:\n{e}")
                self.analysis = None
                return
        cs, ce = self._range()
        want = core.frame_dims({"square": PREVIEW_SIZE, "wide": 576}.get(self.settings.frame, 405), self.settings.frame)
        if self.renderer.dims != want:
            self.renderer.resize(want)
        img, _ = self.renderer.render(self.analysis, self.t, self.settings, self.lines, cs, max(ce - cs, 0.1))
        self._outline_selected(img)
        self._outline_performer(img)
        self.view.set_image(img)
        self.time_lbl.setText(f"{fmt(self.t)} / {fmt(self._dur())}")
        if not self.scrub.isSliderDown():
            self.scrub.blockSignals(True)
            self.scrub.setValue(int(self.t / max(self._dur(), 1e-3) * 1000))
            self.scrub.blockSignals(False)

    def _frame_notes(self):
        """Mark sizes that don't suit the current look (⚠ / ℹ in the list) and explain under the list."""
        if not hasattr(self, "frame_note"):
            return
        for k in range(self.size_combo.count()):
            d = self.size_combo.itemData(k)
            if not d:
                continue
            base = next(lbl for lbl, wh, fr in SIZES if tuple(wh) == tuple(d[0]))
            note = core.frame_note(self.settings.scene, d[1])
            mark = {"warn": "⚠ ", "info": "ℹ "}.get(note[0], "") if note else ""
            self.size_combo.setItemText(k, mark + base)
            self.size_combo.setItemData(k, note[1] if note else "", Qt.ToolTipRole)
        data = self.size_combo.currentData()
        note = core.frame_note(self.settings.scene, data[1]) if data else None
        if note:
            set_status(self.frame_note, note[0], note[1])
        self.frame_note.setVisible(bool(note))

    def _size_changed(self, _i=None):
        data = self.size_combo.currentData()
        self._frame_notes()
        if not data:
            return
        self.settings.export_size = list(data[0])
        if self.settings.frame != data[1]:
            self.settings.frame = data[1]
            self._changed()

    def _aspect(self) -> float:
        """Frame width / its shorter side."""
        return max(core.frame_aspect(self.settings), 1.0)

    def _fh(self) -> float:
        """Frame height / its shorter side."""
        return max(1.0 / core.frame_aspect(self.settings), 1.0)

    def _outline_selected(self, img):
        """Dashed box + corner squares round the selected sticker (preview only, never exported)."""
        i = getattr(self, "sticker_sel", -1)
        if not (0 <= i < len(self.settings.stickers)) or self.tabs.currentWidget() is not self._stickers_tab:
            return
        st = self.settings.stickers[i]
        tr = stickers.transform(st, self.t, 0.0, 0.0, self.analysis, self._aspect(), self._fh())
        if not tr:
            return
        S = min(img.width(), img.height())
        half = st.get("size", 0.2) * S * 0.5
        cx, cy = tr[0] * img.width(), tr[1] * img.height()
        p = QPainter(img)
        for col, wid in ((QColor(0, 0, 0), 4), (QColor(255, 255, 255), 2)):
            pen = QPen(col, wid, Qt.DashLine if wid == 2 else Qt.SolidLine)
            p.setPen(pen)
            p.drawRect(int(cx - half), int(cy - half), int(half * 2), int(half * 2))
        for dx in (-half, half):
            for dy in (-half, half):
                p.fillRect(int(cx + dx - 5), int(cy + dy - 5), 10, 10, QColor(255, 255, 255))
                p.setPen(QPen(QColor(0, 0, 0), 1))
                p.drawRect(int(cx + dx - 5), int(cy + dy - 5), 10, 10)
        p.end()

    def _follow_line(self):
        if self.tap_mode or not self.lines or self.table.state() == QAbstractItemView.EditingState:
            return
        tl = self.t - self.settings.lyric_offset
        cur = -1
        for i, ln in enumerate(self.lines):
            if ln["start"] <= tl:
                cur = i
        if cur >= 0 and cur != getattr(self, "_last_follow", -2):
            self._last_follow = cur
            self.table.selectRow(cur)

    # ── export ──
    def _max_len(self):
        secs = self.len_combo.currentData()
        if secs == -1:
            return self.custom_spin.value()
        return secs  # None = unlimited

    def _range(self):
        dur = self._dur()
        if not self.analysis:
            return 0.0, 0.0
        cap = self._max_len()
        start = min(self.start_spin.value(), max(0.0, dur - 0.5))
        end = dur if cap is None else min(dur, start + cap)
        return start, end

    def _range_changed(self, *_):
        custom = self.len_combo.currentData() == -1
        self.custom_spin.setVisible(custom)
        self.custom_lbl.setVisible(custom)
        if not self.analysis:
            self.range_lbl.setText("")
            return
        s, e = self._range()
        dur, cap = self._dur(), self._max_len()
        msg = f"Exports {fmt(s)} → {fmt(e)}  ({fmt(e - s)})"
        if cap is not None and s + cap < dur - 0.05:
            set_status(self.range_lbl, "warn", msg + f".  Trimmed: the song is {fmt(dur)}, so the video "
                                                     f"stops early and fades out.")
        elif cap is not None and e - s < cap - 0.05:
            set_status(self.range_lbl, "ok", msg + ".  The whole rest of the song fits within the limit.")
        else:
            set_status(self.range_lbl, "info", msg)
        self._dirty = True

    def probe_codecs(self):
        class _Probe(QThread):
            done = Signal(object)
            def run(self_):
                try:
                    self_.done.emit(probe_encoders())
                except Exception as e:
                    self_.done.emit({"error": str(e)})
        self._codec_probe = _Probe()
        self._codec_probe.done.connect(self._codecs_probed)
        self._codec_probe.start()

    def _codecs_probed(self, res):
        self.encoders = res
        model = self.codec_combo.model()
        for i in range(self.codec_combo.count()):
            cid = self.codec_combo.itemData(i)
            info = res.get(cid, {"ok": False, "reason": "probe failed"})
            label = CODECS[cid][0]
            item = model.item(i)
            if info.get("ok"):
                self.codec_combo.setItemText(i, f"✔ {label}")
                item.setEnabled(True)
                item.setToolTip("")
            else:
                self.codec_combo.setItemText(i, f"✖ {label}  (not available)")
                item.setEnabled(False)
                hint = info.get("reason", "")
                if "nvenc" in cid and hint == "not in this ffmpeg build":
                    hint += ". Install a full ffmpeg (e.g. Windows: winget install Gyan.FFmpeg) and restart"
                item.setToolTip(hint)
        nv = [c for c in ("h264_nvenc", "hevc_nvenc") if res.get(c, {}).get("ok")]
        self.sb_encoder.setText("Encoder: ✔ NVENC available" if nv else "Encoder: CPU (x264/x265), ✖ no NVENC")
        want = getattr(self, "_want_codec", "x264")
        i = self.codec_combo.findData(want)
        if i < 0 or not model.item(i).isEnabled():
            i = self.codec_combo.findData("x264")
        self.codec_combo.setCurrentIndex(i)
        self._codec_changed()

    def _codec_changed(self, *_):
        cid = self.codec_combo.currentData()
        notes = {
            "x264": "Safest for uploads: every site and player takes H.264. Uses the CPU.",
            "h264_nvenc": "H.264 encoded on the NVIDIA GPU: frees the CPU; files are a bit bigger than x264 at the same look.",
            "hevc_nvenc": "H.265 on the NVIDIA GPU: smaller files, but some sites and older players don't accept HEVC. "
                          "Use H.264 if an upload is rejected.",
            "x265": "H.265 on the CPU: smallest files but slow, and not every site accepts HEVC.",
        }
        reason = getattr(self, "encoders", {}).get(cid, {})
        self.codec_note.setText(notes.get(cid, ""))
        self._want_codec = cid
        self.save_timer.start() if hasattr(self, "save_timer") else None

    def pick_output(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save video", self.out_edit.text(), "MP4 video (*.mp4)")
        if p:
            self.out_edit.setText(p if p.lower().endswith(".mp4") else p + ".mp4")

    def start_export(self):
        if not self.analysis:
            return
        out = self.out_edit.text().strip()
        if not out:
            self.pick_output()
            out = self.out_edit.text().strip()
            if not out:
                return
        s, e = self._range()
        if e - s < 0.5:
            QMessageBox.information(self, "LyricViz", "The export range is too short.")
            return
        if not self.lines and self.lyrics_text.strip():
            QMessageBox.information(self, "LyricViz", "The lyrics aren't timed yet. Use the Sync tab first.")
            return
        self.stop()
        (size, frame) = self.size_combo.currentData()
        self.settings.frame = frame
        fps = int(self.fps_combo.currentText().split()[0])
        cid = self.codec_combo.currentData()
        enc = getattr(self, "encoders", {}).get(cid, {})
        if not enc.get("ok"):
            cid, enc = "x264", getattr(self, "encoders", {}).get("x264", {})
        self.export_job = ExportJob(self.audio_path, self.samples, self.settings, self.lines, out, size, fps,
                                    s, e, self.q_combo.currentText(), self._dur(), codec=cid,
                                    ffmpeg=enc.get("ffmpeg"))
        self.exp_lbl.setStyleSheet("")
        self.export_job.progress.connect(lambda k, m: (self.exp_bar.setValue(int(k * 1000)), self.exp_lbl.setText(m)))
        self.export_job.done.connect(self._export_done)
        self.export_job.failed.connect(self._export_failed)
        self.export_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self.exp_bar.setVisible(True)
        self.exp_bar.setValue(0)
        self.reveal_btn.setVisible(False)
        self._last_out = out
        self.export_job.start()

    def _export_finished_ui(self):
        self.export_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.exp_bar.setVisible(False)

    def _export_done(self, path):
        self._export_finished_ui()
        set_status(self.exp_lbl, "ok", f"Saved {path}")
        self.reveal_btn.setVisible(True)

    def _export_failed(self, msg):
        self._export_finished_ui()
        set_status(self.exp_lbl, "info" if msg == "Export cancelled." else "error", msg)
        if msg != "Export cancelled.":
            QMessageBox.warning(self, "Export failed", msg)

    def _reveal(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._last_out).parent)))

    # ── persistence ──
    def _project_file(self) -> Path | None:
        if not self.audio_path:
            return None
        key = hashlib.sha1(os.path.abspath(self.audio_path).encode()).hexdigest()[:16]
        return data_dir() / "projects" / f"{key}.json"

    def _save_project(self):
        pf = self._project_file()
        if not pf:
            return
        data = {"audio": self.audio_path, "settings": dataclasses.asdict(self.settings),
                "lyrics_text": self.lyrics_text, "lines": self.lines, "rough": getattr(self, "_rough", False),
                "export": {"codec": self.codec_combo.currentData(),
                           "length": self.len_combo.currentIndex(), "custom": self.custom_spin.value(),
                           "start": self.start_spin.value()}}
        try:
            pf.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def _load_project(self) -> bool:
        pf = self._project_file()
        if not pf or not pf.exists():
            return False
        try:
            d = json.loads(pf.read_text(encoding="utf-8"))
            known = {f.name for f in dataclasses.fields(Settings)}
            self.settings = Settings(**{k: v for k, v in d.get("settings", {}).items() if k in known})
            self.lines = core.finalize_lines(d.get("lines", []))
            self._rough = d.get("rough", False)
            self._updating = True
            self.lyrics_edit.setPlainText(d.get("lyrics_text", ""))
            self._updating = False
            self.lyrics_text = d.get("lyrics_text", "")
            self._sync_widgets_from_state()
            ex = d.get("export", {})
            self._want_codec = ex.get("codec", "x264")
            ci = self.codec_combo.findData(self._want_codec)
            if ci >= 0 and self.codec_combo.model().item(ci).isEnabled():
                self.codec_combo.setCurrentIndex(ci)
            self.len_combo.setCurrentIndex(int(ex.get("length", 0)))
            self.custom_spin.setValue(float(ex.get("custom", 90)))
            self.start_spin.setValue(float(ex.get("start", 0)))
            return True
        except Exception:
            return False

    def _save_last(self):
        try:
            (data_dir() / "last.json").write_text(json.dumps({"audio": self.audio_path}), encoding="utf-8")
        except OSError:
            pass

    def _restore_last(self):
        if getattr(self, "_user_loaded", False):
            return
        if len(sys.argv) > 1 and Path(sys.argv[-1]).suffix.lower() in AUDIO_EXT and Path(sys.argv[-1]).exists():
            self.load_audio(sys.argv[-1])
            return
        try:
            p = json.loads((data_dir() / "last.json").read_text(encoding="utf-8")).get("audio", "")
        except Exception:
            return
        if p and Path(p).exists():
            self.load_audio(p)

    def closeEvent(self, e):
        self._save_project()
        if self.export_job and self.export_job.isRunning():
            self.export_job.cancel()
            self.export_job.wait(5000)
        if self.align_proc:
            self.align_proc.kill()
        for j in getattr(self, "_jobs", []):
            j.wait(10000)
        probe = getattr(self, "_codec_probe", None)
        if probe is not None and probe.isRunning():
            probe.wait(60000)
        job = getattr(self, "_wh_job", None)
        if job:
            job.stop()
            job.wait(15000)
        for name in ("_probe_proc", "_pip"):
            proc = getattr(self, name, None)
            if proc is not None and proc.state() != QProcess.NotRunning:
                proc.kill()
                proc.waitForFinished(3000)
        if self.renderer:
            self.renderer.release()
        super().closeEvent(e)


def _install_crash_log():
    """Write uncaught errors to a log file (packaged apps have no console) and tell the user where it is."""
    import datetime
    import faulthandler
    import traceback
    if sys.stdout is None or sys.stderr is None:      # pythonw / windowed builds: print() would otherwise crash
        out = open(logs_dir() / "output.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or out
        sys.stderr = sys.stderr or out
    try:
        faulthandler.enable(open(logs_dir() / "faults.log", "a", encoding="utf-8"))
    except Exception:
        pass

    def hook(etype, value, tb):
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = logs_dir() / f"crash-{stamp}.log"
        from . import version_string
        try:
            path.write_text(f"LyricViz {version_string(long=True)} on {sys.platform}\n\n"
                            + "".join(traceback.format_exception(etype, value, tb)), encoding="utf-8")
        except Exception:
            pass
        sys.__excepthook__(etype, value, tb) if sys.__stderr__ else None
        app = QApplication.instance()
        if app is not None:
            QMessageBox.warning(None, "LyricViz hit a problem",
                                f"Something went wrong: {value}\n\nDetails were saved to:\n{path}\n\n"
                                "LyricViz will try to carry on. If it keeps happening, please send that file.")
    sys.excepthook = hook


def selftest(out_path: str | None = None) -> int:
    """Render every scene and export a short clip with the bundled demo: used to check packaged builds."""
    import tempfile
    from .exporter import ExportJob, probe_encoders
    from .renderer import FrameRenderer
    demo = Path(__file__).resolve().parent / "demo"
    y = core.decode_mono(demo / "demo_song.mp3")
    a = core.analyze(y, 30)
    lines, _ = core.parse_lrc((demo / "demo_song.lrc").read_text(encoding="utf-8"))
    from . import version_string
    print("LyricViz", version_string(long=True), flush=True)
    r = FrameRenderer(360)
    print("renderer:", r.gl.ctx.info.get("GL_RENDERER"), flush=True)
    for scene in SCENES:
        st = Settings(scene=scene, palette=SCENES[scene][1][0], crowd=True, title="Static Signal",
                      stickers=[stickers.new_sticker(stickers.library()["sets"][0]["stickers"][0]["id"], 18.0)])
        if scene in perf_lib.SCENES:
            st.performers = perf_lib.lineup("Rock")
            missing = [pf["id"] for pf in st.performers if not (perf_lib.DIR / f"{pf['id']}.png").exists()]
            if missing or len(perf_lib.library()["performers"]) < 40:
                raise RuntimeError(f"performer art missing: {missing or len(perf_lib.library()['performers'])}")
        img, _ = r.render(a, 19.0, st, lines)
        print(f"scene {scene}: {img.width()}x{img.height()}"
              + (f", {len(st.performers)} performers" if st.performers else ""), flush=True)
    from . import scribbles as scribble_lib, speakers3d
    if len(scribble_lib.tiles()) < 8 or not speakers3d.MODEL.exists():
        raise RuntimeError(f"missing art: {len(scribble_lib.tiles())} scribble tiles, 3D model {speakers3d.MODEL.exists()}")
    st = Settings(scene="stacks3d", title="Self-test", scribbles=True,
                  stickers=[stickers.new_sticker("anim-skullface-falling", 18.0)])
    img, _ = r.render(a, 19.0, st, lines)
    print("3D stacks, scribbles and Uncle Skullface: ok", flush=True)
    from . import tags as tags_lib
    cv = Path(tempfile.mkdtemp(prefix="lyricviz_cover_")) / "cover.png"
    if not tags_lib.extract_cover(demo / "demo_song.mp3", cv):
        raise RuntimeError("couldn't read the demo song's cover art")
    for lay in ("corners", "wings", "sides", "frame"):
        st = Settings(scene="synthwave", title="Self-test", cover=True, cover_file=str(cv), spectrum=True,
                      spectrum_layout=lay, spectrum_style="blocks" if lay == "frame" else "bars")
        img, _ = r.render(a, 19.0, st, lines)
    print("cover art and spectrum bars: ok", flush=True)
    for season, pals in core.SEASON_PALETTES.items():
        img, _ = r.render(a, 19.0, Settings(scene="seasonal", season=season, palette=pals[0], title="Self-test"), lines)
    print("seasons: ok", flush=True)
    W, H = core.frame_dims(360, "wide")          # widescreen frame
    r.resize((W, H))
    st = Settings(scene="stage", frame="wide", title="Self-test", performers=perf_lib.lineup("Rock"))
    img, _ = r.render(a, 19.0, st, lines)
    if (img.width(), img.height()) != (W, H):
        raise RuntimeError(f"widescreen frame is {img.width()}x{img.height()}")
    print(f"widescreen: {W}x{H}", flush=True)
    W, H = core.frame_dims(270, "tall")          # vertical frame
    r.resize((W, H))
    st = Settings(scene="storm", frame="tall", title="Self-test", crowd=True)
    img, _ = r.render(a, 19.0, st, lines)
    if (img.width(), img.height()) != (W, H):
        raise RuntimeError(f"vertical frame is {img.width()}x{img.height()}")
    print(f"vertical: {W}x{H}", flush=True)
    r.release()
    py = whisper_env.chosen_python(data_dir())
    if py:
        import subprocess
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        r2 = subprocess.run([py, str(whisper_env.WORKER), "--probe"], capture_output=True, text=True, timeout=120,
                            env=env, **whisper_env.no_window())
        print("whisper:", py, (r2.stdout.strip() or r2.stderr.strip())[-300:], flush=True)
    else:
        print("whisper: not installed", flush=True)
    enc = probe_encoders()
    print("encoders:", {k: v.get("ok") for k, v in enc.items()}, flush=True)
    out = out_path or str(Path(tempfile.mkdtemp(prefix="lyricviz_selftest_")) / "selftest.mp4")
    st = Settings(scene="road", palette="Outrun", crowd=True, fx_grain=0.3, credits=True,
                  credits_text="# Self-test\nBuilt by: LyricViz", credits_secs=1.0)
    res = {}
    job = ExportJob(str(demo / "demo_song.mp3"), y, st, lines, out, 360, 30, 18.0, 20.0, "Standard", a.duration,
                    codec="x264", ffmpeg=enc["x264"].get("ffmpeg"))
    job.done.connect(lambda p: res.setdefault("ok", p))
    job.failed.connect(lambda m: res.setdefault("err", m))
    job.run()
    if "ok" in res and Path(out).stat().st_size > 10000:
        print("SELFTEST OK", out, flush=True)
        return 0
    print("SELFTEST FAILED", res.get("err"), flush=True)
    return 1


def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "--align-worker":  # used by frozen builds
        from .align_worker import run
        sys.exit(run(sys.argv[2], sys.argv[3]))
    if len(sys.argv) >= 2 and sys.argv[1] == "--align-worker-module":  # frozen: "-m module args" equivalent
        from . import align_worker
        if "--probe" in sys.argv:
            print("PROBE " + json.dumps(align_worker.probe()), flush=True)
            sys.exit(0)
    QApplication.setApplicationName("LyricViz")
    QApplication.setOrganizationName("LyricViz")
    if sys.platform == "win32":
        try:  # so Windows shows LyricViz's icon in the taskbar instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LyricViz.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        sys.exit(selftest(sys.argv[i + 1] if i + 1 < len(sys.argv) else None))
    _install_crash_log()
    icon = QIcon()
    icons_dir = Path(__file__).resolve().parent / "icons"
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        icon.addFile(str(icons_dir / f"icon_{size}.png"), QSize(size, size))
    app.setWindowIcon(icon)
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
