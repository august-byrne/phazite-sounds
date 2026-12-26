#!/usr/bin/perl
# SPDX-License-Identifier: CC0-1.0
# Lists what recipes.json takes its sounds from, for tools/download-sources.sh: a line for each archive, with its address and
# its SHA-256, and one for each file taken by itself, with its path in its collection and its address. The fields are
# separated by tabs.
#   perl tools/list-sources.pl recipes.json
use strict;
use warnings;
use JSON::PP;

die "Usage: perl tools/list-sources.pl <recipes.json>\n" if @ARGV != 1;
open my $file, '<:raw', $ARGV[0] or die "Can't read $ARGV[0]: $!\n";
my $recipes = decode_json (do { local $/; <$file> });
my $collections = $recipes->{collections};
my %taken; # by collection and path

# A drum recorded by microphones: each one's file of each hit.
for my $recording (values %{ $recipes->{recordings} }) {
    my @hits = map { ref $_ ? @$_ : $_ } @{ $recording->{hits} };

    for my $microphones (grep { defined } $recording->{microphones}, ($recording->{room} || {})->{microphones}) {
        for my $path (keys %$microphones) {
            for my $hit (@hits) {
                (my $name = $path) =~ s/\{hit\}/$hit/g;
                $taken{ $recording->{collection} }{$name} = 1;
            }
        }
    }
}

# A file taken as it is, for a one-shot's layer or a loop.
for my $layer ((map { @{ $_->{layers} } } @{ $recipes->{sounds} }), @{ $recipes->{loops} }) {
    $taken{ $layer->{collection} }{ $layer->{take} } = 1 if defined $layer->{take};
}

for my $name (sort keys %taken) {
    my $collection = $collections->{$name} or die "No collection \"$name\"\n";

    if ($collection->{archive}) {
        print join ("\t", 'archive', $name, $collection->{url}, $collection->{archive}), "\n";
        next;
    }

    for my $path (sort keys %{ $taken{$name} }) {
        my $address = ($collection->{names} || {})->{$path} || $path; # a file with a shorter name here than its own
        $address =~ s/([ ,#])/sprintf '%%%02X', ord $1/ge;
        print join ("\t", 'file', $name, $path, $collection->{url} . $address), "\n";
    }
}
