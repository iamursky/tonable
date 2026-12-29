"""The journal of drafts: which sounds each draft had and what the user said.

The taste profile is short text for the model. This file is data to learn from later:
an opinion counts only if it is known which sounds it was about. Live writes the path of
every loaded preset into the Set file, so a draft is described from there, not from
memory. The journal is ~/.tonable/drafts.json and never goes into the package.
"""

import gzip
import json
import math
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path

from tonable.soundbook import KNOWLEDGE
from tonable.taste import TasteError, seconds, write

PATH = Path("~/.tonable/drafts.json").expanduser()
MAX_SAMPLES = 32  # of an instrument built by hand
REST = 2.0  # seconds; a longer one ends a span
KINDS = ("like", "dislike")
# What an opinion is about. A complaint about the notes says nothing about the sound.
SUBJECTS = ("sound", "notes", "mix")
# Containers and synths that make sound; everything else on a track is an effect.
INSTRUMENTS = {
    "InstrumentGroupDevice",
    "DrumGroupDevice",
    "OriginalSimpler",
    "MultiSampler",
    "PluginDevice",
    "AuPluginDevice",
    "MxDeviceInstrument",
    "Operator",
    "InstrumentVector",
    "InstrumentMeld",
    "Drift",
    "UltraAnalog",
    "Collision",
    "LoungeLizard",
    "StringStudio",
    "InstrumentImpulse",
}
PLUGINS = {"PluginDevice", "AuPluginDevice"}


# --- the Set file -------------------------------------------------------------


def read_set(file, starts_at=0.0, ends_at=math.inf):
    """{tempo, parts} of a saved Set. A part is a track that can be heard in the
    Arrangement: {part, sounds, effects, plays}, plays in seconds of the recording,
    which is the Set from `starts_at` to `ends_at` seconds: one Set may hold several
    versions one after another. One tempo is assumed."""
    path = Path(file).expanduser()
    if path.suffix.lower() != ".als":
        raise TasteError(f"{path.name} is not a Live Set (.als)")
    try:
        with gzip.open(path) as handle:
            live_set = ET.parse(handle).getroot().find("LiveSet")
    except (OSError, EOFError, ET.ParseError) as err:
        raise TasteError(f"cannot read {path}: {err}") from None
    tracks = live_set.find("Tracks") if live_set is not None else None
    if tracks is None:
        raise TasteError(f"{path.name} holds no tracks")
    main = live_set.find("MainTrack")
    main = live_set.find("MasterTrack") if main is None else main
    tempo = main.find(".//Mixer/Tempo/Manual") if main is not None else None
    if tempo is None:
        raise TasteError(f"{path.name} holds no tempo")
    tempo = float(tempo.get("Value"))
    groups = {t.get("Id"): t for t in tracks if t.tag == "GroupTrack"}
    parts = []
    for track in tracks:
        if track.tag not in ("MidiTrack", "AudioTrack") or not _is_on(track, groups):
            continue
        clips = _clips(track)
        beat = 60 / tempo
        clips = [c for c in clips if _spans([c], beat, starts_at, ends_at)]
        plays = _spans(clips, beat, starts_at, ends_at)
        sounds, effects = _devices(track)
        if track.tag == "AudioTrack":
            sounds = _samples(clips)
        if plays and sounds:
            parts.append(
                {
                    "part": _value(track, "Name/EffectiveName"),
                    "sounds": sounds,
                    "effects": effects,
                    "plays": plays,
                }
            )
    return {"tempo": round(tempo, 2), "parts": parts}


def _value(element, path):
    found = element.find(path)
    return found.get("Value") or "" if found is not None else ""


def _is_on(track, groups):
    while track is not None:
        if _value(track, "DeviceChain/Mixer/Speaker/Manual") == "false":
            return False
        track = groups.get(_value(track, "TrackGroupId"))
    return True


def _clips(track):
    """Timeline clips that make sound."""
    return [
        clip
        for events in track.iterfind(".//ArrangerAutomation/Events")
        for clip in events
        if _value(clip, "Disabled") != "true"
        and (
            clip.tag == "AudioClip"
            or (clip.tag == "MidiClip" and clip.find(".//MidiNoteEvent") is not None)
        )
    ]


