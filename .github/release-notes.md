Tonable connects a local MCP client to Ableton Live 12.4+ through 35 tools.

New in 0.7.1: dark / acid techno and afro house.

- `music_guide` now covers a techno rumble made from the kick, techno bass between the
  kicks, a 12-step line over 16-step drums, a starting point for an acid sound, the 3-step
  kick and the afro house bass that answers it.
- `review_music` accepts `phrygian dominant` as a key, for example `G phrygian dominant`.

**Not tested in real Live yet:** the new settings in the guides. They are starting points:
listen and adjust. From 0.7.0, the exclusive solo, `raw` values and `batch` with the music
tools were also tested only with a fake Live when it came out.

**Update both parts.** The Remote Script must have the same version as the package: after
you install the new package, run `tonable install --replace` and restart Live. Coming from
0.6.1 or older, read the [0.7.0 notes](https://github.com/iamursky/tonable/releases/tag/v0.7.0)
too.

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
