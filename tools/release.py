# SPDX-License-Identifier: CC0-1.0
"""Makes the releases of the packs in basses/, drum-kits/, guitars/, shared/ and styles/. GitHub runs it
(.github/workflows/make-packs.yml), and all but its last command work on any computer, with Python alone:

    python tools/release.py plan "<packs' folders>"              which packs that job makes: the ones named, or "all"
    python tools/release.py zip <a pack's folder> <made> <out>   the release's file, such as <out>/Phazite-House-1.zip,
                                                                 from the folder <made>/Phazite House
    python tools/release.py page <a pack's folder> <out>         the release's page, with that file's size and SHA-256
    python tools/release.py draft "<packs' folders>" <out>       a draft of each release, on GitHub (with its command
                                                                 line, gh, signed in)

A draft is seen by the repository's owner alone. Once they publish it, it gets its tag, on the commit that the pack was
made from: the name of the pack's folder and the pack's version, as in house-v1.

A release's file is never replaced: Phazite pins its SHA-256. A pack that changes gets a new version, and this makes no
draft of a version that is out.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.append(str(REPOSITORY / "tools" / "packs"))
import recipes  # noqa: E402 (tools/packs/recipes.py)

GITHUB = "august-byrne/phazite-sounds"
INSTRUMENTS = ("basses", "drum-kits", "guitars")  # Phazite Grand Piano, in piano/, is made in a way of its own


class Release:
    """The release of a pack, by the pack's folder."""

    def __init__(self, folder):
        self.folder, self.plays_notes = folder, folder in INSTRUMENTS
        recipe = json.loads((REPOSITORY / folder / ("recipe.json" if self.plays_notes else "recipes.json")).read_text(encoding="utf-8"))
        self.name, self.version, self.date = (recipe["pack"][word] for word in ("name", "version", "date"))
        self.title, self.short = f"{self.name} {self.version}", folder.rpartition("/")[2]
        self.tag, self.file = f"{self.short}-v{self.version}", self.title.replace(" ", "-") + ".zip"


def every():
    """Every pack's folder, the instruments first, as other packs play them."""
    sounds = [path.parent.relative_to(REPOSITORY).as_posix() for place in ("shared", "styles") for path in (REPOSITORY / place).glob("*/recipes.json")]
    return [*INSTRUMENTS, *sorted(sounds)]


def stop(*problems):
    """Ends with what is wrong, which GitHub shows on its run's page too."""
    if os.environ.get("GITHUB_ACTIONS"):
        for problem in problems:
            print(f"::error title=Release::{problem}", flush=True)
        sys.exit(1)
    sys.exit("\n".join(problems))


def chosen(words):
    """The packs' folders that a text names, each once and in the order of every()."""
    named = {word.strip("/") for word in re.split(r"[\s,]+", words) if word}
    if not named:
        stop("Name the packs' folders, or say all.")
    if unknown := sorted(named - {"all", *every()}):
        stop(f"There is no pack in {' or '.join(unknown)}. The packs are in {', '.join(every())}.")
    return [folder for folder in every() if folder in named or "all" in named]


# What the job does ----------------------------------------------------------------------------------------------------


def plan(folders):
    """The job's outputs: the instrument packs that it makes, which other packs may only play, the packs of sounds, and the
    ones that were asked for."""
    plays = {folder: [pack.folder.name for pack in recipes.Pack(REPOSITORY / folder).packs.values()] for folder in folders if folder not in INSTRUMENTS}
    needed = [folder for folder in INSTRUMENTS if folder in folders or any(folder in played for played in plays.values())]

    def told(folder):
        release = Release(folder)
        return {"folder": folder, "name": release.name, "short": release.short}

    return {"instruments": [told(folder) for folder in needed],
            "sounds": [{**told(folder), "plays": bool(played)} for folder, played in plays.items()],
            "asked": " ".join(folders)}


