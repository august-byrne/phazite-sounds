# SPDX-License-Identifier: CC0-1.0
"""Reads a pack's recipes.json, stops at what it doesn't know, and says which recordings each sound is made from.

It needs Python alone, so that the check on GitHub (check.py) and the download (fetch.py) read the recipes just as the
renderer (render.py) does. tools/packs/README.md explains the recipes; the tables below are all that they may hold.
"""
import collections
import json
import re
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote

import sfz

REPOSITORY = Path(__file__).resolve().parents[2]
BEATS = 4  # Beats in a bar, and steps in a beat: every loop is in 4/4, written in 16ths unless its "steps" says otherwise
STEPS = 4

NUMBER, WHOLE, TEXT, FLAG, SIDE = "a number", "a whole number", "a text", "true or false", "\"left\" or \"right\""
PAIRS, NUMBERS, TEXTS, TABLE, TABLES = "a list of pairs", "a list of numbers", "a list of texts", "a table", "a list of tables"
TWO, THREE, FOUR, FIVE = "a list of 2 numbers", "a list of 3 numbers", "a list of 4 numbers", "a list of 5 numbers"
FOURS, WAVES = "a list of lists of 4 numbers", "a list of waves, each its shape, semitones, cents and decibels"
VOWELS = "a list of seconds and vowels, each i, e, a, o or u"
WOBBLES = "a list of beats in order, each with how many swings a beat has from then on, 2 frequencies, and how much quieter the lower one is if it is"
TALKS = "a list of beats in order, each with how many swings a beat has from then on, and 2 vowels, each i, e, a, o or u"
GATE = "a mark for every 16th: X, x, o, . or, but not first, -"
CHORD = "notes with spaces between them, as in A2 E3 A3"

# What is read of a recording. Then what is done to it, or to a made sound, and where it is put, in the order in which it is done.
READ = {"start": NUMBER, "length": NUMBER, "side": SIDE}
TONE = {
    "pitch": NUMBER, "beside": NUMBER, "stretch": NUMBER, "grains": TWO, "reverse": FLAG,
    "scratch": PAIRS, "glide": PAIRS, "wow": TWO, "cut": NUMBERS, "bands": "bands", "open": PAIRS, "thin": PAIRS, "wobble": WOBBLES, "sharp": NUMBER,
    "vocoder": CHORD, "vowels": VOWELS, "talk": TALKS, "phaser": FOUR, "fold": NUMBER, "drive": NUMBER, "dense": NUMBER, "squash": NUMBER, "crush": TWO, "shape": PAIRS, "pulse": NUMBERS, "gate": GATE, "rise": NUMBER, "fall": NUMBER,
}
PLACE = {"ensemble": FLAG, "chorus": TWO, "echo": THREE, "width": NUMBER, "pan": NUMBER, "hall": TEXT, "wet": NUMBER,
         "level": NUMBER, "delay": NUMBER}
LAYERS = {
    "take": {"take": TEXT, "times": PAIRS, **READ},
    "takes": {"takes": TEXTS, "loose": NUMBER, "wide": NUMBER, "times": PAIRS, **READ},
    "play": {"play": TEXT, "notes": TEXT, "seconds": NUMBER, "players": WHOLE, "strum": NUMBER, "softly": FLAG, "release": NUMBER, "lead": NUMBER, "times": PAIRS},
    "kit": {"kit": TEXT, "softly": FLAG, "times": PAIRS},
    "thump": {"thump": TWO, "bend": NUMBER, "seconds": NUMBER, "times": PAIRS},
    "noise": {"noise": NUMBER, "seconds": NUMBER, "times": PAIRS},
    "metal": {"metal": NUMBERS, "seconds": NUMBER, "times": PAIRS},
    "saws": {"saws": TEXT, "voices": WHOLE, "spread": NUMBER, "seconds": NUMBER, "times": PAIRS},
    "tones": {"tones": TEXT, "partials": PAIRS, "beat": NUMBER, "seconds": NUMBER, "times": PAIRS},
}
WHOLE_SOUND = {  # What is done to a whole sound, once its layers are mixed
    "drive": NUMBER, "squash": NUMBER, "cut": NUMBERS, "bands": "bands", "hall": TEXT, "wet": NUMBER, "width": NUMBER,
    "backwards": FLAG, "seconds": NUMBER, "fade": NUMBER, "loop": NUMBER, "cross": NUMBER, "apart": NUMBERS, "loudness": NUMBER,
}
SOUND = {"file": TEXT, "about": TEXT, "bpm": WHOLE, "hidden": FLAG, "layers": TABLES, **WHOLE_SOUND}
GROUP = {"word": TEXT, "name": TEXT, "bpm": WHOLE, "bars": WHOLE, "steps": WHOLE, "swing": NUMBER,
         "feel": NUMBERS, "loose": NUMBER, "about": TEXT}
BEAT = {**GROUP, "lines": TABLES, "fill": TABLES, **WHOLE_SOUND}
LINE = {"kit": TEXT, "hits": TEXT, "break": TEXT, "chops": TEXT, "low": FLAG, "light": NUMBER, "duck": TWO, **TONE, **PLACE}
SET = {**GROUP, "key": TEXT, "parts": TABLE, **WHOLE_SOUND}
PART = {"voices": TABLES, "duck": THREE, "loose": NUMBER, **WHOLE_SOUND}
VOICE = {"notes": TEXT, "with": TABLES}
PLAYER = {"play": TEXT, "up": WHOLE, "players": WHOLE, "strum": NUMBER, "hold": NUMBER, "hand": WHOLE, "release": NUMBER, "softly": FLAG, "turn": PAIRS,
          **TONE, **PLACE}
