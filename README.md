# LyricViz

A desktop app that turns an MP3 and a lyric sheet into a square (1080×1080) lyric video. The video has an audio-reactive 3D plane, a retro sun and karaoke-style lyrics, and is ready to post. Everything runs locally.

## Start it

- **Windows:** double-click `LyricViz.bat`
- **macOS:** double-click `LyricViz.command`. The first time, right-click it and choose Open.
- **Linux:** `./LyricViz.command`

On Windows, **Create desktop shortcut.bat** (run it once, after the first launch) puts a LyricViz shortcut with the app's icon on your desktop. The window and taskbar also show the icon.

The first launch creates a private Python environment in `.venv` and installs what the app needs (Qt, OpenGL, numpy and a bundled ffmpeg). You need Python 3.10 or newer from python.org; nothing else.

## Using it

1. **Drop an MP3** on the window, together with a lyrics `.txt` or a timed `.lrc` if you have one.
2. **Lyrics tab:**
   - **Song details** come from the file's tags when you load it: title, artist, a featured artist (split out of "feat." in the title or artist), album, year, genre, writers and label. Open **More song details** to see or edit them.
   - **Where they're used:** the title card shows "Artist feat. X" and an album and year line, the credits template fills itself in, and the genre preselects the matching sticker sets.
   - **Read from file tags** fills them in again.
   - **Lyrics:** if the file has lyrics embedded, a new song starts with them in the lyric sheet. If not, paste them, drop a .txt or .lrc file, or press **Detect lyrics (Whisper)**: Whisper listens to the song and writes down the words with their timing. Treat that as a draft, because sung words are often misheard. Fix them, then use Auto-align for the best timing. Auto-align on an empty sheet offers to detect the lyrics too.
3. **Sync tab:**
   - **Auto-align lyrics** runs Whisper. It uses your exact text and finds when each word is sung. The first time, the app offers to install Whisper for you (a few minutes, 1–3 GB including PyTorch). The packaged app (no Python needed) downloads its own private Python for this into its data folder, choosing the GPU build of PyTorch when it finds an NVIDIA card; **Use existing Python…** points it at a Python that already has Whisper instead.
   - **Isolate vocals first (Demucs)** is slower but much more reliable on dense mixes.
   - Model `medium` is a good default; `small` is faster, and `large-v3` is the most accurate.
   - **Device:** Auto, GPU (CUDA) or CPU. The line next to it says where Whisper will actually run: green for an NVIDIA GPU, red when you have an NVIDIA card but PyTorch can't use it. In that case, **Enable GPU** installs the CUDA build of PyTorch (about 2–3 GB), choosing CUDA 13.0 or 12.6 to match what your driver supports.
   - Fix lines afterwards. Double-click a start time to jump there, select a line and press **S** to set it to the playhead, or use **±0.1 s**.
   - **Re-align from selected:** when Whisper drifts (after a drop, a crowd break or an MC section), fix the first wrong line by hand, select it and press this. Whisper then re-runs on just that line and everything after it; lines before it are left alone. Select several lines to re-align only that stretch. The status shows how many words matched; under about 70% it suggests Demucs or a bigger model.
   - **Tap sync** is the no-Whisper route: play the song and press **T** at each line.
   - **Save .lrc** keeps the timings for other tools.
