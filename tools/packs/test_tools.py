# SPDX-License-Identifier: CC0-1.0
"""Tests of the tools that make packs, which need no download: python tools/packs/test_tools.py"""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile
from scipy import ndimage

import audio
import check
import recipes
import render
import synth
from audio import RATE

TIME = np.arange(3 * RATE) / RATE


def both(wave):
    return np.repeat(np.asarray(wave, dtype=float)[:, None], 2, axis=1)


def sine(hertz, seconds=3.0):
    return both(np.sin(2 * np.pi * hertz * np.arange(int(seconds * RATE)) / RATE))


def strongest(sound):
    """The frequency of a sound's strongest tone."""
    power = np.abs(np.fft.rfft(sound.mean(axis=1) * np.hanning(len(sound)), 1 << 20))
    return np.argmax(power) * RATE / (1 << 20)


class Sounds(unittest.TestCase):
    """audio.py"""

    def test_loudness_is_what_the_standard_says(self):
        self.assertAlmostEqual(audio.loudness(sine(997) * audio.gain(-23)), -23.0, delta=0.1)  # EBU Tech 3341, case 1
        self.assertAlmostEqual(audio.loudest(sine(997) * audio.gain(-23)), -23.0, delta=0.1)

    def test_a_repitched_tone_is_in_tune(self):
        for semitones in (-12, -4.5, 3, 7):
            self.assertAlmostEqual(strongest(audio.repitch(sine(440), semitones)), 440 * 2 ** (semitones / 12), delta=0.3)

    def test_cents_off_finds_how_far_a_note_is_from_its_pitch(self):
        note = sum(audio.gain(-6 * number) * sine(220 * number * 2 ** (23 / 1200)) for number in range(1, 5))
        self.assertAlmostEqual(audio.cents_off(note, recipes.midi("A3")), 23, delta=2)

    def test_the_limiter_holds_the_peaks_between_the_samples_too(self):
        loud = audio.noise(1.0, 0, audio.seeded("a loud noise")) * 3
        self.assertLess(audio.decibels(audio.peaks(audio.limited(loud, -1.0)).max()), -0.9)

    def test_filters_do_what_they_say(self):
        level = lambda sound: float(audio.decibels(np.sqrt((sound[RATE:] ** 2).mean()) * np.sqrt(2)))
        self.assertAlmostEqual(level(audio.equalise(sine(1000), [[1000, 6, 1.0]])), 6.0, delta=0.1)
        self.assertAlmostEqual(level(audio.equalise(sine(60), [[400, -5, "low"]])), -5.0, delta=0.3)
        self.assertLess(level(audio.cut(sine(50), 200)), -20)
        self.assertLess(level(audio.sweep(sine(5000), "lowpass", np.full(3 * RATE, 500.0))), -60)

    def test_a_drum_starts_at_its_hit_and_a_swell_at_its_beginning(self):
        hit = both(np.concatenate([np.full(RATE // 50, 0.03), np.exp(-TIME * 20) * np.sin(TIME * 2000)]))
        self.assertAlmostEqual(audio.onset(hit) / RATE, 0.02 - 0.003, delta=0.004)
        swell = both(np.sin(TIME * 2000) * np.clip(TIME / 2, 0, 1))
        self.assertLess(audio.onset(swell) / RATE, 0.05)

    def test_a_seamless_loop_runs_on_where_it_ends(self):
        long = audio.noise(3.0, 6, audio.seeded("a rumble"))
        loop = audio.seamless(long, 2 * RATE, RATE // 2)
        steps = np.abs(np.diff(loop, axis=0)).max()
        self.assertEqual(len(loop), 2 * RATE)
        self.assertLess(np.abs(loop[0] - loop[-1]).max(), 1.5 * steps)

    def test_a_loop_from_one_microphone_is_made_wide(self):
        loop = both(audio.noise(2.0, 3, audio.seeded("rain"))[:, 0])
        likeness = lambda sound: np.corrcoef(sound.T)[0, 1]
        self.assertTrue(np.array_equal(audio.apart(loop, 0.5, 1.0)[RATE // 2 :, 1], loop[: -RATE // 2, 0]))
        self.assertLess(abs(likeness(audio.apart(loop, 0.5, 1.0))), 0.1)
        self.assertAlmostEqual(likeness(audio.apart(loop, 0.5, 0.6)), 0.47, delta=0.1)

    def test_a_hum_made_wide_stays_in_the_middle(self):
        hum = sine(100, 2.0) + 0.3 * sine(130.5, 2.0)
        left, right = np.sqrt((audio.around(audio.apart(hum, 0.7, 0.65), audio.low_in_the_middle) ** 2).mean(axis=0))
        self.assertLess(abs(audio.decibels(left / right)), 0.05)

    def test_what_rings_on_after_a_loop_is_heard_at_its_start(self):
        sound = np.zeros((2500, 2))
        sound[1200] = 1.0
        self.assertEqual(audio.wrapped(sound, 1000)[200, 0], 1.0)

    def test_a_gated_hall_stops_short(self):
        open_hall, gated = audio.hall(2.0), audio.hall(2.0, gate=0.3)
        self.assertEqual(len(gated), audio.samples(0.02 + 0.3))
        self.assertGreater(len(open_hall), 2 * RATE)

    def test_echoes_come_on_time_from_side_to_side_and_die_away(self):
        click = np.zeros((100, 2))
        click[0] = 1.0
        echoes = audio.echoed(click, 0.1, -6, 6)
        power = [(echoes[at : at + 500] ** 2).sum(axis=0) for at in range(audio.samples(0.1), audio.samples(0.45), audio.samples(0.1))]
        self.assertEqual([left > right for left, right in power], [True, False, True, False])
        self.assertTrue(all(sum(one) > 2 * sum(next_one) for one, next_one in zip(power, power[1:])))
        self.assertLess(np.abs(echoes[200 : audio.samples(0.1) - 1]).max(), 1e-9)

    def test_a_chorus_makes_one_microphone_wide_and_keeps_its_length(self):
        loop = both(audio.noise(1.0, 3, audio.seeded("one microphone"))[:, 0])
        wide = audio.chorus(loop, 0.6, 4)
        self.assertEqual(len(wide), len(loop))
        self.assertLess(np.corrcoef(wide.T)[0, 1], 0.95)

    def test_a_ducked_loop_gives_way_to_each_kick(self):
        loop = audio.ducked(np.ones((2 * RATE, 2)), 0.5, 6, 0.3)
        for kick in range(4):
            self.assertAlmostEqual(audio.decibels(loop[kick * RATE // 2, 0]), -6, delta=0.01)
            self.assertAlmostEqual(loop[kick * RATE // 2 + audio.samples(0.35), 0], 1.0)
        self.assertLess(np.abs(np.diff(loop[:, 0])).max(), 0.01)

    def test_a_sound_gives_way_to_kicks_wherever_they_are(self):
        sound = audio.ducked_by(np.ones((2 * RATE, 2)), [0.25, 1.0], 12, 0.3)
        level = lambda seconds: float(audio.decibels(sound[audio.samples(seconds), 0]))
        for at, down in ((0.0, 0), (0.25, -12), (0.4, -6), (0.6, 0), (1.0, -12), (1.9, 0)):
            self.assertAlmostEqual(level(at), down, delta=0.05)
        self.assertTrue(np.array_equal(audio.ducked_by(np.ones((RATE, 2)), [0.0, 0.5, 1.0], 6, 0.3), audio.ducked(np.ones((RATE, 2)), 0.5, 6, 0.3)))

    def test_grains_make_a_drum_longer_at_the_same_pitch_and_keep_its_hit(self):
        drum = sine(330) * np.exp(-TIME * 3)[:, None]
        long = audio.grained(drum, 0.04, 2)
        self.assertAlmostEqual(len(long) / len(drum), 2, delta=0.02)
        self.assertTrue(np.array_equal(long[:200], drum[:200]))
        self.assertAlmostEqual(strongest(long[: 2 * RATE]), 330, delta=14)  # Within the buzz of its 25 grains a second
        self.assertLess(np.abs(audio.grained(drum, 0.04, 1)[: len(drum)] - drum).max(), 1e-9)

    def test_a_hand_moves_a_record_back_and_forth(self):
        song = np.concatenate([sine(400, 1.0), sine(1000, 1.0)])  # A second of each
        moved = audio.scratched(song, [[0, 0.5], [0.2, 0.7], [0.4, 0.5], [0.6, 0.4], [0.8, 0.4], [1.0, 1.9]])
        self.assertAlmostEqual(len(moved) / RATE, 1.0, delta=0.001)
        level = lambda start, end: np.sqrt((moved[audio.samples(start) : audio.samples(end)] ** 2).mean())
        self.assertLess(level(0.195, 0.205), 0.2 * level(0.05, 0.15))  # It stands still where the hand turns round
        self.assertLess(level(0.65, 0.75), 0.001)  # And while the hand rests
        steady = audio.scratched(song, [[0, 0.1], [0.4, 0.5]])
        self.assertAlmostEqual(strongest(steady), 400, delta=2)
        self.assertTrue(np.allclose(steady[2000:-2000], song[audio.samples(0.1) :][2000 : len(steady) - 2000], atol=0.02))
        self.assertAlmostEqual(strongest(audio.scratched(song, [[0, 0.9], [0.8, 0.5]])), 200, delta=2)  # Backwards at half the speed

    def test_a_worn_tape_wavers_around_the_pitch(self):
        worn = audio.wavering(sine(1000), 30, 0.8, audio.seeded("a tape"))
        pitch = [strongest(worn[start : start + RATE // 5]) for start in range(0, len(worn) - RATE // 5, RATE // 5)]
        self.assertGreater(max(pitch) / min(pitch), 2 ** (25 / 1200))
        self.assertLess(max(pitch), 1000 * 2 ** (42 / 1200))
        self.assertGreater(min(pitch), 1000 * 2 ** (-42 / 1200))
        self.assertAlmostEqual(len(worn) / RATE, 3.0, delta=0.1)

    def test_a_filter_drawn_for_every_moment_leaves_the_lows_alone(self):
        power = lambda sound: np.sqrt((sound[RATE // 2 : -RATE // 2] ** 2).mean())
        rough = audio.noise(3.0, 0, audio.seeded("a filter"))
        self.assertLess(np.abs(audio.shaped(rough, lambda pitch, time, side: 1.0 + 0.0 * time * pitch) - rough).max(), 1e-9)
        silent = lambda sound: audio.shaped(sound, lambda pitch, time, side: 0.0 * time * pitch)
        self.assertGreater(power(silent(sine(60))), 0.95 * power(sine(60)))
        self.assertLess(power(silent(sine(1000))), 0.001)
        half = audio.shaped(sine(1000), lambda pitch, time, side: (time < 1.5) * (1.0 if side else 0.5))
        self.assertAlmostEqual(np.abs(half[RATE // 2 : RATE, 0]).max(), 0.5, delta=0.01)
        self.assertAlmostEqual(np.abs(half[RATE // 2 : RATE, 1]).max(), 1.0, delta=0.01)
        self.assertLess(np.abs(half[2 * RATE : -RATE // 10]).max(), 0.001)

    def test_a_phaser_takes_notches_out_and_leaves_what_is_between_them(self):
        level = lambda hertz, sharp: audio.decibels(np.abs(audio.phased(sine(hertz), 2000, 0, 0.1, sharp)[RATE // 2 : RATE]).max())
        self.assertLess(level(2000 * np.tan(3 * np.pi / 16), 0.0), -25)  # The second of its notches
        self.assertGreater(level(2000 * np.tan(2 * np.pi / 16), 0.0), -0.5)  # Between the first and the second
        self.assertLess(level(2000 * np.tan(2.5 * np.pi / 16), 0.8), level(2000 * np.tan(2.5 * np.pi / 16), 0.0) - 6)

    def test_a_mouth_moves_from_vowel_to_vowel(self):
        said = audio.spoken(audio.noise(3.0, 0, audio.seeded("a voice")), [[0, "i"], [1, "i"], [2, "a"]])
        level = lambda start, low, high: audio.decibels(np.sqrt((audio.cut(said, low, high, order=4)[audio.samples(start) :][:RATE] ** 2).mean()))
        self.assertGreater(level(0.0, 2100, 2500), level(0.0, 950, 1250) + 6)
        self.assertGreater(level(2.0, 950, 1250), level(2.0, 2900, 3300) + 6)

    def test_a_moving_filter_adds_no_click_to_the_start_of_a_sound(self):
        soft = audio.faded(audio.noise(1.0, 0, audio.seeded("a start")), 0.002)
        for sound in (audio.phased(soft, 1000, 1, 0.2, 0.5), audio.spoken(soft, [[0, "a"], [1, "o"]])):
            self.assertLess(np.abs(sound[0]).max(), 0.01 * np.abs(sound).max())

    def test_an_old_sampler_holds_each_sample_and_knows_few_steps(self):
        level = lambda sound, hertz: audio.decibels(np.abs(np.fft.rfft(sound[RATE // 2 :][:RATE, 0] * np.hanning(RATE)))[hertz] * 4 / RATE)
        self.assertAlmostEqual(level(audio.crushed(sine(1000), 11025, 12), 10025), -20.1, delta=0.5)  # Its mirror image: sin(x) / x, at 10025 / 11025
        self.assertLess(level(sine(1000), 10025), -90)
        self.assertLess(audio.decibels(np.abs(audio.crushed(sine(100), RATE, 4) - sine(100)).max()), audio.decibels(1 / 8))
        self.assertGreater(audio.decibels(np.abs(audio.crushed(sine(100), RATE, 4) - sine(100)).max()), audio.decibels(1 / 32))

    def test_a_loop_that_someone_played_is_cut_at_its_hits(self):
        late, step = (0, 20, -15, 10, 30, 25, -20, 5), 60 / 130 / 4
        loop, hit = np.zeros((audio.samples(16 * step), 2)), sine(180, 0.1) * np.exp(-TIME[: RATE // 10] * 60)[:, None]
        for number, by in enumerate(late):
            loop[audio.samples(2 * number * step + by / 1000 + 0.005) :][: len(hit)] += hit
        found = audio.hits_on(loop + 0.0003 * audio.noise(16 * step, 3, audio.seeded("a room"))[: len(loop)], step) / RATE - np.arange(16) * step
        self.assertTrue(np.allclose(found[::2] * 1000, np.array(late) + 5 - 2, atol=3), found[::2] * 1000)  # 2 ms before each hit
        self.assertAlmostEqual(found[7] * 1000, 23, delta=3)  # Between a hit 10 ms late and one 30 ms late

    def test_a_slice_fills_its_time(self):
        drum = sine(200) * np.exp(-TIME * 8)[:, None]
        for length in (1000, 9000, 30000):
            self.assertEqual(len(audio.slice_of(drum, 0, 8820, length)), length)
        filled = audio.slice_of(drum, 0, 8820, 12000)
        self.assertGreater(np.abs(filled[8820:9500]).max(), 0.15)
        self.assertAlmostEqual(strongest(np.pad(audio.slice_of(drum, 0, 8820, 6000, up=7), ((0, 60000), (0, 0)))), 200 * 2 ** (7 / 12), delta=4)
        backwards = np.abs(audio.slice_of(drum, 0, 8820, 8820, backwards=True)[:, 0])
        self.assertGreater(backwards[-1000:].max(), 3 * backwards[:1000].max())

    def test_the_lows_are_in_the_middle(self):
        one_side = sine(50) * [1.0, 0.0]
        left, right = np.sqrt((audio.low_in_the_middle(one_side)[RATE:] ** 2).mean(axis=0))
        self.assertLess(abs(audio.decibels(left / right)), 4)


class Synths(unittest.TestCase):
    """synth.py"""

    def test_every_wave_is_in_tune(self):
        for shape in ("saw", "pulse", "triangle", "sine"):
            with self.subTest(shape):
                note = synth.play({"waves": [[shape, 0, 0, 0]], "drift": 0}, recipes.midi("A4"), 2.0, 0.7, audio.seeded(shape))
                self.assertAlmostEqual(strongest(note), 440, delta=0.2)

    def test_high_notes_stay_clean(self):
        for shape in ("saw", "pulse"):
            with self.subTest(shape):
                note = synth.play({"waves": [[shape, 0, 0, 0]], "drift": 0}, recipes.midi("C7"), 2.0, 0.7, audio.seeded(shape))[RATE // 2 : 3 * RATE // 2]
                power = np.abs(np.fft.rfft(note[:, 0] * np.blackman(len(note)))) ** 2  # One hertz apart
                pitch, hertz = 440 * 2 ** (27 / 12), np.arange(len(power))
                harmonics = np.abs(hertz / pitch - np.round(hertz / pitch)) * pitch < 5
                self.assertLess(10 * np.log10(power[(hertz > 50) & ~harmonics].sum() / power[harmonics].sum()), -40)

    def test_an_envelope_rises_sinks_and_dies_away(self):
        level = synth.envelope([0.1, 0.2, 0.5, 0.1], 0.6, RATE)
        self.assertEqual(level[0], 0.0)
        self.assertAlmostEqual(level.max(), 1.0, delta=0.01)
        self.assertAlmostEqual(level[audio.samples(0.55)], 0.5, delta=0.01)
        self.assertLess(level[audio.samples(0.75)], 0.001)

    def test_a_note_slides_from_the_one_before(self):
        patch = {"waves": [["sine", 0, 0, 0]], "drift": 0, "slide": 0.5}
        note = lambda before: synth.play(patch, recipes.midi("A4"), 2.0, 0.7, audio.seeded("a slide"), before)
        self.assertAlmostEqual(strongest(note(recipes.midi("A3"))[RATE : 2 * RATE]), 440, delta=0.5)
        self.assertLess(strongest(note(recipes.midi("A3"))[: RATE // 20]), 330)
        self.assertGreater(strongest(note(None)[: RATE // 20]), 420)

    def test_a_line_runs_on_where_a_note_slides(self):
        patch = {"mono": True, "waves": [["sine", 0, 0, 0]], "drift": 0, "slide": 0.05, "adsr": [0.003, 0.2, 0.0, 0.01]}
        line = lambda slides: synth.line(patch, [(0.0, 0.5, 57, 0.7, slides), (0.5, 0.5, 69, 0.7, False)], 2 * RATE, audio.seeded("a line"))
        level = lambda sound, seconds: np.sqrt((sound[audio.samples(seconds) :][:2205] ** 2).mean())
        slid, played = line(True), line(False)
        self.assertGreater(level(played, 0.5), 20 * level(slid, 0.5))  # The envelope that a slide leaves alone has died away
        self.assertAlmostEqual(strongest(played[audio.samples(0.55) : audio.samples(0.9)]), 440, delta=1)
        self.assertLess(np.abs(np.diff(played[:, 0])).max(), 0.1)  # No click where the second note starts
        patch["adsr"] = [0.003, 0.2, 1.0, 0.01]
        glides = line(True)[audio.samples(0.5) :]
        self.assertLess(strongest(glides[: audio.samples(0.01)]), 330)
        self.assertAlmostEqual(strongest(glides[audio.samples(0.1) : audio.samples(0.4)]), 440, delta=1)

    def test_a_strong_note_of_a_line_is_louder_and_brighter(self):
        patch = {"mono": True, "waves": [["saw", 0, 0, 0]], "drift": 0, "filter": [500, 0.8, 0.0], "touch": 4}
        line = synth.line(patch, [(0.0, 0.5, 45, 0.35, False), (0.5, 0.5, 45, 1.0, False)], RATE, audio.seeded("accents"))
        weak, strong = line[2205 : RATE // 2 - 2205, 0], line[RATE // 2 + 2205 : -2205, 0]
        centre = lambda part: np.average(np.fft.rfftfreq(len(part), 1 / RATE), weights=np.abs(np.fft.rfft(part * np.hanning(len(part)))))
        self.assertGreater(np.sqrt((strong**2).mean()), 2 * np.sqrt((weak**2).mean()))
        self.assertGreater(centre(strong), 2 * centre(weak))

    def test_a_ladder_sings_where_it_stands(self):
        noise = audio.seeded("a quiet noise").standard_normal(synth.FINE) * 0.01
        power = lambda sound: np.abs(np.fft.rfft(sound)) ** 2  # One hertz apart
        gains = {sharp: ndimage.uniform_filter1d(power(synth.ladder(noise, np.full(len(noise), 1000.0), sharp)), 60) / ndimage.uniform_filter1d(power(noise), 60) for sharp in (0.0, 0.95)}
        self.assertAlmostEqual(np.argmax(gains[0.95][100:20000]) + 100, 1000, delta=60)
        self.assertGreater(10 * np.log10(gains[0.95][1000] / gains[0.95][100]), 20)
        self.assertLess(10 * np.log10(gains[0.0][4000] / gains[0.0][100]), -40)
        loud = synth.ladder(100 * noise, np.full(len(noise), 1000.0), 1.0)
        self.assertLess(np.abs(loud).max(), 2)  # It never gets out of hand

    def test_a_knob_that_turns_opens_the_filter(self):
        for mono in (False, True):
            with self.subTest(mono=mono):
                patch, turn = {"waves": [["saw", 0, 0, 0]], "drift": 0, "filter": [300, 0.7, 0.0], "adsr": [0.003, 0.1, 1.0, 0.01]}, lambda time: 4.0 * (time > 0.5)
                if mono:
                    note = synth.line(patch, [(0.0, 1.0, 45, 0.7, False)], RATE, audio.seeded("a knob"), turn)
                else:
                    note = synth.play(patch, 45, 1.0, 0.7, audio.seeded("a knob"), None, turn)
                highs = np.sqrt((audio.cut(note, 1500, order=6) ** 2).mean(axis=1))
                self.assertGreater(highs[audio.samples(0.6) : audio.samples(0.9)].mean(), 5 * highs[audio.samples(0.1) : audio.samples(0.4)].mean())

    def test_voices_are_spread_evenly_from_side_to_side(self):
        for voices in range(2, 6):
            with self.subTest(voices):
                note = synth.play({"waves": [["saw", 0, 0, 0]], "voices": voices, "wide": 1.0}, recipes.midi("A3"), 3.0, 0.7, audio.seeded("a wide note"))
                left, right = np.sqrt((note**2).mean(axis=0))
                self.assertLess(abs(audio.decibels(left / right)), 1.0)
                self.assertLess(abs(np.corrcoef(note.T)[0, 1]), 0.7)

    def test_notes_that_start_in_step_are_all_as_strong(self):
        random, patch = audio.seeded("a line"), {"waves": [["saw", 0, -9, 0], ["saw", 0, 9, 0], ["pulse", 0, 0, 0], ["sine", 0, 0, 0]], "in_step": True}
        loud = [audio.decibels(np.sqrt((synth.play(patch, recipes.midi("A1"), 0.15, 0.7, random) ** 2).mean())) for _ in range(12)]
        self.assertLess(max(loud) - min(loud), 1.0)

    def test_a_plucked_string_is_in_tune_and_loses_its_highs_first(self):
        guitar = {"string": {"pickup": 0.2, "pick": 8000, "rings": [4, 8], "scrape": -14}}
        for name in ("E1", "A2", "E4", "E6"):
            with self.subTest(name):
                note = synth.play(guitar, recipes.midi(name), 3.0, 0.7, audio.seeded(name))
                self.assertAlmostEqual(audio.cents_off(note, recipes.midi(name)), 0, delta=4)
                early, late = note[2205:][: RATE // 2], note[2 * RATE :][: RATE // 2]
                self.assertLess((late**2).mean(), 0.5 * (early**2).mean())
                centre = lambda part: np.average(np.fft.rfftfreq(len(part), 1 / RATE), weights=np.abs(np.fft.rfft(part[:, 0] * np.hanning(len(part)))) ** 2)
                self.assertLess(centre(late), centre(early))

    def test_a_string_leaves_out_what_stands_still_where_it_is_plucked(self):
        def second(place):  # How strong its second partial is against its first
            power = np.abs(np.fft.rfft(synth.play({"string": {"pluck": place}}, 57, 1.0, 0.7, audio.seeded("a string"))[:RATE, 0]))
            return power[435:446].max() / power[215:226].max()
        self.assertLess(second(0.5), 0.35 * second(0.2))

    def test_a_string_is_bent_and_let_go(self):
        guitar = {"string": {"rings": [6, 4]}, "bend": [2, 0.3], "adsr": [0.001, 0.1, 1.0, 0.05]}
        note = synth.play(guitar, 69, 1.5, 0.7, audio.seeded("a bend"))
        self.assertGreater(strongest(note[: RATE // 20]), 470)
        self.assertAlmostEqual(strongest(note[RATE // 2 : RATE]), 440, delta=1)
        self.assertEqual(len(note), audio.samples(1.55))
        self.assertLess(np.abs(note[audio.samples(1.54) :]).max(), 0.01 * np.abs(note).max())

    def test_metal_begins_without_a_click(self):
        hit = synth.metal(0.2, [317, 465, 529], audio.seeded("a hat"))
        self.assertLess(np.abs(hit[0]).max(), 0.02)
        self.assertGreater(np.abs(hit).max(), 0.5)


class Names(unittest.TestCase):
    """check.py"""

    def test_a_name_says_what_phazite_takes_a_sound_for(self):
        for name, kinds in (("Kick Retrowave Deep", {"Kick"}), ("Kick Synthwave Deep", {"Kick", "Synth"}), ("Tom Retrowave Gated Low", {"Tom"}),
                            ("Retrowave Midnight Arp 100 BPM Am", {"Synth"}), ("Retrowave Midnight Percussion 100 BPM", {"Percussion"}), ("Rain Window", set())):
            with self.subTest(name):
                self.assertEqual(check.kinds(name), kinds)


class Recipes(unittest.TestCase):
    """recipes.py"""

    def test_notes_are_named_as_phazite_names_them(self):
        self.assertEqual([recipes.midi(name) for name in ("C4", "A4", "Bb3", "F#-1")], [60, 69, 58, 6])

    def test_keys_are_told_by_their_sharps_and_flats(self):
        self.assertEqual([recipes.signature(key) for key in ("C", "Am", "Dm", "C#m", "F#", "Bbm")],
                         [(0, False), (0, True), (-1, True), (4, True), (6, False), (-5, True)])
        for wrong in ("H", "Dmin", "G#", ""):
            self.assertRaises(recipes.Mistake, recipes.signature, wrong)

    def test_a_score_is_read_bar_by_bar(self):
        self.assertEqual(recipes.score("C4:8! E4+G4:4? -:4 |", 1, "here"), [(0, 8, [60], 1.0, False), (8, 4, [64, 67], 0.35, False)])
        self.assertEqual(recipes.score("C4:4!~ G4:12 |", 1, "here"), [(0, 4, [60], 1.0, True), (4, 12, [67], 0.7, False)])
        for wrong in ("C4:8 |", "C4:12 E4:8", "H4:16", "C4:4~ -:4 E4:8", "C4:16~", "C4:0 E4:16", "C4:1/0 E4:16", "C4:8 E4:7.5 |"):
            self.assertRaises(recipes.Mistake, recipes.score, wrong, 1, "here")

    def test_a_note_can_last_a_part_of_a_step(self):
        self.assertEqual(recipes.score("D4:0.5? E4:15.5 | " + "C4:2/3 " * 6 + "-:12 |", 2, "here")[:4],
                         [(0, 0.5, [62], 0.35, False), (0.5, 15.5, [64], 0.7, False), (16, 2 / 3, [60], 0.7, False), (16 + 2 / 3, 2 / 3, [60], 0.7, False)])

    def test_a_drum_line_repeats_and_rolls(self):
        self.assertEqual(recipes.strokes("X... r...", 1, "here"), [(0, 1.0), (4, 0.55), (4.5, 0.45), (8, 1.0), (12, 0.55), (12.5, 0.45)])
        for wrong in ("X.X", "T.TX", "x..T", "X..s"):
            self.assertRaises(recipes.Mistake, recipes.strokes, wrong, 1, "here")

    def test_a_roll_can_have_three_or_four_hits(self):
        steps = lambda text: [round(at, 3) for at, _ in recipes.strokes(text, 1, "here") if at < 4]
        self.assertEqual([steps(text) for text in ("t...", "..f.", "T.T.")], [[0, 0.333, 0.667], [2, 2.25, 2.5, 2.75], [0, 0.667, 1.333, 2, 2.667, 3.333]])
        self.assertEqual([round(recipes.late({"swing": 0.3}, at), 3) for at in (2 / 3, 4 / 3)], [0.2, 0.2])

    def test_a_break_is_played_in_pieces(self):
        self.assertEqual(recipes.chops("4:4 0:2? 6:1.5+3 -:0.5 12:4-2< -:4 |", 1, "here"),
                         [(0, 4, 4, 1.0, 0, False), (4, 2, 0, 0.5, 0, False), (6, 1.5, 6, 1.0, 3, False), (8, 4, 12, 1.0, -2, True)])
        self.assertEqual([at for at, *_ in recipes.chops("0:4 4:4", 2, "here")], [0, 4, 8, 12, 16, 20, 24, 28])
        for wrong in ("0:4 4:4 | 0:8", "0:3", "0:16 |  0:8", "x:16", "0:0 0:16", "-:4? 0:12", "0:16!", "-:16"):
            self.assertRaises(recipes.Mistake, recipes.chops, wrong, 1, "here")

    def test_a_roll_ends_halfway_to_the_next_step(self):
        self.assertEqual([recipes.late({"feel": [0, 0.1, -0.2, -0.4]}, at) for at in (0, 1, 7, 7.5)], [0, 0.1, -0.4, -0.2])
        self.assertEqual([recipes.late({"swing": 0.4}, at) for at in (1, 1.5, 2, 2.5)], [0.4, 0.2, 0, 0.2])


class Packs(unittest.TestCase):
    """render.py, with a small pack of its own: a click and a tone, a quarter tone flat, stand in for recordings."""

    RECIPES = {
        "about": "A pack for the tests.",
        "pack": {"name": "Test", "word": "Test", "version": 1, "date": "2026-12-28",
                 "folders": {"Drums": -16, "Textures": -24, "Loops/Drums": -18, "Loops/Bass": -20, "Loops/Melody": -20}},
        "collections": {"here": {"title": "Made here", "author": "The tests", "url": "https://example.com/a/", "download": "https://example.com/b/", "licenceEvidence": "CC0"}},
        "halls": {"room": {"seconds": 0.5}, "gate": {"seconds": 1.5, "gate": 0.2}},
        "kits": {"click": {"hard": ["here:click.wav"]}, "own": {"hard": ["Drums/Thump"]}},
        "breaks": {"late": {"take": "here:late.wav", "bpm": 90, "pitch": 5}},
        "instruments": {"tone": {"take": "here:tone {note}.wav", "notes": "A3", "loud": 1}, "string": {"take": "here:tone {note}.wav", "notes": "A3", "loud": 1, "short": True},
                        "bow": {"take": "here:slow {note}.wav", "notes": "A3", "loud": 1}, "ready bow": {"take": "here:slow {note}.wav", "notes": "A3", "loud": 1, "early": 0.05},
                        "whole bow": {"take": "here:slow {note}.wav", "notes": "A3", "loud": 1, "lead": 0.05}},
        "synths": {"acid": {"mono": True, "waves": [["saw", 0, 0, 0]], "slide": 0.05, "filter": [1500, 0.1, 0.5]}, "beep": {"waves": [["pulse", 0, 0, 0], ["saw", 0, 5, -6]], "voices": 2, "adsr": [0.002, 0.1, 0.5, 0.05], "filter": [1500, 1.0, 0.5], "sweep": [1.0, 0.002, 0.1, 0.3, 0.05]},
                   "guitar": {"string": {"pickup": 0.2}, "adsr": [0.001, 0.1, 1.0, 0.05]}},
        "sounds": [
            {"file": "Drums/Thump", "about": "a made drum", "layers": [{"thump": [120, 50], "seconds": 0.5}, {"noise": 3, "seconds": 0.2, "level": -9, "hall": "room"}]},
            {"file": "Drums/Thump Backwards", "about": "the made drum, backwards", "fade": 0.002, "layers": [{"take": "Drums/Thump", "length": 0.3, "reverse": True}]},
            {"file": "Textures/Hum D", "about": "a made drone", "loop": 2, "cross": 0.5, "layers": [{"saws": "D2 A2", "seconds": 3}]},
            {"file": "Textures/Hiss", "about": "a made hiss", "loop": 2, "cross": 0.5, "apart": [1, 0.6], "layers": [{"noise": 3, "seconds": 3}]},
            {"file": "Drums/One Side", "about": "one of two microphones that cancel each other", "layers": [{"take": "here:opposite.wav", "side": "right", "length": 0.5}]},
            {"file": "Drums/Two Taps", "about": "the same tap twice, in a gated hall", "layers": [{"metal": [317, 465], "seconds": 0.05, "times": [[0, 0], [0.5, -6]], "hall": "gate"}]},
        ],
        "beats": [{"name": "Even", "bpm": 120, "bars": 2, "about": "a click", "lines": [{"kit": "click", "hits": "X..."}], "fill": [{"kit": "click", "hits": "X.X.X.X.X.X.X.X."}]},
                  {"name": "Own", "bpm": 120, "bars": 1, "about": "the pack's own drum", "lines": [{"kit": "own", "hits": "X..."}], "fill": [{"kit": "own", "hits": "X.X.X.X.X.X.X.X."}]},
                  {"word": "Other", "name": "Triple", "bpm": 120, "bars": 1, "steps": 3, "about": "three to a beat", "lines": [{"kit": "click", "hits": "X.."}], "fill": [{"kit": "click", "hits": "X.XX.X..X..."}]},
                  {"name": "Pumping", "bpm": 120, "bars": 1, "about": "a click and what gives way to it", "lines": [{"kit": "click", "hits": "X... X... X... X...", "low": True}, {"kit": "own", "hits": "..X. ..X. ..X. X.X.", "duck": [40, 2]}],
                   "fill": [{"kit": "click", "hits": "X... .... .... ...."}, {"kit": "own", "hits": "X... X... X... X...", "duck": [40, 2]}]},
                  {"name": "Chopped", "bpm": 120, "bars": 1, "about": "a break in a new order", "lines": [{"break": "late", "chops": "4:4 0:2 0:2 12:4 -:4 |", "light": 420}, {"kit": "own", "hits": ".... .... .... ...X"}],
                   "fill": [{"break": "late", "chops": "0:1 0:1 0:1 0:1 4:4< 8:8+3 |"}]},
                  {"name": "Early", "bpm": 120, "bars": 1, "feel": [0, 0, -0.2, -0.4], "about": "a feel of its own", "lines": [{"kit": "click", "hits": "X..X"}], "fill": [{"kit": "click", "hits": "X.X. X... X... X..."}]}],
        "sets": [{"name": "Even", "bpm": 120, "key": "D", "bars": 1, "about": "a tone", "parts": {
            "Bass": {"voices": [{"notes": "D4:16 |", "with": [{"play": "tone"}]}]},
            "Arp": {"duck": [4, 6, 2], "voices": [{"notes": "D5:4 A5:4 D5:4 A5:4 |", "with": [{"play": "beep", "hold": 0.8, "chorus": [0.5, 3], "echo": [2, -12, 6]}]}]},
            "Lead": {"voices": [{"notes": "A4:16 |", "with": [{"play": "beep"}]}]}}},
                 {"word": "Other", "name": "Late", "bpm": 120, "key": "D", "bars": 1, "swing": 0.4, "about": "a swung tone", "parts": {
            "Bass": {"voices": [{"notes": "D4:1 -:4 D4:3 -:8 |", "with": [{"play": "beep"}]}]}}},
                 {"word": "Other", "name": "Sliding", "bpm": 120, "key": "D", "bars": 1, "about": "a line that slides", "parts": {
            "Bass": {"voices": [{"notes": "D3:4 D4:4~ A3:4!~ A3:4 |", "with": [{"play": "acid", "hold": 0.5, "turn": [[0, -1], [4, 1]]}]}]}}},
                 {"word": "Other", "name": "Strummed", "bpm": 120, "key": "D", "bars": 1, "about": "a strummed chord", "parts": {
            "Bass": {"voices": [{"notes": "D3+A3+D4:8! D4+A3+D3:8 |", "with": [{"play": "guitar", "strum": 0.02}]}]}}},
                 {"word": "Other", "name": "Bowed", "bpm": 120, "key": "A", "bars": 1, "about": "a slow bow", "parts": {
            "Bass": {"voices": [{"notes": "A3:2 -:6 A3:4 -:4 |", "with": [{"play": "whole bow"}]}]}}}],
    }

    @classmethod
    def setUpClass(cls):
        cls.place = tempfile.TemporaryDirectory()
        folder = Path(cls.place.name)
        (folder / "here").mkdir()
        (folder / "recipes.json").write_text(json.dumps(cls.RECIPES), encoding="utf-8")
        click = np.concatenate([np.full(400, 0.01), np.exp(-TIME[:4000] * 300)]) * np.where(np.arange(4400) % 2, 1, -1)
        soundfile.write(folder / "here" / "click.wav", both(click), RATE)
        soundfile.write(folder / "here" / "tone A3.wav", 0.4 * sine(220 * 2 ** (-30 / 1200)), RATE)
        soundfile.write(folder / "here" / "slow A3.wav", 0.4 * sine(220) * np.minimum(TIME / 0.2, 1)[:, None], RATE)
        soundfile.write(folder / "here" / "opposite.wav", 0.4 * sine(330) * [1, -1], RATE)
        loop = np.zeros((audio.samples(16 * 60 / 90 / 4), 2))  # A bar at 90 BPM, of four tones that are each 25 ms late
        for beat, hertz in enumerate((200, 300, 400, 500)):
            loop[audio.samples(beat * 60 / 90 + 0.025) :][: RATE // 4] = 0.4 * sine(hertz, 0.25) * np.exp(-TIME[: RATE // 4] * 14)[:, None]
        soundfile.write(folder / "here" / "late.wav", loop, RATE)
        cls.renderer = render.Renderer(folder, folder)
        cls.made = {sound["file"]: cls.renderer.render(sound)[0] for sound in cls.renderer.pack.sounds}

    @classmethod
    def tearDownClass(cls):
        cls.place.cleanup()

    def test_every_sound_is_as_loud_as_its_folder_and_under_the_ceiling(self):
        for file, sound in self.made.items():
            with self.subTest(file):
                self.assertLess(audio.decibels(audio.peaks(sound).max()), render.CEILING + 0.1)
        self.assertAlmostEqual(audio.loudest(self.made["Drums/Thump"]), -16, delta=0.3)
        for file in ("Textures/Hum D", "Textures/Hiss"):
            self.assertAlmostEqual(audio.loudness(self.made[file]), -24, delta=0.3)

    def test_the_same_recipe_makes_the_same_sound(self):
        for sound in reversed(self.renderer.pack.sounds):
            with self.subTest(sound["file"]):
                self.assertTrue(np.array_equal(self.renderer.render(sound)[0], self.made[sound["file"]]))

    def test_loops_last_whole_bars_and_a_fill_as_long_as_its_lines(self):
        self.assertEqual(len(self.made["Loops/Drums/Test Even Percussion 120 BPM"]), 4 * RATE)
        self.assertEqual(len(self.made["Loops/Drums/Test Even Percussion Fill 120 BPM"]), 2 * RATE)
        self.assertEqual(len(self.made["Loops/Bass/Test Even Bass 120 BPM D"]), 2 * RATE)

    def test_hits_fall_on_their_steps(self):
        loop = np.abs(self.made["Loops/Drums/Test Even Percussion 120 BPM"]).max(axis=1)
        for beat in range(8):
            part = loop[beat * RATE // 2 : (beat + 1) * RATE // 2]
            self.assertLess(np.argmax(part) / RATE, 0.005)

    def test_a_beat_with_a_word_and_steps_of_its_own(self):
        fill = np.abs(self.made["Loops/Drums/Other Triple Percussion Fill 120 BPM"]).max(axis=1)
        self.assertEqual(len(fill), 2 * RATE)
        for step, hit in enumerate("X.XX.X..X..."):
            part = fill[round(step * RATE / 6) : round((step + 1) * RATE / 6)]
            (self.assertGreater if hit == "X" else self.assertLess)(part[: RATE // 100].max(), 0.1)

    def test_a_feel_moves_each_step_of_a_beat(self):
        beat = next(sound for sound in self.renderer.pack.sounds if sound["file"].endswith("Early Percussion 120 BPM"))
        times = [at / 0.125 for at, *_ in self.renderer.pack.events(beat)]
        self.assertTrue(np.allclose(times[:4], [0, 2.6, 4, 6.6]), times)

    def test_a_swung_note_is_late_and_ends_on_time(self):
        part = next(sound for sound in self.renderer.pack.sounds if sound["file"] == "Loops/Bass/Other Late Bass 120 BPM D")
        times = [(at / 0.125, (at + seconds) / 0.125) for at, seconds, *_ in self.renderer.pack.events(part)]
        self.assertTrue(np.allclose(times, [(0, 1.4), (5.4, 8)]))
        file = Path(self.place.name) / "late.mid"
        render.write_midi(file, self.renderer.pack, part)
        self.assertIn(b"\0\x90\x3e\x5a" + render.variable(168) + b"\x80\x3e\0" + render.variable(480) + b"\x90\x3e\x5a" + render.variable(312) + b"\x80\x3e\0", file.read_bytes())

    def test_a_strummed_chord_is_played_string_by_string_and_written_as_one(self):
        part = next(sound for sound in self.renderer.pack.sounds if sound["file"] == "Loops/Bass/Other Strummed Bass 120 BPM D")
        played = [(round(at, 3), round(at + seconds, 3), note) for at, seconds, note, *_ in self.renderer.pack.events(part)]
        self.assertEqual(played, [(0, 1, 50), (0.02, 1, 57), (0.04, 1, 62), (1, 2, 62), (1.02, 2, 57), (1.04, 2, 50)])
        file = Path(self.place.name) / "strummed.mid"
        render.write_midi(file, self.renderer.pack, part)
        self.assertIn(b"\0\x90\x32\x70\0\x90\x39\x70\0\x90\x3e\x70" + render.variable(960) + b"\x80\x32\0", file.read_bytes())

    def test_a_layer_uses_a_sound_of_the_pack_itself(self):
        drum, backwards = self.made["Drums/Thump"][:, 0], self.made["Drums/Thump Backwards"][:, 0]
        self.assertAlmostEqual(len(backwards) / RATE, 0.3, delta=0.01)
        self.assertGreater(np.corrcoef(drum[200:4000], backwards[-4000:-200][::-1])[0, 1], 0.95)

    def test_a_line_that_slides_is_one_tone_and_its_notes_overlap_in_the_midi_file(self):
        part = next(sound for sound in self.renderer.pack.sounds if sound["file"] == "Loops/Bass/Other Sliding Bass 120 BPM D")
        loop = self.made[part["file"]]
        level = lambda beats: np.sqrt((loop[audio.samples(beats / 2) :][:2205] ** 2).mean())
        self.assertLess(level(0.75), 0.02 * level(0.25))  # Held for half its length
        self.assertGreater(level(1.75), 0.1 * level(1.25))  # Held until it slides
        self.assertAlmostEqual(strongest(loop[audio.samples(1.2) : audio.samples(1.6)]), 220, delta=2)
        file = Path(self.place.name) / "slides.mid"
        render.write_midi(file, self.renderer.pack, part)
        self.assertIn(b"\x90\x39\x70" + render.variable(30) + b"\x80\x3e\0" + render.variable(450) + b"\x80\x39\0\0\x90\x39\x5a", file.read_bytes())

    def test_a_break_is_cut_at_its_hits_and_played_in_its_new_order_on_time(self):
        beat = next(sound for sound in self.renderer.pack.sounds if sound["file"].endswith("Chopped Percussion 120 BPM"))
        self.assertEqual(self.renderer.pack.takes(beat), ["here:late.wav"])
        loop, up = self.made[beat["file"]], 2 ** (5 / 12)
        for step, hertz in ((0, 300), (4, 200), (6, 200), (8, 500)):
            piece = loop[audio.samples(step / 8) :][: audio.samples(0.24)]
            self.assertAlmostEqual(strongest(np.pad(piece, ((0, RATE), (0, 0)))), hertz * up, delta=6)
            self.assertLess(np.argmax(np.abs(piece).max(axis=1) > 0.3 * np.abs(piece).max()) / RATE, 0.008)
        self.assertLess(np.abs(loop[audio.samples(1.52) : audio.samples(1.87)]).max(), 0.02 * np.abs(loop).max())
        self.assertEqual(len(self.made["Loops/Drums/Test Chopped Percussion Fill 120 BPM"]), 2 * RATE)
        light = self.made["Loops/Drums/Test Chopped Percussion Light 120 BPM"]
        share = lambda sound: np.abs(sound[audio.samples(0.5) :][: audio.samples(0.2)]).max() / np.abs(sound[audio.samples(1.0) :][: audio.samples(0.2)]).max()
        self.assertLess(share(light), 0.6 * share(loop))  # The break's lower tone is quieter against its higher one

    def test_a_line_of_a_beat_gives_way_to_the_first_one(self):
        light, fill = (self.made[f"Loops/Drums/Test Pumping Percussion {name} 120 BPM"] for name in ("Light", "Fill"))
        near = lambda loop, beat: np.abs(audio.cut(loop, None, 150, order=4)[audio.samples(beat / 2) :][: audio.samples(0.12)]).max()  # The drum, not the click
        self.assertLess(near(light, 3.0), 0.1 * near(light, 2.5))  # Where the kick would be that a light loop leaves out
        self.assertLess(near(fill, 0), 0.1 * near(fill, 1))

    def test_an_instrument_plays_in_tune(self):
        self.assertAlmostEqual(strongest(self.made["Loops/Bass/Test Even Bass 120 BPM D"]), 440 * 2 ** (-7 / 12), delta=0.6)

    def test_a_short_note_rings_on_unless_its_player_stops_it(self):
        note = lambda **how: len(self.renderer.note("string", 57, ("here:tone A3.wav", 57), 0.5, 0, audio.seeded("a string"), **how)[0]) / RATE
        self.assertGreater(note(), 2.9)
        self.assertAlmostEqual(note(release=0.1), 0.6, delta=0.01)

    def bowed(self, name, **how):
        """A slow note, how many seconds of it come before its beat, and when it is as good as at its loudest."""
        note, before = self.renderer.note(name, 57, ("here:slow A3.wav", 57), 1.0, 0, audio.seeded("a bow"), **how)
        level = np.sqrt(np.convolve((note[:RATE // 2] ** 2).mean(axis=1), np.ones(200) / 200, "same"))
        return note, before, np.argmax(level > 0.7 * level.max()) / RATE

    def test_a_slow_instrument_can_come_in_early(self):
        self.assertAlmostEqual(self.bowed("bow")[2] - self.bowed("ready bow")[2], 0.05, delta=0.004)

    def test_a_slow_start_can_be_kept_before_the_beat(self):
        plain, none, comes = self.bowed("bow")
        self.assertEqual(none, 0)
        self.assertTrue(np.array_equal(self.bowed("whole bow")[0], plain))  # At the start of a sound there is no room for it
        whole, before, later = self.bowed("whole bow", room=1.0)
        self.assertAlmostEqual(before, 0.05, delta=0.001)
        self.assertAlmostEqual(later - before, comes, delta=0.004)  # The note itself still comes on its beat
        self.assertAlmostEqual((len(whole) - len(plain)) / RATE, before, delta=0.001)  # And is held as long
        self.assertAlmostEqual(self.bowed("whole bow", room=0.02)[1], 0.02, delta=0.001)

    def test_a_loops_notes_start_before_their_beats_except_the_first(self):
        loop = np.abs(self.made["Loops/Bass/Other Bowed Bass 120 BPM A"]).max(axis=1)
        loud = lambda start, end: loop[audio.samples(start) : audio.samples(end)].max() / loop.max()
        self.assertLess(loud(0.7, 0.94), 0.001)  # The first note is over, and the second, on the third beat, hasn't begun
        self.assertGreater(loud(0.96, 0.995), 0.1)

    def test_a_one_shot_keeps_a_slow_start_if_its_layer_says_so(self):
        lengths = [len(self.renderer.chord({"play": "whole bow", "notes": "A3", "seconds": 1.0, **how}, audio.seeded("a chord"))) for how in ({}, {"lead": 0.05})]
        self.assertAlmostEqual((lengths[1] - lengths[0]) / RATE, 0.05, delta=0.001)

    def test_a_synth_plays_its_notes(self):
        arp = self.made["Loops/Melody/Test Even Arp 120 BPM D"]
        self.assertEqual(len(arp), 2 * RATE)
        for beat, semitones in enumerate((5, 12, 5, 12)):
            self.assertAlmostEqual(strongest(arp[beat * RATE // 2 :][: audio.samples(0.4)]), 440 * 2 ** (semitones / 12), delta=8)  # A chorus sways

    def test_an_arp_and_a_lead_go_with_the_melodies(self):
        self.assertEqual({name for name in self.made if name.startswith("Loops/Melody/")}, {f"Loops/Melody/Test Even {part} 120 BPM D" for part in ("Arp", "Lead")})

    def test_a_kit_plays_the_packs_own_sounds(self):
        pack = self.renderer.pack
        beat = next(sound for sound in pack.sounds if sound["file"].endswith("Test Own Percussion 120 BPM"))
        self.assertEqual(pack.takes(beat), [])  # It is made of no recording, as its drum isn't
        loop = np.abs(self.made[beat["file"]]).max(axis=1)
        for hit in range(4):
            self.assertLess(np.argmax(loop[hit * RATE // 2 : (hit + 1) * RATE // 2]) / RATE, 0.03)

    def test_one_microphone_of_two_that_cancel_each_other(self):
        sound = self.made["Drums/One Side"]
        self.assertTrue(np.array_equal(sound[:, 0], sound[:, 1]))
        self.assertAlmostEqual(strongest(sound), 330, delta=2)

    def test_a_layer_can_play_more_than_once(self):
        taps = np.abs(self.made["Drums/Two Taps"]).max(axis=1)
        self.assertAlmostEqual(audio.decibels(taps[audio.samples(0.5) :].max() / taps[: audio.samples(0.4)].max()), -6, delta=0.5)
        self.assertLess(len(taps) / RATE, 0.5 + 0.05 + 0.02 + 0.2 + 0.01)  # Its hall is cut off

    def test_midi_files_hold_the_notes(self):
        file = Path(self.place.name) / "part.mid"
        render.write_midi(file, self.renderer.pack, next(sound for sound in self.renderer.pack.sounds if sound["kind"] == "part"))
        data = file.read_bytes()
        self.assertEqual(data[:14], b"MThd\0\0\0\6\0\0\0\1\1\xe0")
        self.assertIn(b"\xff\x51\x03" + (500000).to_bytes(3, "big"), data)  # 120 BPM
        self.assertIn(bytes([0x90, 62]), data)
        self.assertTrue(data.endswith(b"\xff\x2f\0"))

    def refused(self, change, why):
        """Checks that the small pack isn't read once `change` has been made to it, and that the message says why."""
        wrong = json.loads(json.dumps(self.RECIPES))
        change(wrong)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "recipes.json").write_text(json.dumps(wrong), encoding="utf-8")
            with self.assertRaisesRegex(recipes.Mistake, why):
                recipes.Pack(folder)

    def test_a_recipe_with_a_mistake_is_refused(self):
        self.refused(lambda pack: pack["sounds"][0]["layers"][0].update(pich=3), "pich")
        self.refused(lambda pack: pack["sounds"][0]["layers"][0].update(side="left"), "side")
        self.refused(lambda pack: pack["instruments"]["tone"].update(side="Left"), "\"left\" or \"right\"")
        self.refused(lambda pack: pack["pack"].pop("word"), "word")
        self.refused(lambda pack: pack["kits"]["own"].update(hard=["Drums/Thumb"]), "Drums/Thumb")
        self.refused(lambda pack: pack["synths"].update(tone=pack["synths"]["beep"]), "an instrument has this name too")
        self.refused(lambda pack: pack["instruments"]["ready bow"].update(lead=0.05), "a slow start that is kept")
        self.refused(lambda pack: pack["sounds"][0]["layers"].append({"play": "bow", "notes": "A3", "seconds": 1, "lead": 0.05}), "an instrument with a \"lead\"")
        self.refused(lambda pack: pack["synths"]["beep"].update(waves=[["square", 0, 0, 0]]), "waves")
        self.refused(lambda pack: pack["sets"][0]["parts"]["Arp"]["voices"][0]["with"][0].update(players=2), "players")
        self.refused(lambda pack: pack["sets"][0]["parts"]["Arp"]["voices"][0]["with"][0].update(play="boop"), "boop")
        self.refused(lambda pack: pack["sets"][0]["parts"].update(Choir=pack["sets"][0]["parts"]["Bass"]), "Choir")
        self.refused(lambda pack: pack["sets"][0]["parts"]["Lead"]["voices"][0].update(notes="A4:8~ B4:8 |"), "slides")
        self.refused(lambda pack: pack["sets"][2]["parts"]["Bass"]["voices"][0].update(notes="D3+A3:16 |"), "no chords")
        self.refused(lambda pack: pack["synths"]["acid"].update(vibrato=[10, 5, 0]), "vibrato")
        self.refused(lambda pack: pack["synths"]["acid"].update(filter=[1500, 1.2, 0.5]), "0 to 1")
        self.refused(lambda pack: pack["synths"]["beep"].update(filter=[1500, 0, 0.5]), "more than 0")
        self.refused(lambda pack: pack["synths"]["beep"].pop("waves"), "needs its \"waves\", or a \"string\"")
        self.refused(lambda pack: pack["synths"]["guitar"].update(waves=[["saw", 0, 0, 0]]), "needs its \"waves\", or a \"string\"")
        self.refused(lambda pack: pack["synths"]["guitar"].update(voices=2), "\"voices\" is for a synth with \"waves\"")
        self.refused(lambda pack: pack["synths"]["guitar"]["string"].update(length=2), "length")
        self.refused(lambda pack: pack["sets"][0]["parts"]["Bass"]["voices"][0]["with"][0].update(turn=[[0, 1]]), "turn")
        self.refused(lambda pack: pack["sounds"][0]["layers"].append({"take": "Drums/Thump Backwards"}), "made from itself")
        self.refused(lambda pack: pack["sounds"][0]["layers"].append({"take": "Drums/Nothing"}), "Drums/Nothing")
        self.refused(lambda pack: pack["beats"][0].update(steps=5), "steps")
        self.refused(lambda pack: pack["beats"][2].update(swing=0.2), "swing")
        self.refused(lambda pack: pack["beats"][0].update(feel=[0, 0, 0.1]), "feel")
        self.refused(lambda pack: pack["beats"][0].update(feel=[0.1, 0, 0, 0]), "feel")
        self.refused(lambda pack: pack["beats"][2]["lines"][0].update(hits="X...."), "12 steps")
        self.refused(lambda pack: pack["beats"][4]["lines"][0].update({"break": "later"}), "later")
        self.refused(lambda pack: pack["beats"][4]["lines"][0].update(kit="click"), "or a \"break\"")
        self.refused(lambda pack: pack["beats"][4]["lines"][0].update(chops="4:4 0:5 |"), "after 9 of 16")
        self.refused(lambda pack: pack["beats"][4]["lines"][1].update(duck=[6, 2]), "its kick")
        self.refused(lambda pack: pack["breaks"]["late"].update(stretch=2), "stretch")
        self.refused(lambda pack: pack["sounds"][0]["layers"][0].update(vowels=[[0, "y"]]), "vowels")

    def test_a_licence_that_only_a_recordings_page_shows_needs_that_page(self):
        def seen(pack):
            pack["collections"]["here"]["licenceEvidence"] = "{page} says CC0"
        self.refused(seen, "page")
        with tempfile.TemporaryDirectory() as folder:
            pack = json.loads(json.dumps(self.RECIPES))
            seen(pack)
            pack["instruments"], pack["breaks"], pack["sets"], pack["sounds"], pack["beats"] = {}, {}, [], pack["sounds"][:1], pack["beats"][:1]  # No other recording, as none has a page
            pack["recordings"] = {"a click": {"take": "here:click.wav", "title": "Click", "author": "Someone", "page": "https://example.com/click"}}
            pack["kits"]["click"]["hard"] = ["a click"]
            (Path(folder) / "recipes.json").write_text(json.dumps(pack), encoding="utf-8")
            self.assertEqual(recipes.Pack(folder).source("a click")["licenceEvidence"], "https://example.com/click says CC0")


if __name__ == "__main__":
    unittest.main()
