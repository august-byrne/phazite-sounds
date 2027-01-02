# SPDX-License-Identifier: CC0-1.0
"""Tests of release.py, which need neither GitHub nor a download, and release nothing: python tools/test_release.py"""
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import release

COMMIT = "0123456789abcdef0123456789abcdef01234567"


class Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        away = mock.patch.dict(os.environ)  # On GitHub a problem would show on the page of the tests' run
        away.start()
        self.addCleanup(away.stop)
        os.environ.pop("GITHUB_ACTIONS", None)

    def stopped(self, doing, *words):
        """What a command says as it stops."""
        with self.assertRaises(SystemExit) as stopped:
            doing(*words)
        return str(stopped.exception)


class Packs(Tests):
    def test_every_release_has_a_tag_and_a_file_of_its_own(self):
        releases = [release.Release(folder) for folder in release.every()]
        for what in ("tag", "file", "title"):
            self.assertEqual(len({getattr(one, what) for one in releases}), len(releases), what)
        for one in releases:
            self.assertRegex(one.tag, r"^[a-z]+(-[a-z]+)*-v[1-9]\d*$")
            self.assertRegex(one.file, r"^Phazite(-[A-Za-z]+)+-[1-9]\d*\.zip$")  # GitHub changes a file's name that has a space in it

    def test_packs_are_chosen_by_their_folders(self):
        self.assertEqual(release.chosen("all"), release.every())
        self.assertEqual(release.chosen("styles/trap, basses/ basses"), ["basses", "styles/trap"])
        self.assertIn("styles/polka", self.stopped(release.chosen, "basses styles/polka"))
        self.assertIn("Name", self.stopped(release.chosen, " "))

    def test_the_instruments_that_a_pack_plays_are_made_too(self):
        told = release.plan(["shared/textures", "styles/trap"])
        self.assertEqual([one["folder"] for one in told["instruments"]], ["guitars"])
        self.assertEqual([(one["folder"], one["name"], one["short"], one["plays"]) for one in told["sounds"]],
                         [("shared/textures", "Phazite Textures", "textures", False), ("styles/trap", "Phazite Trap", "trap", True)])
        self.assertEqual(told["asked"], "shared/textures styles/trap")  # Alone: the guitars aren't released with them
        self.assertEqual(release.plan(["basses"])["sounds"], [])


class Zips(Tests):
    FILES = {"Samples/Low/B 2.flac": b"fLaC two", "Samples/Low/B 10.flac": b"fLaC ten", "README.txt": b"Words. " * 90, "Electric Bass.sfz": b"<region>\n" * 90}

    def made(self, place, names, **other):
        """A pack that was made, whose files were written in this order."""
        bass = release.Release("basses")
        pack = self.folder / place / bass.name
        files = {**self.FILES, "sources.json": json.dumps({"pack": bass.name, "version": bass.version, "date": bass.date, **other}).encode()}
        for number, name in enumerate(names(files)):
            (pack / name).parent.mkdir(parents=True, exist_ok=True)
            (pack / name).write_bytes(files[name])
            os.utime(pack / name, (1e9 + 1e6 * number, 1e9 + 1e6 * number))
        return self.folder / place

    def test_the_same_pack_makes_the_same_zip(self):
        bass = release.Release("basses")
        one, number = release.zipped(bass, self.made("one", sorted), self.folder / "first")
        (again := self.made("two", lambda files: sorted(files, reverse=True))).joinpath(bass.name, ".DS_Store").write_bytes(b"A Mac was here")
        two, _ = release.zipped(bass, again, self.folder / "second")
        self.assertEqual((one.name, number), ("Phazite-Basses-1.zip", 5))
        self.assertEqual(one.read_bytes(), two.read_bytes())

    def test_a_zip_holds_the_pack_in_a_folder_with_its_name(self):
        bass = release.Release("basses")
        file, _ = release.zipped(bass, self.made("one", sorted), self.folder)
        with zipfile.ZipFile(file) as archive:
            self.assertIsNone(archive.testzip())
            entries = {entry.filename.removeprefix("Phazite Basses/"): entry for entry in archive.infolist()}
            self.assertEqual(sorted(entries), sorted([*self.FILES, "sources.json"]))
            for name, entry in entries.items():
                self.assertEqual(entry.date_time, (*(int(part) for part in bass.date.split("-")), 12, 0, 0))
                self.assertEqual(entry.external_attr >> 16, 0o100644)  # A plain file: Phazite refuses a link
                self.assertEqual(entry.compress_type, zipfile.ZIP_STORED if name.endswith(".flac") else zipfile.ZIP_DEFLATED)
                self.assertEqual(archive.read(entry), self.FILES.get(name, archive.read(entry)))

    def test_a_pack_that_was_made_from_another_recipe_is_refused(self):
        bass = release.Release("basses")
        self.assertIn("make the pack again", self.stopped(release.zipped, bass, self.made("old", sorted, version=99), self.folder))
        self.assertIn("make the pack first", self.stopped(release.zipped, bass, self.folder / "nowhere", self.folder))


