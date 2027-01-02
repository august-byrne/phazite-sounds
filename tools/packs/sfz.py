# SPDX-License-Identifier: CC0-1.0
"""Reads the SFZ files of this repository's instrument packs (tools/instruments writes them), in the words that Phazite's
Sampler reads, and says what a key of an instrument plays, so that a pack's sounds can be played on it.

It needs Python alone, as the checks on GitHub do that use it.
"""
import math
import re
from pathlib import Path

# What tools/instruments writes, and the range in which Phazite's Sampler takes it (in Phazite, src/model/devices/Sfz.cpp).
RANGES = {
    "key": (0, 127), "lokey": (0, 127), "hikey": (0, 127), "pitch_keycenter": (0, 127), "lovel": (1, 127), "hivel": (1, 127),
    "seq_length": (1, 100), "seq_position": (1, 100), "tune": (-100, 100), "volume": (-144, 24), "amp_veltrack": (0, 100),
    "ampeg_hold": (0, 100), "ampeg_decay": (0, 100), "ampeg_sustain": (0, 100), "ampeg_release": (0, 100),
    "loop_start": (0, 1 << 31), "loop_end": (1, 1 << 31), "pan": (-100, 100), "group": (1, 100), "off_by": (1, 100),
}
WORDS = {"default_path", "sample", "loop_mode"}
KEYS = {"key", "lokey", "hikey", "pitch_keycenter", "lovel", "hivel", "seq_length", "seq_position", "tune", "volume", "amp_veltrack", "ampeg_release",
        "pan", "default_path", "sample"}  # Those that Instrument plays
DRUMS = KEYS | {"loop_mode", "group", "off_by"}  # Those that Drum plays
ON = {"ampeg_hold", "ampeg_decay", "ampeg_sustain", "loop_mode", "loop_start", "loop_end"}  # How the Sampler goes on with a note that is held for longer than ampeg_hold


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


def struck(regions, key, velocity, turn):
    """What a key plays when it is struck at a velocity for the `turn`th time, counted from 0: of each recording its path in
    the pack, how many semitones up it plays, how loud, in decibels, and where, from -1 (left) to 1."""
    found = []
    for region in regions:
        low, high = region.get("key", region.get("lokey", 0)), region.get("key", region.get("hikey", 127))
        if low <= key <= high and region.get("lovel", 1) <= velocity <= region.get("hivel", 127) and turn % region.get("seq_length", 1) == region.get("seq_position", 1) - 1:
            follows = region.get("amp_veltrack", 100.0) / 100.0
            found.append((region.get("default_path", "") + region["sample"],
                          key - region.get("pitch_keycenter", region.get("key", 60)) + region.get("tune", 0.0) / 100.0,
                          region.get("volume", 0.0) + 20.0 * math.log10(1.0 - follows + follows * (velocity / 127.0) ** 2),
                          region.get("pan", 0.0) / 100.0))
    return found


class Drum:
    """One key of a drum kit, each hit of which rings as it was recorded, or until another key of the kit stops it: those of
    the `group` that it is `off_by`. ValueError at a key that has no drum, or that goes on for as long as it is held."""

    def __init__(self, path, key):
        self.key, self.regions = key, [region for region in regions(Path(path).read_text(encoding="utf-8")) if region.get("key", region.get("lokey", 0)) <= key <= region.get("key", region.get("hikey", 127))]
        if not self.regions:
            raise ValueError(f"{Path(path).name} has no drum there")
        if unknown := {word for region in self.regions for word in region.keys() - DRUMS} or {"loop_mode" for region in self.regions if region.get("loop_mode", "one_shot") != "one_shot"}:
            raise ValueError(f"{Path(path).name} has {min(unknown)} there, which only the sampler plays")
        self.group, self.off_by = self.regions[0].get("group"), self.regions[0].get("off_by")

    def plays(self, velocity, turn):
        """What a hit plays, as struck() has it."""
        return struck(self.regions, self.key, velocity, turn)


class Instrument:
    """An instrument whose notes ring as they were recorded, as Phazite's Sampler plays it, or do so for as long as they
    `ring`, before their ends go round; ValueError at any other, such as a drum kit."""

    def __init__(self, path):
        self.regions = regions(Path(path).read_text(encoding="utf-8"))
        if unknown := {word for region in self.regions for word in region.keys() - (KEYS | ON if "ampeg_hold" in region else KEYS)}:
            raise ValueError(f"{Path(path).name} has {min(unknown)}, which only the sampler plays")
        self.release = self.regions[0].get("ampeg_release", 0.0)  # How many seconds a note takes to end
        self.ring = min(region.get("ampeg_hold", math.inf) for region in self.regions)

    def plays(self, key, velocity, turn):
        """What a key plays, as struck() has it."""
        return struck(self.regions, key, velocity, turn)
