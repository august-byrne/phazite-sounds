Phazite Guitars
===============

Eight guitars for Phazite's Sampler, made from recordings of real ones, note by note. Each is a file of its own:

  - Steel-String Guitar.sfz: an acoustic guitar with steel strings, played with a pick. For strumming and picking in
    folk, pop, country and rock.
  - Twelve-String Guitar.sfz: the same guitar as if it had twelve strings, in pairs, for ringing, shimmering parts.
  - Nylon-String Guitar.sfz: a classical guitar, played with the fingers, for bossa nova, Latin and classical music and
    quiet beds. Velocities from 106 up play it with a pick.
  - Jazz Guitar.sfz: a hollow guitar through a dark amplifier, for jazz chords and melodies, soul and lo-fi hip-hop.
  - Clean Electric Guitar.sfz: an electric guitar through a clean amplifier, for pop, indie, funk and R&B.
  - Muted Electric Guitar.sfz: the same electric guitar played short, for ticking lines in funk, disco and pop.
  - Lead Guitar.sfz: an electric guitar through a distorted amplifier, whose notes sing on, for solos and melodies.
  - Rock Rhythm Guitar.sfz: power chords through a distorted amplifier, played twice, once on each side. Each key is a
    whole chord: its note, the fifth and the octave. Velocities up to 69 are short strokes that the hand stops at once,
    and from 70 up the chords ring.

Velocity picks among recordings that were played softer or harder. A key that repeats plays another recording, its own
or a neighbour's, so that it doesn't sound like a machine. A strum sounds best when its strings start one after the
other, 8 to 15 thousandths of a second apart. The files work in any other program that reads SFZ, too.


Which keys play
---------------

  Steel-String, Twelve-String, Nylon-String   C2 to E6
  Jazz                                        C2 to D#6
  Clean Electric, Muted Electric              C2 to F6
  Lead                                        C2 to E6
  Rock Rhythm                                 G1 to A4

A guitar's lowest string is E2; the keys below it are there for songs that tune it down.


Use it in anything
------------------

All of it is in the public domain: the recordings were given away under CC0 1.0 Universal, and what Phazite made of
them is under CC0 too (LICENSE.txt). You can use the guitars in any song, sell what you make with them, and change
them, without asking or giving credit.


Where it comes from
-------------------

Six free libraries:
  - the steel-string and the twelve-string guitar: Meta Steel Guitar, from Meta Open Sound,
    https://github.com/facebookincubator/Meta-open-sound, its release meta-steel-guitar-v1.0.1;
  - the nylon-string guitar: Meta Nylon Guitar, from the same place, its release meta-nylon-guitar-v1.0.1;
  - the jazz guitar: Shinyguitar, played by Drogomir Smolken of Karoryfer Samples,
    https://github.com/sfzinstruments/karoryfer.shinyguitar at commit 57243cca85277dbcc120ce17c6178032f93c80f3;
  - the clean and the muted electric guitar: Black And Green Guitars, also from Karoryfer Samples, recorded by Brian
    Wood, https://github.com/sfzinstruments/karoryfer.black-and-green-guitars at commit
    b3b3249d37dc977a1a297bd2dc053e6d9b6b805c: its black guitar;
  - the lead guitar: Electric Guitar FSBS (dist1), by FreePats,
    https://github.com/freepats/electric-guitar-FSBS-dist1 at commit bbae17f0ad16f5edd7ec22178d181f3e3f6696fa;
  - the rock rhythm guitar: Electric Guitar FSBS (direct), by FreePats,
    https://github.com/freepats/electric-guitar-FSBS-direct at commit 4c1d54601836c3e1a262b0bb0f3dea0c0a881ad3.
Credit isn't required, but they deserve it. The libraries have more to them than is here: every string of the acoustic
guitars up its whole neck, a second electric guitar, and the noises of strings and fingers.

What Phazite changed: every recording is tuned, starts at its pluck and is as loud as the others, so that a line sounds
even from note to note. The jazz, clean, muted and rock rhythm guitars were recorded without an amplifier; theirs, with
its loudspeaker, is Phazite's own, and copies no maker's. The twelve-string's pairs and the rock rhythm guitar's chords
are made of single strings. The SFZ files are Phazite's own, and sources.json lists every recording with where it came
from.

How the pack is made, and the scripts around it: https://github.com/august-byrne/phazite-sounds
