# Changelog

Versions are `MAJOR.MINOR.PATCH`; every GitHub build also gets a build number (shown as "1.2.0 (build 57)").
Running from source shows "(dev)" instead.

## 1.2.0

- **Speaker Stacks** scene: two mirrored PA stacks with every cone pumping to its own frequency band, horns
  flashing with the highs, stage light beams and sound rings. Palettes: Club Night, Sound System, Ink Poster.
- **Whisper in the packaged app:** Install Whisper (on the Sync tab) downloads a private Python with Whisper,
  PyTorch (GPU build for NVIDIA cards) and Demucs; Use existing Python points it at one you already have.
- Whisper finds LyricViz's own FFmpeg, so it no longer needs FFmpeg installed separately.
- Sneaker stickers redrawn without brand details.
- Build numbers: shown in the window title, About box, crash logs, Windows file properties and the Mac app info.
- macOS builds moved to GitHub's macOS 15 machines (macOS 14 was retired).
