# Tonable tools

Tonable exposes 36 MCP tools. `music_guide`, `review_music`, `listen` and `taste` are
new in 0.7.0. Use `live_status` first, then read the target
before editing it. Tool descriptions and input schemas provide the full argument
lists. Most edits form one Live undo step; `batch` groups several edits into one.
Undo history is shared with every person and controller working in the Set.

**Status of the 0.6 additions.** Items marked *new* were added in 0.6.0. On 14 November
2026 most of them were run in Live 12.4.16 (Suite, macOS) in a disposable Set; the
exceptions are listed in the [manual checklist](../tests/manual_checklist.md). Not run in
Live: `tap_tempo`, `trigger_session_record` and `capture_midi` with recorded MIDI, `link`, `convert_audio` `slices_to_drum_rack` / `pad_to_track` / `move_devices_to_drum_rack`, Looper recording, `copy_pad` and `insert_chain`, Simpler sample actions that change content, `app` scroll, zoom, browse and preview, and audio-track channel routing. Launch mode and quantization labels follow the Object Model and were
read back through the same table, so confirm one visually in Live. Live silently keeps
the old value for many invalid writes, so every write is read back and answered as a
result line with what Live now holds (`now`), or an `error` when it did not take it.

## Addresses and time

| Address | Meaning |
|---|---|
| `t0` | First track; track and device indices start at zero |
| `rA` | Return track A |
| `m` | Master track |
| `t0/d1` | Second device on the first track |
| `t0/d0/c1/d0` | First device in the second chain of a rack |
| `t0/d0/pC1` | Drum Rack pad C1 |
| `t0/s2` | Session clip in slot 2 on the first track |
| `t0/a1` | *New.* Second Arrangement clip on the first track, in timeline order (see `arrangement` `list`) |
| `s2` | Scene 2 |
| `t0/d0:Release` | Release parameter of that device, for an envelope |

Times are quarter-note beats unless an argument says bars. `at_bar` starts at 1;
responses may also use `bar|beat`, such as `17|1`. MIDI note names use **C3 = 60**.
Read addresses again after inserting, moving or deleting objects.

## Set and transport

| Tool | Purpose |
|---|---|
| `live_status` | Connection, versions, tempo and Set dimensions |
| `read_set` | Tracks, returns, scenes and clips, locators and loop; *new:* recording and quantization settings and Set facts (length, position, what can be undone) |
| `update_set` | Tempo, time signature, loop, metronome, scale; *new:* record, overdub, session record, automation arm, punch in/out, launch and record quantization, groove and swing amount, scale mode, select-on-launch, exclusive arm/solo, Link |
| `transport` | Start, stop, continue, launch clips or scenes, stop a track, jump, restore automation; *new:* `stop_clip`, `jump_by`, `next_locator`, `previous_locator`, `jump_in_clip`, `play_selection`, `tap_tempo`, `capture_midi`, `trigger_session_record`, `back_to_arranger` |
| `undo` | Undo or redo a step in the shared Live history |
| `scene` | Create, rename, set color, tempo or *new:* time signature, duplicate, capture playing clips |

## Tracks

| Tool | Purpose |
|---|---|
| `read_track` | Mixer, routing, device tree, Session and Arrangement clips; *new:* monitoring, crossfader assignment, freeze state, playing slot |
| `create_track` | Create a MIDI, audio or return track |
| `update_track` | Name, color, dB volume, pan, sends, mute/solo/arm and routing; *new:* input/output channels, monitoring, crossfader assignment, panning mode with split-stereo pans, group folding, implicit arm, master cue volume and crossfader |
| `delete` | Delete a track, return, device, clip or scene; requires its exact name |
| `duplicate` | Copy a track, scene, clip or device |

## Library and devices

| Tool | Purpose |
|---|---|
| `find_in_library` | Search Live's browser; all matches by default, optional `limit` and cache `refresh` |
| `choose_sound` | Choose sounds of Live, Packs and saved plug-in presets by role, genre and character, best first, with reasons; works without Live after `tonable learn-sounds` |
| `load_device` | Load a built-in device by name, or a preset by browser path, name or permitted file path |
| `read_device` | Parameters with Live display values; rack macros and chains; *new:* `settings` for devices with internals outside the parameters |
| `set_device_params` | Set named parameters using display text or raw values; report actual values |
| `update_device` | Enable, rename, move, change macro visibility/variations, mute or solo chains/pads |
| `inspect_preset_file` | Read devices, macros, chains and pads from `.adg`/`.adv` files without Live |

