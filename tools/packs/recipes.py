# SPDX-License-Identifier: CC0-1.0
"""Reads a pack's recipes.json, stops at what it doesn't know, and says which recordings each sound is made from.

It needs Python alone, so that the check on GitHub (check.py) and the download (fetch.py) read the recipes just as the
renderer (render.py) does. tools/packs/README.md explains the recipes; the tables below are all that they may hold.
"""
import json
import re
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote

BEATS = 4  # Beats in a bar, and steps in a beat: every loop is in 4/4, written in 16ths unless its "steps" says otherwise
STEPS = 4

NUMBER, WHOLE, TEXT, FLAG, SIDE = "a number", "a whole number", "a text", "true or false", "\"left\" or \"right\""
PAIRS, NUMBERS, TEXTS, TABLE, TABLES = "a list of pairs", "a list of numbers", "a list of texts", "a table", "a list of tables"
TWO, THREE, FOUR, FIVE = "a list of 2 numbers", "a list of 3 numbers", "a list of 4 numbers", "a list of 5 numbers"
FOURS, WAVES = "a list of lists of 4 numbers", "a list of waves, each its shape, semitones, cents and decibels"
VOWELS = "a list of seconds and vowels, each i, e, a, o or u"

# What is read of a recording. Then what is done to it, or to a made sound, and where it is put, in the order in which it is done.
READ = {"start": NUMBER, "length": NUMBER, "side": SIDE}
TONE = {
    "pitch": NUMBER, "beside": NUMBER, "stretch": NUMBER, "grains": TWO, "reverse": FLAG,
    "scratch": PAIRS, "glide": PAIRS, "wow": TWO, "cut": NUMBERS, "bands": "bands", "open": PAIRS, "thin": PAIRS, "sharp": NUMBER, "vowels": VOWELS, "phaser": FOUR,
    "drive": NUMBER, "squash": NUMBER, "crush": TWO, "shape": PAIRS, "pulse": NUMBERS, "rise": NUMBER, "fall": NUMBER,
}
PLACE = {"ensemble": FLAG, "chorus": TWO, "echo": THREE, "width": NUMBER, "pan": NUMBER, "hall": TEXT, "wet": NUMBER,
         "level": NUMBER, "delay": NUMBER}
