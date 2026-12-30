# SPDX-License-Identifier: CC0-1.0
"""Makes an instrument pack from its recipe: its recordings, an SFZ file for each instrument, and sources.json.

    python tools/instruments/make.py <the pack's folder> <sources> <out> [--only <a text>] [--jobs <how many at once>]

What is missing in <sources> is downloaded there, from the pinned address the recipe gives, or taken out of the zip that
it pins; a file that the pack's sources.json already lists must be the very one that was used before. The pack is made
in <out>/<its name>/, and its SFZ files and sources.json are written to the pack's own folder here too. Use folders
outside this repository. README.md explains the recipes.
"""
import argparse
import collections
import concurrent.futures
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np
import soundfile

import amplifier
import hits
import instruments
import plucked

sys.path.append(str(Path(__file__).resolve().parents[1] / "packs"))
import audio  # noqa: E402 (tools/packs/audio.py)
import fetch  # noqa: E402 (tools/packs/fetch.py)

RATE, CEILING = audio.RATE, -1.0  # In decibels: how high each file peaks
SONG = 3.01  # And how much quieter a new song in Phazite plays it, whose master starts at -3 dB: a recipe's loudness is the song's


def string_of(note, one, key, bands):
    """A recorded string as its instrument has it: from its pluck on, without what lies under it."""
    if "faded" in one:
        note = plucked.unfaded(note, *one["faded"])
    note = plucked.started(audio.cut(note, one["rumble"], order=4), *one["start"])
    note = audio.equalise(note[:, None], bands)[:, 0]
    if "hum" in one and key >= instruments.key(one["hum"]["from"]):
        note = plucked.without_hum(note, plucked.hertz(key), one["hum"]["under"], one["hum"]["seconds"])
    return note


def strings_of(sounds, one, struck):
    """A chord, or a pair of strings, from a recording of each string: in tune, as loud beside each other as the recipe
    says, and struck one after the other."""
    strings = []
    for note, (key, up, level, _) in zip(sounds, struck):
        note = string_of(note, one, key, [])
        note = audio.repitch(note, up - plucked.cents_off(note, key, *one.get("tuned", ())) / 100.0)
        strings.append(note * audio.gain(level - amplifier.loudness(note)))
    return plucked.strummed(strings, one["chord"]["strum"] if "chord" in one else one["pairs"]["later"])


def through(note, one, strength, other):
    """What an instrument does to a string or a chord besides: a hand stops it, an amplifier plays it, and a microphone is
    heard beside that, of which `other` is what it heard from the note's start on."""
    if "stopped" in one and strength in one["stopped"]["strengths"].split():
        note = plucked.stopped(note, one["stopped"]["after"], one["stopped"]["seconds"])
    if "amplifier" in one:
        note = amplifier.heard(plucked.evened(note, one["peak"])[0], one["amplifier"])
    if "beside" in one:
        other = audio.cut(other, one["beside"]["above"])[: len(note)]
        note[: len(other)] += other * audio.gain(one["beside"]["level"] + amplifier.loudness(note) - amplifier.loudness(other))
    return plucked.ended(note, one["longest"]) if "longest" in one else note


def note_of(sounds, pack, recording):
    """A note or a chord as its instrument plays it, from what its source has of it, and what its region says of it."""
    one, key, facts = pack.instrument(recording), recording.note, {}
    several = "chord" in one or "pairs" in one
    if several:
        note, other = strings_of(sounds, one, pack.struck(recording)), None
    else:
        note, other = string_of(sounds[0], one, key, pack.bands(recording)), None
    if "beside" in one:
        other = plucked.begun(sounds[1], *plucked.pluck(audio.cut(sounds[0], one["rumble"], order=4), *one["start"]))  # Both heard the same pluck
    note = through(note, one, list(one["strengths"])[recording.strength], other)
    if "ring" in one:
        ring = one["ring"]
        note, first, last, swing, rate = plucked.ringing(note, plucked.hertz(key), ring["from"], ring["end"], ring["shortest"], ring["longest"], ring["cross"])
        facts = {"loop": [first, last], "swing": swing, "rate": rate}
    note, loud, high, turned = plucked.evened(note, one["peak"])
    cents = 0.0 if several else plucked.cents_off(note, key, *one.get("tuned", ()))  # Its strings are in tune already
    volume = min(one["loudness"] - loud + high, one["loudness"] + one["peak"]) - CEILING + SONG  # The peak comes first
    return note * audio.gain(CEILING - high), {**facts, "cents": cents, "turned": turned, "seconds": len(note) / RATE, "volume": volume}


