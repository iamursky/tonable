"""Measure how songs are written, from the Lakh MIDI Dataset, into tonable/songs.json.

The dataset is not part of this repository. Needed files:
- lmd_matched.tar.gz and match_scores.json from https://colinraffel.com/projects/lmd/
- msd-MASD-styleAssignment.cls and msd-topMAGD-genreAssignment.cls (genre per song) from
  http://www.ifs.tuwien.ac.at/mir/msd/

    uv run --with symusic python scripts/song_stats.py FOLDER_WITH_THESE_FILES

Only percentiles and shares over many songs are stored: no notes, names or ids. The
archive is read as a stream and is never unpacked. Dataset: Colin Raffel,
"Learning-Based Methods for Comparing Sequences, with Applications to Audio-to-MIDI
Alignment and Matching", PhD thesis, 2016, CC BY 4.0.
"""

import json
import re
import sys
import tarfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
from pathlib import Path

import numpy as np
from symusic import Score

OUT = Path(__file__).resolve().parents[1] / "src/tonable/songs.json"
MIN_SONGS = 50  # behind every number of a genre
MIN_SCORE = 0.6  # how surely the file is the named song: it decides the genre
PERCENTILES = (10, 25, 50, 75, 90)
GENRES = {
    "electronic": ("Dance", "Electronica", "Electronic"),
    "hiphop": ("Hip_Hop_Rap", "Rap"),
    "rnb": ("RnB_Soul", "RnB"),
    "pop": ("Pop_Contemporary", "Pop_Indie"),
    "rock": (
        "Rock_College",
        "Rock_Contemporary",
        "Rock_Hard",
        "Rock_Alternative",
        "Rock_Neo_Psychedelia",
        "Grunge_Emo",
        "Punk",
    ),
    "metal": ("Metal_Alternative", "Metal_Heavy", "Metal_Death"),
    "country": ("Country_Traditional", "Country"),
    "latin": ("Pop_Latin", "Latin"),
    "jazz": ("Jazz_Classic", "Big_Band", "Jazz"),
    "reggae": ("Reggae",),
}
GENRE_OF = {label: genre for genre, labels in GENRES.items() for label in labels}
KICK, SNARE, HAT, CRASH = (35, 36), (38, 40, 39), (42, 44, 46), (49, 57, 55, 52)
TOMS = (41, 43, 45, 47, 48, 50)
MELODY = re.compile(r"melod|vocal|vocl|\bvox\b|voice|singer|\blead\s*voc", re.I)
NOT_MELODY = re.compile(r"back|harm|choir|chorus|bg|2nd|second", re.I)


def notes_of(tracks, per_beat):
    """Sorted array of (start, length, pitch), in beats."""
    parts = []
    for track in tracks:
        n = track.notes.numpy()
        parts.append(
            np.column_stack(
                [n["time"] / per_beat, n["duration"] / per_beat, n["pitch"]]
            )
        )
    notes = np.concatenate(parts) if parts else np.empty((0, 3))
    return notes[np.lexsort((notes[:, 2], notes[:, 0]))]


def one_voice(notes, top):
    """One note per 16th: the highest or the lowest of those that start together."""
    order = np.lexsort(
        (-notes[:, 2] if top else notes[:, 2], np.round(notes[:, 0] * 4))
    )
    notes = notes[order]
    _, first = np.unique(np.round(notes[:, 0] * 4), return_index=True)
    return notes[first]


