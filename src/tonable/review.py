"""Simple checks of the notes in a Set, for the review_music tool.

Pure functions over what read_clip and arrangement list return. They find patterns that
often make a part sound mechanical or muddy. They do not judge taste, and they know
nothing about the sound.
"""

import math
import re

EPSILON = 1e-3
LOW_LIMIT = 48  # C2 with C3 = 60: close intervals below it sound muddy
MIN_NOTES = 8  # note starts needed before flat velocity is worth a word
SAME_BARS = 4  # this many equal bars in a row are reported
KICKS = (35, 36)  # B0 and C1, the kick pads of a Drum Rack
STEADY_SHARE = 0.75  # of the beats: a kick may drop out for a fill
LONG_BARS = 16  # longer without any change on the timeline is reported

ROOTS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SCALES = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "phrygian dominant": (0, 1, 4, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "locrian": (0, 1, 3, 5, 6, 8, 10),
    "harmonic minor": (0, 2, 3, 5, 7, 8, 11),
    "melodic minor": (0, 2, 3, 5, 7, 9, 11),
    "major pentatonic": (0, 2, 4, 7, 9),
    "minor pentatonic": (0, 3, 5, 7, 10),
}


def parse_key(text):
    """'F# minor' -> the set of its pitch classes. ValueError when not understood."""
    match = re.fullmatch(r"\s*([A-Ga-g])([#b]?)\s+(.+?)\s*", text)
    scale = SCALES.get(" ".join(match[3].lower().split())) if match else None
    if scale is None:
        raise ValueError(
            f"key {text!r} not understood: use a root and a scale, e.g. 'A minor'. "
            "Scales: " + ", ".join(SCALES)
        )
    root = ROOTS[match[1].upper()] + {"#": 1, "b": -1, "": 0}[match[2]]
    return {(root + step) % 12 for step in scale}


def bar_beats(signature):
    """'6/8' -> 3.0 quarter notes."""
    top, bottom = signature.split("/")
    return int(top) * 4.0 / int(bottom)


def heard_notes(clip):
    """The notes that play: not muted and starting inside the loop (or the markers of
    a clip that does not loop). Starts are counted from there."""
    loop = clip.get("loop") or {}
    start = loop.get("start_beats")
    if start is None:
        start = (clip.get("settings") or {}).get("start_marker") or 0.0
    end = loop.get("end_beats", start + clip["length_beats"])
    return [
        {**note, "start": note["start"] - start}
        for note in clip.get("notes") or []
        if not note.get("mute") and start - EPSILON <= note["start"] < end - EPSILON
    ]


def _steady(notes):
    """One pitch, evenly spaced by 1 or 2 beats: a four-on-the-floor kick, a clap on 2
    and 4, an off-beat hat. Such a part is meant to be the same all the time."""
    if len({note["midi"] for note in notes}) != 1:
        return False
    starts = sorted(note["start"] for note in notes)
    gaps = {round(b - a, 2) for a, b in zip(starts, starts[1:], strict=False)}
    return gaps in ({1.0}, {2.0})


def holds_the_beat(clip, drums):
    """True for a kick on (nearly) every beat: the kick pads of a Drum Rack, or a
    clip with one pitch that plays the beats and little else."""
    notes = heard_notes(clip)
    if drums:
        notes = [note for note in notes if note["midi"] in KICKS]
    elif len({note["midi"] for note in notes}) != 1:
        return False
    starts = [note["start"] for note in notes]
    on = {round(start) for start in starts if abs(start - round(start)) < 0.05}
    enough = len(on) >= max(4, STEADY_SHARE * clip["length_beats"])
    return enough and (drums or len(on) >= STEADY_SHARE * len(starts))


def review_clip(clip, drums, bar, key=None, usual_run=None):
    """Findings for one MIDI clip, as {"what", "try"}.

    `usual_run` is (bars, genre): how long drums of that genre stay the same.
    """
    notes = heard_notes(clip)
    if not notes:
        return [_finding("no notes play in this clip", "write notes or delete it")]
    out = []
    if not _steady(notes):
        out += _velocity(notes, clip)
        out += _repetition(
            notes, clip["length_beats"], bar, usual_run if drums else None
        )
    if not drums:
        out += _low_intervals(notes) + _chord_jumps(notes)
        if key is not None:
            out += _outside_key(notes, key)
    return out


def _finding(what, advice):
    return {"what": what, "try": advice}


def _velocity(notes, clip):
    if (clip.get("settings") or {}).get("groove"):
        return []
    if len({note["start"] for note in notes}) < MIN_NOTES:
        return []
    if any(note.get("velocity_deviation") for note in notes):
        return []
    values = [note["velocity"] for note in notes]
    if max(values) - min(values) > 4:
        return []
    return [
        _finding(
            f"all {len(notes)} notes have almost the same velocity "
            f"({min(values):g}-{max(values):g})",
            "accent strong beats, play weak ones softer; a steady kick can stay flat",
        )
    ]