KIT = {"hard": TEXTS, "medium": TEXTS, "soft": TEXTS, "level": NUMBER, **READ, **TONE}
DRUM = {"pack": TEXT, "file": TEXT, "key": TEXT, "velocities": THREE, "level": NUMBER, **TONE}  # A drum of an instrument pack's kit
BREAK = {"take": TEXT, "bpm": NUMBER, "level": NUMBER, **READ, **{word: kind for word, kind in TONE.items() if word not in ("stretch", "grains", "reverse", "scratch", "glide", "wow")}}
INSTRUMENT = {"take": TEXT, "notes": TEXT, "octave": WHOLE, "loud": WHOLE, "soft": WHOLE, "turns": NUMBERS, "short": FLAG,
              "early": NUMBER, "lead": NUMBER, "vibrato": THREE, "slide": NUMBER, "untuned": FLAG, "stroke": FLAG, "level": NUMBER, **READ, **TONE}
PACKED = {"pack": TEXT, "file": TEXT, "velocities": THREE, "vibrato": THREE, "level": NUMBER, **TONE}  # An instrument of an instrument pack
SYNTH = {"waves": WAVES, "string": TABLE, "voices": WHOLE, "spread": NUMBER, "wide": NUMBER, "drift": NUMBER, "in_step": FLAG, "duty": THREE,
         "fm": FOURS, "adsr": FOUR, "filter": THREE, "sweep": FIVE, "touch": NUMBER, "sway": TWO, "vibrato": THREE, "bend": TWO,
         "slide": NUMBER, "mono": FLAG, "level": NUMBER, **TONE}
STRING = {"pluck": NUMBER, "pickup": NUMBER, "pick": NUMBER, "rings": TWO, "stiff": NUMBER, "scrape": NUMBER}
COLLECTION = {"title": TEXT, "author": TEXT, "url": TEXT, "download": TEXT, "inside": TEXT, "licenceEvidence": TEXT}
RECORDING = {"take": TEXT, "start": NUMBER, "length": NUMBER, "title": TEXT, "author": TEXT, "page": TEXT, "row": TEXT, "note": TEXT}
HALL = {"seconds": NUMBER, "size": NUMBER, "dark": NUMBER, "late": NUMBER, "early": NUMBER, "low_cut": NUMBER, "gate": NUMBER}
RECORDED_HALL = {"take": TEXT, "late": NUMBER, "low_cut": NUMBER}  # One whose answer to a click was recorded: a place's, or a spring's
PACK = {"name": TEXT, "word": TEXT, "version": WHOLE, "date": TEXT, "folders": TABLE}
TOP = {"about": TEXT, "pack": TABLE, "collections": TABLE, "recordings": TABLE, "halls": TABLE, "instruments": TABLE,
       "synths": TABLE, "kits": TABLE, "breaks": TABLE, "sounds": TABLES, "beats": TABLES, "sets": TABLES}
PARTS = ("Bass", "Chords", "Arp", "Lead", "Melody")  # What a set of music may hold; an Arp and a Lead go in the Melody folder

SHAPES = ("saw", "pulse", "triangle", "sine", "noise")  # A synth's waves
OF_WAVES = ("voices", "spread", "wide", "drift", "in_step", "duty", "fm", "mono")  # What a synth with a string has no use for
VELOCITIES = 65, 90, 112  # Those of a soft note, a plain one and a strong one in a loop's MIDI file (render.py), if an instrument has none of its own
MARKS = {"X": [(0, 1.0)], "x": [(0, 0.65)], "o": [(0, 0.3)], ".": [], "r": [(0, 0.55), (1 / 2, 0.45)],  # A drum line's: (steps later, strength) of its hits
         "t": [(0, 0.6), (1 / 3, 0.47), (2 / 3, 0.53)], "f": [(0, 0.6), (1 / 4, 0.46), (1 / 2, 0.54), (3 / 4, 0.5)],
         "T": [(0, 0.62), (2 / 3, 0.5), (4 / 3, 0.56)]}
NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


class Mistake(Exception):
    """A recipe that says something wrong. Its text says where, and what."""


def _right(value, kind):
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    numbers = lambda v, count: isinstance(v, list) and len(v) == count and all(map(number, v))
    vowel = lambda v: v in ("i", "e", "a", "o", "u")
    swings = lambda v, end, more=(4,): isinstance(v, list) and v != [] and all(isinstance(s, list) and len(s) in more and numbers(s[:2], 2) and s[1] >= 0 and end(s[2]) and end(s[3]) and all(number(n) and n >= 0 for n in s[4:]) for s in v) and all(s[0] < t[0] for s, t in zip(v, v[1:]))
    return {
        NUMBER: lambda: number(value),
        WHOLE: lambda: isinstance(value, int) and not isinstance(value, bool),
        TEXT: lambda: isinstance(value, str) and value.strip() != "",
        FLAG: lambda: isinstance(value, bool),
        SIDE: lambda: value in ("left", "right"),
        NUMBERS: lambda: isinstance(value, list) and value != [] and all(v is None or number(v) for v in value),
        **{kind: lambda count=count: numbers(value, count) for count, kind in enumerate((TWO, THREE, FOUR, FIVE), 2)},
        PAIRS: lambda: isinstance(value, list) and value != [] and all(numbers(v, 2) for v in value),
        FOURS: lambda: isinstance(value, list) and value != [] and all(numbers(v, 4) for v in value),
        WAVES: lambda: isinstance(value, list) and value != [] and all(isinstance(v, list) and v[:1] and v[0] in SHAPES and numbers(v[1:], 3) for v in value),
        VOWELS: lambda: isinstance(value, list) and value != [] and all(isinstance(v, list) and len(v) == 2 and number(v[0]) and vowel(v[1]) for v in value),
        WOBBLES: lambda: swings(value, lambda v: number(v) and v > 0, (4, 5)),
        TALKS: lambda: swings(value, vowel),
        GATE: lambda: isinstance(value, str) and re.fullmatch("[Xxo.][Xxo.-]*", pattern_of(value)) is not None,
        CHORD: lambda: isinstance(value, str) and re.fullmatch(r"[A-G][#b]?-?\d( +[A-G][#b]?-?\d)*", value) is not None,
        TEXTS: lambda: isinstance(value, list) and value != [] and all(isinstance(v, str) and v.strip() for v in value),
        TABLE: lambda: isinstance(value, dict),
        TABLES: lambda: isinstance(value, list) and all(isinstance(v, dict) for v in value),
        "bands": lambda: isinstance(value, list) and all(isinstance(v, list) and len(v) == 3 and number(v[0]) and number(v[1]) and (number(v[2]) or v[2] in ("low", "high")) for v in value),
    }[kind]()


