# SPDX-License-Identifier: CC0-1.0
"""Reads an instrument pack's recipe.json, stops at what it doesn't know, and says which recording plays on which keys.

A recipe is of one of two kinds: instruments whose notes were recorded (Notes), or drum kits (Kits). It needs Python
alone, so that the check on GitHub (check.py) reads the recipe just as make.py does. README.md explains the recipes; the
tables below are all that they may hold.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

NUMBER, WHOLE, TEXT, NOTE, TABLE, TABLES = "a number", "a whole number", "a text", "a note such as C#2", "a table", "a list of tables"
PAIR, NOTES, STRENGTHS = "a list of 2 numbers", "a list of 2 notes", "a table of lists, each the source's name and the lowest velocity"
LEFT, BANDS = "a list of notes", "a list of [hertz, decibels, a width, \"low\" or \"high\"]"
TEXTS, NAMED, YES = "a list of texts", "a table of tables", "true"
SOME, STRINGS = "a list of 2 notes, or of all that were recorded, from the lowest", "a table of lists of 2 notes"
TONES, VALVES = "a list of [semitones, decibels]", "a list of [decibels, lean, hertz, hertz]"

PACK = {"name": TEXT, "version": WHOLE, "date": TEXT}
SOURCE = {"title": TEXT, "author": TEXT, "url": TEXT, "download": TEXT, "zip": TEXT, "licenceEvidence": TEXT}

# A pack of instruments whose notes were recorded
NOTES_PACK = {"about": TEXT, "pack": TABLE, "instruments": TABLES}
INSTRUMENT = {
    "file": TEXT, "about": TEXT, "folder": TEXT, "source": TABLE,  # What it is, and where its recordings are
    "take": TEXT, "spelled": TEXT, "octaves_up": WHOLE, "strings": STRINGS, "strengths": STRENGTHS, "takes": WHOLE,  # How the source names them
    "notes": SOME, "every": WHOLE, "left_out": LEFT, "keys": NOTES,  # The notes that were recorded, and the keys that play them
    "neighbours": YES, "sides": YES,  # What takes turns on a key besides its own takes, and whether two play at once
    "loudness": NUMBER, "peak": NUMBER, "velocity": NUMBER, "release": NUMBER,  # How the sampler plays them
    "start": PAIR, "rumble": NUMBER, "tuned": PAIR, "equalise": TABLES, "hum": TABLE, "faded": PAIR, "ring": TABLE,  # What is done to each
    "chord": TABLE, "pairs": TABLE, "stopped": TABLE, "amplifier": TABLE, "beside": TABLE, "longest": NUMBER,
    "processing": TEXT,  # And what sources.json says of that
}
EQUALISE = {"notes": NOTES, "strengths": TEXT, "bands": BANDS}
HUM = {"from": NOTE, "under": NUMBER, "seconds": NUMBER}
RING = {"from": NUMBER, "end": NUMBER, "shortest": NUMBER, "longest": NUMBER, "cross": NUMBER}
CHORD = {"lowest": NOTES, "every": WHOLE, "strings": TONES, "strum": NUMBER}
PAIRS = {"octave_below": NOTE, "cents": NUMBER, "later": NUMBER, "level": NUMBER}
STOPPED = {"strengths": TEXT, "after": NUMBER, "seconds": NUMBER}
AMPLIFIER = {"before": BANDS, "valves": VALVES, "loudspeaker": BANDS, "range": PAIR}
BESIDE = {"take": TEXT, "level": NUMBER, "above": NUMBER}
PARTS = {"source": SOURCE, "hum": HUM, "ring": RING, "chord": CHORD, "pairs": PAIRS, "stopped": STOPPED, "amplifier": AMPLIFIER, "beside": BESIDE}
MAY_LACK = {"amplifier", "before", "beside", "chord", "equalise", "every", "faded", "hum", "left_out", "longest", "neighbours", "octaves_up", "pairs", "ring",
            "sides", "stopped", "strengths", "strings", "tuned", "valves", "zip"}

# A pack of drum kits
KITS_PACK = {"about": TEXT, "pack": TABLE, "sources": NAMED, "kits": TABLES}
KIT_SOURCE = {**SOURCE, "microphones": TABLE}
KIT = {
    "file": TEXT, "about": TEXT, "folder": TEXT, "with": TEXT, "channels": WHOLE, "velocity": NUMBER, "start": PAIR, "room": TABLE,
    "mixes": NAMED, "drums": TABLES, "processing": TEXT,
}
ROOM = {"seconds": NUMBER, "size": NUMBER, "dark": NUMBER, "late": NUMBER}
MIX = {
    "source": TEXT, "microphones": NAMED, "under": NUMBER, "over": NUMBER, "equalise": BANDS,  # What was heard
    "damped": PAIR, "driven": NUMBER, "pressed": NUMBER, "crushed": PAIR, "in_room": NUMBER,  # And what is done to that
}
MICROPHONE = {"level": NUMBER, "early": NUMBER, "above": NUMBER, "turned": YES, "pan": NUMBER}  # What a mix says of one
DRUM = {
    "name": TEXT, "mix": TEXT, "take": TEXT, "strengths": TEXTS, "takes": WHOLE, "turns": WHOLE,  # Its recordings
    "loudness": NUMBER, "peak": NUMBER, "longest": NUMBER, "from": NUMBER, "hit": NUMBER, "rise": NUMBER, "roll": TABLE,  # What is done to each
    "keys": NAMED, "group": WHOLE, "cut_by": WHOLE,  # And the MIDI keys that play them, by number
}
ROLL = {"start": NUMBER, "end": NUMBER, "cross": NUMBER, "release": NUMBER}
KEY = {"tune": NUMBER, "pan": NUMBER, "volume": NUMBER}
MAY_LACK_IN_A_KIT = {"above", "crushed", "cut_by", "damped", "driven", "early", "equalise", "from", "group", "hit", "in_room", "over", "pan", "pressed", "rise", "roll", "room",
                     "strengths", "takes", "tune", "turned", "turns", "volume", "with", "zip"}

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
    are_notes = lambda v: isinstance(v, list) and len(v) == 2 and all(map(is_note, v))
    are_lists = lambda count: isinstance(value, list) and value != [] and all(isinstance(v, list) and len(v) == count and all(map(is_number, v)) for v in value)
    return {
        NUMBER: lambda: is_number(value), WHOLE: lambda: is_whole(value), TEXT: lambda: is_text(value), NOTE: lambda: is_note(value),
        TABLE: lambda: isinstance(value, dict), YES: lambda: value is True,
        TEXTS: lambda: isinstance(value, list) and value != [] and all(map(is_text, value)) and len(set(value)) == len(value),
        NAMED: lambda: isinstance(value, dict) and value != {} and all(isinstance(v, dict) for v in value.values()),
        TABLES: lambda: isinstance(value, list) and value != [] and all(isinstance(v, dict) for v in value),
        PAIR: lambda: isinstance(value, list) and len(value) == 2 and all(map(is_number, value)),
        NOTES: lambda: are_notes(value), STRINGS: lambda: isinstance(value, dict) and value != {} and all(map(are_notes, value.values())),
        SOME: lambda: isinstance(value, list) and len(value) > 1 and all(map(is_note, value)) and sorted(set(value), key=key) == value,
        TONES: lambda: are_lists(2), VALVES: lambda: are_lists(4),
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


class Pack:
    """What the recipes of both kinds hold: the pack's name, the instruments it makes, each an SFZ file, and where every
    recording that they play comes from."""
    holds = {}  # What its recipe.json may hold

    def __init__(self, folder, recipe):
        self.folder, self.recipe, self.pack = Path(folder), recipe, recipe.get("pack", {})
        _look(recipe, self.holds, "recipe.json")
        _look(self.pack, PACK, "pack")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", self.pack["date"]) or self.pack["version"] < 1:
            raise Mistake("pack: needs a version from 1 up and a date such as 2026-10-13")

    def instrument(self, recording):
        """The instrument that has it: its `file`, what it says `about` itself, its `folder` and its `processing`."""
        return self.instruments[recording.instrument]

    def channels(self, recording):
        """How many channels its file has."""
        return self.instrument(recording).get("channels", 1)

    def source(self, recording):
        """The source that it comes from."""
        return self.instrument(recording)["source"]

    def used(self, instrument):
        """The sources of all that an instrument's SFZ file plays."""
        return [self.instruments[instrument]["source"]]

    def plays(self, instrument):
        """The recordings that an instrument's SFZ file plays."""
        return [recording for recording in self.recordings() if recording.instrument == instrument]

    def address(self, recording, path, word="download"):
        """Where to download one of its source's files, or, with "url", that file's page for people. If the source has
        them all in one `zip`, that is the zip, or its page."""
        source = self.source(recording)
        return source[word] if "zip" in source else source[word] + quote(path)

    def sources(self, recording):
        """What sources.json says of where it comes from, but for the SHA-256 of each file."""
        source = self.source(recording)
        return [{"title": f"{source['title']}: {path}", "author": source["author"], "url": self.address(recording, path, "url"),
                 "licence": "CC0-1.0", "licenceEvidence": source["licenceEvidence"]} for path in self.taken(recording)]

    def together(self, recording):
        """What each of the recordings is that it is mixed from, if there are more than one."""
        return "a microphone each"

    def made(self, recording):
        """And of how it was made."""
        several = f"mixed from the CC0 recordings below, {self.together(recording)}," if len(self.taken(recording)) > 1 else "taken from the CC0 recording below"
        return f"{several} by tools/instruments/make.py"


