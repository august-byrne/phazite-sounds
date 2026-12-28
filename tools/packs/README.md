# The tools that make packs

They make every pack in `styles/` and `shared/` from its `recipes.json` and from recordings that its author dedicated to CC0. The recordings and the sounds stay out of the repository: a pack's folder holds what makes it, and proof of where each sound comes from.

| File | What it does |
|---|---|
| `fetch.py` | Downloads the recordings that a pack's recipes use, from pinned addresses, and checks their SHA-256. |
| `render.py` | Makes the pack: the sounds, a MIDI file next to each loop with notes, and `sources.json`. |
| `check.py` | Checks the packs as they are committed: recipes, names, licences, sources. GitHub runs it on every push. |
| `test_tools.py` | Tests the tools, without any download. |
| `recipes.py` | Reads recipes, and stops at a word it doesn't know. Its tables list all that a recipe may hold. |
| `audio.py` | The sound itself: tuning, filters, halls, synthesis, levels, seams. |

(The Phazite Sounds pack in `pack/` is made by Phazite's `phazite_soundkit`, as the [main README](../../README.md) says.)

## Making a pack

`render.py` needs Python 3.12 or newer with three packages; `fetch.py` and `check.py` need Python alone.

1. Once: `python -m venv <a folder outside this repository>`, then that folder's `pip install -r tools/packs/requirements.txt`.
2. `python tools/packs/fetch.py styles/cinematic <sources>`: `<sources>` is a folder outside this repository, the same one for every pack if you like.
3. `python tools/packs/render.py styles/cinematic <sources> <out>`: the pack is then in `<out>/Phazite Cinematic`. `--only strings` makes only the sounds with that in their names, `--jobs 2` two at once.
4. Listen to every sound you changed.
5. `python tools/packs/check.py`, and commit `recipes.json` together with the `sources.json` that `render.py` wrote beside it. `tools\check-pack.ps1 "<out>\Phazite Cinematic"` checks the pack that was made, before a release.

The same recipe always makes the same file, as every random choice is seeded with the sound's own name: changing one sound leaves the others as they are. Another processor or another version of the packages can change the last bit of some samples, which no one can hear.

To release a pack, zip its folder with `phazite_soundkit --zip`, tag and publish it as the main README says for the piano, and never replace a released zip.

## Adding a pack

Make a folder in `styles/` (or in `shared/`, for sounds that fit every style) with a `recipes.json`, a `README.txt` that goes with the pack, and a copy of `LICENSE.txt`. [styles/README.md](../../styles/README.md) has the folders and the names that every pack shares. A recording qualifies when its licence file or its source page says CC0 and its description shows no material from anyone else ("Adding or changing sounds" in the main README).

## Recipes

Times are in seconds, pitches in semitones, levels in decibels, notes as Phazite names them (C4 is middle C). A curve is a list of `[seconds, value]` points with straight lines between them.

| Part | What it holds |
|---|---|
| `about` | What the file is. |
| `pack` | Its `name`, `version`, `date`, and `folders`: every folder with the loudness of its sounds, in LUFS. `word` is the style's word in the names of beats and sets. |
| `collections` | The libraries, by a short name: `title`, `author`, `url` (where people see a file) and `download` (where `fetch.py` gets it), both pinned to a version and completed by the file's path, and `licenceEvidence` (`{file}` in it stands for the file's name). |
| `recordings` | Recordings with an author or a title of their own, by a short name: `take` (`"collection:path"`), `title`, `author`, `note`. |
| `halls` | Rooms: `seconds` until they are quiet, `size` (1), `dark` (5000: above this many hertz they die sooner), `late` (0.02: until they answer), `early` (−3: their first echoes), `low_cut` (90). |
| `kits`, `beats` | Drums, and the loops they play. |
| `instruments`, `sets` | Instruments, and the pieces of music they play. |
| `sounds` | Everything else. |

A one-shot is as loud as its folder says in its loudest 400 ms, a loop as a whole (ITU-R BS.1770). No peak goes over −1 dB: the limiter takes at most 3 dB off, and a sound with sharper peaks than that stays quieter.

### Sounds

Each has a `file` (its folder and name, without `.flac`), an `about`, and `layers`. Each layer has one of these, is made −20 LUFS loud, and is then mixed at its own `level`:

| Layer | What it is |
|---|---|
| `take` | A recording: its name, or `"collection:path"`. `times` (`[[seconds, level], ...]`) plays it several times. |
| `takes` | Several recordings at once, each up to `loose` seconds late, spread `wide` (0 to 1) from side to side; and `times`. |
| `play` | An instrument's `notes` (`"D3 F3 A3"`), held for `seconds`, by a number of `players`, each note `strum` seconds after the last, `softly` or not. |
| `thump` | A drum's body: a sine that falls from one frequency to another (`[120, 45]`), `bend` seconds fast (0.05), dying away in `seconds`. |
| `noise` | Noise that falls by so many decibels an octave (0 white, 3 pink, 6 brown), for `seconds`. |
| `saws` | Sawtooths on notes (`"D1 A1"`), `voices` each (7), `spread` cents apart (12), for `seconds`. |
| `tones` | Sines on notes, with `partials` (`[[times the pitch, level], ...]`) and a slow `beat` in hertz, for `seconds`. |

What is done to a layer, in this order:

| Word | What it does |
|---|---|
| `start`, `length` | Which part of the recording. Without `start`, it begins at its first sound, or just before its hit. |
| `pitch` | Plays it faster or slower, so many semitones up or down. |
| `beside` | Mixes in a copy, so many semitones away. |
| `stretch` | Smears it out to so many seconds at the same pitch. |
| `reverse` | `true` plays it backwards. |
| `glide` | A curve of semitones: its pitch as it moves. |
| `cut` | `[low, high]`: takes out what is below and above, in hertz; either may be `null`. |
| `bands` | `[[hertz, level, width], ...]`: an equaliser. The width is a Q, or `"low"` or `"high"` for a shelf. |
| `open`, `thin` | A curve of hertz: a low-pass or a high-pass that moves. `sharp` is its resonance (0.8). |
| `drive` | Pushes it so many decibels into a soft limit. |
| `shape` | A curve of levels. |
| `pulse` | `[times a second, depth]`: makes it tremble. |
| `rise`, `fall` | Fades it in and out. |

Where a layer is put: `ensemble` (`true`: slowly wandering copies, for width), `width` (1 as it is, 0 in the middle), `pan` (−1 left to 1 right), `hall` with `wet` (how loud, −9), `level`, and `delay`.

What is done to the whole sound: `drive`, `squash` (evens out its loud parts, by about so many decibels), `cut`, `bands`, `hall` with `wet`, `width`. Below 110 Hz every sound is the same on both sides, and neither side is louder than the other. Then either:

- `loop` and `cross`: a loop of so many seconds, whose start fades into what follows its end for `cross` seconds, so that it runs on without a seam. The layers must last at least both together. `apart` (`[seconds, width]`) makes a loop from one microphone wide: its right side plays it that much later;
- or `seconds` (else it lasts until it has died away by 60 dB), `fade` (how long its end fades out, at most 0.3 if not given), and `backwards` (`true`: the finished sound backwards).

`loudness` replaces the folder's for this sound.

### Beats

A kit has recordings for `hard`, `medium` and `soft` hits, which take turns, a `level`, and any of the words for a layer's sound. A beat has a `name`, a `bpm`, `bars`, an `about`, `lines` and a `fill` (lines too), and makes three loops: all of it, a light one without the lines marked `low`, and the fill. `swing` makes every other 16th late, by so much of a 16th, and `loose` each hit by up to so many seconds.

A line has a `kit` and its `hits`, a mark for every 16th: `X` accented, `x` a hit, `o` a soft one, `r` two 32nds, `.` nothing. Spaces and `|` are for the eye. A shorter pattern repeats.

### Sets

An instrument has a `take` with `{note}`, `{layer}` or `{turn}` in it, the `notes` it was recorded at (`"C2 E2 G#2"`, or `"C2:3"` for one that has only layer 3), and `loud` and `soft`, the layers to use. `octave` says how far its file names are from Phazite's octaves, `turns` which takes of a note alternate, `short` that its notes ring for as long as they were recorded, `untuned` that its tuning isn't corrected, `side` that only its `"left"` or `"right"` microphone is used, and `level` how loud it is. Any of the words for a layer's sound go here too.

A set has a `name`, a `bpm`, a `key` (`"Dm"`), `bars`, an `about`, `loose` as a beat has it, and `parts`: `Bass`, `Chords` and `Melody`, each a loop with a MIDI file. A part has `voices`, each with `notes` and who plays them, `with`: an instrument (`play`), `up` so many semitones, by a number of `players`, holding its notes for `hold` of their length (1), letting go over `release` seconds (0.35), `softly` or not, and any of the words for a layer's sound and place.

`notes` is written `"D3:4 F3+A3:2! -:2 |"`: a note, or a chord joined with `+`, and how many 16ths it lasts; `!` strong, `?` soft, `-` a rest, `|` the end of each bar. Notes that don't fill their bars stop the renderer.
