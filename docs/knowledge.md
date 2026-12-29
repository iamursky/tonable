# Where the production guides come from

`music_guide` returns the files in `src/tonable/guides/`. They are written in our own
words. Facts such as tempos and drum positions come from the sources below; values
without a source are marked in the guides as chosen for Tonable. Links and licenses were
checked on 25 December 2026.

## Rules for changes

- Free to read does not mean free to copy. Do not paste text, tables, MIDI or images from
  a source into the guides.
- CC BY-SA and CC BY-NC-SA text does not fit into this MIT project when copied. Facts and
  ideas are fine: write them again and name the source.
- Keep each guide under 600 words. The model reads it during work.
- Add a rule only when it changes what the model writes. Prefer a number or an example.

## Used in the guides

| Source | What it gives | License |
|---|---|---|
| [Lakh MIDI Dataset](https://colinraffel.com/projects/lmd/) | What bass, melody, drums, voicing and form do in songs, see below | CC BY 4.0 |
| [Chordonomicon](https://arxiv.org/abs/2410.22046) | Chord progressions and sections, see below | CC BY-NC 4.0 |
| [Groove MIDI Dataset](https://magenta.tensorflow.org/datasets/groove) | Timing and velocity of real drummers, see below | CC BY 4.0 |
| [EDMProd: Wavetable](https://www.edmprod.com/ableton-wavetable/), [Operator](https://www.edmprod.com/ableton-operator/) | Bass, pad and FM settings | No license stated |
| [bonedo: Drift](https://www.bonedo.de/artikel/ableton-live-instrumente-5-schnelles-sounddesign-mit-ableton-drift/) | Drift bass and pad settings | No license stated |
| [Aulart: kick with Operator](https://aulart.com/blog/create-a-custom-kick-drum-with-ableton-operator/), [Violet Recording: Operator](https://violetrecording.com/how-to-use-operator-in-ableton/) | Kick, bell, electric piano | No license stated |
| [Live 12 manual: instruments](https://www.ableton.com/en/manual/live-instrument-reference) | What the Drift and Operator controls do | No reuse license |
| [Open Music Theory](https://viva.pressbooks.pub/openmusictheory/) | Drumbeats, swing, chord loops, voicing, phrases, song form | CC BY-SA 4.0 |
| [Syncopation, Body-Movement and Pleasure in Groove Music](https://pmc.ncbi.nlm.nih.gov/articles/PMC3989225/) | Medium syncopation works best | CC BY |
| [Beat Kitchen: Arrangement and Energy](https://beatkitchen.io/guides/electronic-music/06-arrangement-and-energy/) | 8-bar blocks, builds, track length | CC BY-NC-SA 4.0 |
| [Ableton Learning Music](https://learningmusic.ableton.com/) | Tempo per genre, voicings, basslines | No reuse license |
| [Ableton Making Music](https://makingmusic.ableton.com/) | Variation, melody shape, arrangement | No reuse license |
| [Ableton Live 12 manual](https://www.ableton.com/en/manual/mixing/) | Mixer and devices | No reuse license |
| [Attack Magazine: Beat Dissected](https://www.attackmagazine.com/technique/beat-dissected/soulful-deep-house/) | Tempo, swing and drum layers per style | All rights reserved |
| [Native Instruments: drum patterns](https://www.native-instruments.com/blogs/blog/drum-patterns), [trap beat](https://www.native-instruments.com/blogs/blog/how-to-make-a-trap-beat) | Exact drum positions | No license stated |
| [MusicRadar: UK garage](https://musicradar.com/how-to/uk-garage-tutorial), [drum and bass](https://www.musicradar.com/tuition/tech/how-to-make-a-drum-n-bass-beat-in-ableton-live-211697) | Exact drum positions | No license stated |
| [Splice: drum patterns](https://splice.com/blog/drum-patterns-different-genres/) | Tempo per genre | No license stated |
| sekta.live: [dark techno](https://www.instagram.com/reel/DhYKvl5gU8L/), [afro house](https://www.instagram.com/reel/DhZyo4VAFSw/) | Rumble chain, techno and afro bass, 12-step line, 3-step kick; tempo and low end measured from their sound. Read on 26 December 2026 | No license stated |
| [EDMProd: tension](https://www.edmprod.com/tension/) | Builds and energy map | No license stated |
| [Cymatics: song structure](https://cymatics.fm/blogs/production/edm-song-structure) | Section lengths | No license stated |
| iZotope: [kick and bass](https://www.izotope.com/en/learn/how-to-mix-kick-and-bass), [low end](https://izotope.com/en/learn/7-tips-for-mixing-the-low-end.html), [arranging for mixing](https://www.izotope.com/en/learn/arranging-music-for-better-mixdown?page=19) | Frequencies, sidechain, clean parts | No license stated |
| [Spotify: loudness](https://support.spotify.com/hk-en/artists/article/loudness-normalization/) | -14 LUFS, true peak | No license stated |
| [Krumhansl and Kessler's key profiles](https://doi.org/10.1037/0033-295X.89.4.334) | How well each note fits a key; `study.py` uses the 24 numbers to estimate a key | Facts from a paper |
| [Libretto](https://arxiv.org/abs/2606.22708) | Write, measure, revise works better than one try | Not checked |
| [LLMs and South Asian music](https://aclanthology.org/2026.findings-emnlp.626.pdf) | Notes in key do not prove style | Not checked |

## Numbers from Groove MIDI

`src/tonable/feel.json` holds medians, no notes from the recordings. `edit_notes`
action=humanize and the drums guide use them. To compute the file again:

    uv run --with mido python scripts/groove_stats.py path/to/groove

- 491 beats in 4/4 were read. 396 are straight and were used; swung ones do not fit a
  16th grid. That is why jazz has no style of its own.
- A style needs 10 recordings and 3 drummers. The set has almost no electronic music.
- Offsets are relative to each recording, so a constant delay does not count.
- Fills: 638 recordings, median length 3.5 beats, 4.7 hits per beat, 44 % snare, 28 %
  toms, second half 16 % louder.

## Numbers from Lakh MIDI

`src/tonable/songs.json` holds percentiles over 14,452 songs, no notes.
`music_guide` topic=songs prints them, and `review_music` with a genre reports bass and
melody parts outside the 10th to 90th percentile. To compute the file again, see the
top of `scripts/song_stats.py`.

- One file per song, the one that matches the recording best, and only 4/4. Broken files
  are skipped.
- Genres come from the MSD Allmusic assignments of
  [TU Wien](http://www.ifs.tuwien.ac.at/mir/msd/), which state no license; they are used
  only to group songs and are not stored. Songs without a genre count for `any`. A number
  needs 50 songs; with fewer, the guide shows `any` and says so. That is why reggae has
  only chords, and hip-hop and R&B have no melody numbers of their own.
- The files are transcriptions by fans, mostly of songs before 2010. Bass is found by
  its General MIDI program, melody by the track name (vocal, melody).
- Many files were played live, so exact repeats are fewer than on a grid. Velocity is
  not used: it says more about the author of the file than about the song.

## Numbers from Chordonomicon

`src/tonable/noncommercial/chords.json` keeps the license of the dataset, CC BY-NC 4.0,
and is the only file that does. Do not copy its numbers into the MIT guides. The owner
decided on 25 December 2026 that Tonable is for non-commercial use. Without the file
everything else works. To compute it again:

    uv run python scripts/chord_stats.py path/to/chordonomicon_v2.csv

- The [authors' page](https://github.com/spyroskantarelis/chordonomicon) said on
  25 December 2026 that the dataset is temporarily not available, without a reason. The
  file came from a [copy on Hugging Face](https://huggingface.co/datasets/Musictheory94/Chordonomicon)
  under the same license; SHA-256 `9d2f4ccdc876a4e816712f128e4772b2af558c2a2923cce5be3a0364fbad9a8d`.
  Check the authors' page before a release.
- 679,807 rows, 673,688 different songs. The chords were written by users of a chord
  site, often in a simple form: sevenths and slash chords are too rare in the numbers.
- The key is an estimate: the one in which most chords fit, with extra weight for the
  first, the last and the most common chord.

## Sound models

Used by `listen` study only when the user installs them; no weights are in this repository.

| Model | Use | License |
|---|---|---|
| [HTDemucs](https://github.com/adefossez/demucs) | Split a track into parts | Code MIT; weights: no license named |
| [CLAP, music and speech](https://huggingface.co/laion/larger_clap_music_and_speech), [ONNX copy](https://huggingface.co/Xenova/larger_clap_music_and_speech) | Similarity of style | Apache 2.0 |

`choose_sound` uses CLAP too, to find similar sounds. This happens on the user's computer,
so no tags, recordings or measurements are in this repository.

Tried or read, not used:

- [basic-pitch](https://github.com/spotify/basic-pitch) (Apache 2.0) for the bass line. On
  six made-up bass lines, `stems.py` found all 40 notes and basic-pitch 31. Six lines are
  few, but one bass note at a time on a known grid needs no model.
- [MuScriptor](https://huggingface.co/MuScriptor/muscriptor-medium): weights are CC BY-NC
  4.0 and need an account.
- [MuQ](https://huggingface.co/OpenMuQ/MuQ-MuLan-large): weights are CC BY-NC 4.0, and
  CLAP already told the styles apart.

## Sound libraries

`src/tonable/sounds.json` says in a few words what each Native Instruments library and
each Ableton Pack is and which genres it is for. The facts come from the product pages on
[native-instruments.com](https://www.native-instruments.com/) and
[ableton.com](https://www.ableton.com/en/packs/), read on 29 December 2026 and told in
our own words. The pages of Absynth, Massive X and Orchestral Mallets could not be
read, so these lines are general knowledge, and so is the line about Live's own library. The lists of genres are a choice made for Tonable.

## Read, not used yet

| Source | Use later | License |
|---|---|---|
| [MIT 21M.380](https://ocw.mit.edu/courses/21m-380-music-and-technology-recording-techniques-and-audio-production-fall-2016/) | Recording, mixing, mastering | CC BY-NC-SA 4.0 |
| [Computational Music Synthesis](https://people.cs.gmu.edu/~sean/book/synthesis/) | Sound design theory | CC BY-ND 3.0 US |
| [Introduction to Computer Music](https://cmtext.com/) | Acoustics, MIDI, synthesis | Copyright, free to read |
| [Introduction to Ableton Live, Berklee](https://www.coursera.org/learn/abletonlive) | Work in Live, for people | Copyright; check the free option on enrollment |
