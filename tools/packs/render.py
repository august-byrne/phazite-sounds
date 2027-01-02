# SPDX-License-Identifier: CC0-1.0
"""Makes a pack's sounds from its recipes.json (README.md explains the recipes):

    python tools/packs/render.py <the pack's folder> <sources> <out> [--only <text in the names>] [--jobs <how many at once>]

<sources> is the folder fetch.py downloaded the recordings to. The pack is written to <out>/<its name>, with its
README.txt, LICENSE.txt and sources.json, and that sources.json also goes next to the recipes, to be committed. The same
recipe always makes the same file: what is random in a sound is seeded with its name.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import soundfile

import audio
import recipes
import synth
from audio import RATE, gain, samples

LAYER = -20.0  # What every recording, note and made sound is leveled to, in LUFS, before its own "level"
CEILING = -1.0  # The highest peak a sound may have, in dB
SQUEEZE = 3.0  # How many dB the limiter may take off the peaks to make a sound as loud as its folder's
STOP = 0.03  # How many seconds a drum takes to stop when another one of its kit stops it


class Renderer:
    """Makes the sounds of one pack."""

    def __init__(self, folder, sources):
        self.pack = recipes.Pack(folder)
        self.sources = Path(sources)
        self.halls, self.own, self.breaks = {}, {}, {}

    def render(self, sound):
        """A sound of the pack, how loud it is and how much its peaks were turned down."""
        random, self.hits, self.samples = audio.seeded(sound["file"]), {}, {}  # What a sound is made of, and nothing of the last one
        self.step = 60.0 / sound.get("bpm", 120) / recipes.STEPS  # A 16th note, for what keeps time: echoes, wobbles and gates
        folder = sound["file"].rpartition("/")[0]
        loud = sound.get("loudness", self.pack.pack["folders"][folder])
        if sound["kind"] == "sound":
            result = self.bus(mixed([self.layer(layer, random) for layer in sound["layers"]]), sound)
            if "loop" in sound:
                length, cross = samples(sound["loop"]), samples(sound["cross"])
                if len(result) < length + cross:
                    raise recipes.Mistake(f"{sound['file']}: its layers last {len(result) / RATE:.1f} s, less than \"loop\" and \"cross\" together")
                loop = audio.seamless(result, length, cross)
                if "apart" in sound:
                    loop = audio.around(audio.apart(loop, *sound["apart"]), audio.low_in_the_middle)
                return self.loud(loop, loud, audio.loudness, audio.around)
            result = cut_to_length(result, sound)
            if sound.get("backwards"):
                result = audio.faded(result[::-1], fall=0.003)
            return self.loud(result, loud, audio.loudest, lambda whole, process: process(whole))
        length = round(sound["bars"] * recipes.BEATS * 60.0 / sound["bpm"] * RATE)
        played = self.beat(sound, random) if sound["kind"] == "beat" else self.part(sound, random)
        loop = audio.wrapped(played, length)
        if "duck" in sound:
            every, depth, back = sound["duck"]
            loop = audio.ducked(loop, every * self.step, depth, back * self.step)
        loop = audio.around(loop, lambda whole: self.bus(whole, sound))
        return self.loud(loop, loud, audio.loudness, audio.around)

    # What sounds are made of ------------------------------------------------------------------------------------------

    def layer(self, layer, random):
        kind = recipes.layer_kind(layer)
        if kind in ("take", "takes"):
            sounds = [audio.leveled(self.toned(self.recording(take, layer), layer, random), LAYER) for take in recipes.taken(layer)]
            loose, wide, played = layer.get("loose", 0.0), layer.get("wide", 0.0), []
            for at, level in layer.get("times", [[0.0, 0.0]]):
                for number, sound in enumerate(sounds):
                    late = at + (random.uniform(0, loose) if number else 0.0)
                    side = wide * (2.0 * number / max(1, len(sounds) - 1) - 1.0)
                    played.append(late_by(audio.placed(sound, side) * gain(level), late))
            sound = mixed(played)
        else:
            if kind == "play":
                sound = self.chord(layer, random)
            elif kind == "kit":
                sound = mixed([self.drummed(layer["kit"], take, how, random) for take, how in self.pack.one_hit(layer)])
            elif kind == "thump":
                sound = audio.thump(layer["seconds"], *layer["thump"], layer.get("bend", 0.05))
            elif kind == "noise":
                sound = audio.noise(layer["seconds"], layer["noise"], random)
            elif kind == "metal":
                sound = synth.metal(layer["seconds"], layer["metal"], random)
            elif kind == "saws":
                notes = [recipes.midi(name) for name in layer["saws"].split()]
                sound = audio.saws(layer["seconds"], notes, layer.get("voices", 7), layer.get("spread", 12.0), random)
            else:
                notes = [recipes.midi(name) for name in layer["tones"].split()]
                sound = audio.tones(layer["seconds"], notes, layer["partials"], random, layer.get("beat", 0.0))
            sound = audio.leveled(self.toned(sound, layer, random), LAYER)
            if "times" in layer:
                sound = mixed([late_by(sound * gain(level), at) for at, level in layer["times"]])
        return self.put(sound, layer)

    def recording(self, take, table):
        """A recording from where it is to start, or the part of it that `table` names, or its one `side`; or, just the
        same, one of the pack's own sounds, which start at once."""
        if "side" in table:
            sound = self.recording(take, {word: value for word, value in table.items() if word != "side"})
            return np.repeat(sound[:, [0 if table["side"] == "left" else 1]], 2, axis=1)
        if take in self.pack.own:
            if take not in self.own:
                kept = self.hits, self.samples, self.step
                self.own[take] = self.render(self.pack.own[take])[0]
                self.hits, self.samples, self.step = kept
            return self.own[take][samples(table.get("start", 0.0)) :][: samples(table["length"]) if "length" in table else None]
        if "start" in table:
            return self.part_of(take, table["start"], table.get("length"))
        sound = self.part_of(take)
        sound = audio.faded(sound[audio.onset(sound) :], 0.001)
        return sound[: samples(table["length"]) if "length" in table else None]

    def part_of(self, take, start=0.0, length=None):
        """A recording, or `length` seconds of it from `start`. One that is a note out of a longer recording ends where that
        note does."""
        collection, path, named = self.pack.place(take)
        note = named or {}
        if "length" in note:
            length = note["length"] - start if length is None else min(length, note["length"] - start)
        sound = audio.centred(audio.read(self.sources / collection / path, note.get("start", 0.0) + start, length))
        return audio.faded(sound, 0.0, 0.02) if "length" in note else sound

    def chord(self, layer, random):
        """The notes of a "play" layer, together or strummed."""
        played = []
        for number, name in enumerate(self.pack.strings(layer["play"], layer["notes"].split())):
            note, how = recipes.midi(name), (layer["seconds"], random, layer.get("release"))
            if layer["play"] in self.pack.synths:
                sounds = [self.tone(layer["play"], note, layer["seconds"], 0.3 if layer.get("softly") else 1.0, random)]
            elif layer["play"] in self.pack.packed:
                sounds = [self.struck(layer["play"], voice, *how) for voice in self.pack.played_at_once(layer, number, note)]
            else:
                sounds = [self.note(layer["play"], note, voice, *how, layer.get("lead", 0.0))[0] for voice in self.pack.played_at_once(layer, number, note)]
            played += [late_by(sound, number * layer.get("strum", 0.0)) for sound in sounds]
        return mixed(played)

    def tone(self, name, note, seconds, strength, random, before=None, turn=None):
        """A synth's MIDI note held for `seconds`, leveled as an instrument's: by how loud the note is when it is held for
        two seconds, so that a short one isn't made louder. `before` is the note it slides from, `turn` how its filter's
        knob is turned meanwhile."""
        patch = self.pack.synths[name]
        if patch.get("mono"):
            return self.line(name, [(0.0, seconds, note, strength, False)], random, turn)
        if (name, note) not in self.samples:
            steady = audio.seeded(f"{name} {note}")
            loud = audio.loudest(self.toned(synth.play(patch, note, 2.0, 0.7, steady), patch, steady))
            self.samples[name, note] = gain(LAYER + patch.get("level", 0.0) - loud)
        return self.toned(synth.play(patch, note, seconds, strength, random, before, turn), patch, random) * self.samples[name, note]

    def line(self, name, notes, random, turn=None):
        """A whole voice on a synth that is "mono", leveled as one sound."""
        patch, (start, held, *_) = self.pack.synths[name], notes[-1]
        sound = synth.line(patch, notes, samples(start + held + patch.get("adsr", [0.1])[-1]), random, turn)
        return audio.leveled(self.toned(sound, patch, random), LAYER + patch.get("level", 0.0), 0.4)

    def struck(self, name, voice, seconds, random, release=None, slides=()):
        """One recording of a MIDI note of an instrument from an instrument pack, played as Phazite's Sampler plays it
        (sfz.py), but by a hand: a little louder or softer each time, with the instrument's "vibrato", and on to the notes it
        `slides` to. It is held for `seconds`, and then stops as the instrument's file says, or within `release`."""
        instrument, (take, (up, loud, side), who) = self.pack.instruments[name], voice
        last, ring = self.pack.packed[name][1].release if release is None else release, self.pack.packed[name][1].ring
        if seconds + last > ring:
            raise recipes.Mistake(f"{name}: a note lasts {seconds + last:.1f} s, and only the Sampler can hold it for more than {ring:g}")
        up += 0.04 * (-1) ** who if who else 0.0  # Each further player's guitar is a little out of tune with the first
        whole = int(np.ceil((seconds + last) * 2.0 ** (max([0, *(semitones for _, semitones in slides)]) / 12.0))) + 1
        if (name, take, up, whole) not in self.samples:
            collection, path, _ = self.pack.place(take)
            sound = audio.repitch(audio.read(self.sources / collection / path, 0.0, (whole + 0.1) * 2.0 ** (up / 12.0)), up)
            self.samples[name, take, up, whole] = self.toned(sound, instrument, random)
        sound, length = self.samples[name, take, up, whole], samples(seconds + last)
        if "vibrato" in instrument or slides:
            sound = audio.glide(sound, fingered(instrument.get("vibrato"), slides, length, random))
        sound = audio.placed(audio.faded(sound[:length], 0.0, last), side) * gain(loud + instrument.get("level", 0.0) + random.uniform(-0.7, 0.7))
        return late_by(audio.placed(sound, beside(who)), random.uniform(0.0, 0.014)) if who else sound

    def note(self, name, note, voice, seconds, random, release=None, room=0.0, slides=()):
        """An instrument's MIDI note, in tune and leveled, from the recording that recipes.py chose for it: held for
        `seconds`, or as long as it rings if it is a short one, unless a `release` says that it is stopped. A `voice` also
        says which player of a section plays it: each has a recording, a place, a moment and a tuning of its own. An
        instrument with a "lead" begins that much sooner, if there is `room` for it: how many seconds of the sound come
        before its note is also returned. It `slides` on to other notes in one breath, with the instrument's "vibrato"."""
        instrument, (take, own, who) = self.pack.instruments[name], voice
        lead = samples(min(instrument.get("lead", 0.0), room))
        if (name, take, lead) not in self.samples:
            sound = self.recording(take, {"start": 0, **instrument})
            sound = sound[audio.first_sound(sound, -46.0 if lead else -36.0) :]
            short = instrument.get("short", False)
            start = max(0, audio.attack(sound) - samples(0.006 if short else 0.015) + samples(instrument.get("early", 0.0)))
            lead_in = min(start, lead)
            sound = audio.faded(sound[start - lead_in :], max(0.003 if short else 0.012, min(0.03, lead_in / RATE / 2)))
            off = 0.0 if instrument.get("untuned") or instrument.get("stroke") else np.clip(audio.cents_off(sound, own), -35.0, 35.0) / 100.0
            self.samples[name, take, lead] = audio.leveled(self.toned(sound, instrument, random), LAYER + instrument.get("level", 0.0), 0.4), off, lead_in
        sound, off, lead_in = self.samples[name, take, lead]
        mistuned = random.uniform(-0.05, 0.05) if who else 0.0
        up = note - own - off + mistuned
        sound, before = audio.repitch(sound, up), lead_in / RATE / 2.0 ** (up / 12.0)
        short, last = instrument.get("short", False), 0.35 if release is None else release
        bends = np.zeros(samples(before + seconds + last))
        if slides or "vibrato" in instrument:
            bends = fingered(instrument.get("vibrato"), [(before + at, semitones) for at, semitones in slides], len(bends), random, instrument.get("slide"))
        if not short:
            sound = audio.held(sound, len(bends) if not bends.any() else int((2.0 ** (bends / 12.0)).sum()) + 2)
        if bends.any():
            sound = audio.glide(sound, bends)
        if not short or release is not None:
            sound = audio.faded(sound[: samples(before + seconds + last)], 0.0, last)
        if who:
            sound = late_by(audio.placed(sound, beside(who)), random.uniform(0.0, 0.014))
        return sound, before

    def beat(self, beat, random):
        """The lines of a beat, each hit a recording of its kit's."""
        lines = [[] for _ in beat["lines"]]
        for at, strength, line, take, number, how in self.pack.events(beat):
            kit = self.pack.kits[line["kit"]]
            if how:
                hit = self.drummed(line["kit"], take, how, random)
            else:
                if (line["kit"], take) not in self.hits:
                    sound = self.toned(self.recording(take, kit), kit, random)
                    self.hits[line["kit"], take] = audio.leveled(sound, LAYER + kit.get("level", 0.0))
                hit = self.hits[line["kit"], take] * strength
            late = at + random.uniform(0.0, beat.get("loose", 0.0)) * (at > 0)
            lines[number].append(late_by(hit * gain(random.uniform(-0.7, 0.7)), late))
        for number, line in enumerate(beat["lines"]):
            if "break" in line:
                lines[number].append(self.chopped(line, beat, random))
        played = [(self.put(self.toned(mixed(hits), line, random), line), line) for hits, line in zip(lines, beat["lines"]) if hits]
        return mixed([self.pushed(sound, beat, *line["duck"]) if "duck" in line else sound for sound, line in played])

    def drummed(self, name, take, how, random):
        """A hit on a drum of an instrument pack's kit, played as Phazite's Sampler plays it: as loud as the kit has it, and
        until another drum of the kit stops it."""
        kit, (up, loud, side, stopped) = self.pack.kits[name], how
        if (name, take) not in self.hits:
            collection, path, _ = self.pack.place(take)
            self.hits[name, take] = self.toned(audio.repitch(audio.read(self.sources / collection / path), up), kit, random)
        sound = self.hits[name, take]
        if stopped is not None and samples(stopped + STOP) < len(sound):
            sound = audio.faded(sound[: samples(stopped + STOP)], 0.0, STOP)
        return audio.placed(sound, side) * gain(loud + kit.get("level", 0.0))

    def broken(self, name, random):
        """A break as its table makes it, and at which of its samples each of its steps begins."""
        if name not in self.breaks:
            table = self.pack.breaks[name]
            played = self.recording(table["take"], {"start": 0.0, **table})
            begins = audio.hits_on(played, 60.0 / table["bpm"] / recipes.STEPS) / 2.0 ** (table.get("pitch", 0.0) / 12.0)
            self.breaks[name] = audio.leveled(self.toned(played, table, random), LAYER + table.get("level", 0.0)), begins.astype(int)
        return self.breaks[name]

    def chopped(self, line, beat, random):
        """A line of a beat that plays a break in pieces: each starts with the hit on its first step, exactly on time, and
        lasts until the next one starts, but never into the hit that follows it in the break."""
        steps = beat.get("steps", recipes.STEPS)
        sound, begins = self.broken(line["break"], random)
        moment = lambda at: samples((at + recipes.late(beat, at)) * 60.0 / beat["bpm"] / steps)
        result = np.zeros((moment(beat["bars"] * recipes.BEATS * steps), 2))
        for at, length, first, strength, up, backwards in recipes.chops(line["chops"], beat["bars"], beat["file"], steps):
            last = first + int(np.ceil(length))
            if last > len(begins):
                raise recipes.Mistake(f"{beat['file']}: the break {line['break']} has {len(begins)} steps, and none from {first} to {last}")
            start, end = moment(at), min(moment(at + length), len(result))
            until = begins[first] + int((end - start) * 2.0 ** (up / 12.0)) + 1
            until = min(until, begins[last] - samples(0.002) if last < len(begins) else len(sound))
            result[start:end] += audio.slice_of(sound, begins[first], until, end - start, up, backwards) * strength
        return result

    def pushed(self, sound, beat, depth, back):
        """A line of a beat that gives way to the beat's first one, also where it rings on into the loop's start."""
        whole, kicks = beat["bars"] * recipes.BEATS * 60.0 / beat["bpm"], self.pack.kicks(beat)
        again = range(int(len(sound) / RATE / whole) + 1)
        return audio.ducked_by(sound, [kick + turn * whole for turn in again for kick in kicks], depth, back * self.step)

    def part(self, part, random):
        """The voices of a part, each played by every one of its players."""
        lines, last, alone = {}, {}, {}
        for at, seconds, note, strength, player, takes, slides in self.pack.events(part):
            held, (ended, before) = seconds * player.get("hold", 1.0), last.get(id(player), (-1.0, None))
            last[id(player)] = at + seconds, note
            if self.pack.synths.get(player["play"], {}).get("mono"):  # It plays its voice in one go, below
                late = at + random.uniform(0.0, part.get("loose", 0.0)) * (at > 0)
                alone.setdefault(id(player), (player, []))[1].append((late, held, note, strength, slides))
                continue
            for voice in takes or [None]:
                if voice and player["play"] in self.pack.packed:
                    sound, lead, strength = self.struck(player["play"], voice, held, random, player.get("release"), slides), 0.0, 1.0  # Its velocity made it as loud
                elif voice:
                    sound, lead = self.note(player["play"], note, voice, held, random, player.get("release"), at, slides)
                else:
                    sound, lead = self.tone(player["play"], note, held, strength, random, before if abs(ended - at) < 1e-6 else None, turned(player, part, at)), 0.0
                late = at + random.uniform(0.0, part.get("loose", 0.0)) * (at > 0)
                lines.setdefault(id(player), (player, []))[1].append(late_by(sound * strength, max(0.0, late - lead)))
        for player, notes in alone.values():
            lines[id(player)] = player, [self.line(player["play"], notes, random, turned(player, part))]
        return mixed([self.put(self.toned(mixed(notes), player, random), player) for player, notes in lines.values()])

    # What is done to them ---------------------------------------------------------------------------------------------

    def toned(self, sound, table, random):
        """What a table's TONE says, in its order."""
        if "pitch" in table:
            sound = audio.repitch(sound, table["pitch"])
        if "beside" in table:
            sound = mixed([sound, audio.repitch(sound, table["beside"])])
        if "stretch" in table:
            sound = audio.stretch(sound, table["stretch"], random)
        if "grains" in table:
            sound = audio.grained(sound, *table["grains"])
        if table.get("reverse"):
            sound = sound[::-1]
        if "scratch" in table:
            sound = audio.scratched(sound, table["scratch"])
        if "glide" in table:
            sound = audio.glide(sound, audio.curve(table["glide"], len(sound) * 4))
        if "wow" in table:
            sound = audio.wavering(sound, *table["wow"], random)
        if "cut" in table:
            sound = audio.cut(sound, *table["cut"])
        if "bands" in table:
            sound = audio.equalise(sound, table["bands"])
        for name, kind in (("open", "lowpass"), ("thin", "highpass")):
            if name in table:
                sound = audio.sweep(sound, kind, audio.curve(table[name], len(sound), logarithmic=True), table.get("sharp", 0.8))
        beat = recipes.STEPS * self.step
        if "wobble" in table:
            sound = audio.wobbled(sound, table["wobble"], beat, table.get("sharp", 0.8))
        if "vocoder" in table:
            sound = audio.vocoded(sound, [recipes.midi(name) for name in table["vocoder"].split()], random)
        if "vowels" in table:
            sound = audio.spoken(sound, table["vowels"])
        if "talk" in table:
            sound = audio.talking(sound, table["talk"], beat)
        if "phaser" in table:
            sound = audio.phased(sound, *table["phaser"])
        if "fold" in table:
            sound = audio.folded(sound, table["fold"])
        if "drive" in table:
            sound = audio.driven(sound, table["drive"])
        if "dense" in table:
            sound = audio.dense(sound, table["dense"])
        if "squash" in table:
            sound = audio.squashed(sound, table["squash"])
        if "crush" in table:
            sound = audio.crushed(sound, *table["crush"])
        if "shape" in table:
            sound = sound * gain(audio.curve(table["shape"], len(sound)))[:, None]
        if "pulse" in table:
            rate, depth = table["pulse"]
            sound = sound * gain(-depth * (0.5 - 0.5 * np.cos(2 * np.pi * rate * np.arange(len(sound)) / RATE)))[:, None]
        if "gate" in table:
            sound = audio.gated(sound, recipes.gates(table["gate"]), self.step)
        return audio.faded(sound, table.get("rise", 0.0), table.get("fall", 0.0))

    def put(self, sound, table):
        """Where a table's PLACE puts a sound."""
        if table.get("ensemble"):
            sound = audio.ensemble(sound)
        if "chorus" in table:
            sound = audio.chorus(sound, *table["chorus"])
        if "echo" in table:
            steps, level, less = table["echo"]
            sound = audio.echoed(sound, steps * self.step, level, less)
        sound = audio.placed(sound, table.get("pan", 0.0), table.get("width", 1.0))
        return late_by(self.halled(sound, table) * gain(table.get("level", 0.0)), table.get("delay", 0.0))

    def halled(self, sound, table):
        if "hall" not in table:
            return sound
        if table["hall"] not in self.halls:
            how = dict(self.pack.halls[table["hall"]])
            self.halls[table["hall"]] = audio.recorded_hall(self.part_of(how.pop("take")), **how) if "take" in how else audio.hall(**how)
        return audio.in_hall(sound, self.halls[table["hall"]], table.get("wet", -9.0))

    def bus(self, sound, table):
        """What is done to a whole sound."""
        sound = audio.driven(sound, table.get("drive", 0.0))
        sound = audio.squashed(sound, table.get("squash", 0.0))
        sound = audio.cut(sound, *table.get("cut", [None]))
        sound = audio.equalise(sound, table.get("bands", []))
        sound = audio.placed(self.halled(sound, table), width=table.get("width", 1.0))
        return audio.centred(audio.low_in_the_middle(sound))

    def loud(self, sound, target, measure, through):
        """The sound at `target` LUFS, or as near to it as its peaks let it come."""
        peak = float(audio.decibels(audio.peaks(sound).max()))
        more = min(target - measure(sound), CEILING + SQUEEZE - peak)
        return through(sound * gain(more), lambda whole: audio.limited(whole, CEILING)), max(0.0, peak + more - CEILING)


