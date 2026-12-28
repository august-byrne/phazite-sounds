# SPDX-License-Identifier: CC0-1.0
"""Tests of the tools that make packs, which need no download: python tools/packs/test_tools.py"""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile

import audio
import recipes
import render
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

    def test_the_lows_are_in_the_middle(self):
        one_side = sine(50) * [1.0, 0.0]
        left, right = np.sqrt((audio.low_in_the_middle(one_side)[RATE:] ** 2).mean(axis=0))
        self.assertLess(abs(audio.decibels(left / right)), 4)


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
        self.assertEqual(recipes.score("C4:8! E4+G4:4? -:4 |", 1, "here"), [(0, 8, [60], 1.0), (8, 4, [64, 67], 0.35)])
        for wrong in ("C4:8 |", "C4:12 E4:8", "H4:16"):
            self.assertRaises(recipes.Mistake, recipes.score, wrong, 1, "here")

    def test_a_drum_line_repeats_and_rolls(self):
        self.assertEqual(recipes.strokes("X... r...", 1, "here"), [(0, 1.0), (4, 0.55), (4.5, 0.45), (8, 1.0), (12, 0.55), (12.5, 0.45)])
        self.assertRaises(recipes.Mistake, recipes.strokes, "X.X", 1, "here")


class Packs(unittest.TestCase):
    """render.py, with a small pack of its own: a click and a tone, a quarter tone flat, stand in for recordings."""

    RECIPES = {
        "about": "A pack for the tests.",
        "pack": {"name": "Test", "word": "Test", "version": 1, "date": "2026-12-28",
                 "folders": {"Drums": -16, "Textures": -24, "Loops/Drums": -18, "Loops/Bass": -20}},
        "collections": {"here": {"title": "Made here", "author": "The tests", "url": "https://example.com/a/", "download": "https://example.com/b/", "licenceEvidence": "CC0"}},
        "halls": {"room": {"seconds": 0.5}},
        "kits": {"click": {"hard": ["here:click.wav"]}},
        "instruments": {"tone": {"take": "here:tone {note}.wav", "notes": "A3", "loud": 1}},
        "sounds": [
            {"file": "Drums/Thump", "about": "a made drum", "layers": [{"thump": [120, 50], "seconds": 0.5}, {"noise": 3, "seconds": 0.2, "level": -9, "hall": "room"}]},
            {"file": "Textures/Hum D", "about": "a made drone", "loop": 2, "cross": 0.5, "layers": [{"saws": "D2 A2", "seconds": 3}]},
            {"file": "Textures/Hiss", "about": "a made hiss", "loop": 2, "cross": 0.5, "apart": [1, 0.6], "layers": [{"noise": 3, "seconds": 3}]},
        ],
        "beats": [{"name": "Even", "bpm": 120, "bars": 2, "about": "a click", "lines": [{"kit": "click", "hits": "X..."}], "fill": [{"kit": "click", "hits": "X.X.X.X.X.X.X.X."}]}],
        "sets": [{"name": "Even", "bpm": 120, "key": "D", "bars": 1, "about": "a tone", "parts": {"Bass": {"voices": [{"notes": "D4:16 |", "with": [{"play": "tone"}]}]}}}],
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

    def test_an_instrument_plays_in_tune(self):
        self.assertAlmostEqual(strongest(self.made["Loops/Bass/Test Even Bass 120 BPM D"]), 440 * 2 ** (-7 / 12), delta=0.6)

    def test_midi_files_hold_the_notes(self):
        file = Path(self.place.name) / "part.mid"
        render.write_midi(file, self.renderer.pack, next(sound for sound in self.renderer.pack.sounds if sound["kind"] == "part"))
        data = file.read_bytes()
        self.assertEqual(data[:14], b"MThd\0\0\0\6\0\0\0\1\1\xe0")
        self.assertIn(b"\xff\x51\x03" + (500000).to_bytes(3, "big"), data)  # 120 BPM
        self.assertIn(bytes([0x90, 62]), data)
        self.assertTrue(data.endswith(b"\xff\x2f\0"))

    def test_a_recipe_with_a_misspelt_word_is_refused(self):
        wrong = json.loads(json.dumps(self.RECIPES))
        wrong["sounds"][0]["layers"][0]["pich"] = 3
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "recipes.json").write_text(json.dumps(wrong), encoding="utf-8")
            with self.assertRaisesRegex(recipes.Mistake, "pich"):
                recipes.Pack(folder)


if __name__ == "__main__":
    unittest.main()
