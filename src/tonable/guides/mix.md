# Sound and mix

Set safe starting values, then measure with listen: loudness, true peak, frequency bands,
stereo. With a reference track, use listen action=study: file is your recording,
reference is the finished track. It lists the largest differences in rhythm, low end,
density, balance and width. Fix arrangement differences (hits, filled) before EQ.
Change one thing, measure again, and ask the user to judge.

Fix the arrangement first: if two parts fight, change the octave, shorten notes, or
remove one. EQ comes after.

Low end:
- Kick and bass share about 20-160 Hz. Only one of them should be strong at a time.
- Sidechain: put Compressor on the bass and let the kick trigger it. Set the source with
  configure_device, then read_device and check. Duck the bass, not the kick.
- Tune the kick or the bass so their main notes do not clash.
- Shorten the kick tail or start the bass a little later.
- High-pass parts that do not need low end. Start near 100 Hz for pads and listen.
- Around 250-500 Hz parts build up and sound muddy. Cut there on some parts, not all.

Space:
- Keep kick, bass and lead near the center. Put hats, percussion and extra layers left
  and right (starting point: 10L-35L and 10R-35R).
- Use return tracks: one short and one long reverb, or a reverb and a delay. Keep reverb
  off kick and bass.
- Close parts are louder, brighter and drier. Far parts are quieter, darker, wetter.

Levels (starting values chosen for Tonable, not from a source):
- Kick -6 dB, bass -9, clap -9, hats -16, chords -14, lead -11, pads -18.
- Presets differ a lot, so faders alone do not prove a balance.
- Live tracks can go over 0 dB inside the Set, but the Main output and exports clip.

Drums: Drum Buss or Glue Compressor on the drum group, lightly. A little is enough.

Master: do not hide problems with a limiter. Spotify plays at about -14 LUFS and
advises a true peak below -1 dB (below -2 dB for masters louder than -14). This is
playback level, not a rule that every master must be -14.

Always read_device before set_device_params: use the exact names it returns.

Sources: Ableton Live 12 manual, Mixing and Audio Effect Reference; izotope.com, How to
Mix Kick and Bass, 7 Tips for Mixing the Low End, Arranging Music for Better Mixdowns;
support.spotify.com, Loudness Normalization.
