# SPDX-License-Identifier: CC0-1.0
"""Checks the instrument packs before they are committed (.github/workflows/check-packs.yml runs it on every push), with
Python alone and without any recording:

    python tools/instruments/check.py [<a pack's folder> ...] [--made <the folder that make.py made>]

 - recipe.json can be read, and says nothing that make.py doesn't know;
 - each SFZ file is written in the words that Phazite's Sampler reads, within their ranges, and gives every key at every
   velocity one recording for each turn, near its own pitch, or two where the recipe has two play at once; or on a drum's
   key its drum, which cuts off what the recipe says; and every recording of the recipe plays somewhere;
 - sources.json is the one that this recipe makes: every recording, each as CC0 1.0 with a title, an author, an https
   link, the evidence of its licence and the downloaded file's SHA-256;
 - README.txt names each source and lists each drum kit's keys, the CC0 legal code goes with the pack, and no recording is
   committed.

With --made, it looks at a pack that was made too: that every file of the pack is in it and nothing else, each a FLAC
file at 44.1 kHz and 16 bits, with as many channels as its recipe says, that is long enough for its loop and no larger
than 5 MiB.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

import instruments

REPOSITORY = Path(__file__).resolve().parents[2]
PACKS = ("basses", "drum-kits", "guitars")  # Phazite Grand Piano, in piano/, is made in a way of its own
SOUNDS = (".flac", ".wav", ".ogg", ".mp3", ".aif", ".aiff", ".m4a", ".opus")
LARGEST = 5 * 1024 * 1024  # As tools/check-pack.ps1 has it
RATE, BITS = 44100, 16

# What make.py writes, and the range in which Phazite's Sampler takes it (in Phazite, src/model/devices/Sfz.cpp).
RANGES = {
    "key": (0, 127), "lokey": (0, 127), "hikey": (0, 127), "pitch_keycenter": (0, 127), "lovel": (1, 127), "hivel": (1, 127),
    "seq_length": (1, 100), "seq_position": (1, 100), "tune": (-100, 100), "volume": (-144, 24), "amp_veltrack": (0, 100),
    "ampeg_hold": (0, 100), "ampeg_decay": (0, 100), "ampeg_sustain": (0, 100), "ampeg_release": (0, 100),
    "loop_start": (0, 1 << 31), "loop_end": (1, 1 << 31), "pan": (-100, 100), "group": (1, 100), "off_by": (1, 100),
}
WORDS = {"default_path", "sample", "loop_mode"}
# Where a source's recordings are: a repository at one of its commits, or a folder of it, or a zip in one of its releases
AT_A_COMMIT = r"https://[\w.]+/([\w.-]+/[\w.-]+)/(?:blob/)?([0-9a-f]{40})/(?:\S+/)?"
IN_A_RELEASE = r"https://[\w.]+/([\w.-]+/[\w.-]+)/releases/(?:tag|download)/([\w.-]+)(?:/[\w.-]+\.zip)?"
FURTHEST = 7  # How many semitones from its own pitch a recording may play, before it sounds like another instrument


def regions(text):
    """An SFZ file's regions, each with what its group and the whole file say too; raises ValueError at what it doesn't know."""
    whole, group, one, found = {}, {}, None, []
    for line in text.split("\n"):
        line = line.split("//", 1)[0].strip()
        for part in re.split(r"(?=<\w+>)", line):
            if header := re.match(r"<(\w+)>", part):
                part = part[header.end():]
                if header[1] == "region":
                    one = {**whole, **group}
                    found.append(one)
                elif header[1] == "group":
                    group = one = {}
                elif header[1] in ("control", "global"):
                    one = whole
                else:
                    raise ValueError(f"<{header[1]}>")
            for word, value in re.findall(r"(\w+)=(.*?)(?=\s+\w+=|$)", part.strip()):
                if word in RANGES:
                    value = float(value)
                    if not RANGES[word][0] <= value <= RANGES[word][1]:
                        raise ValueError(f"{word}={value:g}")
                elif word not in WORDS:
                    raise ValueError(word)
                one[word] = value
    return found


def look_at_sfz(pack, number, text):
    """What is wrong in an instrument's SFZ file."""
    one = pack.instruments[number]
    try:
        found = regions(text)
    except ValueError as error:
        yield f"{one['file']}: Phazite's Sampler wouldn't read {error} as make.py means it"
        return
    recordings = {pack.file(recording): recording for recording in pack.plays(number)}
    yield from (look_at_drums if isinstance(pack, instruments.Kits) else look_at_notes)(pack, number, one, found, recordings)


