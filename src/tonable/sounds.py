"""`tonable learn-sounds`: which sound of Live, its Packs or a plug-in fits which job.

A name says little about a sound, but its maker ships more next to it: a type, a
character and a short recording. Live keeps the tags in its own database, Kontakt in
komplete.db3, synth presets in the .nksf file. This module reads the tags, measures the
recording and keeps one row per preset in ~/.tonable/sounds.db.

With the CLAP model (`tonable models`) each recording also becomes 512 numbers, which
find sounds that are alike. Nothing is trained on the recordings: the Native Instruments
licence forbids it (EULA, 3.1). The catalogue stays on the user's computer.
"""

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import numpy as np

from tonable import audio, nks, style
from tonable.soundbook import GENRES, KNOWLEDGE, ROLES, WORDS, SoundsError

PATH = Path("~/.tonable/sounds.db").expanduser()
# Recordings of sounds that came without one: <name of the preset>.wav or .ogg.
PREVIEWS = Path("~/.tonable/previews").expanduser()
LIVE_DATA = Path("~/Library/Application Support/Ableton/Live Database").expanduser()
NI_DATA = Path("~/Library/Application Support/Native Instruments").expanduser()

LOW, HIGH = 150, 4000  # Hz: the share of sound below and above
MAX_SECONDS = 12

SCHEMA = """
CREATE TABLE IF NOT EXISTS sounds (
    path TEXT PRIMARY KEY,  -- as load_device takes it
    name TEXT NOT NULL, library TEXT NOT NULL,
    roles TEXT NOT NULL, words TEXT NOT NULL, genres TEXT NOT NULL,  -- JSON lists
    preview TEXT, measured TEXT, mark BLOB     -- recording, JSON, float16
)"""


# --- what the maker says about a sound ----------------------------------------


def kontakt_tags(databases=None):
    """{sound name: [{file, types, modes}]} from Kontakt's own list of its content."""
    if databases is None:
        databases = sorted(NI_DATA.glob("Kontakt*/komplete.db3"))
    out = defaultdict(list)
    for database in databases:
        # Read only: Kontakt may be open.
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
            types, modes = defaultdict(list), defaultdict(list)
            for sound, *words in db.execute(
                "SELECT x.sound_info_id, c.category, c.subcategory, c.subsubcategory "
                "FROM k_sound_info_category x JOIN k_category c ON c.id = x.category_id"
            ):
                types[sound].append(" / ".join(w for w in words if w))
            for sound, mode in db.execute(
                "SELECT x.sound_info_id, m.name FROM k_sound_info_mode x "
                "JOIN k_mode m ON m.id = x.mode_id"
            ):
                modes[sound].append(mode)
            for sound, file in db.execute(
                "SELECT id, file_name FROM k_sound_info "
                "WHERE file_ext IN ('nki', 'nksn') ORDER BY id"
            ):
                out[_key(Path(file).stem)].append(
                    {"file": file, "types": types[sound], "modes": modes[sound]}
                )
    return out


def synth_tags(library, folders=()):
    """{preset file: {file, types, modes}} for what `tonable import-nks` added."""
    out = {}
    for folder in folders or nks.default_folders():
        for file in sorted(Path(folder).rglob("*.nksf")):
            try:
                preset = nks.read(file)
                info = nks.info(file)
            except (OSError, nks.NksError):
                continue
            types = [" / ".join(w for w in t if w) for t in info.get("types") or []]
            tags = {"file": str(file), "types": types, "modes": info.get("modes") or []}
            out.setdefault(str(nks.target(library, preset)).casefold(), tags)
    return out


KEYWORD = 1801812343  # 'kewd', the file_type of a tag in Live's database
SINGLE = {"Cymbal", "Hihat", "Snare", "Tom"}


