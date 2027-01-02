# SPDX-License-Identifier: CC0-1.0
"""Checks the packs in styles/ and shared/ before they are committed (.github/workflows/check-packs.yml runs it on
every push), with Python alone and without any recording:

    python tools/packs/check.py [<a pack's folder> ...]

 - recipes.json can be read, and every name in it is one that render.py knows;
 - every sound's name says what its folder holds and nothing else, fits every computer, and tells a loop's tempo;
 - sources.json is the one that these recipes make: every sound, with every recording it is made from, each as CC0 1.0
   with a title, an author, an https link, the evidence of its licence and the downloaded file's SHA-256;
 - README.txt and the CC0 legal code go with the pack, and no sound is committed;
 - styles/README.md lists every pack, with as many sounds as it has.
"""
import json
import re
import sys
from pathlib import Path

import recipes

REPOSITORY = Path(__file__).resolve().parents[2]
PLACES = ("styles", "shared")
SOUNDS = (".flac", ".wav", ".ogg", ".mp3", ".aif", ".aiff", ".m4a", ".opus", ".mid")

# The words by which Phazite sorts sounds into kinds (styles/README.md, "Names"; in Phazite, src/services/LibraryTags.cpp),
# and the kinds that a sound of each folder may be. A folder that isn't here may hold any.
WORDS = {
    "Kick": "kick kik bd bassdrum", "Snare": "snare snr sd", "Clap": "clap handclap", "Hat": "hat hihat hh hho hhc",
    "Cymbal": "cymbal crash ride china splash", "Tom": "tom floortom",
    "Percussion": "perc percussion shaker shake tamb tambourine conga bongo cowbell rim rimshot snap clave woodblock triangle guiro cabasa timbale agogo tabla",
    "Bass": "bass sub reese", "FX": "fx sfx riser uplifter downlifter impact sweep whoosh swoosh noise transition",
    "Foley": "foley footstep paper cloth glass metal wood door", "Vocal": "vocal vox voice choir acapella adlib chant",
    "Synth": "synth lead pad chord keys piano pluck arp bell organ stab",
}
KINDS = {
    "Drums/Kicks": {"Kick"}, "Drums/Snares": {"Snare"}, "Drums/Claps": {"Clap"}, "Drums/Hats": {"Hat"}, "Drums/Cymbals": {"Cymbal"},
    "Drums/Percussion": {"Percussion", "Tom"}, "Bass": {"Bass", "Synth"}, "Chords": {"Synth"}, "Vocals": {"Vocal"}, "FX": {"FX", "Cymbal"},
    "Textures": {"Synth"}, "Loops/Drums": {"Percussion"}, "Loops/Bass": {"Bass"}, "Loops/Chords": {"Synth"}, "Loops/Melody": {"Synth"},
    **{f"Textures/{group}": set() for group in ("Weather", "Water", "Nature", "Places", "Machines")},
    **{f"Foley/{group}": {"Foley"} for group in ("Steps", "Doors", "Desk", "Kitchen", "Clothes", "Workshop")},
}


def kinds(name):
    """What Phazite takes a sound for by its name."""
    every = {form for words in WORDS.values() for word in words.split() for form in (word, word + "s")}
    found, parts = set(), [part.lower() for part in re.findall(r"[A-Z]?[a-z]+|[A-Z]+|\d+", name)]
    for kind, words in WORDS.items():
        for word in words.split():
            if any(part in (word, word + "s") or (len(word) >= 4 and part.startswith(word) and part not in every) for part in parts):
                found.add(kind)
    return found


def look_at_names(pack):
    for sound in pack.sounds:
        folder, _, name = sound["file"].rpartition("/")
        if not re.fullmatch(r"[A-Za-z0-9#()'& -]+(/[A-Za-z0-9#()'& -]+)*", sound["file"]) or "  " in sound["file"] or name != name.strip():
            yield f"{sound['file']}: a name holds letters, digits, single spaces and # ( ) ' & - only"
        if len(sound["file"]) > 90:
            yield f"{sound['file']}: too long a name for some computers' folders"
        wrong = kinds(name) - KINDS.get(folder, set(WORDS))
        if wrong:
            yield f"{sound['file']}: Phazite would take it for {' and '.join(sorted(wrong))}, which its folder doesn't hold"
        if "bpm" in sound and f"{sound['bpm']} BPM" not in name:
            yield f"{sound['file']}: the name of a loop, or of a sound that keeps a tempo, tells it"