def _heard(clip):
    """[(begin, end)] in beats of the Set: the notes that are on, or the audio clip."""
    begin, end = (float(_value(clip, f"Current{side}")) for side in ("Start", "End"))
    if clip.tag == "AudioClip":
        return [(begin, end)]
    first, last, skip = (
        float(_value(clip, f"Loop/{name}") or 0)
        for name in ("LoopStart", "LoopEnd", "StartRelative")
    )
    length = last - first
    looped = _value(clip, "Loop/LoopOn") == "true" and length > 0
    out = []
    for note in clip.iter("MidiNoteEvent"):
        if note.get("IsEnabled") == "false":
            continue
        at = float(note.get("Time")) - first
        if looped and not 0 <= at < length:
            continue
        at += begin - skip
        while at < end:
            stop = min(at + float(note.get("Duration")), end)
            if stop > begin:
                out.append((max(at, begin), stop))
            if not looped:
                break
            at += length
    return out


def _spans(clips, beat, starts_at, ends_at):
    """When the clips sound, in seconds of the recording; short rests are left out."""
    out = []
    for begin, end in sorted(span for clip in clips for span in _heard(clip)):
        begin = round(max(begin * beat - starts_at, 0.0), 2)
        end = round(min(end * beat, ends_at) - starts_at, 2)
        if end <= begin:
            continue
        if out and begin <= out[-1][1] + REST:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([begin, end])
    return out


def _devices(track):
    """(sounds, names of effects) of a track's own device chain."""
    sounds, effects = [], []
    for device in track.iterfind("DeviceChain/DeviceChain/Devices/*"):
        if _value(device, "On/Manual") == "false":
            continue
        if device.tag not in INSTRUMENTS:
            effects.append(device.tag)
            continue
        preset = _place(device.find("LastPresetRef"))
        if device.tag in PLUGINS and not preset:
            preset = _place(device.find("SourceContext"))
        name = _value(device, "UserName") or Path(preset).stem
        if not name and device.tag in PLUGINS:
            name = _value(device, "PluginDesc/*/Name") or _value(
                device, "PluginDesc/*/PlugName"
            )
        sound = {"sound": preset, "name": name or device.tag}
        if not preset:
            # Built by hand: the samples in it are all that is known.
            found = (_place(ref) for ref in device.iter("SampleRef"))
            sound["samples"] = list(dict.fromkeys(filter(None, found)))[:MAX_SAMPLES]
        sounds.append(sound)
    # An effect plug-in has no preset and stands after the instrument.
    if len(sounds) > 1:
        extra = [s for s in sounds[1:] if not s["sound"] and not s["samples"]]
        effects += [s["name"] for s in extra]
        sounds = [s for s in sounds if s not in extra]
    return sounds, effects


def _samples(clips):
    places = dict.fromkeys(_place(clip.find("SampleRef")) for clip in clips)
    return [{"sound": p, "name": Path(p).stem} for p in places if p]


def _place(holder):
    """Where the file of a preset or sample is, as Live's browser names it:
    "User Library/...", "Packs/<pack>/...", also for the Core Library; else its path."""
    ref = holder.find(".//FileRef") if holder is not None else None
    path = _value(ref, "Path") if ref is not None else ""
    # A device that never got a preset points to its default, a bare file name.
    if path.count("/") < 2:
        return ""
    pack, inside = _value(ref, "LivePackName"), _value(ref, "RelativePath")
    if pack and inside and not inside.startswith("."):
        return f"Packs/{pack}/{inside}"
    for root, shown in (("/User Library/", ""), ("/Core Library/", "Packs")):
        if root in path:
            return f"{shown}{root}{path.partition(root)[2]}".lstrip("/")
    return path


# --- the journal --------------------------------------------------------------