def line(notes):
    """What a bass and a melody have in common."""
    steps = np.round(notes[:, 0] * 4).astype(int)
    bars = steps // 16
    gap = np.diff(notes[:, 0])
    near = gap <= 4  # an interval over a longer rest is not heard as a move
    moves = np.diff(notes[:, 2])[near]
    size = np.abs(moves)
    rhythms = defaultdict(set)
    for bar, step in zip(bars, steps % 16, strict=True):
        rhythms[bar].add(step)
    pairs = [(rhythms[b], rhythms[b + 1]) for b in rhythms if b + 1 in rhythms]
    held = np.minimum(notes[:-1, 1][near], gap[near]) / gap[near]
    low, high = np.percentile(notes[:, 2], [5, 95])
    out = {
        "notes_per_bar": len(notes) / len(rhythms),
        "low": low,
        "high": high,
        "range": high - low,
        "off_beat": float(np.mean(steps % 4 != 0)),
        "held": float(np.median(held)),
        "same_rhythm_as_last_bar": np.mean([a == b for a, b in pairs] or [np.nan]),
        "repeat": np.mean(size == 0),
        "step": np.mean((size == 1) | (size == 2)),
        "third_fourth": np.mean((size >= 3) & (size <= 5)),
        "leap": np.mean(size > 5),
    }
    return out, steps, moves


