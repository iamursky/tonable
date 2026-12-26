"""What real songs do, as text for music_guide and as limits for review_music.

songs.json holds percentiles over songs of the Lakh MIDI Dataset (Colin Raffel, CC BY
4.0), computed by scripts/song_stats.py. noncommercial/chords.json holds chord numbers
from Chordonomicon; that file is CC BY-NC 4.0, not MIT, and everything here works
without it.
"""

import json
import re
from functools import cache
from importlib.resources import files

GENRES = (
    "any",
    "electronic",
    "hiphop",
    "rnb",
    "pop",
    "rock",
    "metal",
    "country",
    "latin",
    "jazz",
    "reggae",
)
MIN_NOTES = 16  # fewer notes say little about a part
MIN_SHARE = 0.15  # a drum position in fewer bars is left out of the guide
ROLES = (
    (
        "bass",
        re.compile(r"(?<![a-z])(sub ?bass|bass(line)?|808|sub)(?![a-z]| ?drum)", re.I),
    ),
    (
        "melody",
        re.compile(r"(?<![a-z])(lead|melody|vocals?|topline|hook)(?![a-z])", re.I),
    ),
)


@cache
def _load(name):
    path = files("tonable").joinpath(name)
    return json.loads(path.read_text(encoding="utf-8"))["genres"]


def _chords():
    try:
        return _load("noncommercial/chords.json")
    except FileNotFoundError:
        return {}


def _part(genre, part):
    """(numbers, genre they are from): a genre with too few songs falls back to all."""
    found = _load("songs.json").get(genre, {}).get(part)
    return (found, genre) if found else (_load("songs.json")["any"][part], "any")


# --- guide -------------------------------------------------------------------


def guide(genre):
    """Markdown with the numbers of one genre."""
    form, source = _part(genre, "form")
    out = [
        f"# What songs do: {genre}",
        "Medians over songs, with the middle half of the songs in brackets. They show "
        "what is usual, not what is good: leave them on purpose, not by accident. The "
        "notes and the form come mostly from songs before 2010; for a newer style a "
        "reference track says more.",
        f"## Form ({_count(form, source)})",
        f"- Tempo {_range(form['bpm'])} BPM, length {_range(form['bars'])} bars or "
        f"{_range(form['minutes'], 1)} minutes.",
        f"- {_range(form['parts'])} parts in the song, {_range(form['parts_at_once'])} "
        f"at the same time. The first 4 bars have {_percent(form['start_share'])} of "
        "the parts of the fullest place.",
        f"- A part enters or leaves at {_percent(form['blocks_with_change'])} of the "
        f"4-bar borders, {_range(form['parts_that_change'], 1)} parts at once.",
    ]
    out += _drums(genre) + _bass(genre) + _melody(genre) + _voicing(genre)
    out += _progressions(genre)
    out.append(
        "Sources: Lakh MIDI Dataset v0.1 (Colin Raffel, CC BY 4.0), measured by Tonable"
        + (
            "; chord progressions and sections: Chordonomicon (Kantarelis et al. 2024, "
            "CC BY-NC 4.0: non-commercial use only), measured by Tonable."
            if _chords()
            else "."
        )
    )
    return "\n".join(out) + "\n"


def _count(part, source):
    return f"{part['songs']} songs" + (" of all genres" if source == "any" else "")


def _number(value, digits):
    return f"{value:.{digits}f}".removesuffix(".0")


def _range(marks, digits=0):
    _, low, mid, high, _ = (_number(m, digits) for m in marks)
    return f"{mid} ({low}-{high})"


def _percent(marks):
    _, low, mid, high, _ = (round(100 * m) for m in marks)
    return f"{mid} % ({low}-{high})"


def _positions(grid):
    found = [(i / 4, share) for i, share in enumerate(grid) if share >= MIN_SHARE]
    return ", ".join(f"{beat:g} ({share:.0%})" for beat, share in found) or "none"


def _drums(genre):
    part, source = _part(genre, "drums")
    return [
        f"## Drums ({_count(part, source)})",
        "Share of bars with a hit, by beat from the bar start:",
        f"- Kick: {_positions(part['kick_grid'])}",
        f"- Snare: {_positions(part['snare_grid'])}",
        f"- Hats: {_range(part['hats_per_bar'])} hits per bar.",
        f"- {_percent(part['same_as_last_bar'])} of the bars repeat the bar before; "
        "the longest run without a change is "
        f"{_range(part['longest_run_of_equal_bars'])} bars.",
        f"- A crash on beat 1 every {_range(part['bars_between_crashes'])} bars. Toms "
        f"in {_percent(part['bars_with_toms'])} of the bars.",
    ]


def _bass(genre):
    part, source = _part(genre, "bass")
    return [
        f"## Bass ({_count(part, source)})",
        f"- {_range(part['notes_per_bar'])} notes per bar, "
        f"{_percent(part['off_beat'])} of them off the beat. "
        f"{_percent(part['with_kick'])} start with a kick.",
        f"- Notes last {_percent(part['held'])} of the time to the next note.",
        f"- Range {_range(part['range'])} semitones, mostly MIDI "
        f"{part['low'][2]:.0f}-{part['high'][2]:.0f}. Moves: {_moves(part)}.",
    ]


def _melody(genre):
    part, source = _part(genre, "melody")
    return [
        f"## Melody ({_count(part, source)})",
        f"- {_range(part['notes_per_bar'])} notes per bar, "
        f"{_percent(part['off_beat'])} of them off the beat.",
        f"- Range {_range(part['range'])} semitones, mostly MIDI "
        f"{part['low'][2]:.0f}-{part['high'][2]:.0f}. Moves: {_moves(part)}.",
        f"- After a leap the next move turns back in "
        f"{_percent(part['turn_after_leap'])} of the cases.",
        f"- A phrase has {_range(part['phrase_notes'])} notes, then a rest of a beat "
        "or more.",
    ]