def load():
    """{drafts, opinions}; a missing file is an empty journal."""
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"drafts": [], "opinions": []}
    except (OSError, ValueError) as err:
        raise TasteError(f"cannot read {PATH}: {err}") from None
    if not (
        isinstance(data, dict)
        and all(isinstance(data.get(k), list) for k in ("drafts", "opinions"))
        and all(_valid_draft(d) for d in data["drafts"])
        and all(_valid_opinion(o) for o in data["opinions"])
    ):
        raise TasteError(f"{PATH} is not a journal of drafts; nothing was changed")
    return data


def _valid_draft(draft):
    return (
        isinstance(draft, dict)
        and isinstance(draft.get("draft"), str)
        and isinstance(draft.get("parts"), list)
        and all(
            isinstance(p, dict)
            and isinstance(p.get("part"), str)
            and isinstance(p.get("sounds"), list)
            and isinstance(p.get("plays"), list)
            for p in draft["parts"]
        )
    )


def _valid_opinion(opinion):
    return (
        isinstance(opinion, dict)
        and type(opinion.get("id")) is int
        and opinion.get("kind") in KINDS
        and all(isinstance(opinion.get(k), str) for k in ("draft", "words"))
        and isinstance(opinion.get("parts", []), list)
        and isinstance(opinion.get("at", ""), str)
        and opinion.get("subject", "") in ("", *SUBJECTS)
    )


def save(draft, file, genre="", starts_at="", ends_at="", day=None):
    """Describe a draft from its Set file. The same name again replaces it, unless the
    user has judged it: their words are about the sounds that were there then."""
    name = " ".join(draft.split())
    if not name:
        raise TasteError("draft is empty: give the track and number, e.g. So Low 5")
    data = load()
    begin = seconds(starts_at) if starts_at.strip() else 0.0
    end = seconds(ends_at) if ends_at.strip() else math.inf
    if end <= begin:
        raise TasteError("ends_at must be after starts_at")
    content = read_set(file, begin, end)
    if not content["parts"]:
        raise TasteError("nothing plays in the Arrangement of this Set")
    path = Path(file).expanduser()
    entry = {
        "draft": name,
        "genre": " ".join(genre.split()),
        "date": day or date.today().isoformat(),
        "set": str(path),
        "set_saved": datetime.fromtimestamp(path.stat().st_mtime).isoformat(
            timespec="seconds"
        ),
        **content,
    }
    others = []
    for old in data["drafts"]:
        if old["draft"].casefold() != name.casefold():
            others.append(old)
        elif old["parts"] != entry["parts"] and any(
            o["draft"] == old["draft"] for o in data["opinions"]
        ):
            raise TasteError(
                f"the user has already judged {old['draft']}, and this Set differs "
                "from it: save it under a new name"
            )
        else:
            entry["draft"] = old["draft"]
    write(PATH, {**data, "drafts": [*others, entry]})
    return entry


def judge(draft, kind, words, parts=(), at="", subject="", sound="", day=None):
    """Tie the user's words to a saved draft, to parts of it or to a moment. `sound`
    is a preset: the parts that play it are taken."""
    words = " ".join(words.split())
    if not words:
        raise TasteError("words is empty: give what the user said")
    if kind not in KINDS:
        raise TasteError("an opinion on a draft is like or dislike")
    data = load()
    known = _find(data, draft)
    names = {p["part"].casefold(): p["part"] for p in known["parts"]}
    wrong = [p for p in parts if p.strip().casefold() not in names]
    if wrong:
        have = ", ".join(names.values())
        raise TasteError(f"{known['draft']} has no part {wrong[0]!r}; it has: {have}")
    if sound and not parts:
        parts = [
            p["part"]
            for p in known["parts"]
            if any(s["sound"] == sound for s in p["sounds"])
        ]
        if not parts:
            raise TasteError(f"{known['draft']} does not play {sound}; give parts")
    if subject not in ("", *SUBJECTS):
        raise TasteError(f"subject is one of: {', '.join(SUBJECTS)}")
    at = at.strip()
    if at:
        seconds(at)
    opinion = {
        "draft": known["draft"],
        "kind": kind,
        "words": words,
        **({"parts": [names[p.strip().casefold()] for p in parts]} if parts else {}),
        **({"at": at} if at else {}),
        **({"subject": subject} if subject else {}),
    }
    for old in data["opinions"]:
        if {k: v for k, v in old.items() if k not in ("id", "date")} == opinion:
            return old
    number = max((o["id"] for o in data["opinions"]), default=0) + 1
    opinion = {"id": number, "date": day or date.today().isoformat(), **opinion}
    write(PATH, {**data, "opinions": [*data["opinions"], opinion]})
    return opinion


