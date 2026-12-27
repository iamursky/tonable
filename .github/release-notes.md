Tonable connects a local MCP client to Ableton Live 12.4+ through 35 tools.

New in 0.8.0: Tonable hears more in a reference track and in its own drafts.

- `listen` `study` also measures how hard the kick hits, how strongly each drop enters, the
  longest stretch without a change, and whether bars are copies of each other.
- `taste` can keep a number of the draft with a complaint. For each new draft, `study`
  then says if that complaint is fixed or back.
- `listen` `start` with `tracks` records single tracks next to the Main output, to find the
  one that buzzes or is too loud.
- Optional extra `models`, about 1 GB: `study` with `separate` splits a track and gives the
  bass line, the drum pattern and buzz; with `reference` it tells how close the styles
  are. See [the tools page](https://github.com/iamursky/tonable/blob/main/docs/tools.md#optional-parts-and-style).
  The normal install stays small. The author of Demucs names no license for its weights;
  they are not included.
- `update_track` `input` accepts another track by its address, such as `t3`.

The new numbers were checked against one listener's words about 26 drafts. They are hints
where to listen, not verdicts. Recording single tracks was checked in real Live 12.4.17.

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
35 MCP tools outside the checkout. These are synthetic tests; they do not replace
manual checks in a disposable Live Set. The Live workflow is validated on macOS;
Windows Live support remains unverified.

See the README for installation and client configuration. Registry installation
is available only after the separate PyPI publication succeeds. License and
upstream notices are included in both distributions.
