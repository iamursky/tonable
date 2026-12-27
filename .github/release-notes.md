Tonable connects a local MCP client to Ableton Live 12.4+ through 35 tools.

Fixed in 0.8.2: two measures of `listen` with `action=study`.

- `punch_db` and the drop entry no longer depend on the sample rate. A 48 kHz file had a
  punch 0.4 to 0.7 dB higher than the same sound at 44.1 kHz.
- With `separate`, the tail of a kick no longer counts as a second kick in the drum
  pattern.

If you saved such numbers in the taste profile from 48 kHz files, measure them again.
Tried on finished tracks and drafts, not in Live. For the larger changes read the
[0.8.0 notes](https://github.com/iamursky/tonable/releases/tag/v0.8.0) and the
[0.8.1 notes](https://github.com/iamursky/tonable/releases/tag/v0.8.1).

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
