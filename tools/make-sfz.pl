#!/usr/bin/perl
# SPDX-License-Identifier: CC0-1.0
# Writes Phazite Grand Piano's own SFZ from the Splendid Grand Piano's mapping (its Data/*.txt), in exactly the SFZ that
# Phazite's reader reads: no #define, no ARIA opcodes, no controllers, plain numbers.
# Usage: perl make-sfz.pl <the source's folder> <the SFZ to write> [amp_veltrack, 100 when not given]
use strict;
use warnings;

my ($source, $out, $veltrack) = @ARGV;
die "Usage: perl make-sfz.pl <source folder> <sfz file> [amp_veltrack]\n" unless defined $out;

# Velocity as the source ends up: its Veltrack control (cc99) starts at 1, which its curve 2 (SFZ's predefined curve 2,
# linear from 1 down to 0) turns to 0, so amp_veltrack_oncc99=-100 takes nothing off SFZ's default 100 %. Its recordings
# are all about as loud, layer by layer: with no tracking, velocity 1 would play as loud as 127. Another value only to
# measure a variant against it.
$veltrack = 100 unless defined $veltrack;

# The source's envelope at its controllers' starting values: hold 8 s less 6 s, and decay 80 s less 60 s, times the key's
# number over 127 (ARIA's controller 133, the key played); release 0.7 s (ampeg_release_oncc72=2 at 0.35) added to a
# region's own, or to SFZ's default of 1 ms.
sub hold  { my ($key) = @_; return sprintf ("%.4f", 8 - 6 * $key / 127); }
sub decay { my ($key) = @_; return sprintf ("%.3f", 80 - 60 * $key / 127); }
sub release
{
    my ($own) = @_;
    my $value = (defined $own ? $own : 0.001) + 0.7;
    my $text = sprintf ("%.3f", $value);
    $text =~ s/0+$//;
    $text =~ s/\.$//;
    return $text;
}

sub readRegions
{
    my ($file) = @_;
    open (my $in, '<', $file) or die "Can't read $file\n";
    my @regions;

    while (my $line = <$in>)
    {
        $line =~ s/\r?\n$//;
        next unless $line =~ /^<region>/;
        $line =~ s/^<region>\s*//;
        my %region;

        # name=value pairs; a value runs to the white space before the next name=.
        while ($line =~ /(\w+)=(.*?)(?=\s+\w+=|$)/g)
        {
            $region{$1} = $2;
        }

        $region{sample} =~ s/\.\$EXT$/.flac/ or die "A region without its sample in $file\n";
        push @regions, \%region;
    }

    close ($in);
    return @regions;
}

my @layers = (
    [ 'PP', 1,   67 ],
    [ 'MP', 68,  84 ],
    [ 'MF', 85,  100 ],
    [ 'FF', 101, 127 ],
);

my $text = <<'HEADER';
// Grand Piano, Phazite Grand Piano 1's instrument.
//
// Derived from the Splendid Grand Piano SFZ instrument, https://github.com/sfzinstruments/SplendidGrandPiano at commit
// 1c595d827b7fd7f0be3134aaed0f90b3662a09cf: Steinway recordings Akai released into the public domain, fixed, converted to
// FLAC and mapped by kinwie, with string resonance by Peter Eastman. The recordings in Samples/ are its own, unchanged.
//
// This file is Phazite's own, written in the SFZ that Phazite reads: the same keys, roots, starts, volumes, pans and
// release times, and its envelope and its velocity tracking at its controllers' starting values: amp_veltrack=100, so
// that a note's level follows its velocity squared and the layer its recording, as the original plays at its start (its
// recordings are about as loud in every layer). Its fifth layer (the softest recordings through a filter, for velocities
// 1 to 40) and its half-pedalling are left out: the softest recordings play from velocity 1 to 67. Each key is a region
// of its own in a group of its own that it cuts as it starts again, so that a key sounds once at a time, as the
// original's note_polyphony=1 has it. Public domain: CC0 1.0 (LICENSE.txt).

<control>
default_path=Samples/

<global>
ampeg_attack=0.0005
ampeg_sustain=0
HEADER

$text .= "amp_veltrack=$veltrack\n";

for my $layer (@layers)
{
    my ($name, $low, $high) = @$layer;
    $text .= "\n// $name, velocities $low to $high\n<group>\nlovel=$low\nhivel=$high\n";

    for my $region (readRegions ("$source/Data/$name.txt"))
    {
        for my $key ($region->{lokey} .. $region->{hikey})
        {
            my $k = $key + 0;
            my $line = "<region> lokey=$k hikey=$k pitch_keycenter=" . ($region->{pitch_keycenter} + 0) . " group=$k off_by=$k";
            $line .= " ampeg_hold=" . hold ($k) . " ampeg_decay=" . decay ($k) . " ampeg_release=" . release ($region->{ampeg_release});
            $line .= " offset=$region->{offset}" if defined $region->{offset};
            $line .= " volume=$region->{volume}" if defined $region->{volume};
            $line .= " pan=$region->{pan}" if defined $region->{pan};
            $line .= " sample=$region->{sample}";
            $text .= "$line\n";
        }
    }
}

# The strings' resonance: while the sustain pedal is down, each key also plays the recording of the key an octave above,
# an octave down, 11 dB under, rising over 0.1 s.
$text .= "\n// The strings' resonance, while the sustain pedal is down\n<group>\nlocc64=64\nhicc64=127\nvolume=-11\nampeg_attack=0.1\n";

for my $region (readRegions ("$source/Data/Res.txt"))
{
    for my $key ($region->{lokey} .. $region->{hikey})
    {
        my $k = $key + 0;
        my $group = 1000 + $k;
        my $line = "<region> lokey=$k hikey=$k pitch_keycenter=" . ($region->{pitch_keycenter} + 0) . " group=$group off_by=$group";
        $line .= " ampeg_hold=" . hold ($k) . " ampeg_decay=" . decay ($k) . " ampeg_release=" . release (undef);
        $line .= " offset=$region->{offset}" if defined $region->{offset};
        $line .= " tune=$region->{tune}" if defined $region->{tune};
        $line .= " pan=$region->{pan}" if defined $region->{pan};
        $line .= " sample=$region->{sample}";
        $text .= "$line\n";
    }
}

open (my $file, '>:raw', $out) or die "Can't write $out\n";
print $file $text;
close ($file);
print "Wrote $out\n";