def turned(player, part, start=0.0):
    """How many octaves a player's "turn" opens its filter, so many seconds after `start`: straight from point to point,
    over the beats of the loop."""
    if "turn" not in player:
        return None
    beats, octaves = zip(*player["turn"])
    return lambda time: np.interp((start + time) * part["bpm"] / 60.0, beats, octaves)


def fingered(vibrato, slides, length, random, takes=None):
    """How many semitones a finger moves each of a note's samples: up or down the string to the notes it `slides` to, and
    shaking it, never quite the same twice, on each of them that lasts. A voice `takes` so many seconds for each slide."""
    time, up, since = np.arange(length) / RATE, np.zeros(length), np.zeros(length)
    before = 0.0
    for at, semitones in slides:
        across = takes or 0.012 + 0.008 * abs(semitones - before)  # Hammered on or pulled off when it is near, slid when it isn't
        there = np.clip((time - at) / across + 0.5, 0.0, 1.0)
        up += (semitones - before) * there * there * (3.0 - 2.0 * there)
        since, before = np.where(time >= at, at, since), semitones
    if vibrato:
        (cents, speed, after), held = vibrato, time - since
        cents, speed = cents * random.uniform(0.8, 1.2), speed * random.uniform(0.94, 1.06)
        up += cents / 100 * np.clip((held - after) / 0.4, 0, 1) * np.sin(2 * np.pi * speed * (held - after))
    return up