def look_at_sources(pack):
    """What is wrong in sources.json, which render.py writes."""
    try:
        listed = json.loads((pack.folder / "sources.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        yield f"sources.json: {error}: make the pack with render.py"
        return
    for key in ("name", "version", "date"):
        if listed.get("pack" if key == "name" else key) != pack.pack[key]:
            yield f"sources.json has another {key} than recipes.json: make the pack again"
    if [sound.get("file") for sound in listed["sounds"]] != [sound["file"] + ".flac" for sound in pack.sounds]:
        yield "sources.json lists other sounds than recipes.json: make the pack again"
        return
    for entry, sound in zip(listed["sounds"], pack.sounds):
        name, sources = sound["file"], [source for _, source in pack.sources(sound)]  # An instrument pack's with their SHA-256
        if entry.get("licence") != "CC0-1.0":
            yield f"{name}: isn't listed as CC0-1.0"
        if [{"sha256": source.get("sha256"), **right} for source, right in zip(entry["sources"], sources)] != entry["sources"] or len(sources) != len(entry["sources"]):
            yield f"{name}: sources.json names other recordings than recipes.json: make the pack again"
        for source in entry["sources"]:
            if not re.fullmatch(r"[0-9a-f]{64}", source.get("sha256", "")):
                yield f"{name}: {source['title']} needs the SHA-256 of the downloaded file"


def look_at_collections(pack):
    for name, about in pack.collections.items():
        for key in ("url", "download"):
            if not re.fullmatch(r"https://\S+", about[key]):
                yield f"collections: {name}: \"{key}\" must be an https address"
        if "CC0" not in about["licenceEvidence"]:
            yield f"collections: {name}: \"licenceEvidence\" must say what shows that it is CC0"
        if not any(pack.place(take)[0] == name for take in pack.all_takes()):
            yield f"collections: {name}: no sound uses it"


def look_at_files(folder):
    for name in ("README.txt", "LICENSE.txt"):
        if not (folder / name).is_file():
            yield f"{name} is missing"
    if (folder / "LICENSE.txt").is_file() and (folder / "LICENSE.txt").read_text(encoding="utf-8") != (REPOSITORY / "LICENSE.txt").read_text(encoding="utf-8"):
        yield "LICENSE.txt isn't the repository's CC0 1.0 Universal legal code"
    for path in folder.rglob("*"):
        if path.suffix.lower() in SOUNDS:
            yield f"{path.relative_to(folder)}: sounds aren't committed: make the pack into a folder outside the repository"


def look_at_list(text, packs):
    """What is wrong in the list of packs in styles/README.md."""
    listed = {folder: (name, int(sounds)) for name, folder, sounds in re.findall(r"^\| (Phazite [^|]+) \| `([^`]+)` \| (\d+) \|$", text, re.M)}
    right = {pack.folder.resolve().relative_to(REPOSITORY).as_posix(): (pack.pack["name"], len(pack.sounds)) for pack in packs}
    for folder, (name, sounds) in right.items():
        if listed.get(folder) != (name, sounds):
            yield f"styles/README.md: the list of packs needs the line | {name} | `{folder}` | {sounds} |"
    for folder in listed.keys() - right.keys():
        yield f"styles/README.md: there is no pack in {folder}"


def main():
    folders = [Path(name) for name in sys.argv[1:]] or sorted(file.parent for place in PLACES for file in (REPOSITORY / place).rglob("recipes.json"))
    problems, packs = [] if folders else ["There is no pack in " + " or ".join(PLACES)], []
    for folder in folders:
        try:
            packs.append(pack := recipes.Pack(folder))
            found = [*look_at_names(pack), *look_at_collections(pack), *look_at_sources(pack), *look_at_files(folder)]
        except recipes.Mistake as mistake:
            found = [str(mistake)]
        problems += [f"{folder.name}: {problem}" for problem in found]
        if not found:
            print(f"{pack.pack['name']}: {len(pack.sounds)} sounds from {len(pack.all_takes())} recordings, every one CC0 and listed with where it came from.")
    if len(packs) == len(folders) and not sys.argv[1:]:
        problems += look_at_list((REPOSITORY / "styles" / "README.md").read_text(encoding="utf-8"), packs)
    if problems:
        sys.exit("\n".join(problems))


if __name__ == "__main__":
    main()
