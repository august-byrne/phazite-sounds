# SPDX-License-Identifier: CC0-1.0
"""What make.py does to the recording of a plucked string so that a sampler can play it: where it starts and ends, how far
it is off its pitch, the hum under it, how it rings on after the recording ends, and how strings make a chord.

A note here is one channel: a numpy array of 64-bit floats at RATE. Times are in seconds, levels in decibels.
"""
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage, signal

sys.path.append(str(Path(__file__).resolve().parents[1] / "packs"))
from audio import RATE, decibels, faded, gain, limited, loudest, peaks, samples  # noqa: E402 (tools/packs/audio.py)

WINDOW, HOP = 8192, 1024  # The windows in which a note's partials are held and turned, in samples
SOONEST = 12  # In how few samples a note may be faded in: a quarter of a millisecond, which a pluck hides
AFTER = 64  # How many samples of a loop's start follow its end, for a sampler that reads a little past it


def hertz(key):
    return 440.0 * 2.0 ** ((key - 69) / 12.0)


def pluck(note, lead, rise):
    """The sample at which a recording has come to `lead` before its pluck, which is where a quarter of the highest early
    peak is reached: the noise of a finger on the string isn't that loud. And over how many samples it is faded in from
    there: over `rise`, but no longer than until the pluck, for a recording that begins at it. With no lead a note starts
    where its recording does."""
    if lead <= 0:
        return 0, samples(rise)
    early = np.abs(note[: samples(0.3)])
    at = int(np.argmax(early > 0.25 * early.max()))
    first = max(0, at - samples(lead))
    return first, min(samples(rise), max(at - first, SOONEST))


def begun(note, first, count):
    """The note from its sample `first` on, faded in over `count` samples."""
    note = note[first:].copy()
    note[:count] *= 0.5 - 0.5 * np.cos(np.pi * np.arange(count) / count)
    return note


def started(note, lead, rise):
    """The note from `lead` before its pluck, faded in over `rise`."""
    return begun(note, *pluck(note, lead, rise))


def ended(note, longest, below=60.0):
    """The note until it has fallen `below` its loudest moment, or for `longest`. It fades out over its last third, two
    seconds at most, so that a string that would ring for longer, or whose recording ends too soon, dies away too."""
    level = ndimage.uniform_filter1d(note**2, samples(0.03))
    note = note[: min(int(np.flatnonzero(level > level.max() * gain(-below) ** 2)[-1]) + 1, samples(longest))]
    return faded(note[:, None], fall=min(2.0, len(note) / RATE / 3))[:, 0]


def cents_off(note, key, start=0.05, end=1.0):
    """How far the note is from its pitch over its first second, in cents: its first eight partials, each weighed by its
    level. A string that is plucked hard starts sharp and settles, so a longer look would leave short notes sharp. A note
    that is damped sooner is heard until its `end`, or what comes after it would be measured."""
    part = note[samples(start) : samples(end)]
    size = 1 << 19
    power = np.abs(np.fft.rfft(part * np.hanning(len(part)), size))
    found = []
    for number in range(1, 9):
        low, high = (int(number * hertz(key) * 2.0 ** (cents / 1200.0) * size / RATE) for cents in (-60, 60))
        top = low + int(np.argmax(power[low : high + 1]))
        if 30.0 < top * RATE / size < 1500.0:
            before, at, after = np.log(power[top - 1 : top + 2] + 1e-12)
            top += np.clip(0.5 * (before - after) / min(before - 2 * at + after, -1e-9), -1.0, 1.0)
            found.append((1200.0 * np.log2(top * RATE / size / (number * hertz(key))), np.exp(at)))
    cents, levels = np.array(found).T
    return float((cents * levels).sum() / levels.sum())


def without_hum(note, pitch, under, seconds):
    """The note with what sounds beneath it, the instrument's body and its other strings, at least `under` decibels
    below it as it starts and gone after `seconds`."""
    low, high = (signal.sosfilt(np.tile(signal.butter(2, 0.6 * pitch, kind, fs=RATE, output="sos"), (2, 1)), note)
                 for kind in ("low", "high"))  # Together they are the note again, but for its phase
    power = [(part[: samples(0.2)] ** 2).mean() + 1e-20 for part in (low, high)]
    over = max(0.0, under + 10 * np.log10(power[0] / power[1]))
    return high + low * gain(-over) * np.exp(-4.6 * np.arange(len(note)) / RATE / seconds)


