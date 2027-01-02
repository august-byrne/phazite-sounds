# SPDX-License-Identifier: CC0-1.0
"""Downloads the recordings that a pack's recipes use (README.md explains the recipes):

    python tools/packs/fetch.py <the pack's folder> <sources> [--jobs <how many at once>]

Each goes to <sources>/<its collection>/<its path there>, from the pinned address its collection gives. One that the
pack's sources.json already lists must be the very file that was used before: another SHA-256 is an error. A file that
is there already isn't downloaded again. Use a folder outside this repository, the same one for every pack if you like.
"""
import argparse
import concurrent.futures
import hashlib
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import recipes

TRIES = 8  # How often an address is asked before it counts as gone
BUSY = (429, 503)  # What a server answers that gets too many requests at once


def known_hashes(folder):
    """The SHA-256 of every recording that the pack's sources.json lists, by its address."""
    file = Path(folder) / "sources.json"
    if not file.is_file():
        return {}
    listed = json.loads(file.read_text(encoding="utf-8"))["sounds"]
    return {source["url"]: source["sha256"] for sound in listed for source in sound["sources"]}


def digest(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def pause(error, attempt):
    """Waits before an address is asked again: as long as its server says, where that gets too many requests at once, and
    otherwise longer from try to try."""
    busy = isinstance(error, urllib.error.HTTPError) and error.code in BUSY
    asked = str(error.headers.get("Retry-After", "")) if busy and error.headers else ""
    time.sleep(min(int(asked), 300) if asked.isdigit() else min((10 if busy else 1) * 2**attempt, 60))


def followed(address, inside):
    """The address of a file, from what a collection answers with that keeps its files in rows: `inside` says where in that
    JSON it stands (README.md, "Recipes")."""
    request = urllib.request.Request(address, headers={"User-Agent": "sound-fetch/1.0"})
    for attempt in range(TRIES):
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                found = json.load(answer)
            for key in inside.split():
                found = found[int(key) if isinstance(found, list) else key]
            return str(found)
        except (OSError, http.client.HTTPException, ValueError, LookupError, TypeError) as error:
            if attempt == TRIES - 1:
                raise OSError(f"{address}: it didn't answer with a file's address: {error}") from error
            pause(error, attempt)


def download(address, path):
    """Writes what is at an https address to a file, whole or not at all."""
    if not address.startswith("https://"):
        raise OSError(f"{address} isn't an https address")
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    request = urllib.request.Request(address, headers={"User-Agent": "sound-fetch/1.0"})
    for attempt in range(TRIES):
        try:
            with urllib.request.urlopen(request, timeout=60) as answer, open(partial, "wb") as file:
                size, promised = 0, answer.headers.get("Content-Length")
                while block := answer.read(1 << 18):
                    size += file.write(block)
            if promised and size != int(promised):
                raise OSError(f"{size} of {promised} bytes came")
            partial.replace(path)
            return
        except (OSError, http.client.HTTPException) as error:
            gone = isinstance(error, urllib.error.HTTPError) and error.code in (401, 403, 404, 410)
            if gone or attempt == TRIES - 1:
                partial.unlink(missing_ok=True)
                raise OSError(f"{address}: {error}") from error
            pause(error, attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pack", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("--jobs", type=int, default=6)
    wanted = parser.parse_args()
    try:
        pack = recipes.Pack(wanted.pack)
    except recipes.Mistake as mistake:
        sys.exit(str(mistake))
    known = known_hashes(wanted.pack)

    def fetch(take):
        """Downloads a file if it isn't there; returns what is wrong with it, or whether it is new here."""
        collection, path, _ = pack.place(take)
        file, right = wanted.sources / collection / path, known.get(pack.source(take)["url"])
        try:
            missing = not file.is_file() or bool(right and digest(file) != right)
            if missing:
                address, inside = pack.address(take), pack.collections[collection].get("inside")
                download(followed(address, inside) if inside else address, file)
            if right and digest(file) != right:
                return f"{file} isn't the file that sources.json lists: its SHA-256 is {digest(file)}, not {right}"
            return missing
        except OSError as error:
            return str(error)

    downloads = [take for take in pack.all_takes() if pack.place(take)[0] not in pack.packs]
    takes = list({pack.address(take): take for take in downloads}.values())  # Two recordings may be parts of one file
    with concurrent.futures.ThreadPoolExecutor(wanted.jobs) as workers:
        results = list(workers.map(fetch, takes))
    problems = [result for result in results if isinstance(result, str)]
    print(f"{len(takes)} files: {results.count(True)} downloaded, {results.count(False)} there already, {len(problems)} missing or wrong.")
    problems += [problem for made in pack.packs.values() if (problem := made.missing(wanted.sources))]
    if problems:
        sys.exit("\n".join(problems))


if __name__ == "__main__":
    main()