LAYERS = {
    "take": {"take": TEXT, "times": PAIRS, **READ},
    "takes": {"takes": TEXTS, "loose": NUMBER, "wide": NUMBER, "times": PAIRS, **READ},
    "play": {"play": TEXT, "notes": TEXT, "seconds": NUMBER, "players": WHOLE, "strum": NUMBER, "softly": FLAG, "release": NUMBER, "lead": NUMBER, "times": PAIRS},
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
SOUND = {"file": TEXT, "about": TEXT, "layers": TABLES, **WHOLE_SOUND}
GROUP = {"word": TEXT, "name": TEXT, "bpm": WHOLE, "bars": WHOLE, "steps": WHOLE, "swing": NUMBER,
         "feel": NUMBERS, "loose": NUMBER, "about": TEXT}
BEAT = {**GROUP, "lines": TABLES, "fill": TABLES, **WHOLE_SOUND}
LINE = {"kit": TEXT, "hits": TEXT, "break": TEXT, "chops": TEXT, "low": FLAG, "light": NUMBER, "duck": TWO, **TONE, **PLACE}
SET = {**GROUP, "key": TEXT, "parts": TABLE, **WHOLE_SOUND}
PART = {"voices": TABLES, "duck": THREE, "loose": NUMBER, **WHOLE_SOUND}
VOICE = {"notes": TEXT, "with": TABLES}
PLAYER = {"play": TEXT, "up": WHOLE, "players": WHOLE, "strum": NUMBER, "hold": NUMBER, "release": NUMBER, "softly": FLAG, "turn": PAIRS,
          **TONE, **PLACE}
KIT = {"hard": TEXTS, "medium": TEXTS, "soft": TEXTS, "level": NUMBER, **READ, **TONE}
BREAK = {"take": TEXT, "bpm": NUMBER, "level": NUMBER, **READ, **{word: kind for word, kind in TONE.items() if word not in ("stretch", "grains", "reverse", "scratch", "glide", "wow")}}
INSTRUMENT = {"take": TEXT, "notes": TEXT, "octave": WHOLE, "loud": WHOLE, "soft": WHOLE, "turns": NUMBERS, "short": FLAG,
              "early": NUMBER, "lead": NUMBER, "untuned": FLAG, "level": NUMBER, **READ, **TONE}
SYNTH = {"waves": WAVES, "string": TABLE, "voices": WHOLE, "spread": NUMBER, "wide": NUMBER, "drift": NUMBER, "in_step": FLAG, "duty": THREE,
         "fm": FOURS, "adsr": FOUR, "filter": THREE, "sweep": FIVE, "touch": NUMBER, "sway": TWO, "vibrato": THREE, "bend": TWO,
         "slide": NUMBER, "mono": FLAG, "level": NUMBER, **TONE}
STRING = {"pluck": NUMBER, "pickup": NUMBER, "pick": NUMBER, "rings": TWO, "stiff": NUMBER, "scrape": NUMBER}
COLLECTION = {"title": TEXT, "author": TEXT, "url": TEXT, "download": TEXT, "licenceEvidence": TEXT}
RECORDING = {"take": TEXT, "title": TEXT, "author": TEXT, "page": TEXT, "note": TEXT}
HALL = {"seconds": NUMBER, "size": NUMBER, "dark": NUMBER, "late": NUMBER, "early": NUMBER, "low_cut": NUMBER, "gate": NUMBER}
PACK = {"name": TEXT, "word": TEXT, "version": WHOLE, "date": TEXT, "folders": TABLE}
TOP = {"about": TEXT, "pack": TABLE, "collections": TABLE, "recordings": TABLE, "halls": TABLE, "instruments": TABLE,
       "synths": TABLE, "kits": TABLE, "breaks": TABLE, "sounds": TABLES, "beats": TABLES, "sets": TABLES}
PARTS = ("Bass", "Chords", "Arp", "Lead", "Melody")  # What a set of music may hold; an Arp and a Lead go in the Melody folder

SHAPES = ("saw", "pulse", "triangle", "sine", "noise")  # A synth's waves
OF_WAVES = ("voices", "spread", "wide", "drift", "in_step", "duty", "fm", "mono")  # What a synth with a string has no use for
MARKS = {"X": [(0, 1.0)], "x": [(0, 0.65)], "o": [(0, 0.3)], ".": [], "r": [(0, 0.55), (1 / 2, 0.45)],  # A drum line's: (steps later, strength) of its hits
         "t": [(0, 0.6), (1 / 3, 0.47), (2 / 3, 0.53)], "f": [(0, 0.6), (1 / 4, 0.46), (1 / 2, 0.54), (3 / 4, 0.5)],
         "T": [(0, 0.62), (2 / 3, 0.5), (4 / 3, 0.56)]}
NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


class Mistake(Exception):
    """A recipe that says something wrong. Its text says where, and what."""


def _right(value, kind):
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    numbers = lambda v, count: isinstance(v, list) and len(v) == count and all(map(number, v))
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
        VOWELS: lambda: isinstance(value, list) and value != [] and all(isinstance(v, list) and len(v) == 2 and number(v[0]) and v[1] in ("i", "e", "a", "o", "u") for v in value),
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


def midi(name):
    """The MIDI number of a note's name: C4 is 60."""
    found = re.fullmatch(r"([A-G])([#b]?)(-?\d)", name)
    if not found:
        raise Mistake(f"\"{name}\" isn't a note such as F#3")
    return NAMES[found[1]] + {"#": 1, "b": -1, "": 0}[found[2]] + 12 * (int(found[3]) + 1)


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
            notes.append((plain(step), plain(length), [midi(name) for name in found[1].split("+")], {"!": 1.0, "": 0.7, "?": 0.35}[found[3]], bool(found[4])))
        elif notes and notes[-1][4] and not rested:
            raise Mistake(f"{where}: a note slides into a rest, in bar {step // bar + 1}")
        step, rested = step + length, found[1] == "-"
    if step != bars * bar:
        raise Mistake(f"{where}: lasts {plain(step)} steps, not {bars * bar}")
    if notes and notes[-1][4]:
        raise Mistake(f"{where}: its last note has none to slide into")
    return notes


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
        for part, allowed, needed in (("collections", COLLECTION, tuple(COLLECTION)), ("recordings", RECORDING, ("take", "title", "author")),
                                      ("halls", HALL, ("seconds",)), ("kits", KIT, ("hard",)), ("breaks", BREAK, ("take", "bpm")),
                                      ("instruments", INSTRUMENT, ("take", "notes", "loud")),
                                      ("synths", SYNTH, ())):
            setattr(self, part, self.data.get(part, {}))
            for name, table in getattr(self, part).items():
                _look(table, allowed, f"{part}: {name}", needed)
        for name in self.instruments.keys() & self.synths.keys():
            raise Mistake(f"synths: {name}: an instrument has this name too")
        for name, table in self.instruments.items():
            for word in ("early", "short"):
                if "lead" in table and word in table:
                    raise Mistake(f"instruments: {name}: \"lead\" is for a slow start that is kept, not with \"{word}\"")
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
        self.sounds = self._one_shots() + self._beats() + self._sets()
        names = [sound["file"].lower() for sound in self.sounds]
        for name in names:
            if names.count(name) > 1:
                raise Mistake(f"{name}: two sounds have this name")
        for sound in self.sounds:
            if sound["file"].rpartition("/")[0] not in self.pack["folders"]:
                raise Mistake(f"{sound['file']}: its folder isn't among the pack's \"folders\"")

    # What the recipes hold --------------------------------------------------------------------------------------------

    def _look_at_places(self):
        for name, instrument in self.instruments.items():
            for field in re.findall(r"{(\w+)}", instrument["take"]):
                if field not in ("note", "layer", "turn"):
                    raise Mistake(f"instruments: {name}: \"take\" doesn't know {{{field}}}")
        for sound in self._everything_with_takes():
            for take in sound:
                self.place(take)

    def _everything_with_takes(self):
        for kit in self.kits.values():
            yield [take for strength in ("hard", "medium", "soft") for take in kit.get(strength, []) if take not in self.own]
        yield [table["take"] for table in self.breaks.values()]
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
        if "feel" in group and len(feel) != group.get("steps", STEPS) or feel[0] != 0 or max(map(abs, feel)) > 0.5:
            raise Mistake(f"{where}: \"feel\" says how late each step of a beat is, half a step at most, and 0 for the first")
        self._look_at_whole(group, where)

    def _look_at_layer(self, layer, where):
        kind = layer_kind(layer, where)
        _look(layer, {**LAYERS[kind], **TONE, **PLACE}, where, {"take": (), "takes": (), "play": ("notes", "seconds"),
                                                       "tones": ("seconds", "partials")}.get(kind, ("seconds",)))
        self._look_at_whole(layer, where)
        if kind == "play":
            self._look_at_player(layer, where)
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

    def _look_at_line(self, notes, player, where):
        """Whether a player can play a voice's notes: a synth that is "mono" plays one at a time, and it alone slides."""
        alone = self.synths.get(player["play"], {}).get("mono")
        if alone and any(len(chord) > 1 for _, _, chord, *_ in notes):
            raise Mistake(f"{where}: {player['play']} is \"mono\": it plays no chords")
        if not alone and any(slides for *_, slides in notes):
            raise Mistake(f"{where}: a note slides (~), which only a synth that is \"mono\" does")

    def _one_shots(self):
        for sound in self.data["sounds"]:
            where = sound.get("file", "a sound without a \"file\"")
            _look(sound, SOUND, where, ("file", "about", "layers"))
            self._look_at_whole(sound, where)
            for number, layer in enumerate(sound["layers"], 1):
                self._look_at_layer(layer, f"{where}: layer {number}")
        for file in self.own:
            self._look_at_own(file)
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
                        self._look_at_player(player, f"{where}: {part}")
                        self._look_at_line(notes, player, f"{where}: {part}")
                whole = {key: value for key, value in group.items() if key != "parts"}
                loops.append({**whole, **table, "kind": "part", "part": part, "about": f"{group['about']}: the {part.lower()}",
                              "file": f"Loops/{'Melody' if part in ('Arp', 'Lead') else part}/{word} {group['name']} {part} {group['bpm']} BPM {group['key']}"})
        return loops

    # Where recordings are ---------------------------------------------------------------------------------------------

    def place(self, take):
        """(collection, path in it, recording or None) of a take: the name of a recording, or "collection:path"."""
        recording = self.recordings.get(take)
        collection, _, path = (recording["take"] if recording else take).partition(":")
        if collection not in self.collections or not path:
            raise Mistake(f"\"{take}\" is neither a recording's name nor a collection's path")
        if path.startswith("/") or ".." in path.split("/") or "\\" in path:
            raise Mistake(f"\"{take}\" leaves its collection's folder")
        if "{page}" in self.collections[collection]["licenceEvidence"] and not (recording and "page" in recording):
            raise Mistake(f"\"{take}\" needs the \"page\" that shows its licence")
        return collection, path, recording

    def source(self, take):
        """What sources.json says of a recording, but for its SHA-256."""
        collection, path, recording = self.place(take)
        about = self.collections[collection]
        evidence = about["licenceEvidence"].replace("{file}", path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
        return {"title": f"{recording['title']}, from {about['title']}" if recording else f"{about['title']}: {path.rsplit('/', 1)[-1].rsplit('.', 1)[0]}",
                "author": recording["author"] if recording else about["author"],
                "url": about["url"] + quote(path), "licence": "CC0-1.0",
                "licenceEvidence": evidence.replace("{page}", recording["page"]) if recording and "page" in recording else evidence}

    def address(self, take):
        """Where a recording is downloaded from."""
        collection, path, _ = self.place(take)
        return self.collections[collection]["download"] + quote(path)

    def chosen(self, name, note, strength, turn, player):
        """The recording an instrument plays a MIDI note with, and that recording's own note. Each further player in a
        section takes the next nearest recording, so that together they sound like several people."""
        instrument = self.instruments[name]
        choices = []
        for written in instrument["notes"].split():
            pitch, _, layer = written.partition(":")
            own = midi(pitch) + 12 * instrument.get("octave", 0)
            choices.append((abs(own - note + 0.1), own, pitch, int(layer) if layer else instrument["loud"]))
        _, own, pitch, layer = sorted(choices)[min(player, len(choices) - 1)]
        if strength < 0.5 and "soft" in instrument:
            layer = instrument["soft"]
        turns = instrument.get("turns", [1])
        return instrument["take"].format(note=pitch, layer=layer, turn=turns[turn % len(turns)]), own

    def kicks(self, beat):
        """When the first line of a beat is played, in seconds: what its other lines give way to."""
        steps = beat.get("steps", STEPS)
        step = 60.0 / beat["bpm"] / steps
        return [(at + late(beat, at)) * step for at, _ in strokes(beat["kick"], beat["bars"], beat["file"], steps)]

    # Which recordings a sound needs -----------------------------------------------------------------------------------

    def events(self, sound):
        """What a loop plays: for the kits of a beat (seconds, strength, line, take, its line's number), for a part (seconds,
        length, MIDI note, strength, player's table, [(take, its own note), ...], whether it slides); a synth needs no takes."""
        steps = sound.get("steps", STEPS)
        step = 60.0 / sound["bpm"] / steps
        if sound["kind"] == "beat":
            for number, line in enumerate(sound["lines"]):
                if "break" in line:
                    continue
                kit, played = self.kits[line["kit"]], {}
                for at, strength in strokes(line["hits"], sound["bars"], sound["file"], steps):
                    word = "hard" if strength > 0.8 else "medium" if strength > 0.45 else "soft"
                    takes = kit.get(word) or kit.get("medium") or kit["hard"]
                    played[word] = played.get(word, -1) + 1
                    yield at * step + late(sound, at) * step, strength, line, takes[played[word] % len(takes)], number
        else:
            for voice in sound["voices"]:
                for number, (at, length, notes, strength, slides) in enumerate(score(voice["notes"], sound["bars"], sound["file"], steps)):
                    for player in voice["with"]:
                        loud = min(strength, 0.4) if player.get("softly") else strength
                        for place, note in enumerate(notes):
                            up = note + player.get("up", 0)
                            takes = [] if player["play"] in self.synths else [self.chosen(player["play"], up, loud, number + who, who) for who in range(player.get("players", 1))]
                            swung, strummed = late(sound, at) * step, place * player.get("strum", 0.0)
                            yield (at * step + swung + strummed, length * step + late(sound, at + length) * step - swung - strummed, up, strength, player,
                                   takes, slides)

    def takes(self, sound):
        """The recordings a sound is made from, each once, in the order they are used."""
        found = []
        if sound["kind"] == "beat":
            for take in dict.fromkeys(event[3] for event in self.events(sound)):
                found += self.takes(self.own[take]) if take in self.own else [take]
            found += [self.breaks[line["break"]]["take"] for line in sound["lines"] if "break" in line]
        elif sound["kind"] == "part":
            found = [take for event in self.events(sound) for take, _ in event[5]]
        else:
            for layer in sound["layers"]:
                for take in taken(layer):
                    found += self.takes(self.own[take]) if take in self.own else [take]
                if layer.get("play") in self.instruments:
                    for number, note in enumerate(layer["notes"].split()):
                        found += [self.chosen(layer["play"], midi(note), 0.3 if layer.get("softly") else 1.0, number + who, who)[0]
                                  for who in range(layer.get("players", 1))]
        return list(dict.fromkeys(found))

    def all_takes(self):
        return list(dict.fromkeys(take for sound in self.sounds for take in self.takes(sound)))
