Phazite Drum Kit
================

Drum Kit.sfz is a jazz drum kit played with sticks, for Phazite's Sampler, with the percussion that General MIDI asks
for: 606 recordings of 53 drums and ways to hit them. A drum has up to 32 strengths, which velocity picks among, and
one that repeats plays another recording each time, so it doesn't sound like a machine. An open hi-hat stops when the
hi-hat closes, and a snare roll goes on for as long as its key is held. The file works in any other program that reads
SFZ, too.


Which key plays what
--------------------

  C1   24  Snare Roll                         G#3  56  Cowbell
  C#1  25  Snare Damped                       A3   57  Sizzle Crash
  D1   26  Snare Off Center                   A#3  58  Vibraslap
  D#1  27  Buzz                               B3   59  Flat Ride
  E1   28  Snare Wires Off                    C4   60  High Bongo
  F#1  30  Half-Open Hat                      C#4  61  Low Bongo
  G#1  32  Foot Splash                        D4   62  Muted Conga
  A#1  34  Three-Quarters-Open Hat            D#4  63  Open Conga
  B1   35  Kick Wires Off                     E4   64  Low Conga
  C2   36  Kick                               F4   65  High Timbale
  C#2  37  Side Stick                         F#4  66  Low Timbale
  D2   38  Snare                              G4   67  High Agogo
  D#2  39  Flam                               G#4  68  Low Agogo
  E2   40  Rimshot                            A4   69  Cabasa
  F2   41  Low Tom                            A#4  70  Maracas
  F#2  42  Closed Hat                         B4   71  Short Whistle
  G2   43  Low Tom                            C5   72  Long Whistle
  G#2  44  Pedal Hat                          C#5  73  Short Guiro
  A2   45  Low Tom                            D5   74  Long Guiro
  A#2  46  Open Hat                           D#5  75  Claves
  B2   47  High Tom                           E5   76  High Woodblock
  C3   48  High Tom                           F5   77  Low Woodblock
  C#3  49  Crash                              F#5  78  Muted Cuica
  D3   50  High Tom                           G5   79  Open Cuica
  D#3  51  Ride                               G#5  80  Muted Triangle
  E3   52  Flat Ride Crash                    A5   81  Open Triangle
  F3   53  Ride Bell                          A#5  82  Shaker
  F#3  54  Tambourine                         B5   83  Sleigh Bells
  G3   55  Flat Ride Crash                    C6   84  Bell Tree

From key 35 up they are where General MIDI has them, with a flam for its hand clap, a rimshot for its second snare, and
the flat ride played as a crash for its china and, a fourth higher, for its splash. Each tom has three keys, three
semitones apart. Below them the kit is played in more ways: the snare's roll is an octave under the kick, its others an
octave under the side stick, snare, flam and rimshot, and the hi-hat's an octave under the closed, pedal and open ones.


Use it in anything
------------------

All of it is in the public domain: the recordings were given away under CC0 1.0 Universal, and what Phazite made of
them is under CC0 too (LICENSE.txt). You can use the kit in any song, sell what you make with it, and change it,
without asking or giving credit.


Where it comes from
-------------------

Virtuosity Drums, a free library by Versilian Studios and Karoryfer Samples:
https://github.com/sfzinstruments/virtuosity_drums at commit 9f04cf9a734527edfbb0a4eee1f674e45bbf71bc. Austin
McMahon plays the kit, which Samuel A. Gossner recorded at a music shop in Boston, with microphones in six places. The
percussion is Versilian Studios' own, but for the timbales and woodblocks, which are Karoryfer Samples'. Credit isn't
required, but they deserve it. The library has more to it than is here: each microphone by itself, stick shots and
half-damped hits, and more ways to play the toms.

What Phazite changed: the microphones near the kit are mixed as if each had heard the hit at the same moment, so that
none thins out another, with a little of the room behind them. The hits are equalised, start where the stick lands, end
where they have died away, and have their highest peaks turned down a little. At one velocity a drum is as loud
whichever recording plays. The SFZ file is Phazite's own, and sources.json lists every recording with where it came
from.

How the pack is made, and the scripts around it: https://github.com/august-byrne/phazite-sounds
