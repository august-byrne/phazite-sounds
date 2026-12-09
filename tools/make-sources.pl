#!/usr/bin/perl
# SPDX-License-Identifier: CC0-1.0
# Writes Phazite Grand Piano's sources.json from the SHA-256 of each recording taken (hashes.tsv: name, SHA-256, size).
# Usage: perl make-sources.pl <hashes.tsv> <sources.json to write>
use strict;
use warnings;

my ($hashes, $out) = @ARGV;
die "Usage: perl make-sources.pl <hashes.tsv> <sources.json>\n" unless defined $out;

my $commit = '1c595d827b7fd7f0be3134aaed0f90b3662a09cf';
my $repository = 'https://github.com/sfzinstruments/SplendidGrandPiano';
my $evidence = "README.md at that commit: \\\"Public Domain samples by AKAI. This samples set was released as public domain in early 2000 by Akai company.\\\"";

sub address
{
    my ($path) = @_;
    $path =~ s/ /%20/g;
    $path =~ s/#/%23/g;
    return "$repository/blob/$commit/$path";
}

open (my $in, '<', $hashes) or die "Can't read $hashes\n";
my @entries;

while (my $line = <$in>)
{
    $line =~ s/\r?\n$//;
    my ($name, $sha256) = split (/\t/, $line);
    next unless defined $sha256;
    push @entries, [ $name, $sha256 ];
}

close ($in);
@entries = sort { $a->[0] cmp $b->[0] } @entries;

my $text = "{\n";
$text .= "  \"about\": \"Where each file of this pack came from. The recordings are in the public domain: Akai released them so in early 2000. Grand Piano.sfz is Phazite's own, written from the Splendid Grand Piano's mapping, and CC0 1.0. See README.txt.\",\n";
$text .= "  \"pack\": \"Phazite Grand Piano\",\n";
$text .= "  \"version\": 1,\n";
$text .= "  \"date\": \"2026-12-08\",\n";
$text .= "  \"instrumentFolders\": [ \"Samples\" ],\n";
$text .= "  \"instruments\": [\n";
$text .= "    {\n";
$text .= "      \"file\": \"Grand Piano.sfz\",\n";
$text .= "      \"licence\": \"CC0-1.0\",\n";
$text .= "      \"made\": \"written for Phazite from the mapping of the source below (its Data/*.txt): the same keys, roots, starts, volumes, pans and release times, its envelope and its velocity tracking (100 %) at its controllers' starting values, its fifth layer and half-pedalling left out\",\n";
$text .= "      \"sources\": [\n";
$text .= "        {\n";
$text .= "          \"title\": \"Splendid Grand Piano: Splendid Grand Piano.sfz and Data/\",\n";
$text .= "          \"author\": \"kinwie, with string resonance and half-pedalling by Peter Eastman\",\n";
$text .= "          \"url\": \"" . address ('Splendid%20Grand%20Piano.sfz') . "\"\n";
$text .= "        }\n";
$text .= "      ]\n";
$text .= "    }\n";
$text .= "  ],\n";
$text .= "  \"sounds\": [\n";

my @sounds;

for my $entry (@entries)
{
    my ($name, $sha256) = @$entry;
    my $sound = "    {\n";
    $sound .= "      \"file\": \"Samples/$name\",\n";
    $sound .= "      \"licence\": \"public-domain\",\n";
    $sound .= "      \"made\": \"taken as it is from the public-domain source below\",\n";
    $sound .= "      \"sources\": [\n";
    $sound .= "        {\n";
    $sound .= "          \"title\": \"Splendid Grand Piano: Samples/$name\",\n";
    $sound .= "          \"author\": \"Akai, fixed and converted to FLAC by kinwie\",\n";
    $sound .= "          \"url\": \"" . address ("Samples/$name") . "\",\n";
    $sound .= "          \"licence\": \"public-domain\",\n";
    $sound .= "          \"licenceEvidence\": \"$evidence\",\n";
    $sound .= "          \"sha256\": \"$sha256\"\n";
    $sound .= "        }\n";
    $sound .= "      ],\n";
    $sound .= "      \"processing\": \"none: the source's file, byte for byte\"\n";
    $sound .= "    }";
    push @sounds, $sound;
}

$text .= join (",\n", @sounds) . "\n  ]\n}\n";

open (my $file, '>:raw', $out) or die "Can't write $out\n";
print $file $text;
close ($file);
print "Wrote $out: " . scalar (@entries) . " recordings\n";
