#!/bin/sh
# SPDX-License-Identifier: CC0-1.0
# Downloads the CC0 recordings that recipes.json takes sounds from, from the addresses it names, into a folder outside the
# repository, a folder there for each collection; and the piano's source. What is there already isn't downloaded again.
# Then, from the repository's folder (README.md, "Making the pack"):
#   phazite_soundkit recipes.json <that folder> pack
# Needs curl, unzip and Perl (all in Git Bash on Windows).
set -eu

if [ $# -ne 1 ]; then
    echo "Usage: tools/download-sources.sh <a folder outside the repository>" >&2
    exit 2
fi

list=$(perl "$(dirname "$0")/list-sources.pl" "$(dirname "$0")/../recipes.json")
mkdir -p "$1"
cd "$1"

# Downloads a file to a path in this folder, once.
get() {
    if [ ! -s "$1" ]; then
        mkdir -p "$(dirname "$1")"
        curl -sSfL --retry 2 -o "$1.part" "$2"
        mv "$1.part" "$1"
        echo "$1"
    fi
}

# The archives (Virtuosity Drums is 1.2 GB), each checked by its SHA-256, and the files taken by themselves.
printf '%s\n' "$list" | while IFS="$(printf '\t')" read -r kind collection what address; do
    if [ "$kind" = archive ]; then
        get "$collection.zip" "$what"
        echo "$address  $collection.zip" | sha256sum -c -

        if [ ! -d "$collection" ]; then
            rm -rf "$collection.part"
            unzip -q "$collection.zip" -d "$collection.part"
            mv "$collection.part" "$collection"
        fi
    else
        get "$collection/$what" "$address"
    fi
done

# Phazite Grand Piano's source: the Splendid Grand Piano at one commit (piano/recipe.json). Its recordings are the
# public domain's, not CC0: they go into the piano's own pack, never into Phazite Sounds.
get piano/splendid.zip "https://github.com/sfzinstruments/SplendidGrandPiano/archive/1c595d827b7fd7f0be3134aaed0f90b3662a09cf.zip"
echo "41119612d311ef8e3b3d0ddef72a9bba4e549baf63ba2b63481a3ff97f66b683  piano/splendid.zip" | sha256sum -c -
unzip -q -o piano/splendid.zip -d piano