def _repetition(notes, length, bar, usual_run):
    count = math.ceil(length / bar - EPSILON)
    bars = [set() for _ in range(count)]
    for note in notes:
        index = int((note["start"] + EPSILON) / bar)
        place = round(note["start"] - index * bar, 2)
        bars[index].add((note["midi"], place, round(note["length"], 2)))
    first, best, best_first = 0, 0, 0
    for index in range(1, count + 1):
        if index == count or bars[index] != bars[first]:
            if bars[first] and index - first > best:
                best, best_first = index - first, first
            first = index
    if best < SAME_BARS or (usual_run and best <= usual_run[0]):
        return []
    usual = (
        f"; in half of the {usual_run[1]} songs the drums never stay the same for more "
        f"than {usual_run[0]:g} bars"
        if usual_run
        else ""
    )
    return [
        _finding(
            f"bars {best_first + 1}-{best_first + best} have exactly the same notes"
            + usual,
            "change one thing in the last bar of each 4 or 8: a fill, a gap, one note",
        )
    ]


def _chords(notes):
    """[(start, sorted pitches)] of the notes that start together."""
    groups = {}
    for note in notes:
        groups.setdefault(round(note["start"], 2), set()).add(note["midi"])
    return [(start, sorted(groups[start])) for start in sorted(groups)]


def _low_intervals(notes):
    hits = [
        start
        for start, pitches in _chords(notes)
        if any(
            low < LOW_LIMIT and high - low <= 4
            for low, high in zip(pitches, pitches[1:], strict=False)
        )
    ]
    if not hits:
        return []
    return [
        _finding(
            f"{len(hits)} chord(s) have notes a third or closer below C2, first at "
            f"beat {hits[0]:g}",
            "keep only a root, fifth or octave down there and move the rest up",
        )
    ]


def _chord_jumps(notes):
    chords = [pitches for _, pitches in _chords(notes) if len(pitches) >= 3]
    moves = [
        sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)
        for a, b in zip(chords, chords[1:], strict=False)
        if a != b and len(a) == len(b)
    ]
    if len(moves) < 3 or sum(moves) / len(moves) <= 3.5:
        return []
    return [
        _finding(
            f"chord voices move {sum(moves) / len(moves):.1f} semitones on average at "
            "each change",
            "use inversions and keep common notes, unless parallel chords are the "
            "style",
        )
    ]


def _outside_key(notes, key):
    outside = [note for note in notes if note["midi"] % 12 not in key]
    if not outside:
        return []
    names = sorted({note["pitch"].rstrip("-0123456789") for note in outside})
    return [
        _finding(
            f"{len(outside)} of {len(notes)} notes are outside the key: "
            + ", ".join(names),
            "check that each one is a wanted passing note or borrowed chord",
        )
    ]


def low_overlap(clips):
    """Findings for clips of one scene that play low notes at the same time.

    `clips` is [(track name, read_clip answer)] without drums. Loops are not unrolled:
    only the first pass of each clip is compared.
    """
    low = [
        (name, [n for n in heard_notes(clip) if n["midi"] < LOW_LIMIT])
        for name, clip in clips
    ]
    out = []
    for i, (first, a) in enumerate(low):
        for second, b in low[i + 1 :]:
            shared = sum(any(_overlap(x, y) for y in b) for x in a)
            if shared:
                out.append(
                    _finding(
                        f"{first} and {second} play below C2 at the same time "
                        f"({shared} note(s) of {first})",
                        "leave the low end to one of them, or move one up an octave",
                    )
                )
    return out


def _overlap(x, y):
    return (
        x["start"] < y["start"] + y["length"] - EPSILON
        and y["start"] < x["start"] + x["length"] - EPSILON
    )


def review_timeline(tracks, bar):
    """(sections, findings) from the tracks of `arrangement` list.

    A section is a stretch in which the same clips play.
    """
    spans = [
        (clip["start_beats"], clip["end_beats"], track["name"])
        for track in tracks
        for clip in track["clips"]
        if not clip.get("muted")
    ]
    if not spans:
        return [], []
    borders = sorted({0.0} | {s for s, _, _ in spans} | {e for _, e, _ in spans})
    sections, findings = [], []
    for start, end in zip(borders, borders[1:], strict=False):
        playing = sorted({name for s, e, name in spans if s < end and e > start})
        bars, at = round((end - start) / bar, 2), round(start / bar + 1, 2)
        sections.append({"from_bar": at, "bars": bars, "playing": playing})
        if not playing and bars > 1:
            findings.append(
                _finding(
                    f"nothing plays for {bars:g} bars from bar {at:g}",
                    "fill it, close it, or keep it if the silence is wanted",
                )
            )
        elif playing and bars > LONG_BARS:
            findings.append(
                _finding(
                    f"no clip starts or ends for {bars:g} bars from bar {at:g}",
                    "add, remove or vary a part every 8 bars, unless the clips or "
                    "automation already change inside",
                )
            )
    names = {name for _, _, name in spans}
    if len(names) >= 3 and all(len(s["playing"]) == len(names) for s in sections):
        findings.append(
            _finding(
                "every track plays from start to end",
                "take parts out of the intro, breaks and outro so the main part is "
                "bigger",
            )
        )
    return sections, findings
