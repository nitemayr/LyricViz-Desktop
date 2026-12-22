# Changelog

Versions are `MAJOR.MINOR.PATCH`; every GitHub build also gets a build number (shown as "1.2.0 (build 57)").
Running from source shows "(dev)" instead.

## 1.2.0

- **Speaker Stacks** scene: two mirrored PA stacks with every cone pumping to its own frequency band, horns
  flashing with the highs, stage light beams and sound rings. Palettes: Club Night, Sound System, Ink Poster.
- **Stage** look: a stage floor with a lighting truss, lamps flashing on the beat and the speaker stacks pushed
  back to the corners.
- **Performers** tab (Stage and Speaker Stacks looks): 46 performers in 10 bands (pop, rock, rap, DJ and
  electronic, acoustic, singers, jazz, metal, punk, robots). Add one at a time or a whole band, drag them around
  the stage on the preview, and give each a move: bounce, sway, step side to side, pace the stage, rock out, jump
  on big hits, play along or stand still. Moves follow the song's beats (calmer in quiet parts) or a fixed tempo.
  Drawn as is, in neon palette colours, or as dark silhouettes.
- **Etherwave Storm** look: the Synthwave ground under storm clouds, lightning on the song's biggest beats
  (lighting up the clouds and the ground), and rain that gets heavier when the music is louder. Palettes:
  Etherwave Storm, Thunderhead, Violet Rain.
- **Animated stickers:** Monsters, Zombies and Nerds (12 characters with walk, run and jump frames). Walk across,
  run across, hop across one hop per beat, or dance in place (turning every beat, jumping on the big ones).
  Steps lock to the song's beat; add a whole set for a parade.
- **Whisper in the packaged app:** Install Whisper (on the Sync tab) downloads a private Python with Whisper,
  PyTorch (GPU build for NVIDIA cards) and Demucs; Use existing Python points it at one you already have.
- Whisper finds LyricViz's own FFmpeg, so it no longer needs FFmpeg installed separately.
- Sneaker stickers redrawn without brand details.
- Crowd moves like people: each person reacts a little after the beat (about 30–170 ms), with their own
  body weight, style (bouncers, nodders, jumpers) and sway; neighbours move together, so timing ripples across
  the crowd instead of every head hitting the same frame as the background.
- Build numbers: shown in the window title, About box, crash logs, Windows file properties and the Mac app info.
- macOS builds moved to GitHub's macOS 15 machines (macOS 14 was retired).
