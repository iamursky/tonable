"""Measure how drummers play, from the Groove MIDI Dataset, into tonable/feel.json.

The dataset is not part of this repository. Get the MIDI-only archive from
https://magenta.tensorflow.org/datasets/groove, unpack it, and run:

    uv run --with mido python scripts/groove_stats.py path/to/groove

Only medians over many recordings are stored, no notes. Dataset: Gillick et al.,
"Learning to Groove with Inverse Sequence Transformations", ICML 2019, CC BY 4.0.
"""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import mido
import numpy as np

OUT = Path(__file__).resolve().parents[1] / "src/tonable/feel.json"
# Pads of the Roland TD-11 kit in the recordings.
ROLES = {36: "kick", 37: "snare", 38: "snare", 40: "snare"}
ROLES |= dict.fromkeys((22, 26, 42, 46, 51, 53, 59), "cymbal")
MIN_FILES, MIN_DRUMMERS = 10, 3  # for a style of its own
MIN_STRAIGHT = 2 / 3  # a mostly swung style (jazz) does not fit a 16th grid
MIN_CELL = 5  # recordings behind one number
MIN_HITS = 8  # hits of one recording behind one number


def read(path):
    """[(beat, role, velocity)] of one recording."""
    midi = mido.MidiFile(path)
    hits = []
    for track in midi.tracks:
        ticks = 0
        for message in track:
            ticks += message.time
            if message.type == "note_on" and message.velocity:
                role = ROLES.get(message.note)
                if role:
                    hits.append((ticks / midi.ticks_per_beat, role, message.velocity))
    return hits


def eighth(hits):
    """Where the off-beat 8th sits in the beat: 0.5 is straight, 0.667 is triplets."""
    beats = np.array([beat for beat, role, _ in hits if role == "cymbal"])
    if not len(beats):
        return None
    on = beats - np.round(beats)
    lead = np.median(on[np.abs(on) < 0.15]) if (np.abs(on) < 0.15).any() else 0
    off = (beats - lead) % 1
    off = off[(off > 0.4) & (off < 0.8)]
    return float(np.median(off)) if len(off) >= 16 else None


def is_straight(hits, swing):
    beats = np.array([beat for beat, _, _ in hits])
    to_16th = np.abs(beats * 4 - np.round(beats * 4)).mean() / 4
    to_triplet = np.abs(beats * 3 - np.round(beats * 3)).mean() / 3
    return to_16th < to_triplet and (swing is None or swing < 0.56)


