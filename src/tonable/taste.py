"""The user's taste: what they said about music, kept on this computer only.

The profile is ~/.tonable/taste.json. It is personal, so it never goes into the
package. Each entry keeps the user's own words apart from the model's guess about the
cause: a wrong guess must not become a rule.
"""

import json
import os
import tempfile
from datetime import date
from pathlib import Path

PATH = Path("~/.tonable/taste.json").expanduser()
HEADINGS = {
    "like": "Wants",
    "dislike": "Does not want",
    "reference": "Reference tracks",
}
KINDS = tuple(HEADINGS)
# Numbers of listen action=study that a complaint can point to: (more is better, the
# smallest change one is likely to hear). The limits were chosen for Tonable.
MEASURES = {
    "punch": (True, 0.7),
    "drop_entry": (True, 2.0),
    "same_bars": (False, 4),
    "bar_change": (True, 0.4),
    "slow_start": (False, 8),
    "buzz": (False, 2.0),
}
# music_guide sends the whole profile to the model, so it must stay short.
MAX_ENTRIES = 60
MAX_TEXT = 400

INTRO = """\
# The user's taste

These notes come from the user's own feedback. They win over every guide and over
review_music. What the user asks for now wins over these notes. If two notes disagree,
the later one wins. A guess is only a guess: test it, do not treat it as a rule."""
CHECK = """\
Before you show a result, go through "Does not want" line by line and fix what
matches. When the user judges the music, save it with the taste tool."""
REMINDER = (
    "The user has a taste profile that wins over this guide. If you have not read it "
    "in this conversation, call music_guide with topic=taste first."
)
EMPTY = """\
# The user's taste

Nothing is saved yet. Ask the user for one or two tracks they like and what they want
to hear. Save the answer, and every later opinion on the music, with the taste tool."""


class TasteError(Exception):
    """The profile cannot be read or changed; the text is for the model."""


def load():
    """All entries, oldest first. A missing file is an empty profile."""
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as err:
        raise TasteError(f"cannot read {PATH}: {err}") from None
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not all(map(_valid, entries)):
        raise TasteError(f"{PATH} is not a taste profile; nothing was changed")
    return entries


def _valid(entry):
    return (
        isinstance(entry, dict)
        and type(entry.get("id")) is int
        and entry.get("kind") in KINDS
        and all(isinstance(entry.get(k), str) for k in ("words", "date"))
        and all(isinstance(entry.get(k, ""), str) for k in ("about", "guess", "sound"))
        and _valid_measure(entry.get("measured"))
    )


def _valid_measure(measured):
    return measured is None or (
        isinstance(measured, dict)
        and isinstance(measured.get("measure"), str)
        and type(measured.get("value")) in (int, float)
        and isinstance(measured.get("at", ""), str)
    )


def add(kind, words, about="", guess="", measured=None, sound=""):
    """Save one opinion and return it. `measured` is the number of the track they
    spoke about: {"measure": one of MEASURES, "value": number, "at": "m:ss" or ""}.
    `sound` is one saved sound the opinion is about, for choose_sound."""
    fields = {"words": words, "about": about, "guess": guess, "sound": sound}
    # One line per field, so a note cannot look like a heading of the profile.
    fields = {name: " ".join(value.split()) for name, value in fields.items()}
    if not fields["words"]:
        raise TasteError("words is empty: give what the user said")
    for name, value in fields.items():
        if len(value) > MAX_TEXT:
            raise TasteError(f"{name} is longer than {MAX_TEXT} characters")
    entries = load()
    for entry in entries:
        if all(entry.get(name, "") == value for name, value in fields.items()):
            if entry["kind"] == kind:
                if measured and entry.get("measured") != measured:
                    entry["measured"] = measured
                    _save(entries)
                return entry
    if len(entries) >= MAX_ENTRIES:
        raise TasteError(
            f"the profile is full ({MAX_ENTRIES} notes): read it and remove notes "
            "that are out of date or say the same thing"
        )
    entry = {
        "id": max((e["id"] for e in entries), default=0) + 1,
        "kind": kind,
        "date": date.today().isoformat(),
        **{name: value for name, value in fields.items() if value},
        **({"measured": measured} if measured else {}),
    }
    _save([*entries, entry])
    return entry


def remove(number):
    """Delete one entry and return it."""
    entries = load()
    for entry in entries:
        if entry["id"] == number:
            _save([e for e in entries if e is not entry])
            return entry
    raise TasteError(f"there is no note {number}")