The first library search walks and caches the browser; it took about five seconds
in an earlier Live 12.4.16 run. Timing depends on installed content. Built-in
devices accept a position; presets load through the browser. Loading an instrument
can replace the existing instrument, which is reported in `replaced`. A preset for
the plug-in that is already on the track changes only its sound: the answer then has
`preset` and `kept_device`.

### Presets of Native Instruments synths

Live's browser does not show the factory presets of Native Instruments synths (`.nksf`
files). This command writes each one as a `.vstpreset` into the User Library:

```sh
tonable import-nks --dry-run
tonable import-nks
```

It looks in `/Library/Application Support/Native Instruments` on macOS; for another
place or system, give the folder. The files go to `Presets/Instruments/NKS/<plug-in>`,
with the type in the name, so `find_in_library` finds "massive x bass" (once with
`refresh`). Existing files are never changed. In Live, turn on the VST3 folders in
Settings -> Plug-Ins first.

Checked with Massive X, Absynth 6 and SuperStarSaw. Massive, Battery and Kontakt keep
sounds in other formats. For those, choose the sound in the plug-in once and save it
with the disk icon in the device's title bar; `load_device` loads it from then on.

### Choosing a sound

`find_in_library` finds sounds by name. `choose_sound` finds them by the job in the
track: a role (`bass`, `pad`, `riser`), a genre, and words such as `dark` or `soft`. It
knows the instruments of Live and its Packs, and the presets of Native Instruments
plug-ins in the User Library. Build its catalogue once, and again after you add presets
or Packs:

```sh
tonable learn-sounds
```

The command works on macOS. It takes three things and keeps them in
`~/.tonable/sounds.db`:

- The maker's tags. Live has them in the database of its browser, Kontakt in its own
  one, synth presets in the `.nksf` file.
- What each library was made for. This comes with Tonable (`src/tonable/sounds.json`).
- The short recording that the maker ships next to most sounds. Tonable
  measures how bright, low and wide it is and how fast it starts. For a sound without a
  recording, you can put your own in `~/.tonable/previews`, with the name of the preset
  file and `.wav`.

With the sound model (`tonable models`) `choose_sound` also finds similar sounds
(`like`). If you stop the command, the next run continues.

