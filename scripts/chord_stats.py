"""Measure chord progressions of songs, from Chordonomicon, into tonable/noncommercial.

The dataset is not part of this repository and its license is CC BY-NC 4.0, so the
result keeps that license and stays apart from the MIT files. Needed file:
chordonomicon_v2.csv, see docs/knowledge.md for where it is.

    uv run python scripts/chord_stats.py path/to/chordonomicon_v2.csv

Only shares over many songs are stored: no songs, names or ids. Dataset: Kantarelis et
al., "CHORDONOMICON: A Dataset of 666,000 Songs and their Chord Progressions", 2024,
https://arxiv.org/abs/2410.22046.
"""

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from itertools import islice
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/tonable/noncommercial/chords.json"
GENRES = {
    "electronic": "electronic",
    "rap": "hiphop",
    "soul": "rnb",
    "pop": "pop",
    "rock": "rock",
    "alternative": "rock",
    "pop rock": "rock",
    "punk": "rock",
    "metal": "metal",
    "country": "country",
    "jazz": "jazz",
    "reggae": "reggae",
}
ROOTS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
CHORD = re.compile(r"([A-G])(s(?!us)|b)?([^/]*)(/.+)?")  # Cs is C sharp, Csus4 is not
NAMES = {
    "major": "I bII II bIII III IV #IV V bVI VI bVII VII".split(),
    "minor": "I bII II III #III IV #IV V VI #VI VII #VII".split(),
}
SCALES = {"major": {0, 2, 4, 5, 7, 9, 11}, "minor": {0, 2, 3, 5, 7, 8, 10}}
MIN_SHARE = 0.003  # a loop in fewer songs is left out
TOP = 10


@cache
def parse(token):
    """'Fsmin7/A' -> (6, 'min', 'min7', True). None when not understood."""
    match = CHORD.fullmatch(token)
    if not match:
        return None
    root = (ROOTS[match[1]] + {"s": 1, "b": -1, None: 0}[match[2]]) % 12
    kind = match[3]
    if kind.startswith("dim"):
        triad = "dim"
    elif kind.startswith("min"):
        triad = "min"
    else:
        triad = "maj"
    return root, triad, kind, bool(match[4])


@cache
def fits(root, triad, tonic, mode):
    third = {"maj": 4, "min": 3, "dim": 3}[triad]
    fifth = 6 if triad == "dim" else 7
    tones = {(root + t - tonic) % 12 for t in (0, third, fifth)}
    # The major V belongs to minor keys too (harmonic minor).
    return tones <= SCALES[mode] or (mode == "minor" and tones == {7, 11, 2})


def find_key(chords):
    """(tonic, mode) in which most chords fit. The chord of the tonic decides between
    a major key and its relative minor; so do the first and the last chord."""
    counts = Counter((c[0], c[1]) for c in chords)
    ends = {chords[0][:2], chords[-1][:2]}
    best = None
    for tonic, triad in counts:
        if triad == "dim":
            continue
        mode = "major" if triad == "maj" else "minor"
        inside = sum(n for c, n in counts.items() if fits(*c, tonic, mode))
        weight = counts[tonic, triad] + 0.15 * len(chords) * ((tonic, triad) in ends)
        rank = (inside + 0.5 * weight, tonic, mode)
        best = max(best or rank, rank)
    return best and (best[1], best[2])


def degree(chord, tonic, mode):
    name = NAMES[mode][(chord[0] - tonic) % 12]
    if chord[1] == "maj":
        return name
    return re.sub("[IV]+", lambda m: m[0].lower(), name) + ("°" * (chord[1] == "dim"))


def squeeze(items):
    """Without equal neighbours: a repeated chord is a matter of notation."""
    return [x for i, x in enumerate(items) if i == 0 or x != items[i - 1]]


def find_loop(names):
    """The shortest cycle that fills the section at least twice, or None."""
    for size in range(2, 9):
        if len(names) >= 2 * size and all(
            names[i] == names[i - size] for i in range(size, len(names))
        ):
            return tuple(names[:size])
    return None


