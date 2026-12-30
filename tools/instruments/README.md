# The tools that make instrument packs

They make a playable instrument from recordings of its notes, as `basses/` does: an SFZ file that Phazite's Sampler (or any other program that reads SFZ) plays, the recordings it needs, and proof of where each comes from. The recordings stay out of the repository: a pack's folder holds what makes it.

| File | What it does |
|---|---|
| `make.py` | Makes a pack from its `recipe.json`: it downloads what is missing, makes every recording, and writes the SFZ files and `sources.json`. |
| `check.py` | Checks the packs as they are committed: recipes, SFZ files, licences, sources. GitHub runs it on every push. With `--made` it looks at a pack that was made, too. |
| `test_tools.py` | Tests the tools, without any download. |
| `instruments.py` | Reads recipes, and stops at a word it doesn't know. Its tables list all that a recipe may hold. |
| `plucked.py` | What is done to a plucked string: its start, its tuning, the hum under it, and how it rings on after the recording ends. |

(Phazite Grand Piano, in `piano/`, is made in a way of its own, as the [main README](../../README.md) says. The packs of sounds and loops are made by [tools/packs](../packs/README.md), whose Python packages these tools use too.)

## Making a pack

`make.py` needs Python 3.12 or newer with three packages; `check.py` needs Python alone.

1. Once: `python -m venv <a folder outside this repository>`, then that folder's `pip install -r tools/packs/requirements.txt`.
2. `python tools/instruments/make.py basses <sources> <out>`: the recordings are downloaded into `<sources>`, and the pack is then in `<out>/Phazite Basses`. Both are folders outside this repository. `--only "Upright/MF"` makes only the recordings with that in their names, and says what was measured of each.
3. Play it: drop an SFZ file from `<out>/Phazite Basses` on Phazite's Sampler.
4. `python tools/instruments/check.py basses --made "<out>/Phazite Basses"`, and commit `recipe.json` together with the SFZ files and the `sources.json` that `make.py` wrote beside it.

The same recipe always makes the same files. Once a recording has been used, `sources.json` holds its SHA-256, and `make.py` stops at a download that differs.

To release a pack, zip its folder with `phazite_soundkit --zip`, tag and publish it as the main README says for the piano (as `basses-v1`), and never replace a released zip.

## What a pack's instrument is like

- **In tune and even:** each recording is measured, and its region says how far to tune it and how loud to play it, so that every note at one velocity is as loud as the others. A bass is −16 LUFS at velocity 100, as Phazite's own presets are.
- **Strengths by velocity:** velocity picks the recording that was plucked that hard, and `velocity` says how much of the loudness it moves besides.
- **Takes in turn:** a key that repeats plays its recordings one after the other.
- **Ringing on:** a recording that its maker faded out gets its fade undone. From a moment on, each of its partials is held at the level it had there, a loop without a seam is made of that, and the sampler's envelope lets it fall as fast as the string did.
- **One channel:** a string that was recorded with one microphone is one channel, half as large, and the sampler plays it in the middle.

## Recipes

Times are in seconds, levels in decibels, notes as Phazite names them (C4 is middle C).

| Part | What it holds |
|---|---|
| `about` | What the file is. |
| `pack` | Its `name`, `version` and `date`. |
| `instruments` | One table for each SFZ file. |

An instrument's words:

| Word | What it is |
|---|---|
| `file`, `about`, `folder` | The SFZ file, what it says of itself, and the folder in `Samples/` that holds its recordings. |
| `source` | Where they come from: `title`, `author`, `url` (the folder people see) and `download` (where `make.py` gets them), both pinned to a commit, and `licenceEvidence`, what shows that they are CC0. |
| `take` | How the source names a file, with `{note}`, `{strength}` and `{take}` in it. |
| `spelled`, `octaves_up` | How it spells the twelve notes from C to B, and how many octaves higher it counts them (0). |
| `strengths` | From the softest: this pack's name for a strength, the source's, and the lowest velocity that plays it. |
| `takes` | How many times each note was recorded at each strength. |
| `notes`, `every`, `left_out` | The lowest and the highest recorded note, how many semitones lie between two (1), and notes that aren't used. The keys around one that is left out play its neighbours. |
| `keys` | The lowest and the highest key that plays. |
| `loudness`, `peak` | How loud a note is at velocity 127, in LUFS, and how many decibels over that its peaks may go. Higher peaks are turned down. |
| `velocity`, `release` | The SFZ file's `amp_veltrack`, and how long a note dies away when its key is let go. |
| `start` | How long before the pluck a recording begins (0: where the source's does), and how long it is faded in. |
| `rumble` | What lies under this many hertz is taken out. |
| `equalise` | Bands for some of the notes: from which `notes` to which, at which `strengths` (all of them), and the `bands`, each `[hertz, decibels, width]`, with `"low"` or `"high"` for a shelf. |
| `hum` | For the notes `from` this one up: what sounds beneath them, the body and the other strings, is at least this far `under` them as they start and gone after so many `seconds`. |
| `faded` | From when to when the source's maker faded the recordings out, in a straight line. |
| `ring` | How a note rings on: held at its level `from` this moment, with a loop that ends at `end` or a little before, lasts from `shortest` to `longest`, and fades into its start over `cross`. |
| `processing` | What `sources.json` says was done to each recording. |
