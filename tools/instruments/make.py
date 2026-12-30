# SPDX-License-Identifier: CC0-1.0
"""Makes an instrument pack from its recipe: its recordings, an SFZ file for each instrument, and sources.json.

    python tools/instruments/make.py <the pack's folder> <sources> <out> [--only <a text>] [--jobs <how many at once>]

What is missing in <sources> is downloaded there, from the pinned address the recipe gives, to <sources>/<the
instrument's folder>/; a file that the pack's sources.json already lists must be the very one that was used before. The
pack is made in <out>/<its name>/, and its SFZ files and sources.json are written to the pack's own folder here too.
Use folders outside this repository. README.md explains the recipe.
"""
import argparse
import concurrent.futures
import json
import os
import shutil
import sys
from pathlib import Path

import soundfile

import instruments
import plucked

sys.path.append(str(Path(__file__).resolve().parents[1] / "packs"))
import audio  # noqa: E402 (tools/packs/audio.py)
import fetch  # noqa: E402 (tools/packs/fetch.py)

RATE, CEILING = audio.RATE, -1.0  # In decibels: how high each file peaks
MIDDLE = 3.01  # And how much quieter a sampler plays a file with one channel on each side: at equal power in all


def rendered(note, one, key, bands):
    """A recording as its instrument plays it, and what its region says of it."""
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
    volume = min(one["loudness"] - loud + high, one["loudness"] + one["peak"]) - CEILING + MIDDLE  # The peak comes first
    return note * audio.gain(CEILING - high), {**facts, "cents": plucked.cents_off(note, key), "turned": turned, "seconds": len(note) / RATE, "volume": volume}


def start_work(folder, sources, out):
    global pack, every, wanted_sources, output
    pack, wanted_sources, output = instruments.Pack(folder), Path(sources), Path(out)
    every = pack.recordings()


def place(pack, sources, recording):
    return sources / pack.instruments[recording.instrument]["folder"] / pack.taken(recording)


def make(number):
    """Makes one recording's file, and says what its region needs to know."""
    recording = every[number]
    path = place(pack, wanted_sources, recording)
    note, rate = soundfile.read(path, dtype="float64", always_2d=True)
    if rate != RATE:
        raise SystemExit(f"{path} is at {rate} Hz, not {RATE}")
    note, facts = rendered(note.mean(axis=1), pack.instruments[recording.instrument], recording.note, pack.bands(recording))
    name = pack.file(recording)
    (output / name).parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(output / name, audio.dithered(note, audio.seeded(f"dither {name}")), RATE, subtype="PCM_16", format="FLAC", compression_level=1.0)
    return {**facts, "sha256": fetch.digest(path)}


# What is written beside the recordings -----------------------------------------------------------------------------------


def number(value, places=2):
    return f"{value:.{places}f}".rstrip("0").rstrip(".") or "0"


def sfz(pack, instrument, facts):
    """An instrument's SFZ file, from what make() said of each recording."""
    one, keys = pack.instruments[instrument], pack.keys(instrument)
    source, words = one["source"], pack.pack
    lines = [f"// {one['file'].removesuffix('.sfz')}, an instrument of {words['name']} {words['version']}.", "//"]
    lines += [f"// {line}" for line in wrapped(f"{one['about']} From {source['title']}, by {source['author']}: {source['url']}")]
    lines += ["// Written by tools/instruments/make.py in https://github.com/august-byrne/phazite-sounds from recipe.json.", "// Public domain: CC0 1.0 (LICENSE.txt).", ""]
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
        "sounds": [{"file": pack.file(recording), "licence": "CC0-1.0", "made": "taken from the CC0 recording below by tools/instruments/make.py",
                    "sources": [{**pack.source(recording), "sha256": facts[recording]["sha256"]}],
                    "processing": pack.instruments[recording.instrument]["processing"]} for recording in pack.recordings()],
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

    def look(recording):
        path, right = place(pack, folder, recording), known.get(pack.address(recording, "url"))
        try:
            if not path.is_file():
                fetch.download(pack.address(recording), path)
            if right and fetch.digest(path) != right:
                return f"{path} isn't the file that sources.json lists: its SHA-256 is {fetch.digest(path)}, not {right}"
        except OSError as error:
            return str(error)

    with concurrent.futures.ThreadPoolExecutor(6) as workers:
        return [problem for problem in workers.map(look, chosen) if problem]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pack", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--only", default="", help="make only the recordings with this text in their names, and write nothing beside them")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    wanted = parser.parse_args()
    try:
        pack = instruments.Pack(wanted.pack)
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
        text = sfz(pack, number_, facts)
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