def evened(note, most):
    """The note with its peaks at most `most` decibels over its loudness; that loudness, in LUFS, as a sampler plays it
    on both sides; its highest peak; and how far that was turned down. A plucked string is loudest as it starts, so its
    first second and a half tells it all. A short note is less loud once its peaks are down: they stay a little higher."""
    early = note[: samples(1.5), None]
    measured = lambda part: (loudest(np.repeat(part, 2, axis=1)), float(decibels(peaks(part).max())))
    loud, high = measured(early)
    over = high - loud - most
    if over <= 0:
        return note, loud, high, 0.0
    early = limited(early, loud + most)
    return np.concatenate([early[:, 0], note[len(early) :]]), *measured(early), over


# Several strings ------------------------------------------------------------------------------------------------------


def strummed(strings, apart):
    """Strings that are struck together, each so many seconds after the one before it."""
    late = [samples(number * apart) for number in range(len(strings))]
    chord = np.zeros(max(at + len(note) for at, note in zip(late, strings)))
    for at, note in zip(late, strings):
        chord[at : at + len(note)] += note
    return chord


def stopped(note, after, seconds):
    """The note as a hand stops it: `after` its start it dies away, by 20 decibels in so many `seconds`."""
    return note * gain(-20.0 / seconds * np.maximum(0.0, np.arange(len(note)) / RATE - after))


# Ringing on -----------------------------------------------------------------------------------------------------------


def unfaded(note, start, end):
    """A recording that its maker faded in a straight line from `start` to `end`, as it rang before that; its last
    moments, of which the fade left less than an eighth, stay quieter."""
    return note / np.clip((end - np.arange(len(note)) / RATE) / (end - start), 0.12, 1.0)


def falling(note, start, end, window=0.12):
    """How many decibels the note falls in a second, between two moments of it."""
    size = samples(window)
    total = np.concatenate([[0.0], np.cumsum(note**2)])
    at = np.arange(samples(start), min(samples(end), len(note) - size), samples(0.02))
    level = 10 * np.log10((total[at + size] - total[at]) / size + 1e-20)
    return float(-np.polyfit(at / RATE, level, 1)[0])


def _windows(note):
    """The note's spectra in overlapping windows, and the moment in the middle of each."""
    padded = np.concatenate([np.zeros(WINDOW), note, np.zeros(WINDOW)])
    cut = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[::HOP]
    return np.fft.rfft(cut * np.hanning(WINDOW + 1)[:-1], axis=1), (np.arange(len(cut)) * HOP - WINDOW / 2) / RATE


def _rejoined(spectra, length):
    """The sound of such spectra, `length` samples of it."""
    shape = np.hanning(WINDOW + 1)[:-1]
    result, weight = np.zeros((2, (len(spectra) - 1) * HOP + WINDOW))
    for number, part in enumerate(np.fft.irfft(spectra, axis=1) * shape):
        at = slice(number * HOP, number * HOP + WINDOW)
        result[at] += part
        weight[at] += shape * shape
    return (result / np.maximum(weight, 1e-9))[WINDOW : WINDOW + length]


def _around(pitch, size):
    """How many of a spectrum's steps lie between two partials, as an odd number."""
    return max(3, int(round(pitch * size / RATE)) | 1)


def held(note, pitch, since, ramp=0.4):
    """The note with each of its partials kept, from `since` on, at the level it has there; `ramp` before that it begins
    to be. What lies between the partials, the noise too, is kept so with the partial it is nearest to."""
    cut = max(0, samples(since - ramp) - WINDOW)  # Nothing changes before that
    spectra, moment = _windows(note[cut:])
    moment += cut / RATE
    power = ndimage.uniform_filter1d(np.abs(spectra) ** 2, _around(pitch, WINDOW), axis=1, mode="nearest")
    level = 10 * np.log10(np.maximum(0.0, ndimage.uniform_filter1d(power, 9, axis=0, mode="nearest")) + 1e-16)
    on = (moment >= since) & (moment <= len(note) / RATE - 0.1)
    time = moment[on] - moment[on].mean()  # Each partial's level falls along a straight line, which says where it is at `since`
    there = level[on].mean(axis=0) + (since - moment[on].mean()) * (time[:, None] * level[on]).sum(axis=0) / (time**2).sum()
    part = 0.5 - 0.5 * np.cos(np.pi * np.clip((moment - since) / ramp + 1.0, 0.0, 1.0))
    return np.concatenate([note[:cut], _rejoined(spectra * gain(np.clip(there - level, -15.0, 20.0) * part[:, None]), len(note) - cut)])