def _moves(part):
    names = {
        "repeat": "same note",
        "step": "step",
        "third_fourth": "third or fourth",
        "leap": "leap",
    }
    return ", ".join(f"{text} {part[key][2]:.0%}" for key, text in names.items())


def _voicing(genre):
    part, source = _part(genre, "chords")
    return [
        f"## Voicing ({_count(part, source)})",
        f"- Chord parts sit around MIDI {part['lowest'][2]:.0f}-"
        f"{part['highest'][2]:.0f} with {_range(part['notes'], 1)} notes. Each voice "
        f"moves {_range(part['voice_move'], 1)} semitones per change.",
    ]


def _progressions(genre):
    chords = _chords()
    if not chords:
        return []
    data = chords.get(genre) or chords["any"]
    count = _count(data, genre if genre in chords else "any")
    use, sections = data["chords_with"], data["sections"]
    out = [
        f"## Chord progressions ({count})",
        f"- {data['minor']:.0%} of the songs are in minor. A song has "
        f"{data['different_chords']} different chords; {use['seventh']:.0%} of the "
        f"chords are sevenths or larger, {use['outside']:.0%} leave the key.",
    ]
    for section in ("verse", "chorus"):
        part = data[section]
        loops = " / ".join(
            ", ".join(name.replace(" ", "-") for name in list(part[mode])[:5])
            for mode in ("major", "minor")
        )
        out.append(
            f"- {section.capitalize()}: {part['is_loop']:.0%} repeat one loop. Most "
            f"common, major / minor: {loops}."
        )
    out += [
        f"- The chorus has a chord that the verse does not have in "
        f"{sections['chorus_has_new_chord']:.0%} of the songs and the same chords in "
        f"{sections['chorus_same_chords_as_verse']:.0%}. "
        f"{sections['with_bridge']:.0%} have a bridge; "
        f"{sections['bridge_has_new_chord']:.0%} of the bridges bring a new chord.",
        f"- Common form: {next(iter(sections['forms']))}.",
    ]
    out.append("- Degrees in minor follow natural minor: in A minor VI is F, VII is G.")
    for mode, after in data["next"].items():
        moves = "; ".join(
            f"{chord} to "
            + ", ".join(f"{to} {n:.0%}" for to, n in list(to.items())[:3])
            for chord, to in list(after.items())[:4]
        )
        out.append(f"- What follows in {mode}: {moves}.")
    return out


# --- check -------------------------------------------------------------------


def role(name):
    """'bass', 'melody' or None, from a track or clip name."""
    return next((part for part, words in ROLES if words.search(name)), None)


def usual_run(genre):
    """(bars, genre) for review_clip: how long drums usually stay the same."""
    part, source = _part(genre, "drums")
    return part["longest_run_of_equal_bars"][2], source


def compare(notes, part, genre, beat_held=False):
    """Findings where a bass or melody (4/4) is outside 80 % of the songs.

    beat_held: a kick plays every beat, so a bass may stay off the beat.
    """
    voice = {}
    for note in notes:
        step = round(note["start"] * 4)
        pick = min if part == "bass" else max
        voice[step] = pick(voice.get(step, note["midi"]), note["midi"])
    if len(voice) < MIN_NOTES:
        return []
    steps = sorted(voice)
    pitches = [voice[step] for step in steps]
    moves = [
        abs(b - a)
        for (s, a), (t, b) in zip(
            zip(steps, pitches, strict=True),
            zip(steps[1:], pitches[1:], strict=True),
            strict=False,
        )
        if t - s <= 16  # as in scripts/song_stats.py
    ]
    found = {
        "notes_per_bar": len(steps) / len({step // 16 for step in steps}),
        "off_beat": sum(step % 4 != 0 for step in steps) / len(steps),
        "range": _percentile(pitches, 0.95) - _percentile(pitches, 0.05),
    }
    if moves:
        found["leap"] = sum(move > 5 for move in moves) / len(moves)
    songs, source = _part(genre, part)
    of = "songs" if source == "any" else f"{source} songs"
    out = []
    for key, value in found.items():
        low, _, mid, _, high = songs[key]
        if low <= value <= high:
            continue
        if key == "off_beat" and part == "bass" and beat_held and value > high:
            continue
        what, less, more = ADVICE[key]
        show = "{:.0%}" if key in ("off_beat", "leap") else "{:.1f}"
        out.append(
            {
                "what": f"{part}: {show.format(value)} {what}; most {of} have "
                f"{show.format(low)} to {show.format(high)}, the median is "
                f"{show.format(mid)}",
                "try": less if value < low else more,
            }
        )
    return out


ADVICE = {
    "notes_per_bar": (
        "notes per bar",
        "add a pickup or a repeated note, or keep the space if it is the style",
        "take notes out until the rhythm can be sung",
    ),
    "off_beat": (
        "of the notes are off the beat",
        "move some notes an 8th or a 16th early",
        "put more notes on the beat, so that the rest can push against them",
    ),
    "range": (
        "semitones between the low and the high notes",
        "let one note per phrase go higher or lower",
        "move far notes by an octave, closer to the rest",
    ),
    "leap": (
        "of the moves are larger than a fourth",
        "add one leap at an important place",
        "replace some leaps with steps or a repeated note",
    ),
}


def _percentile(values, share):
    values = sorted(values)
    place = share * (len(values) - 1)
    low = int(place)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (place - low)
