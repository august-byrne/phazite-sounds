# SPDX-License-Identifier: CC0-1.0
"""What make.py does to the recordings of a drum that is hit, one from each microphone, so that a sampler can play it: it
mixes them in time, starts at the hit, turns down peaks that stand too high, and ends where the drum has died away; and
it lets a roll go round for as long as its key is held. And at which velocity a hit sounds as hard as it was played.

A hit here is as in tools/packs/audio.py: a numpy array of 64-bit floats at RATE, one row a sample and one column a side.
Times are in seconds, levels in decibels.
"""
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage

sys.path.append(str(Path(__file__).resolve().parents[1] / "packs"))
from audio import RATE, cut, decibels, faded, gain, limited, loudest, peaks, samples  # noqa: E402 (tools/packs/audio.py)

AFTER = 64  # How many samples of a roll's start follow its loop's end, for a sampler that reads a little past it


def mixed(sounds):
    """One hit, from what each microphone heard of it and what the mix says of that microphone: its `level`; how many
    thousandths of a second `early` it comes in, as much later as it heard the drum than the nearest one, so that they
    add to each other and don't cancel; the hertz `above` which it is heard alone; and whether it is `turned` over, for
    one that a drum's skin moves away from as it moves towards the others."""
    whole = np.zeros((max(len(sound) for sound, _ in sounds), 2))
    for sound, how in sounds:
        early = samples(how.get("early", 0) / 1000)
        sound = np.pad(cut(sound, how.get("above")), ((max(0, -early), 0), (0, 0)))[max(0, early) :][: len(whole)]
        whole[: len(sound)] += sound * gain(how["level"]) * (-1 if how.get("turned") else 1)
    return whole


def started(sound, part, lead, rise):
    """The hit from `lead` before the moment when it first reaches `part` of its highest early peak, faded in over
    `rise`: what a hand, a foot or a stick does before that isn't the hit."""
    early = np.abs(sound[: samples(0.25)]).max(axis=1)
    return faded(sound[max(0, int(np.argmax(early >= part * early.max())) - samples(lead)) :], rise)


def ended(sound, longest, below=60.0):
    """The hit until it has fallen `below` its loudest moment, or into the noise of its own recording, or for `longest`;
    it fades out over its last third, two seconds at most, so that a cymbal that would ring for longer dies away too."""
    level = 10 * np.log10(np.maximum(0.0, ndimage.uniform_filter1d((sound**2).sum(axis=1), samples(0.03))) + 1e-20)
    heard = np.flatnonzero(level > max(level.max() - below, level[: -samples(0.03)].min() + 6.0))
    sound = sound[: min(heard[-1] + 1, samples(longest))]
    return faded(sound, fall=min(2.0, len(sound) / RATE / 3))


def evened(sound, most, lowest):
    """The hit with its peaks at most `most` over its loudness, that loudness in LUFS, and its highest peak. With a peak
    turned down a hit is a little less loud too, so that its peaks may stay a little higher than asked. Each peak is let
    go of within half a wave of the `lowest` hertz in the hit: no sooner, or its low notes would be distorted, and no
    later, or what comes after a hat's tick would be turned down with it."""
    measured = lambda part: (loudest(part), float(decibels(peaks(part).max())))
    loud, high = measured(sound)
    if high - loud > most:
        sound = limited(sound, loud + most, 0.5 / lowest)
        loud, high = measured(sound)
    return sound, loud, high


def rolled(sound, start, end, cross):
    """A roll that goes round from `end` to `start`: before its end it fades into what comes before its start, over
    `cross`. Returns it, with a little of the loop after its end, and the loop's first and last sample."""
    first, last, size = samples(start), samples(end), samples(cross)
    angle = ((np.arange(size) + 0.5) / size * np.pi / 2)[:, None]  # As loud in the middle of the fade, as its strokes don't meet
    result = sound[:last].copy()
    result[last - size :] = sound[last - size : last] * np.cos(angle) + sound[first - size : first] * np.sin(angle)
    return np.concatenate([result, result[first : first + AFTER]]), first, last - 1


# Strengths and velocities -----------------------------------------------------------------------------------------------


def velocity(under, tracking):
    """The velocity, from 1 to 127, at which Phazite's Sampler plays a recording so many decibels under how loud it
    plays it at 127, where `amp_veltrack` is `tracking`."""
    part = tracking / 100.0
    return float(np.clip(127.0 * np.sqrt(np.clip((gain(-under) - 1.0 + part) / part, 0.0, 1.0)), 1.0, 127.0))


def spans(velocities):
    """The lowest and the highest velocity that each of some recordings plays at, from the softest: every velocity plays
    the one that it is nearest to. One that has no velocity left gets None."""
    bounds = [1] + [int(np.floor((one + other) / 2)) + 1 for one, other in zip(velocities, velocities[1:])] + [128]
    return [(low, high - 1) if low < high else None for low, high in zip(bounds, bounds[1:])]