def _look(table, allowed, where, needed=()):
    for key, value in table.items():
        if key not in allowed:
            raise Mistake(f"{where}: doesn't know \"{key}\"")
        if not _right(value, allowed[key]):
            raise Mistake(f"{where}: \"{key}\" must be {allowed[key]}")
    for key in needed:
        if key not in table:
            raise Mistake(f"{where}: needs \"{key}\"")


def name_of(path):
    """A file's name without its folder and its ending."""
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[0]


def filled(address, path, recording=None):
    """A collection's address completed for one of its files: with {file}, its name, and {row}, where a collection keeps it
    whose files have no address of their own; or else with the file's path at its end."""
    if "{file}" not in address and "{row}" not in address:
        return address + quote(path)
    return address.replace("{file}", quote(name_of(path))).replace("{row}", (recording or {}).get("row", ""))


def midi(name):
    """The MIDI number of a note's name: C4 is 60."""
    found = re.fullmatch(r"([A-G])([#b]?)(-?\d)", name)
    if not found:
        raise Mistake(f"\"{name}\" isn't a note such as F#3")
    return NAMES[found[1]] + {"#": 1, "b": -1, "": 0}[found[2]] + 12 * (int(found[3]) + 1)


def named(note):
    """The name of a MIDI note's number: 60 is C4."""
    return f"{('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')[note % 12]}{note // 12 - 1}"


def signature(key):
    """A key ("F#m") as MIDI files write it: how many sharps it has (or flats, below 0), and whether it is minor."""
    found = re.fullmatch(r"([A-G])([#b]?)(m?)", key)
    sharps = "FCGDAEB".index(found[1]) - 1 + {"#": 7, "b": -7, "": 0}[found[2]] - (3 if found[3] else 0) if found else 99
    if abs(sharps) > 7:
        raise Mistake(f"\"{key}\" isn't a key such as F or C#m")
    return sharps, bool(found[3])


def layer_kind(layer, where=""):
    kinds = [kind for kind in LAYERS if kind in layer]
    if len(kinds) != 1:
        raise Mistake(f"{where}: needs one of {', '.join(LAYERS)}")
    return kinds[0]


def taken(layer):
    """The recordings, or the pack's own sounds, that a layer names."""
    return [layer["take"]] if "take" in layer else layer.get("takes", [])


def score(text, bars, where, steps=STEPS):
    """The notes of a voice, each (first step, length in steps, [MIDI notes], strength, whether it slides into the next).
    Written as "D3:4 F3+A3:2! D3:1~ E3:1 |": a note or a chord, how many steps it lasts (0.5 and 2/3 are fine too), ! for a
    strong one or ? for a soft one, ~ if it slides, - for a rest, | after each bar."""
    notes, step, bar = [], Fraction(0), BEATS * steps
    plain = lambda number: int(number) if number == int(number) else float(number)
    for token in text.split():
        if token == "|":
            if step % bar:
                raise Mistake(f"{where}: a bar line after {plain(step % bar)} of {bar} steps, in bar {step // bar + 1}")
            continue
        found = re.fullmatch(r"([^:]+):(\d+(?:\.\d+|/[1-9]\d*)?)([!?]?)(~?)", token)
        length = Fraction(found[2]) if found else 0
        if not length:
            raise Mistake(f"{where}: can't read \"{token}\"")
        if found[1] != "-":
            chord = [midi(name) for name in found[1].split("+")]
            if notes and notes[-1][4] and len(chord) != len(notes[-1][2]):
                raise Mistake(f"{where}: a chord slides into one with more or fewer notes, in bar {step // bar + 1}")
            notes.append((plain(step), plain(length), chord, {"!": 1.0, "": 0.7, "?": 0.35}[found[3]], bool(found[4])))
        elif notes and notes[-1][4] and not rested:
            raise Mistake(f"{where}: a note slides into a rest, in bar {step // bar + 1}")
        step, rested = step + length, found[1] == "-"
    if step != bars * bar:
        raise Mistake(f"{where}: lasts {plain(step)} steps, not {bars * bar}")
    if notes and notes[-1][4]:
        raise Mistake(f"{where}: its last note has none to slide into")
    return notes