def live_sounds(database=None):
    """The instrument presets of Live and its Packs, with the tags Live shows.
    Single drum hits, templates and defaults are left out: they cannot play a part."""
    if database is None:
        databases = sorted(LIVE_DATA.glob("Live-files-*.db"), key=_changed)
        if not databases:
            return
        database = databases[-1]
    # Read only: Live may be open.
    with closing(sqlite3.connect(f"{Path(database).as_uri()}?mode=ro", uri=True)) as db:
        folders = {
            i: (parent, name)
            for i, parent, name in db.execute(
                "SELECT file_id, parent_id, name FROM files WHERE file_id IN "
                "(SELECT parent_id FROM files) "
                "OR file_id IN (SELECT file_id FROM places)"
            )
        }
        places = dict(
            db.execute("SELECT file_id, name FROM places WHERE folder_kind = 0")
        )
        tags = defaultdict(list)
        for file, tag, group in db.execute(
            "SELECT k.file_id, t.name, g.name FROM keywords k "
            "JOIN files t ON t.file_id = k.keyw_id "
            "LEFT JOIN files g ON g.file_id = t.parent_id AND g.file_type = ?",
            (KEYWORD,),
        ):
            tags[file].append((group, tag))
        presets = db.execute(
            "SELECT file_id, parent_id, place_id, name FROM files "
            "WHERE device_type = 1 AND (name LIKE '%.adg' OR name LIKE '%.adv') "
            "ORDER BY file_id"
        ).fetchall()

    def full(i):
        out = []
        while i in folders:
            i, name = folders[i]
            out.append(name)
        return Path(*reversed(out)) if out else Path()

    roots = {i: full(i) for i in places}
    for file, parent, place, name in presets:
        found = tags[file]
        groups = {g for g, _ in found}
        hit = groups & {*SINGLE, "Percussion"} or ("Drums", "Kick") in found
        if place not in places or not found or (hit and "Drum Kit" not in groups):
            continue
        inside = (full(parent) / name).relative_to(roots[place])
        # CV Tools steers hardware, it makes no sound.
        if places[place] == "CV Tools" or inside.parts[0] == "Defaults":
            continue
        if inside.parent.name == "Components":
            continue
        recording = roots[place] / "Ableton Folder Info/Previews" / f"{inside}.ogg"
        names = [tag for _, tag in found]
        yield {
            "path": f"Packs/{places[place]}/{inside.as_posix()}",
            "name": Path(name).stem,
            "library": places[place],
            "roles": _known("live_roles", names) or _roles([inside.parent.name]),
            "words": list(
                dict.fromkeys(w for ws in _known("live_words", names) for w in ws)
            ),
            "genres": _known("live_genres", names),
            "preview": str(recording) if recording.is_file() else "",
        }


def _changed(file):
    return file.stat().st_mtime


def _known(table, names):
    """What the names mean in our words, in the order of the table."""
    out = []
    for name, value in KNOWLEDGE[table].items():
        if name in names and value not in out:
            out.append(value)
    return out


def _key(text):
    return re.sub(r"\s+", " ", re.sub(r"[/:\\()]", " ", text)).strip().casefold()


def _words(text):
    return set(re.findall(r"\w+", text.casefold()))


def source(preset, kontakt):
    """The Kontakt sound a saved preset was made from: same name, and most words of
    the preset's name and folder in the path. None if no sound has that name."""
    found = re.match(r"(.+?) \(Kontakt (.*)\)( \d+)?$", preset.stem)
    if not found:
        return None
    wanted = _words(f"{preset.parent.name} {found[2]}")

    def fit(tags):
        have = _words(" ".join(Path(tags["file"]).parts[-5:]))
        return len(wanted & have) - 0.1 * len(have - wanted)

    return max(kontakt.get(_key(found[1]), []), key=fit, default=None)


def roles_of(tags, label=""):
    """The jobs a sound can do. The folder of the sound says it best, then its types;
    `label` is the text in brackets of the preset's name."""
    folder = Path(tags["file"]).parent.name if tags else ""
    texts = [folder, *(tags["types"] if tags else [])]
    roles = _roles(texts) or _roles([label])
    modes = set(tags["modes"]) if tags else set()
    for mode, role in KNOWLEDGE["mode_roles"].items():
        if mode in modes and role not in roles:
            roles.append(role)
    return roles


def _roles(texts):
    out = []
    for text in texts:
        for role, pattern in KNOWLEDGE["roles"].items():
            if role not in out and re.search(pattern, text, re.IGNORECASE):
                out.append(role)
    return out