def forget(number):
    """Delete an opinion that was saved by mistake and return it."""
    data = load()
    for opinion in data["opinions"]:
        if opinion["id"] == number:
            rest = [o for o in data["opinions"] if o is not opinion]
            write(PATH, {**data, "opinions": rest})
            return opinion
    raise TasteError(f"there is no opinion {number}")


def _find(data, name):
    wanted = " ".join(name.split()).casefold()
    for draft in data["drafts"]:
        if draft["draft"].casefold() == wanted:
            return draft
    last = ", ".join(d["draft"] for d in data["drafts"][-5:]) or "none"
    raise TasteError(
        f"no draft {name!r} in the journal: save it first with action=draft. "
        f"Last saved: {last}"
    )


def about(opinion, draft):
    """(scope, parts) an opinion is about. scope: "part" if the parts were named,
    "moment" for everything that plays at that time, "draft" for the whole track."""
    if opinion.get("parts"):
        named = [p for p in draft["parts"] if p["part"] in opinion["parts"]]
        return "part", named
    if opinion.get("at"):
        at = seconds(opinion["at"])
        # The user's times are whole seconds.
        return "moment", [
            p
            for p in draft["parts"]
            if any(begin - 1 <= at <= end + 0.5 for begin, end in p["plays"])
        ]
    return "draft", draft["parts"]


def roles_of(part, sound):
    """The jobs of a sound in this track, in the words of choose_sound, best guess
    first: from the names of the part, of the sound and of its folder."""
    texts = [part, sound["name"], Path(sound["sound"]).parent.name]
    return list(
        dict.fromkeys(
            role
            for text in texts
            for role, pattern in KNOWLEDGE["roles"].items()
            if re.search(pattern, text, re.IGNORECASE)
        )
    )


def examples():
    """What a model can learn from: one row per opinion and sound.

    among is how many sounds share the opinion: with 1 it is about this very sound,
    with 15 it says little about each of them. subject: "sound", "notes", "mix" or
    "" for unclear or everything. Rows of one `opinion` belong together:
    never put them on both sides of a train and test split."""
    data = load()
    drafts = {d["draft"]: d for d in data["drafts"]}
    out = []
    for opinion in data["opinions"]:
        draft = drafts.get(opinion["draft"])
        if draft is None:
            continue
        scope, parts = about(opinion, draft)
        rows = [(p, s) for p in parts for s in p["sounds"]]
        for part, sound in rows:
            out.append(
                {
                    "opinion": opinion["id"],
                    "kind": opinion["kind"],
                    "words": opinion["words"],
                    "subject": opinion.get("subject", ""),
                    "scope": scope,
                    "among": len(rows),
                    "sound": sound["sound"],
                    "name": sound["name"],
                    "samples": sound.get("samples", []),
                    "part": part["part"],
                    "roles": roles_of(part["part"], sound),
                    "effects": part.get("effects", []),
                    "draft": draft["draft"],
                    "genre": draft.get("genre", ""),
                    "tempo": draft.get("tempo"),
                }
            )
    return out


def summary(name=""):
    """The journal in short, for the model; one draft of it if `name` is given."""
    data = load()
    rows = examples()
    wanted = [_find(data, name)] if name.strip() else data["drafts"]
    return {
        "drafts": [
            {
                "draft": d["draft"],
                "genre": d.get("genre", ""),
                "parts": [p["part"] for p in d["parts"]],
                "opinions": [
                    {k: v for k, v in o.items() if k not in ("draft", "date")}
                    for o in data["opinions"]
                    if o["draft"] == d["draft"]
                ],
            }
            for d in wanted
        ],
        "opinions": len(data["opinions"]),
        "opinions_about_one_sound": len(
            {r["opinion"] for r in rows if r["among"] == 1}
        ),
        "file": str(PATH),
    }