def _save(entries):
    write(PATH, {"entries": entries})


def write(path, data):
    """Replace a JSON file in one step, readable by its owner only."""
    temporary = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # mkstemp creates the file with owner-only access.
        handle, temporary = tempfile.mkstemp(prefix=f"{path.stem}-", dir=path.parent)
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    except OSError as err:
        if temporary:
            Path(temporary).unlink(missing_ok=True)
        raise TasteError(f"cannot write {path}: {err}") from None


def profile():
    """The profile as Markdown for the model."""
    entries = load()
    if not entries:
        return EMPTY
    parts = [INTRO]
    for kind, heading in HEADINGS.items():
        lines = [_line(entry) for entry in entries if entry["kind"] == kind]
        if lines:
            parts.append("\n".join([f"## {heading}", *lines]))
    return "\n\n".join([*parts, CHECK])


def _line(entry):
    line = f'- [{entry["id"]}] {entry["date"]}: "{entry["words"]}"'
    if entry.get("sound"):
        line += f" (sound: {entry['sound']})"
    if entry.get("about"):
        line += f" (about: {entry['about']})"
    if entry.get("guess"):
        line += f" Guess: {entry['guess']}"
    if entry.get("measured"):
        at = entry["measured"].get("at")
        line += f" Measured then: {entry['measured']['measure']} "
        line += f"{entry['measured']['value']:g}" + (f" at {at}" if at else "")
    return line


def sounds():
    """[(sound, True for liked)] for every opinion on a single sound, oldest first."""
    return [
        (entry["sound"], entry["kind"] == "like")
        for entry in load()
        if entry.get("sound") and entry["kind"] != "reference"
    ]


# --- old complaints against a new draft --------------------------------------


def check(profile):
    """What the user disliked and Tonable measured, against the same number of a new
    study profile: did it get better, or is it back?"""
    out = []
    for entry in load():
        then = entry.get("measured")
        if entry["kind"] != "dislike" or not then or then["measure"] not in MEASURES:
            continue
        more, limit = MEASURES[then["measure"]]
        row = {"note": entry["id"], "words": entry["words"]}
        row |= {"measure": then["measure"], "then": then["value"]}
        now, place = _now(profile, then["measure"], then.get("at", ""))
        if now is None:
            hint = "; study with separate" if then["measure"] == "buzz" else ""
            out.append(row | {"state": f"not measured in this file{hint}"})
            continue
        gain = (now - then["value"]) * (1 if more else -1)
        if gain >= limit:
            state = "better than then"
        elif gain > -limit:
            state = "same as when the user complained"
        else:
            state = "worse than when the user complained"
        out.append(row | {"now": now, **place, "state": state})
    return out


def _now(profile, measure, at):
    """(the number in a study profile, where it is)."""
    change, form = profile.get("change", {}), profile.get("form", {})
    if measure == "punch":
        return profile.get("punch_db"), {}
    if measure == "bar_change":
        return change.get("bar_to_bar_db"), {}
    if measure == "slow_start":
        return form.get("seconds_to_first_full_section"), {}
    if measure == "same_bars":
        return change.get("longest_same_bars"), {"at": change.get("same_from")}
    if measure == "buzz":
        found = profile.get("parts") or {}
        return found.get("buzz_db"), {"at": found.get("buzz_at")}
    drops = form.get("drops")
    if not drops:
        return None, {}
    if at:
        # A new draft may be longer or shorter, so take the drop closest in time.
        drop = min(drops, key=lambda d: abs(seconds(d["at"]) - seconds(at)))
    else:
        drop = min(drops, key=lambda d: d["lift_db"])
    return drop["lift_db"], {"at": drop["at"]}


def seconds(clock):
    """Seconds of "m:ss"; TasteError if it is something else."""
    minutes, _, rest = clock.strip().partition(":")
    if not (minutes.isdecimal() and rest.isdecimal() and int(rest) < 60):
        raise TasteError(f"at must be a time like 2:07, not {clock!r}")
    return int(minutes) * 60 + int(rest)


def with_guide(body, full):
    """A guide with the user's taste before it: all of it, or a one-line reminder."""
    try:
        if full:
            return f"{profile()}\n\n{body}"
        return f"{REMINDER}\n\n{body}" if load() else body
    except TasteError as err:
        # A broken profile must not hide the guide, and the user should know.
        return f"The user's taste profile was not read, tell the user: {err}\n\n{body}"