def bass_features(notes, kicks):
    out, steps, moves = line(one_voice(notes, top=False))
    out["octave"] = np.mean(np.abs(moves) == 12)
    if len(kicks) >= 32:
        shared = set(steps // 16) & set(kicks // 16)
        inside = [s for s in steps if s // 16 in shared]
        if len(inside) >= 32:
            out["with_kick"] = np.mean(np.isin(inside, kicks))
    return out


def melody_features(notes):
    notes = one_voice(notes, top=True)
    out, _, moves = line(notes)
    after = moves[1:][np.abs(moves[:-1]) > 4]
    after = after[after != 0]
    before = moves[:-1][(np.abs(moves[:-1]) > 4) & (moves[1:] != 0)]
    if len(after) >= 8:
        out["turn_after_leap"] = np.mean(np.sign(after) != np.sign(before))
    # A rest of a beat or more ends a phrase.
    ends = notes[:, 0] + notes[:, 1]
    cut = np.flatnonzero(notes[1:, 0] - ends[:-1] >= 1)
    first, last = np.r_[0, cut + 1], np.r_[cut, len(notes) - 1]
    out["phrase_notes"] = np.median(last - first + 1)
    out["phrase_beats"] = np.median(ends[last] - notes[first, 0])
    peaks = [
        # Of equal highest notes take the middle: the first would pull it forward.
        np.mean(np.flatnonzero(notes[a : b + 1, 2] == notes[a : b + 1, 2].max()))
        / (b - a)
        for a, b in zip(first, last, strict=True)
        if b - a >= 4
    ]
    if len(peaks) >= 4:
        out["peak_place"] = np.mean(peaks)
    return out


def drum_features(notes):
    steps = np.round(notes[:, 0] * 4).astype(int)
    pitch = notes[:, 2]
    bars = defaultdict(set)
    for step, key in zip(steps, pitch, strict=True):
        role = next(
            (r for r, keys in enumerate((KICK, SNARE, HAT, TOMS)) if key in keys), None
        )
        if role is not None:
            bars[step // 16].add((role, step % 16))
    if len(bars) < 16:
        return None
    grid = np.zeros((4, 16))
    for hits in bars.values():
        for role, step in hits:
            grid[role, step] += 1
    grid /= len(bars)
    pairs = [(bars[b], bars[b + 1]) for b in bars if b + 1 in bars]
    runs, run = [], 1
    for same in [a == b for a, b in pairs]:
        if same:
            run += 1
        else:
            runs.append(run)
            run = 1
    runs.append(run)
    out = {
        "kicks_per_bar": grid[0].sum(),
        "snares_per_bar": grid[1].sum(),
        "hats_per_bar": grid[2].sum(),
        "bars_with_toms": np.mean([any(r == 3 for r, _ in h) for h in bars.values()]),
        "same_as_last_bar": np.mean([a == b for a, b in pairs] or [np.nan]),
        "longest_run_of_equal_bars": max(runs),
    }
    crashes = np.unique(steps[np.isin(pitch, CRASH) & (steps % 16 == 0)] // 16)
    gaps = np.diff(crashes)
    if len(gaps) >= 4:
        out["bars_between_crashes"] = np.median(gaps)
    return out, grid[:3]


def swung(notes):
    """True when the hits between the beats sit on triplets."""
    beats = notes[:, 0]
    off = beats[np.abs(beats - np.round(beats)) > 0.1]
    if len(off) < 64:
        return None
    to_16th = np.abs(off * 4 - np.round(off * 4)).mean() / 4
    to_triplet = np.abs(off * 3 - np.round(off * 3)).mean() / 3
    return bool(to_triplet < to_16th)


def chord_features(parts):
    """Voicing of the part that plays most chords (three or more notes at once)."""
    best = []
    for notes in parts:
        starts = np.round(notes[:, 0] * 4).astype(int)
        order = np.argsort(starts, kind="stable")
        groups = np.split(notes[order, 2], np.flatnonzero(np.diff(starts[order])) + 1)
        chords = [np.unique(g) for g in groups]
        chords = [c for c in chords if len(c) >= 3]
        if len(chords) > len(best):
            best = chords
    if len(best) < 32:
        return None
    moves = [
        np.abs(a - b).mean()
        for a, b in zip(best, best[1:], strict=False)
        if len(a) == len(b) and not np.array_equal(a, b)
    ]
    out = {
        "notes": np.mean([len(c) for c in best]),
        "lowest": np.median([c[0] for c in best]),
        "highest": np.median([c[-1] for c in best]),
        "close_below_c2": np.mean(
            [np.any((c[:-1] < 48) & (np.diff(c) <= 4)) for c in best]
        ),
    }
    if len(moves) >= 8:
        out["voice_move"] = np.mean(moves)
    return out


def form_features(parts, bpm):
    """How many parts play per bar, and how often one enters or leaves."""
    last = int(max(n[-1, 0] for n in parts) // 4) + 1
    if not 24 <= last <= 400:
        return None
    plays = np.zeros((len(parts), last), bool)
    for row, notes in zip(plays, parts, strict=True):
        for start, length, _ in notes:
            row[int(start // 4) : int((start + max(length, 0.1) - 0.05) // 4) + 1] = 1
    # A part is in or out per block of 4 bars: a rest inside a phrase is not a change.
    blocks = plays[:, : last // 4 * 4].reshape(len(parts), -1, 4).any(2)
    count = blocks.sum(0)
    peak = count.max()
    changed = (blocks[:, 1:] != blocks[:, :-1]).sum(0)
    return {
        "bars": last,
        "minutes": last * 4 / bpm,
        "bpm": bpm,
        "parts": len(parts),
        "parts_at_once": np.median(count),
        "start_share": count[0] / peak,
        "fullest_place": np.mean(np.flatnonzero(count == peak))
        / max(len(count) - 1, 1),
        "blocks_with_change": np.mean(changed > 0),
        "parts_that_change": np.mean(changed[changed > 0]) if changed.any() else 0,
    }


def measure(job):
    genre, data = job
    try:
        score = Score.from_midi(data)
    except Exception:
        return None  # the dataset is known to hold broken files
    if any((t.numerator, t.denominator) != (4, 4) for t in score.time_signatures):
        return None
    per_beat = score.ticks_per_quarter
    pitched = [t for t in score.tracks if not t.is_drum and len(t.notes) >= 8]
    drums = notes_of([t for t in score.tracks if t.is_drum], per_beat)
    if len(pitched) < 2:
        return None
    parts = [notes_of([t], per_beat) for t in pitched]
    end = max(n[-1, 0] for n in parts)
    tempos = [(t.time / per_beat, t.qpm) for t in score.tempos] or [(0, 120.0)]
    lengths = np.diff([*[min(at, end) for at, _ in tempos], end])
    bpm = float(tempos[int(np.argmax(lengths))][1])
    if not 40 <= bpm <= 240:
        return None

    out = {"genre": genre}
    out["form"] = form_features(parts + ([drums] if len(drums) else []), bpm)
    if len(drums) >= 64:
        out["swung"] = swung(drums)
        found = drum_features(drums)
        if found:
            out["drums"], out["grid"] = found
    kicks = np.unique(np.round(drums[np.isin(drums[:, 2], KICK), 0] * 4).astype(int))
    bass = [n for t, n in zip(pitched, parts, strict=True) if 32 <= t.program <= 39]
    bass = max(bass, key=len, default=())
    if len(bass) >= 64:
        out["bass"] = bass_features(bass, kicks)
    named = [
        n
        for t, n in zip(pitched, parts, strict=True)
        if MELODY.search(t.name) and not NOT_MELODY.search(t.name)
    ]
    melody = max(named, key=len, default=())
    if len(melody) >= 64:
        out["melody"] = melody_features(melody)
    rest = [n for t, n in zip(pitched, parts, strict=True) if not 32 <= t.program <= 39]
    out["chords"] = chord_features(rest)
    return out


def summarise(songs):
    out = {"songs": len(songs)}
    for part in ("form", "drums", "bass", "melody", "chords"):
        found = [s[part] for s in songs if s.get(part)]
        if len(found) < MIN_SONGS:
            continue
        out[part] = {"songs": len(found)}
        for key in dict.fromkeys(k for f in found for k in f):
            values = [f[key] for f in found if key in f and np.isfinite(f[key])]
            if len(values) >= MIN_SONGS:
                marks = np.percentile(values, PERCENTILES)
                out[part][key] = [round(float(v), 2) for v in marks]
    grids = [s["grid"] for s in songs if "grid" in s]
    if len(grids) >= MIN_SONGS:
        mean = np.mean(grids, 0)
        for name, row in zip(("kick", "snare", "hat"), mean, strict=True):
            out["drums"][f"{name}_grid"] = [round(float(v), 2) for v in row]
    feels = [s["swung"] for s in songs if s.get("swung") is not None]
    if "drums" in out and len(feels) >= MIN_SONGS:
        out["drums"]["swung_songs"] = round(float(np.mean(feels)), 2)
    return out


def choose(root):
    """{path in the archive: genre or None}: the best file per song, each file once."""
    labels = {}
    for name in ("msd-topMAGD-genreAssignment.cls", "msd-MASD-styleAssignment.cls"):
        for row in (root / name).read_text().splitlines():
            song, label = row.split("\t")
            if label in GENRE_OF:
                labels[song] = GENRE_OF[label]
    best = {}
    for song, files in json.loads((root / "match_scores.json").read_text()).items():
        md5, score = max(files.items(), key=lambda item: item[1])
        if score >= MIN_SCORE:
            # One file can match many songs (remixes): keep a labelled, then sure match.
            rank = (song in labels, score)
            if md5 not in best or rank > best[md5][0]:
                best[md5] = (rank, song)
    return {
        f"lmd_matched/{s[2]}/{s[3]}/{s[4]}/{s}/{md5}.mid": labels.get(s)
        for md5, (_, s) in best.items()
    }


def stream(archive, wanted):
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            if member.name in wanted and member.isfile():
                yield wanted[member.name], tar.extractfile(member).read()


def main(root):
    root = Path(root)
    wanted = choose(root)
    jobs = stream(root / "lmd_matched.tar.gz", wanted)
    songs = []
    with ProcessPoolExecutor() as pool:
        while batch := list(islice(jobs, 2000)):
            songs += [s for s in pool.map(measure, batch, chunksize=50) if s]
    out = {
        "source": "Lakh MIDI Dataset v0.1, Colin Raffel, CC BY 4.0; percentiles "
        "10, 25, 50, 75, 90 over songs in 4/4, computed by scripts/song_stats.py",
        "genres": {"any": summarise(songs)},
    }
    for genre in GENRES:
        found = [s for s in songs if s["genre"] == genre]
        if len(found) >= MIN_SONGS:
            out["genres"][genre] = summarise(found)
    text = json.dumps(out, indent=1)
    text = re.sub(r"\[[^\[\]]*\]", lambda m: " ".join(m[0].split()), text)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(f"{len(wanted)} files chosen, {len(songs)} songs used")
    print(Counter(s["genre"] for s in songs).most_common())


if __name__ == "__main__":
    main(*sys.argv[1:])