@dataclass(frozen=True)
class Recording:
    """One note, or the chord above it: `strength` counts from the softest, `take` from 1, and `note` is the MIDI key it
    sounds at."""
    instrument: int
    strength: int
    note: int
    take: int


class Notes(Pack):
    """A pack of instruments whose notes were recorded."""
    holds = NOTES_PACK

    def __init__(self, folder, recipe):
        super().__init__(folder, recipe)
        self.instruments = recipe["instruments"]
        for one in self.instruments:
            self._look_at(one, one.get("file", "an instrument"))
        for word in ("file", "folder"):
            if len({one[word] for one in self.instruments}) != len(self.instruments):
                raise Mistake("recipe.json: each instrument has a file and a folder of its own")
        for number, one in enumerate(self.instruments):
            if not key(one["keys"][0]) <= self.notes(number)[0] <= self.notes(number)[-1] <= key(one["keys"][1]):
                raise Mistake(f"{one['file']}: its notes don't fit within its keys")
            if ("neighbours" in one or "pairs" in one) and min(len(self._beside(one, note, self.notes(number))) for note in self.notes(number)) < 3:
                raise Mistake(f"{one['file']}: only a string with three notes or more can lend a note its neighbours")

    def _look_at(self, one, where):
        _look(one, INSTRUMENT, where, MAY_LACK - {"strengths"})
        for word, words in PARTS.items():
            if word in one:
                _look(one[word], words, f"{where}, {word}", MAY_LACK)
        lowest, highest, every = key(one["notes"][0]), key(one["notes"][-1]), one.get("every", 1)
        steps = [velocity for _, velocity in one["strengths"].values()]
        if steps[0] != 1 or steps != sorted(set(steps)) or steps[-1] > 127:
            raise Mistake(f"{where}: its strengths begin at velocity 1 and go up, to 127 at most")
        if (highest - lowest) % every or len(one["notes"]) > 2 and ("every" in one or "left_out" in one):
            raise Mistake(f"{where}: its last note isn't one of its notes, or it says which they are twice")
        if any(key(note) not in range(lowest + 1, highest, every) for note in one.get("left_out", [])):
            raise Mistake(f"{where}: only a note between its first and its last can be left out")
        if "strings" in one and any(sum(key(low) <= note <= key(high) for low, high in one["strings"].values()) != 1 for note in self._recorded(one)):
            raise Mistake(f"{where}: each of its notes is played on one of its \"strings\"")
        if len(one["spelled"].split()) != 12:
            raise Mistake(f"{where}: \"spelled\" is the source's twelve names for the notes from C to B")
        for part in one.get("equalise", []):
            _look(part, EQUALISE, f"{where}, equalise", MAY_LACK)
        for part in [*one.get("equalise", []), one.get("stopped", {})]:
            if set(part.get("strengths", "").split()) - set(one["strengths"]):
                raise Mistake(f"{where}: \"{part['strengths']}\" names a strength that it hasn't")
        if "ring" in one and ("faded" not in one or "longest" in one):
            raise Mistake(f"{where}: only a note whose fade is undone (\"faded\") can ring on, and it has no \"longest\"")
        if len({"chord", "pairs", "beside"} & set(one)) > 1:
            raise Mistake(f"{where}: is one of a \"chord\", strings in \"pairs\", and a microphone \"beside\" a pickup, not two of them")
        if "chord" in one and key(one["chord"]["lowest"][0]) > key(one["chord"]["lowest"][1]):
            raise Mistake(f"{where}: its chords' \"lowest\" notes go up")

    @staticmethod
    def _recorded(one):
        """The MIDI keys of the notes that its source recorded."""
        notes = [key(note) for note in one["notes"]]
        if len(notes) > 2:
            return notes
        return [note for note in range(notes[0], notes[1] + 1, one.get("every", 1)) if name(note) not in one.get("left_out", [])]

    def notes(self, instrument):
        """The MIDI keys of the recorded notes that it plays, or of the lowest notes of its chords."""
        one = self.instruments[instrument]
        if "chord" not in one:
            return self._recorded(one)
        lowest, highest = map(key, one["chord"]["lowest"])
        return list(range(lowest, highest + 1, one["chord"].get("every", 1)))

    def recordings(self):
        """Every recording, in the order in which the instruments list them."""
        return [Recording(number, strength, note, take)
                for number, one in enumerate(self.instruments) for strength in range(len(one["strengths"]))
                for note in self.notes(number) for take in range(1, one["takes"] + 1)]

    def file(self, recording):
        """Its place in the pack: the strength, the note and the take, as in Samples/Upright/MF C#2 3.flac."""
        one = self.instruments[recording.instrument]
        return f"Samples/{one['folder']}/{list(one['strengths'])[recording.strength]} {name(recording.note)} {recording.take}.flac"

    @staticmethod
    def _string(one, note):
        """What its source calls the string that a note is played on."""
        return next((string for string, (low, high) in one.get("strings", {}).items() if key(low) <= note <= key(high)), None)

    def struck(self, recording):
        """The strings that sound at once: for each, the recorded note that it is made from, how many semitones higher than
        that it plays, its level, and the take. A chord's strings each take the note that is nearest to theirs, and another
        take than the last, so that no two chords share more than they must. Of a pair the second string is an octave higher
        on the low notes, and on the others the same note again, made from the note beside it, as no two strings are alike."""
        one = self.instruments[recording.instrument]
        recorded, note, pairs = self._recorded(one), recording.note, one.get("pairs")
        strings = one["chord"]["strings"] if "chord" in one else [(0, 0), (12 if note < key(pairs["octave_below"]) else 0, pairs["level"])]
        for number, (up, level) in enumerate(strings):
            wanted, off = note + up, pairs["cents"] / 100 if pairs and number else 0
            nearest = min(recorded, key=lambda other: (abs(other - wanted), other)) if up or not number else self._beside(one, note, recorded)[1]
            yield nearest, wanted - nearest + off, level, (recording.take - 1 + number) % one["takes"] + 1

    def taken(self, recording):
        """What its source calls it: one file, one for each string that sounds, or one for each of the two that heard it."""
        one = self.instruments[recording.instrument]
        def named(take, note, number):
            called = f"{one['spelled'].split()[note % 12]}{note // 12 - 1 + one.get('octaves_up', 0)}"
            return take.format(note=called, strength=list(one["strengths"].values())[recording.strength][0], string=self._string(one, note), take=number)
        if "chord" in one or "pairs" in one:
            return [named(one["take"], note, take) for note, _, _, take in self.struck(recording)]
        return [named(take, recording.note, recording.take) for take in [one["take"]] + ([one["beside"]["take"]] if "beside" in one else [])]

    def together(self, recording):
        return "a pickup and a microphone" if "beside" in self.instrument(recording) else "a string each"

    def place(self, recording):
        """The folder, in the one for sources, that its source's files go to: named for the first instrument that uses them."""
        address = self.instrument(recording)["source"]["download"]
        return next(one["folder"] for one in self.instruments if one["source"]["download"] == address)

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

    def _beside(self, one, note, notes):
        """A recorded note, and after it those of the same string, the nearest first."""
        return sorted((other for other in notes if self._string(one, other) == self._string(one, note)), key=lambda other: (abs(other - note), other))

    def turns(self, instrument, strength, note):
        """For each time that a key plays again, the recordings that play at once on the keys that are nearest to a recorded
        note, and where each stands, from -100, left, to 100. What takes turns are the note's own takes and, with
        `neighbours`, those of the two notes that are nearest to it on its string, tuned to it. `sides` are two takes at
        once, one on the left and one on the right, as when a guitarist plays a part twice."""
        one = self.instruments[instrument]
        notes = self._beside(one, note, self.notes(instrument))[:3] if one.get("neighbours") else [note]
        takes = [Recording(instrument, strength, other, take) for other in notes for take in range(1, one["takes"] + 1)]
        if one.get("sides"):
            return [[(left, -100), (right, 100)] for left, right in zip(takes, takes[1:] + takes[:1])]
        return [[(take, 0)] for take in takes]


