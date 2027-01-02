# SPDX-License-Identifier: CC0-1.0
"""A guitar's amplifier and its loudspeaker, for strings that were recorded straight from their pickups, which sound thin
and bare without them.

A note here is as in plucked.py: one channel, a numpy array of 64-bit floats at RATE. The recipe says what an amplifier is
like (README.md); none here is modelled on a maker's.
"""
import sys
from pathlib import Path

import numpy as np
from scipy import signal

sys.path.append(str(Path(__file__).resolve().parents[1] / "packs"))
from audio import RATE, cut, equalise, gain, loudest, samples  # noqa: E402 (tools/packs/audio.py)

FED = -18.0  # How loud a note comes in, in LUFS, so that the valves are pushed as hard by each
FINER = 8  # How many times RATE the valves work at, so that what they add above what can be heard doesn't fold back


def loudness(note):
    """How loud a note is as it starts, in LUFS, as a sampler plays it on both sides."""
    return loudest(np.repeat(note[: samples(1.5), None], 2, axis=1))


def _passed(note, kind, hertz):
    return signal.sosfilt(signal.butter(1, hertz, kind, fs=RATE * FINER, output="sos"), note)


def valve(note, push, lean, lowest, highest):
    """What a valve makes of a note that is `push` decibels louder than it takes: it rounds the wave's tops off, and those
    of one side sooner the more it is made to `lean`, which adds even partials to the odd ones. It hears what is above
    `lowest`, and lets through what is under `highest`."""
    pushed = _passed(note, "high", lowest) * gain(push)
    return _passed(_passed(np.tanh(pushed + lean) - np.tanh(lean), "high", 20.0), "low", highest)


def heard(note, amplifier):
    """The note as the loudspeaker of an amplifier plays it."""
    note = equalise(note[:, None] * gain(FED - loudness(note)), amplifier.get("before", []))[:, 0]
    if "valves" in amplifier:
        finer = signal.resample_poly(note, FINER, 1)
        for one in amplifier["valves"]:
            finer = valve(finer, *one)
        note = signal.resample_poly(finer, 1, FINER)
    lowest, highest = amplifier["range"]
    note = cut(equalise(note[:, None], amplifier["loudspeaker"]), lowest)
    return cut(note, None, highest, order=4)[:, 0]
