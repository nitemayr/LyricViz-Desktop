# Third-party notices

LyricViz itself (its code, the logo, sticker art, crowd silhouettes and the demo song) is released under the
MIT licence in `LICENSE`. It ships with, or downloads, the components below, which keep their own licences.

## Bundled with every download

| Component | Licence | Notes |
|---|---|---|
| Qt 6 / PySide6 / Shiboken6 | LGPL-3.0 | Used as separate, replaceable libraries (the `PySide6` folder of the download). Text: `licenses/LGPL-3.0.txt` (with `licenses/GPL-3.0.txt`, which it builds on). Source: https://download.qt.io/official_releases/QtForPython/ |
| FFmpeg (the `ffmpeg` program inside `imageio_ffmpeg/binaries`) | GPL-3.0 (built with `--enable-gpl --enable-version3`, includes x264) | Run as a separate program; LyricViz does not link to it. Text: `licenses/GPL-3.0.txt`. Source: https://ffmpeg.org/download.html; the exact version is printed by `ffmpeg -version`. |
| imageio-ffmpeg | BSD-2-Clause | https://github.com/imageio/imageio-ffmpeg |
| ModernGL, glcontext | MIT | https://github.com/moderngl/moderngl |
| NumPy | BSD-3-Clause (plus 0BSD, MIT, Zlib, CC0 parts) | https://numpy.org |
| Python | PSF License | Packaged builds include the Python runtime. https://docs.python.org/3/license.html |

## Uncle Skullface artwork (`lyricviz_app/stickers/anim/skullface`)

Not covered by LyricViz's MIT licence. © 2026 NiteMayr (Uncle Kevin), a branding character.

- **In videos made with LyricViz:** free to include, publish, share and sell, no attribution required.
- **Any other use:** [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Credit "Uncle Skullface by
  NiteMayr (Uncle Kevin)", link the licence, say if you changed it, and share under the same licence.
- The names "Uncle Skullface", "Uncle Kevin" and "NiteMayr" are branding and aren't licensed for use as a brand
  or to suggest endorsement.

Full terms: `lyricviz_app/stickers/anim/skullface/LICENSE.txt`.

## Fonts (`lyricviz_app/fonts`)

Every font folder contains its own licence file. Poppins and most of the others are under the SIL Open Font
License 1.1; a few use the Apache License 2.0. Fonts can be bundled and redistributed under both; under the OFL
they must not be sold on their own.

## Optional: Whisper (installed only if you choose to)

Auto-align and Detect lyrics use components that are **not** bundled; LyricViz downloads them only when you ask:
stable-ts (MIT), OpenAI Whisper code and model weights (MIT), PyTorch (BSD-3-Clause), Demucs (MIT).
