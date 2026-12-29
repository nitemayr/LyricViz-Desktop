# Publishing LyricViz on itch.io

## 1. Builds
- Push the repository to GitHub and run **Actions → Build LyricViz** (or push a tag such as `v1.2.0`).
  It builds Windows, macOS (Apple Silicon) and Linux, and self-tests the Linux build.
- Automatic uploads: create an itch.io API key (itch.io → Settings → API keys), add it to the GitHub repository as the
  secret `BUTLER_API_KEY`, and add the repository variable `ITCH_TARGET` = `yourname/lyricviz`.
  Each tag then uploads to the channels `windows`, `mac` and `linux`, which itch tags with the right platform.
- Manual alternative: download the artifacts from the Actions run and upload them on the project's Edit page, or use
  butler yourself: `butler push stage yourname/lyricviz:windows --userversion 1.2.0`.
- Intel Macs: add `- { os: macos-15-intel, channel: mac-intel, butler: darwin-amd64 }` to the workflow's matrix (GitHub drops Intel Mac runners when macOS 15 is retired, expected fall 2027).

## Releasing a new version
1. Set `__version__` in `lyricviz_app/__init__.py` (for example `"1.2.1"` for fixes, `"1.3.0"` for new features).
2. Add a section for it at the top of `CHANGELOG.md` (paste it into an itch.io devlog post too, if you like).
3. Commit and push. Every Actions run gets the next build number automatically; the downloads are named like
   `LyricViz-1.2.0-build57-windows`.
4. To release: create the tag `v` + the version (`v1.2.0`). In GitHub Desktop: History → right-click the commit →
   Create Tag, then Push origin. Or on github.com: Releases → Draft a new release → choose a tag → type `v1.2.0`.
   A tag that doesn't match `__version__` stops the build, so a mislabeled release can't reach itch.io.

## 2. Project page settings
- **Kind of project:** Downloadable. **Classification:** Tools.
- **Pricing:** free, or "No payment" / "Name your own price" (your choice).
- **Generative AI disclosure:** answer honestly. If the sticker sheets, crowd strips or logo were made with
  image-generation tools, tick *Graphics*. The app's code was written with an AI assistant, so tick *Code* too
  if you want to be complete.
- **Tags:** music, lyrics, music-video, visualizer, audio, video-editing, karaoke.

## 3. Before the first public upload
- [ ] Put your name (or studio) in `LICENSE` instead of "The LyricViz authors" if you like.
- [ ] Confirm you have the right to distribute the sticker, crowd, speaker-stack, performer, animated-sticker and logo artwork.
- [x] Uncle Skullface art excluded from the MIT licence: free in videos made with LyricViz, CC BY-SA 4.0 for any
      other use, names kept as branding (LICENSE, THIRD_PARTY_NOTICES.md, stickers/anim/skullface/LICENSE.txt).
- [x] Sneaker stickers edited to drop brand trade dress (round ankle patch, white sole with stripes, side wave stripe, checkerboard slip-on).
- [ ] FFmpeg is GPL: the download includes its licence and says where its source is. To be thorough, also upload
      the matching FFmpeg source archive (same version as `ffmpeg -version` in the build) as a separate file on the page.

## 4. Text to paste on the page

**LyricViz turns a song and its lyrics into a square, audio-reactive lyric video, ready for social media.**
Drop in an MP3, add the lyrics (or let LyricViz read them from the file), pick a scene and press Export.

- Fourteen looks: Synthwave, Starfield, Graveyard, Mushrooms, Flowers, Endless Road, Speaker Stacks, 3D Speaker Stacks, Stage, Etherwave Storm, Seasonal, Weed Style, Palm Trees Miami and Tunnel, all reacting to the music
- A Tunnel ride through walls that bump and bristle with the music, climbing, diving and banking with the song, with traffic to race past and flashes on the big hits
- Seasonal looks for New Year's, Valentine's Day, Easter, Spring, Summer, Fall, Winter and Christmas, with fireworks, snow, petals, falling leaves and floating hearts
- Scribble layers of hand-drawn nonsense behind everything
- The song's cover art from the MP3, floating and pulsing to the music with spectrum bars off its edges
- Rainbow spectrum bars on the edges of the frame, mirrored corner to corner or spread like wings
- Animated stickers: monsters, zombies and nerds that walk, run, hop and dance to the beat
- Square video for social feeds, widescreen 1080p, 720p and 480p, or vertical 9:16 for TikTok, Reels and Shorts
- Put a band on stage: 46 performers in 10 bands, each with their own move on the beat
- Karaoke-style lyrics with word timing, title card, credits roll and 25 bundled fonts
- 300+ stickers in genre and era sets, a bopping crowd, film/VHS/glow filters
- Length presets for social platforms, H.264/H.265 export, NVIDIA NVENC when available
- Colour-blind friendly interface
- Everything runs on your computer. Free and open source (MIT; the Uncle Skullface character art has its own
  licence: free to use in your LyricViz videos, CC BY-SA 4.0 for anything else).

**System requirements:** 64-bit Windows 10/11, macOS 12+ on Apple Silicon, or 64-bit Linux; a graphics card with
OpenGL 3.3 (any from the last decade); 1 GB free disk space.

**Whisper (Auto-align and Detect lyrics):** not in the download because of its size. Press **Install Whisper** on
the Sync tab and LyricViz downloads its own copy (about 0.5 GB, or about 3 GB with NVIDIA GPU support), or point it
at a Python that already has Whisper with **Use existing Python**. Tap sync, timed .lrc files and lyrics embedded in
the MP3 work without it.

**First launch:**
- *Windows:* if SmartScreen says "Windows protected your PC", click **More info → Run anyway** (the app isn't code-signed).
- *macOS:* right-click LyricViz.app → **Open** → **Open** (the app isn't notarized). If macOS says it's damaged,
  run `xattr -cr /path/to/LyricViz.app` in Terminal once.
- *Linux:* unzip and run `./LyricViz`.