def look_at_notes(pack, number, one, found, recordings):
    """What is wrong in the SFZ file of an instrument whose notes were recorded."""
    plays, times, sides = collections.defaultdict(list), collections.Counter(), one.get("sides", False)
    for region in found:
        file = region.get("default_path", "") + region.get("sample", "")
        if file not in recordings:
            yield f"{one['file']}: plays {file}, which recipe.json doesn't make"
            continue
        times[file] += 1
        note = recordings[file].note
        low, high = region.get("key", region.get("lokey", 0)), region.get("key", region.get("hikey", 127))
        if region.get("pitch_keycenter", region.get("key")) != note:
            yield f"{one['file']}: {file} plays at another pitch than it has"
        if region.get("pan", 0) not in ((-100, 100) if sides else (0,)):
            yield f"{one['file']}: {file} plays on another side than recipe.json says"
        if max(abs(low - note), abs(high - note)) > FURTHEST:
            yield f"{one['file']}: {file} plays more than {FURTHEST} semitones from its own pitch"
        if region.get("loop_mode") == "loop_continuous" and not 0 < region.get("loop_start", 0) < region.get("loop_end", 0):
            yield f"{one['file']}: {file} rings on without a loop"
        for key in range(int(low), int(high) + 1):
            for velocity in range(int(region["lovel"]), int(region["hivel"]) + 1):
                plays[(key, velocity, int(region["seq_position"]))].append((region.get("pan", 0), file))
    first, last = map(instruments.key, one["keys"])
    turns = one["takes"] * (3 if one.get("neighbours") else 1)
    wanted = {(key, velocity, turn) for key in range(first, last + 1) for velocity in range(1, 128) for turn in range(1, turns + 1)}
    if silent := wanted - set(plays):
        key, velocity, turn = min(silent)
        yield f"{one['file']}: nothing plays {instruments.name(key)} at velocity {velocity} on turn {turn}, nor {len(silent) - 1} others"
    if twice := [place for place, voices in plays.items() if len(voices) > (2 if sides else 1) or place not in wanted]:
        key, velocity, turn = min(twice)
        yield f"{one['file']}: more than one recording, or one it shouldn't have, plays {instruments.name(key)} at velocity {velocity} on turn {turn}"
    if sides and (alone := [place for place, voices in plays.items() if any(len(set(what)) != 2 for what in zip(*voices))]):
        key, velocity, turn = min(alone)
        yield f"{one['file']}: {instruments.name(key)} at velocity {velocity} on turn {turn} needs two recordings, one on each side"
    if any(region.get("seq_length") != turns for region in found):
        yield f"{one['file']}: each key takes {turns} turns"
    if unheard := [file for file in recordings if not times[file]]:
        yield f"{one['file']}: never plays {unheard[0]}, nor {len(unheard) - 1} others"


def look_at_drums(pack, number, one, found, recordings):
    """What is wrong in a drum kit's SFZ file."""
    keys = {int(key): ((kit, drum), how) for kit, drum, played in pack.on_keys(number) for key, how in played.items()}
    turns = {which: pack.turns(*which) for which, _ in keys.values()}
    plays, played = collections.Counter(), collections.Counter()
    for region in found:
        file, key = region.get("default_path", "") + region.get("sample", ""), int(region.get("key", -1))
        if key not in keys or file not in recordings or (recordings[file].instrument, recordings[file].drum) != keys[key][0]:
            yield f"{one['file']}: key {key} plays {file}, which recipe.json doesn't say"
            continue
        which, how = keys[key]
        drum, turn = pack.drum(recordings[file]), int(region.get("seq_position", 1))
        if region.get("seq_length", 1) != len(turns[which]) or turn > len(turns[which]) or recordings[file] not in turns[which][turn - 1]:
            yield f"{one['file']}: {file} plays on another turn than its own"
        if round(100 * (key - region.get("pitch_keycenter", key)) + region.get("tune", 0)) != round(100 * how.get("tune", 0)):
            yield f"{one['file']}: key {key} plays {file} at another pitch than recipe.json says"
        if any(region.get(word, 0) != said for word, said in (("pan", how.get("pan", 0)), ("group", drum.get("group", 0)), ("off_by", drum.get("cut_by", 0)))):
            yield f"{one['file']}: key {key} stands elsewhere, or cuts off others, than recipe.json says"
        around = region.get("loop_mode") == "loop_continuous" and 0 < region.get("loop_start", 0) < region.get("loop_end", 0)
        if not (around if "roll" in drum else region.get("loop_mode") == "one_shot"):
            yield f"{one['file']}: {file} must {'go round' if 'roll' in drum else 'ring to its end'}"
        played[file] += 1
        for velocity in range(int(region.get("lovel", 1)), int(region.get("hivel", 127)) + 1):
            plays[(key, velocity, turn)] += 1
    wanted = {(key, velocity, turn) for key, (which, _) in keys.items() for velocity in range(1, 128) for turn in range(1, len(turns[which]) + 1)}
    if silent := wanted - set(plays):
        yield f"{one['file']}: nothing plays key {min(silent)[0]} at velocity {min(silent)[1]} on turn {min(silent)[2]}, nor {len(silent) - 1} others"
    if twice := [place for place, count in plays.items() if count > 1]:
        yield f"{one['file']}: more than one hit plays key {min(twice)[0]} at velocity {min(twice)[1]} on turn {min(twice)[2]}"
    if unheard := [file for file in recordings if not played[file]]:
        yield f"{one['file']}: never plays {unheard[0]}, nor {len(unheard) - 1} others"