def rings(notes, number, note, hand):
    """How many steps a string rings that is plucked in the `number`th of a voice's notes, as score() has them: on through
    the ones that follow, until it is plucked again, a rest comes, or its hand takes the next chord, as it does after every
    `hand` steps."""
    at, length, *_ = notes[number]
    ends, leaves = at + length, (at // hand + 1) * hand
    for later, lasts, chord, *_ in notes[number + 1 :]:
        if later > ends + 1e-6 or later >= leaves or note in chord:
            break
        ends = later + lasts
    return min(ends, leaves) - at


def slid(notes, number, place):
    """Where a finger slides on the string it plucked for the `number`th of a voice's notes, on through those that follow
    without a pluck of their own: [(how many steps later, how many semitones up), ...], and how many steps it all lasts."""
    at, _, chord, *_ = notes[number]
    places = []
    while notes[number][4]:
        number += 1
        places.append((notes[number][0] - at, notes[number][2][place] - chord[place]))
    return places, notes[number][0] + notes[number][1] - at


def pattern_of(text):
    return re.sub(r"[\s|]", "", text)  # Spaces and | are for the eye


def length_of(line):
    """How many steps a line of a beat is written for."""
    return int(sum(map(float, re.findall(r":([\d.]+)", line["chops"])))) if "chops" in line else len(pattern_of(line["hits"]))


def lighter(line):
    """A line as the light version of its beat plays it: without what is below its "light" hertz, if it has any."""
    return {**line, "cut": [line["light"], *line.get("cut", [None, None])[1:]]} if "light" in line else line


def strokes(text, bars, where, steps=STEPS):
    """The hits of a drum line, each (step, strength), as Phazite Sounds' recipes write them: X accented, x a hit, o a
    ghost note, r two half as long, . nothing; and t three and f four in the time of a step, and T three in the time of
    this one and the next, which is a rest. A shorter pattern is repeated."""
    pattern = pattern_of(text)
    whole = bars * BEATS * steps
    if not pattern or set(pattern) - set(MARKS) or whole % len(pattern):
        raise Mistake(f"{where}: \"hits\" must hold {' '.join(MARKS)} only, and fit {whole} steps a whole number of times")
    if re.search(r"T[^.]", pattern + pattern[0]):
        raise Mistake(f"{where}: a T lasts two steps, so the next one is a rest")
    return [(step + later, strength) for step, mark in enumerate(pattern * (whole // len(pattern))) for later, strength in MARKS[mark]]


def gates(text):
    """How much of a sound each mark of a "gate" lets through, as loud as the mark is in a drum line, or None for a -, which
    goes on from the one before."""
    return [None if mark == "-" else sum(strength for _, strength in MARKS[mark]) for mark in pattern_of(text)]


def _look_at_gate(table, bars, where):
    """Stops at a gate that would be somewhere else in its pattern when the loop starts again."""
    whole = bars * BEATS * STEPS
    if "gate" in table and whole % len(pattern_of(table["gate"])):
        raise Mistake(f"{where}: a \"gate\" must fit {whole} 16ths a whole number of times")


def chops(text, bars, where, steps=STEPS):
    """The pieces of a break in their new order, each (step, length in steps, from which step of the break, strength,
    semitones up, whether it is backwards). Written as "0:4 10:2? 12:1+3 12:1< -:4 |": the step of the break where a piece
    starts and how many steps it lasts, ? for a soft one, + or - so many semitones, < for backwards, - for a rest, | after
    each bar. A shorter pattern is repeated."""
    pieces, at, bar, whole = [], 0.0, BEATS * steps, bars * BEATS * steps
    for token in text.split():
        if token == "|":
            if at % bar:
                raise Mistake(f"{where}: a bar line after {at % bar:g} of {bar} steps, in bar {int(at // bar) + 1}")
            continue
        found = re.fullmatch(r"(-|\d+):(\d+(?:\.5)?)(\??)([+-]\d+)?(<?)", token)
        if not found or not float(found[2]) or (found[1] == "-" and (found[3] or found[4] or found[5])):
            raise Mistake(f"{where}: can't read \"{token}\"")
        if found[1] != "-":
            pieces.append((at, float(found[2]), int(found[1]), 0.5 if found[3] else 1.0, int(found[4] or 0), bool(found[5])))
        at += float(found[2])
    if not pieces or whole % at:
        raise Mistake(f"{where}: \"chops\" last {at:g} steps, and must fit {whole} a whole number of times")
    return [(at * turn + first, *piece) for turn in range(int(whole // at)) for first, *piece in pieces]


def late(group, at):
    """How many steps late a beat's or a set's swing or feel makes the step `at`. What is between two steps, as the second
    half of a roll is, stays as far on its way from the one to the other."""
    if at % 1:
        return late(group, at // 1) * (1 - at % 1) + late(group, at // 1 + 1) * (at % 1)
    if "feel" in group:
        return group["feel"][int(at) % len(group["feel"])]
    return group.get("swing", 0.0) if at % 2 == 1 else 0.0


class InstrumentPack:
    """One of this repository's instrument packs, by its folder's name: what it is called once it is made, and which
    recordings each of its files was made from, as its sources.json lists them."""

    def __init__(self, folder):
        self.folder = REPOSITORY / folder
        listed = json.loads(self._listed(self.folder))
        self.name, self.sources = listed["pack"], {sound["file"]: sound["sources"] for sound in listed["sounds"]}

    @staticmethod
    def _listed(folder):
        return (folder / "sources.json").read_text(encoding="utf-8")

    def missing(self, sources):
        """What to do before a sound can be made with it: make.py must have made it, as it is now, among the `sources`."""
        try:
            if self._listed(Path(sources) / self.name) == self._listed(self.folder):
                return None
        except OSError:
            pass
        return f"{Path(sources) / self.name} isn't there, or isn't the one in {self.folder.name}/: make it with python tools/instruments/make.py {self.folder.name} <its own sources> {sources}"


class Pack:
    """A pack's recipes, checked."""

    def __init__(self, folder):
        self.folder = Path(folder)
        try:
            self.data = json.loads((self.folder / "recipes.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise Mistake(f"{self.folder / 'recipes.json'}: {error}") from error
        _look(self.data, TOP, "recipes.json", ("about", "pack", "collections", "sounds"))
        self.pack = self.data["pack"]
        wordless = any("word" not in group for group in self.data.get("beats", []) + self.data.get("sets", []))
        _look(self.pack, PACK, "pack", ("name", "version", "date", "folders") + (("word",) if wordless else ()))
        for folder, loud in self.pack["folders"].items():
            if not _right(loud, NUMBER):
                raise Mistake(f"pack: \"folders\" gives the loudness of each folder's sounds, in LUFS, not {folder}'s")
        for part, allowed, needed in (("collections", COLLECTION, tuple(key for key in COLLECTION if key != "inside")), ("recordings", RECORDING, ("take", "title", "author")),
                                      ("halls", HALL, ("seconds",)), ("kits", KIT, ("hard",)), ("breaks", BREAK, ("take", "bpm")),
                                      ("instruments", INSTRUMENT, ("take", "notes", "loud")),
                                      ("synths", SYNTH, ())):
            setattr(self, part, self.data.get(part, {}))
            for name, table in getattr(self, part).items():
                if "pack" in table and part in ("instruments", "kits"):
                    _look(table, *((PACKED, f"{part}: {name}", ("pack", "file")) if part == "instruments" else (DRUM, f"{part}: {name}", ("pack", "file", "key"))))
                elif part == "halls" and "take" in table:
                    _look(table, RECORDED_HALL, f"{part}: {name}")
                else:
                    _look(table, allowed, f"{part}: {name}", needed)
        self._open_packs()
        for name in self.instruments.keys() & self.synths.keys():
            raise Mistake(f"synths: {name}: an instrument has this name too")
        for name, table in self.instruments.items():
            for word in ("early", "short"):
                if "lead" in table and word in table:
                    raise Mistake(f"instruments: {name}: \"lead\" is for a slow start that is kept, not with \"{word}\"")
            for word in ("vibrato", "slide"):
                if table.get("stroke") and word in table:
                    raise Mistake(f"instruments: {name}: \"{word}\" is for notes, not for a \"stroke\"")
        for name, table in self.synths.items():
            if ("waves" in table) == ("string" in table):
                raise Mistake(f"synths: {name}: needs its \"waves\", or a \"string\"")
            if "string" in table:
                _look(table["string"], STRING, f"synths: {name}: string")
                for word in OF_WAVES:
                    if word in table:
                        raise Mistake(f"synths: {name}: \"{word}\" is for a synth with \"waves\"")
            for word in ("vibrato", "bend", "wide"):
                if table.get("mono") and word in table:
                    raise Mistake(f"synths: {name}: \"{word}\" is for a synth that isn't \"mono\"")
            sharp = table.get("filter", (0, 1, 0))[1]
            if sharp <= 0 or (table.get("mono") and sharp > 1):
                raise Mistake(f"synths: {name}: its \"filter\" is {sharp} sharp, and takes " + ("0 to 1" if table.get("mono") else "more than 0"))
        self.own = {sound["file"]: dict(sound, kind="sound") for sound in self.data["sounds"] if "file" in sound}  # What a kit or a layer may play besides recordings
        self._look_at_places()
        every = self._one_shots() + self._beats() + self._sets()
        names = [sound["file"].lower() for sound in every]
        for name in names:
            if names.count(name) > 1:
                raise Mistake(f"{name}: two sounds have this name")
        for sound in every:
            if sound["file"].rpartition("/")[0] not in self.pack["folders"]:
                raise Mistake(f"{sound['file']}: its folder isn't among the pack's \"folders\"")
        self.sounds = [sound for sound in every if not sound.get("hidden")]  # What the pack holds

    # What the recipes hold --------------------------------------------------------------------------------------------

    def _open_packs(self):
        """Reads the instrument packs that instruments and drums are from: `packs` by their names, and what their SFZ files
        have, of the instruments in `packed` and of the drums in `drums`."""
        folders, self.packs, self.packed, self.drums = {}, {}, {}, {}
        for part, name, table in [(part, *item) for part in ("instruments", "kits") for item in getattr(self, part).items()]:
            if "pack" not in table:
                continue
            try:
                if not re.fullmatch(r"[a-z-]+", table["pack"]) or "/" in table["file"]:
                    raise ValueError("\"pack\" is a folder of this repository, and \"file\" an SFZ file in it")
                pack = folders[table["pack"]] = folders.get(table["pack"]) or InstrumentPack(table["pack"])
                self.packs[pack.name] = pack
                if part == "instruments":
                    self.packed[name] = pack, sfz.Instrument(pack.folder / table["file"])
                else:
                    self.drums[name] = pack, sfz.Drum(pack.folder / table["file"], midi(table["key"]))
            except (OSError, ValueError, KeyError) as error:
                raise Mistake(f"{part}: {name}: {error}") from error
            if not all(isinstance(velocity, int) and 1 <= velocity <= 127 for velocity in table.get("velocities", VELOCITIES)):
                raise Mistake(f"{part}: {name}: \"velocities\" are whole numbers from 1 to 127")

    def _look_at_places(self):
        for name, instrument in self.instruments.items():
            for field in re.findall(r"{(\w+)}", instrument.get("take", "")):
                if field not in ("note", "layer", "turn"):
                    raise Mistake(f"instruments: {name}: \"take\" doesn't know {{{field}}}")
        for sound in self._everything_with_takes():
            for take in sound:
                self.place(take)

    def _everything_with_takes(self):
        for kit in self.kits.values():
            yield [take for strength in ("hard", "medium", "soft") for take in kit.get(strength, []) if take not in self.own]
        yield [table["take"] for table in self.breaks.values()]
        yield [table["take"] for table in self.halls.values() if "take" in table]
        yield list(self.recordings)

    def _look_at_whole(self, table, where):
        if "hall" in table and table["hall"] not in self.halls:
            raise Mistake(f"{where}: no hall is called \"{table['hall']}\"")
        if "loop" in table and "cross" not in table:
            raise Mistake(f"{where}: \"loop\" needs \"cross\", how long its end fades into its start")
        if "apart" in table and ("loop" not in table or len(table["apart"]) != 2):
            raise Mistake(f"{where}: \"apart\" is for a \"loop\", and holds how many seconds later its right side plays, and its width")

    def _look_at_group(self, group, allowed, where, needed):
        _look(group, allowed, where, needed)
        if group.get("steps", STEPS) not in (3, 4):
            raise Mistake(f"{where}: \"steps\" is 4 to a beat, 16ths, or 3, for a 12/8 feel")
        if "swing" in group and ("feel" in group or group.get("steps") == 3):
            raise Mistake(f"{where}: \"swing\" is for 16ths without a \"feel\"")
        feel = group.get("feel", [0.0])
        if "feel" in group and len(feel) not in (group.get("steps", STEPS), BEATS * group.get("steps", STEPS)) or feel[0] != 0 or max(map(abs, feel)) > 0.5:
            raise Mistake(f"{where}: \"feel\" says how late each step of a beat, or of a bar, is, half a step at most, and 0 for the first")
        self._look_at_whole(group, where)

    def _look_at_layer(self, layer, where):
        kind = layer_kind(layer, where)
        _look(layer, {**LAYERS[kind], **TONE, **PLACE}, where, {"take": (), "takes": (), "kit": (), "play": ("notes", "seconds"),
                                                       "tones": ("seconds", "partials")}.get(kind, ("seconds",)))
        self._look_at_whole(layer, where)
        if kind == "kit" and layer["kit"] not in self.drums:
            raise Mistake(f"{where}: no drum of an instrument pack's kit is called \"{layer['kit']}\"")
        if kind == "play":
            self._look_at_player(layer, where)
            for name in layer["notes"].split():
                self._look_at_note(layer["play"], midi(name), 1.0, where)
        for take in taken(layer):
            if take not in self.own:
                self.place(take)
        for names in (layer.get("notes") if kind == "play" else layer.get(kind) if kind in ("saws", "tones") else "") .split():
            midi(names)

    def _look_at_own(self, file, above=()):
        """Stops at a sound that is made from itself."""
        if file in above:
            raise Mistake(f"{file}: it is made from itself")
        for take in (take for layer in self.own[file]["layers"] for take in taken(layer) if take in self.own):
            self._look_at_own(take, (*above, file))

    def _look_at_player(self, table, where):
        """Whether an instrument or a synth has the name that a table says to "play"."""
        if table["play"] not in self.instruments and table["play"] not in self.synths:
            raise Mistake(f"{where}: no instrument or synth is called \"{table['play']}\"")
        for word in ("players", "release", "lead"):
            if word in table and table["play"] in self.synths:
                raise Mistake(f"{where}: \"{word}\" is for an instrument: a synth has \"voices\" and \"adsr\"")
        if "lead" in table and "lead" not in self.instruments[table["play"]]:
            raise Mistake(f"{where}: \"lead\" is for an instrument with a \"lead\"")
        if "turn" in table and "filter" not in self.synths.get(table["play"], {}):
            raise Mistake(f"{where}: \"turn\" is for a synth with a \"filter\"")

    def _look_at_note(self, name, note, strength, where):
        """Whether an instrument from an instrument pack has a MIDI note: any other plays its nearest recording."""
        if name in self.packed and not self.packed[name][1].plays(note, self._velocity(name, strength), 0):
            raise Mistake(f"{where}: {name} has no {named(note)}")

    def _look_at_line(self, notes, player, where):
        """Whether a player can play a voice's notes: a synth that is "mono" plays one at a time, and no other synth slides,
        nor does a stroke over the strings."""
        alone = self.synths.get(player["play"], {}).get("mono")
        if alone and any(len(chord) > 1 for _, _, chord, *_ in notes):
            raise Mistake(f"{where}: {player['play']} is \"mono\": it plays no chords")
        if (player["play"] in self.synths and not alone or self.instruments.get(player["play"], {}).get("stroke")) and any(slides for *_, slides in notes):
            raise Mistake(f"{where}: a note slides (~), which a synth only does if it is \"mono\", and a \"stroke\" never")
        if player.get("hand", 1) <= 0:
            raise Mistake(f"{where}: \"hand\" is how many steps a hand holds a chord")
        for _, _, chord, strength, _ in notes:
            for note in chord:
                self._look_at_note(player["play"], note + player.get("up", 0), strength, where)

    def _one_shots(self):
        for sound in self.data["sounds"]:
            where = sound.get("file", "a sound without a \"file\"")
            _look(sound, SOUND, where, ("file", "about", "layers"))
            self._look_at_whole(sound, where)
            for number, layer in enumerate(sound["layers"], 1):
                self._look_at_layer(layer, f"{where}: layer {number}")
        for file in self.own:
            self._look_at_own(file)
        played = {take for kit in self.kits.values() for strength in ("hard", "medium", "soft") for take in kit.get(strength, [])}
        played.update(take for sound in self.data["sounds"] for layer in sound["layers"] for take in taken(layer))
        for sound in self.data["sounds"]:
            if sound.get("hidden") and sound["file"] not in played:
                raise Mistake(f"{sound['file']}: it is \"hidden\", and nothing plays it")
        return [dict(sound, kind="sound") for sound in self.data["sounds"]]

    def _beats(self):
        """Each beat makes three loops: all of it, without its low drums, and a fill, as long as the longest of its lines."""
        loops = []
        for beat in self.data.get("beats", []):
            where = f"the beat {beat.get('name')}"
            self._look_at_group(beat, BEAT, where, ("name", "bpm", "bars", "about", "lines", "fill"))
            word, steps = beat.get("word", self.pack.get("word")), beat.get("steps", STEPS)
            for name, lines, about in (("", beat["lines"], beat["about"]),
                                       (" Light", [lighter(line) for line in beat["lines"] if not line.get("low")], f"{beat['about']}, without the low drums"),
                                       (" Fill", beat["fill"], f"{beat['about']}, as a fill")):
                bars, first = beat["bars"], beat["fill" if name == " Fill" else "lines"][0]
                for line in lines:
                    kind, played, other = ("break", "chops", ("kit", "hits")) if "break" in line else ("kit", "hits", ("break", "chops"))
                    _look(line, LINE, where, (kind, played))
                    self._look_at_whole(line, where)
                    if any(word in line for word in other):
                        raise Mistake(f"{where}: a line has a \"kit\" and its \"hits\", or a \"break\" and its \"chops\"")
                    if line[kind] not in getattr(self, kind + "s"):
                        raise Mistake(f"{where}: no {kind} is called \"{line[kind]}\"")
                    if "duck" in line and "hits" not in first:
                        raise Mistake(f"{where}: \"duck\" is for a beat whose first line has \"hits\", its kick")
                if name == " Fill":
                    bars = max(1, max((length_of(line) for line in lines), default=0) // (BEATS * steps))
                for line in lines:
                    _look_at_gate(line, bars, where)
                    if "break" in line:
                        chops(line["chops"], bars, f"{where}: {line['break']}", steps)
                    else:
                        strokes(line["hits"], bars, f"{where}: {line['kit']}", steps)
                loops.append({**beat, "kind": "beat", "bars": bars, "lines": lines, "about": about, "kick": first.get("hits"),
                              "file": f"Loops/Drums/{word} {beat['name']} Percussion{name} {beat['bpm']} BPM"})
        return loops

    def _sets(self):
        """Each set makes a loop, and a MIDI file, of each of its parts."""
        loops = []
        for group in self.data.get("sets", []):
            where = f"the set {group.get('name')}"
            self._look_at_group(group, SET, where, ("name", "bpm", "key", "bars", "about", "parts"))
            signature(group["key"])
            word = group.get("word", self.pack.get("word"))
            for part, table in group["parts"].items():
                if part not in PARTS:
                    raise Mistake(f"{where}: a part is {', '.join(PARTS)}, not {part}")
                _look(table, PART, f"{where}: {part}", ("voices",))
                self._look_at_whole(table, f"{where}: {part}")
                for voice in table["voices"]:
                    _look(voice, VOICE, f"{where}: {part}", ("notes", "with"))
                    notes = score(voice["notes"], group["bars"], f"{where}: {part}", group.get("steps", STEPS))
                    for player in voice["with"]:
                        _look(player, PLAYER, f"{where}: {part}", ("play",))
                        self._look_at_whole(player, f"{where}: {part}")
                        _look_at_gate(player, group["bars"], f"{where}: {part}")
                        self._look_at_player(player, f"{where}: {part}")
                        self._look_at_line(notes, player, f"{where}: {part}")
                whole = {key: value for key, value in group.items() if key != "parts"}
                loops.append({**whole, **table, "kind": "part", "part": part, "about": f"{group['about']}: the {part.lower()}",
                              "file": f"Loops/{'Melody' if part in ('Arp', 'Lead') else part}/{word} {group['name']} {part} {group['bpm']} BPM {group['key']}"})
        return loops

    # Where recordings are ---------------------------------------------------------------------------------------------

    def place(self, take):
        """(collection, path in it, recording or None) of a take: the name of a recording, or "collection:path". The
        recordings of an instrument pack are in the folder that has its name."""
        recording = self.recordings.get(take)
        collection, _, path = (recording["take"] if recording else take).partition(":")
        if collection in self.packs and path in self.packs[collection].sources:
            return collection, path, None
        if collection not in self.collections or not path:
            raise Mistake(f"\"{take}\" is neither a recording's name nor a collection's path")
        if path.startswith("/") or ".." in path.split("/") or "\\" in path:
            raise Mistake(f"\"{take}\" leaves its collection's folder")
        if "{page}" in self.collections[collection]["licenceEvidence"] and not (recording and "page" in recording):
            raise Mistake(f"\"{take}\" needs the \"page\" that shows its licence")
        if "{row}" in self.collections[collection]["download"] and not (recording and "row" in recording):
            raise Mistake(f"\"{take}\" needs the \"row\" where its collection keeps it")
        return collection, path, recording

    def source(self, take):
        """What sources.json says of a recording, but for its SHA-256."""
        collection, path, recording = self.place(take)
        about = self.collections[collection]
        evidence = about["licenceEvidence"].replace("{file}", name_of(path))
        return {"title": f"{recording['title']}, from {about['title']}" if recording else f"{about['title']}: {name_of(path)}",
                "author": recording["author"] if recording else about["author"],
                "url": filled(about["url"], path), "licence": "CC0-1.0",
                "licenceEvidence": evidence.replace("{page}", recording["page"]) if recording and "page" in recording else evidence}

    def sources(self, sound):
        """What sources.json says of the recordings that a sound is made from, each once: [(take, source), ...]. Those of an
        instrument pack have their SHA-256 there already."""
        found = {}
        for take in self.takes(sound):
            collection, path, _ = self.place(take)
            for source in self.packs[collection].sources[path] if collection in self.packs else [self.source(take)]:
                found.setdefault(tuple(source.items()), (take, source))
        return list(found.values())

    def address(self, take):
        """Where a recording is downloaded from."""
        collection, path, recording = self.place(take)
        return filled(self.collections[collection]["download"], path, recording)

    def strings(self, name, notes):
        """The notes of a chord that an instrument plays one by one: a recording of a "stroke" over all the strings is one
        for the whole chord."""
        return notes[:1] if self.instruments.get(name, {}).get("stroke") else notes

    def _velocity(self, name, strength):
        """How hard an instrument from an instrument pack is struck by a soft, a plain or a strong note."""
        return self.instruments[name].get("velocities", VELOCITIES)[0 if strength < 0.5 else 1 if strength < 0.8 else 2]

    def played(self, name, note, strength, turn, players=1):
        """What an instrument's players play a MIDI note with, struck for the `turn`th time: [(take, what else is to be known
        of it, which player plays it), ...]. Of a recording of this pack that is its own note, and of an instrument pack's
        how many semitones up it plays, how loud it is and where it stands (sfz.py)."""
        if name in self.packed:
            pack, instrument = self.packed[name]
            return [(f"{pack.name}:{path}", how, who) for who in range(players) for path, *how in instrument.plays(note, self._velocity(name, strength), turn + who)]
        return [(*self.chosen(name, note, strength, turn + who, who), who) for who in range(players)]

    def played_at_once(self, layer, number, note):
        """What a one-shot's "play" layer plays its `number`th MIDI note with, as played() has it. An instrument pack's
        plays each with its first take, which is the note's own recording."""
        turn = 0 if layer["play"] in self.packed else number
        return self.played(layer["play"], note, 0.3 if layer.get("softly") else 1.0, turn, layer.get("players", 1))

    def chosen(self, name, note, strength, turn, player):
        """The recording an instrument plays a MIDI note with, and that recording's own note. Each further player in a
        section takes the next nearest recording, so that together they sound like several people."""
        instrument = self.instruments[name]
        choices = []
        for written in instrument["notes"].split():
            pitch, _, layer = written.partition(":")
            own = midi(pitch[0].upper() + pitch[1:]) + 12 * instrument.get("octave", 0)  # Its files may have "eb2"
            choices.append((abs(own - note + 0.1), own, pitch, int(layer) if layer else instrument["loud"]))
        _, own, pitch, layer = sorted(choices)[min(player, len(choices) - 1)]
        if strength < 0.5 and "soft" in instrument:
            layer = instrument["soft"]
        turns = instrument.get("turns", [1])
        key = own - 12 * instrument.get("octave", 0)
        return instrument["take"].format(note=pitch, key=key, layer=layer, turn=turns[turn % len(turns)]), note if instrument.get("stroke") else own

    def kicks(self, beat):
        """When the first line of a beat is played, in seconds: what its other lines give way to."""
        steps = beat.get("steps", STEPS)
        step = 60.0 / beat["bpm"] / steps
        return [(at + late(beat, at)) * step for at, _ in strokes(beat["kick"], beat["bars"], beat["file"], steps)]

    # Which recordings a sound needs -----------------------------------------------------------------------------------

    def events(self, sound):
        """What a loop plays: for the kits of a beat (seconds, strength, line, take, its line's number, and of a drum of an
        instrument pack what hits() says), for a part (seconds, length, MIDI note, strength, player's table, what played()
        says, whether it slides); a synth needs no takes. An instrument's note that slides lasts as long as all those it
        slides to, and says where they are: [(how many seconds later, how many semitones up), ...]."""
        steps = sound.get("steps", STEPS)
        step = 60.0 / sound["bpm"] / steps
        if sound["kind"] == "beat":
            drummed = collections.Counter()
            hits = [hit for number, line in enumerate(sound["lines"]) if "break" not in line for hit in self._hits(sound, line, number, drummed)]
            whole = sound["bars"] * BEATS * steps * step
            for *hit, how, drum in hits:
                if drum and drum[1].off_by is not None:  # Another hit of the same kit, in this round of the loop or the next, may stop it
                    after = [(at - hit[0]) % whole for at, *_, other in hits if other and other[0] == drum[0] and other[1].group == drum[1].off_by and at != hit[0]]
                    how = (*how[:3], min(after, default=None))
                yield *hit, how
        else:
            for voice in sound["voices"]:
                line, struck = score(voice["notes"], sound["bars"], sound["file"], steps), collections.Counter()
                for number, (at, length, notes, strength, slides) in enumerate(line):
                    for player in voice["with"]:
                        loud, recorded = min(strength, 0.4) if player.get("softly") else strength, player["play"] not in self.synths
                        if recorded and number and line[number - 1][4]:
                            continue  # The string that the note before it plucked is still ringing, or its singer still singing
                        for place, note in enumerate(self.strings(player["play"], notes)):
                            up, lasts = note + player.get("up", 0), rings(line, number, note, player["hand"]) if "hand" in player else length
                            places = slides
                            if recorded:
                                places, lasts = slid(line, number, place) if slides else ([], lasts)
                                places = [((later + late(sound, at + later) - late(sound, at)) * step, semitones) for later, semitones in places]
                            # The takes of an instrument pack's key take turns each time that it is struck, as in a sampler
                            turn = struck[id(player), up] if player["play"] in self.packed else number
                            struck[id(player), up] += 1
                            takes = [] if player["play"] in self.synths else self.played(player["play"], up, loud, turn, player.get("players", 1))
                            swung, strummed = late(sound, at) * step, place * player.get("strum", 0.0)
                            yield (at * step + swung + strummed, lasts * step + late(sound, at + lasts) * step - swung - strummed, up, strength, player,
                                   takes, places)

    def one_hit(self, layer):
        """What a one-shot's layer that hits a drum of an instrument pack's kit plays: its takes, each with how, as _hits()
        has it."""
        (pack, drum), kit = self.drums[layer["kit"]], self.kits[layer["kit"]]
        velocity = kit.get("velocities", VELOCITIES)[0 if layer.get("softly") else -1]
        return [(f"{pack.name}:{path}", (*how, None)) for path, *how in drum.plays(velocity, 0)]

    def _hits(self, beat, line, number, drummed):
        """What a line of a beat plays, as events() has it, and then, for a drum of an instrument pack's kit, how: how many
        semitones up, how loud, where, and after how many seconds another drum of the kit stops it, which events() knows; and
        which drum of which file it is. `drummed` counts how often each drum was struck, as its takes take turns."""
        steps = beat.get("steps", STEPS)
        step, kit, played = 60.0 / beat["bpm"] / steps, self.kits[line["kit"]], {}
        for at, strength in strokes(line["hits"], beat["bars"], beat["file"], steps):
            word, when = "hard" if strength > 0.8 else "medium" if strength > 0.45 else "soft", at * step + late(beat, at) * step
            if line["kit"] in self.drums:
                pack, drum = self.drums[line["kit"]]
                turn = drummed[pack.name, kit["file"], drum.key]
                drummed[pack.name, kit["file"], drum.key] += 1
                for path, *how in drum.plays(kit.get("velocities", VELOCITIES)[("soft", "medium", "hard").index(word)], turn):
                    yield when, strength, line, f"{pack.name}:{path}", number, (*how, None), ((pack.name, kit["file"]), drum)
            else:
                takes = kit.get(word) or kit.get("medium") or kit["hard"]
                played[word] = played.get(word, -1) + 1
                yield when, strength, line, takes[played[word] % len(takes)], number, None, None

    def takes(self, sound):
        """The recordings a sound is made from, each once, in the order they are used, and then those of its halls."""
        found = []
        if sound["kind"] == "beat":
            for take in dict.fromkeys(event[3] for event in self.events(sound)):
                found += self.takes(self.own[take]) if take in self.own else [take]
            found += [self.breaks[line["break"]]["take"] for line in sound["lines"] if "break" in line]
        elif sound["kind"] == "part":
            found = [take for event in self.events(sound) for take, *_ in event[5]]
        else:
            for layer in sound["layers"]:
                for take in taken(layer):
                    found += self.takes(self.own[take]) if take in self.own else [take]
                if "kit" in layer:
                    found += [take for take, _ in self.one_hit(layer)]
                if layer.get("play") in self.instruments:
                    for number, note in enumerate(self.strings(layer["play"], layer["notes"].split())):
                        found += [take for take, *_ in self.played_at_once(layer, number, midi(note))]
        placed = [sound, *sound.get("lines", []), *sound.get("layers", []), *(player for voice in sound.get("voices", []) for player in voice["with"])]
        found += [self.halls[table["hall"]]["take"] for table in placed if "hall" in table and "take" in self.halls[table["hall"]]]
        return list(dict.fromkeys(found))

    def all_takes(self):
        return list(dict.fromkeys(take for sound in self.sounds for take in self.takes(sound)))
