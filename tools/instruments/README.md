# The tools that make instrument packs

They make a playable instrument from recordings of its notes, as in `basses/` and `guitars/`, or of a drum's hits, as in `drum-kits/`: an SFZ file that Phazite's Sampler (or any other program that reads SFZ) plays, the recordings it needs, and proof of where each comes from. The recordings stay out of the repository: a pack's folder holds what makes it.

| File | What it does |
|---|---|
| `make.py` | Makes a pack from its `recipe.json`: it downloads what is missing, makes every recording, and writes the SFZ files and `sources.json`. |
| `check.py` | Checks the packs as they are committed: recipes, SFZ files, licences, sources. GitHub runs it on every push. With `--made` it looks at a pack that was made, too. |
| `test_tools.py` | Tests the tools, without any download. |
| `instruments.py` | Reads recipes, and stops at a word it doesn't know. Its tables list all that a recipe may hold. |
| `plucked.py` | What is done to a plucked string: its start and its end, its tuning, the hum under it, how it rings on after the recording ends, and how strings make a chord. |
| `amplifier.py` | The amplifier and the loudspeaker that an electric guitar is heard through. |
| `hits.py` | What is done to a drum's hit: its microphones mixed in time, what an engineer does to it for a style, its start and its end, its highest peaks, and the loop of a roll. |

(Phazite Grand Piano, in `piano/`, is made in a way of its own, as the [main README](../../README.md) says. The packs of sounds and loops are made by [tools/packs](../packs/README.md), whose Python packages these tools use too.)

## Making a pack

`make.py` needs Python 3.12 or newer with three packages; `check.py` needs Python alone.

1. Once: `python -m venv <a folder outside this repository>`, then that folder's `pip install -r tools/packs/requirements.txt`.
2. `python tools/instruments/make.py basses <sources> <out>`: the recordings are downloaded into `<sources>`, and the pack is then in `<out>/Phazite Basses`. Both are folders outside this repository. `--only "Upright/MF"` makes only the recordings with that in their names, and says what was measured of each.
3. Play it: drop an SFZ file from `<out>/Phazite Basses` on Phazite's Sampler.
4. `python tools/instruments/check.py basses --made "<out>/Phazite Basses"`, and commit `recipe.json` together with the SFZ files and the `sources.json` that `make.py` wrote beside it.

The same recipe always makes the same files. Once a recording has been used, `sources.json` holds its SHA-256, and `make.py` stops at a download that differs.

Packs of sounds can play these instruments too: the ones that do have `"pack": "guitars"` in their `recipes.json` (`tools/packs/README.md`). After a change to an instrument, render their sounds that play it again.

To release a pack, zip its folder with `phazite_soundkit --zip`, tag and publish it as the main README says for the piano (as `basses-v1`, `drum-kits-v1` or `guitars-v1`), and never replace a released zip.

## What a pack's instrument is like

- **In tune and even:** each recording is measured, and its region says how far to tune it and how loud to play it, so that every note at one velocity is as loud as the others. At velocity 100 a bass is −16 LUFS and a clean guitar −22 to −25, as Phazite's own presets are, so that a chord of four notes stays under −3 dBFS.
- **Strengths by velocity:** velocity picks the recording that was plucked that hard, and `velocity` says how much of the loudness it moves besides.
- **Takes in turn:** a key that repeats plays its recordings one after the other. Where each note was recorded once, it borrows the recordings of the notes beside it, tuned by a semitone.
- **Ringing on:** a recording that its maker faded out gets its fade undone. From a moment on, each of its partials is held at the level it had there, a loop without a seam is made of that, and the sampler's envelope lets it fall as fast as the string did. A recording that wasn't faded out plays once, until it has died away.
- **Through an amplifier:** a guitar that was recorded straight from its pickups gets an amplifier and a loudspeaker. They are in the recordings, since a sampler has none. A distorted amplifier makes one sound of all that it hears, so a power chord is made before it, string by string.
- **One channel:** a string that was recorded with one microphone is one channel, half as large, and the sampler plays it in the middle.

## What a drum kit is like

