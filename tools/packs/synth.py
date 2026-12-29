# SPDX-License-Identifier: CC0-1.0
"""The synthesiser that plays the "synths" of a pack's recipes.json: waves, a filter that opens and closes, and envelopes.

A synth is a table of numbers (README.md, "Synths"). Its waves are made at twice the rate, with their corners rounded, so
that high notes stay clean, and are then filtered; what is random in a note (where its waves start, how they drift) comes
from the sound it is in, so that the same recipe always makes the same sound.
"""
import numpy as np

import audio
from audio import RATE, gain, samples

FINE = 2 * RATE  # The rate at which waves are made
STEPS = 6  # Filters an octave, for one that moves (audio.sweep)
IN_STEP = {"saw": 0.0, "pulse": 0.0, "triangle": 0.25, "sine": 0.5}  # Where each wave starts for its lowest harmonic to add to the others'


def envelope(times, held, length):
    """The level of a note at every sample, from 0 to 1: it rises in `times[0]` seconds, sinks to `times[2]` in
    `times[1]`, and dies away in `times[3]` once its key goes up, after `held` seconds."""
    rise, sink, level, away = times
    time = np.arange(length) / RATE
    result = np.where(time < rise, (1 - np.exp(-3 * time / max(rise, 1e-6))) / (1 - np.exp(-3)),
                      level + (1 - level) * np.exp(-4.6 * np.maximum(time - rise, 0) / max(sink, 1e-6)))
    up = min(samples(held), length - 1)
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


def play(synth, note, seconds, strength, random, before=None):
    """A MIDI note held for `seconds`, as loud as the synth makes it; `before` is the note it slides from."""
    shape = synth.get("adsr", [0.003, 0.2, 1.0, 0.1])
    length = samples(seconds + shape[3])
    time = np.arange(2 * length) / FINE
    pitch = np.full(len(time), float(note))
    if before is not None and synth.get("slide"):
        pitch += (before - note) * np.exp(-4.6 * time / synth["slide"])
    if "bend" in synth:
        start, arrives = synth["bend"]
        pitch += start * np.exp(-4.6 * time / arrives)
    if "vibrato" in synth:
        cents, speed, after = synth["vibrato"]
        pitch += cents / 100 * np.clip((time - after) / 0.4, 0, 1) * np.sin(2 * np.pi * speed * (time - after))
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
    result = audio.resample(result, 2)[:length]
    result = filtered(result, synth, note, seconds, strength) * envelope(shape, seconds, length)[:, None]
    return audio.faded(result, fall=min(0.01, 0.5 * shape[3]))


def filtered(sound, synth, note, seconds, strength):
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
    return audio.sweep(sound, "lowpass", np.clip(hertz * 2.0**octaves, 40.0, 18000.0), sharp, steps=STEPS)


def metal(seconds, hertz, random):
    """Pulses at pitches that don't belong together, as the cymbals of old drum machines are made."""
    time = np.zeros(2 * samples(seconds))
    result = np.zeros((len(time), 2))
    for pitch in hertz:
        for side in (0, 1):
            step = np.full(len(time), pitch * (1.0 + 0.002 * side) / FINE)
            result[:, side] += pulse(random.uniform() + np.cumsum(step), step, 0.5)
    return audio.faded(audio.resample(result, 2)[: samples(seconds)], 0.0004) / np.sqrt(len(hertz))