def beside(who):
    """Where a section's player sits, from -1 (left) to 1: the first in the middle, the others further and further out."""
    return 0.25 * ((who + 1) // 2) * (-1) ** who


def mixed(sounds):
    result = np.zeros((max(map(len, sounds)), 2))
    for sound in sounds:
        result[: len(sound)] += sound
    return result


def late_by(sound, seconds):
    return np.pad(sound, ((samples(seconds), 0), (0, 0))) if seconds > 0 else sound


def cut_to_length(sound, table):
    """The sound from where it starts to where it has died away, or for the "seconds" its recipe gives it."""
    sound = sound[audio.first_sound(sound, -60.0) :]
    sound = sound[: samples(table["seconds"]) if "seconds" in table else audio.last_sound(sound)]
    return audio.faded(sound, 0.0005, table.get("fade", min(0.3, 0.2 * len(sound) / RATE)))


# Files ----------------------------------------------------------------------------------------------------------------


def write_sound(path, sound):
    path.parent.mkdir(parents=True, exist_ok=True)
    if np.abs(sound[:, 0] - sound[:, 1]).max() < 1e-5:
        sound = sound[:, :1]
    soundfile.write(path, audio.dithered(sound, audio.seeded(f"dither {path.name}")), RATE, subtype="PCM_16", format="FLAC")


def write_midi(path, pack, part):
    """The notes of a part, for Phazite's piano roll, at its tempo and in its key."""
    steps, beat, moments = part.get("steps", recipes.STEPS), 480, []  # 480 ticks to a beat
    tick = lambda at: round((at + recipes.late(part, at)) * beat / steps)
    for voice in part["voices"]:
        score = recipes.score(voice["notes"], part["bars"], part["file"], steps)
        for number, (at, length, notes, strength, slides) in enumerate(score):
            over = beat // 16 if slides and score[number + 1][2] != notes else 0  # A note that slides is held a little into the next
            for note in notes:
                moments += [(tick(at), 1, note, int(40 + 72 * strength)), (tick(at + length) + over, 0, note, 0)]
    sharps, minor = recipes.signature(part["key"])
    title = part["file"].rpartition("/")[2].encode("ascii")
    track = b"\0\xff\x03" + bytes([len(title)]) + title
    track += b"\0\xff\x51\x03" + round(60e6 / part["bpm"]).to_bytes(3, "big") + b"\0\xff\x58\x04\x04\x02\x18\x08"
    track += b"\0\xff\x59\x02" + bytes([sharps % 256, minor])
    now = 0
    for at, on, note, strength in sorted(moments):
        track += variable(at - now) + bytes([0x90 if on else 0x80, note, strength])
        now = at
    track += variable(part["bars"] * recipes.BEATS * beat - now) + b"\xff\x2f\0"
    path.write_bytes(b"MThd\0\0\0\6\0\0\0\1" + beat.to_bytes(2, "big") + b"MTrk" + len(track).to_bytes(4, "big") + track)


def variable(number):
    """A number as MIDI files write a time: seven bits a byte."""
    result = [number & 0x7F]
    while number := number >> 7:
        result.insert(0, 0x80 | number & 0x7F)
    return bytes(result)


def write_sources(pack, sources, folders):
    """sources.json: where each sound came from, as tools/check-pack.ps1 checks it."""
    hashes = {}
    for take in pack.all_takes():
        collection, path, _ = pack.place(take)
        if collection not in pack.packs:  # Whose own sources.json has them
            with open(sources / collection / path, "rb") as file:
                hashes[take] = hashlib.file_digest(file, "sha256").hexdigest()
    sounds = []
    for sound in pack.sounds:
        taken = pack.sources(sound)
        made = {"sound": "mixed", "beat": "played", "part": "played"}[sound["kind"]] if taken else "synthesized"
        sounds.append({
            "file": sound["file"] + ".flac", "licence": "CC0-1.0", "about": sound["about"],
            "made": f"{made} by tools/packs/render.py" + (" from the CC0 recordings below" if taken else ""),
            "processing": "cut, tuned, filtered, leveled and mixed as recipes.json says; 44.1 kHz 16-bit FLAC with triangular dither",
            "sources": [source if "sha256" in source else {**source, "sha256": hashes[take]} for take, source in taken],
        })
    about = "Where each of these sounds came from. All of them are CC0 1.0: in the public domain, free to use in any way, in any song, without credit. Made by tools/packs/render.py in https://github.com/august-byrne/phazite-sounds from recipes.json; see README.txt."
    text = json.dumps({"about": about, "pack": pack.pack["name"], "version": pack.pack["version"], "date": pack.pack["date"], "sounds": sounds},
                      ensure_ascii=False, indent=1) + "\n"
    for folder in folders:
        (folder / "sources.json").write_text(text, encoding="utf-8", newline="\n")


# Everything at once ---------------------------------------------------------------------------------------------------


def start_work(folder, sources, out):
    global renderer, output
    renderer, output = Renderer(folder, sources), Path(out)


def make(number):
    """Makes one sound, and says how it came out."""
    sound = renderer.pack.sounds[number]
    path = output / (sound["file"] + ".flac")
    made, turned_down = renderer.render(sound)
    write_sound(path, made)
    if sound["kind"] == "part":
        write_midi(path.with_suffix(".mid"), renderer.pack, sound)
    whole = "loop" in sound or sound["kind"] != "sound"
    return sound["file"], len(made) / RATE, (audio.loudness if whole else audio.loudest)(made), turned_down


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pack", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--only", default="", help="make only the sounds with this text in their names")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    wanted = parser.parse_args()
    try:
        pack = recipes.Pack(wanted.pack)
    except recipes.Mistake as mistake:
        sys.exit(str(mistake))
    out = wanted.out / pack.pack["name"]
    out.mkdir(parents=True, exist_ok=True)
    chosen = [n for n, sound in enumerate(pack.sounds) if wanted.only.lower() in sound["file"].lower()]
    if not chosen:
        sys.exit(f"No sound has \"{wanted.only}\" in its name")
    if missing := [problem for made in pack.packs.values() if (problem := made.missing(wanted.sources))]:
        sys.exit("\n".join(missing))
    with concurrent.futures.ProcessPoolExecutor(wanted.jobs, initializer=start_work, initargs=(wanted.pack, wanted.sources, out)) as workers:
        for name, seconds, loud, turned_down in workers.map(make, chosen):
            print(f"{name:62} {seconds:6.2f} s {loud:6.1f} LUFS" + (f", its peaks turned down by {turned_down:.1f} dB" if turned_down > 0.05 else ""), flush=True)
    write_sources(pack, wanted.sources, [out, wanted.pack])
    for name in ("README.txt", "LICENSE.txt"):
        shutil.copyfile(wanted.pack / name, out / name)
    made = {out / (sound["file"] + end) for sound in pack.sounds for end in ((".flac", ".mid") if sound["kind"] == "part" else (".flac",))}
    for left in sorted(path for path in out.rglob("*") if path.suffix in (".flac", ".mid") and path not in made):
        print(f"No recipe makes {left} any more: delete it.")


if __name__ == "__main__":
    main()
