# Packs by style

Phazite Sounds, in `pack/`, is a small starter pack for every kind of music. Each folder here is a pack of its own for one style, downloaded alone, so that people get the sounds they want and no others. `shared/` has packs that fit every style.

A folder holds what makes a pack and says where it comes from, and no sounds: `recipes.json` (how each sound is made), `sources.json` (the CC0 recordings behind each, which the renderer writes), and the `README.txt` and `LICENSE.txt` that go with the pack. Its `STYLES.md`, which stays here, says how the songs of each style in the pack are put together: tempo, drums with their patterns, bass, chords, voices, instruments and form, where that was read, and which loops and sounds of the pack follow it. Read it before you change a pack, and change it with the pack. [tools/packs](../tools/packs/README.md) makes the packs and explains the recipes.

| Pack | Folder | Sounds | State |
|---|---|---|---|
| Phazite Cinematic | `styles/cinematic` | 276 | Made, not released |
| Phazite Retrowave | `styles/retrowave` | 189 | Made, not released |
| Phazite Latin and Afro | `styles/latin-afro` | 383 | Made, not released |
| Phazite Techno | `styles/techno` | 240 | Made, not released |
| Phazite DnB | `styles/drum-and-bass` | 275 | Made, not released |
| Phazite Textures | `shared/textures` | 156 | Made, not released |
| Phazite House | `styles/house` | 410 | Made, not released |
| Phazite Hip-Hop | `styles/hip-hop` | 349 | Made, not released |
| Phazite Trap | `styles/trap` | 287 | Made, not released |
| Phazite Live Band | `styles/live-band` | 448 | Made, not released |
| Phazite Dubstep | `styles/dubstep` | 297 | Made, not released |
| Phazite Trance | `styles/trance` | 308 | Made, not released |
| Phazite Future | `styles/future-bass` | 333 | Made, not released |
| Phazite RnB | `styles/rnb` | 427 | Made, not released |

Phazite House holds its relatives too: UK garage, bass house, G-house and UK bass.

## Folders

Every style has the same folders, so that people find a sound in the same place in each:

| Folder | What it holds |
|---|---|
| `Drums/Kicks`, `Snares`, `Claps`, `Hats`, `Cymbals`, `Percussion` | Drum hits. Toms go with the percussion. |
| `Bass` | Bass notes to play in a sampler |
| `Chords` | Chords and stabs |
| `Vocals` | Voices: held notes, short ones, choirs and shouts |
| `FX` | Risers, impacts, whooshes, sirens |
| `Textures` | Drones and noises that loop without a seam |
| `Loops/Drums`, `Bass`, `Chords`, `Melody` | Loops of whole bars. Bass, chords and melody have a MIDI file each. An arpeggio and a synth's lead go with the melodies. |

Phazite Textures has its own: `Textures/` for sounds that run on (`Weather`, `Water`, `Nature`, `Places`, `Machines`), and `Foley/` for short ones (`Steps`, `Doors`, `Desk`, `Kitchen`, `Clothes`, `Workshop`).

A style's beats come as three loops: all of the beat, a light one without its low drums, and a fill. Its music comes in sets whose bass, chords and melody fit together. A beat and a set with the same name go together too.

No sound of a pack is only another of its sounds cut, repeated, reversed, pitched or put through an effect: whoever has the pack can do that. What stays is a sound with a recording or a synth of its own, several struck at once as one new hit, and the few that a style is known for, such as the wobbles of dubstep.

## Names

Phazite's browser sorts sounds by the words in their names and folders, so a name says what a sound is, and nothing that it isn't. `tools/packs/check.py` checks these rules.

- A one-shot: what it is, the style, what sets it apart, and the note or chord it is tuned to, if any. "Kick Cinematic Deep", "Bass Cinematic Growl D1", "Chord Cinematic Strings Dm". One that keeps a tempo tells it before its note: "Bass Dubstep Wobble Triplet 140 BPM F1".
- A loop: the style, its beat or set, what it is, its tempo, and its key if it has notes. "Cinematic War Percussion Fill 120 BPM", "Cinematic Shadow Bass 100 BPM Cm".
- A melody that a synth plays is a "Lead", as Phazite lists that word with the synths. "Melody" says nothing to it, and is for every other instrument.
- A sound of Phazite Textures has no style in its name: "Rain Window", "Door Creak Long".
- A few sounds of one kind are numbered (1, 2), never lettered: an A or a B at the end would be read as a note.
- A word that means another kind of sound to Phazite stays out. "Metal", "Wood", "Glass" and "Door" make a sound foley, "Bell", "Pad" and "Organ" a synth, "Ride" and "Crash" a cymbal, "Break" a loop.
- Names have letters, digits, spaces and `# ( ) ' & -` only, as some computers refuse others. No maker's name or trademark goes in them.
- A style's word is short: "DnB" for Drum and Bass, "RnB" for R&B and neo-soul. Phazite Latin and Afro is two styles in one pack, so it has a word for each: "Latin" and "Afro". In Phazite House, the sounds of UK garage say "UKG", those of G-house "G House", those of UK bass "UK", and all others "House".
- Phazite reads a pack's name too, as it is the folder that the sounds are in. "Phazite Drum and Bass" and "Phazite Future Bass" would make a bass of every kick in them, and "Phazite Synthwave" a synth, so those three are Phazite DnB, Phazite Future and Phazite Retrowave. "DnB" and "RnB" are never the last word of a name, where they would be read as the note B.
