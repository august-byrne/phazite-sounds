# The tools that make packs

They make every pack in `styles/` and `shared/` from its `recipes.json` and from recordings that its author dedicated to CC0. The recordings and the sounds stay out of the repository: a pack's folder holds what makes it, and proof of where each sound comes from.

| File | What it does |
|---|---|
| `fetch.py` | Downloads the recordings that a pack's recipes use, from pinned addresses, and checks their SHA-256. |
| `render.py` | Makes the pack: the sounds, a MIDI file next to each loop with notes, and `sources.json`. |
| `check.py` | Checks the packs as they are committed: recipes, names, licences, sources. GitHub runs it on every push. |
| `test_tools.py` | Tests the tools, without any download. |
| `recipes.py` | Reads recipes, and stops at a word it doesn't know. Its tables list all that a recipe may hold. |
| `audio.py` | The sound itself: tuning, filters, halls, echoes, levels, seams. |
| `synth.py` | The synthesiser: waves and plucked strings, a filter that moves, envelopes. |
| `sfz.py` | Reads the SFZ files of the instrument packs, and says what each key of an instrument plays. |

(The Phazite Sounds pack in `pack/` is made by Phazite's `phazite_soundkit`, as the [main README](../../README.md) says. Instruments that are played note by note, as in `basses/` and `guitars/`, and drum kits, as in `drum-kits/`, are made by [tools/instruments](../instruments/README.md).)

## Making a pack

`render.py` needs Python 3.12 or newer with three packages; `fetch.py` and `check.py` need Python alone.

1. Once: `python -m venv <a folder outside this repository>`, then that folder's `pip install -r tools/packs/requirements.txt`.
2. `python tools/packs/fetch.py styles/cinematic <sources>`: `<sources>` is a folder outside this repository, the same one for every pack if you like. If the recipes play an instrument of an instrument pack, such as `guitars/`, it also says how to make that pack among them.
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
| `pack` | Its `name`, `version`, `date`, and `folders`: every folder with the loudness of its sounds, in LUFS. `word` is the style's word in the names of beats and sets; one of those can have another. |
| `collections` | The libraries, by a short name: `title`, `author`, `url` (where people see a file) and `download` (where `fetch.py` gets it), both pinned to a version and completed by the file's path (or, where `{file}` stands in one, by the file's name there), and `licenceEvidence` (`{file}` in it stands for the file's name, `{page}` for the recording's page). A collection that keeps its files in the rows of a table has `{row}` in its `download`, which each recording's `row` fills in, and says with `inside` where the file's own address stands in the JSON that it answers with (`"rows 0 row audio 0 src"`). |
| `recordings` | Recordings with an author or a title of their own, by a short name: `take` (`"collection:path"`), `title`, `author`, `note`, `start` and `length` where it is one note out of a longer recording, `page`, the address of the page that shows its licence, where the collection's evidence asks for one, and `row`, where the collection keeps it in rows. |
| `halls` | Rooms: `seconds` until they are quiet, `size` (1), `dark` (5000: above this many hertz they die sooner), `late` (0.02: until they answer), `early` (−3: their first echoes), `low_cut` (90). `gate` cuts one off after so many seconds, as the drums of the 1980s have it. Or a recorded one: the `take` of a room's, a plate's or a spring's answer to a click, with `late` (0) and `low_cut` (none). |
| `kits`, `breaks`, `beats` | Drums, drum loops that someone played, and the loops that are made of both. |
| `instruments`, `synths`, `sets` | Recorded instruments and synthesised ones, and the pieces of music they play. |
| `sounds` | Everything else. |

A one-shot is as loud as its folder says in its loudest 400 ms, a loop as a whole (ITU-R BS.1770). No peak goes over −1 dB: the limiter takes at most 3 dB off, and a sound with sharper peaks than that stays quieter.

### Sounds

Each has a `file` (its folder and name, without `.flac`), an `about`, and `layers`; one that keeps a tempo has its `bpm` too, which its name tells. Each layer has one of these, is made −20 LUFS loud, and is then mixed at its own `level`. Any of them plays several times with `times` (`[[seconds, level], ...]`).

