"""Give drum notes on the grid the small timing and velocity changes of a drummer.

The numbers in feel.json are medians over recordings of the Groove MIDI Dataset
(Google LLC, CC BY 4.0). scripts/groove_stats.py computes them.
"""

import json
from functools import cache
from importlib.resources import files
from random import Random

STYLES = ("any", "funk", "hiphop", "latin", "neworleans", "pop", "rock", "soul")
ON_GRID = 0.02  # beats; a note farther from its 16th was placed there on purpose
FLAT = 5  # velocities of one drum within this range have no shape yet

# Words in pad names first: kits put drums on different notes. Then General MIDI.
WORDS = (
    ("cymbal", ("hat", "hh", "ride", "shaker", "tamb")),
    ("snare", ("snare", "clap", "rim", "stick", "sd")),
    ("kick", ("kick", "bass drum", "bd")),
)
NUMBERS = {35: "kick", 36: "kick"}
NUMBERS |= dict.fromkeys((37, 38, 39, 40), "snare")
NUMBERS |= dict.fromkeys((42, 44, 46, 51, 53, 54, 59), "cymbal")


@cache
def _data():
    text = files("tonable").joinpath("feel.json").read_text(encoding="utf-8")
    return json.loads(text)


def role(midi, pads):
    """kick, snare, cymbal, or None for another drum. pads: {MIDI note: pad name}"""
    name = pads.get(midi, "").lower()
    for found, words in WORDS:
        if any(word in name for word in words):
            return found
    return None if name else NUMBERS.get(midi)


def humanize(notes, tempo, style="any", amount=0.5, pads=None):
    """(new notes, number changed). The same input always gives the same result."""
    data = _data()
    common = data["any"]
    feel = common if style == "any" else data["styles"][style]
    pads = pads or {}
    beats_per_ms = tempo / 60000
    # Seeded by the notes, so a repeated call does not surprise anybody.
    random = Random(repr([(n["midi"], n["start"], n["velocity"]) for n in notes]))
    roles = {n["midi"]: role(n["midi"], pads) for n in notes}

    played = {}
    for note in notes:
        played.setdefault(note["midi"], []).append(note["velocity"])
    flat = {midi for midi, v in played.items() if max(v) - min(v) <= FLAT}

    def number(kind, drum, step):
        value = feel[kind][drum][step]
        return common[kind][drum][step] if value is None else value

    together, out, changed = {}, [], 0
    for note in notes:
        step = round(note["start"] * 4)
        if abs(note["start"] - step / 4) > ON_GRID:
            out.append(note)
            continue
        drum = roles[note["midi"]]
        # Drums of one moment move together, then each a little on its own.
        if step not in together:
            together[step] = _spread(random, feel["together_ms"])
        offset = together[step] + _spread(random, feel["single_ms"])
        velocity = note["velocity"]
        change = _spread(random, feel["velocity_spread"])
        if drum:
            offset += number("offset_ms", drum, step % 4)
            if note["midi"] in flat:
                change += number("velocity", drum, step % 4) - 1
        start = max(0.0, note["start"] + offset * amount * beats_per_ms)
        velocity = min(127.0, max(1.0, velocity * (1 + change * amount)))
        out.append({**note, "start": round(start, 4), "velocity": round(velocity)})
        changed += 1
    return out, changed


def _spread(random, sd):
    """A normal random number, cut at two deviations: one far hit sounds wrong."""
    return min(2 * sd, max(-2 * sd, random.gauss(0, sd)))
