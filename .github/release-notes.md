Tonable connects a local MCP client to Ableton Live 12.4+ through 36 tools.

New in 0.10.0: Tonable chooses sounds for a job, and keeps a journal of your drafts.

- The new tool `choose_sound` takes a role (bass, pad, riser), a genre and words such as
  dark or soft, and returns the best sounds of Live, its Packs and your Native Instruments
  presets, with the reasons. It can also find sounds similar to another one.
- The new command `tonable learn-sounds` (macOS) builds the catalogue for it from the
  makers' tags and from simple measurements of the short recordings that come with the
  sounds. Run it once, and again after you add presets or Packs. The catalogue stays on
  your computer.
- `taste` can keep an opinion about one sound: `choose_sound` then moves it up or down.
- `taste` with `action=draft` writes down which sounds a saved Live Set plays, and ties
  your words about the draft to them. The journal stays on your computer.

Read the licence of your sounds before you run `learn-sounds`. The Native Instruments
licence (3.1) forbids data mining and training AI with its products. Tonable trains
nothing, but measuring the recordings may count as data mining. See
[the tools page](https://github.com/iamursky/tonable/blob/v0.10.0/docs/tools.md#choosing-a-sound).

Checked with 20,270 sounds on one Mac; two chosen sounds were loaded and played in Live
12.4.17. Nobody has judged the choice by ear. The journal was read from 19 real Sets, but
not from a Set with Kontakt.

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