| Layer | What it is |
|---|---|
| `take` | A recording: its name, or `"collection:path"`. Or one of the pack's own sounds, by its `file`. |
| `takes` | Several recordings at once, each up to `loose` seconds late, spread `wide` (0 to 1) from side to side. |
| `play` | An instrument's or a synth's `notes` (`"D3 F3 A3"`), held for `seconds`, each note `strum` seconds after the last, `softly` or not; an instrument's by a number of `players`, and with a `release` as in a set. With `lead`, the sound begins up to so many seconds before its notes, for an instrument that has a `lead`; without it, right at them. |
| `kit` | One hit on a drum of an instrument pack's kit, by the name it has under `kits`: a hard one, or a soft one `softly`. |
| `thump` | A drum's body: a sine that falls from one frequency to another (`[120, 45]`), `bend` seconds fast (0.05), dying away in `seconds`. |
| `noise` | Noise that falls by so many decibels an octave (0 white, 3 pink, 6 brown), for `seconds`. |
| `metal` | Pulses at pitches that don't belong together (`[317, 465, 529]`, in hertz), for `seconds`: the hats, cymbals and cowbells of a drum machine. |
| `saws` | Sawtooths on notes (`"D1 A1"`), `voices` each (7), `spread` cents apart (12), for `seconds`. |
| `tones` | Sines on notes, with `partials` (`[[times the pitch, level], ...]`) and a slow `beat` in hertz, for `seconds`. |

What is done to a layer, in this order:

| Word | What it does |
|---|---|
| `start`, `length` | Which part of a recording. Without `start`, it begins at its first sound, or just before its hit. |
| `side` | `"left"` or `"right"`: only that microphone of a recording whose two cancel each other when they are heard as one. |
| `pitch` | Plays it faster or slower, so many semitones up or down. |
| `beside` | Mixes in a copy, so many semitones away. |
| `stretch` | Smears it out to so many seconds at the same pitch. |
| `grains` | `[seconds, times]`: makes it so many times as long at the same pitch, in grains of so many seconds, with the buzz of the first samplers that could. |
| `reverse` | `true` plays it backwards. |
| `scratch` | A curve of places in the sound, in seconds: how a hand moves it back and forth, as a record. It is lower and quieter where the hand is slower, and stops where it turns round. |
| `glide` | A curve of semitones: its pitch as it moves. |
| `wow` | `[cents, times a second]`: its pitch wanders, as on a worn tape. |
| `cut` | `[low, high]`: takes out what is below and above, in hertz; either may be `null`. |
| `bands` | `[[hertz, level, width], ...]`: an equaliser. The width is a Q, or `"low"` or `"high"` for a shelf. |
| `open`, `thin` | A curve of hertz: a low-pass or a high-pass that moves. `sharp` is its resonance (0.8). |
| `wobble` | `[[beat, times a beat, hertz, hertz], ...]`: a low-pass that swings in time with the music. From that beat on it goes from the one frequency to the other and back, so many times a beat, or stays at the first if that is 0. A fifth number makes it so many decibels quieter at the lower one of the two, as if it breathed. `sharp` is its resonance too. |
| `vocoder` | Makes a robot of a voice, or a choir: what it says is spoken on these notes (`"A2 E3 A3"`), and its own pitch is gone. |
| `vowels` | `[[seconds, "a"], ...]`: makes it speak, moving from each of `i`, `e`, `a`, `o` and `u` to the next. What is below 100 Hz stays as it is. |
| `talk` | `[[beat, times a beat, "o", "a"], ...]`: makes it speak in time with the music, between two vowels, as `wobble` swings between two frequencies. |
| `phaser` | `[hertz, octaves, times a second, sharp]`: four notches that wander so many octaves around a frequency. The nearer `sharp` is to 1, the more only what is between them is left. The lows stay here too. |
| `fold` | Folds its peaks over, which makes a plain tone hollow and metallic: they reach so many times as far as the wave goes before it turns back. At 2 a peak comes back to the middle, at 3 it reaches the other side. |
| `drive` | Pushes it so many decibels into a soft limit. |
| `dense` | Makes it thick and even: in its lows, its middle and its highs, each on its own, what is quiet comes up and what is loud goes down, by at most so many decibels. |
| `squash` | Evens out its loud parts, by about so many decibels. |
| `crush` | `[samples a second, bits]`: makes it as coarse as an old sampler does. |
| `shape` | A curve of levels. |
| `pulse` | `[times a second, depth]`: makes it tremble. |
| `gate` | Chops it in time with the music, with a mark for every 16th as a drum line has them: `X` loud, `x` plain, `o` soft, `.` shut, and `-` where it goes on from the one before. A shorter pattern repeats. |
| `rise`, `fall` | Fades it in and out. |