def measure(row):
    genre, text = row
    sections, name = [], ""
    for token in text.split():
        if token[0] == "<":
            name = token.strip("<>").rsplit("_", 1)[0]
            sections.append((name, []))
        else:
            chord = parse(token)
            if chord is None:
                return None
            if not sections:
                sections.append(("", []))
            sections[-1][1].append(chord)
    chords = [c for _, part in sections for c in part]
    if len(chords) < 8:
        return None
    key = find_key(chords)
    if key is None:
        return None
    n = len(chords)
    out = {
        "genre": genre,
        "mode": key[1],
        "different": len({c[:2] for c in chords}),
        "seventh": sum("7" in c[2] or "9" in c[2] or "11" in c[2] for c in chords) / n,
        "added": sum(c[2].startswith(("sus", "add")) for c in chords) / n,
        "power": sum(c[2] == "no3d" for c in chords) / n,
        "slash": sum(c[3] for c in chords) / n,
        "outside": sum(not fits(c[0], c[1], *key) for c in chords) / n,
    }
    named = [(s, squeeze([degree(c, *key) for c in part])) for s, part in sections]
    out["moves"] = {p for _, part in named for p in zip(part, part[1:], strict=False)}
    labelled = [s for s, _ in named if s]
    if labelled:
        out["form"] = tuple(squeeze(labelled))
        out["choruses"] = labelled.count("chorus")
        first = {}
        for section, part in named:
            if section and part:
                first.setdefault(section, part)
        out["loops"] = {s: find_loop(p) for s, p in first.items()}
        if "verse" in first and "chorus" in first:
            verse, chorus = set(first["verse"]), set(first["chorus"])
            out["same_chords"] = verse == chorus
            out["new_chord"] = bool(chorus - verse)
            out["same_first"] = first["verse"][0] == first["chorus"][0]
        if "bridge" in first and "chorus" in first:
            before = set(first["chorus"]) | set(first.get("verse", ()))
            out["bridge_new"] = bool(set(first["bridge"]) - before)
    return out


def share(songs, key):
    values = [s[key] for s in songs if key in s]
    return round(sum(values) / len(values), 2)


def top(counter, total, count=TOP):
    return {
        " ".join(k): round(n / total, 3)
        for k, n in counter.most_common(count)
        if n / total >= MIN_SHARE
    }


def summarise(songs):
    out = {
        "songs": len(songs),
        "minor": round(sum(s["mode"] == "minor" for s in songs) / len(songs), 2),
        "different_chords": sorted(s["different"] for s in songs)[len(songs) // 2],
        "chords_with": {
            k: share(songs, k)
            for k in ("seventh", "added", "power", "slash", "outside")
        },
    }
    labelled = [s for s in songs if "form" in s]
    pairs = [s for s in labelled if "same_chords" in s]
    out["sections"] = {
        "songs": len(labelled),
        "choruses": sorted(s["choruses"] for s in labelled)[len(labelled) // 2],
        "with_bridge": round(
            sum("bridge" in s["form"] for s in labelled) / len(labelled), 2
        ),
        "chorus_same_chords_as_verse": share(pairs, "same_chords"),
        "chorus_has_new_chord": share(pairs, "new_chord"),
        "chorus_starts_like_verse": share(pairs, "same_first"),
        "bridge_has_new_chord": share(labelled, "bridge_new"),
        "forms": top(Counter(s["form"] for s in labelled), len(labelled), 4),
    }
    for section in ("verse", "chorus"):
        found = [s for s in labelled if section in s["loops"]]
        loops = [s["loops"][section] for s in found]
        out[section] = {
            "is_loop": round(sum(x is not None for x in loops) / len(loops), 2),
            "loop_sizes": top(
                Counter((str(len(x)),) for x in loops if x), len(loops), 4
            ),
        }
        for mode in ("major", "minor"):
            here = [s["loops"][section] for s in found if s["mode"] == mode]
            out[section][mode] = top(Counter(x for x in here if x), len(here))
    out["next"] = {}
    for mode in ("major", "minor"):
        after = defaultdict(Counter)
        for song in songs:
            if song["mode"] == mode:
                for a, b in song["moves"]:
                    after[a][b] += 1
        common = sorted(after, key=lambda a: -after[a].total())[:7]
        out["next"][mode] = {
            a: {b: round(n / after[a].total(), 2) for b, n in after[a].most_common(4)}
            for a in common
        }
    return out


def main(path):
    csv.field_size_limit(10**7)
    songs, read, seen = [], 0, set()
    with (
        open(path, newline="", encoding="utf-8") as file,
        ProcessPoolExecutor() as pool,
    ):
        rows = csv.DictReader(file)
        while batch := list(islice(rows, 100_000)):
            read += len(batch)
            jobs = []
            for row in batch:
                # The same text twice is one song entered twice.
                if hash(row["chords"]) not in seen:
                    seen.add(hash(row["chords"]))
                    jobs.append((GENRES.get(row["main_genre"]), row["chords"]))
            songs += [s for s in pool.map(measure, jobs, chunksize=2000) if s]
    out = {
        "source": "Chordonomicon, Kantarelis et al. 2024, CC BY-NC 4.0; shares of "
        "songs, computed by scripts/chord_stats.py",
        "license": "CC-BY-NC-4.0",
        "genres": {"any": summarise(songs)},
    }
    for genre in dict.fromkeys(GENRES.values()):
        out["genres"][genre] = summarise([s for s in songs if s["genre"] == genre])
    OUT.parent.mkdir(exist_ok=True)
    text = json.dumps(out, indent=1, ensure_ascii=False)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(f"{read} rows read, {len(songs)} different songs used")


if __name__ == "__main__":
    main(*sys.argv[1:])
