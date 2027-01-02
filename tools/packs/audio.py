# SPDX-License-Identifier: CC0-1.0
"""What render.py makes sounds with: reading and tuning recordings, filters, halls, synthesis, levels and seams.

Sound is a numpy array of 64-bit floats, one row a sample and one column a channel (always two: left and right), at
RATE. Times are in seconds, pitches in semitones, levels in decibels. Whatever is random is drawn from seeded(), so that
the same recipe always makes the same sound.
"""
import hashlib
from fractions import Fraction

import numpy as np
import soundfile
from scipy import interpolate, ndimage, signal

RATE = 44100
VOWELS = {"i": (270, 2290, 3010), "e": (530, 1840, 2480), "a": (730, 1090, 2440), "o": (570, 840, 2410), "u": (300, 870, 2240)}  # Where a voice rings in each, in hertz (Peterson and Barney, 1952)


def seeded(text):
    """Random numbers that depend on a text alone."""
    return np.random.default_rng(int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big"))


def gain(decibels):
    return 10.0 ** (decibels / 20.0)


def decibels(value):
    return 20.0 * np.log10(np.maximum(value, 1e-12))


def samples(seconds):
    return int(round(seconds * RATE))


# Recordings: reading them, and playing them at another speed ---------------------------------------------------------


def read(path, start=0.0, seconds=None):
    """A recording, or `seconds` of it from `start`, as two channels at RATE."""
    with soundfile.SoundFile(path) as file:
        file.seek(int(start * file.samplerate))
        sound = file.read(-1 if seconds is None else int(np.ceil(seconds * file.samplerate)), dtype="float64", always_2d=True)
        rate = file.samplerate
    if sound.shape[1] == 1:
        sound = np.repeat(sound, 2, axis=1)
    return resample(sound[:, :2], Fraction(rate, RATE))


def resample(sound, speed):
    """The sound played `speed` times as fast, so shorter and higher when that is more than 1."""
    speed = Fraction(speed).limit_denominator(1000)
    if speed == 1:
        return sound
    up, down = speed.denominator, speed.numerator
    widest = max(up, down)
    taps = signal.firwin(2 * 24 * widest + 1, 0.96 / widest, window=("kaiser", 9.0))
    return signal.resample_poly(sound, up, down, axis=0, window=taps)


def repitch(sound, semitones):
    return resample(sound, 2.0 ** (semitones / 12.0)) if semitones else sound


def glide(sound, semitones):
    """The sound at a speed that changes: `semitones` has a value for every sample of the result."""
    places = np.concatenate([[0.0], np.cumsum(2.0 ** (semitones / 12.0))[:-1]])
    places = places[places < len(sound) - 1]
    return np.stack([ndimage.map_coordinates(sound[:, c], [places], order=3) for c in (0, 1)], axis=1)


def wavering(sound, cents, speed, random):
    """The sound from a tape or a record that doesn't run evenly: its pitch wanders by about so many `cents`, back and forth
    `speed` times a second, never twice in the same way."""
    time = np.arange(2 * len(sound)) / RATE
    waves = [(size, speed * times * random.uniform(0.9, 1.1), random.uniform(0, 2 * np.pi)) for size, times in ((0.6, 1.0), (0.3, 1.7), (0.35, 0.43))]
    return glide(sound, cents / 100.0 * sum(size * np.sin(2 * np.pi * often * time + turn) for size, often, turn in waves))


def scratched(sound, places):
    """The sound as a record that a hand moves: `places` holds [[seconds, where in the sound], ...], in seconds too. The hand
    goes smoothly from one to the next and stops where it turns round, and a slower record is lower and quieter."""
    times, where = (np.array(values, dtype=float) for values in zip(*places))
    fine = np.arange(4 * samples(times[-1])) / (4 * RATE)  # Four times the rate, as a fast hand makes a high sound
    path = interpolate.PchipInterpolator(times, where)
    at, speed = path(fine) * 2 * RATE, np.abs(path.derivative()(fine))
    source = resample(sound, Fraction(1, 2))
    read = [ndimage.map_coordinates(source[:, c], [at], order=3, mode="constant") * np.minimum(speed, 1.0) for c in (0, 1)]
    return resample(np.stack(read, axis=1), 4)


def stretch(sound, seconds, random, window=0.35):
    """The sound smeared out to a new length without changing its pitch (the Paulstretch method)."""
    size = samples(window) // 4 * 4
    shape = np.sqrt(np.hanning(size + 1)[:-1])
    hop, count = size // 4, int(np.ceil(samples(seconds) / (size // 4))) + 4
    sound = np.pad(sound, ((size // 2, size), (0, 0)))
    starts = np.linspace(0, len(sound) - size - 1, count).astype(int)
    result = np.zeros((count * hop + size, 2))
    pitch = np.fft.rfftfreq(size, 1 / RATE)
    apart = np.clip((pitch - 120.0) / 380.0, 0.0, 1.0)  # The lows stay in the middle
    for number, start in enumerate(starts):
        spectrum = np.abs(np.fft.rfft(sound[start : start + size] * shape[:, None], axis=0))
        turn = random.uniform(0, 2 * np.pi, len(pitch))
        other = random.uniform(-np.pi, np.pi, len(pitch)) * apart
        turns = np.stack([turn, turn + other], axis=1)
        result[number * hop : number * hop + size] += np.fft.irfft(spectrum * np.exp(1j * turns), axis=0) * shape[:, None]
    return result[size // 2 : size // 2 + samples(seconds)] / 2.0


def grained(sound, grain, times):
    """The sound `times` as long at the same pitch, as the first samplers stretched it: in grains of `grain` seconds, each
    played that many times before the next one, with the buzz that this makes."""
    size, cross = samples(grain), samples(grain) // 6
    rise = (np.arange(cross) + 0.5) / cross
    shape = np.concatenate([rise, np.ones(size - cross), rise[::-1]])[:, None]
    count, padded = int(np.ceil(len(sound) / size) * times), np.pad(sound, ((0, 2 * size), (0, 0)))
    result = np.zeros((count * size + cross, 2))
    for number in range(count):
        start = int(number / times) * size
        result[number * size : (number + 1) * size + cross] += padded[start : start + size + cross] * shape
    result[:cross] = padded[:cross]  # Its beginning as it is, so that a drum still hits at once
    return result


def first_sound(sound, below=-36.0):
    """Where a recording starts to be heard: the first sample within `below` decibels of its peak."""
    size = np.abs(sound).max(axis=1)
    return int(np.argmax(size > size.max() * gain(below))) if size.max() > 0 else 0


def last_sound(sound, below=-60.0):
    """Where a sound has died away: just after the last sample within `below` decibels of its peak."""
    size = np.abs(sound).max(axis=1)
    return len(size) - int(np.argmax(size[::-1] > size.max() * gain(below))) if size.max() > 0 else len(size)


def attack(sound):
    """Where a note is felt to begin: where its first half second comes within 8 decibels of its loudest."""
    level = ndimage.uniform_filter1d((sound[: samples(0.5)] ** 2).sum(axis=1), samples(0.005))
    return int(np.argmax(level > level.max() * gain(-16.0))) if level.max() > 0 else 0


def onset(sound):
    """Where to start playing a recording: at its first sound, or just before its hit when only the noise of a hand or
    a stick comes first, so that a drum sounds the moment it is played."""
    first = first_sound(sound)
    hit = first + attack(sound[first:])
    return max(0, hit - samples(0.003)) if hit - first < samples(0.12) else max(0, first - samples(0.001))


def held(sound, length):
    """The sound made at least `length` samples long, by going back into its steady middle as often as it takes."""
    start, end = int(len(sound) * 0.3), int(len(sound) * 0.75)
    cross = min((end - start) // 2, samples(0.6))
    angle = ((np.arange(cross) + 0.5) / cross * np.pi / 2)[:, None]
    while len(sound) < length:
        joined = sound[end - cross : end] * np.cos(angle) + sound[start : start + cross] * np.sin(angle)
        sound = np.concatenate([sound[: end - cross], joined, sound[start + cross :]])
        end += end - cross - start
    return sound


def centred(sound):
    """The sound with its two channels made as loud as each other, so that it doesn't lean to one side."""
    loud = np.sqrt((sound**2).mean(axis=0))
    if min(loud) <= 0:
        return np.repeat(sound.mean(axis=1, keepdims=True), 2, axis=1)
    lean = np.clip(np.sqrt(loud[0] / loud[1]), 0.4, 2.5)
    return sound * np.array([1.0 / lean, lean])


def cents_off(sound, note):
    """How far a recording of a MIDI note is from being in tune, in cents, from its strongest harmonics."""
    part = sound.mean(axis=1)[samples(0.05) : samples(3.0)]
    size = 1 << 18
    power = np.abs(np.fft.rfft(part * np.hanning(len(part)), size))
    pitch = 440.0 * 2.0 ** ((note - 69) / 12.0)
    steps = np.arange(-60, 61)
    score = np.zeros(len(steps))
    for harmonic in range(1, 7):
        at = pitch * harmonic * 2.0 ** (steps / 1200.0) * size / RATE
        if at[-1] < len(power) - 2:
            near = np.interp(at, np.arange(len(power)), power)
            score += near / max(near.max(), 1e-9) * np.sqrt(near.max())
    return float(steps[int(np.argmax(ndimage.gaussian_filter1d(score, 2.0)))])


# Shapes and filters ---------------------------------------------------------------------------------------------------


def curve(points, length, logarithmic=False):
    """A value for every sample from [[seconds, value], ...], straight between the points (or even in ratio)."""
    times = np.array([p[0] for p in points], dtype=float) * RATE
    values = np.array([p[1] for p in points], dtype=float)
    line = np.interp(np.arange(length), times, np.log(values) if logarithmic else values)
    return np.exp(line) if logarithmic else line


def faded(sound, rise=0.0, fall=0.0):
    """The sound with a smooth start and end."""
    sound = sound.copy()
    for seconds, at_start in ((rise, True), (fall, False)):
        length = min(samples(seconds), len(sound))
        if length > 0:
            ramp = 0.5 - 0.5 * np.cos(np.pi * (np.arange(length) + 0.5) / length)
            if at_start:
                sound[:length] *= ramp[:, None]
            else:
                sound[-length:] *= ramp[::-1, None]
    return sound


def cut(sound, low=None, high=None, order=2):
    """The sound without what is below `low` and above `high`, in hertz."""
    if low:
        sound = signal.sosfilt(signal.butter(order, low, "high", fs=RATE, output="sos"), sound, axis=0)
    if high and high < RATE * 0.49:
        sound = signal.sosfilt(signal.butter(order, high, "low", fs=RATE, output="sos"), sound, axis=0)
    return sound


def biquad(kind, hertz, amount=0.0, width=0.707):
    """One second-order filter section (Robert Bristow-Johnson's cookbook); `width` is its Q."""
    a, w = 10.0 ** (amount / 40.0), 2 * np.pi * min(hertz, RATE * 0.48) / RATE
    cos, alpha = np.cos(w), np.sin(w) / (2.0 * width)
    if kind == "bell":
        b, c = [1 + alpha * a, -2 * cos, 1 - alpha * a], [1 + alpha / a, -2 * cos, 1 - alpha / a]
    elif kind in ("low", "high"):  # Shelves
        side, root = (-1 if kind == "high" else 1), 2 * np.sqrt(a) * alpha
        b = [a * ((a + 1) - side * (a - 1) * cos + root), side * 2 * a * ((a - 1) - side * (a + 1) * cos),
             a * ((a + 1) - side * (a - 1) * cos - root)]
        c = [(a + 1) + side * (a - 1) * cos + root, -side * 2 * ((a - 1) + side * (a + 1) * cos),
             (a + 1) + side * (a - 1) * cos - root]
    elif kind == "lowpass":
        b, c = [(1 - cos) / 2, 1 - cos, (1 - cos) / 2], [1 + alpha, -2 * cos, 1 - alpha]
    else:  # highpass
        b, c = [(1 + cos) / 2, -(1 + cos), (1 + cos) / 2], [1 + alpha, -2 * cos, 1 - alpha]
    return np.array([[b[0] / c[0], b[1] / c[0], b[2] / c[0], 1.0, c[1] / c[0], c[2] / c[0]]])


def equalise(sound, bands):
    """`bands` holds [hertz, decibels, "low" | "high" | Q], a shelf or a bell each."""
    for hertz, amount, shape in bands:
        kind = shape if shape in ("low", "high") else "bell"
        sound = signal.sosfilt(biquad(kind, hertz, amount, 0.707 if kind != "bell" else shape), sound, axis=0)
    return sound


def sweep(sound, kind, hertz, width=0.8, twice=True, steps=3):
    """The sound through a filter that moves: `hertz` has its frequency at every sample. It is mixed at each moment from
    fixed filters, `steps` of them an octave, so it has the sound of a real filter and never clicks."""
    low, high = np.log2(hertz.min()), np.log2(hertz.max())
    steps = np.linspace(low, high, max(2, int(np.ceil((high - low) * steps)) + 1)) if high > low else np.array([low])
    place = np.interp(np.log2(hertz), steps, np.arange(len(steps)))
    result = np.zeros_like(sound)
    for number, step in enumerate(steps):
        share = np.clip(1.0 - np.abs(place - number), 0.0, 1.0)
        if share.max() > 0:
            section = biquad(kind, 2.0**step, width=width)
            passed = signal.sosfilt(np.vstack([section, biquad(kind, 2.0**step)]) if twice else section, sound, axis=0)
            result += passed * share[:, None]
    return result


def shaped(sound, level, size=1024):
    """The sound through a filter that is drawn anew for every moment: `level` gives how much of each frequency is left, for
    a row of hertz and a column of seconds, on the left (0) or the right (1). What is below 100 Hz stays as it is. Before its
    start and after its end the filter hears the sound turned round, so that it starts and ends as it did, without a click."""
    hop, window = size // 4, np.sqrt(np.hanning(size + 1)[:-1])
    padded = np.pad(sound, ((size, size), (0, 0)), "reflect", reflect_type="odd")
    starts, result = np.arange(0, len(padded) - size + 1, hop), np.zeros((len(padded), 2))
    pitch, time = np.maximum(np.fft.rfftfreq(size, 1 / RATE), 1.0)[None, :], (starts[:, None] - size / 2) / RATE
    own = np.clip(np.log2(pitch / 100.0), 0.0, 1.0)
    for side in (0, 1):
        parts = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(padded[:, side], size)[::hop] * window, axis=1)
        parts = np.fft.irfft(parts * (1.0 - own + own * level(pitch, time, side)), size, axis=1) * window
        for start, part in zip(starts, parts):
            result[start : start + size, side] += part / 2.0
    return result[size : size + len(sound)]


def phased(sound, hertz, octaves, speed, sharp):
    """The sound through a phaser: four notches that wander up and down by so many `octaves` around `hertz`, `speed` times
    a second, the right side a little ahead. The nearer `sharp` is to 1, the more only what is between them is left."""
    def level(pitch, time, side):
        turn = np.exp(-16j * np.arctan(pitch / (hertz * 2.0 ** (octaves * np.sin(2 * np.pi * speed * time + 0.5 * side)))))
        return np.abs((1.0 + turn) * (1.0 - sharp) / (1.0 - sharp * turn)) / 2.0
    return shaped(sound, level)


def spoken(sound, vowels):
    """The sound as if a mouth formed it: `vowels` holds [seconds, "a"], ..., and it moves from each to the next."""
    times, names = zip(*vowels)
    return _formed(sound, lambda time, number: np.interp(time, times, np.log([VOWELS[name][number] for name in names])))


def talking(sound, swings, beat):
    """The sound as if a mouth formed it that moves in time with the music: `swings` are as wobbled()'s, between two vowels."""
    ends = np.log([[VOWELS[name] for name in names] for _, _, *names in swings])
    return _formed(sound, lambda time, number: _swinging(time, swings, beat, ends[:, :, number]))


def _formed(sound, where):
    """The sound with the three tones that a mouth rings at: `where` gives the logarithm of each one's hertz as time goes on."""
    def level(pitch, time, _):
        result = 0.05
        for number, (loud, wide) in enumerate(((1.0, 90.0), (0.8, 110.0), (0.4, 170.0))):
            ring = np.exp(where(time, number))
            result = result + loud / np.sqrt(1.0 + ((pitch / ring - ring / pitch) * ring / wide) ** 2)
        return result
    return shaped(sound, level)


def vocoded(voice, notes, random, bands=20, size=1024):
    """What a voice says, on MIDI notes: sawtooths, and noise for its consonants, as loud as the voice is in each of so many
    bands of its frequencies at each moment."""
    hop, window = size // 4, np.sqrt(np.hanning(size + 1)[:-1])
    length, seconds = len(voice), len(voice) / RATE + 2 * size / RATE
    hertz = np.fft.rfftfreq(size, 1 / RATE)
    middles = np.geomspace(110.0, 11000.0, bands)
    place = np.clip(np.interp(np.log(np.maximum(hertz, 1.0)), np.log(middles), np.arange(bands)), 0, bands - 1)
    share = np.maximum(0.0, 1.0 - np.abs(place[:, None] - np.arange(bands)))  # How much of each frequency is in each band

    def parts(wave):
        padded = np.pad(wave, (size, 2 * size))[: length + 3 * size]
        return np.fft.rfft(np.lib.stride_tricks.sliding_window_view(padded, size)[::hop] * window, axis=1)

    said = np.abs(parts(voice.mean(axis=1))) ** 2
    hiss = said[:, hertz > 3500.0].sum(axis=1) / (said.sum(axis=1) + 1e-12)
    hiss = np.clip((hiss - 0.25) / 0.35, 0.0, 1.0)[:, None]
    level = np.sqrt(said @ share)
    tone, breath, result = saws(seconds, notes, 3, 9.0, random), noise(seconds, 0.0, random), np.zeros((length + 3 * size, 2))
    tone, breath = tone / np.sqrt((tone**2).mean()), breath / np.sqrt((breath**2).mean())
    for side in (0, 1):
        own = parts(tone[:, side]) * (1.0 - hiss) + parts(breath[:, side]) * hiss
        even = level / np.sqrt((np.abs(own) ** 2) @ share + 1e-9)  # A carrier's own bands are made as loud as each other first
        own = np.fft.irfft(own * (even @ share.T) * np.clip(hertz / 80.0 - 1.0, 0.0, 1.0), size, axis=1) * window
        for start, part in zip(range(0, len(result) - size + 1, hop), own):
            result[start : start + size, side] += part / 2.0
    return result[size : size + length]


def wobbled(sound, swings, beat, sharp=0.8):
    """The sound through a low-pass that swings in time with the music, whose beats last `beat` seconds. `swings` holds
    [beat, times a beat, hertz, hertz], ...: from that beat on it goes from the one frequency to the other and back, so many
    times a beat, or stays at the first if that is 0. A fifth number is how many decibels quieter the sound is at the lower
    one of the two, as if it breathed."""
    time, smooth = np.arange(len(sound)) / RATE, lambda line: ndimage.uniform_filter1d(line, samples(0.004))
    line = _swinging(time, swings, beat, np.log([swing[2:4] for swing in swings]))
    swung = sweep(sound, "lowpass", np.exp(smooth(line)), sharp, steps=6)
    if all(len(swing) == 4 for swing in swings):
        return swung
    levels = [[-less * (one < other), -less * (other < one)] for _, _, one, other, less in ((*swing, 0.0)[:5] for swing in swings)]
    return swung * gain(smooth(_swinging(time, swings, beat, np.array(levels))))[:, None]


def _swinging(time, swings, beat, ends):
    """Where something that swings between two `ends` for each of `swings` is, at each moment of `time`."""
    starts, often = (np.array(values, dtype=float) for values in zip(*(swing[:2] for swing in swings)))
    number = np.maximum(np.searchsorted(starts, time / beat, "right") - 1, 0)
    there = 0.5 - 0.5 * np.cos(2 * np.pi * often[number] * (time / beat - starts[number]))
    return ends[number, 0] + (ends[number, 1] - ends[number, 0]) * there


def gated(sound, strengths, step):
    """The sound chopped in time with the music: each of `strengths` says how much of it is heard for `step` seconds, or is
    None where it goes on from the one before. They start again when they are through. It opens at once, and shuts within the
    last third of a step."""
    number, within = np.divmod(np.arange(len(sound)) / RATE, step)
    number, goes_on, heard = number.astype(int) % len(strengths), np.array([strength is None for strength in strengths]), []
    for strength in strengths:
        heard.append(heard[-1] if strength is None else strength)
    opens = np.where(goes_on[number], 1.0, np.clip(within / 0.003, 0.0, 1.0))
    shuts = np.where(np.roll(goes_on, -1)[number], 1.0, np.clip((step - within) / (step / 3), 0.0, 1.0))
    ways = opens * opens * (3.0 - 2.0 * opens) * shuts * shuts * (3.0 - 2.0 * shuts)
    return sound * (np.array(heard)[number] * ways)[:, None]


def crushed(sound, hertz, bits):
    """The sound as an old sampler plays it: `hertz` samples a second, each held until the next one, of so many `bits`."""
    top = np.abs(sound).max()
    if top <= 0:
        return sound
    finer, steps = signal.resample_poly(sound / top, 4, 1, axis=0), 2.0 ** (bits - 1)
    each = 4.0 * RATE / hertz
    kept = finer[(np.floor(np.arange(len(finer)) / each) * each).astype(int)]
    return signal.resample_poly(np.round(kept * steps) / steps, 1, 4, axis=0) * top


def driven(sound, amount):
    """The sound pushed `amount` decibels into a soft limit, worked out at four times the rate so nothing folds back."""
    top = np.abs(sound).max()
    if top <= 0 or amount <= 0:
        return sound
    push = gain(amount)
    louder = signal.resample_poly(sound / top, 4, 1, axis=0)
    return signal.resample_poly(np.tanh(louder * push) / np.tanh(push), 1, 4, axis=0) * top


def folded(sound, amount):
    """The sound with its peaks folded over: they reach `amount` times as far as the wave goes before it turns back, which
    gives a plain tone hollow, metallic highs that change with its level. Worked out at four times the rate, as driven() is."""
    top = np.abs(sound).max()
    if top <= 0:
        return sound
    finer = signal.resample_poly(sound / top, 4, 1, axis=0)
    return signal.resample_poly(np.sin(np.pi / 2 * amount * finer), 1, 4, axis=0) * top


def dense(sound, amount):
    """The sound made thick and even: in its lows, its middle and its highs, each on its own, what is quiet comes up and what
    is loud goes down, by at most `amount` decibels. What is almost silent stays so."""
    def split(part, hertz):
        return [signal.sosfilt(np.tile(signal.butter(2, hertz, kind, fs=RATE, output="sos"), (2, 1)), part, axis=0) for kind in ("low", "high")]
    level = lambda part, seconds: 10 * np.log10(np.maximum(_followed((part**2).mean(axis=1), seconds), 1e-14))
    low, rest = split(sound, 120.0)
    middle, high = split(rest, 2500.0)
    low = sum(split(low, 2500.0))  # Turned as the other two were, so that the three still add up to the sound
    top, result = level(sound, 0.02).max(), np.zeros_like(sound)
    for part, less, seconds in ((low, 3.0, 0.04), (middle, 4.0, 0.015), (high, 10.0, 0.008)):
        now = level(part, seconds)
        change = np.clip(0.65 * (top - less - now), -amount, amount) * np.clip((now - top + 60.0) / 20.0, 0.0, 1.0)
        result += part * gain(_followed(change, seconds))[:, None]
    return result


def placed(sound, pan=0.0, width=1.0):
    """The sound made narrower or wider, then moved to the left (-1) or the right (1), as loud as before."""
    if width != 1.0:
        middle, side = sound.mean(axis=1), (sound[:, 0] - sound[:, 1]) / 2 * width
        sound = np.stack([middle + side, middle - side], axis=1)
    angle = (pan + 1) * np.pi / 4
    return sound * np.array([np.cos(angle), np.sin(angle)]) * np.sqrt(2) if pan else sound


def low_in_the_middle(sound, hertz=110.0):
    """The sound with what is below `hertz` the same on both sides, so that its lows stay whole on every loudspeaker."""
    middle, side = sound.mean(axis=1, keepdims=True), (sound[:, :1] - sound[:, 1:]) / 2
    filters = signal.butter(1, hertz, "high", fs=RATE, output="sos")
    side = signal.sosfiltfilt(filters, side, axis=0, padlen=min(len(sound) - 1, samples(0.05)))  # Both ways, so that a hum isn't turned to one side
    return np.concatenate([middle + side, middle - side], axis=1)


def ensemble(sound, seconds=0.018, depth=0.0025, speed=0.6):
    """The sound with slowly wandering copies of itself, for width."""
    time = np.arange(len(sound)) / RATE
    result = sound * 0.7
    for number, turn in enumerate((0.0, 2.1, 4.2)):
        late = (seconds + depth * np.sin(2 * np.pi * speed * (1 + 0.13 * number) * time + turn)) * RATE
        for c in (0, 1):
            other = np.maximum(np.arange(len(sound)) - late * (1 + 0.11 * c), 0)
            result[:, c] += 0.42 * ndimage.map_coordinates(sound[:, c], [other], order=1)
    return result


def chorus(sound, speed, depth):
    """The sound with a copy beside it that comes a few milliseconds late, by `depth` milliseconds more and then less,
    `speed` times a second, and on the right the other way round than on the left: the width of old synthesisers."""
    place = np.arange(len(sound))
    sway = 2.0 / np.pi * np.arcsin(np.sin(2 * np.pi * speed * place / RATE))
    result = sound * 0.75
    for side, way in ((0, 1.0), (1, -1.0)):
        late = (0.0035 + 0.0005 * depth * (1.0 + way * sway)) * RATE
        result[:, side] += 0.65 * ndimage.map_coordinates(sound[:, side], [np.maximum(place - late, 0)], order=3)
    return result


def echoed(sound, seconds, level, less, dark=3500.0):
    """The sound with echoes `seconds` apart, on one side and then on the other: the first at `level` decibels, each next
    one `less` decibels quieter and darker than the last, until they are too quiet to hear."""
    count = max(1, int((level + 50.0) / less) + 1)
    result = np.pad(sound, ((0, samples(seconds * count)), (0, 0)))
    echo = np.repeat(sound.mean(axis=1, keepdims=True), 2, axis=1)
    for number in range(count):
        echo, at = cut(echo, 160.0, dark, order=1), samples(seconds * (number + 1))
        result[at : at + len(echo)] += placed(echo, 0.75 * (-1) ** (number + 1)) * gain(level - less * number)
    return result


def ducked(loop, seconds, depth, back):
    """A loop turned down by `depth` decibels every `seconds`, as if a kick pushed it away, and up again within `back`."""
    since = (np.arange(len(loop)) / RATE) % seconds
    return _pushed(loop, since, since - seconds, depth, back)


def ducked_by(sound, kicks, depth, back):
    """A sound turned down in the same way at each of the moments `kicks`, which are in order."""
    time, kicks = np.arange(len(sound)) / RATE, np.concatenate([[-1e6], kicks, [1e6]])
    number = np.searchsorted(kicks, time, "right")
    return _pushed(sound, time - kicks[number - 1], time - kicks[number], depth, back)


def _pushed(sound, since, until, depth, back):
    down = 0.5 + 0.5 * np.cos(np.pi * np.clip(since / back, 0.0, 1.0))
    down = np.maximum(down, (until + 0.005) / 0.005)  # It goes down just before each kick, so that it doesn't click
    return sound * gain(-depth * down)[:, None]


# Halls ----------------------------------------------------------------------------------------------------------------


def hall(seconds, size=1.0, dark=5000.0, late=0.02, early=-3.0, low_cut=90.0, gate=None):
    """A hall's answer to a click, made from noise: `seconds` until its middle dies away by 60 dB, `size` how far its
    walls are, `dark` where its highs die twice as fast, `late` until it answers, `early` how loud its first reflections
    are, `gate` after how many seconds it is cut off, if it is. It has four paths, from each side to each side, so a sound
    on one side still fills the hall."""
    random = seeded(f"hall {seconds} {size} {dark}")
    length = samples(seconds * 1.25 + late)
    time = np.arange(length) / RATE
    pitch = np.fft.rfftfreq(length, 1 / RATE)
    edges = 62.5 * 2.0 ** np.arange(0, 9)
    paths = np.zeros((length, 4))
    noise = np.fft.rfft(random.standard_normal((length, 4)), axis=0)
    middle, own = noise[:, :1], np.clip(np.log2(np.maximum(pitch, 1) / 150.0), 0, 1)[:, None]
    noise = middle * np.sqrt(1 - own**2) + noise * own  # The lows are the same on both sides, as in a real hall
    where = np.log2(np.maximum(pitch, 1.0) / edges[0])
    for number, edge in enumerate(edges):
        share = np.clip(1.0 - np.abs(where - number), 0.0, 1.0)
        if number == 0:
            share = np.where(where < 0, 1.0, share)
        if number == len(edges) - 1:
            share = np.where(where > number, 1.0, share)
        dies = seconds * (1.15 if edge < 200 else 1.0) / (1.0 + (edge / dark) ** 1.3)
        band = np.fft.irfft(noise * np.sqrt(share)[:, None], length, axis=0)
        paths += band * np.exp(-6.91 * time / max(dies, 0.05))[:, None]
    paths *= (1.0 - np.exp(-time / (0.018 * size)))[:, None]
    paths /= np.sqrt((paths**2).sum(axis=0))
    if early > -60:
        first = np.zeros_like(paths)
        for path in range(4):
            times = np.sort(random.uniform(0.006, 0.075, 18)) * size
            for at in times[times < seconds]:
                first[samples(at), path] += random.choice([-1.0, 1.0]) * 0.02 / (0.02 + at)
        blur = random.standard_normal((samples(0.004), 1)) * np.hanning(samples(0.004))[:, None]
        first = signal.fftconvolve(first, blur, axes=0)[:length]
        paths += first / np.sqrt((first**2).sum(axis=0)) * gain(early)
    paths = cut(paths, low_cut, 11000.0, order=1)
    paths = np.pad(paths, ((samples(late), 0), (0, 0)))[:length]
    paths = faded(paths[:, :2], fall=seconds * 0.2), faded(paths[:, 2:], fall=seconds * 0.2)
    paths = np.concatenate(paths, axis=1)
    if gate:
        paths = faded(paths[: samples(late + gate)], fall=0.02)
    return paths / np.sqrt((paths**2).sum(axis=0).mean() * 2)


def recorded_hall(answer, late=0.0, low_cut=None):
    """A hall whose answer to a click was recorded, as hall() has it, `late` seconds later than the recording. What was
    recorded with one microphone, such as a spring, answers from the middle."""
    paths = cut(np.pad(answer, ((samples(late), 0), (0, 0))), low_cut)
    return np.concatenate([paths, paths], axis=1) / np.sqrt((paths**2).sum(axis=0).mean()) / 2


def in_hall(sound, answer, wet):
    """The sound in a hall, `wet` decibels as loud as the sound itself, and as long as the hall still rings."""
    length = len(sound) + len(answer) - 1
    left = signal.fftconvolve(sound[:, :1], answer[:, 0:2], axes=0)
    right = signal.fftconvolve(sound[:, 1:], answer[:, 2:4], axes=0)
    result = np.zeros((length, 2))
    result[:, 0] = left[:, 0] + right[:, 0]
    result[:, 1] = left[:, 1] + right[:, 1]
    result *= gain(wet)
    result[: len(sound)] += sound
    return result


# Synthesis ------------------------------------------------------------------------------------------------------------


def thump(seconds, start, end, bend):
    """A drum's body: a sine whose pitch falls from `start` to `end` hertz, and which dies away by 60 dB in `seconds`."""
    time = np.arange(samples(seconds)) / RATE
    pitch = end + (start - end) * np.exp(-time / bend)
    body = np.sin(2 * np.pi * np.cumsum(pitch) / RATE) * np.exp(-6.91 * time / seconds)
    return np.repeat(body[:, None], 2, axis=1)


def noise(seconds, colour, random):
    """Noise whose level falls by `colour` decibels an octave (0 white, 3 pink, 6 brown), different on each side."""
    length = samples(seconds)
    pitch = np.fft.rfftfreq(length, 1 / RATE)
    tilt = np.maximum(pitch, 20.0) ** (-colour / 6.02)
    sound = np.fft.irfft(np.fft.rfft(random.standard_normal((length, 2)), axis=0) * tilt[:, None], length, axis=0)
    return sound / np.sqrt((sound**2).mean())


def saws(seconds, notes, voices, spread, random):
    """Detuned sawtooths on MIDI notes, `voices` a note, `spread` cents apart at most, without the folded harmonics."""
    length, result = samples(seconds), np.zeros((samples(seconds), 2))
    for note in notes:
        for voice in range(voices):
            place = 0.0 if voices == 1 else 2.0 * voice / (voices - 1) - 1.0
            step = 440.0 * 2.0 ** ((note - 69 + place * spread / 100.0) / 12.0) / RATE
            phase = (random.uniform() + step * np.arange(length)) % 1.0
            wave = 2.0 * phase - 1.0
            after, before = phase < step, phase > 1.0 - step
            wave[after] -= 2 * (phase[after] / step) - (phase[after] / step) ** 2 - 1
            wave[before] -= ((phase[before] - 1) / step) ** 2 + 2 * ((phase[before] - 1) / step) + 1
            result += placed(np.repeat(wave[:, None], 2, axis=1), 0.75 * place * (-1) ** voice)
    return result / np.sqrt(len(notes) * voices)


def tones(seconds, notes, partials, random, beat=0.0):
    """Sines on MIDI notes: `partials` holds [times the note's pitch, decibels]; `beat` detunes a second copy, in Hz."""
    time = np.arange(samples(seconds)) / RATE
    result = np.zeros((len(time), 2))
    for note in notes:
        for times, level in partials:
            pitch = 440.0 * 2.0 ** ((note - 69) / 12.0) * times
            if pitch < RATE * 0.45:
                for side in (0, 1):
                    turn = random.uniform(0, 2 * np.pi)
                    other = pitch + (beat if side else -beat)
                    wave = np.sin(2 * np.pi * pitch * time + turn) + (np.sin(2 * np.pi * other * time + turn) if beat else 0)
                    result[:, side] += wave * gain(level)
    return result


# Levels ---------------------------------------------------------------------------------------------------------------


def _weighted(sound):
    """ITU-R BS.1770's weighting, which makes levels compare as ears do."""
    k = np.tan(np.pi * 1681.974450955533 / RATE)
    high, quality = 10.0 ** (3.999843853973347 / 20.0), 0.7071752369554196
    middle, scale = high**0.4996667741545416, 1.0 + k / quality + k * k
    shelf = [(high + middle * k / quality + k * k) / scale, 2.0 * (k * k - high) / scale,
             (high - middle * k / quality + k * k) / scale, 1.0, 2.0 * (k * k - 1.0) / scale,
             (1.0 - k / quality + k * k) / scale]
    k, quality = np.tan(np.pi * 38.13547087602444 / RATE), 0.5003270373238773
    scale = 1.0 + k / quality + k * k
    rumble = [1.0, -2.0, 1.0, 1.0, 2.0 * (k * k - 1.0) / scale, (1.0 - k / quality + k * k) / scale]
    return signal.sosfilt(np.array([shelf, rumble]), sound, axis=0)


def _blocks(sound, seconds):
    """The weighted power of every stretch of the sound, 75% over the last one."""
    size = samples(seconds)
    power = (_weighted(np.pad(sound, ((0, max(0, size - len(sound))), (0, 0)))) ** 2).sum(axis=1)
    total = np.concatenate([[0.0], np.cumsum(power)])
    starts = np.arange(0, len(power) - size + 1, max(1, size // 4))
    return (total[starts + size] - total[starts]) / size


def loudest(sound, seconds=0.4):
    """The loudness of the loudest 400 ms, in LUFS: how loud a one-shot is."""
    return float(-0.691 + 10 * np.log10(max(_blocks(sound, seconds).max(), 1e-12)))


def loudness(sound):
    """The loudness of the whole sound, in LUFS, silences left out (BS.1770's gates): how loud a loop is."""
    power = _blocks(sound, 0.4)
    level = -0.691 + 10 * np.log10(np.maximum(power, 1e-12))
    heard = power[level > -70.0]
    if len(heard) == 0:
        return -120.0
    gate = -0.691 + 10 * np.log10(heard.mean()) - 10.0
    return float(-0.691 + 10 * np.log10(power[(level > -70.0) & (level > gate)].mean()))


def peaks(sound):
    """The highest level around each sample, the wave between the samples included."""
    finer = np.abs(signal.resample_poly(sound, 4, 1, axis=0)).max(axis=1)
    return np.maximum(finer[: len(sound) * 4].reshape(-1, 4).max(axis=1), np.abs(sound).max(axis=1))


def leveled(sound, loud, seconds=0.1):
    """The sound with its loudest moment at `loud` LUFS."""
    now = loudest(sound, seconds)
    return sound * gain(loud - now) if now > -100.0 else sound


def limited(sound, ceiling=-1.0, release=0.12):
    """The sound with its peaks held under `ceiling` decibels, by turning it down just before each and letting go slowly."""
    need = np.minimum(0.0, ceiling - 0.05 - decibels(peaks(sound)))
    if need.min() >= 0:
        return sound
    place = np.arange(len(need))
    for slope in (6.0 / (release * RATE), -6.0 / (0.0015 * RATE)):  # Letting go after a peak, then turning down before it
        if slope > 0:
            need = np.minimum.accumulate(need - slope * place) + slope * place
        else:
            need = np.minimum.accumulate((need + -slope * place)[::-1])[::-1] + slope * place
    return sound * gain(need)[:, None]


def squashed(sound, amount):
    """The sound with its loud parts turned down and the whole turned up, by about `amount` decibels at most."""
    if amount <= 0:
        return sound
    level = 10 * np.log10(np.maximum(_followed((sound**2).mean(axis=1), 0.012), 1e-12))
    over = np.maximum(0.0, level - (level.max() - 2.0 * amount))
    return sound * gain(-_followed(over * 0.5, 0.02))[:, None]


def _followed(value, seconds):
    keep = np.exp(-1.0 / (seconds * RATE))
    return signal.lfilter([1.0 - keep], [1.0, -keep], value)


# Breaks ---------------------------------------------------------------------------------------------------------------


def hits_on(sound, step):
    """Where a loop that someone played has its hits: for every `step` of so many seconds, the sample at which the hit on
    it begins, as early or late as it was played. A step without one is as early or late as the hits around it say."""
    hop, rise = samples(0.001), 0.0
    for low, high, near in ((40, 130, samples(0.016)), (180, 1200, samples(0.008)), (3000, 14000, samples(0.008))):
        band = signal.sosfilt(signal.butter(2, (low, high), "band", fs=RATE, output="sos"), sound.mean(axis=1))  # Not heard before a hit
        sums = np.cumsum(np.pad(band**2, (near + 1, near)))
        loud = np.cbrt(np.maximum(sums[near:] - sums[:-near], 0.0))
        rise = rise + np.maximum(loud[near:] - loud[:-near], 0.0)[::hop] / max(loud.max(), 1e-9)  # Just after each moment, against just before it
    count, found, last = int(round(len(sound) / RATE / step)), {}, 0.0
    for number in range(count):
        at, far = number * step * RATE / hop, 0.42 * step * RATE / hop
        places = np.arange(max(0, int(at - far)), min(len(rise), int(at + far) + 1))
        if len(places):  # The strongest beginning near the step, sooner one that is as late as the last hit
            score = rise[places] * np.exp(-0.5 * ((places - at - last) / (0.55 * far)) ** 2)
            best = int(np.argmax(score))
            if score[best] > 0.15:
                last = places[best] - at
                found[number] = last * hop
    late = np.interp(np.arange(count), list(found), list(found.values())) if found else np.zeros(count)
    return np.maximum(0, np.arange(count) * step * RATE + late - samples(0.002)).astype(int)


def slice_of(sound, start, end, length, up=0.0, backwards=False):
    """A piece of a break from one sample to another, made `length` samples long: what is too long is cut off, and what is
    too short dies away in its own mirror image, so that no hole is heard before the next one."""
    piece = repitch(sound[start:end], up)[:length]
    if len(piece) < length:
        more = min(length - len(piece), len(piece) - 1)
        piece = faded(np.pad(piece, ((0, more), (0, 0)), "reflect"), 0.0, more / RATE)
        piece = np.pad(piece, ((0, length - len(piece)), (0, 0)))
    return faded(piece[::-1] if backwards else piece, 0.0005, 0.003)


# Seams ----------------------------------------------------------------------------------------------------------------


def wrapped(sound, length):
    """A loop of `length` samples: what rings on after its end is heard at its start, as it is when the loop repeats."""
    result = np.zeros((length, 2))
    for start in range(0, len(sound), length):
        part = sound[start : start + length]
        result[: len(part)] += part
    return result


def around(loop, process):
    """A loop put through `process` as it is heard when it repeats, so that its end still runs into its start."""
    before = int(np.ceil(samples(8.0) / len(loop)))  # Longer than any hall rings
    result = process(np.concatenate([np.tile(loop, (before + 1, 1)), loop[: samples(0.5)]]))
    return result[before * len(loop) : (before + 1) * len(loop)]


def seamless(sound, length, cross):
    """A loop of `length` samples cut from a longer recording: its start is faded into what comes after its end."""
    result = sound[:length].copy()
    angle = (np.arange(cross) + 0.5) / cross * np.pi / 2
    result[:cross] = sound[:cross] * np.sin(angle)[:, None] + sound[length : length + cross] * np.cos(angle)[:, None]
    return result


def apart(loop, seconds, width):
    """A loop of a recording made with one microphone, made wide: its right side plays `seconds` later than its left, too
    late for an echo, and at a `width` below 1 each side is also heard a little on the other."""
    left = loop.mean(axis=1)
    return placed(np.stack([left, np.roll(left, samples(seconds))], axis=1), width=width)


def dithered(sound, random):
    """The sound as 16-bit numbers, with a little noise so that quiet tails fade out smoothly."""
    dust = random.uniform(-0.5, 0.5, sound.shape) + random.uniform(-0.5, 0.5, sound.shape)
    return np.clip(np.round(sound * 32767.0 + dust), -32768, 32767).astype(np.int16)
