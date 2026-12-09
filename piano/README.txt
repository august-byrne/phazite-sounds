Phazite Grand Piano
===================

A grand piano for Phazite's Sampler: 226 recordings in four layers of velocity (soft, medium soft,
medium loud and loud), about 60 notes each, from A0 to C8, with the strings' resonance while the sustain pedal is
down. Phazite's preset "Grand Piano" plays it. Grand Piano.sfz works in any other program that reads SFZ, too.


Use it in anything
------------------

The recordings are in the public domain: Akai released them so in early 2000. Grand Piano.sfz, this file,
LICENSE.txt and sources.json are Phazite's own, dedicated to the public domain under CC0 1.0 Universal
(LICENSE.txt). You can use the piano in any song, sell what you make with it, and change it, without asking or
giving credit.


Where it comes from
-------------------

The Splendid Grand Piano, https://github.com/sfzinstruments/SplendidGrandPiano at commit
1c595d827b7fd7f0be3134aaed0f90b3662a09cf:
  - the recordings: Steinway samples that Akai released into the public domain;
  - fixed, converted to FLAC and mapped to SFZ by kinwie;
  - string resonance and half-pedalling by Peter Eastman.
Credit isn't required, but they deserve it.

Samples/ holds the source's recordings, unchanged (sources.json lists each with its SHA-256).

What Phazite changed: Grand Piano.sfz is derived from the Splendid Grand Piano's SFZ and is Phazite's own, written
in the SFZ that Phazite's Sampler reads. It keeps the source's keys, roots, starts, volumes, pans and release times,
and its envelope and its response to velocity as the source's controllers start them: velocity picks the layer
whose recording plays, and a note's level follows its velocity squared (full velocity tracking, as the layers'
recordings are about as loud as one another). It leaves out:
  - the fifth layer, the softest recordings through a low-pass filter for the softest notes: Phazite's Sampler has
    no filter for each region, so the softest recordings play from velocity 1 to 67;
  - half-pedalling: the sustain pedal is down or up;
  - the controllers that change the resonance, the release and the response to velocity as the piano plays.

How the pack is made, and the scripts around it: https://github.com/august-byrne/phazite-sounds