# Drum kits ----------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    """One hit on a drum of a kit: `strength` counts from the softest, `take` from 1. A drum has either one take of each of
    its strengths, or as many of each as of the others."""
    instrument: int
    drum: int
    strength: int
    take: int


class Kits(Pack):
    """Drum kits. Every hit was recorded with one microphone or with several at once, which a drum's mix puts together. A
    kit can be played with the drums of another one, on the keys that its own leave free."""
    holds = KITS_PACK

    def __init__(self, folder, recipe):
        super().__init__(folder, recipe)
        self.instruments = recipe["kits"]
        for name, source in recipe["sources"].items():
            _look(source, KIT_SOURCE, f"sources, {name}", MAY_LACK_IN_A_KIT)
            for microphone, names in source["microphones"].items():
                if not isinstance(names, list) or len(names) != 2 or not all(isinstance(name, str) for name in names):
                    raise Mistake(f"sources, {name}: \"{microphone}\" must be the source's two names for it, of its folder and at the end of its files' names")
        for kit in self.instruments:
            self._look_at_kit(kit, kit.get("file", "a kit"))
        for word in ("file", "folder"):
            self._once(word, [kit[word] for kit in self.instruments])
        for kit in self.instruments:
            if "with" in kit and not any(kit["with"] == other["file"] and "with" not in other for other in self.instruments):
                raise Mistake(f"{kit['file']}: \"{kit['with']}\" isn't another kit, or is played with one itself")

    @staticmethod
    def _once(what, used, where="recipe.json"):
        if twice := {word for word in used if used.count(word) > 1}:
            raise Mistake(f"{where}: \"{min(twice)}\" is the {what} of two of them")

    def _look_at_kit(self, kit, where):
        _look(kit, KIT, where, MAY_LACK_IN_A_KIT)
        if kit["channels"] not in (1, 2):
            raise Mistake(f"{where}: its recordings have 1 or 2 channels")
        if "room" in kit:
            _look(kit["room"], ROOM, f"{where}, room")
        for name, mix in kit["mixes"].items():
            _look(mix, MIX, f"{where}, {name}", MAY_LACK_IN_A_KIT)
            if mix["source"] not in self.recipe["sources"]:
                raise Mistake(f"{where}, {name}: \"{mix['source']}\" isn't one of the sources")
            if "in_room" in mix and "room" not in kit:
                raise Mistake(f"{where}, {name}: is \"in_room\", and the kit has no \"room\"")
            for microphone, how in mix["microphones"].items():
                _look(how, MICROPHONE, f"{where}, {name}, {microphone}", MAY_LACK_IN_A_KIT)
                if microphone not in self.recipe["sources"][mix["source"]]["microphones"]:
                    raise Mistake(f"{where}, {name}: \"{microphone}\" isn't one of the source's microphones")
        for drum in kit["drums"]:
            self._look_at_drum(drum, f"{where}, {drum.get('name', 'a drum')}", kit["mixes"])
        self._once("name", [drum["name"] for drum in kit["drums"]], where)
        self._once("key", [number for drum in kit["drums"] for number in drum["keys"]], where)
        if unused := set(kit["mixes"]) - {drum["mix"] for drum in kit["drums"]}:
            raise Mistake(f"{where}: no drum is heard through its mix \"{min(unused)}\"")

    @staticmethod
    def _look_at_drum(drum, where, mixes):
        _look(drum, DRUM, where, MAY_LACK_IN_A_KIT)
        for number, how in drum["keys"].items():
            _look(how, KEY, f"{where}, key {number}", MAY_LACK_IN_A_KIT)
            if not re.fullmatch(r"\d+", number) or not 0 <= int(number) <= 127:
                raise Mistake(f"{where}: \"{number}\" isn't a MIDI key's number")
        if drum["mix"] not in mixes:
            raise Mistake(f"{where}: its kit has no mix called \"{drum['mix']}\"")
        if "roll" in drum:
            _look(drum["roll"], ROLL, f"{where}, roll")
        if ("{strength}" in drum["take"]) != ("strengths" in drum) or ("{take}" in drum["take"]) != ("takes" in drum):
            raise Mistake(f"{where}: \"take\" has {{strength}} in it if there are \"strengths\", and {{take}} if there are \"takes\"")
        if "turns" in drum and ("takes" in drum or drum["turns"] > len(drum.get("strengths", []))):
            raise Mistake(f"{where}: only strengths that were recorded once each are dealt out to \"turns\", and each turn needs one")

    def drum(self, recording):
        return self.instrument(recording)["drums"][recording.drum]

    def mix(self, recording):
        return self.instrument(recording)["mixes"][self.drum(recording)["mix"]]

    def source(self, recording):
        return self.recipe["sources"][self.mix(recording)["source"]]

    def on_keys(self, instrument):
        """What a kit's SFZ file plays: for each drum, the kit that has it, its number there, and the keys that play it,
        each with what the recipe says of that key. The kit that it is played `with` has the keys that its own drums leave."""
        kit = self.instruments[instrument]
        own = {key for drum in kit["drums"] for key in drum["keys"]}
        played = [(instrument, number, drum["keys"]) for number, drum in enumerate(kit["drums"])]
        if "with" in kit:
            other = next(number for number, one in enumerate(self.instruments) if one["file"] == kit["with"])
            left = [(other, number, {key: how for key, how in drum["keys"].items() if key not in own}) for number, drum in enumerate(self.instruments[other]["drums"])]
            played += [one for one in left if one[2]]
        return played

    def used(self, instrument):
        named = {self.instruments[kit]["mixes"][self.instruments[kit]["drums"][number]["mix"]]["source"] for kit, number, _ in self.on_keys(instrument)}
        return [source for name, source in self.recipe["sources"].items() if name in named]

    def plays(self, instrument):
        return [hit for kit, number, _ in self.on_keys(instrument) for turn in self.turns(kit, number) for hit in turn]

    def turns(self, instrument, number):
        """For each turn of a drum, the hits that it plays, from the softest. A drum that was recorded several times at
        each strength plays another take at each turn. One that was recorded once at each of many deals them out, so that
        a drum that repeats at one velocity isn't the same hit again and again there either."""
        drum = self.instruments[instrument]["drums"][number]
        strengths = range(len(drum.get("strengths", [""])))
        if "turns" in drum:
            return [[Hit(instrument, number, strength, 1) for strength in strengths[turn :: drum["turns"]]] for turn in range(drum["turns"])]
        return [[Hit(instrument, number, strength, take) for strength in strengths] for take in range(1, drum.get("takes", 1) + 1)]

    def recordings(self):
        """Every hit, in the order in which the kits and their drums are listed."""
        return [Hit(kit, number, strength, take) for kit, one in enumerate(self.instruments) for number, drum in enumerate(one["drums"])
                for strength in range(len(drum.get("strengths", [""]))) for take in range(1, drum.get("takes", 1) + 1)]

    def file(self, recording):
        """Its place in the pack: its kit, its drum, its strength and its take, as in Samples/Jazz Kit/Kick 4 2.flac."""
        drum = self.drum(recording)
        numbers = ([recording.strength + 1] if "strengths" in drum else []) + ([recording.take] if "takes" in drum else [])
        return f"Samples/{self.instrument(recording)['folder']}/{' '.join(map(str, [drum['name'], *numbers]))}.flac"

    def taken(self, recording):
        """What its source calls it, for each microphone of its mix."""
        drum = self.drum(recording)
        words = {"strength": drum.get("strengths", [""])[recording.strength], "take": recording.take}
        return [drum["take"].format(place=place, named=named, **words) for place, named in map(self.source(recording)["microphones"].get, self.mix(recording)["microphones"])]

    def place(self, recording):
        """The folder, in the one for sources, that its source's files go to: the recipe's name for the source."""
        return self.mix(recording)["source"]


def read(folder):
    """The pack whose recipe.json is in a folder."""
    recipe = json.loads((Path(folder) / "recipe.json").read_text(encoding="utf-8"))
    return (Kits if "kits" in recipe else Notes)(folder, recipe)
