# -*- mode: python ; coding: utf-8 -*-
# Build:  pyinstaller lyricviz.spec   ->  dist/LyricViz/ (Windows, Linux) or dist/LyricViz.app (macOS)
import sys
from PyInstaller.utils.hooks import collect_data_files

datas = [
    ("lyricviz_app/stickers", "lyricviz_app/stickers"),
    ("lyricviz_app/crowd", "lyricviz_app/crowd"),
    ("lyricviz_app/scenes", "lyricviz_app/scenes"),
    ("lyricviz_app/align_worker.py", "lyricviz_app"),   # run by the separate Whisper Python
    ("lyricviz_app/fonts", "lyricviz_app/fonts"),
    ("lyricviz_app/icons", "lyricviz_app/icons"),
    ("lyricviz_app/demo", "lyricviz_app/demo"),
    ("LICENSE", "."),
    ("THIRD_PARTY_NOTICES.md", "."),
    ("licenses", "licenses"),
]
datas += collect_data_files("imageio_ffmpeg", includes=["binaries/*"])   # the bundled ffmpeg program

a = Analysis(
    ["run_lyricviz.py"],
    pathex=["."],
    datas=datas,
    hiddenimports=["glcontext", "glcontext.x11", "glcontext.egl", "glcontext.wgl", "glcontext.darwin",
                   "PySide6.QtMultimedia"],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "PIL", "IPython", "mutagen",
              "torch", "torchaudio", "stable_whisper", "whisper", "demucs",            # Whisper isn't bundled
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
              "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtQuick3D", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtPdf", "PySide6.QtLocation",
              "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtSerialPort", "PySide6.QtSensors",
              "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSql", "PySide6.QtTest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
icon = ("lyricviz_app/icons/lyricviz.ico" if sys.platform == "win32" else
        "lyricviz_app/icons/lyricviz.icns" if sys.platform == "darwin" else None)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LyricViz", console=False, icon=icon,
          upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="LyricViz", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(coll, name="LyricViz.app", icon=icon, bundle_identifier="io.itch.lyricviz",
                 info_plist={"CFBundleShortVersionString": "1.0.0", "CFBundleVersion": "1.0.0",
                             "NSHighResolutionCapable": True,
                             "NSMicrophoneUsageDescription": "LyricViz does not record audio."})