4. **Look tab:** pick a **Scene**:
   - **Synthwave:** the neon plane under a striped sun, in **Waterfall** or **Terrain** mode. **Mode switches** cross-fade between the two at set times, e.g. on the chorus.
   - **Starfield:** fly through stars that streak faster with the song's energy. Each star belongs to a frequency band and flares when that band hits, and the nebula breathes with the bass. Sliders: *Stars react to music*, *Warp speed*.
   - **Graveyard:** a moonlit ride down a path through rolling hills, headstones, crosses and obelisks, with low mist and will-o'-wisps. **Ground reacts to music** sets how much the bass rolls through the hills (0 = still ground). *Drift speed* sets how fast you move; headstones and wisps can each be turned off.

   - **Mushrooms:** a glowing forest at night under an aurora. Caps squash and glow on the beat, each on its own frequency band; specks on the floor light up with the highs; spores rise and the ground rolls with the bass. Palettes: Bioluminescent, Fairy Ring, Toadstool.
   - **Flowers:** a meadow where every flower opens and closes with its own frequency band and sways in the breeze, with pollen in the air. Palettes: Spring Meadow and Golden Hour (day) and Moonflowers (night).
   - **Endless Road:** an outrun-style neon road under the retro sun. Lane dashes stream past, street lamps fly by and flash on the beat, and the neon-grid mountains on both sides rise with the spectrum. Palettes: Outrun, Etherwave, Nightdrive.
   - **Speaker Stacks:** two mirrored PA stacks flanking the stage. Every cone pumps with its own frequency band (subs with the bass, mids with the mid range), the horns light up with the highs, the stacks hop on the beat, stage light beams sweep behind and sound rings roll out from the subs. Palettes: Club Night, Sound System, Ink Poster (black ink on paper, like the original drawing).
   - **Stage:** a stage floor and lighting truss with the stacks pushed back. With either of these two looks, the **Performers** tab puts a band on stage: pick performers or a whole band, drag them on the preview (left/right, and up/down for back/front), scroll to resize, and choose a move for each. Moves follow the song's beats or a fixed BPM.

   Each scene's box has its own sliders: how much it reacts (0 = still) and how fast you move, plus switches for its props (headstones, mushrooms, flowers, street lamps) and particles (wisps, spores, pollen).

   **What moves with the music** applies to every scene and gives each layer its own control:
   - **Background reacts:** how much the sun or moon, nebula and sky glow respond to the music (0 = not at all).
   - **Background animates:** clouds drift, stars twinkle and sun stripes scroll. Turn it off, with Background reacts at 0, for a completely fixed backdrop.
   - **Camera beat kick:** the zoom punch and bump on beats. **Camera drift:** the slow wander.
   - **Lyrics pulse on the beat.**

   The scene's own slider (plane height, star reaction, ground reaction) controls the main element. In Starfield and Graveyard, setting it to 0 also turns the travel into a steady pace at the song's average speed.

   **Crowd** (any scene): silhouettes along the bottom that bop to the music. Pick a Rave or Concert crowd and 1–3 rows; back rows are smaller and hazier for depth. Set the height and how much they bop, and choose black with white outlines or a palette shade with neon outlines. Each slice of the crowd hops by its own amount on the beat, so it bops rather than moving as one block.

   Each scene suggests its own palettes (listed first), but any palette works with any scene. Camera motion, glow, text size and font are shared by all scenes. The **Font** list shows each font in its own lettering, and you can also choose any .ttf/.otf file.

5. **Stickers tab:** 320 stickers in 40 themed sets from the 80s, 90s, 2000s and genre-classics packs (Grunge, Rave / Techno, Pop Punk, Emo, Country, Reggae and so on).
   - Pick a **Genre** (36 of them, from Rock to Drum & Bass; each shows how many sets suit it) and optionally an **Era**. The matching sets are listed first, then a few that suit any song (Music Video, TRL Countdown, MP3 Era).
   - **Click a sticker** to add it at the playhead, in a free spot, fully visible on the frame you're on. You can also **drag it onto the preview** to drop it exactly where you want. **Add whole set at playhead** pops all eight in one after another around the edges, clear of the lyrics. New stickers stay on screen for 6 seconds (change it with *On screen for*).
   - White bars under the seek slider show when stickers are on screen, so they're easy to find in a long video.
   - Select a sticker in the list or click it on the preview. **Drag** it to move it, use the **mouse wheel** to resize, and hold **Shift** while scrolling to rotate. The selected sticker shows a dashed box with corner handles on the preview only; the box is never exported.
   - Each sticker has **Appears at**, **On screen for**, size and rotation, plus:
     - **In:** pop, fade, drop and bounce, slide from left, slide from right, slide up, spin in, or cut.
     - **Motion:** still, float, wobble, slow spin, drift across, or shake.
     - **Out:** pop, fade, slide out left, slide out right, slide down, spin out, or cut.
     - **Bounce on beat:** how much it pulses with the music.
   - **Duplicate**, **Delete** (or the Delete key) and **Delete all** are below the list. Stickers are saved with the project.

6. **Finish tab:**
   - **Filters**, applied to the finished frame with lyrics, stickers and crowd included: film grain, vignette, soft glow (highlights only), colour split (kicks on the beat), VHS (scanlines, tracking jitter, colour bleed) and beat flash. There's also a **colour grade** (warm, cool, black and white, sepia, faded film, punchy) with a strength slider.
   - **Presets** set several filters at once: Film, VHS, Dreamy, Club, Noir, or None to clear them. Tweak any slider afterwards.
   - **Credits roll:** tick it and type the credits.
     - Write each credit as `Role: Name` for a small role over a big name. Roles with no name are left out, so the template can be filled in gradually.
     - `# Text` makes a heading, and a blank line adds a gap.
     - The roll uses the last seconds of the export, so it stays inside your length limit. The lyrics fade out, the scene darkens (adjustable), and the roll ends with its last line centred.
     - **Preview the credits** jumps there and plays.

   The preview always follows your export range, so the title card, progress bar and credits look exactly as they'll export.

