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
- **3D Speaker Stacks** look: a 3D sound system (two stacks and a festoon of bulbs) where every cone pushes out
  with its own part of the music, subs buzz on heavy bass, the bulbs chase, the neon trims flash and the stacks
  hop on the beat, with a slow camera drift. The ink-drawn Speaker Stacks stays as its own look; Stage can use
  either kind of stacks.
- **Scribbles:** layers of hand-drawn nonsense behind everything, at three depths and strengths, that wobble like
  hand-drawn animation and flash with the bass, mids and beat. Chalk, palette colours or the original ink.
- **Tunnel** look: race down a tube that bumps and bristles with the music all the way round you. Lows and mids
  raise ridges in frequency bands around the tube and highs make spikes bristle; new sound rises from the walls
  deep ahead and rolls towards you as you travel. The track is read from the whole song ahead, so it climbs as
  the music builds, dives when it drops, kicks on the bass and banks with the mids, and the view leans into the
  turns. The biggest hits flash deep ahead and send a ring of light rushing towards you. Vehicles drive in
  grooves between the ridges and you pass them, tail lights and all. Bumps, flashes and vehicles each switch on
  or off; sliders for the ride, spiral, speed and reactivity. Palettes Hyperdrive, Wormhole and Mainframe.
- **Seasonal look**, with a Season picker on the Look tab and palettes for each season:
  - New Year's: a snowy night by the city, windows flickering with the music, fireworks bursting on the
    song's biggest beats and gold confetti
  - Valentine's Day: floating hearts that spin and beat, pink trees, rising hearts
  - Easter: painted eggs that rock with their own frequency bands across a meadow, falling petals
  - Spring: cherry blossom trees and drifting petals
  - Summer: full green trees under a high sun, or fireflies at dusk
  - Fall: orange, red and gold trees, a carpet of leaves and leaves tumbling down
  - Winter: bare trees and snowy pines, falling snow, northern lights pulsing with the bass
  - Christmas: pines with twinkling lights that flash on the beat, hopping presents, snowmen, snow
- **Weed Style** look: rows of swaying fan-leaf plants that glow with the music, drifting smoke, hazy sky.
- **Palm Trees Miami** look: a palm-lined beach at sunset with a neon sea; palms glow at the edges with the
  music and the waves flash on the beat.
- **Cover art:** LyricViz reads the cover from the MP3's tags when a song loads and offers it (Look → Cover art),
  or you can choose any image. It floats in the middle instead of the lyrics (or below them) and floats, pulses,
  shakes or wobbles to the music. Outline: rainbow spectrum bars growing out of its edges (top and bottom mirrored
  corner to corner, the sides like wings), a pulsing glow, a thin frame or none. The demo song now has a cover.
- **Spectrum bars:** an audio visualiser on the edges of the frame, over any look: top and bottom mirrored corner
  to corner, wings from the middle, left and right, or all four edges. Bars, thin lines or LED blocks with peak
  caps; rainbow (default), cycling rainbow, the look's colours, fire, ice, neon, white or a custom gradient. The
  lyrics move down to clear bars on the top edge.
- **Uncle Skullface** animated stickers: walking, running, dancing, throwing punches, falling over, talking,
  cheering, laughing and standing around. New motion for them: Act it out (plays in place on the beat; one-off
  moves like falling over play once and hold).
- Uncle Skullface's art has its own licence (not MIT): free to use in videos made with LyricViz, CC BY-SA 4.0
  for any other use; the names stay NiteMayr's branding. Shown on his sticker set and in the About box.
- Fixed: the Stage and Etherwave Storm settings pages were swapped on the Look tab.
- **Widescreen and vertical video:** 1920 × 1080 (1080p), 1280 × 720 (720p) and 854 × 480 (480p), plus vertical
  9:16 at 1080 × 1920 and 720 × 1280 (TikTok, Reels, Shorts), alongside the square sizes. Every look is drawn for
  the frame rather than letterboxed: 3D scenes see further to the sides (widescreen) or up and down (vertical), the
  stage looks stand on the bottom edge with the lighting truss at the top, and walkers, the crowd and rain span
  the width. Sizes scale with the frame's shorter side. The preview switches shape with the size, and projects
  remember it. Where a look doesn't suit a size, the size list marks it (⚠ or ℹ) and says why: Speaker Stacks is
  cramped in vertical video.
- **Whisper in the packaged app:** Install Whisper (on the Sync tab) downloads a private Python with Whisper,
  PyTorch (GPU build for NVIDIA cards) and Demucs; Use existing Python points it at one you already have.
- Whisper finds LyricViz's own FFmpeg, so it no longer needs FFmpeg installed separately.
- Sneaker stickers redrawn without brand details.
- Crowd moves like people: each person reacts a little after the beat (about 30–170 ms), with their own
  body weight, style (bouncers, nodders, jumpers) and sway; neighbours move together, so timing ripples across
  the crowd instead of every head hitting the same frame as the background.
- Build numbers: shown in the window title, About box, crash logs, Windows file properties and the Mac app info.
- macOS builds moved to GitHub's macOS 15 machines (macOS 14 was retired).
