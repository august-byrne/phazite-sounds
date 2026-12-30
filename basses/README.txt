Phazite Basses
==============

Two basses for Phazite's Sampler, recorded note by note:
  - Electric Bass.sfz: a five-string electric bass played with the fingers, 640 recordings. It plays from E0 to B4,
    and held notes ring on until they have died away.
  - Upright Bass.sfz: an old upright bass with steel strings, plucked with the fingers, 224 recordings. It plays from
    E0 to G4.

Each note was plucked at four strengths, which velocity picks from, and four times at each, which take turns, so a
note that repeats doesn't sound like a machine. Both files work in any other program that reads SFZ, too.


Use it in anything
------------------

All of it is in the public domain: the recordings were given away under CC0 1.0 Universal, and what Phazite made of
them is under CC0 too (LICENSE.txt). You can use the basses in any song, sell what you make with them, and change
them, without asking or giving credit.


Where it comes from
-------------------

Two free instruments by Drogomir Smolken of Karoryfer Samples:
  - the electric bass: Black And Blue Basses, https://github.com/sfzinstruments/karoryfer.black-and-blue-basses at
    commit 6e7d674cdb41be7a54dbccb15472401ad01099b9: its black bass, recorded by Drogomir Smolken from the neck pickup;
  - the upright bass: Meatbass, https://github.com/sfzinstruments/karoryfer.meatbass at commit
    ac9e859564bda286ab5ec672d00ff1aa2fef2895: its plucked notes, played by Drogomir Smolken and recorded by Ludwik
    Zamenhof.
Credit isn't required, but they deserve it. Both instruments have more to them than is here: ghost notes and a second
bass played with a pick, and bowed notes.

What Phazite changed: every recording is tuned, starts at its pluck and is as loud as the others, so that a line
sounds even from note to note. The electric bass's fade-outs are undone and end in a loop without a seam, its lowest
string is a little brighter, and two notes that die early on this bass, D#3 and B3, are played by the notes above
them. On the upright bass the body and the other strings hum less under the high notes. The SFZ files are Phazite's
own, and sources.json lists every recording with where it came from.

How the pack is made, and the scripts around it: https://github.com/august-byrne/phazite-sounds