class Pages(Tests):
    def test_wrapped_lines_flow(self):
        text = ["Two basses, each", "a file:", "", "  - One.sfz: a bass", "    with five strings.", "  - Two.sfz", "", "", "And", "more."]
        self.assertEqual(release.flowed(text), "Two basses, each a file:\n\n- One.sfz: a bass with five strings.\n- Two.sfz\n\nAnd more.")
        self.assertEqual(release.flowed(["Files:", "  - One.sfz", "  - Two.sfz"]), "Files:\n\n- One.sfz\n- Two.sfz")

    def test_a_list_of_folders_becomes_a_table(self):
        text = ["  Drums      kicks and", "             hats", "  Door Bells  bells", "", "The styles: House."]
        self.assertEqual(release.table(text), "| Folder | What is in it |\n|---|---|\n| Drums | kicks and hats |\n| Door Bells | bells |")

    def test_every_packs_page_says_what_is_in_it(self):
        for folder in release.every():
            with self.subTest(folder):
                one, file = release.Release(folder), self.folder / "pack.zip"
                file.write_bytes(b"1234" * 300)
                page = release.page(one, file)
                about, _, rest = page.partition("- **In Phazite:**")
                self.assertTrue(about.startswith(f"**{one.title}**: "))
                self.assertIn(f"/blob/{one.tag}/{folder}/LICENSE.txt", rest)
                self.assertTrue(rest.endswith(f"`{one.file}`: 1,200 bytes, SHA-256 `{release.digest(file)}`.\n"))
                if one.plays_notes:
                    told = [path.name for path in (release.REPOSITORY / folder).glob("*.sfz")]
                else:
                    places = json.loads((release.REPOSITORY / folder / "recipes.json").read_text(encoding="utf-8"))["pack"]["folders"]
                    told = {f"\n| {place if '/' in place and folder.startswith('shared') else place.partition('/')[0]} | " for place in places}
                for name in told:
                    self.assertIn(name, about)
                words = re.sub(r"^\*\*.*?\*\*|^\|.*?\||\|$|^- ", "", about, flags=re.M)
                self.assertNotRegex(words.replace("---|", ""), r"[|<>*_`@\\]")  # Nothing that a page would read as more than text


class GitHub:
    """Stands in for GitHub and its command line: it has releases and tags, and does what release.py asks of them. It may
    lose a release's file, and its list may lag behind what it was asked for."""

    def __init__(self, *releases, tags=(), loses="", lags=0):
        self.releases, self.tags, self.loses, self.lags, self.asked = list(releases), list(tags), loses, lags, []

    def __call__(self, *words):
        if words[0] == "api":
            late = bool(self.asked) and self.lags > 0
            self.lags -= late
            return "\n".join(self.tags if "/tags?" in words[2] else map(json.dumps, self.releases[: -1 if late else None])) + "\n"
        _, what, tag, file, *options = words
        self.asked.append((what, tag))
        asset = {"name": Path(file).name, "size": Path(file).stat().st_size, "digest": f"sha256:{release.digest(file)}", "state": "uploaded"}
        if what == "create":
            told = {name: options[options.index(name) + 1] for name in ("--target", "--title", "--notes-file")}
            assert "--draft" in options and told["--target"] == COMMIT
            self.releases.append(draft(tag, Path(told["--notes-file"]).read_text(encoding="utf-8"), [] if tag == self.loses else [asset], name=told["--title"]))
        else:
            assert "--clobber" in options
            next(one for one in self.releases if one["tag_name"] == tag)["assets"] = [asset]
        return ""