Where a layer is put, in this order:

| Word | What it does |
|---|---|
| `ensemble` | `true` mixes in slowly wandering copies, for width. |
| `chorus` | `[times a second, milliseconds]`: a copy on each side that comes a little late, now more and now less. |
| `echo` | `[16ths, level, less]`: echoes from side to side, so many 16ths apart (at the tempo of the loop, or of the one-shot: 120 BPM if it has no `bpm`), the first at a `level` and each next one so many decibels quieter. |
| `width`, `pan` | 1 leaves it as wide as it is, 0 puts it in the middle; −1 is left, 1 is right. |
| `hall`, `wet` | The room it is in, and how loud that is (−9). |
| `level`, `delay` | How loud it is, and how many seconds later it plays. |

What is done to the whole sound: `drive`, `squash` (evens out its loud parts, by about so many decibels), `cut`, `bands`, `hall` with `wet`, `width`. Below 110 Hz every sound is the same on both sides, and neither side is louder than the other. Then either:

- `loop` and `cross`: a loop of so many seconds, whose start fades into what follows its end for `cross` seconds, so that it runs on without a seam. The layers must last at least both together. `apart` (`[seconds, width]`) makes a loop from one microphone wide: its right side plays it that much later;
- or `seconds` (else it lasts until it has died away by 60 dB), `fade` (how long its end fades out, at most 0.3 if not given), and `backwards` (`true`: the finished sound backwards).

`loudness` replaces the folder's for this sound.

A pack holds no sound that is only another of its sounds cut, repeated, reversed, pitched or put through an effect: whoever has the pack can do that. Where a beat needs one, `hidden` (`true`) makes the sound for the pack's own beats and sounds to play, and leaves it out of the pack.

### Beats

A kit has recordings for `hard`, `medium` and `soft` hits, which take turns, a `level`, and any of the words for a layer's sound. It can play one of the pack's own sounds too, by its `file`, so that a beat has the pack's own drums. Or a kit is one drum of an instrument pack's kit: `pack` is the pack's folder (`"drum-kits"`), `file` the SFZ file in it, and `key` the drum's key (`"D2"`), with `velocities` (`[65, 90, 112]`: how hard its soft, plain and accented hits are struck), a `level`, and any of the words for a layer's sound. It sounds as Phazite's Sampler plays it: a drum's takes take turns, all drums of one file are as loud beside each other as in that kit, and an open hat rings until another hat of its file closes it. A beat has a `name`, a `bpm`, `bars`, an `about`, `lines` and a `fill` (lines too), and makes three loops: all of it, a light one without the lines marked `low`, and the fill. It can have these too, as a set can:

| Word | What it does |
|---|---|
| `word` | The style's word in its names, where it is another than the pack's. |
| `steps` | How many steps a beat has: 4, 16ths, if not given, or 3, for a 12/8 feel. |
| `swing` | How late every other 16th is, as a share of a 16th. |
| `feel` | How late each of a beat's steps is (`[0, 0, -0.1, -0.15]`), or each of a bar's, as a share of a step, for music that swings in a way of its own. Less than 0 is early. |
| `loose` | Each hit or note is late by up to so many seconds. |