def loop_of(note, pitch, end, shortest, longest, cross):
    """Where a loop that ends at `end` starts best, in samples: where what comes before it is most like what comes
    before the end, for `cross` seconds."""
    bright = signal.lfilter([1.0, -1.0], [1.0, -np.exp(-2 * np.pi * 4 * pitch / RATE)], note)  # Not the lowest partial alone
    size, last, least, most = samples(cross), samples(end), samples(shortest), samples(longest)
    ending, before = bright[last - size : last], bright[last - size - most : last - least]
    total = np.concatenate([[0.0], np.cumsum(before**2)])
    alike = signal.correlate(before, ending, "valid", "fft") / np.sqrt((total[size:] - total[:-size]) * (ending**2).sum() + 1e-20)
    return last - most + int(np.argmax(alike))


def in_step(note, pitch, start, end, cross):
    """The note with each partial turned a little between a loop's start and its end, both in samples, so that it comes
    round in step: by less than half a turn over the whole loop, too little to hear as another pitch."""
    size, fine = samples(cross), 4 * WINDOW
    first, last = (np.fft.rfft(note[at - size : at] * np.hanning(size), fine) for at in (start, end))
    across, wide = last * np.conj(first), _around(pitch, fine)
    turn = np.angle(ndimage.uniform_filter1d(across.real, wide, mode="nearest") + 1j * ndimage.uniform_filter1d(across.imag, wide, mode="nearest"))
    cut = max(0, start - WINDOW)
    spectra, moment = _windows(note[cut:])
    far = np.clip((moment * RATE + cut - start) / (end - size - start), 0.0, 1.0)
    return np.concatenate([note[:cut], _rejoined(spectra * np.exp(-1j * turn[::4][None] * far[:, None]), len(note) - cut)])


def looped(note, start, end, cross):
    """The note up to its loop's end, which fades into what comes before the loop's start, and a little of the loop after."""
    size = samples(cross)
    fade = 0.5 - 0.5 * np.cos(np.pi * (np.arange(size) + 0.5) / size)
    result = note[:end].copy()
    result[end - size :] = note[end - size : end] * (1 - fade) + note[start - size : start] * fade
    return np.concatenate([result, result[start : start + AFTER]])


def unsteady(note, pitch, start, end):
    """How far a loop's first twelve partials come and go while it repeats: the most that one of them changes, as a part
    of the strongest of them. 0 is a loop that never moves."""
    size = 4096 if pitch > 60 else 8192
    loop = note[start:end]
    around = np.concatenate([loop, np.resize(loop, size)])
    cut = np.lib.stride_tricks.sliding_window_view(around, size)[:: size // 8]
    spectra = np.abs(np.fft.rfft(cut * np.hanning(size), axis=1)) ** 2
    middle = [int(round(number * pitch * size / RATE)) for number in range(1, 13)]
    level = np.sqrt(np.stack([spectra[:, max(0, at - 1) : at + 2].sum(axis=1) for at in middle if at + 2 < spectra.shape[1]]))
    return float(np.ptp(level, axis=1).max() / level.mean(axis=1).max())


def ringing(note, pitch, since, end, shortest, longest, cross, steady=0.03):
    """A note that rings on for as long as it is held: as it was recorded until `since`, then every partial at the level
    it has there, and a loop. The loop ends at `end`, or earlier where a string's own beating lets a partial fade away
    for a moment in the loops that end there: the first that is steady is taken, or else the steadiest. Returns the
    note, the loop's first and last sample, how unsteady it is, and the decibels that the note fell in a second, for the
    sampler's envelope to let it fall on."""
    rate, note, best = falling(note, 2.4, end), held(note, pitch, since), None
    for last in np.arange(end, since + cross + shortest - 0.1, -0.1):
        start = loop_of(note, pitch, last, shortest, min(longest, last - since - cross + 0.1), cross)
        tried = looped(in_step(note, pitch, start, samples(last), cross), start, samples(last), cross)
        swing = unsteady(tried, pitch, start, samples(last))
        if best is None or swing < best[3]:
            best = tried, start, samples(last) - 1, swing, rate
        if swing < steady:
            break
    return best


def envelope(rate, since, speed=1.0):
    """The hold and the decay, in seconds, with which Phazite's Sampler lets a note fall by `rate` decibels a second
    from `since` on, played at `speed`: a decay there starts at 40.5 decibels in its own time, and ends in silence."""
    return since / speed, min(100.0, 40.5 / max(rate, 0.41) / speed)