def words_of(tags):
    """The maker's tags in the words of choose_sound."""
    out = []
    for word, pattern in KNOWLEDGE["words"].items():
        texts = [*tags["modes"], *tags["types"]] if tags else []
        if any(re.fullmatch(pattern, t, re.IGNORECASE) for t in texts):
            out.append(word)
    return out


# --- what the recording says --------------------------------------------------


def preview_of(preset, tags):
    """The recording of a sound: ours, or the maker's one next to its file."""
    for suffix in (".wav", ".ogg"):
        own = PREVIEWS / f"{preset.stem}{suffix}"
        if own.is_file():
            return own
    if tags:
        file = Path(tags["file"])
        theirs = file.parent / ".previews" / f"{file.name}.ogg"
        if theirs.is_file():
            return theirs
    return None


def load(path):
    """(samples as channels x time, rate) of a recording; macOS decodes it."""
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "sound.wav"
        done = subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEF32", str(path), str(out)],
            capture_output=True,
        )
        if done.returncode:
            raise audio.AudioError(f"cannot decode {path}")
        with open(out, "rb") as file:
            sound = audio.Source(file)
            count = min(sound.length, MAX_SECONDS * sound.rate)
            return sound.read(0, count), sound.rate


def measure(samples, rate):
    """Numbers of one recording, or None if it is silent.

    bright: the frequency with half of the sound below it, after the ear's weighting
    of low tones (Hz). low: the share below 150 Hz. attack: from the start to 90 % of
    the first peak (ms). long: the share of time within 20 dB of the loudest moment.
    width: side against mid, 0 is mono."""
    mono = samples.mean(axis=0)
    step = rate // 100
    frames = mono[: len(mono) // step * step].reshape(-1, step)
    level = np.sqrt((frames**2).mean(axis=1))
    if not len(level) or level.max() < 1e-3:
        return None
    loud = np.flatnonzero(level > level.max() * 0.03)
    begin, end = loud[0], loud[-1] + 1
    level = level[begin:end]
    power = np.abs(np.fft.rfft(mono)) ** 2
    freqs = np.fft.rfftfreq(len(mono), 1 / rate)
    heard = power * freqs  # +3 dB per octave, so a bass does not hide everything
    total = np.cumsum(heard)
    first = level[:100]  # the first note: one second
    middle, side = mono, (samples[0] - samples[-1]) / 2
    return {
        "seconds": round((end - begin) / 100, 1),
        "bright": round(float(freqs[np.searchsorted(total, total[-1] / 2)])),
        "low": round(float(power[freqs < LOW].sum() / power.sum()), 3),
        "high": round(float(power[freqs > HIGH].sum() / power.sum()), 3),
        "attack": int(np.argmax(first >= 0.9 * first.max())) * 10,
        "long": round(float((level > level.max() * 0.1).mean()), 2),
        "width": round(float(np.sqrt((side**2).sum() / (middle**2).sum())), 2),
    }


class Ear:
    """CLAP numbers of short recordings, with one session for all of them."""

    def __init__(self, threads=2):
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3
        options.intra_op_num_threads = threads
        self.session = onnxruntime.InferenceSession(
            str(style.FOLDER / style.NAME), options, providers=["CPUExecutionProvider"]
        )
        self.input = self.session.get_inputs()[0].name

    def mark(self, samples, rate):
        """A short recording is repeated to fill the model's 10 seconds, as in its
        training."""
        size = style.SECONDS * rate
        mono = samples.mean(axis=0)[:size]
        mono = np.tile(mono, size // max(1, len(mono)))
        mono = np.pad(mono, (0, size - len(mono)))
        picture = style._picture(style._resample(mono)).astype(np.float32)
        out = self.session.run(None, {self.input: picture[None, None]})[0][0]
        return style._unit(out)


# --- the catalogue ------------------------------------------------------------


def _open(path=None):
    path = Path(path or PATH)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute(SCHEMA)
    return db


def library_of(preset, tags):
    """The name of the library as its maker writes it."""
    if tags:
        for part in Path(tags["file"]).parts:
            name = part.removesuffix(" Library")
            if name in KNOWLEDGE["libraries"]:
                return name
    return preset.parent.name


def scan(user_library, databases=None, folders=(), live=None):
    """Every saved plug-in sound and every sound of Live with what its maker says."""
    yield from live_sounds(live)
    root = Path(user_library)
    kontakt = kontakt_tags(databases)
    synths = synth_tags(user_library, folders)
    for preset in sorted((root / "Presets/Instruments").rglob("*.vstpreset")):
        tags = synths.get(str(preset).casefold()) or source(preset, kontakt)
        label = preset.stem.rpartition(" (")
        yield {
            "path": f"User Library/{preset.relative_to(root).as_posix()}",
            "name": label[0] or preset.stem,
            "library": library_of(preset, tags),
            "roles": roles_of(tags, label[2]),
            "words": words_of(tags),
            "genres": [],
            "preview": str(preview_of(preset, tags) or ""),
        }


def learn(
    user_library,
    path=None,
    databases=None,
    folders=(),
    live=None,
    again=False,
    say=print,
):
    """Bring the catalogue up to date. Recordings already measured are kept, so a
    stopped run goes on where it was."""
    with closing(_open(path)) as db:
        known = {r["path"]: r for r in db.execute("SELECT * FROM sounds")}
        found = {s["path"]: s for s in scan(user_library, databases, folders, live)}
        with db:
            db.executemany(
                "DELETE FROM sounds WHERE path = ?",
                [(p,) for p in known.keys() - found.keys()],
            )
            for sound in found.values():
                row = {k: _json(v) for k, v in sound.items()}
                old = known.get(sound["path"])
                if old is None or again or old["preview"] != sound["preview"]:
                    row |= {"measured": None, "mark": None}
                names = ", ".join(row)
                marks = ", ".join(f":{k}" for k in row)
                changes = ", ".join(f"{k} = :{k}" for k in row if k != "path")
                db.execute(
                    f"INSERT INTO sounds ({names}) VALUES ({marks}) "
                    f"ON CONFLICT (path) DO UPDATE SET {changes}",
                    row,
                )
        hear = style.available()
        missing = "measured IS NULL" + (" OR mark IS NULL" if hear else "")
        todo = [
            (r["path"], r["preview"])
            for r in db.execute(
                f"SELECT path, preview FROM sounds WHERE preview != '' AND ({missing})"
                " AND coalesce(measured, '') != 'null' ORDER BY random()"
            )
        ]
        say(f"{len(found)} sounds, {len(todo)} recordings to listen to")
        ear = Ear() if hear and todo else None

        def work(job):
            try:
                samples, rate = load(job[1])
                measured = measure(samples, rate)
                mark = ear.mark(samples, rate) if ear and measured else None
            except (audio.AudioError, OSError):
                return job[0], None, None
            return job[0], measured, mark

        failed = 0
        with ThreadPoolExecutor(4) as pool:
            for at in range(0, len(todo), 200):
                with db:
                    for name, measured, mark in pool.map(work, todo[at : at + 200]):
                        failed += measured is None
                        blob = None
                        if mark is not None:
                            blob = mark.astype(np.float16).tobytes()
                        db.execute(
                            "UPDATE sounds SET measured = ?, mark = ? WHERE path = ?",
                            (json.dumps(measured), blob, name),
                        )
                say(f"{min(at + 200, len(todo))} of {len(todo)}")
    return {
        "sounds": len(found),
        "heard": len(todo) - failed,
        "failed": failed,
    }


def _json(value):
    return json.dumps(value) if isinstance(value, list) else value


# --- choosing -----------------------------------------------------------------

PER_LIBRARY = 2
SAME_SOUND = 0.97  # two results this close are one choice
ALIKE = 0.9
# INIT presets and empty kits are for sound designers.
EMPTY = re.compile(r"\binit\b|clear all slots|user kit", re.IGNORECASE)


def genre_fit(library, genre):
    """1: the library was made for the genre, 0.6: it fits as well, 0: neither."""
    facts = KNOWLEDGE["libraries"].get(library, {})
    if genre in facts.get("core", ()):
        return 1.0
    return 0.6 if genre in facts.get("also", ()) else 0.0


def choose(
    role, genre="", words=(), avoid=(), like="", limit=8, opinions=(), path=None
):
    """The best saved sounds for a job, best first, with the reasons."""
    for given, allowed, what in (
        ([role], ROLES, "role"),
        ([genre] if genre else [], GENRES, "genre"),
        ([*words, *avoid], WORDS, "word"),
    ):
        wrong = [g for g in given if g not in allowed]
        if wrong:
            raise SoundsError(f"unknown {what} {wrong[0]!r}; use: {', '.join(allowed)}")
    path = Path(path or PATH)
    if not path.is_file():
        raise SoundsError(
            "there is no catalogue of sounds yet: run `tonable learn-sounds` once"
        )
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        everything = db.execute("SELECT * FROM sounds").fetchall()
    rows = [
        r
        for r in everything
        if role in json.loads(r["roles"])
        and not EMPTY.search(r["name"])
        # Silence in the recording: nothing is known about how it sounds.
        and r["measured"] != "null"
    ]
    if not rows:
        return []
    fits = _fits(rows)
    target = _mark_of(like, everything) if like else None
    marks = _marks(rows)
    taste = _opinions(rows, marks, everything, opinions)
    wanted = [w for w in KNOWLEDGE["genres"].get(genre, ()) if w not in avoid]
    scored = []
    for i, row in enumerate(rows):
        roles, fit = json.loads(row["roles"]), fits[i]
        made = genre_fit(row["library"], genre) if genre else 0.0
        if genre and genre in json.loads(row["genres"]):
            made = 1.0
        score = 2 * made + 0.8 * (roles[0] == role)
        if wanted:
            score += 0.6 * np.mean([fit.get(w, 0) for w in wanted])
        if words:
            score += 2.5 * np.mean([fit.get(w, 0) for w in words])
        if avoid:
            score -= 2.5 * np.mean([fit.get(w, 0) for w in avoid])
        # It plays its own rhythm, which is rarely what a written part needs.
        own_rhythm = "sequence" in roles and role not in ("sequence", "drums")
        score -= 1.0 * own_rhythm
        alike = None
        if target is not None:
            alike = float(marks[i] @ target)
            score += 6 * alike
        score += taste[i]
        scored.append((score, i, made, own_rhythm, alike))
    scored.sort(key=lambda s: (-s[0], rows[s[1]]["path"]))
    out, chosen, used = [], [], defaultdict(int)
    for _, i, made, own_rhythm, alike in scored:
        row = rows[i]
        if used[row["library"]] >= PER_LIBRARY:
            continue
        if any(float(marks[i] @ marks[j]) > SAME_SOUND for j in chosen):
            continue
        used[row["library"]] += 1
        chosen.append(i)
        out.append(_answer(row, fits[i], made, own_rhythm, alike, words, taste[i]))
        if len(out) == limit:
            break
    return out


def _marks(rows):
    zero = np.zeros(512)
    return np.stack(
        [
            style._unit(np.frombuffer(r["mark"], np.float16).astype(float))
            if r["mark"]
            else zero
            for r in rows
        ]
    )


def _rank(values):
    """0 for the smallest value, 1 for the largest."""
    out = np.empty(len(values))
    out[np.argsort(values, kind="stable")] = np.linspace(0, 1, len(values))
    return out


def _fits(rows):
    """For each sound {word: 0-1}: 1 if the maker says so. The measured words
    compare sounds of one role, and are a little less sure."""
    numbers = [json.loads(r["measured"] or "{}") for r in rows]

    def rank(key):
        known = [i for i, n in enumerate(numbers) if key in n]
        out = np.full(len(rows), 0.5)
        if known:
            out[known] = _rank(np.array([numbers[i][key] for i in known]))
        return out

    bright, low = rank("bright"), rank("low")
    attack, width = rank("attack"), rank("width")
    out = []
    for i, row in enumerate(rows):
        fit = {
            "low": low[i],
            "wide": width[i],
            "mono": 1 - width[i],
            "slow": attack[i],
            "fast": 1 - attack[i],
            "bright": 0.8 * bright[i],
            "dark": 0.8 * (1 - bright[i]),
        }
        fit |= dict.fromkeys(json.loads(row["words"]), 1.0)
        rough = max(fit.get("dirty", 0), fit.get("distorted", 0), fit.get("digital", 0))
        if "bright" in json.loads(row["words"]):
            rough = max(rough, 1.0)
        fit["warm"] = (1 - bright[i]) * (1 - 0.6 * rough)
        out.append(fit)
    return out


def find(name, rows):
    """The row of one sound by its path or its name."""
    wanted = name.strip().casefold()
    for row in rows:
        path = row["path"].casefold()
        if wanted in (path, path.partition("/")[2], Path(path).stem):
            return row
    named = [r for r in rows if r["name"].casefold() == wanted]
    if len(named) > 1:
        paths = ", ".join(r["path"] for r in named[:5])
        raise SoundsError(
            f"{len(named)} sounds are named {name!r}, give a path: {paths}"
        )
    return named[0] if named else None


def _mark_of(like, rows):
    row = find(like, rows)
    if row is not None:
        if not row["mark"]:
            raise SoundsError(f"there is no recording of {like!r} to compare with")
        return _marks([row])[0]
    file = Path(like).expanduser()
    if not file.is_file():
        raise SoundsError(f"like: no sound and no audio file {like!r}")
    if not style.available():
        raise SoundsError("like needs the sound model: run `tonable models`")
    try:
        return Ear(4).mark(*load(file))
    except audio.AudioError as err:
        raise SoundsError(str(err)) from None


def _opinions(rows, marks, everything, opinions):
    """What the user said about single sounds, also for sounds that are very alike.
    `opinions` is [(sound, True for liked)], later ones win."""
    direct, near = {}, np.zeros(len(rows))
    for name, liked in opinions:
        try:
            row = find(name, everything)
        except SoundsError:
            row = None
        if row is None:  # deleted or renamed since then
            continue
        sign = 1 if liked else -1
        direct[row["path"]] = sign
        if row["mark"]:
            close = marks @ _marks([row])[0]
            near += sign * np.clip((close - ALIKE) / (1 - ALIKE), 0, 1)
    out = np.clip(near, -1, 1) * 0.8
    for i, row in enumerate(rows):
        if row["path"] in direct:
            out[i] = 1.5 if direct[row["path"]] > 0 else -5.0
    return out


def _answer(row, fit, made, own_rhythm, alike, words, taste):
    facts = KNOWLEDGE["libraries"].get(row["library"], {})
    out = {
        "name": row["name"],
        "path": row["path"],
        "library": row["library"],
    }
    if facts.get("about"):
        out["about"] = facts["about"]
    out["tags"] = json.loads(row["words"])
    if made:
        out["genre"] = "made for it" if made == 1 else "fits it"
    guessed = [w for w in words if w not in out["tags"] and fit.get(w, 0) >= 0.6]
    if guessed:
        out["measured_as"] = guessed
    missing = [w for w in words if fit.get(w, 1) < 0.4]
    if missing:
        out["not_really"] = missing
    unknown = [w for w in words if w not in fit]
    if unknown:
        out["no_tag"] = unknown
    numbers = json.loads(row["measured"] or "{}")
    if numbers:
        out["attack_ms"] = numbers["attack"]
        out["bright_hz"] = numbers["bright"]
    else:
        out["unheard"] = True
    if alike is not None:
        out["alike"] = round(alike, 2)
    if own_rhythm:
        out["own_rhythm"] = True
    if facts.get("play"):
        out["play"] = facts["play"]
    if taste >= 0.4:
        out["user"] = "liked this or a very similar sound"
    elif taste <= -0.4:
        out["user"] = "disliked this or a very similar sound"
    return out


def run(user_library, again=False):
    """The command `tonable learn-sounds`."""
    print(f"User Library: {user_library}")
    if sys.platform != "darwin":
        raise ValueError("learn-sounds works on macOS only")
    result = learn(user_library, again=again)
    if not result["sounds"]:
        print("No sounds of Live and no plug-in presets (.vstpreset) found.")
        return 1
    if result["failed"]:
        print(f"{result['failed']} recordings are silent or unreadable")
    if not style.available():
        print("To find similar sounds, run `tonable models`, then this again.")
    print(f"Ready: {result['sounds']} sounds in {PATH}")
    return 0