A line has a `kit` and its `hits`, a mark for every step: `X` accented, `x` a hit, `o` a soft one, `.` nothing. For rolls, `r` is two hits in the time of one step, `t` three and `f` four, and `T` three in the time of two steps, the next of which is a `.`. Spaces and `|` are for the eye. A shorter pattern repeats. A line can also have a `level`, any of the words for a layer's sound and place, and `duck` (`[decibels, 16ths]`), which turns it down by so much at every hit of the beat's first line, its kick, and up again within so many 16ths. A line that holds both lows and highs, as a break does, can have a `light` instead of being `low`: so many hertz, below which the light loop leaves it out.

A break is a drum loop that someone played and gave to CC0: a `take`, the `bpm` it was played at, a `level`, and any of the words for a layer's sound that leave its length alone (its `pitch` too: each piece is cut after it). `render.py` finds where the hits on its 16ths begin, however early or late they were played, so that each piece of it starts with its hit, exactly on time. A line plays it with a `break` and `chops` instead of a `kit` and `hits`:

- `"0:4 10:2 12:4 -:2 0:4 |"`: the step of the break where each piece starts, counted from 0, and how many steps it lasts (halves too). `-` is a rest, and a `|` stands where a bar ends. A shorter pattern repeats.
- After a piece, in this order: `?` plays it softly, `+3` or `-2` so many semitones higher or lower, `<` backwards.

A piece never runs into the hit that follows it in the break: one that has to last longer dies away in its own mirror image.

### Sets