def look_at_sources(pack):
    """What is wrong in sources.json, which make.py writes."""
    listed = json.loads((pack.folder / "sources.json").read_text(encoding="utf-8"))
    for word, value in (("pack", pack.pack["name"]), ("version", pack.pack["version"]), ("date", pack.pack["date"])):
        if listed.get(word) != value:
            yield f"sources.json has another {word} than recipe.json: make the pack again"
    named = lambda one, sources: (one["file"], [{word: source[word] for word in ("title", "author", "url")} for source in sources])
    if [named(one, one["sources"]) for one in listed["instruments"]] != [named(one, pack.used(number)) for number, one in enumerate(pack.instruments)]:
        yield "sources.json lists other instruments than recipe.json: make the pack again"
    recordings = pack.recordings()
    if [sound.get("file") for sound in listed["sounds"]] != [pack.file(recording) for recording in recordings]:
        yield "sources.json lists other recordings than recipe.json: make the pack again"
        return
    for sound, recording in zip(listed["sounds"], recordings):
        if sound.get("licence") != "CC0-1.0" or sound.get("made") != pack.made(recording):
            yield f"{sound['file']}: isn't listed as taken from CC0 recordings"
        if sound.get("processing") != pack.instrument(recording)["processing"]:
            yield f"{sound['file']}: sources.json says something else of how it was made than recipe.json: make the pack again"
        if [{word: value for word, value in source.items() if word != "sha256"} for source in sound["sources"]] != pack.sources(recording):
            yield f"{sound['file']}: sources.json names other recordings than recipe.json: make the pack again"
        if not all(re.fullmatch(r"[0-9a-f]{64}", source.get("sha256", "")) for source in sound["sources"]):
            yield f"{sound['file']}: needs the SHA-256 of each downloaded file"


def look_at_texts(pack):
    """What is wrong with the files that people read, and with what the recipe says of each source."""
    readme, licence = ((pack.folder / name).read_text(encoding="utf-8") for name in ("README.txt", "LICENSE.txt"))
    if not readme.startswith(f"{pack.pack['name']}\n"):
        yield "README.txt begins with the pack's name"
    if not licence.endswith((REPOSITORY / "LICENSE.txt").read_text(encoding="utf-8")):
        yield "LICENSE.txt ends with the CC0 1.0 Universal legal code, as the repository's own has it"
    for number, one in enumerate(pack.instruments):
        if one["file"] not in readme:
            yield f"README.txt doesn't say what {one['file']} is"
        for source in pack.used(number):
            yield from (f"{one['file']}: {problem}" for problem in look_at_source(source, readme, licence))
    if isinstance(pack, instruments.Kits):
        parts = dict(zip(*[iter(re.split(r"^(.+)\n-{3,}$", readme, flags=re.MULTILINE)[1:])] * 2))  # What each headline is over
        for one in pack.instruments:
            told = dict(re.findall(r"(?:^| )(\d+)  (\S+(?: \S+)*)", parts.get(one["file"], ""), re.MULTILINE))
            plays = {key: drum["name"] for drum in one["drums"] for key in drum["keys"]}
            if wrong := sorted((key for key in told.keys() | plays.keys() if told.get(key) != plays.get(key)), key=int):
                yield f"README.txt, under \"{one['file']}\", lists key {wrong[0]} as \"{told.get(wrong[0], 'nothing')}\", which plays {plays.get(wrong[0], 'nothing')}"


