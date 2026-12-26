Tonable connects a local MCP client to Ableton Live 12.4+ through 35 tools.

New in 0.7.0: help with the music itself, not only with Live.

- `music_guide`: short guides on drums, harmony, melody and bass, sound, arrangement,
  mix and genres, and numbers measured in real songs.
- `review_music`: checks the written MIDI for common weak points.
- `listen`: records what Live plays and measures loudness, peaks, frequency balance and
  stereo. With `action=study` it takes a finished track apart and compares yours with it.
- `edit_notes` with `action=humanize`: gives drums the timing and velocity of real drummers.
- `taste`: remembers what you like and dislike in music. The notes stay in
  `~/.tonable/taste.json` on your computer; your MCP client may send them to its model
  provider.

Fixed:

- `batch` now runs `review_music`, `listen`, `music_guide`, `taste` and `humanize`. Edits
  before and after them are separate undo steps.
- `update_track` with `solo: true` follows Live's exclusive solo setting; `solo: add` keeps
  the other solos.
- `set_device_params`: a number without a unit is read as the value Live shows, so `95` on
  a percent knob is 95 %. Use `raw 0.95` for a raw value.
- `review_music` reports fewer false problems.

**Not tested in real Live yet:** the solo, `raw` and `batch` changes above. They were tested
only with a fake Live. Please check them in a disposable Set first.

**Update both parts.** The Remote Script changed: after you install the new package, run
`tonable install --replace` and restart Live.

**License.** The code is under MIT. The folder `src/tonable/noncommercial/` (in the wheel:
`tonable/noncommercial/`) is not: it holds chord numbers computed from the Chordonomicon
dataset, under CC BY-NC 4.0, for non-commercial use only. For commercial use, delete
`chords.json` there; the rest of Tonable works without it. Sources of the other numbers are
in `THIRD_PARTY_NOTICES.md`.

This release includes a Python wheel and source archive. No repository checkout
is needed: use `uvx --python 3.11 --from <wheel-path-or-URL> tonable serve`, or
install the wheel with `uv tool install --python 3.11 <wheel-path-or-URL>`.

Use `tonable libraries` to find a User Library, then `tonable install --dry-run`
to review the destination. `--user-library PATH` selects an explicit folder;
`--replace` permits replacement. Installation does not contact Live unless you
add `--reload`.

CI checks Python 3.11 and 3.13 on Linux and macOS, builds and validates both
archives, tests the extracted source, and checks installation and discovery of
35 MCP tools outside the checkout. These are synthetic tests; they do not replace
manual checks in a disposable Live Set. The Live workflow is validated on macOS;
Windows Live support remains unverified.

See the README for installation and client configuration. Registry installation
is available only after the separate PyPI publication succeeds. License and
upstream notices are included in both distributions.
