# SPDX-License-Identifier: CC0-1.0
"""The synthesiser that plays the "synths" of a pack's recipes.json: waves or a plucked string, a filter that opens and closes,
and envelopes.

A synth is a table of numbers (README.md, "Synths"). Its waves are made at twice the rate, with their corners rounded, so
that high notes stay clean, and are then filtered; what is random in a note (where its waves start, how they drift) comes
from the sound it is in, so that the same recipe always makes the same sound.

play() plays one note, and line() a whole voice as one tone that runs on, for a synth that is "mono".
"""
import math

import numpy as np
from scipy import ndimage

import audio
from audio import RATE, gain, samples

FINE = 2 * RATE  # The rate at which waves are made
STEPS = 6  # Filters an octave, for one that moves (audio.sweep)
BLOCK = 512  # How many samples of a string are worked out at once
IN_STEP = {"saw": 0.0, "pulse": 0.0, "triangle": 0.25, "sine": 0.5}  # Where each wave starts for its lowest harmonic to add to the others'


def envelope(times, held, length, rate=RATE):
    """The level of a note at every sample, from 0 to 1: it rises in `times[0]` seconds, sinks to `times[2]` in
    `times[1]`, and dies away in `times[3]` once its key goes up, after `held` seconds."""
    rise, sink, level, away = times
    time = np.arange(length) / rate
    result = np.where(time < rise, (1 - np.exp(-3 * time / max(rise, 1e-6))) / (1 - np.exp(-3)),
                      level + (1 - level) * np.exp(-4.6 * np.maximum(time - rise, 0) / max(sink, 1e-6)))
    up = min(int(round(held * rate)), length - 1)
    result[up:] = result[up] * np.exp(-6.91 * (time[up:] - time[up]) / max(away, 1e-6))
    return result


def corner(phase, step):
    """What rounds the corner of a wave that jumps down by 2 where its phase starts again."""
    result = np.zeros_like(phase)
    after, before = phase < step, phase > 1.0 - step
    near = phase[after] / step[after]
    result[after] = 2 * near - near**2 - 1
    near = (phase[before] - 1) / step[before]
    result[before] = near**2 + 2 * near + 1
    return result


def saw(phase, step):
    phase = phase % 1.0
    return 2.0 * phase - 1.0 - corner(phase, step)


def pulse(phase, step, share):
    """A wave that is high for `share` of the time."""
    return saw(phase, step) - saw(phase + share, step)


def drifting(time, random):
    """A slow wandering between -1 and 1, as an old synthesiser's tuning has."""
    speeds, turns = random.uniform(0.15, 1.1, 3), random.uniform(0, 2 * np.pi, 3)
    return sum(np.sin(2 * np.pi * speed * time + turn) for speed, turn in zip(speeds, turns)) / 3


def waves(synth, pitch, time, random):
    """What a synth's waves sound like together, on a `pitch` for every one of the moments of `time`."""
    result, voices = np.zeros((len(time), 2)), synth.get("voices", 1)
    share, sways, speed = synth.get("duty", [0.5, 0.0, 0.0])
    for kind, up, cents, level in synth["waves"]:
        if kind == "noise":
            result += random.standard_normal((len(time), 2)) * 0.5 * gain(level)
            continue
        for voice in range(voices):
            place = 0.0 if voices == 1 else 2.0 * voice / (voices - 1) - 1.0
            off = cents + place * synth.get("spread", 10.0) + synth.get("drift", 2.0) * drifting(time, random)
            step = 440.0 * 2.0 ** ((pitch + up + off / 100 - 69) / 12) / FINE
            turns = (IN_STEP[kind] if synth.get("in_step") else random.uniform()) + np.cumsum(step)
            if kind == "saw":
                wave = saw(turns, step)
            elif kind == "pulse":
                wave = pulse(turns, step, np.clip(share + sways * np.sin(2 * np.pi * (speed * time + random.uniform())), 0.04, 0.96))
            elif kind == "triangle":
                wave = 4.0 * np.abs((turns % 1.0) - 0.5) - 1.0
            else:
                bent = sum((left + (amount - left) * np.exp(-4.6 * time / dies)) * np.sin(2 * np.pi * times * turns)
                           for times, amount, dies, left in synth.get("fm", []))
                wave = np.sin(2 * np.pi * turns + bent)
            across = place * (-1) ** min(voice, voices - 1 - voice)  # As many on the left as on the right, high and low ones mixed
            side = (across * synth.get("wide", 0.6) + 1) * np.pi / 4
            result += wave[:, None] * np.array([np.cos(side), np.sin(side)]) * gain(level) / np.sqrt(voices)
    return result


