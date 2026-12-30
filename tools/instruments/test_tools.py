# SPDX-License-Identifier: CC0-1.0
"""Tests of the tools that make instrument packs, which need no download: python tools/instruments/test_tools.py"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile

import amplifier
import check
import fetch
import hits
import instruments
import make
import plucked
from audio import RATE, decibels, gain, loudest, peaks, repitch, samples

LEGAL_CODE = (check.REPOSITORY / "LICENSE.txt").read_text(encoding="utf-8")
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def string(pitch, seconds=5.0, falls=6.0, partials=8, beating=0.0, before=0.0):
    """A string as it is plucked: its partials fall `falls` decibels a second, the higher ones faster; with `beating`,
    each is two that lie so many hertz apart. `before` is the silence ahead of it."""
    time = np.arange(samples(seconds)) / RATE
    note = np.zeros(len(time))
    for number in range(1, partials + 1):
        level = gain(-5.0 * number - falls * (1 + 0.15 * number) * time)
        note += level * sum(np.sin(2 * np.pi * (number * pitch + apart) * time + 0.7 * number) for apart in ({0.0, beating}))
    note *= np.minimum(1.0, time / 0.002) * 0.5
    return np.concatenate([np.zeros(samples(before)), note])


def level_of(note, hertz, start, end):
    """How strong a tone is in a part of a note, in decibels."""
    part = note[samples(start) : samples(end)] * np.hanning(samples(end) - samples(start))
    return float(decibels(np.abs(np.exp(-2j * np.pi * hertz * np.arange(len(part)) / RATE) @ part) / len(part) * 4))


class Strings(unittest.TestCase):
    """plucked.py"""

    def test_a_note_starts_just_before_its_pluck(self):
        note = string(110, before=0.2) + 0.002 * np.random.default_rng(1).standard_normal(samples(5.2))
        started = plucked.started(note, 0.004, 0.003)
        self.assertAlmostEqual(np.argmax(np.abs(started) > 0.25 * np.abs(started).max()) / RATE, 0.004, delta=0.001)
        self.assertEqual(started[0], 0.0)
        self.assertEqual(len(plucked.started(note, 0, 0.001)), len(note))

    def test_the_tuning_of_a_note_is_found(self):
        for key, cents in ((28, -17.0), (45, 9.0), (64, 0.0)):
            self.assertAlmostEqual(plucked.cents_off(string(plucked.hertz(key) * 2 ** (cents / 1200)), key), cents, delta=0.5)

    def test_what_hums_under_a_note_goes_and_the_note_stays(self):
        pitch = plucked.hertz(60)
        note = string(pitch)
        with_hum = note + 0.2 * np.sin(2 * np.pi * 65 * np.arange(len(note)) / RATE)
        hummed = plucked.without_hum(with_hum, pitch, 14, 0.3)
        self.assertLess(level_of(hummed, 65, 1.0, 2.0), level_of(with_hum, 65, 1.0, 2.0) - 25)
        self.assertAlmostEqual(level_of(hummed, pitch, 0.1, 1.0), level_of(note, pitch, 0.1, 1.0), delta=1.1)  # Its lowest partial gives way a little
        self.assertAlmostEqual(level_of(hummed, 2 * pitch, 0.1, 1.0), level_of(note, 2 * pitch, 0.1, 1.0), delta=0.1)

    def test_high_peaks_come_down_and_others_stay(self):
        note = string(110)
        self.assertIs(plucked.evened(note, 20)[0], note)
        note[samples(0.1) : samples(0.103)] *= 5
        quieter, loud, high, turned = plucked.evened(note, 12)
        self.assertAlmostEqual(high, float(decibels(peaks(quieter[:, None]).max())), delta=0.1)
        self.assertAlmostEqual(loud, loudest(np.repeat(quieter[:, None], 2, axis=1)), delta=0.1)
        self.assertLess(high - loud, 13.5)
        self.assertGreater(turned, 3)

    def test_a_fade_is_undone(self):
        note = string(82.4)
        faded = note * np.clip((5.0 - np.arange(len(note)) / RATE) / 1.5, 0, 1)
        whole = plucked.unfaded(faded, 3.5, 5.0)
        self.assertLess(np.abs(whole - note)[: samples(4.7)].max(), 1e-9)

    def test_a_recording_that_begins_at_its_pluck_keeps_it(self):
        note = string(110, 0.5) * 0.5
        note[: samples(0.01)] += np.random.default_rng(1).uniform(-0.5, 0.5, samples(0.01))  # What the pick itself sounds like
        begins = plucked.started(note, 0.004, 0.002)
        self.assertEqual(len(begins), len(note))
        self.assertEqual(begins[0], 0.0)
        np.testing.assert_array_equal(begins[samples(0.001) :], note[samples(0.001) :])
        later = plucked.started(np.concatenate([np.zeros(samples(0.05)), note]), 0.004, 0.002)  # One that has time before it
        np.testing.assert_array_equal(later[samples(0.004) :][: samples(0.1)], note[len(note) - (len(later) - samples(0.004)) :][: samples(0.1)])

    def test_a_note_that_is_damped_soon_is_tuned_by_the_part_that_sounds(self):
        note = string(plucked.hertz(52) * 2 ** (8 / 1200), 1.0)
        damped = plucked.stopped(note, 0.2, 0.05) + 0.002 * np.sin(2 * np.pi * plucked.hertz(52) * 2 ** (-40 / 1200) * np.arange(len(note)) / RATE)
        self.assertAlmostEqual(plucked.cents_off(damped, 52, 0.01, 0.35), 8, delta=1.0)

    def test_a_note_ends_where_it_has_died_away_or_after_so_long(self):
        note = string(110, 20.0, falls=10.0, partials=1)
        self.assertAlmostEqual(len(plucked.ended(note, 9.0)) / RATE, 60 / 11.5, delta=0.1)  # By then it has fallen by 60 dB
        ended = plucked.ended(string(110, 20.0, falls=3.0, partials=1), 9.0)
        self.assertEqual(len(ended), samples(9.0))
        np.testing.assert_array_equal(ended[: samples(7.0)], string(110, 20.0, falls=3.0, partials=1)[: samples(7.0)])
        self.assertLess(np.abs(ended[-samples(0.05) :]).max(), 1e-3)
        cut_off = plucked.ended(string(110, 1.5, falls=3.0), 9.0)  # A recording that ends while the string still rings
        self.assertEqual(len(cut_off), samples(1.5))
        self.assertAlmostEqual(cut_off[-1], 0.0, delta=1e-5)

    def test_strings_are_struck_one_after_the_other(self):
        one, two = string(110, 1.0), string(165, 1.2)
        chord = plucked.strummed([one, two], 0.01)
        self.assertEqual(len(chord), samples(1.21))
        np.testing.assert_array_equal(chord[: samples(0.01)], one[: samples(0.01)])
        np.testing.assert_allclose(chord[samples(0.01) : len(one)], one[samples(0.01) :] + two[: len(one) - samples(0.01)])

    def test_a_hand_stops_a_note(self):
        note = string(220, 1.0)
        stopped = plucked.stopped(note, 0.15, 0.05)
        np.testing.assert_array_equal(stopped[: samples(0.15)], note[: samples(0.15)])
        self.assertAlmostEqual(float(decibels(np.abs(stopped[samples(0.25)]) / np.abs(note[samples(0.25)]))), -40, delta=0.1)

    def rung(self, pitch, **how):
        note, first, last, swing, rate = plucked.ringing(string(pitch, **how), pitch, 2.9, 4.6, 0.6, 1.5, 0.3)
        for_long = np.concatenate([note[: last + 1], np.tile(note[first : last + 1], 4)])
        return note, first, last, swing, rate, for_long

    def test_a_note_rings_on_at_an_even_level_without_a_seam(self):
        for key in (23, 40, 62):
            pitch = plucked.hertz(key)
            note, first, last, swing, rate, for_long = self.rung(pitch)
            self.assertAlmostEqual(rate, 6.9, delta=0.5)  # The lowest partial's, which is the strongest
            self.assertLess(swing, 0.03)
            self.assertEqual(len(note), last + 1 + plucked.AFTER)
            np.testing.assert_allclose(note[last + 1 :], note[first : first + plucked.AFTER])
            usual = np.abs(np.diff(note[first : last + 1])).max()
            self.assertLess(abs(note[first] - note[last]), 1.05 * usual)
            for number in (1, 2, 3):  # As long as it rings, each partial stays as strong as it was when the loop began
                levels = [level_of(for_long, number * pitch, at, at + 0.7) for at in np.arange(3.2, len(for_long) / RATE - 0.8, 0.5)]
                self.assertLess(np.ptp(levels), 1.0)

    def test_what_was_recorded_before_the_loop_stays(self):
        note = string(110)
        np.testing.assert_array_equal(plucked.ringing(note, 110, 2.9, 4.6, 0.6, 1.5, 0.3)[0][: samples(2.0)], note[: samples(2.0)])

    def test_a_note_that_beats_gets_the_steadiest_loop_there_is(self):
        pitch = plucked.hertz(45)
        note, first, last, swing, rate, _ = self.rung(pitch, beating=0.9)
        held = plucked.held(string(pitch, beating=0.9), pitch, 2.9)
        for end in (4.6, 4.2, 3.9):
            start = plucked.loop_of(held, pitch, end, 0.6, min(1.5, end - 3.1), 0.3)
            other = plucked.looped(plucked.in_step(held, pitch, start, samples(end), 0.3), start, samples(end), 0.3)
            self.assertLessEqual(min(swing, 0.03), plucked.unsteady(other, pitch, start, samples(end)) + 1e-9)

    def test_the_samplers_envelope_falls_as_the_note_did(self):
        hold, decay = plucked.envelope(6.0, 2.9, 0.5)
        self.assertAlmostEqual(hold, 5.8)
        level = lambda time: decibels((np.exp(-4.615 * time / decay) - np.exp(-4.615)) / (1 - np.exp(-4.615)))  # As Phazite's Sampler has it
        self.assertAlmostEqual(float(level(0.0) - level(0.2)) / 0.2, 6.0 * 0.5, delta=0.1)
        self.assertEqual(plucked.envelope(0.01, 2.9)[1], 40.5 / 0.41)


class Amplifiers(unittest.TestCase):
    """amplifier.py"""
    plain = {"loudspeaker": [[1000, 0, 1.0]], "range": [40, 15000]}

    def test_valves_add_overtones_that_the_note_hasnt(self):
        note = string(200, 1.0, partials=1)
        clean, driven = amplifier.heard(note, self.plain), amplifier.heard(note, {**self.plain, "valves": [[25, 0.2, 20, 15000]]})
        over = lambda sound, number: level_of(sound, number * 200, 0.1, 0.5) - level_of(sound, 200, 0.1, 0.5)
        self.assertLess(max(over(clean, 2), over(clean, 3)), -60)
        self.assertGreater(over(driven, 3), -15)  # The odd ones, as it rounds both sides off
        self.assertGreater(over(driven, 2), -35)  # And even ones, as it leans to one

    def test_what_valves_add_above_what_can_be_heard_doesnt_fold_back(self):
        driven = amplifier.heard(string(6100, 1.0, falls=0.0, partials=1), {**self.plain, "valves": [[30, 0.0, 20, 15000]]})
        for number in (5, 7, 9):  # Where those overtones would come back
            self.assertLess(level_of(driven, abs((number * 6100 + RATE / 2) % RATE - RATE / 2), 0.1, 0.9), level_of(driven, 6100, 0.1, 0.9) - 60)

    def test_a_note_is_driven_as_hard_however_loud_it_was_recorded(self):
        note, amp = string(110, 1.0), {**self.plain, "before": [[700, 6, 0.6]], "valves": [[20, 0.2, 100, 7000], [12, 0.1, 90, 6000]]}
        np.testing.assert_allclose(amplifier.heard(note, amp), amplifier.heard(note * 0.01, amp), atol=1e-9)

    def test_a_loudspeaker_plays_what_is_in_its_range(self):
        through = lambda hertz: loudest(both(amplifier.heard(string(hertz, 1.0, partials=1), {"loudspeaker": [[2000, 6, 1.0]], "range": [80, 5000]})))
        self.assertAlmostEqual(through(500), amplifier.FED, delta=0.7)
        self.assertLess(through(12000), amplifier.FED - 25)
        self.assertLess(through(25), amplifier.FED - 15)
        self.assertAlmostEqual(through(2000), amplifier.FED + 6, delta=0.7)


def drum(pitch, seconds=1.0, falls=60.0, tick=0.0, before=0.0):
    """A drum as it is hit: a tone that falls `falls` decibels a second from its first sample, with a `tick` of noise on
    top for its first three thousandths of a second. `before` is the silence ahead of it."""
    time = np.arange(samples(seconds)) / RATE
    sound = 0.4 * gain(-falls * time) * np.cos(2 * np.pi * pitch * time)
    sound[: samples(0.003)] += tick * np.random.default_rng(5).uniform(-1, 1, samples(0.003))
    return np.concatenate([np.zeros(samples(before)), sound])


def both(sound):
    return np.repeat(sound[:, None], 2, axis=1)


class Hits(unittest.TestCase):
    """hits.py"""

    def test_a_microphone_that_heard_the_hit_later_and_from_the_other_side_adds_to_the_first(self):
        near, far = both(drum(100, before=0.01)), -both(drum(100, before=0.02))
        whole = hits.mixed([(near, {"level": 0}), (far, {"level": 0, "early": 10, "turned": True})])
        np.testing.assert_allclose(whole[: len(near)], 2 * near, atol=1e-9)
        later = hits.mixed([(near, {"level": 0}), (near, {"level": 0, "early": -10})])
        np.testing.assert_array_equal(later[: samples(0.02)], near[: samples(0.02)])
        np.testing.assert_allclose(later[samples(0.02) :], near[samples(0.02) :] + near[samples(0.01) : -samples(0.01)], atol=1e-9)

    def test_a_microphone_may_be_heard_above_some_hertz_alone(self):
        low, high = both(string(80, 1.0, partials=1)), both(string(3000, 1.0, partials=1))
        self.assertLess(loudest(hits.mixed([(low, {"level": 0, "above": 1000})])), loudest(low) - 30)
        self.assertAlmostEqual(loudest(hits.mixed([(high, {"level": 0, "above": 1000})])), loudest(high), delta=0.5)

    def test_a_hit_starts_just_before_the_stick_lands_and_ends_when_it_has_died_away(self):
        sound = both(drum(200, 3.0, before=0.1) + 0.001 * np.random.default_rng(3).standard_normal(samples(3.1)))
        hit = hits.struck(sound, 0.1)
        self.assertAlmostEqual(hit / RATE, 0.1, delta=0.0002)
        started = hits.started(sound, hit, 0.001, 0.0005)
        self.assertAlmostEqual(np.argmax(np.abs(started[:, 0]) > 0.1) / RATE, 0.001, delta=0.0002)
        self.assertAlmostEqual(started[0, 0], 0.0, delta=1e-4)
        ended = hits.ended(started, 2.0)
        self.assertAlmostEqual(len(ended) / RATE, 0.8, delta=0.15)  # Where its tone has fallen into the noise
        self.assertAlmostEqual(np.abs(ended[-1]).max(), 0.0, delta=1e-5)
        self.assertEqual(len(hits.ended(started, 0.5)), samples(0.5))
        ringing = hits.ended(both(string(200, 12.0, falls=4.0, partials=1)), 9.0)  # As a cymbal does, of whose ring 9 seconds are kept
        level = [loudest(ringing[samples(at) : samples(at + 0.4)]) for at in np.arange(5.0, 8.5, 0.5)]
        self.assertAlmostEqual(level[0] - level[3], 6.9, delta=0.1)  # It falls by itself until its last two seconds, and faster in those
        self.assertGreater(level[3] - level[6], 15)

    def test_a_microphone_stands_where_the_mix_puts_it_and_is_as_loud_there(self):
        sound = both(drum(400))
        for pan, louder in ((-60, 0), (60, 1)):
            stood = hits.mixed([(sound, {"level": 0, "pan": pan})])
            self.assertGreater(loudest(both(stood[:, louder])), loudest(both(stood[:, 1 - louder])) + 6)
            self.assertAlmostEqual(loudest(stood), loudest(sound), delta=0.1)

    def test_a_cloth_lets_a_drum_die_away_sooner_and_leaves_its_hit(self):
        sound = both(drum(200, 1.0, falls=20.0, before=0.05))
        damped = hits.damped(sound, samples(0.05), 0.1, 0.25)
        np.testing.assert_array_equal(damped[: samples(0.15)], sound[: samples(0.15)])
        level = lambda what, at: loudest(what[samples(at) : samples(at + 0.05)])
        self.assertAlmostEqual(level(sound, 0.4) - level(damped, 0.4), 20, delta=2.5)  # A quarter of a second after the cloth came down

    def test_a_tape_rounds_off_the_hard_hits_and_leaves_the_soft_ones(self):
        loud, soft = (both(string(200, 0.5, partials=1)) * level for level in (1.0, 0.01))
        over = lambda sound: level_of(sound[:, 0], 600, 0.05, 0.3) - level_of(sound[:, 0], 200, 0.05, 0.3)
        self.assertGreater(over(hits.overdriven(loud, 12)), over(hits.overdriven(soft, 12)) + 25)
        self.assertLess(np.abs(hits.overdriven(loud, 12)).max(), gain(-12) * 1.01)
        self.assertAlmostEqual(loudest(hits.overdriven(soft, 12)), loudest(soft), delta=0.1)

    def test_a_mix_colours_a_drum_with_what_it_names_alone(self):
        sound, room = both(drum(400, 0.4, falls=400)), {"seconds": 0.8, "size": 0.5, "dark": 6000, "late": 0.01}
        np.testing.assert_array_equal(hits.coloured(sound, 0, {}, None), sound)
        in_room = hits.coloured(sound, 0, {"in_room": -12}, room)
        self.assertAlmostEqual(loudest(in_room), loudest(sound), delta=2.0)
        self.assertGreater(loudest(in_room[samples(0.2) : samples(0.4)]), loudest(sound[samples(0.2) : samples(0.4)]) + 20)  # The room goes on after the drum
        self.assertGreater(np.abs(in_room[:, 0] - in_room[:, 1]).max(), 1e-3)  # And is around the listener

    def test_a_tick_that_stands_too_high_comes_down_and_what_follows_it_stays(self):
        sound = both(drum(400, falls=30, tick=0.6))
        natural = float(decibels(peaks(sound).max())) - loudest(sound)
        evened, loud, high = hits.evened(sound, 9, 280)
        self.assertGreater(natural, 13)
        self.assertLess(high - loud, 9.5)
        self.assertAlmostEqual(loud, loudest(evened), delta=1e-6)
        np.testing.assert_allclose(evened[samples(0.012) :], sound[samples(0.012) :], atol=0.01)
        self.assertIs(hits.evened(sound, 40, 280)[0], sound)

    def test_a_roll_goes_round_without_a_seam(self):
        noise = np.random.default_rng(8).standard_normal((samples(6.0), 2)) * 0.05
        roll, first, last = hits.rolled(noise, 2.0, 5.0, 0.4)
        self.assertEqual((first, last, len(roll)), (samples(2.0), samples(5.0) - 1, samples(5.0) + hits.AFTER))
        np.testing.assert_array_equal(roll[last + 1 :], roll[first : first + hits.AFTER])
        np.testing.assert_allclose(roll[last], noise[first - 1], atol=0.001)  # What comes before the loop's start comes at its end, too
        np.testing.assert_array_equal(roll[: samples(4.5)], noise[: samples(4.5)])
        level = [loudest(roll[samples(at) : samples(at + 0.5)]) for at in np.arange(2.0, 4.6, 0.25)]
        self.assertLess(np.ptp(level), 1.0)

    def test_velocities_choose_the_hit_that_was_as_loud(self):
        self.assertEqual(hits.velocity(0, 95), 127)
        self.assertEqual(hits.velocity(60, 95), 1)  # Softer than any velocity plays it
        for velocity in (30, 64, 100):
            under = -float(decibels(1 - 0.95 + 0.95 * (velocity / 127) ** 2))  # As Phazite's Sampler has it
            self.assertAlmostEqual(hits.velocity(under, 95), velocity, delta=1e-6)
        self.assertEqual(hits.spans([20, 60, 127]), [(1, 40), (41, 93), (94, 127)])
        self.assertEqual(hits.spans([1, 1, 127]), [(1, 1), (2, 64), (65, 127)])
        self.assertEqual(hits.spans([1, 1, 1, 127])[1], None)
        self.assertEqual(hits.spans([127]), [(1, 127)])


RECIPE = {
    "about": "Two small instruments, for the tests.",
    "pack": {"name": "Small Strings", "version": 3, "date": "2026-12-30"},
    "instruments": [
        {
            "file": "Ringing.sfz", "about": "A string that rings on.", "folder": "Ringing",
            "source": {
                "title": "Strings", "author": "Someone", "url": f"https://example.com/someone/sounds/blob/{COMMIT}/ringing/",
                "download": f"https://example.com/someone/sounds/{COMMIT}/ringing/", "licenceEvidence": "LICENSE at that commit: the CC0 1.0 Universal legal code",
            },
            "take": "ring_{note}_{strength}_{take}.wav", "spelled": "c db d eb e f gb g ab a bb b", "octaves_up": 1,
            "strengths": {"P": ["soft", 1], "F": ["hard", 90]}, "takes": 2,
            "notes": ["A1", "C2"], "left_out": ["A#1"], "keys": ["G1", "D2"],
            "loudness": -13, "peak": 12, "velocity": 75, "release": 0.2, "start": [0.004, 0.003], "rumble": 18, "faded": [3.5, 5.0],
            "equalise": [{"notes": ["A1", "A1"], "strengths": "F", "bands": [[500, 6, "high"]]}],
            "ring": {"from": 2.9, "end": 4.6, "shortest": 0.6, "longest": 1.5, "cross": 0.3},
            "processing": "a loop made at its end",
        },
        {
            "file": "Short.sfz", "about": "A string that doesn't.", "folder": "Short",
            "source": {
                "title": "More Strings", "author": "Someone else", "url": f"https://example.com/someone/sounds/blob/{COMMIT}/short/",
                "download": f"https://example.com/someone/sounds/{COMMIT}/short/", "licenceEvidence": "LICENSE at that commit: the CC0 1.0 Universal legal code",
            },
            "take": "{note}_{strength}_{take}.wav", "spelled": "C C# D D# E F F# G G# A A# B",
            "strengths": {"M": ["any", 1]}, "takes": 1, "notes": ["C3", "F#3"], "every": 3, "keys": ["A#2", "G3"],
            "loudness": -13, "peak": 12, "velocity": 75, "release": 0.3, "start": [0, 0.001], "rumble": 18,
            "hum": {"from": "D#3", "under": 14, "seconds": 0.3}, "processing": "the hum under it turned down",
        },
    ],
}


def source(title, place="", **more):
    return {"title": title, "author": "Someone", "url": f"https://example.com/someone/sounds/blob/{COMMIT}/{place}", "download": f"https://example.com/someone/sounds/{COMMIT}/{place}",
            "licenceEvidence": "LICENSE at that commit: the CC0 1.0 Universal legal code", **more}


SIX = {
    "source": source("Zipped Strings", zip="0" * 64, url="https://example.com/someone/sounds/releases/tag/strings-v1",
                     download="https://example.com/someone/sounds/releases/download/strings-v1/strings.zip"),
    "take": "String{string}_{strength}_{note}.wav", "spelled": "C Cs D Ds E F Fs G Gs A As B", "strings": {"Low": ["C3", "F#3"], "High": ["G#3", "D4"]},
}
GUITARS = {
    "about": "Four small guitars, for the tests.",
    "pack": {"name": "Small Guitars", "version": 1, "date": "2026-12-31"},
    "instruments": [
        {
            "file": "Six.sfz", "about": "Six strings.", "folder": "Six", **SIX,
            "strengths": {"P": ["soft", 1], "F": ["hard", 90]}, "takes": 1, "notes": ["C3", "D4"], "every": 2, "keys": ["B2", "D#4"], "neighbours": True,
            "loudness": -16, "peak": 12, "velocity": 75, "release": 0.15, "start": [0.004, 0.002], "rumble": 40, "longest": 1.2, "processing": "cut to its pluck",
        },
        {
            "file": "Twelve.sfz", "about": "Twelve.", "folder": "Twelve", **SIX,
            "strengths": {"F": ["hard", 1]}, "takes": 1, "notes": ["C3", "D4"], "every": 2, "keys": ["C3", "D4"], "neighbours": True,
            "pairs": {"octave_below": "E3", "cents": 5, "later": 0.02, "level": -2},
            "loudness": -18, "peak": 12, "velocity": 75, "release": 0.15, "start": [0.004, 0.002], "rumble": 40, "longest": 1.2, "processing": "two strings",
        },
        {
            "file": "Chords.sfz", "about": "Chords.", "folder": "Chords", "source": source("Loose Strings", "loose/"),
            "take": "{note}_{take:02}.wav", "spelled": "C C# D D# E F F# G G# A A# B", "strengths": {"Short": ["any", 1], "Long": ["any", 70]}, "takes": 2, "sides": True,
            "notes": ["C3", "E3", "A3", "C4"], "keys": ["A#2", "E3"], "chord": {"lowest": ["C3", "D3"], "strings": [[0, 0], [7, -1], [12, -2]], "strum": 0.005},
            "stopped": {"strengths": "Short", "after": 0.1, "seconds": 0.05},
            "loudness": -14, "peak": 10, "velocity": 40, "release": 0.1, "start": [0.004, 0.002], "rumble": 40, "longest": 1.0,
            "amplifier": {"before": [[700, 6, 0.6]], "valves": [[20, 0.2, 100, 7000]], "loudspeaker": [[2000, 3, 1.0]], "range": [70, 5000]},
            "processing": "three strings made a chord",
        },
        {
            "file": "Dark.sfz", "about": "A pickup and a microphone.", "folder": "Dark", "source": source("Hollow Strings", "hollow/"),
            "take": "pickup/{note}.wav", "spelled": "c db d eb e f gb g ab a bb b", "strengths": {"M": ["any", 1]}, "takes": 1, "notes": ["C3", "D#3"], "every": 3, "keys": ["B2", "E3"],
            "loudness": -16, "peak": 12, "velocity": 75, "release": 0.1, "start": [0.004, 0.002], "rumble": 40, "tuned": [0.02, 0.8], "longest": 1.0,
            "amplifier": {"loudspeaker": [[200, 2, 1.0]], "range": [70, 1000]}, "beside": {"take": "microphone/{note}.wav", "level": -6, "above": 500},
            "processing": "a microphone mixed in",
        },
    ],
}


KITS = {
    "about": "Two small kits, for the tests.",
    "pack": {"name": "Small Kits", "version": 1, "date": "2026-12-30"},
    "sources": {
        "drums": {**source("Drums", "drums/"), "microphones": {"near": ["near", ""], "far": ["distant", "_Far"]}},
        "hands": {**source("Hand Drums"), "microphones": {"one": ["", ""]}},  # Which are in the repository's own folder
    },
    "kits": [
        {
            "file": "Small Kit.sfz", "about": "A kit played with sticks.", "folder": "Small Kit", "with": "Percussion.sfz", "channels": 2, "velocity": 95, "start": [0.001, 0.0005],
            "room": {"seconds": 0.4, "size": 0.5, "dark": 6000, "late": 0.008},
            "mixes": {
                "drum": {"source": "drums", "microphones": {"near": {"level": 0}, "far": {"level": -6, "early": 4, "turned": True}}, "under": 40, "over": 12000,
                         "equalise": [[3000, 3, "high"]], "damped": [0.1, 0.4], "driven": 9, "pressed": 3, "crushed": [22050, 12], "in_room": -20},
                "hat": {"source": "drums", "microphones": {"far": {"level": 0}}, "under": 200},
            },
            "drums": [
                {"name": "Tom", "mix": "drum", "take": "{place}/tom_{strength}_{take}{named}.wav", "strengths": ["soft", "hard"], "takes": 2,
                 "loudness": -20, "peak": 14, "longest": 0.9, "keys": {"41": {"tune": -3, "pan": -30}, "43": {"tune": 0.5, "volume": -1}}},
                {"name": "Snare", "mix": "drum", "take": "{place}/snare{strength}{named}.wav", "strengths": ["1", "2", "3", "4"], "turns": 2,
                 "loudness": -18, "peak": 16, "longest": 0.5, "keys": {"38": {}}},
                {"name": "Open Hat", "mix": "hat", "take": "{place}/open{take}{named}.wav", "takes": 2, "loudness": -26, "peak": 16, "longest": 0.9, "cut_by": 1, "keys": {"46": {}}},
                {"name": "Closed Hat", "mix": "hat", "take": "{place}/closed{named}.wav", "loudness": -26, "peak": 20, "longest": 0.5, "hit": 0.3, "group": 1, "cut_by": 1, "keys": {"42": {}}},
                {"name": "Roll", "mix": "drum", "take": "{place}/roll{strength}{named}.wav", "strengths": ["1"], "loudness": -22, "peak": 14, "longest": 1.0, "from": 0.1, "rise": 0.05,
                 "roll": {"start": 0.4, "end": 0.9, "cross": 0.2, "release": 0.15}, "keys": {"24": {}}},
            ],
            "processing": "its microphones mixed, on a tape and in a room",
        },
        {
            "file": "Percussion.sfz", "about": "What is played by hand.", "folder": "Percussion", "channels": 1, "velocity": 80, "start": [0.001, 0.0005],
            "mixes": {"hand": {"source": "hands", "microphones": {"one": {"level": 0}}, "under": 40}},
            "drums": [
                {"name": "Conga", "mix": "hand", "take": "conga {strength}.wav", "strengths": ["p", "f"], "loudness": -22, "peak": 14, "longest": 0.6, "keys": {"38": {}, "63": {"pan": 20}}},
                {"name": "Shaker", "mix": "hand", "take": "shaker {take}.wav", "takes": 3, "loudness": -28, "peak": 18, "longest": 0.4, "keys": {"82": {}}},
            ],
            "processing": "cut to its hit",
        },
    ],
}


class SmallPack(unittest.TestCase):
    """A small pack that is made from recordings made here, for the tests of instruments.py, make.py and check.py."""
    recipe, files, keys = {}, "", ""  # The recipe; its SFZ files, and its keys as README.txt lists them

    @classmethod
    def setUpClass(cls):
        cls.place = tempfile.TemporaryDirectory()
        cls.folder, cls.sources, cls.out = (Path(cls.place.name) / name for name in ("small", "sources", "out"))
        cls.write(cls.folder, cls.recipe)
        cls.pack = instruments.read(cls.folder)
        cls.record()
        cls.run_make()
        cls.made = cls.out / cls.recipe["pack"]["name"]

    @classmethod
    def tearDownClass(cls):
        cls.place.cleanup()

    @classmethod
    def record(cls):
        """Writes the recordings that the pack is made from, each where its source would have it."""
        raise NotImplementedError

    @staticmethod
    def write_recording(file, sound):
        file.parent.mkdir(parents=True, exist_ok=True)
        soundfile.write(file, sound, RATE, subtype="PCM_24")

    @classmethod
    def write(cls, folder, recipe):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "recipe.json").write_text(json.dumps(recipe), encoding="utf-8")
        (folder / "README.txt").write_text(f"{cls.recipe['pack']['name']}\n{cls.files}, from someone/sounds at commit {COMMIT}.\n\n{cls.keys}", encoding="utf-8")
        (folder / "LICENSE.txt").write_text(f"The recordings of {cls.files} are from someone/sounds at commit {COMMIT}.\n\n{LEGAL_CODE}", encoding="utf-8")

    @classmethod
    def run_make(cls, *more):
        with mock.patch.object(sys, "argv", ["make.py", str(cls.folder), str(cls.sources), str(cls.out), "--jobs", "2", *more]), contextlib.redirect_stdout(io.StringIO()):
            make.main()

    def refused(self, change, about):
        """That a recipe changed in this way is refused, and that the reason tells what is wrong."""
        recipe = json.loads(json.dumps(self.recipe))
        change(recipe)
        with tempfile.TemporaryDirectory() as folder:
            self.write(Path(folder), recipe)
            with self.assertRaises(instruments.Mistake) as mistake:
                instruments.read(folder)
        self.assertIn(about, str(mistake.exception))

    def found(self, change, about):
        """That check.py finds what is wrong with a pack changed in this way."""
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for file in self.folder.iterdir():
                (folder / file.name).write_bytes(file.read_bytes())
            change(folder)
            self.assertIn(about, "\n".join(check.problems(folder)[1]))

    def replaced(self, name, old, new, count=1):
        def change(folder):
            text = (folder / name).read_text(encoding="utf-8")
            self.assertIn(old, text)
            (folder / name).write_text(text.replace(old, new, count), encoding="utf-8")
        return change


class NotePacks(SmallPack):
    """A pack of instruments whose notes were recorded."""
    recipe, files = RECIPE, "Ringing.sfz and Short.sfz"

    @classmethod
    def record(cls):
        for recording in cls.pack.recordings():
            one = cls.pack.instruments[recording.instrument]
            pitch = plucked.hertz(recording.note) * 2 ** ((3 * recording.take - 5) / 1200)
            note = string(pitch, 5.0 if "ring" in one else 1.5, before=0.02) * gain(6 * recording.strength - 12)
            if "ring" in one:
                note *= np.clip((5.0 - np.arange(len(note)) / RATE) / 1.5, 0, 1)
            file, = make.places(cls.pack, cls.sources, recording)
            cls.write_recording(file, note)

    def test_notes_are_named_as_phazite_names_them(self):
        self.assertEqual([instruments.key(name) for name in ("C4", "B0", "C#2", "C-1")], [60, 23, 37, 0])
        self.assertTrue(all(instruments.key(instruments.name(key)) == key for key in range(128)))
        with self.assertRaises(instruments.Mistake):
            instruments.key("Db2")

    def test_a_key_plays_the_nearest_note_and_halfway_between_two_the_higher(self):
        self.assertEqual(self.pack.keys(0), {33: [31, 32, 33], 35: [34, 35], 36: [36, 37, 38]})
        self.assertEqual(self.pack.keys(1), {48: [46, 47, 48, 49], 51: [50, 51, 52], 54: [53, 54, 55]})

    def test_strengths_share_the_velocities_among_them(self):
        self.assertEqual(self.pack.velocities(0), [(1, 89), (90, 127)])
        self.assertEqual(self.pack.velocities(1), [(1, 127)])

    def test_a_recording_is_found_where_its_source_has_it(self):
        recording = instruments.Recording(0, 1, instruments.key("A1"), 2)
        self.assertEqual(self.pack.file(recording), "Samples/Ringing/F A1 2.flac")
        self.assertEqual(self.pack.address(recording, *self.pack.taken(recording)), f"https://example.com/someone/sounds/{COMMIT}/ringing/ring_a2_hard_2.wav")
        sharp = instruments.Recording(1, 0, instruments.key("F#3"), 1)
        self.assertEqual(self.pack.address(sharp, *self.pack.taken(sharp), "url"), f"https://example.com/someone/sounds/blob/{COMMIT}/short/F%233_any_1.wav")

    def test_only_the_notes_and_the_strengths_that_ask_for_it_are_equalised(self):
        bands = [(recording.strength, recording.note) for recording in self.pack.recordings() if recording.instrument == 0 and self.pack.bands(recording)]
        self.assertEqual(set(bands), {(1, 33)})

    def test_a_recipe_that_says_something_wrong_is_refused(self):
        one = lambda **words: lambda recipe: recipe["instruments"][0].update(words)
        self.refused(one(reverb=3), "reverb")
        self.refused(one(takes="four"), "a whole number")
        self.refused(one(notes=["A1", "Cb2"]), "a list of 2 notes")
        self.refused(one(strengths={"P": ["soft", 2]}), "velocity 1")
        self.refused(one(keys=["A#1", "D2"]), "keys")
        self.refused(one(left_out=["C2"]), "left out")
        self.refused(one(spelled="c d e"), "twelve")
        self.refused(one(file="Short.sfz"), "a file and a folder of its own")
        self.refused(one(equalise=[{"notes": ["A1", "A1"], "strengths": "FF", "bands": [[500, 6, "high"]]}]), "names a strength")
        self.refused(one(equalise=[{"notes": ["A1", "A1"], "bands": [[500, 6, "middle"]]}]), "hertz")
        self.refused(lambda recipe: recipe["instruments"][0].pop("faded"), "faded")
        self.refused(lambda recipe: recipe["instruments"][1].pop("processing"), "processing")
        self.refused(lambda recipe: recipe["pack"].update(date="today"), "date")

    def test_a_pack_that_was_made_passes_its_check(self):
        self.assertEqual(check.problems(self.folder, self.made)[1], [])

    def test_every_recording_is_as_loud_as_the_recipe_says(self):
        for region in check.regions((self.made / "Ringing.sfz").read_text(encoding="utf-8")) + check.regions((self.made / "Short.sfz").read_text(encoding="utf-8")):
            note, rate = soundfile.read(self.made / (region["default_path"] + region["sample"]), always_2d=True)
            self.assertEqual((rate, note.shape[1]), (RATE, 1))
            heard = np.repeat(note, 2, axis=1) * gain(region["volume"] - make.SONG)  # As a new song plays it
            self.assertAlmostEqual(loudest(heard), -13, delta=0.1)
            self.assertLess(float(decibels(peaks(heard).max())), -0.8)

    def test_every_recording_is_in_tune(self):
        for region in check.regions((self.made / "Short.sfz").read_text(encoding="utf-8")):
            self.assertAlmostEqual(region["tune"], 2, delta=1)  # Each was made 2 cents flat

    def test_the_same_recipe_makes_the_same_files(self):
        before = {path: path.read_bytes() for path in self.made.rglob("*") if path.is_file()}
        self.run_make()
        self.assertEqual(before, {path: path.read_bytes() for path in self.made.rglob("*") if path.is_file()})

    def test_another_recording_than_the_one_listed_is_refused(self):
        file, = make.places(self.pack, self.sources, self.pack.recordings()[0])
        right = file.read_bytes()
        try:
            soundfile.write(file, string(55), RATE, subtype="PCM_24")
            with self.assertRaises(SystemExit) as stop:
                self.run_make()
            self.assertIn("isn't the file that sources.json lists", str(stop.exception))
        finally:
            file.write_bytes(right)

    def test_the_check_finds_what_is_wrong_with_an_sfz_file(self):
        text = (self.folder / "Ringing.sfz").read_text(encoding="utf-8")
        first = next(line for line in text.split("\n") if line.startswith("<region>"))
        self.found(self.replaced("Ringing.sfz", first + "\n", ""), "nothing plays G1 at velocity 1 on turn 1")
        self.found(self.replaced("Ringing.sfz", first, f"{first}\n{first}"), "more than one recording")
        self.found(self.replaced("Ringing.sfz", "sample=P A1 1.flac", "sample=P A1 9.flac"), "which recipe.json doesn't make")
        self.found(self.replaced("Ringing.sfz", "amp_veltrack=", "cutoff="), "wouldn't read cutoff")
        self.found(self.replaced("Ringing.sfz", "ampeg_release=0.2", "ampeg_release=200"), "wouldn't read ampeg_release=200")
        self.found(self.replaced("Ringing.sfz", "pitch_keycenter=33", "pitch_keycenter=34"), "another pitch")
        self.found(self.replaced("Short.sfz", "lovel=1", "lovel=2"), "at velocity 1 on turn 1")

    def test_the_check_finds_what_is_wrong_with_the_sources_and_the_texts(self):
        self.found(self.replaced("sources.json", "Someone else", "No one"), "lists other instruments")
        self.found(self.replaced("sources.json", '"author": "Someone",\n     "url"', '"author": "No one",\n     "url"', 99), "names other recordings")
        self.found(self.replaced("sources.json", '"sha256": "', '"sha256": "x'), "SHA-256")
        self.found(self.replaced("sources.json", '"version": 3', '"version": 2'), "another version")
        self.found(self.replaced("README.txt", COMMIT, "main", 9), "must name someone/sounds")
        self.found(self.replaced("LICENSE.txt", "CC0 1.0 Universal", "Some rights reserved"), "legal code")
        self.found(lambda folder: (folder / "left.flac").write_bytes(b"fLaC"), "aren't committed")

    def test_the_check_finds_what_is_wrong_with_a_pack_that_was_made(self):
        file = self.made / "Samples/Ringing/P A1 1.flac"
        right = file.read_bytes()
        look = lambda: "\n".join(check.problems(self.folder, self.made)[1])
        try:
            file.write_bytes(b"RIFF" + right[4:])
            self.assertIn("isn't a FLAC file", look())
            soundfile.write(file, string(55, 1.0), RATE, subtype="PCM_16", format="FLAC")
            self.assertIn("loop ends after the recording", look())
            soundfile.write(file, string(55), 48000, subtype="PCM_24", format="FLAC")
            self.assertIn("1 channels at 48000 Hz and 24 bits", look())
            file.unlink()
            self.assertIn("is missing", look())
        finally:
            file.write_bytes(right)
        (self.made / "notes.txt").write_text("")
        self.assertIn("doesn't belong to the pack", look())
        (self.made / "notes.txt").unlink()


class GuitarPacks(SmallPack):
    """A pack of instruments whose notes are made of several recordings, or that play two of them at once."""
    recipe, files = GUITARS, "Six.sfz, Twelve.sfz, Chords.sfz and Dark.sfz, and its release strings-v1"

    @classmethod
    def record(cls):
        cls.sources.mkdir()
        with zipfile.ZipFile(cls.sources / "strings.zip", "w") as archive:
            for recording in cls.pack.recordings():
                paths, one = make.places(cls.pack, cls.sources, recording), cls.pack.instrument(recording)
                played = [note for note, *_ in cls.pack.struck(recording)] if {"chord", "pairs"} & set(one) else [recording.note] * len(paths)
                for number, (path, note, taken) in enumerate(zip(paths, played, cls.pack.taken(recording))):
                    sound = string(plucked.hertz(note) * 2 ** (cls.off(path.stem) / 1200), 1.5, 14.0, before=0.02) * (gain(6 * recording.strength - 12))
                    if number and "beside" in one:
                        sound = string(plucked.hertz(note), 1.5, 14.0, partials=20, before=0.02)
                    if "zip" in one["source"]:
                        if taken not in archive.namelist():
                            file = io.BytesIO()
                            soundfile.write(file, both(sound), 48000, subtype="PCM_24", format="WAV")
                            archive.writestr(taken, file.getvalue())
                    elif not path.exists():
                        cls.write_recording(path, sound)
        cls.recipe = json.loads(json.dumps(cls.recipe))
        for one in cls.recipe["instruments"][:2]:
            one["source"]["zip"] = fetch.digest(cls.sources / "strings.zip")
        cls.write(cls.folder, cls.recipe)
        cls.pack = instruments.read(cls.folder)

    @staticmethod
    def off(name):
        """How far off its pitch a recording is that has this name, in cents. In the zip they are at 48 kHz, but made as if
        at 44.1, so that they come out higher by that much."""
        return -1200 * np.log2(48000 / 44100) + 6 if name.startswith("String") else {"01": -9, "02": 12}.get(name[-2:], 4)

    def regions(self, name):
        return check.regions((self.made / name).read_text(encoding="utf-8"))

    def test_a_note_borrows_its_neighbours_on_the_same_string(self):
        files = lambda note: [[self.pack.file(recording).rpartition("/")[2] for recording, _ in turn] for turn in self.pack.turns(0, 1, instruments.key(note))]
        self.assertEqual(files("D3"), [["F D3 1.flac"], ["F C3 1.flac"], ["F E3 1.flac"]])
        self.assertEqual(files("F#3"), [["F F#3 1.flac"], ["F E3 1.flac"], ["F D3 1.flac"]])  # G#3 is on the next string

    def test_a_pair_is_an_octave_apart_on_the_low_notes_and_the_same_note_on_the_others(self):
        struck = lambda note: [(instruments.name(recorded), up, level) for recorded, up, level, _ in self.pack.struck(instruments.Recording(1, 0, instruments.key(note), 1))]
        self.assertEqual(struck("C3"), [("C3", 0, 0), ("C4", 0.05, -2)])
        self.assertEqual(struck("E3"), [("E3", 0, 0), ("D3", 2.05, -2)])  # Made from the note beside it: no two strings are alike
        self.assertEqual(self.pack.taken(instruments.Recording(1, 0, instruments.key("D4"), 1)), ["StringHigh_hard_D4.wav", "StringHigh_hard_C4.wav"])
        self.assertEqual(self.pack.place(self.pack.recordings()[-1]), "Dark")
        self.assertEqual({self.pack.place(recording) for recording in self.pack.recordings() if recording.instrument < 2}, {"Six"})  # Downloaded once

    def test_the_second_string_of_a_pair_comes_a_moment_later_and_a_little_higher(self):
        high, low = (soundfile.read(self.made / f"Samples/Twelve/F {note} 1.flac")[0] for note in ("F#3", "C3"))
        alone = soundfile.read(self.made / "Samples/Six/F F#3 1.flac")[0]
        alike = lambda start, end: np.corrcoef(high[samples(start) : samples(end)], alone[samples(start) : samples(end)])[0, 1]
        self.assertGreater(alike(0.004, 0.023), 0.99)  # Until the second string is struck, 20 ms after the first
        self.assertLess(alike(0.024, 0.06), 0.95)
        beat = [level_of(high, 12 * plucked.hertz(54), at, at + 0.03) for at in np.arange(0.1, 0.6, 0.01)]  # 5 cents of the 12th partial: 6.4 a second
        self.assertGreater(np.ptp(np.array(beat) - np.linspace(beat[0], beat[-1], len(beat))), 6)
        single = soundfile.read(self.made / "Samples/Six/F C3 1.flac")[0]
        power = lambda note, first: sum(gain(level_of(note, number * plucked.hertz(48), 0.1, 0.9)) ** 2 for number in range(first, 13, 2))
        even = lambda note: 10 * np.log10(power(note, 4) / power(note, 3))
        self.assertGreater(even(low), even(single) + 1)  # The octave adds to every other partial

    def test_a_chord_is_made_of_the_nearest_recordings_of_its_strings(self):
        chord = instruments.Recording(2, 1, instruments.key("C#3"), 2)
        self.assertEqual(list(self.pack.struck(chord)), [(48, 1, 0, 2), (57, -1, -1, 1), (60, 1, -2, 2)])
        self.assertEqual(self.pack.taken(chord), ["C3_02.wav", "A3_01.wav", "C4_02.wav"])
        self.assertIn("a string each", self.pack.made(chord))
        self.assertEqual(self.pack.notes(2), [48, 49, 50])

    def test_a_recording_is_taken_out_of_its_zip(self):
        recording = instruments.Recording(0, 1, instruments.key("A#3"), 1)
        path, = make.places(self.pack, self.sources, recording)
        self.assertEqual(path, self.sources / "Six/StringHigh_hard_As3.wav")
        self.assertTrue(path.is_file())
        self.assertEqual(self.pack.address(recording, "StringHigh_hard_As3.wav", "url"), "https://example.com/someone/sounds/releases/tag/strings-v1")
        listed = json.loads((self.made / "sources.json").read_text(encoding="utf-8"))["sounds"]
        named = [source["title"] for sound in listed for source in sound["sources"] if source["title"].startswith("Zipped")]
        self.assertEqual((len(named), len(set(named))), (16 + 2 * 8, 16))

    def test_another_zip_than_the_one_the_recipe_pins_is_refused(self):
        path, = make.places(self.pack, self.sources, self.pack.recordings()[0])
        archive, right, there = self.sources / "strings.zip", (self.sources / "strings.zip").read_bytes(), path.read_bytes()
        try:
            path.unlink()
            archive.write_bytes(right + b"more")
            with self.assertRaises(SystemExit) as stop:
                self.run_make()
            self.assertIn("isn't the zip that the recipe pins", str(stop.exception))
        finally:
            archive.write_bytes(right)
            path.write_bytes(there)

    def test_a_recipe_that_says_something_wrong_is_refused(self):
        one = lambda number, **words: lambda recipe: recipe["instruments"][number].update(words)
        self.refused(one(0, strings={"Low": ["C3", "F#3"]}), "each of its notes is played on one")
        self.refused(one(0, strings={"Low": ["C3", "E3"], "Middle": ["F#3", "G#3"], "High": ["A#3", "D4"]}), "three notes or more")
        self.refused(one(1, pairs={"octave_below": "F#3", "cents": 5, "level": -2}), "later")
        self.refused(one(1, chord={"lowest": ["C3", "D3"], "strings": [[0, 0]], "strum": 0}), "not two of them")
        self.refused(one(1, folder="Six"), "a folder of its own")
        self.refused(one(2, notes=["C3", "A3", "E3", "C4"]), "from the lowest")
        self.refused(one(2, every=2), "twice")
        self.refused(one(2, stopped={"strengths": "Soft", "after": 0.1, "seconds": 0.05}), "names a strength")
        self.refused(one(2, amplifier={"loudspeaker": [[2000, 3, 1.0]], "range": [70, 5000], "valves": [[20, 0.2]]}), "lean")
        self.refused(one(2, chord={"lowest": ["D3", "C3"], "strings": [[0, 0]], "strum": 0}), "go up")

    def test_a_pack_that_was_made_passes_its_check(self):
        self.assertEqual(check.problems(self.folder, self.made)[1], [])

    def test_what_plays_at_once_is_together_as_loud_as_the_recipe_says_and_in_tune(self):
        for name, loudness in (("Six.sfz", -16), ("Twelve.sfz", -18), ("Chords.sfz", -14), ("Dark.sfz", -16)):
            played = {}
            for region in self.regions(name):
                note = soundfile.read(self.made / (region["default_path"] + region["sample"]))[0]
                key, low = (region.get(word, region.get("key")) for word in ("pitch_keycenter", "lokey"))
                recorded = instruments.key(region["sample"].split()[1])
                keys = self.pack.keys({"Six.sfz": 0, "Twelve.sfz": 1, "Chords.sfz": 2, "Dark.sfz": 3}[name])
                here = next(note for note, those in keys.items() if low in those)  # What the turn is made for, in the middle of its keys
                note = repitch(note, here - key + region["tune"] / 100) * gain(region["volume"] - make.SONG)  # As a new song plays it
                played.setdefault((low, region["lovel"], region["seq_position"]), []).append((region.get("pan", 0), note[:RATE]))
                self.assertAlmostEqual(region["tune"], {"Six.sfz": -6, "Dark.sfz": -4}.get(name, 0), delta=1)
                self.assertEqual(recorded, key)
            self.assertEqual({len(voices) for voices in played.values()}, {2 if name == "Chords.sfz" else 1})
            for voices in played.values():
                whole = np.zeros((RATE, 2))
                for side, note in voices:
                    whole[: len(note)] += note[:, None] * {0: (1, 1), -100: (gain(3.01), 0), 100: (0, gain(3.01))}[side]
                self.assertAlmostEqual(loudest(whole), loudness, delta=0.7)  # A neighbour is a little louder or quieter at another pitch

    def test_each_string_of_a_chord_is_tuned(self):
        chord = soundfile.read(self.made / "Samples/Chords/Long D3 1.flac")[0]
        for up in (0, 7, 12):
            pitch = plucked.hertz(50 + up)
            around = [level_of(chord, pitch * 2 ** (cents / 1200), 0.1, 0.9) for cents in (-12, 0, 12)]
            self.assertGreater(around[1], max(around[0], around[2]))

    def test_a_soft_chord_is_stopped_and_a_hard_one_rings(self):
        short, long = (soundfile.read(self.made / f"Samples/Chords/{strength} C3 1.flac")[0] for strength in ("Short", "Long"))
        self.assertLess(len(short), samples(0.4))
        self.assertEqual(len(long), samples(1.0))

    def test_a_microphone_is_heard_beside_the_pickup_from_the_same_pluck_on(self):
        dark = soundfile.read(self.made / "Samples/Dark/M C3 1.flac")[0]
        pitch = plucked.hertz(48)
        self.assertGreater(level_of(dark, 14 * pitch, 0.02, 0.2), level_of(dark, pitch, 0.02, 0.2) - 75)  # Which only the microphone has
        self.assertAlmostEqual(np.argmax(np.abs(dark) > 0.25 * np.abs(dark).max()) / RATE, 0.004, delta=0.0015)

    def test_the_check_finds_what_is_wrong_with_what_plays_at_once(self):
        text = (self.folder / "Chords.sfz").read_text(encoding="utf-8")
        right = next(line for line in text.split("\n") if "pan=100" in line)
        self.found(self.replaced("Chords.sfz", right + "\n", ""), "needs two recordings, one on each side")
        self.found(self.replaced("Chords.sfz", right, f"{right}\n{right}"), "more than one recording")
        self.found(self.replaced("Chords.sfz", "pan=100", "pan=-100"), "needs two recordings, one on each side")
        self.found(self.replaced("Chords.sfz", "pan=100", "pan=50"), "plays on another side")
        self.found(self.replaced("Six.sfz", "seq_length=3", "seq_length=2"), "takes 3 turns")
        self.found(self.replaced("Six.sfz", "sample=P E3 1.flac", "sample=P E3 2.flac"), "which recipe.json doesn't make")

    def test_the_check_finds_a_release_that_isnt_named(self):
        self.found(self.replaced("README.txt", "strings-v1", "strings"), "must name someone/sounds and its release strings-v1")
        self.found(self.replaced("recipe.json", "/releases/tag/strings-v1", "/releases"), "must be a release")
        self.found(self.replaced("recipe.json", self.recipe["instruments"][0]["source"]["zip"], "abc"), "SHA-256 of the zip")

    def test_the_same_recipe_makes_the_same_files(self):
        before = {path: path.read_bytes() for path in self.made.rglob("*") if path.is_file()}
        self.run_make()
        self.assertEqual(before, {path: path.read_bytes() for path in self.made.rglob("*") if path.is_file()})


class KitPacks(SmallPack):
    """A pack of drum kits."""
    recipe, files = KITS, "Small Kit.sfz and Percussion.sfz"
    keys = ("Small Kit.sfz\n-------------\n\n  C1   24  Roll       F#2  42  Closed Hat\n  D2   38  Snare      G2   43  Tom\n  F2   41  Tom        A#2  46  Open Hat\n\n"
            "Percussion.sfz\n--------------\n\n  D2   38  Conga      A#5  82  Shaker\n  D#4  63  Conga\n")
    pitches = {"Tom": 120, "Snare": 220, "Open Hat": 5000, "Closed Hat": 6000, "Roll": 200, "Conga": 260, "Shaker": 7000}

    @classmethod
    def record(cls):
        for hit in cls.pack.recordings():
            one = cls.pack.drum(hit)
            sound = drum(cls.pitches[one["name"]] * (1 + 0.01 * hit.take), 1.4, 5 if "roll" in one else 50, before=0.02)
            sound *= gain(6 * (hit.strength + 1 - len(one.get("strengths", [""]))))
            for file in make.places(cls.pack, cls.sources, hit):
                far = file.stem.endswith("_Far")
                cls.write_recording(file, -both(np.concatenate([np.zeros(samples(0.004)), sound])) if far else sound)

    def played(self, name="Small Kit.sfz"):
        """A kit's regions, each with the drum that its recording is of and that recording."""
        files = {self.pack.file(hit): self.pack.drum(hit) for hit in self.pack.recordings()}
        for region in check.regions((self.made / name).read_text(encoding="utf-8")):
            file = region["default_path"] + region["sample"]
            yield region, files[file], soundfile.read(self.made / file, always_2d=True)[0]

    def test_a_drum_that_repeats_plays_another_hit_at_each_turn(self):
        hit = instruments.Hit
        self.assertEqual(self.pack.turns(0, 0), [[hit(0, 0, 0, 1), hit(0, 0, 1, 1)], [hit(0, 0, 0, 2), hit(0, 0, 1, 2)]])
        self.assertEqual(self.pack.turns(0, 1), [[hit(0, 1, 0, 1), hit(0, 1, 2, 1)], [hit(0, 1, 1, 1), hit(0, 1, 3, 1)]])
        self.assertEqual(self.pack.turns(0, 2), [[hit(0, 2, 0, 1)], [hit(0, 2, 0, 2)]])
        self.assertEqual(self.pack.turns(0, 3), [[hit(0, 3, 0, 1)]])

    def test_a_kit_plays_another_ones_drums_on_the_keys_that_its_own_leave(self):
        self.assertEqual([(kit, drum, list(keys)) for kit, drum, keys in self.pack.on_keys(0)],
                         [(0, 0, ["41", "43"]), (0, 1, ["38"]), (0, 2, ["46"]), (0, 3, ["42"]), (0, 4, ["24"]), (1, 0, ["63"]), (1, 1, ["82"])])
        self.assertEqual([(kit, drum, list(keys)) for kit, drum, keys in self.pack.on_keys(1)], [(1, 0, ["38", "63"]), (1, 1, ["82"])])
        self.assertEqual([[source["title"] for source in self.pack.used(kit)] for kit in (0, 1)], [["Drums", "Hand Drums"], ["Hand Drums"]])
        self.assertEqual({region["key"]: one["name"] for region, one, _ in self.played()}, {24: "Roll", 38: "Snare", 41: "Tom", 42: "Closed Hat", 43: "Tom", 46: "Open Hat", 63: "Conga", 82: "Shaker"})

    def test_a_hit_is_found_where_its_source_has_it_with_each_microphone(self):
        hit = instruments.Hit(0, 0, 1, 2)
        self.assertEqual(self.pack.file(hit), "Samples/Small Kit/Tom 2 2.flac")
        self.assertEqual(self.pack.taken(hit), ["near/tom_hard_2.wav", "distant/tom_hard_2_Far.wav"])
        self.assertEqual(self.pack.address(hit, self.pack.taken(hit)[1]), f"https://example.com/someone/sounds/{COMMIT}/drums/distant/tom_hard_2_Far.wav")
        self.assertEqual(make.places(self.pack, Path("there"), hit)[0], Path("there/drums/near/tom_hard_2.wav"))
        self.assertEqual([self.pack.file(instruments.Hit(*one)) for one in ((0, 1, 2, 1), (0, 2, 0, 2), (0, 3, 0, 1), (1, 1, 0, 3))],
                         ["Samples/Small Kit/Snare 3.flac", "Samples/Small Kit/Open Hat 2.flac", "Samples/Small Kit/Closed Hat.flac", "Samples/Percussion/Shaker 3.flac"])
        self.assertEqual(self.pack.sources(instruments.Hit(1, 0, 1, 1))[0]["url"], f"https://example.com/someone/sounds/blob/{COMMIT}/conga%20f.wav")

    def test_a_recipe_that_says_something_wrong_is_refused(self):
        kit = lambda **words: lambda recipe: recipe["kits"][0].update(words)
        mix = lambda name, **words: lambda recipe: recipe["kits"][0]["mixes"].setdefault(name, {}).update(words)
        one = lambda number, **words: lambda recipe: recipe["kits"][0]["drums"][number].update(words)
        self.refused(kit(reverb=3), "reverb")
        self.refused(kit(channels=3), "1 or 2 channels")
        self.refused(kit(folder="Percussion"), "is the folder of two of them")
        self.refused(kit(**{"with": "Hands.sfz"}), "isn't another kit")
        self.refused(lambda recipe: recipe["kits"][1].update({"with": "Small Kit.sfz"}), "or is played with one itself")
        self.refused(lambda recipe: recipe["kits"][0].pop("room"), "the kit has no \"room\"")
        self.refused(mix("hat", source="cymbals"), "isn't one of the sources")
        self.refused(mix("hat", microphones={"under": {"level": 0}}), "isn't one of the source's microphones")
        self.refused(mix("hat", crushed=12), "a list of 2 numbers")
        self.refused(mix("bell", source="drums", microphones={"near": {"level": 0}}, under=40), "no drum is heard through its mix \"bell\"")
        self.refused(lambda recipe: recipe["sources"]["hands"]["microphones"].update(one="one"), "the source's two names for it")
        self.refused(one(0, mix="bell"), "has no mix called")
        self.refused(one(0, take="{place}/tom_{strength}{named}.wav"), "{take} if there are")
        self.refused(one(3, take="{place}/closed{strength}{named}.wav"), "{strength} in it if there are")
        self.refused(one(1, turns=5), "each turn needs one")
        self.refused(one(0, turns=2), "each turn needs one")
        self.refused(one(0, keys={"C2": {}}), "isn't a MIDI key's number")
        self.refused(one(0, keys={"38": {}}), "is the key of two of them")
        self.refused(one(0, name="Snare"), "is the name of two of them")
        self.refused(one(4, roll={"start": 1.0}), "roll")
        self.refused(lambda recipe: recipe["kits"][0]["drums"][0].pop("loudness"), "loudness")

    def test_a_pack_that_was_made_passes_its_check(self):
        self.assertEqual(check.problems(self.folder, self.made)[1], [])

    def test_every_hit_is_as_loud_as_the_recipe_says_whichever_plays(self):
        for region, one, sound in [*self.played(), *self.played("Percussion.sfz")]:
            self.assertEqual(sound.shape[1], 1 if one["name"] in ("Conga", "Shaker") else 2)
            if region["key"] != 43:  # Which is a decibel quieter
                heard = (both(sound[:, 0]) if sound.shape[1] == 1 else sound) * gain(region["volume"] - make.SONG)  # As a new song plays it
                self.assertAlmostEqual(loudest(heard), one["loudness"], delta=0.1)
                self.assertLess(float(decibels(peaks(sound).max())), -0.9)

    def test_a_velocity_plays_the_hit_that_was_as_loud(self):
        """However much a tape has made its strengths alike."""
        spans = {(region["key"], region["seq_position"], region["sample"]): (region["lovel"], region["hivel"]) for region, one, _ in self.played() if one["name"] in ("Tom", "Snare")}
        between = lambda *under: int((hits.velocity(under[0], 95) + hits.velocity(under[1], 95)) / 2)
        self.assertEqual({key: spans[key] for key in spans if key[0] == 41 and key[1] == 2},
                         {(41, 2, "Small Kit/Tom 1 2.flac"): (1, between(6, 0)), (41, 2, "Small Kit/Tom 2 2.flac"): (between(6, 0) + 1, 127)})
        self.assertEqual({key: spans[key] for key in spans if key[0] == 38 and key[1] == 1},
                         {(38, 1, "Small Kit/Snare 1.flac"): (1, between(18, 6)), (38, 1, "Small Kit/Snare 3.flac"): (between(18, 6) + 1, 127)})

    def test_a_kit_says_how_each_key_plays(self):
        regions = {region["key"]: region for region, *_ in self.played()}
        self.assertEqual((regions[41]["pitch_keycenter"], regions[41]["pan"]), (44, -30))
        self.assertEqual((regions[43].get("pitch_keycenter", 43), regions[43]["tune"]), (43, 50))
        self.assertEqual([(regions[key].get("group"), regions[key].get("off_by")) for key in (42, 46, 38)], [(1, 1), (None, 1), (None, None)])
        self.assertEqual([regions[key]["loop_mode"] for key in (38, 24)], ["one_shot", "loop_continuous"])
        self.assertEqual((regions[24]["loop_start"], regions[24]["loop_end"], regions[24]["ampeg_release"]), (samples(0.4), samples(0.9) - 1, 0.15))

    def test_a_hit_starts_at_once_and_what_grows_is_let_in_slowly(self):
        early = {one["name"]: np.abs(sound[: samples(0.01)]).max() / np.abs(sound[: samples(0.2)]).max() for _, one, sound in self.played()}
        self.assertGreater(early["Tom"], 0.5)
        self.assertLess(early["Roll"], 0.3)

    def test_the_check_finds_what_is_wrong_with_an_sfz_file(self):
        text = (self.folder / "Small Kit.sfz").read_text(encoding="utf-8")
        line = lambda what: next(line for line in text.split("\n") if line.startswith("<region>") and what in line)
        self.found(self.replaced("Small Kit.sfz", line("Tom 2 1") + "\n", ""), "nothing plays key 41 at velocity")
        self.found(self.replaced("Small Kit.sfz", line("Tom 2 1"), f"{line('Tom 2 1')}\n{line('Tom 2 1')}"), "more than one hit plays key 41")
        self.found(self.replaced("Small Kit.sfz", "sample=Small Kit/Tom 1 1.flac", "sample=Small Kit/Snare 1.flac"), "which recipe.json doesn't say")
        self.found(self.replaced("Small Kit.sfz", "sample=Small Kit/Tom 1 1.flac", "sample=Small Kit/Tom 1 2.flac"), "on another turn than its own")
        self.found(self.replaced("Small Kit.sfz", "pitch_keycenter=44", "pitch_keycenter=43"), "at another pitch")
        self.found(self.replaced("Small Kit.sfz", "off_by=1 ", ""), "cuts off others")
        self.found(self.replaced("Small Kit.sfz", "loop_mode=loop_continuous ", ""), "must go round")
        self.found(self.replaced("Small Kit.sfz", "loop_mode=one_shot", "loop_mode=no_loop"), "must ring to its end")
        self.found(self.replaced("Small Kit.sfz", "key=63", "key=38"), "key 38 plays")  # The kit's own drum has it
        self.found(self.replaced("Percussion.sfz", "key=82", "key=83"), "key 83 plays")

    def test_the_check_finds_a_list_of_keys_that_isnt_the_kits(self):
        self.found(self.replaced("README.txt", "42  Closed Hat", "42  Open Hat"), 'under "Small Kit.sfz", lists key 42 as "Open Hat", which plays Closed Hat')
        self.found(self.replaced("README.txt", "  D2   38  Snare ", "                 "), 'under "Small Kit.sfz", lists key 38 as "nothing", which plays Snare')
        self.found(self.replaced("README.txt", "A#5  82  Shaker", "A#5  82  Shaker    B5   83  Bells"), 'under "Percussion.sfz", lists key 83 as "Bells", which plays nothing')
        self.found(self.replaced("README.txt", "Percussion.sfz\n--------------", "Percussion.sfz"), 'under "Percussion.sfz", lists key 38 as "nothing"')

    def test_the_check_finds_a_source_that_isnt_pinned_or_named(self):
        self.found(self.replaced("recipe.json", f"sounds/blob/{COMMIT}/\"", "sounds/blob/main/\""), "at one of its commits")
        self.found(self.replaced("LICENSE.txt", COMMIT, "a commit"), f"must name someone/sounds and its commit {COMMIT}")

    def test_the_same_recipe_makes_the_same_files(self):
        before = {path: path.read_bytes() for path in self.made.rglob("*") if path.is_file()}
        self.run_make()
        self.assertEqual(before, {path: path.read_bytes() for path in self.made.rglob("*") if path.is_file()})


if __name__ == "__main__":
    unittest.main()