def draft(tag, body="", assets=(), **other):
    return {"tag_name": tag, "draft": True, "body": body, "assets": list(assets), "html_url": f"https://github.com/drafts/{tag}", **other}


class Drafts(Tests):
    def drafted(self, github, folders=("basses", "styles/house")):
        releases = [release.Release(folder) for folder in folders]
        for one in releases:
            (self.folder / one.file).write_bytes(one.file.encode() * 9)
        with mock.patch.object(release, "gh", github), mock.patch.object(release.time, "sleep") as self.sleep, contextlib.redirect_stdout(io.StringIO()):
            return [(one.tag, address) for one, address in release.draft(releases, self.folder, COMMIT)]

    def test_each_pack_gets_a_draft_with_its_zip_and_its_page(self):
        github = GitHub({**draft("v1"), "draft": False}, tags=["v1"])
        self.assertEqual(self.drafted(github), [("basses-v1", "https://github.com/drafts/basses-v1"), ("house-v1", "https://github.com/drafts/house-v1")])
        self.assertEqual(github.asked, [("create", "basses-v1"), ("create", "house-v1")])
        house = github.releases[-1]
        self.assertEqual((house["name"], house["assets"][0]["name"]), ("Phazite House 1", "Phazite-House-1.zip"))
        self.assertEqual(house["body"], release.page(release.Release("styles/house"), self.folder / "Phazite-House-1.zip"))

    def test_a_release_that_is_out_is_left_alone_and_so_is_everything_else(self):
        github = GitHub({**draft("house-v1"), "draft": False}, tags=["house-v1"])
        self.assertIn("Phazite House 1 is out already", self.stopped(self.drafted, github))
        self.assertEqual(github.asked, [])

    def test_a_run_that_was_cut_off_goes_on_where_it_was(self):
        self.drafted(begun := GitHub())
        house = begun.releases[-1]
        github = GitHub(draft("house-v1", "My own words. " + house["body"]))  # Its file never came
        self.drafted(github)
        self.assertEqual(github.asked, [("create", "basses-v1"), ("upload", "house-v1")])
        self.assertTrue(github.releases[0]["body"].startswith("My own words."))
        self.assertEqual(github.releases[0]["assets"], house["assets"])

    def test_a_draft_of_another_file_is_never_replaced(self):
        github = GitHub(draft("house-v1", "SHA-256 `0000`"))
        self.assertIn("There is a draft of Phazite House 1 already", self.stopped(self.drafted, github))
        self.assertEqual(github.asked, [])

    def test_a_tag_that_somebody_made_is_not_taken_for_a_release(self):
        github = GitHub(tags=["v1", "basses-v1"])
        self.assertIn("There is a tag basses-v1 already", self.stopped(self.drafted, github))
        self.assertEqual(github.asked, [])

    def test_a_draft_whose_file_is_missing_is_told(self):
        said = self.stopped(self.drafted, GitHub(loses="house-v1"))
        self.assertIn("The draft of Phazite House 1 isn't whole", said)
        self.assertNotIn("Basses", said)

    def test_a_draft_that_the_list_shows_later_is_waited_for(self):
        self.assertEqual([tag for tag, _ in self.drafted(GitHub(lags=2))], ["basses-v1", "house-v1"])
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [0, 10, 30])

    def test_every_zip_must_be_there(self):
        with mock.patch.object(release, "gh", GitHub()):
            self.assertIn("Phazite-House-1.zip", self.stopped(release.draft, [release.Release("styles/house")], self.folder, COMMIT))


if __name__ == "__main__":
    unittest.main()