- **Its microphones in time:** the overheads hear a drum a few thousandths of a second after the microphone beside it, and the skin that moves towards one may move away from another, so that mixed as they are they would thin each other out. The recipe says how much later each heard the hit, and which to turn over. The room stays as late as it was.
- **Even, and as hard as it was played:** at one velocity a drum is as loud whichever of its hits plays. Of those, a velocity plays the one that was as much softer than the hardest as the velocity makes it, so that a soft hit sounds soft and no recording is turned up or down by much.
- **Never the same hit twice in a row:** a drum that was hit several times at each strength plays another take at each turn. One that was hit once at each of many strengths deals them out to its turns.
- **Mixed for its music:** a sampler plays recordings as they are, so what an engineer does to a drum for a style is in them: a cloth on it, a tape, a compressor, an old sampler, a room. What makes a hard hit rougher is done to every hit at its own level, and which velocity plays a hit is worked out before it, so that a tape doesn't make soft hits hard.
- **As loud as the other kits:** the kick is each kit's loudest drum and as loud in all of them, the snare 3 to 5 LU under it, toms and percussion 5 to 8, hats and cymbals 8 to 12, as in Phazite's own kits (`docs/presets.md` in its repository). They stand where Phazite's kits have them, too: hats on the right, low toms and the ride on the left.
- **On General MIDI's keys:** from key 35 up a kit has a drum on every key that General MIDI names, up to 81, so that a beat plays on any kit. The percussion is a kit of its own, which the others are played `with`.
- **Tight:** a hit starts a thousandth of a second before the stick lands, and ends where it has fallen 60 dB, or into its recording's noise.
- **Hats that close, and rolls that go on:** a drum in a `group` cuts off those that are `cut_by` it, and a roll goes round for as long as its key is held.

## Recipes

Times are in seconds, levels in decibels, notes as Phazite names them (C4 is middle C).

| Part | What it holds |
|---|---|
| `about` | What the file is. |
| `pack` | Its `name`, `version` and `date`. |
| `instruments` | For instruments whose notes were recorded: one table for each SFZ file. |
| `sources`, `kits` | For drum kits: where the recordings come from, by the names that the kits' mixes use; and one table for each SFZ file. |

An instrument's words:

| Word | What it is |
|---|---|
| `file`, `about`, `folder` | The SFZ file, what it says of itself, and the folder in `Samples/` that holds its recordings. |
| `source` | Where they come from: `title`, `author`, `url` (the folder people see) and `download` (where `make.py` gets them), both pinned to a commit, and `licenceEvidence`, what shows that they are CC0. For a source that comes in one zip, `url` is its release's page, `download` the zip, and `zip` its SHA-256. |
| `take` | How the source names a file, with `{note}`, `{strength}` and `{take}` in it (`{take:02}` for 01), and `{string}` if it has `strings`. |
| `strings` | For a source that recorded each string by itself: its names for them, each with the lowest and the highest note that is taken from it. |
| `spelled`, `octaves_up` | How it spells the twelve notes from C to B, and how many octaves higher it counts them (0). |
| `strengths` | From the softest: this pack's name for a strength, the source's, and the lowest velocity that plays it. |
| `takes` | How many times each note was recorded at each strength. |
| `neighbours` | `true`: a key's turns are its own recordings, then those of the two notes that are nearest to it on its string. |
| `sides` | `true`: a key plays two of its takes at once, one on the left and one on the right, as a part that was played twice. |
| `notes`, `every`, `left_out` | The lowest and the highest recorded note, how many semitones lie between two (1), and notes that aren't used. Or `notes` names all that were recorded. The keys around one that is left out play its neighbours. |
| `keys` | The lowest and the highest key that plays. |
| `loudness`, `peak` | How loud a note is at velocity 127 in a new song in Phazite, whose master starts at -3 dB, in LUFS; and how many decibels over that its peaks may go. Higher peaks are turned down. |
| `velocity`, `release` | The SFZ file's `amp_veltrack`, and how long a note dies away when its key is let go. |
| `start` | How long before the pluck a recording begins (0: where the source's does), and how long it is faded in. |
| `rumble` | What lies under this many hertz is taken out. |
| `tuned` | From when to when a note's pitch is measured (0.05 and 1), for notes that are over sooner. |
| `longest` | How long a recording lasts at most, for an instrument without a `ring`. It ends where the note has died away. |
| `equalise` | Bands for some of the notes: from which `notes` to which, at which `strengths` (all of them), and the `bands`, each `[hertz, decibels, width]`, with `"low"` or `"high"` for a shelf. |
| `hum` | For the notes `from` this one up: what sounds beneath them, the body and the other strings, is at least this far `under` them as they start and gone after so many `seconds`. |
| `faded` | From when to when the source's maker faded the recordings out, in a straight line. |
| `ring` | How a note rings on: held at its level `from` this moment, with a loop that ends at `end` or a little before, lasts from `shortest` to `longest`, and fades into its start over `cross`. |
| `chord` | For keys that each play a chord: the `lowest` notes from which to which, and how many semitones apart (`every`, 1); its `strings`, each `[semitones over the lowest, decibels]`; and how long after one string the next is struck (`strum`). |
| `pairs` | For a guitar with twelve strings: each string gets a second one beside it, an octave higher for the notes below `octave_below` and at the same pitch from there on, so many `cents` higher, so much `later`, and at this `level`. |
| `stopped` | For strokes that a hand stops: at which `strengths`, how long `after` its start a note stops, and in how many `seconds` it falls by 20 dB. |
| `amplifier` | See below. |
| `beside` | A microphone that recorded the same notes: how the source names its files (`take`), its `level`, and the hertz `above` which it is heard. |
| `processing` | What `sources.json` says was done to each recording. |

An `amplifier` holds the bands `before` it (as those of `equalise`), its `valves` in a row, the bands of its `loudspeaker`, and the `range` of hertz that this plays. A valve is `[how many decibels too loud it is played, how much it leans to one side, the lowest hertz it hears, the highest it lets through]`: the louder it is played, the more it distorts.

A drum kit's source is as an instrument's, and has `microphones` besides: a name for each one, and the source's two names for it, `[in the folder, at the end of a file's name]`. A kit's words:

| Word | What it is |
|---|---|
| `file`, `about`, `folder` | The SFZ file, what it says of itself, and the folder in `Samples/` that holds its recordings. |
| `with` | Another kit's file, whose drums it plays too, on the keys that its own leave free. |
| `channels` | 2, or 1 for a kit that one microphone heard. |
| `velocity` | The SFZ file's `amp_veltrack`. |
| `start` | How long before its hit a recording begins, and how long it is faded in. |
| `room` | The room around the drums that are `in_room`: how many `seconds` until it dies away, its `size` (1 for a hall), the hertz from which it is `dark`, and how `late` it answers. |
| `mixes` | Each mix by its name, for the drums that are heard through it. |
| `drums` | The drums, in the order in which the SFZ file lists them. |
| `processing` | What `sources.json` says was done to each recording. |

A mix's words, in the order in which they are done:

| Word | What it is |
|---|---|
| `source` | Which of the recipe's sources has the recordings. |
| `microphones` | For each microphone in it: its `level`; how many thousandths of a second `early` it comes in, as much later as it heard the hit (0; less than 0 for one that heard it first); the hertz `above` which it is heard alone (all of it); whether it is `turned` over; and where it stands from -100, left, to 100 (`pan`, 0). |
| `under`, `over` | What lies under the one or over the other, in hertz, is taken out. |
| `equalise` | Its bands, as an instrument's: each `[hertz, decibels, width]`, with `"low"` or `"high"` for a shelf. |
| `damped` | A cloth on the drum: `[how long after the hit it begins, in how many seconds the drum falls by another 20 decibels]`. |
| `driven` | How many decibels too loud it is for the tape that records it. The hardest hits get the roughest. |
| `pressed` | By about how many decibels a compressor turns the loud part of a hit down, so that what comes after it stands out. |
| `crushed` | An old sampler: `[samples a second, bits]`. |
| `in_room` | How loud the kit's `room` is around it, in decibels beside the drum. |

A drum's words:

| Word | What it is |
|---|---|
| `name`, `mix` | What its files are called, and the mix it is heard through. |
| `take` | How the source names a file, with the microphone's `{place}` and `{named}`, and `{strength}` and `{take}` where there are more than one. |
| `strengths`, `takes` | The source's names for its strengths, from the softest, and how many times it was hit at each. |
| `turns` | For strengths that were hit once each: how many turns they are dealt out to. |
| `loudness`, `peak` | As an instrument's. |
| `longest` | How long a hit lasts at most. |
| `from` | How much of a recording's start is left out (0), for a roll that takes a while to grow. |
| `hit` | How near a sound comes to its highest early peak when its hit begins (0.1, a tenth of it): nearer for what is shaken or closed with a foot, which makes some noise before that. |
| `rise` | How long it is faded in, if not as long as the kit's `start` says: longer for a roll, a swirl or a swell. |
| `roll` | For a roll: from when to when it goes round (`start` and `end`), how long it takes to fade into its start (`cross`), and how long it dies away when its key is let go (`release`). |
| `keys` | The MIDI keys that play it, by number, each with how many semitones it is tuned up (`tune`), where it stands from -100, left, to 100 (`pan`), and how much louder it is than the rest (`volume`), all 0 if they aren't there. |
| `group`, `cut_by` | The group it is in, and the group that cuts it off. |

`README.txt` lists each kit's own keys under a headline that is its file's name, and `check.py` compares them with the recipe.