7. **Export tab:**
   - Pick a size (1080 is the feed standard), 30 or 60 fps and a quality.
   - **Encoder:**
     - **H.264 · CPU (x264)** is the safe default for uploads.
     - **H.264 · NVIDIA GPU (NVENC)** frees up the CPU.
     - **H.265 / HEVC · NVIDIA GPU (NVENC)** and **H.265 · CPU (x265)** make smaller files, but some sites and older players don't accept HEVC.
     - At startup the app test-encodes with each one, using the bundled ffmpeg or one on your PATH, and greys out any that won't work on your machine. Hover over a greyed-out one to see why. If NVENC shows "not in this ffmpeg build", install a full ffmpeg (Windows: `winget install Gyan.FFmpeg`) and restart.
   - **Max length:** Unlimited, 1 min (Imgur), 2, 3 (Bluesky), 4 or 5 min, or Custom. **Start at** sets where a capped video begins: use **← playhead**, or **First lyric** to start just before the singing.
   - The panel shows exactly what will be exported and warns when the song gets trimmed. Trimmed videos fade out at the end.
   - Press **Export video**. The output is H.264 + AAC MP4 with faststart.

**Colour-blind friendly:** status messages always start with a symbol and a word, so colour is only a secondary cue:
- **✔ OK** means working as expected.
- **⚠ Warning** means it works, but slower or with a catch.
- **✖** means not available.
- **ℹ** means information.

Ticked checkboxes show a tick, the selected option shows a dot, and active toggle buttons show **✓** with a bright outline. In the video, **Underline the word being sung** (Look tab) marks the karaoke timing with a growing bar as well as the colour change.

The status bar along the bottom shows what's doing the work: the GPU drawing the video (it turns red if that's a slow software renderer), where Whisper runs, and whether NVENC is available.

Keys: **Space** play/pause · **←/→** seek 5 s · **M** switch plane mode · **T** tap-sync · **S** set selected line to playhead.

Your work is saved automatically per song: timings, lyrics and look. Reopening the same MP3 brings it all back.

## Building the downloadable app

LyricViz can be packaged so users don't need Python (Whisper is installed on demand from the Sync tab; see `ITCH_IO.md`):

```
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm lyricviz.spec          # -> dist/LyricViz (Windows/Linux) or dist/LyricViz.app (macOS)
dist/LyricViz/LyricViz --selftest              # renders every scene and exports a test clip
```

Build each platform on that platform. `.github/workflows/build.yml` does all three on GitHub and can push to
itch.io. `ITCH_IO.md` has the publishing checklist and page text.

## Licence

LyricViz is MIT licensed (`LICENSE`). Bundled components keep their own licences: see `THIRD_PARTY_NOTICES.md`
and the `licenses` folder, also available in the app under ℹ (About).

## Notes

- **GPU:** the preview and export use OpenGL 3.3, so any GPU from the last decade works. On a typical GPU, export runs faster than real time.
- **NVIDIA laptops:** if the status bar shows Intel or AMD integrated graphics under Render, set LyricViz's Python (`.venv\Scripts\pythonw.exe`) to "High performance" in Windows Settings → System → Display → Graphics.
- **Fonts:** every font costs about the same to render. Each word is drawn once (outline, shadow, fill) and reused every frame, so ornate scripts are as quick as blocky fonts. Delicate fonts with small lower-case letters are scaled up automatically (up to 1.7×) to stay readable; the Text size slider works on top of that.
- **Font licences:** the bundled fonts are under the SIL Open Font License or Apache 2.0; each font's license sits in its folder under `lyricviz_app/fonts/`. To add more, drop a font's folder in there and it appears in the list on the next launch.

## Layout

```
lyricviz_app/
  app.py           window, tabs, preview, sync editor, export panel
  worlds.py        Mushrooms, Flowers and Endless Road scenes (ground, props, particles)
  speakers.py      Speaker Stacks and Stage scenes (drawing in scenes/, cone map, pump shader, stage floor)
  performers.py    performers for those scenes: library (performers/), beat clock, moves, drawing
  storm.py         Etherwave Storm sky, lightning timing and rain
  speakers3d.py    3D Speaker Stacks: GLB reader, cone animation, placement (scenes/speaker_stacks.glb)
  scribbles.py     scribble layers (scribbles/)
  crowd.py         bopping crowd silhouettes;  crowd/  the cut strips
  icons/           app icon (logo.png, PNG sizes, lyricviz.ico for Windows, lyricviz.icns for macOS)
  stickers.py      sticker library (sets, genres, eras), animation and drawing
  stickers/        the cut stickers (PNG) + index.json with set names, genres and eras
  core.py          audio analysis (spectrum, envelopes, beats) + lyric timing model, LRC
  renderer.py      OpenGL scene (plane, sky, bloom) + lyric overlay; preview and export share it
  exporter.py      renders every frame offscreen and pipes it to ffmpeg
  align_worker.py  Whisper (stable-ts) alignment in a separate process (standard library only until Whisper loads)
  whisper_env.py   packaged app: installs a private Python with Whisper, or uses one the user picks
```

The plane and sky shaders are the GLSL strings at the top of `renderer.py`. Palettes are in `core.py` (`PALETTES`).
