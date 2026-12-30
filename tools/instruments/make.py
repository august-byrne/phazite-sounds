# SPDX-License-Identifier: CC0-1.0
"""Makes an instrument pack from its recipe: its recordings, an SFZ file for each instrument, and sources.json.

    python tools/instruments/make.py <the pack's folder> <sources> <out> [--only <a text>] [--jobs <how many at once>]

What is missing in <sources> is downloaded there, from the pinned address the recipe gives; a file that the pack's
sources.json already lists must be the very one that was used before. The pack is made in <out>/<its name>/, and its SFZ
files and sources.json are written to the pack's own folder here too. Use folders outside this repository. README.md
explains the recipes.
"""
import argparse
import collections
import concurrent.futures
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import soundfile

import hits
import instruments
import plucked

sys.path.append(str(Path(__file__).resolve().parents[1] / "packs"))
import audio  # noqa: E402 (tools/packs/audio.py)
import fetch  # noqa: E402 (tools/packs/fetch.py)

RATE, CEILING = audio.RATE, -1.0  # In decibels: how high each file peaks
SONG = 3.01  # And how much quieter a new song in Phazite plays it, whose master starts at -3 dB: a recipe's loudness is the song's


def note_of(note, one, key, bands):
    """A recorded note as its instrument plays it, and what its region says of it."""
    pitch = plucked.hertz(key)
    if "faded" in one:
        note = plucked.unfaded(note, *one["faded"])
    note = plucked.started(audio.cut(note, one["rumble"], order=4), *one["start"])
    note = audio.equalise(note[:, None], bands)[:, 0]
    if "hum" in one and key >= instruments.key(one["hum"]["from"]):
        note = plucked.without_hum(note, pitch, one["hum"]["under"], one["hum"]["seconds"])
    facts = {}
    if "ring" in one:
        ring = one["ring"]
        note, first, last, swing, rate = plucked.ringing(note, pitch, ring["from"], ring["end"], ring["shortest"], ring["longest"], ring["cross"])
        facts = {"loop": [first, last], "swing": swing, "rate": rate}
    note, loud, high, turned = plucked.evened(note, one["peak"])
    volume = min(one["loudness"] - loud + high, one["loudness"] + one["peak"]) - CEILING + SONG  # The peak comes first
    return note * audio.gain(CEILING - high), {**facts, "cents": plucked.cents_off(note, key), "turned": turned, "seconds": len(note) / RATE, "volume": volume}


def hit_of(sounds, drum, mix, kit):
    """A hit as a kit's drum plays it, from what each of its mix's microphones heard; and what its region says of it."""
    sound = hits.mixed(list(zip(sounds, mix["microphones"].values())))
    sound = audio.equalise(audio.cut(sound, mix["under"]), mix.get("equalise", []))
    facts = {"natural": audio.loudest(sound)}  # How loud it was as it was played, beside the drum's other hits
    sound = hits.started(sound, drum.get("hit", 0.1), *kit["start"])
    if "roll" in drum:
        sound, *facts["loop"] = hits.rolled(sound, *(drum["roll"][word] for word in ("start", "end", "cross")))
    else:
        sound = hits.ended(sound, drum["longest"])
    sound, loud, high = hits.evened(sound, drum["peak"], mix["under"])
    facts = {**facts, "seconds": len(sound) / RATE, "peak": high - loud, "volume": drum["loudness"] - loud + high - CEILING + SONG}
    return (sound if kit["channels"] == 2 else sound.mean(axis=1)) * audio.gain(CEILING - high), facts


def start_work(folder, sources, out):
    global pack, every, wanted_sources, output
    pack, wanted_sources, output = instruments.read(folder), Path(sources), Path(out)
    every = pack.recordings()


def places(pack, sources, recording):
    """Where its source's files are, in the folder for sources."""
    return [sources / pack.place(recording) / path for path in pack.taken(recording)]


def make(number):
    """Makes one recording's file, and says what its region needs to know."""
    recording = every[number]
    paths = places(pack, wanted_sources, recording)
    if isinstance(pack, instruments.Kits):
        sound, facts = hit_of([audio.read(path) for path in paths], pack.drums[recording.drum], pack.mix(recording), pack.instrument(recording))
    else:
        note, rate = soundfile.read(paths[0], dtype="float64", always_2d=True)
        if rate != RATE:
            raise SystemExit(f"{paths[0]} is at {rate} Hz, not {RATE}")
        sound, facts = note_of(note.mean(axis=1), pack.instruments[recording.instrument], recording.note, pack.bands(recording))
    name = pack.file(recording)
    (output / name).parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(output / name, audio.dithered(sound, audio.seeded(f"dither {name}")), RATE, subtype="PCM_16", format="FLAC", compression_level=1.0)
    return {**facts, "sha256": [fetch.digest(path) for path in paths]}


# What is written beside the recordings -----------------------------------------------------------------------------------