Tonable trains nothing on the recordings, and the catalogue stays on your computer. The
[Native Instruments licence](https://www.native-instruments.com/pages/end-user-license-agreements)
(3.1) forbids to use its products for training AI and for data mining. Measuring the
recordings may count as data mining too, so read the licence before you run the command.

A preset saved from Kontakt is found when its file name is `<sound> (Kontakt <library>
<type>).vstpreset`, with the sound's name as Kontakt shows it.

Numbers and tags do not say if a sound is good. Save the user's opinion with `taste` and
`sound`: then this sound and very similar ones move up or down.

| `configure_device` | *New.* Device-specific settings and actions that are not parameters; call it with only a target to list what that device offers |

`configure_device` covers Simpler (playback mode, sample, slices, reverse/crop/warp
actions), Wavetable (voices, oscillator wavetables, modulation matrix), Drift and
Meld voicing, Compressor sidechain source, EQ Eight modes, Hybrid Reverb impulse
responses, Roar, Shifter, Spectral Resonator, Looper, rack chains (color, choke
group, notes), Drum Rack pads and `copy_pad`, plug-in editors, and any device's
collapsed state and A/B compare. A pad writes to every chain on it. Names marked as
unverified in the module docstring come from the Live Object Model as remembered,
not from a probe.

## Clips and envelopes

| Tool | Purpose |
|---|---|
| `read_clip` | Read a clip (`track` + `slot`, or `clip` `t0/s2` / `t0/a1`) with loop, settings and all MIDI notes; audio clips add file, warp and markers |
| `write_clip` | Create or update a MIDI clip (also a timeline clip), replacing or adding notes; notes may carry *new:* `probability`, `velocity_deviation`, `release_velocity` |
| `edit_notes` | Delete, transpose, shift, quantize, set velocity or length, *new:* mute, unmute, probability, velocity deviation, release velocity; humanize drums from measured playing |
| `update_clip` | *New.* Name, color, mute, loop and markers, time signature, launch mode and quantization, legato, clip scale, groove, stop button; audio warping, warp mode, gain, pitch; actions fire, stop, crop, duplicate loop, quantize, clear envelopes, move playing position, warp markers |
| `create_audio_clip` | *New.* Put an audio file on an audio track, in a Session slot or at a bar |
| `convert_audio` | *New.* Audio to MIDI (drums, melody, harmony), to Simpler, to Drum Rack, slices to Drum Rack, pad to track |
| `read_envelope` | Read parameter automation points from a Session clip |
| `write_envelope` | Replace or clear mixer, device or macro automation; supports jumps and curves |

## Arrangement and grouped actions

| Tool | Purpose |
|---|---|
| `arrangement` | List timeline clips (with `t0/a1` addresses, types and take lanes); place a scene, copy or *new:* move clips, create/delete clips, *new:* add a take lane, add/rename/delete locators |
| `batch` | Run several commands in order as one undo step |

## Musical help

| Tool | Purpose |
|---|---|
| `music_guide` | Short production guides: `workflow`, `drums`, `harmony`, `melody_bass`, `sound`, `arrangement`, `mix`, `genres`, `songs`: numbers measured in real songs per `genre`, and `taste`; works without Live |
| `taste` | Read, add or remove notes about what the user likes, dislikes and names as a reference track; write down the sounds of a draft and tie opinions to them; works without Live |
| `listen` | Record the Main output in real time and measure loudness, true peak, frequency bands, stereo and each 8 bars; `measure` does the same for an audio clip, such as a reference track |
| `review_music` | Check MIDI in Session or Arrangement: flat velocity, equal bars, close chords in the low register, chord jumps, notes outside a given `key`, shared low end, sections without change; with `genre`, bass and melody parts that differ from most songs |

`review_music` reads notes and clip positions only. It cannot hear sound, does not
unroll loops, and its findings are hints, not errors. A steady one-note part (kick on
every beat, clap on 2 and 4, off-beat hat) may repeat; with `genre`, other drums may stay
the same as long as in half of its songs. A bass may stay off the beat when a kick clip
plays every beat; a kick in an audio clip is not seen. A clip's groove counts only
when the Set's groove amount is above 0. It stops after 100 clips and says
how many it skipped. The sources of the guides and their licenses are in
[knowledge](knowledge.md).

The taste profile is `~/.tonable/taste.json` on the user's computer. A note keeps the
user's own words, what they were about, and separately the assistant's guess about the
cause. `music_guide` puts the whole profile before `workflow` and a one-line reminder
before the other topics, so the assistant sees it before it writes. The profile holds
up to 60 notes. It does not change what `review_music` checks.

The journal of drafts is `~/.tonable/drafts.json`, also only on the user's computer. The
profile is text for the assistant; the journal is data to learn from later, and Tonable
itself trains nothing on it. `taste` with `action=draft` reads a saved `.als` file: which
presets and samples each audible track plays, with which effects, and when. An opinion
saved with `draft` is then tied to the tracks in `parts`, to everything that plays
at `at`, or to the whole draft. `subject` tells a complaint about the sound from one about
the notes or the mix. A draft that has opinions keeps its sounds: a changed Set needs a
new name. Limits: only the timeline is read, not Session clips; one tempo is assumed;
changes inside a preset and volume automation are not recorded; an instrument built by hand is known only by
its samples.

`listen` is for what Live cannot export: `start` adds an audio track `Tonable listen`
with input Resampling, records the Main output into its first slot and plays out loud.
`finish` stops, removes the track and measures the file, which stays in the project's
recorded samples. The limit is 10 minutes. The Arrangement loop is off during the
recording. With `from_bar` 2 or later, playback starts one bar earlier, and launch
quantization is 1 Bar until `finish`. Bar numbers assume one tempo. Loudness follows ITU-R BS.1770-4.

With `tracks` (for example `t0,t3`, at most 8), `start` also records those tracks one by
one, each into its own temporary track, after the track's volume and before the Main.
`finish` then gives loudness, bands and buzz for each, so you can find the track that
causes a problem. The recording starts at bar 2 or later: only while Live plays do all
clips begin together.

The recording of single tracks was tried in Live 12.4.17: all files began on the same
sample, and the single tracks added up to the Main recording.

### Studying a reference track

`listen` with `study` takes a finished track apart, or compares yours with it. It works
on a file path or an audio clip, without Live for paths. WAV and AIFF are read directly; MP3, M4A, FLAC and others are decoded by `afconvert`, a part of macOS (or
`ffmpeg`, if it is installed). The result is an estimate from the mixed sound:

- Reliable for steady 4/4 music with drums: tempo, sections, loudness, balance, width,
  and where hits fall in each frequency layer.
- Often uncertain: key of a track with few notes, half against double tempo, which beat
  starts the bar, the exact bass note under a kick. Such cases are listed in `unsure`.
- Not possible without `separate`: single instruments. The low layer is kick and bass
  together, and the mid layer mixes vocals, stabs and percussion. `low_notes_by_beat`
  helps with a kick on every beat: notes on the beat are mostly the kick, notes between
  are mostly the bass.

Some numbers follow what listeners complain about:

| Result | Complaint | Meaning |
|---|---|---|
| `punch_db` | weak kick | share of short hits in 50-1500 Hz; higher is punchier |
| `form.drops`, `lift_db` | weak drop | first 8 beats of the drop against the beat before |
| `change.longest_same_bars` | monotonous | longest stretch without a clear change |
| `change.bar_to_bar_db` | copied loop | below about 0.5, bars are copies of each other |
| `parts.buzz_db` | farting bass | flutter of the bass and low mids against the mix |

They were checked against the words of one listener about 26 drafts, and against 6
finished tracks. That is a small sample: use them as hints where to listen. Buzz is the
least certain: the worst places of finished tracks reached -9.1 dB, and drafts called
"farting" began at -9.0.

Save such a complaint with `taste` and add `measure`, `value` and `at`. From then on
`study` returns `past_complaints`: for each one, the number then, the number now, and
whether it is better or back.

With `reference`, `differences` lists at most 12 rows, the largest first. The limits and
the advice were chosen for Tonable. Audio is only read; nothing is uploaded.

### Optional: parts and style

Two models are not in the normal install, because they are large. Add the extra `models`
(about 1 GB on disk, more on Linux) and download the style model (282 MB):

```sh
uv tool install --python 3.11 'tonable[models] @ <wheel-URL>'
tonable models
```

From a checkout: `uv sync --python 3.11 --extra models` (onnxruntime has no build for the
newest Python), then `uv run tonable models`. In a client
configuration, put `tonable[models] @ <wheel-URL>` after `--from`.

- `study` with `separate: "true"` splits the track with
  [Demucs](https://github.com/adefossez/demucs) and adds `parts`: the bass line as notes
  per sixteenth, the pattern of kick, clap and hats, and buzz. It takes about a minute
  for a short track on four processor cores. The first use downloads 80 MB. The split audio
  is deleted; the numbers stay in `~/.tonable/studies`. A rumble under a techno kick is
  often split badly; then `bass_line` has no line and a low `follow`. The drum pattern
  shows only strong hits, and a kick's click can show up in the clap row. A low
  swell right after a kick counts as a second kick only if it has a click of its own.
- With `reference`, `style` tells how close the two tracks are: about 0.8 and more is the
  same style, below 0.65 another one. It hears genre and kind of sound, not quality.

The author of Demucs does not name a license for its weights, so check that before
commercial use. On Macs with an Intel processor only `style` works.

## Interface, grooves and the long tail

| Tool | Purpose |
|---|---|
| `app` | *New.* Live version, CPU load, open dialogs (read only), the current selection; select a track, scene, clip, device or parameter; show, hide, focus, scroll and zoom views; follow song and draw mode; status-bar message; browser preview |
| `groove` | *New.* List the groove pool and tune its grooves and the Set's groove amount; assign a groove to a clip with `update_clip` |
| `live_api` | *New.* Read, set or call any member of Live's object model by path, for what no dedicated tool covers |

`live_api` paths start at `song`, `app` or a Tonable address (`t0`, `rA`, `m`,
`t0/d1`, `s2` for a scene, `t0/s2` for a clip slot, `t0/a1` for a timeline clip)
and continue with `.member` steps; a number indexes a list
(`t0.mixer_device.sends.1`, `song.view.selected_track`). Operations are `info`,
`get`, `set`, `call` and `list`. `set` and `call` need `write: true` and are one
undo step; methods starting with `delete`, `remove`, `clear` or `stop_all` also
need `confirm: true`. Arguments are `[{"value": 4}, {"ref": "t0/d1"}]`. Names that
start with an underscore, modules, files and anything that is not a Live object
are never reachable. The Live-object test (class module `Live`/`Live.*`) is an
assumption checked only against stand-ins; if it fails in Live, `live_api` refuses
rather than opens too much. Prefer a dedicated tool when one exists.

`update_track` `solo: true` follows Live's exclusive solo preference: when it is on, the
other tracks and returns are unsoloed and listed in `unsoloed`. `solo: add` keeps them,
like Cmd+click. Live's API ignores the preference, so Tonable does this itself.

`batch` returns a result for each action. With `stop_on_error: true`, it stops at
the first failed action; it does not roll back earlier successful actions. Nested
batches and script reloads are excluded. `review_music`, `music_guide`, `live_status`,
`inspect_preset_file`, `listen` and `edit_notes` `humanize` run outside Live, so the
batch is split around them; edits on both sides are separate undo steps, and the answer
says so. `listen` `start` and `finish` must be the last action.

## Examples

These are tool names and JSON arguments, not shell commands. Use a disposable Set
and replace addresses with those returned by `read_set` or `create_track`.

Create a MIDI track with `create_track`:

```json
{"kind": "midi", "name": "Sketch"}
```

If it returns `t2`, call `write_clip`:

```json
{
  "track": "t2",
  "slot": 0,
  "name": "Sketch chord",
  "length_beats": 16,
  "mode": "replace",
  "notes": [
    {"pitch": "C3", "start": 0, "length": 4, "velocity": 90},
    {"pitch": "E3", "start": 0, "length": 4, "velocity": 90},
    {"pitch": "G3", "start": 0, "length": 4, "velocity": 90}
  ]
}
```

Read it back with `read_clip`:

```json
{"track": "t2", "slot": 0}
```

Search with `find_in_library`, then pass a returned path to `load_device`:

```json
{"query": "Electric Bass", "limit": 10}
```

Write a volume ramp with `write_envelope`:

```json
{
  "track": "t2",
  "slot": 0,
  "parameter": "volume",
  "points": [{"time": 0, "value": "-18 dB"}, {"time": 16, "value": "-6 dB"}]
}
```

## Values and errors

- Mixer values accept numbers or display text: `-6`, `"-6"` and `"-6 dB"` for
  volume; `"25L"`, `"C"` and `"30R"` for pan. Device parameters accept display
  values such as `"400 ms"` and `"On"` where Live supports them. Text without a unit
  is read as shown too: `"95"` on a knob in percent is 95 %. `"raw 0.95"` is the raw
  value that `read_device` lists.
- Optional fields accept `null` and `""` as omitted; clearing operations are
  documented explicitly, such as empty `points` clearing an envelope.
- Invalid notes, parameters or batch actions are reported individually. Other
  valid items can still be applied; inspect `rejected` and per-action errors.
- `timeout_not_started` means the queued command was cancelled before execution.
  For `timeout_running` or `connection_lost`, read the state before retrying.

## Limitations

- Places folders were not visible through the Python browser API in Live
  12.4.16. Put presets in User Library or Packs. Offline preset inspection also
  allows Core Library; its discovery currently assumes the standard macOS Live
  12 Suite application path.
- Direct MIDI CC envelopes are unavailable. For sustain, use CC Control before
  the instrument and automate Custom A; verify in Live that it targets CC 64.
- Arrangement automation cannot be read back. Session envelopes can be copied
  with clips using `arrangement` actions `place_scene` or `copy_clip`. Envelopes
  (`read_envelope`, `write_envelope`) work on Session clips only.
- Saving Sets, exporting audio (`listen` records it instead) and freezing or flattening tracks are not exposed by
  Live's Python API. `read_track` shows whether a track is frozen.
- Live cannot create or remove grooves or tuning systems, or clear a clip's groove.
  Group tracks cannot be created from a script; an existing group can be folded.
- A track's monitoring state is not part of Live's undo history: `undo` does not
  bring it back. Everything else Tonable writes is, and a `batch` is one step.
- `app` never presses a dialog button, and selection or view changes are not undo
  steps. Conversions in `convert_audio` finish a moment after the answer: call
  `read_set` to find the new track.
- `move_clip` copies and deletes, so it refuses a new place that overlaps the clip's
  own span, and the copy replaces timeline clips under its new span.
- Clip follow actions are not exposed by Live 12.4.16's Python API (neither on the
  clip nor on the slot), so Tonable cannot read or set them.
- Members that older Live versions lack (take lanes, Link, `capture_midi`) answer with a "this Live does not have it" line, not an
  error that stops the other fields.
