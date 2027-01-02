# Phazite Sounds

Free sounds for [Phazite](https://github.com/august-byrne/Phazite), the open-source DAW: 122 drums, loops, 808s, effects and other sounds, about 32 MB of 44.1 kHz FLAC. Phazite offers to download them the first time it opens. Later, they are in **Help > Phazite Sounds**, and in the browser's **Phazite Sounds** folder. Without a connection, download the zip from [Releases](https://github.com/august-byrne/phazite-sounds/releases) on another computer, and install it in Phazite with **Install from a File...** in that same window.

## Use them in anything

Every sound is dedicated to the public domain under [CC0 1.0 Universal](LICENSE.txt). You can use them in any song, sell what you make with them, and change them, without asking or giving credit.

They are separate from Phazite's code, which is under the AGPL-3.0-or-later, and are downloaded separately. The AGPL's terms don't extend to them, or to what you make with them.

## Where they come from

The pack holds CC0 sounds only, from two kinds of source.

**Recordings whose makers dedicate them to CC0:**
- [Virtuosity Drums](https://versilian-studios.com/), by Versilian Studios: a drum kit and hand percussion, each hit recorded by several microphones at many strengths. The drum kit here, most of the percussion and nearly every loop on real drums are mixed from them;
- the [Versilian Community Sample Library](https://github.com/sgossner/VCSL), by Versilian Studios: claps, a cajon, a darbuka, a frame drum, gongs, wind chimes and more;
- a [breakbeat](https://archive.org/details/108_bpm_breakbeat_to_use) at 108 BPM that EatMe recorded and put in the public domain;
- a few sounds of the first version of this pack, which its own [sources.json](https://github.com/august-byrne/phazite-sounds/blob/v1/pack/sources.json) traces to body_percussion, from sfzinstruments, and to Kenney.

Credit isn't required, but they deserve it.

**Phazite's own:** 808s, risers, impacts and other effects that Phazite's `phazite_soundkit` synthesizes, the drum machines' drums it takes from Phazite's drum sampler, and the patterns of the loops. Their contributors dedicate them to the public domain under CC0 1.0.

All of them go through Phazite's own effects, as a mix does.

[pack/sources.json](pack/sources.json) records how each sound was made. For a recording, it gives its title and author, a link to the download it was taken from, what says it is CC0, the download's SHA-256, and what was done to it.

## What is here

- `recipes.json`: how each sound is made (see [Recipes](#recipes)).
- `pack/`: the pack as it ships, without its sounds: `sources.json`, which `phazite_soundkit` writes, and `README.txt` and `LICENSE.txt`, written by hand. The sounds are rendered here and go out in the release's zip; git would keep every version of them for good.
- `piano/`: Phazite Grand Piano, a pack of its own: its `Grand Piano.sfz`, `README.txt`, `LICENSE.txt` and `sources.json` as they ship, and `recipe.json`, which names the source's archive and each recording taken from it (see [The Grand Piano](#the-grand-piano)). Its recordings aren't committed.
- `tools/download-sources.sh`: downloads the recordings the recipes take, and the piano's source, from the addresses they name; `tools/list-sources.pl` reads those out of `recipes.json` for it.
- `tools/make-sfz.pl`, `tools/make-sources.pl`: write the piano's SFZ and `sources.json` from its source.
- `tools/check-pack.ps1`: checks that `sources.json` lists every sound as CC0 (or, outside Phazite Sounds, in the public domain), with its sources, and that the sounds in `pack/` (or in another pack's folder) are those it lists. CI, which has no sounds, runs it with `-ListOnly` on every push.

Everything in this repository is CC0 1.0, as the sounds are: the recipes, the scripts and the texts.

## Making the pack

`phazite_soundkit` is part of Phazite's source (`tools/soundkit`), because it uses Phazite's build of JUCE.

1. In a clone of Phazite, build it: `cmake --preset windows-release`, then `cmake --build --preset windows-release --target phazite_soundkit`. It is then at `build/windows-release/phazite_soundkit_artefacts/Release/`.
2. Here, download the sources: `sh tools/download-sources.sh <a folder outside this repository>` (1.4 GB; it needs curl, unzip and Perl, which Git Bash has).
3. Render the pack: `phazite_soundkit recipes.json <that folder> pack`. It writes every sound and `pack/sources.json`, and names any sound file in `pack/` that the recipes no longer make, for you to delete. `phazite_soundkit --only <text> recipes.json <that folder> <another folder>` renders only the sounds whose file has the text in it, to try them out.
4. `phazite_soundkit --info pack` prints each sound's length, channels, peak and RMS level, and spectral centroid. Listen to every sound you changed.
5. Check the pack: `powershell -NoProfile -ExecutionPolicy Bypass -File tools\check-pack.ps1` on Windows, or `pwsh tools/check-pack.ps1`.

The same recipe always makes the same file: every random choice, the dither included, is seeded, and the dither's seed comes from the sound's path, so adding or moving other sounds changes nothing else. Phazite's `windows-debug` and `windows-release` builds render the same files. Another compiler's maths library (GCC's, on Linux) can change the last bit of some samples, which no one can hear but which changes the files.

## Recipes

`recipes.json` has five parts, after an `about` that says what it is. `phazite_soundkit` stops at a name it doesn't know, so a misspelt one can't go unnoticed.

Every recording (its hardest hit), drum and layer peaks at 0 dB before its own `level`, in decibels, and a `sound` of the pack at its -1 dB; so the level says how loud its peak is in the mix.

- **`pack`**: the pack's `name`, its `version` and its `date` (`2026-12-25`), which the zip gives every file.
- **`collections`**: where recordings are taken from, by a short name, which is also their folder among the downloaded sources. Each has a `title`, an `author`, `licenceEvidence` (what says the files are CC0) and a `url`: where its files are, pinned to a commit, a file's path there being added to it; or, with an `archive` (its SHA-256), the one download that holds them all. `names` gives a file a shorter name here than its own, where that is too long for a path.
- **`recordings`**: drums recorded by several microphones, by name. Not in the pack themselves: sounds and loops are made of them.
  - `collection`, and `microphones`: each one's file, `{hit}` standing for the hit's name, with its level in decibels.
  - `hits`: the hits' names by strength, from soft to hard; several in a list are takes of the same strength.
  - Optional: `room`, more `microphones` with `effects` and a `level` of their own, set against the peak of the others (squashed, say, until the room breathes); `semitones`; `seconds`, how long a hit may ring; `effects`.
- **`sounds`**: the one-shots. Each has a `file`, its path in the pack, and `layers`, which are mixed. Optional: `effects` over the mix; `description`, of whatever is synthesized (required then); `bpm`, for effects that keep time; `shape`: `maxSeconds` (as long as it rings, down to -60 dB), `fadeOutSeconds` (0.01), `fadeInSeconds`, `startDecibels` (-40: where it starts, under its peak), `reverse` and `keepLength` (as long as its layers are, whatever rings on in the effects: a riser of so many bars, which `maxSeconds` and `startDecibels` then can't cut); or, for a texture that repeats without a seam, `loops`: `seconds` and `crossfadeSeconds`. Every sound is normalized to -1 dBFS. A layer is one of:
  - `recording` and its `hit`;
  - `take`, a file of a `collection`;
  - `synth`, a sound made from numbers (types below);
  - `drum`, a sound of Phazite's drum sampler, by its name.

  Any layer can have a `level` in decibels, a `pan` (-1 to 1), and be `late` (milliseconds); `start` further in, last so many `seconds`, be `reverse`d or tuned by `semitones`; `pulse` (`from` and `to`, how many times a beat it is chopped, and a `depth`); and have `effects` of its own.
- **`loops`**: each has a `file`, a `bpm` and a whole number of `bars`, and either a recorded `take` of a `collection`, cut to exactly its bars, or `parts` that are played. Optional: `effects` over it all; `swing`, how late every second 16th note comes, in 16th notes; `loose`, how many milliseconds a hit may fall from its place (it is then up to a decibel louder or softer, too). A part plays a `recording`, a `sound` of the pack (its `file`) or a `drum`, with:
  - `hits`: a line for each bar, or fewer that repeat. A digit from 1 to 9 is a hit that hard, `.` is none; `|` only makes the line easier to read. A bar has 16 steps, or as many as `steps` says (12 for triplets, 32 for rolls). A recorded drum plays the strength nearest to the hit's, and never the same take twice in a row.
  - `level` in decibels. Optional: `pan`, `late` (milliseconds), `range` (21: how many decibels a 1 is under a 9), `choke` (parts with the same number cut each other off, as open and closed hats do; two hits on one step sound together), and `effects`.

**An effect** is one of Phazite's own: its `device`, by the folder of its presets (`EQ`, `Compressor`, `Saturator`, `Limiter`, `Reverb`, `Age`, `Stereo`, `Filter`, `Motion`, `Multiband`, `Delay`), and its parameters, named as in a preset's file. Those left out are at their defaults.

The synth types, and the numbers each takes:

| `type` | What it makes, and its numbers |
|---|---|
| `kick`, `snare`, `clap`, `hat` | Drum machines' voices. Their numbers are those of `KickShape`, `SnareShape`, `ClapShape` and `HatShape` in Phazite's [`DrumSynthesis.h`](https://github.com/august-byrne/Phazite/blob/main/src/devices/drums/DrumSynthesis.h), by the same names. Kicks are 808s too. |
| `cowbell` | The 808's. No numbers. |
| `sine` | A sine that may fall: `fromHz`, `toHz`, `seconds`, `glideSeconds`, `fadeSeconds`, `drive`. |
| `sweep` | Noise through filters that move: `bars` and `bpm` (its length), `fromHz` and `toHz` (its low-pass), `lowFromHz` and `lowToHz` (its high-pass), `resonance`, `seed`, and a `course` of `rise`, `fall` or `swell`. |
| `saws` | A stack of saws that glides: `bars`, `bpm`, `fromHz` and `toHz`, `voices`, `cents` (how far out of tune), `chord` (semitones over the glide's note), `darkHz` and `brightHz` (its low-pass, from start to end) and a `course`. |
| `burst` | Noise that dies away: `seconds`, `fadeSeconds`, `fromHz` and `toHz` (its low-pass), `lowHz` (its high-pass), `seed`. |
| `silence` | `seconds` of it, for an effect's own noise to play over: a record's crackle. |

## Adding or changing sounds

Only CC0 sounds go in the pack. A third-party sound qualifies when its licence file or source page says CC0 and its description shows no material from anyone else. That rules out sampled records (the Amen break), drum machines' built-in recorded sounds (such as the TR-909's cymbals) and presets of commercial instruments. Synthesized imitations of drum machines are fine; names like "808" describe a style, but never use a maker's name.

Other licences don't qualify:
- CC BY and CC BY-SA: their conditions would follow the sounds into every song made with them.
- GPL, NC and ND licences.
- "Royalty-free" sample licences, which forbid passing the sounds on.

To add a sound, add its collection (pinned to a commit, or an archive with its SHA-256) and its recipe to `recipes.json`. Name it by what it is first ("Kick Punchy"). A loop's name says its tempo ("House 124 BPM"), and the loop lasts whole bars at that tempo, so that it previews and plays in time. Then make the pack again (above) and commit the recipe with `pack/sources.json`.

## Releasing a version

Phazite downloads one version of the pack, pinned by its address, size and SHA-256.

1. Raise `version` and set `date` in `recipes.json`, render the pack, check it, and commit.
2. Zip it: `phazite_soundkit --zip pack Phazite-Sounds-<version>.zip`. It prints the zip's size and SHA-256. The same pack always makes the same zip.
3. Tag the commit `v<version>`, and publish a GitHub release of that tag with the zip attached. Never replace a released zip: the Phazite versions that pin it would refuse it.
4. In Phazite, pin the new zip's address, size and SHA-256 in `SoundPack::getPinnedRelease()` (`src/services/SoundPack.cpp`).

## The Grand Piano

Phazite Grand Piano is a pack of its own, downloaded when the user picks Phazite's preset Grand Piano or asks for it in
Help > Phazite Sounds: a grand piano, Steinway samples that Akai released into the public domain, as the Splendid
Grand Piano (by kinwie, with string resonance by Peter Eastman) maps it, in Phazite's own SFZ (`piano/`). Its
recordings are committed nowhere: `piano/recipe.json` names the source's archive and every file taken.

1. Download the source: `sh tools/download-sources.sh <an empty folder outside this repository>`; it checks the
   archive's SHA-256.
2. Make the pack into a folder outside the repository, `<out>/Phazite Grand Piano/`: copy `piano/README.txt`,
   `piano/LICENSE.txt`, `piano/Grand Piano.sfz` and `piano/sources.json` there, and every file `piano/recipe.json`
   lists under "taken" from the archive's folder into its `Samples/`, unchanged (each must match its SHA-256).
   If the mapping changes, `perl tools/make-sfz.pl` and `perl tools/make-sources.pl` write the SFZ and `sources.json`
   again from the source (each prints its usage), and the pack's version goes up.
3. Check it: `tools\check-pack.ps1 "<out>\Phazite Grand Piano"`.
4. Zip it: `phazite_soundkit --zip "<out>/Phazite Grand Piano" Phazite-Grand-Piano-<version>.zip`. It prints the
   zip's size and SHA-256; the same pack always makes the same zip.
5. Tag the commit `grand-piano-v<version>` and publish a GitHub release of that tag with the zip attached. Never
   replace a released zip.
6. In Phazite, pin the zip's address, size and SHA-256 in `SoundPack::getGrandPianoRelease()`
   (`src/services/SoundPack.cpp`).

## The other packs

`styles/` has a pack for each of many styles of music, `shared/` has packs that fit them all, and `basses/`, `drum-kits/` and `guitars/` are instruments for Phazite's Sampler. Each is downloaded alone, as the piano is. A pack's folder holds its recipe, its `sources.json`, and the `README.txt` and `LICENSE.txt` that go with it, and none of its sounds. [styles/README.md](styles/README.md) lists the packs of sounds. [tools/packs](tools/packs/README.md) makes those, and [tools/instruments](tools/instruments/README.md) the instruments.

GitHub makes the packs that are released, so nobody has to upload them:

1. If a pack is out already, raise `version` and set `date` in its recipe, make it again and listen to what changed. Commit, and bring the commit to `main`.
2. On GitHub, open **Actions > Make packs > Run workflow**. Name the packs' folders (`styles/house basses`, or `all`), turn on the draft releases, and run it on `main`. It downloads their recordings, makes each pack, checks that it is the one that is committed, and makes a draft release of it with its zip.
3. Only people who can write to this repository see a draft. Listen to its zip, change its words if you like, and publish it. GitHub then tags the commit that the pack was made from, as in `house-v1` or `basses-v1`. Never replace a released zip.
4. In Phazite, put the release into the pack's entry in `resources/catalogue/catalogue.json`: its `version`, its zip's `url`, `size` and `sha256`, which its page says, and the numbers in its sentence. Phazite then offers it under **Get More Sound Packs...**, and as an update to whoever has the pack.

`tools/release.py` zips a pack, writes its release's page and makes the drafts. The same pack always makes the same zip.

## Committing

The repository is public, and a commit stays in its history even after a later one deletes a file. Turn on the git hooks once per clone with `git config core.hooksPath .githooks`. They need [gitleaks](https://github.com/gitleaks/gitleaks) 8.19 or newer (Phazite's `tools\setup-windows.cmd` installs it on Windows). Before every commit and push they check that the commit email is a GitHub noreply address, that no file is larger than 5 MiB, that there is no trailing whitespace or leftover conflict marker, and that gitleaks finds no secrets.