def hit_of(sounds, drum, mix, kit):
    """A hit as a kit's drum plays it, from what each of its mix's microphones heard; and what its region says of it."""
    sound = hits.mixed(list(zip(sounds, mix["microphones"].values())))[audio.samples(drum.get("from", 0)) :]
    sound = audio.equalise(audio.cut(sound, mix["under"], mix.get("over")), mix.get("equalise", []))
    facts = {"natural": audio.loudest(sound)}  # How loud it was as it was played, beside the drum's other hits
    hit = hits.struck(sound, drum.get("hit", 0.1))
    sound = hits.coloured(sound, hit, mix, kit.get("room"))
    sound = hits.started(sound, hit, kit["start"][0], drum.get("rise", kit["start"][1]))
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
    paths, longest = places(pack, wanted_sources, recording), pack.instrument(recording).get("longest")
    sounds = [audio.read(path, seconds=longest + 1 if longest else None) for path in paths]  # No more than will be heard
    if isinstance(pack, instruments.Kits):
        sound, facts = hit_of(sounds, pack.drum(recording), pack.mix(recording), pack.instrument(recording))
    else:
        sound, facts = note_of([sound.mean(axis=1) for sound in sounds], pack, recording)
    name = pack.file(recording)
    (output / name).parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(output / name, audio.dithered(sound, audio.seeded(f"dither {name}")), RATE, subtype="PCM_16", format="FLAC", compression_level=1.0)
    return {**facts, "sha256": [fetch.digest(path) for path in paths]}


# What is written beside the recordings -----------------------------------------------------------------------------------


def number(value, places=2):
    return f"{value:.{places}f}".rstrip("0").rstrip(".") or "0"


def head(pack, instrument):
    """What an SFZ file says of itself."""
    one, words = pack.instruments[instrument], pack.pack
    lines = [f"// {one['file'].removesuffix('.sfz')}, an instrument of {words['name']} {words['version']}.", "//"]
    for number_, source in enumerate(pack.used(instrument)):
        lines += [f"// {line}" for line in wrapped(f"{'And from' if number_ else one['about'] + ' From'} {source['title']}, by {source['author']}: {source['url']}")]
    return lines + ["// Written by tools/instruments/make.py in https://github.com/august-byrne/phazite-sounds from recipe.json.", "// Public domain: CC0 1.0 (LICENSE.txt).", ""]


def notes_sfz(pack, instrument, facts):
    """The SFZ file of an instrument whose notes were recorded, from what make() said of each recording."""
    one, keys = pack.instruments[instrument], pack.keys(instrument)
    lines = head(pack, instrument)
    lines += ["<control>", f"default_path=Samples/{one['folder']}/", "", "<global>", f"amp_veltrack={number(one['velocity'])}", f"ampeg_release={number(one['release'], 3)}"]
    lines += [f"seq_length={len(pack.turns(instrument, 0, pack.notes(instrument)[0]))}"] + (["ampeg_sustain=0", "loop_mode=loop_continuous"] if "ring" in one else [])
    for strength, (lowest, highest) in enumerate(pack.velocities(instrument)):
        lines += ["", f"// {list(one['strengths'])[strength]}, velocities {lowest} to {highest}", "<group>", f"lovel={lowest}", f"hivel={highest}"]
        for note in pack.notes(instrument):
            # A note that rings on has a region for each key: the slower it plays, the later its loop comes
            spans = [(key, key) for key in keys[note]] if "ring" in one else [(keys[note][0], keys[note][-1])]
            for low, high in spans:
                for position, turn in enumerate(pack.turns(instrument, strength, note), 1):
                    for recording, pan in turn:
                        fact, centre = facts[recording], recording.note
                        words = [f"key={low}"] if low == high == centre else [f"lokey={low} hikey={high} pitch_keycenter={centre}"]
                        # Two that play at once, one on each side, are together as loud as one
                        words += [f"seq_position={position}", f"tune={round(-fact['cents'])}", f"volume={number(fact['volume'] - 10 * np.log10(len(turn)))}"]
                        words += [f"pan={pan}"] if pan else []
                        if "ring" in one:
                            hold, decay = plucked.envelope(fact["rate"], one["ring"]["from"], 2.0 ** ((low - centre) / 12.0))
                            words += [f"loop_start={fact['loop'][0]} loop_end={fact['loop'][1]}", f"ampeg_hold={number(hold, 3)} ampeg_decay={number(decay)}"]
                        lines.append(" ".join(["<region>", *words, f"sample={pack.file(recording).rpartition('/')[2]}"]))
    return "\n".join(lines) + "\n"