def plucked(string, pitch, strength, random):
    """A string plucked once, as a guitar's pickup or its bridge hears it, on a `pitch` for every sample.

    It is worked out partial by partial. How strong each is depends on where the string is plucked ("pluck") and where the
    pickup stands ("pickup"), both as a share of its length: a partial that stands still there isn't heard. A "pick" of so
    many hertz has no edge above them, and a harder one, or a harder stroke, sounds brighter. A stiff string's partials
    are a little sharp ("stiff"). Each dies away on its own: "rings" holds how many seconds a C4 lasts, and which partial
    lasts half as long; a lower string lasts longer. The string swings up and down and from side to side, at almost the
    same pitch, and the two don't die away together, so that a note first falls fast and then sings on."""
    note, length = float(pitch[-1]) + random.normal(0, 0.015), len(pitch)
    moves = np.ptp(pitch) > 1e-9
    if moves:
        length = int(length * 2.0 ** (max(0.0, (pitch - pitch[-1]).max()) / 12.0)) + 4
    hertz, stiff = 440.0 * 2.0 ** ((note - 69) / 12), string.get("stiff", 0.0001)
    number = np.arange(1, int(0.45 * RATE / hertz) + 1)
    high = hertz * number * np.sqrt((1 + stiff * number**2) / (1 + stiff))
    number, high = number[high < 0.45 * RATE], high[high < 0.45 * RATE]

    def heard(share):  # Never nothing at all, as a finger, a pick and a magnet each have a width
        swing = np.sin(np.pi * number * share)
        return np.copysign(np.sqrt(swing**2 + 0.003), swing)

    size = heard(string.get("pluck", 0.13) * random.uniform(0.92, 1.08)) / number
    if "pickup" in string:
        size = size * heard(string["pickup"])
    edge = string.get("pick", 5000.0) * 2.0 ** (1.6 * (strength - 0.7))
    size = size / np.sqrt(1 + (high / edge) ** 4) * gain(random.normal(0, 1.0, len(number)))
    lasts, half = string.get("rings", [5.0, 6.0])
    fades = 6.91 / (lasts * np.sqrt(261.6 / hertz)) * (1 + (number / half) ** 1.7)
    beside = 2.0 ** (random.uniform(0.3, 0.9) / 1200)
    size = np.concatenate([0.8 * size, 0.45 * size])
    turns = (2j * np.pi * np.concatenate([high, high * beside]) - np.concatenate([fades / 0.7, fades / 1.5])) / RATE
    starts = np.exp(np.outer(np.arange(-(-length // BLOCK)) * BLOCK, turns)) * size
    result = (starts @ np.exp(np.outer(turns, np.arange(BLOCK)))).imag.ravel()[:length]
    if "scrape" in string:  # The pick's own noise, as it leaves the string
        burst = random.standard_normal(min(length, samples(0.03)))
        burst = np.diff(burst, prepend=0.0) * np.exp(-np.arange(len(burst)) / RATE * 350.0)
        result[: len(burst)] += burst / 1.6 * np.abs(result[: samples(0.05)]).max() * gain(string["scrape"])
    result = np.repeat(result[:, None], 2, axis=1)
    return audio.glide(result, pitch - pitch[-1]) if moves else result


def play(synth, note, seconds, strength, random, before=None, turn=None):
    """A MIDI note held for `seconds`, as loud as the synth makes it; `before` is the note it slides from, and `turn` says
    how many octaves the filter's knob is turned up so many seconds after the note starts."""
    shape = synth.get("adsr", [0.003, 0.2, 1.0, 0.1])
    length, times = samples(seconds + shape[3]), 1 if "string" in synth else 2
    time = np.arange(times * length) / (times * RATE)
    pitch = np.full(len(time), float(note))
    if before is not None and synth.get("slide"):
        pitch += (before - note) * np.exp(-4.6 * time / synth["slide"])
    if "bend" in synth:
        start, arrives = synth["bend"]
        pitch += start * np.exp(-4.6 * time / arrives)
    if "vibrato" in synth:
        cents, speed, after = synth["vibrato"]
        pitch += cents / 100 * np.clip((time - after) / 0.4, 0, 1) * np.sin(2 * np.pi * speed * (time - after))
    if "string" in synth:
        result = plucked(synth["string"], pitch, strength, random)
        result = np.pad(result, ((0, length - len(result)), (0, 0)))
    else:
        result = audio.resample(waves(synth, pitch, time, random), 2)[:length]
    result = filtered(result, synth, note, seconds, strength, turn) * envelope(shape, seconds, length)[:, None]
    return audio.faded(result, fall=min(0.01, 0.5 * shape[3]))


def filtered(sound, synth, note, seconds, strength, turn=None):
    """A note through the synth's low-pass filter: "filter" is where it stands for a C4, how sharp it is and how far it
    follows the notes, "sweep" how many octaves its envelope opens it, "touch" how many a strong note does."""
    if "filter" not in synth:
        return sound
    hertz, sharp, follows = synth["filter"]
    octaves = np.full(len(sound), follows * (note - 60) / 12 + synth.get("touch", 0.0) * (strength - 0.7))
    if "sweep" in synth:
        octaves += synth["sweep"][0] * envelope(synth["sweep"][1:], seconds, len(sound))
    if "sway" in synth:
        far, speed = synth["sway"]
        octaves += far * np.sin(2 * np.pi * speed * np.arange(len(sound)) / RATE)
    if turn:
        octaves += turn(np.arange(len(sound)) / RATE)
    return audio.sweep(sound, "lowpass", np.clip(hertz * 2.0**octaves, 40.0, 18000.0), sharp, steps=STEPS)


def line(synth, notes, length, random, turn=None):
    """A voice on a synth that is "mono": one tone that runs on from note to note, `length` samples long. `notes` holds
    (start, held, MIDI note, strength, whether it slides into the next) of each, in seconds. A note that the last one slid
    into goes on with that one's envelopes: its pitch alone moves. `turn` is play()'s, from the start of the line."""
    shape = synth.get("adsr", [0.003, 0.2, 1.0, 0.1])
    time = np.arange(2 * length) / FINE
    pitch, strong, level, octaves = np.full(len(time), float(notes[0][2])), np.full(len(time), 0.7), np.zeros(len(time)), np.zeros(len(time))
    starts = [int(round(start * FINE)) for start, *_ in notes] + [len(time)]
    for number, (start, held, note, strength, _) in enumerate(notes):
        at, until, slid = starts[number], starts[number + 1], number > 0 and notes[number - 1][4]
        strong[at:until] = strength
        pitch[at:until] = note
        if slid:
            pitch[at:until] += (notes[number - 1][2] - note) * np.exp(-4.6 * time[: until - at] / synth.get("slide", 0.06))
            continue
        last = next(n for n in range(number, len(notes)) if not notes[n][4])  # Where this note, or what it slides into, lets go
        until, ends = starts[last + 1], notes[last][0] + notes[last][1]
        held = min(ends, until / FINE - shape[3]) - start  # In time for the next one, so that it doesn't click
        level[at:until] = envelope(shape, held, until - at, FINE)
        if "sweep" in synth:
            octaves[at:until] = synth["sweep"][0] * envelope(synth["sweep"][1:], held, until - at, FINE)
    strong = ndimage.uniform_filter1d(strong, int(0.004 * FINE))
    result = waves(synth, pitch, time, random).mean(axis=1)
    if "filter" in synth:
        hertz, sharp, follows = synth["filter"]
        octaves += follows * (pitch - 60) / 12 + synth.get("touch", 0.0) * (strong - 0.7)
        if "sway" in synth:
            octaves += synth["sway"][0] * np.sin(2 * np.pi * synth["sway"][1] * time)
        if turn:
            octaves += turn(time)
        result = ladder(result, hertz * 2.0**octaves, sharp)
    return audio.resample(np.repeat((result * level * strong)[:, None], 2, axis=1), 2)[:length]


def ladder(wave, hertz, sharp):
    """A wave through a low-pass of four steps, 24 dB an octave, whose end goes back into its start: the nearer `sharp` is
    to 1, the more it sings at the frequency where it stands, `hertz` at every sample. What goes in is limited softly, so
    that it never gets out of hand. Each sample needs the last one, so this is worked out one by one."""
    turn = np.tan(np.pi * np.clip(hertz, 20.0, 16000.0) / FINE)
    back, soft, result = 4.0 * sharp, math.tanh, []
    first = second = third = fourth = 0.0  # What each step holds
    for value, share in zip(wave.tolist(), (turn / (1.0 + turn)).tolist()):
        whole = share**4
        out = (whole * value + (1.0 - share) * (((first * share + second) * share + third) * share + fourth)) / (1.0 + back * whole)
        value = soft(value - back * out)
        moved = (value - first) * share
        value = moved + first
        first = value + moved
        moved = (value - second) * share
        value = moved + second
        second = value + moved
        moved = (value - third) * share
        value = moved + third
        third = value + moved
        moved = (value - fourth) * share
        value = moved + fourth
        fourth = value + moved
        result.append(value)
    return np.array(result)


def metal(seconds, hertz, random):
    """Pulses at pitches that don't belong together, as the cymbals of old drum machines are made."""
    time = np.zeros(2 * samples(seconds))
    result = np.zeros((len(time), 2))
    for pitch in hertz:
        for side in (0, 1):
            step = np.full(len(time), pitch * (1.0 + 0.002 * side) / FINE)
            result[:, side] += pulse(random.uniform() + np.cumsum(step), step, 0.5)
    return audio.faded(audio.resample(result, 2)[: samples(seconds)], 0.0004) / np.sqrt(len(hertz))
