# SPDX-License-Identifier: CC0-1.0
"""Reads an instrument pack's recipe.json, stops at what it doesn't know, and says which recording plays on which keys.

It needs Python alone, so that the check on GitHub (check.py) reads the recipe just as make.py does. README.md explains
the recipe; the tables below are all that it may hold.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

NUMBER, WHOLE, TEXT, NOTE, TABLE, TABLES = "a number", "a whole number", "a text", "a note such as C#2", "a table", "a list of tables"
PAIR, NOTES, STRENGTHS = "a list of 2 numbers", "a list of 2 notes", "a table of lists, each the source's name and the lowest velocity"
LEFT, BANDS = "a list of notes", "a list of [hertz, decibels, a width, \"low\" or \"high\"]"

TOP = {"about": TEXT, "pack": TABLE, "instruments": TABLES}
PACK = {"name": TEXT, "version": WHOLE, "date": TEXT}
INSTRUMENT = {
    "file": TEXT, "about": TEXT, "folder": TEXT, "source": TABLE,  # What it is, and where its recordings are
    "take": TEXT, "spelled": TEXT, "octaves_up": WHOLE, "strengths": STRENGTHS, "takes": WHOLE,  # How the source names them
    "notes": NOTES, "every": WHOLE, "left_out": LEFT, "keys": NOTES,  # The notes that were recorded, and the keys that play them
    "loudness": NUMBER, "peak": NUMBER, "velocity": NUMBER, "release": NUMBER,  # How the sampler plays them
    "start": PAIR, "rumble": NUMBER, "equalise": TABLES, "hum": TABLE, "faded": PAIR, "ring": TABLE,  # What is done to each
    "processing": TEXT,  # And what sources.json says of that
}
SOURCE = {"title": TEXT, "author": TEXT, "url": TEXT, "download": TEXT, "licenceEvidence": TEXT}
EQUALISE = {"notes": NOTES, "strengths": TEXT, "bands": BANDS}
HUM = {"from": NOTE, "under": NUMBER, "seconds": NUMBER}
RING = {"from": NUMBER, "end": NUMBER, "shortest": NUMBER, "longest": NUMBER, "cross": NUMBER}
MAY_LACK = {"every", "equalise", "faded", "hum", "left_out", "octaves_up", "ring", "strengths"}

NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


class Mistake(Exception):
    """A recipe that says something wrong. Its text says where, and what."""


def key(note):
    """The MIDI key of a note's name; C4 is 60, as in the piano's file."""
    found = re.fullmatch(r"([A-G]#?)(-?\d)", note)
    if not found or found[1] not in NAMES:
        raise Mistake(f"\"{note}\" isn't a note such as C#2")
    return NAMES.index(found[1]) + 12 * (int(found[2]) + 1)


def name(number):
    """The name of a MIDI key."""
    return f"{NAMES[number % 12]}{number // 12 - 1}"


def _right(value, kind):
    is_number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    is_whole = lambda v: isinstance(v, int) and not isinstance(v, bool)
    is_text = lambda v: isinstance(v, str) and v.strip() != ""
    is_note = lambda v: isinstance(v, str) and re.fullmatch(r"[A-G]#?-?\d", v) is not None
    return {
        NUMBER: lambda: is_number(value), WHOLE: lambda: is_whole(value), TEXT: lambda: is_text(value), NOTE: lambda: is_note(value),
        TABLE: lambda: isinstance(value, dict),
        TABLES: lambda: isinstance(value, list) and value != [] and all(isinstance(v, dict) for v in value),
        PAIR: lambda: isinstance(value, list) and len(value) == 2 and all(map(is_number, value)),
        NOTES: lambda: isinstance(value, list) and len(value) == 2 and all(map(is_note, value)),
        LEFT: lambda: isinstance(value, list) and value != [] and all(map(is_note, value)),
        BANDS: lambda: isinstance(value, list) and value != [] and all(
            isinstance(v, list) and len(v) == 3 and is_number(v[0]) and is_number(v[1]) and (is_number(v[2]) or v[2] in ("low", "high")) for v in value),
        STRENGTHS: lambda: isinstance(value, dict) and value != {} and all(isinstance(v, list) and len(v) == 2 and is_text(v[0]) and is_whole(v[1]) for v in value.values()),
    }[kind]()


def _look(table, allowed, where, may_lack=()):
    for word, value in table.items():
        if word not in allowed:
            raise Mistake(f"{where}: doesn't know \"{word}\"")
        if not _right(value, allowed[word]):
            raise Mistake(f"{where}: \"{word}\" must be {allowed[word]}")
    for word in allowed:
        if word not in table and word not in may_lack:
            raise Mistake(f"{where}: needs \"{word}\"")


@dataclass(frozen=True)
class Recording:
    """One recorded note: `strength` counts from the softest, `take` from 1, and `note` is the MIDI key it sounds at."""
    instrument: int
    strength: int
    note: int
    take: int


class Pack:
    """A pack's recipe, looked through: its instruments, and every recording they play."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.recipe = json.loads((self.folder / "recipe.json").read_text(encoding="utf-8"))
        _look(self.recipe, TOP, "recipe.json")
        self.pack, self.instruments = self.recipe["pack"], self.recipe["instruments"]
        _look(self.pack, PACK, "pack")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", self.pack["date"]) or self.pack["version"] < 1:
            raise Mistake("pack: needs a version from 1 up and a date such as 2026-10-13")
        for one in self.instruments:
            where = one.get("file", "an instrument")
            _look(one, INSTRUMENT, where, MAY_LACK - {"strengths"})
            for word, words in (("source", SOURCE), ("hum", HUM), ("ring", RING)):
                if word in one:
                    _look(one[word], words, f"{where}, {word}")
            lowest, highest = map(key, one["notes"])
            steps = [velocity for _, velocity in one["strengths"].values()]
            if steps[0] != 1 or steps != sorted(set(steps)) or steps[-1] > 127:
                raise Mistake(f"{where}: its strengths begin at velocity 1 and go up, to 127 at most")
            if lowest > highest or (highest - lowest) % one.get("every", 1) or not key(one["keys"][0]) <= lowest <= highest <= key(one["keys"][1]):
                raise Mistake(f"{where}: its notes don't fit within its keys, or its last note isn't one of them")
            if any(key(note) not in range(lowest + 1, highest, one.get("every", 1)) for note in one.get("left_out", [])):
                raise Mistake(f"{where}: only a note between its first and its last can be left out")
            if len(one["spelled"].split()) != 12:
                raise Mistake(f"{where}: \"spelled\" is the source's twelve names for the notes from C to B")
            for part in one.get("equalise", []):
                _look(part, EQUALISE, f"{where}, equalise", MAY_LACK)
                if set(part.get("strengths", "").split()) - set(one["strengths"]):
                    raise Mistake(f"{where}, equalise: \"{part['strengths']}\" names a strength that it hasn't")
            if "ring" in one and "faded" not in one:
                raise Mistake(f"{where}: only a note whose fade is undone (\"faded\") can ring on")
        if len({one["file"] for one in self.instruments}) != len(self.instruments) or len({one["folder"] for one in self.instruments}) != len(self.instruments):
            raise Mistake("recipe.json: each instrument has a file and a folder of its own")

    def notes(self, instrument):
        """The MIDI keys of the recorded notes that it plays."""
        one = self.instruments[instrument]
        lowest, highest = map(key, one["notes"])
        return [note for note in range(lowest, highest + 1, one.get("every", 1)) if name(note) not in one.get("left_out", [])]

    def recordings(self):
        """Every recording, in the order in which the instruments list them."""
        return [Recording(number, strength, note, take)
                for number, one in enumerate(self.instruments) for strength in range(len(one["strengths"]))
                for note in self.notes(number) for take in range(1, one["takes"] + 1)]

    def file(self, recording):
        """Its place in the pack: the strength, the note and the take, as in Samples/Upright/MF C#2 3.flac."""
        one = self.instruments[recording.instrument]
        return f"Samples/{one['folder']}/{list(one['strengths'])[recording.strength]} {name(recording.note)} {recording.take}.flac"

    def taken(self, recording):
        """What its source calls it."""
        one = self.instruments[recording.instrument]
        note = f"{one['spelled'].split()[recording.note % 12]}{recording.note // 12 - 1 + one.get('octaves_up', 0)}"
        return one["take"].format(note=note, strength=list(one["strengths"].values())[recording.strength][0], take=recording.take)

    def address(self, recording, word="download"):
        """Where to download it, or, with "url", its page for people."""
        return self.instruments[recording.instrument]["source"][word] + quote(self.taken(recording))

    def source(self, recording):
        """What sources.json says of it, but for its SHA-256."""
        source = self.instruments[recording.instrument]["source"]
        return {"title": f"{source['title']}: {self.taken(recording)}", "author": source["author"], "url": self.address(recording, "url"),
                "licence": "CC0-1.0", "licenceEvidence": source["licenceEvidence"]}

    def bands(self, recording):
        """The equaliser bands that its note and its strength ask for, as tools/packs/audio.py takes them."""
        one = self.instruments[recording.instrument]
        strength = list(one["strengths"])[recording.strength]
        return [band for part in one.get("equalise", []) if key(part["notes"][0]) <= recording.note <= key(part["notes"][1])
                and strength in part.get("strengths", strength).split() for band in part["bands"]]

    def velocities(self, instrument):
        """The lowest and the highest velocity of each strength."""
        lowest = [velocity for _, velocity in self.instruments[instrument]["strengths"].values()]
        return list(zip(lowest, [velocity - 1 for velocity in lowest[1:]] + [127]))

    def keys(self, instrument):
        """For each recorded note, the keys that play it: those that no other recorded note is nearer to. A key halfway
        between two plays the higher one."""
        notes = self.notes(instrument)
        first, last = map(key, self.instruments[instrument]["keys"])
        nearest = {number: min(notes, key=lambda note: (abs(note - number), -note)) for number in range(first, last + 1)}
        return {note: [number for number, near in nearest.items() if near == note] for note in notes}