def said(**words):
    """An SFZ header's words, but for those that have nothing to say."""
    return " ".join(f"{word}={value}" for word, value in words.items() if value is not None)


def kit_sfz(pack, instrument, facts):
    """A drum kit's SFZ file, from what make() said of each hit: at each velocity a drum plays the hit that was as loud,
    beside its hardest one, as the sampler plays it there."""
    tracking = pack.instruments[instrument]["velocity"]
    lines = [*head(pack, instrument), "<control>", "default_path=Samples/", "", "<global>", f"amp_veltrack={number(tracking)}", "loop_mode=one_shot"]
    for kit, which, keys in pack.on_keys(instrument):
        drum, turns = pack.instruments[kit]["drums"][which], pack.turns(kit, which)
        natural = collections.defaultdict(list)
        for hit in (hit for turn in turns for hit in turn):
            natural[hit.strength].append(facts[hit]["natural"])
        natural = {strength: np.mean(takes) for strength, takes in natural.items()}
        velocities = {strength: hits.velocity(max(natural.values()) - loud, tracking) for strength, loud in natural.items()}
        roll, repeats = drum.get("roll"), len(turns) > 1
        for key, how in keys.items():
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
                        volume=number(facts[hit]["volume"] + how.get("volume", 0)), loop_start=first, loop_end=last, sample=pack.file(hit).removeprefix("Samples/")))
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
                         "sources": [{word: source[word] for word in ("title", "author", "url")} for source in pack.used(number_)]} for number_, one in enumerate(pack.instruments)],
        "sounds": [{"file": pack.file(recording), "licence": "CC0-1.0", "made": pack.made(recording),
                    "sources": [{**source, "sha256": digest} for source, digest in zip(pack.sources(recording), facts[recording]["sha256"])],
                    "processing": pack.instrument(recording)["processing"]} for recording in pack.recordings()],
    }, ensure_ascii=False, indent=1) + "\n"


# Everything at once ---------------------------------------------------------------------------------------------------


def known_hashes(folder):
    """The SHA-256 of every recording that the pack's sources.json lists, by its title and its page's address."""
    file = Path(folder) / "sources.json"
    listed = json.loads(file.read_text(encoding="utf-8"))["sounds"] if file.is_file() else []
    return {(source["title"], source["url"]): source["sha256"] for sound in listed for source in sound["sources"]}


def unpacked(address, right, folder, files):
    """Takes the recordings that aren't there out of the zip that has them all, which must be the one that the recipe
    pins; says what is wrong with it. `files` says where each goes, and what the zip calls it."""
    file = folder / address.rpartition("/")[2]
    try:
        if not file.is_file():
            fetch.download(address, file)
        if fetch.digest(file) != right:
            return f"{file} isn't the zip that the recipe pins: its SHA-256 is {fetch.digest(file)}, not {right}"
        with zipfile.ZipFile(file) as archive:
            for path, name in files.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(name))
    except (OSError, KeyError) as error:
        return str(error)


def missing(pack, folder, chosen):
    """Downloads the recordings that aren't there; says what is wrong with any."""
    known, files, zips = known_hashes(pack.folder), {}, collections.defaultdict(dict)
    for recording in chosen:
        source = pack.source(recording)
        for path, taken, listed in zip(places(pack, folder, recording), pack.taken(recording), pack.sources(recording)):
            files[path] = pack.address(recording, taken), known.get((listed["title"], listed["url"]))
            if "zip" in source and not path.is_file():
                zips[(source["download"], source["zip"])][path] = taken
    if problems := [problem for (address, right), wanted in zips.items() if (problem := unpacked(address, right, folder, wanted))]:
        return problems

    def look(path):
        address, right = files[path]
        try:
            if not path.is_file():
                fetch.download(address, path)
            if right and fetch.digest(path) != right:
                return f"{path} isn't the file that sources.json lists: its SHA-256 is {fetch.digest(path)}, not {right}"
        except OSError as error:
            return str(error)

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