def number(value, places=2):
    return f"{value:.{places}f}".rstrip("0").rstrip(".") or "0"


def head(pack, one):
    """What an SFZ file says of itself."""
    source, words = one["source"], pack.pack
    lines = [f"// {one['file'].removesuffix('.sfz')}, an instrument of {words['name']} {words['version']}.", "//"]
    lines += [f"// {line}" for line in wrapped(f"{one['about']} From {source['title']}, by {source['author']}: {source['url']}")]
    return lines + ["// Written by tools/instruments/make.py in https://github.com/august-byrne/phazite-sounds from recipe.json.", "// Public domain: CC0 1.0 (LICENSE.txt).", ""]


def notes_sfz(pack, instrument, facts):
    """The SFZ file of an instrument whose notes were recorded, from what make() said of each recording."""
    one, keys = pack.instruments[instrument], pack.keys(instrument)
    lines = head(pack, one)
    lines += ["<control>", f"default_path=Samples/{one['folder']}/", "", "<global>", f"amp_veltrack={number(one['velocity'])}", f"ampeg_release={number(one['release'], 3)}"]
    lines += [f"seq_length={one['takes']}"] + (["ampeg_sustain=0", "loop_mode=loop_continuous"] if "ring" in one else [])
    for strength, (lowest, highest) in enumerate(pack.velocities(instrument)):
        lines += ["", f"// {list(one['strengths'])[strength]}, velocities {lowest} to {highest}", "<group>", f"lovel={lowest}", f"hivel={highest}"]
        for note in pack.notes(instrument):
            # A note that rings on has a region for each key: the slower it plays, the later its loop comes
            spans = [(key, key) for key in keys[note]] if "ring" in one else [(keys[note][0], keys[note][-1])]
            for low, high in spans:
                for take in range(1, one["takes"] + 1):
                    recording = instruments.Recording(instrument, strength, note, take)
                    fact, words = facts[recording], [f"key={low}"] if low == high == note else [f"lokey={low} hikey={high} pitch_keycenter={note}"]
                    words += [f"seq_position={take}", f"tune={round(-fact['cents'])}", f"volume={number(fact['volume'])}"]
                    if "ring" in one:
                        hold, decay = plucked.envelope(fact["rate"], one["ring"]["from"], 2.0 ** ((low - note) / 12.0))
                        words += [f"loop_start={fact['loop'][0]} loop_end={fact['loop'][1]}", f"ampeg_hold={number(hold, 3)} ampeg_decay={number(decay)}"]
                    lines.append(" ".join(["<region>", *words, f"sample={pack.file(recording).rpartition('/')[2]}"]))
    return "\n".join(lines) + "\n"


def said(**words):
    """An SFZ header's words, but for those that have nothing to say."""
    return " ".join(f"{word}={value}" for word, value in words.items() if value is not None)


def kit_sfz(pack, instrument, facts):
    """A drum kit's SFZ file, from what make() said of each hit: at each velocity a drum plays the hit that was as loud,
    beside its hardest one, as the sampler plays it there."""
    kit = pack.instruments[instrument]
    lines = [*head(pack, kit), "<control>", f"default_path=Samples/{kit['folder']}/", "", "<global>", f"amp_veltrack={number(kit['velocity'])}", "loop_mode=one_shot"]
    for which in pack.of(instrument):
        drum, turns = pack.drums[which], pack.turns(instrument, which)
        natural = collections.defaultdict(list)
        for hit in (hit for turn in turns for hit in turn):
            natural[hit.strength].append(facts[hit]["natural"])
        natural = {strength: np.mean(takes) for strength, takes in natural.items()}
        velocities = {strength: hits.velocity(max(natural.values()) - loud, kit["velocity"]) for strength, loud in natural.items()}
        roll, repeats = drum.get("roll"), len(turns) > 1
        for key, how in drum["keys"].items():
            semitones, cents = divmod(round(100 * how.get("tune", 0)), 100)
            lines += ["", f"// {drum['name']}", "<group> " + said(
                key=key, pitch_keycenter=int(key) - semitones if semitones else None, tune=cents or None, pan=number(how["pan"]) if "pan" in how else None,
                group=drum.get("group"), off_by=drum.get("cut_by"), seq_length=len(turns) if repeats else None,
                loop_mode="loop_continuous" if roll else None, ampeg_release=number(roll["release"], 3) if roll else None)]
            for position, turn in enumerate(turns, 1):
                for hit, span in zip(turn, hits.spans(list(np.maximum.accumulate([velocities[hit.strength] for hit in turn])))):
                    if span is None:
                        raise SystemExit(f"No velocity is so soft that it plays {pack.file(hit)}: leave it out of the recipe")
                    first, last = facts[hit].get("loop", (None, None))
                    lines.append("<region> " + said(
                        seq_position=position if repeats else None, lovel=span[0] if len(turn) > 1 else None, hivel=span[1] if len(turn) > 1 else None,
                        volume=number(facts[hit]["volume"] + how.get("volume", 0)), loop_start=first, loop_end=last, sample=pack.file(hit).rpartition("/")[2]))
    return "\n".join(lines) + "\n"