def look_at_source(source, *texts):
    """What is wrong with what the recipe says of a source, and whether each of the texts names it."""
    if "CC0" not in source["licenceEvidence"]:
        yield "\"licenceEvidence\" must say what shows that its recordings are CC0"
    for word in ("url", "download"):
        found = re.fullmatch(IN_A_RELEASE if "zip" in source else AT_A_COMMIT, source[word])
        if not found:
            yield f"\"{word}\" must be {'a release, or its zip,' if 'zip' in source else 'a folder'} at an https address, in a repository{'' if 'zip' in source else ' at one of its commits'}"
        elif any(part not in text for text in texts for part in found.groups()):
            yield f"README.txt and LICENSE.txt must name {found[1]} and its {'release' if 'zip' in source else 'commit'} {found[2]}"
    if not re.fullmatch(r"[0-9a-f]{64}", source.get("zip", "0" * 64)):
        yield "\"zip\" must be the SHA-256 of the zip that has its recordings"


def look_at_committed(pack):
    for path in pack.folder.rglob("*"):
        if path.suffix.lower() in SOUNDS:
            yield f"{path.relative_to(pack.folder)}: recordings aren't committed: make the pack into a folder outside the repository"


def flac(path):
    """A FLAC file's rate, channels, bits and length in samples, from its first block."""
    with path.open("rb") as file:
        head = file.read(26)
    if head[:4] != b"fLaC" or head[4] & 127 != 0:
        raise ValueError("isn't a FLAC file")
    word = int.from_bytes(head[18:26], "big")
    return word >> 44, (word >> 41 & 7) + 1, (word >> 36 & 31) + 1, word & (1 << 36) - 1


def look_at_made(pack, made):
    """What is wrong with a pack that make.py made in the folder `made`."""
    recordings = {pack.file(recording): pack.channels(recording) for recording in pack.recordings()}
    beside = {"README.txt", "LICENSE.txt", "sources.json", *(one["file"] for one in pack.instruments)}
    there = {path.relative_to(made).as_posix() for path in made.rglob("*") if path.is_file()}
    for file in sorted((set(recordings) | beside) - there):
        yield f"{made / file} is missing"
    for file in sorted(there - set(recordings) - beside):
        yield f"{made / file} doesn't belong to the pack"
    for file in sorted(beside & there):
        if (made / file).read_bytes().replace(b"\r\n", b"\n") != (pack.folder / file).read_bytes().replace(b"\r\n", b"\n"):
            yield f"{made / file} isn't the one in {pack.folder.name}/: make the pack again"
    lengths = {}
    for file in sorted(set(recordings) & there):
        path = made / file
        if path.stat().st_size > LARGEST:
            yield f"{path} is larger than 5 MiB"
        try:
            rate, channels, bits, lengths[file] = flac(path)
        except ValueError as error:
            yield f"{path} {error}"
            continue
        if (rate, channels, bits) != (RATE, recordings[file], BITS):
            yield f"{path} has {channels} channels at {rate} Hz and {bits} bits, not {recordings[file]} at {RATE} and {BITS}"
    for one in pack.instruments:
        for region in regions((pack.folder / one["file"]).read_text(encoding="utf-8")):
            file = region["default_path"] + region["sample"]
            if region.get("loop_end", 0) >= lengths.get(file, 1 << 36):
                yield f"{one['file']}: {file}'s loop ends after the recording"


def problems(folder, made=None):
    """Everything that is wrong with a pack; the pack itself, or None if its recipe can't be read."""
    try:
        pack = instruments.read(folder)
        found = []
        for number, one in enumerate(pack.instruments):
            found += look_at_sfz(pack, number, (pack.folder / one["file"]).read_text(encoding="utf-8"))
        found += [*look_at_sources(pack), *look_at_texts(pack), *look_at_committed(pack)]
        return pack, found + (list(look_at_made(pack, made)) if made and not found else [])
    except (instruments.Mistake, OSError, ValueError, KeyError) as error:
        return None, [f"{type(error).__name__}: {error}" if not isinstance(error, instruments.Mistake) else str(error)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("packs", type=Path, nargs="*", default=[REPOSITORY / name for name in PACKS])
    parser.add_argument("--made", type=Path, help="the folder of the pack that was made, <out>/<its name>, for one pack")
    wanted = parser.parse_args()
    if wanted.made and len(wanted.packs) != 1:
        sys.exit("--made looks at one pack: name its folder here too")
    wrong = []
    for folder in wanted.packs:
        pack, found = problems(folder, wanted.made)
        wrong += [f"{folder.name}: {problem}" for problem in found]
        if not found:
            count = len(pack.instruments)
            print(f"{pack.pack['name']}: {count} instrument{'s' * (count > 1)} of {len(pack.recordings())} recordings, every one CC0 and listed with where it "
                  f"came from; every key plays at every velocity{', and the pack that was made is whole' if wanted.made else ''}.")
    if wrong:
        sys.exit("\n".join(wrong))


if __name__ == "__main__":
    main()