def measure(hits, bpm):
    """One recording: offset and relative velocity per role and 16th, and the spread.

    Offsets are against the recording's own median, so a drummer who plays ahead of
    the click (or a delay in the recording) does not count.
    """
    ms = 60000 / bpm
    steps = [round(beat * 4) for beat, _, _ in hits]
    late = [(h[0] - s / 4) * ms for h, s in zip(hits, steps, strict=True)]
    late = np.array(late) - np.median(late)
    cells = defaultdict(list)
    for hit, step, offset in zip(hits, steps, late, strict=True):
        cells[hit[1], step % 4].append((offset, hit[2]))
    cells = {k: np.median(v, 0) for k, v in cells.items() if len(v) >= MIN_HITS}
    loudest = {}
    for (role, _), (_, velocity) in cells.items():
        loudest[role] = max(loudest.get(role, 0), velocity)
    # What is left after the pattern: moments (all drums together) and single hits.
    moments, bars = defaultdict(dict), defaultdict(list)
    velocity = []
    for hit, step, offset in zip(hits, steps, late, strict=True):
        if (hit[1], step % 4) in cells:
            mid = cells[hit[1], step % 4]
            moments[step][hit[1]] = offset - mid[0]
            bars[step // 16].append(offset - mid[0])
            velocity.append((hit[2] - mid[1]) / loudest[hit[1]])
    pairs = [
        m["kick"] - m["cymbal"]
        for m in moments.values()
        if "kick" in m and "cymbal" in m
    ]
    single = np.std(pairs) / 2**0.5 if len(pairs) >= 16 else None
    # Without the slow drift of a bar: other tracks in a Set stay on the grid.
    around = [o - np.mean(bar) for bar in bars.values() if len(bar) > 4 for o in bar]
    return {
        "cells": {
            k: (offset, vel / loudest[k[0]]) for k, (offset, vel) in cells.items()
        },
        "single_ms": single,
        "total_ms": float(np.std(around)) if around else None,
        # Half the distance from the 16th to the 84th percentile: hard and ghost hits
        # share a pad, so a standard deviation would be too wide.
        "velocity": float(np.subtract(*np.percentile(velocity, [84, 16])) / 2)
        if velocity
        else None,
    }


def summarise(files):
    def median(key):
        values = [f[key] for f in files if f[key] is not None]
        return float(np.median(values))

    offsets, velocity = {}, {}
    for role in ("kick", "snare", "cymbal"):
        offsets[role], velocity[role] = [], []
        for step in range(4):
            found = [
                f["cells"][role, step] for f in files if (role, step) in f["cells"]
            ]
            enough = len(found) >= MIN_CELL
            mid = np.median(found, 0) if enough else (None, None)
            offsets[role].append(round(float(mid[0]), 1) if enough else None)
            velocity[role].append(round(float(mid[1]), 2) if enough else None)
    single, total = median("single_ms"), median("total_ms")
    return {
        "recordings": len(files),
        "drummers": len({f["drummer"] for f in files}),
        "offset_ms": offsets,
        "velocity": velocity,
        "single_ms": round(single, 1),
        "together_ms": round(max(total**2 - single**2, 0) ** 0.5, 1),
        "velocity_spread": round(median("velocity"), 2),
    }


def main(root):
    root = Path(root)
    styles, swings, kicks = defaultdict(list), defaultdict(list), defaultdict(list)
    played = defaultdict(int)
    with open(root / "info.csv", newline="") as file:
        rows = [
            row
            for row in csv.DictReader(file)
            if row["beat_type"] == "beat" and row["time_signature"] == "4-4"
        ]
    for row in rows:
        style = row["style"].split("/")[0]
        hits = read(root / row["midi_filename"])
        if not hits:
            continue
        played[style] += 1
        swing = eighth(hits)
        if swing is not None:
            swings[style].append(swing)
        if is_straight(hits, swing):
            result = measure(hits, float(row["bpm"]))
            styles[style].append(result | {"drummer": row["drummer"]})
            bars = max(beat for beat, _, _ in hits) / 4
            steps = {round(beat * 4) for beat, role, _ in hits if role == "kick"}
            grid = np.bincount([s % 16 for s in steps] or [0], minlength=16) / bars
            kicks[style].append(grid)
    out = {
        "source": "Groove MIDI Dataset 1.0.0, Google LLC, CC BY 4.0; medians per "
        "16th of the beat, computed by scripts/groove_stats.py",
        "any": summarise([f for files in styles.values() for f in files]),
        "styles": {},
    }
    for style, files in sorted(styles.items()):
        drummers = {f["drummer"] for f in files}
        if (
            len(files) >= max(MIN_FILES, MIN_STRAIGHT * played[style])
            and len(drummers) >= MIN_DRUMMERS
        ):
            out["styles"][style] = summarise(files)
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rows)} recordings read, {out['any']['recordings']} straight ones used")
    for style in sorted(swings):
        if len(swings[style]) >= MIN_FILES:
            low, mid, high = np.percentile(swings[style], [25, 50, 75])
            print(f"off-beat 8th, {style}: {mid:.3f} ({low:.3f}-{high:.3f})")
    for style in out["styles"]:
        share = np.mean(kicks[style], 0)
        best = sorted(range(16), key=lambda s: -share[s])[:6]
        text = ", ".join(f"{s / 4:g} ({share[s]:.0%})" for s in best)
        print(f"kick, {style}: {text}")


if __name__ == "__main__":
    main(*sys.argv[1:])