def wrapped(text, width=116):
    lines = [""]
    for word in text.split():
        if len(lines[-1]) + len(word) >= width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


def sources(pack, facts):
    """sources.json: where each file came from, as tools/check-pack.ps1 checks it."""
    words = pack.pack
    return json.dumps({
        "about": f"Where each file of {words['name']} came from. All of it is CC0 1.0: in the public domain, free to use in any way, in any song, without credit. Made by tools/instruments/make.py in https://github.com/august-byrne/phazite-sounds from recipe.json; see README.txt.",
        "pack": words["name"], "version": words["version"], "date": words["date"],
        "instrumentFolders": ["Samples"],
        "instruments": [{"file": one["file"], "licence": "CC0-1.0", "made": "written by tools/instruments/make.py, a mapping of its own",
                         "sources": [{word: one["source"][word] for word in ("title", "author", "url")}]} for one in pack.instruments],
        "sounds": [{"file": pack.file(recording), "licence": "CC0-1.0", "made": pack.made(recording),
                    "sources": [{**source, "sha256": digest} for source, digest in zip(pack.sources(recording), facts[recording]["sha256"])],
                    "processing": pack.instrument(recording)["processing"]} for recording in pack.recordings()],
    }, ensure_ascii=False, indent=1) + "\n"


# Everything at once ---------------------------------------------------------------------------------------------------


def known_hashes(folder):
    """The SHA-256 of every recording that the pack's sources.json lists, by its page's address."""
    file = Path(folder) / "sources.json"
    listed = json.loads(file.read_text(encoding="utf-8"))["sounds"] if file.is_file() else []
    return {source["url"]: source["sha256"] for sound in listed for source in sound["sources"]}


def missing(pack, folder, chosen):
    """Downloads the recordings that aren't there; says what is wrong with any."""
    known = known_hashes(pack.folder)

    def look(wanted):
        path, address, right = wanted
        try:
            if not path.is_file():
                fetch.download(address, path)
            if right and fetch.digest(path) != right:
                return f"{path} isn't the file that sources.json lists: its SHA-256 is {fetch.digest(path)}, not {right}"
        except OSError as error:
            return str(error)

    files = [(path, pack.address(recording, taken), known.get(pack.address(recording, taken, "url")))
             for recording in chosen for path, taken in zip(places(pack, folder, recording), pack.taken(recording))]
    with concurrent.futures.ThreadPoolExecutor(6) as workers:
        return [problem for problem in workers.map(look, files) if problem]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pack", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--only", default="", help="make only the recordings with this text in their names, and write nothing beside them")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    wanted = parser.parse_args()
    try:
        pack = instruments.read(wanted.pack)
    except instruments.Mistake as mistake:
        sys.exit(str(mistake))
    every = pack.recordings()
    chosen = [number for number, recording in enumerate(every) if wanted.only.lower() in pack.file(recording).lower()]
    if not chosen:
        sys.exit(f"No recording has \"{wanted.only}\" in its name")
    if problems := missing(pack, wanted.sources, [every[number] for number in chosen]):
        sys.exit("\n".join(problems))
    out = wanted.out / pack.pack["name"]
    out.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ProcessPoolExecutor(wanted.jobs, initializer=start_work, initargs=(wanted.pack, wanted.sources, out)) as workers:
        facts = dict(zip([every[number] for number in chosen], workers.map(make, chosen, chunksize=4)))
    for recording, fact in facts.items():
        if wanted.only:
            print(pack.file(recording), {word: fact[word] for word in fact if word != "sha256"})
    if wanted.only:
        return
    for number_, one in enumerate(pack.instruments):
        text = (kit_sfz if isinstance(pack, instruments.Kits) else notes_sfz)(pack, number_, facts)
        for folder in (out, wanted.pack):
            (folder / one["file"]).write_text(text, encoding="utf-8", newline="\n")
    text = sources(pack, facts)
    for folder in (out, wanted.pack):
        (folder / "sources.json").write_text(text, encoding="utf-8", newline="\n")
    for name in ("README.txt", "LICENSE.txt"):
        shutil.copyfile(wanted.pack / name, out / name)
    made = {out / pack.file(recording) for recording in every}
    for left in sorted(path for path in out.rglob("*.flac") if path not in made):
        print(f"No recipe makes {left} any more: delete it.")
    size = sum(path.stat().st_size for path in made)
    print(f"{len(made)} recordings, {size / 1e6:.1f} MB, in {out}")
    (wanted.out / "facts.json").write_text(json.dumps({pack.file(recording): fact for recording, fact in facts.items()}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
