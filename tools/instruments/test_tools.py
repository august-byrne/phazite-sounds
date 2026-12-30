# SPDX-License-Identifier: CC0-1.0
"""Tests of the tools that make instrument packs, which need no download: python tools/instruments/test_tools.py"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile

import check
import instruments
import make
import plucked
from audio import RATE, decibels, gain, loudest, peaks, samples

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


RECIPE = {
    "about": "Two small instruments, for the tests.",
    "pack": {"name": "Small Strings", "version": 3, "date": "2026-12-30"},
    "instruments": [
        {
            "file": "Ringing.sfz", "about": "A string that rings on.", "folder": "Ringing",
            "source": {
                "title": "Strings", "author": "Someone", "url": f"https://example.com/someone/strings/blob/{COMMIT}/ringing/",
                "download": f"https://example.com/someone/strings/{COMMIT}/ringing/", "licenceEvidence": "LICENSE at that commit: the CC0 1.0 Universal legal code",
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
                "title": "More Strings", "author": "Someone else", "url": f"https://example.com/someone/strings/blob/{COMMIT}/short/",
                "download": f"https://example.com/someone/strings/{COMMIT}/short/", "licenceEvidence": "LICENSE at that commit: the CC0 1.0 Universal legal code",
            },
            "take": "{note}_{strength}_{take}.wav", "spelled": "C C# D D# E F F# G G# A A# B",
            "strengths": {"M": ["any", 1]}, "takes": 1, "notes": ["C3", "F#3"], "every": 3, "keys": ["A#2", "G3"],
            "loudness": -13, "peak": 12, "velocity": 75, "release": 0.3, "start": [0, 0.001], "rumble": 18,
            "hum": {"from": "D#3", "under": 14, "seconds": 0.3}, "processing": "the hum under it turned down",
        },
    ],
}


class Packs(unittest.TestCase):
    """instruments.py, make.py and check.py, with a small pack of strings that are made here."""

    @classmethod
    def setUpClass(cls):
        cls.place = tempfile.TemporaryDirectory()
        cls.folder, cls.sources, cls.out = (Path(cls.place.name) / name for name in ("small", "sources", "out"))
        cls.write(cls.folder, RECIPE)
        cls.pack = instruments.Pack(cls.folder)
        for recording in cls.pack.recordings():
            one = cls.pack.instruments[recording.instrument]
            pitch = plucked.hertz(recording.note) * 2 ** ((3 * recording.take - 5) / 1200)
            note = string(pitch, 5.0 if "ring" in one else 1.5, before=0.02) * gain(6 * recording.strength - 12)
            if "ring" in one:
                note *= np.clip((5.0 - np.arange(len(note)) / RATE) / 1.5, 0, 1)
            file = make.place(cls.pack, cls.sources, recording)
            file.parent.mkdir(parents=True, exist_ok=True)
            soundfile.write(file, note, RATE, subtype="PCM_24")
        cls.run_make()
        cls.made = cls.out / "Small Strings"

    @classmethod
    def tearDownClass(cls):
        cls.place.cleanup()

    @staticmethod
    def write(folder, recipe):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "recipe.json").write_text(json.dumps(recipe), encoding="utf-8")
        (folder / "README.txt").write_text(f"Small Strings\nRinging.sfz and Short.sfz, from someone/strings at commit {COMMIT}.\n", encoding="utf-8")
        (folder / "LICENSE.txt").write_text(f"The recordings are from someone/strings at commit {COMMIT}.\n\n{LEGAL_CODE}", encoding="utf-8")

    @classmethod
    def run_make(cls, *more):
        with mock.patch.object(sys, "argv", ["make.py", str(cls.folder), str(cls.sources), str(cls.out), "--jobs", "2", *more]), contextlib.redirect_stdout(io.StringIO()):
            make.main()

    def refused(self, change, about):
        """That a recipe changed in this way is refused, and that the reason tells what is wrong."""
        recipe = json.loads(json.dumps(RECIPE))
        change(recipe)
        with tempfile.TemporaryDirectory() as folder:
            self.write(Path(folder), recipe)
            with self.assertRaises(instruments.Mistake) as mistake:
                instruments.Pack(folder)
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
        self.assertEqual(self.pack.address(recording), f"https://example.com/someone/strings/{COMMIT}/ringing/ring_a2_hard_2.wav")
        sharp = instruments.Recording(1, 0, instruments.key("F#3"), 1)
        self.assertEqual(self.pack.address(sharp, "url"), f"https://example.com/someone/strings/blob/{COMMIT}/short/F%233_any_1.wav")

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
            heard = np.repeat(note, 2, axis=1) * gain(region["volume"] - make.MIDDLE)  # A sampler plays one channel on both sides at equal power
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
        file = make.place(self.pack, self.sources, self.pack.recordings()[0])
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
        self.found(self.replaced("sources.json", '"author": "Someone",\n     "url"', '"author": "No one",\n     "url"', 99), "names another recording")
        self.found(self.replaced("sources.json", '"sha256": "', '"sha256": "x'), "SHA-256")
        self.found(self.replaced("sources.json", '"version": 3', '"version": 2'), "another version")
        self.found(self.replaced("README.txt", COMMIT, "main", 9), "must name someone/strings")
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


if __name__ == "__main__":
    unittest.main()