An instrument has a `take` with `{note}`, `{key}` (the note's number: `{key:03}` is 060 for C4), `{layer}` or `{turn}` in it, the `notes` it was recorded at, as its files write them (`"C2 E2 G#2"`, or `"C2:3"` for one that has only layer 3), and `loud` and `soft`, the layers to use. `octave` says how far its file names are from Phazite's octaves, `turns` which takes of a note alternate, `short` that its notes ring for as long as they were recorded, `early` how many seconds of a slow start are left out so that its notes don't come late, `lead` how many seconds of a slow start are kept and heard before the beat, as a player begins to bow or blow to be on time (only the note at the very start of a loop begins without them), `vibrato` (`[cents, times a second, after]`) how a note that lasts wavers, `slide` how many seconds a singer takes to slide from one note to the next (without it a note slides as fast as a finger on a string), `untuned` that its tuning isn't corrected, `stroke` that each recording is a whole stroke over the strings, which plays once for a chord and at its own pitch, and `level` how loud it is. Any of the words for a layer's sound go here too.

Or an instrument is one of this repository's instrument packs': `pack` is the pack's folder (`"guitars"`) and `file` the SFZ file in it. It plays what Phazite's Sampler would: the recording for a key and for how hard it is struck, the takes of a key in turns, each as loud as its file says. `velocities` (`[65, 90, 112]`) says how hard its soft, plain and strong notes are struck, and `vibrato` (`[cents, times a second, after]`) how a finger shakes a note that lasts. Where the Sampler would hold a long note with a loop, as in `basses/`, only the recording before that loop can be played: a note that lasts longer stops the renderer. It can have a `level` and the words for a layer's sound too. The pack that it is from has to be among the sources, as `tools/instruments/make.py` makes it, and `sources.json` names the recordings that it was made from.

A set has a `name`, a `bpm`, a `key` (`"Dm"`), `bars`, an `about`, the words above as a beat has them, and `parts`: `Bass`, `Chords`, `Arp`, `Lead` and `Melody`, each a loop with a MIDI file. A `Lead` is a melody for a synth or a guitar; it and an arp go in the folder of the melodies. A part has `voices`, each with `notes` and who plays them, `with`: an instrument or a synth (`play`), `up` so many semitones, holding its notes for `hold` of their length (1), `softly` or not, with a `strum` of so many seconds from each note of a chord to the next, in the order they are written (from high to low for a stroke upwards), and any of the words for a layer's sound and place. A synth can have a `turn` (`[[beat, octaves], ...]`): how far its filter's knob is turned up as the loop goes on. An instrument also has a number of `players` and lets go over `release` seconds (0.35); the notes of a `short` one are stopped at their end only if the player has a `release`. With a `hand`, the strings of a chord that are plucked one by one ring on into each other, as on a guitar, until they are plucked again, a rest comes, or the hand takes the next chord, after every so many steps. `duck` (`[16ths, decibels, 16ths]`) turns a part down every so many 16ths, by so much, and up again within the last number, as if the kick pushed it away. A part can be `loose` by its own number.

`notes` is written `"D3:4 F3+A3:2! -:2 |"`: a note, or a chord joined with `+`, and how many steps it lasts (`0.5` for a grace note and `2/3` for three in the time of two are fine); `!` strong, `?` soft, `~` sliding into the next (on a synth that is `mono`, or on an instrument, whose string rings on without being plucked again and whose singer sings on in one breath), `-` a rest, `|` the end of each bar. Notes that don't fill their bars stop the renderer.

### Synths

A synth is a table of numbers under `synths`, by a name that no instrument has. It has `waves`, or a `string`:

| Word | What it holds |
|---|---|
| `waves` | `[[shape, semitones, cents, level], ...]`: `saw`, `pulse`, `triangle`, `sine` or `noise`, each so far above the note. |
| `string` | A string that is plucked, as a guitar's or a bass guitar's, in a table of its own (below). `voices`, `spread`, `wide`, `drift`, `in_step`, `duty`, `fm` and `mono` are for `waves` alone. |
| `voices`, `spread`, `wide`, `drift` | How many of each wave play together (1), how many cents from the first to the middle (10), how far from side to side (0.6), and by how many cents each wanders (2). |
| `in_step` | `true` starts all the waves of a note together, so that every note of a bass is as strong as the last. Without it they start anywhere, as an old synthesiser's do. |
| `mono` | `true` plays a voice as one tone that runs on, through a steeper filter that sings where it stands as its resonance nears 1: an acid bass. A note marked `~` slides into the next one (`slide`) without starting it anew. Such a synth plays no chords, and has no `vibrato`, `bend` or `wide`. |
| `duty` | `[share, sway, speed]`: how much of the time a pulse is up (0.5), and how far and how often a second that moves. |
| `fm` | `[[times the pitch, amount, seconds, left], ...]`: sines that bend the synth's sines, from an `amount` to what is `left` after so many seconds: bells, electric pianos, hard basses. |
| `adsr` | `[seconds, seconds, level, seconds]`: how a note rises, sinks to a level (0 to 1) and dies away when its key goes up. |
| `filter` | `[hertz, sharp, follows]`: a low-pass, where it stands for a C4, its resonance (0.7 has none, 2 a lot; from 0 to 1 for a synth that is `mono`), and how much of the way it follows the notes (0 to 1). |
| `sweep`, `touch`, `sway` | How many octaves an envelope of its own opens the filter (`[octaves, seconds, seconds, level, seconds]`), how many more a strong note does, and how far and how often a second it moves by itself. |
| `vibrato` | `[cents, times a second, after]`. |
| `bend`, `slide` | `[semitones, seconds]`: how far off a note starts and how soon it is in tune; and how many seconds it slides from the note before. |
| `level` | How loud it is, and any of the words for a layer's sound. |

What a `string` holds:

| Word | What it is |
|---|---|
| `pluck`, `pickup` | Where it is plucked (0.13) and where its pickup stands, as a share of its length: near the bridge both are thin and bright, and halfway along they are hollow. Without a `pickup` it is heard through its bridge, as an acoustic guitar is. |
| `pick` | How hard the pick is: it has no edge above so many hertz (5000), so 2000 is a thumb. A strong note is brighter. |
| `rings` | `[seconds, partial]`: how long a C4 rings until it has died away (5), with lower notes ringing longer and higher ones shorter, and which of its partials rings half as long (6): 4 for nylon or old strings, 12 for new steel ones. A palm on the strings is a short one, such as `[0.8, 3]`, and a dead note `[0.05, 4]`. |
| `stiff` | How far its upper partials are sharp (0.0001). |
| `scrape` | How loud the pick's own noise is, if it has any. |

A `bend` such as `[0.1, 0.08]` is a string that is struck hard, and the last number of `adsr` how soon a finger stops it. An amplifier is a `drive` on the whole chord, and its loudspeaker the `cut` and `bands` that follow; an acoustic guitar's body is a very small hall.
