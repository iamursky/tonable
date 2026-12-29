Tonable connects a local MCP client to Ableton Live 12.4+ through 36 tools.

New in 0.9.0: presets of Native Instruments synths, and plug-in presets in general.

- The new command `tonable import-nks` writes the factory presets of Native Instruments
  synths into your User Library as `.vstpreset` files, so `find_in_library` and
  `load_device` can use them. `--dry-run` only shows the count. It never changes existing
  files.
- `find_in_library` finds `.vstpreset` files and shows each preset once.
- `load_device` no longer warns when a preset goes into the plug-in that is already on the
  track. The answer has `kept_device`: only the sound changed.

Checked in real Live 12.4.17 on macOS with Massive X, Absynth 6 and SuperStarSaw: 781
presets imported, 36 of them loaded and played. Massive, Battery and Kontakt keep sounds in
other formats, so the command does not import them. See
[the tools page](https://github.com/iamursky/tonable/blob/v0.9.0/docs/tools.md#presets-of-native-instruments-synths).

**Update both parts.** The Remote Script must have the same version as the package: after
you install the new package, run `tonable install --replace` and restart Live. Coming from
0.6.1 or older, read the [0.7.0](https://github.com/iamursky/tonable/releases/tag/v0.7.0) and
[0.7.1](https://github.com/iamursky/tonable/releases/tag/v0.7.1) notes too.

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
36 MCP tools outside the checkout. These are synthetic tests; they do not replace
manual checks in a disposable Live Set. The Live workflow is validated on macOS;
Windows Live support remains unverified.

See the README for installation and client configuration. Registry installation
is available only after the separate PyPI publication succeeds. License and
upstream notices are included in both distributions.