def digest(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def zipped(release, made, out):
    """The release's file: every file of the pack but hidden ones, in a folder that has the pack's name, in a fixed order and
    with the pack's date, so that the same pack always makes the same zip. FLAC is stored as it is, since it doesn't get any
    smaller."""
    pack, file = Path(made) / release.name, Path(out) / release.file
    try:
        listed = json.loads((pack / "sources.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        stop(f"{pack}: make the pack first: {error}")
    if (listed["pack"], listed["version"], listed["date"]) != (release.name, release.version, release.date):
        stop(f"{pack} isn't {release.title} of {release.date}: make the pack again.")
    file.parent.mkdir(parents=True, exist_ok=True)
    day = tuple(int(part) for part in release.date.split("-"))
    paths = sorted((path.relative_to(pack).as_posix(), path) for path in pack.rglob("*") if path.is_file() and not path.name.startswith("."))
    with zipfile.ZipFile(file, "w") as archive:
        for name, path in paths:
            entry = zipfile.ZipInfo(f"{release.name}/{name}", (*day, 12, 0, 0))
            entry.create_system, entry.external_attr = 3, 0o100644 << 16  # A plain file, whichever computer makes the zip
            entry.compress_type = zipfile.ZIP_STORED if path.suffix == ".flac" else zipfile.ZIP_DEFLATED
            archive.writestr(entry, path.read_bytes(), compresslevel=9)
    return file, len(paths)


# A release's page -----------------------------------------------------------------------------------------------------


def parts(text):
    """A README.txt's parts: under each headline, its lines."""
    found, told, lines = {}, [], text.splitlines()
    for line, under in zip(lines, [*lines[1:], ""]):
        if under and not under.strip("=-"):
            told = found[line] = []
        elif not line or line.strip("=-"):
            told.append(line)
    return found


def flowed(lines):
    """Wrapped lines as Markdown, a line for each paragraph and for each point of a list."""
    told, open_ = [], False
    for line in lines:
        point = re.match(r"  - (.+)", line)
        if point:
            told += [""] if told and not told[-1].startswith("- ") and told[-1] else []
            told.append(f"- {point[1]}")
        elif line and open_:
            told[-1] += " " + line.strip()
        elif line:
            told += [""] if told and told[-1] else []
            told.append(line.strip())
        open_ = bool(line)
        if not line and told and told[-1]:
            told.append("")
    return "\n".join(told).strip()


def table(lines):
    """A README.txt's list of a pack's folders, as Markdown's table."""
    rows = []
    for line in lines:
        if row := re.match(r"  (\S+(?: \S+)*) {2,}(\S.*)", line):
            rows.append([row[1], row[2]])
        elif rows and re.match(r" {4,}\S", line):
            rows[-1][1] += " " + line.strip()
        elif line:
            break
    return "\n".join(["| Folder | What is in it |", "|---|---|", *(f"| {folder} | {what} |" for folder, what in rows)])


def page(release, file):
    """What a release's page says: what the pack is, in the words of its README.txt, how to use it, and which file it is."""
    readme = parts((REPOSITORY / release.folder / "README.txt").read_text(encoding="utf-8"))
    about, address = flowed(readme[release.name]), f"https://github.com/{GITHUB}"
    lines = [f"**{release.title}**: {about[0].lower() if about[1].islower() else about[0]}{about[1:]}"]
    if "What is in it" in readme:
        lines += ["", table(readme["What is in it"])]
    lines += [
        "",
        f"- **In Phazite:** install it from **Get More Sound Packs...**, the last row under the browser's **Sounds**. Or download the zip below and unzip it, and {'drop one of its SFZ files on a Sampler' if release.plays_notes else 'add its folder to the browser, with **Add Folder...**'}.",
        f"- **Use it in anything:** all of it is in the public domain, under [CC0 1.0]({address}/blob/{release.tag}/{release.folder}/LICENSE.txt). You can use it in any song, sell what you make with it and change it, without asking or giving credit. `sources.json` in the zip says where each sound comes from.",
        f"- **How it is made:** [its recipe]({address}/tree/{release.tag}/{release.folder}) and [the tools]({address}/blob/{release.tag}/tools/{'instruments' if release.plays_notes else 'packs'}/README.md).",
        "",
        f"`{release.file}`: {file.stat().st_size:,} bytes, SHA-256 `{digest(file)}`.",
    ]
    return "\n".join(lines) + "\n"


# The drafts -----------------------------------------------------------------------------------------------------------


def gh(*words):
    """What GitHub's command line answers."""
    done = subprocess.run(["gh", *words], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise OSError(f"gh {' '.join(words[:3])}: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout


def on_github():
    """The releases that GitHub has, drafts too, by their tags: {tag: [release, ...]}."""
    found = {}
    for line in gh("api", "--paginate", f"repos/{GITHUB}/releases?per_page=100", "--jq", ".[] | tojson").splitlines():
        if line:
            one = json.loads(line)
            found.setdefault(one["tag_name"], []).append(one)
    return found


def draft(releases, out, commit):
    """Makes a draft of each release, or none if one of them can't be. Where an earlier run was cut off, it goes on with the
    draft that was made of the same file, and leaves its words as they are, which may be the owner's by now."""
    files = {release.tag: Path(out) / release.file for release in releases}
    if lacking := [str(file) for file in files.values() if not file.is_file()]:
        stop(f"Not there: {', '.join(lacking)}.")
    there, tags = on_github(), gh("api", "--paginate", f"repos/{GITHUB}/tags?per_page=100", "--jq", ".[].name").split()
    begun, problems = set(), []
    for release in releases:
        found = there.get(release.tag, [])
        if any(not one["draft"] for one in found):
            problems.append(f"{release.title} is out already, and its file never changes: raise the version in {release.folder}, and make the pack again.")
        elif release.tag in tags:
            problems.append(f"There is a tag {release.tag} already, without a release: delete it, or raise the version in {release.folder}.")
        elif len(found) == 1 and digest(files[release.tag]) in (found[0]["body"] or ""):
            begun.add(release.tag)
        elif found:
            problems.append(f"There is a draft of {release.title} already, of another file: delete it on the releases page, and run this again.")
    if problems:
        stop(*problems)
    for release in releases:
        file = files[release.tag]
        if release.tag in begun:
            gh("release", "upload", release.tag, str(file), "--repo", GITHUB, "--clobber")
        else:
            words = file.with_suffix(".md")
            words.write_text(page(release, file), encoding="utf-8", newline="\n")
            gh("release", "create", release.tag, str(file), "--repo", GITHUB, "--draft", "--target", commit, "--title", release.title, "--notes-file", str(words))
        print(f"{release.title}: {'finished' if release.tag in begun else 'drafted'}", flush=True)
    right = {release.tag: [(release.file, files[release.tag].stat().st_size, f"sha256:{digest(files[release.tag])}", "uploaded")] for release in releases}

    def whole(found):
        """Whether GitHub has one draft of a release, with the right file and no other."""
        return len(found) == 1 and found[0]["draft"] and [tuple(asset[word] for word in ("name", "size", "digest", "state")) for asset in found[0]["assets"]] == right[found[0]["tag_name"]]

    for seconds in (0, 10, 30, 60):  # Its list may lag behind what was just made
        time.sleep(seconds)
        made = on_github()
        if not (broken := [release.title for release in releases if not whole(made.get(release.tag, []))]):
            return [(release, made[release.tag][0]["html_url"]) for release in releases]
    stop(*(f"The draft of {title} isn't whole. Run this job again: it goes on with the one it began." for title in broken))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, words in (("plan", ("packs",)), ("zip", ("pack", "made", "out")), ("page", ("pack", "out")), ("draft", ("packs", "out"))):
        command = commands.add_parser(name)
        for word in words:
            command.add_argument(word)
    wanted = parser.parse_args()
    if wanted.command == "plan":
        for name, value in plan(chosen(wanted.packs)).items():
            print(f"{name}={value if isinstance(value, str) else json.dumps(value)}")
    elif wanted.command == "draft":
        commit = os.environ.get("GITHUB_SHA") or subprocess.run(["git", "-C", str(REPOSITORY), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        drafts = draft([Release(folder) for folder in chosen(wanted.packs)], wanted.out, commit)
        told = [f"- [{release.title}]({address})" for release, address in drafts]
        print("\n".join(told))
        if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(summary, "a", encoding="utf-8") as file:
                file.write("\n".join(["## Ready to publish", "", *told, "", "Nobody else sees a draft until you publish it: open it, press the pencil, and then **Publish release**. After that its file is never replaced.", ""]))
    else:
        folder = wanted.pack.strip("/")
        if folder not in every():
            stop(f"There is no pack in {folder}. The packs are in {', '.join(every())}.")
        release = Release(folder)
        if wanted.command == "zip":
            file, number = zipped(release, wanted.made, wanted.out)
            print(f"{file.name}: {number} files, {file.stat().st_size} bytes, SHA-256 {digest(file)}")
        else:
            print(page(release, Path(wanted.out) / release.file), end="")


if __name__ == "__main__":
    main()
