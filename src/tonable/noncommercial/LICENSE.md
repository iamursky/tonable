# License of this folder: CC BY-NC 4.0

The MIT license of Tonable does not cover `chords.json`. It holds numbers that Tonable
computed from Chordonomicon with `scripts/chord_stats.py`: shares of songs and chords,
no songs, names or ids. You may share and change it for non-commercial purposes if you
name the source: https://creativecommons.org/licenses/by-nc/4.0/

Source: Spyridon Kantarelis, Konstantinos Thomas, Vassilis Lyberatos, Edmund Dervakos,
Giorgos Stamou, "CHORDONOMICON: A Dataset of 666,000 Songs and their Chord Progressions",
2024, https://arxiv.org/abs/2410.22046. Changes: keys were estimated, chords were turned
into degrees, and only totals were kept.

For commercial use, delete `chords.json`. Tonable works without it: the `songs` guide
then has no chord progressions.
