"""`tonable import-nks`: Native Instruments presets as presets that Live can load.

Synths such as Massive X and Absynth 6 keep their factory sounds in .nksf files, which
Live's browser does not show. A .nksf file is a RIFF file (form NIKS) with four chunks,
each of them starting with a 4-byte version:

- NISI: name, vendor, types and more, as msgpack
- NICA: knob pages for the hardware (not used here)
- PLID: which plug-in: `VST3.uid`, four 32-bit numbers, or only `VST.magic`, as msgpack
- PCHK: the state of the plug-in

A .vstpreset file is a header, the same state and a list of its parts. Some synths
(Absynth 6, SuperStarSaw) already keep a whole .vstpreset in PCHK; Massive X keeps the
bare state. Kontakt instruments are not .nksf files and cannot be read this way.
"""

import re
import struct
import sys
from collections import Counter
from pathlib import Path

HEADER = 48  # bytes before the state in a .vstpreset file
SOURCES = {"darwin": (Path("/Library/Application Support/Native Instruments"),)}


class NksError(Exception):
    pass


def default_folders(platform=None):
    """Where Native Access puts presets; other systems need an explicit folder."""
    return [f for f in SOURCES.get(platform or sys.platform, ()) if f.is_dir()]


def read(path):
    """A .nksf file as {name, plugin, type, effect, class_id, magic, state}."""
    parts = _chunks(Path(path).read_bytes())
    if "PLID" not in parts or not parts.get("PCHK"):
        raise NksError("no plug-in state inside")
    try:
        info = unpack(parts["NISI"]) if "NISI" in parts else {}
        plugin = unpack(parts["PLID"])
        uid = plugin.get("VST3.uid")
        types = [t[0] for t in info.get("types") or [] if t and t[0]]
        banks = [b for b in info.get("bankchain") or [] if b]
        class_id = struct.pack(">4I", *uid).hex().upper() if uid else None
    except (AttributeError, TypeError, KeyError, struct.error) as err:
        raise NksError(f"unexpected contents: {err}") from None
    return {
        "name": info.get("name") or Path(path).stem,
        "plugin": plugin.get("pluginName") or (banks[0] if banks else "Unknown"),
        "type": types[0] if types else "",
        "effect": info.get("deviceType") == "FX",
        "class_id": class_id,
        "magic": plugin.get("VST.magic") or None,
        "state": parts["PCHK"],
    }


def info(path):
    """What a .nksf file says about itself: name, types, modes and more."""
    parts = _chunks(Path(path).read_bytes())
    found = unpack(parts["NISI"]) if "NISI" in parts else {}
    return found if isinstance(found, dict) else {}


def vstpreset(preset):
    """The bytes of a .vstpreset file."""
    state = preset["state"]
    if state.startswith(b"VST3"):
        return state
    if not preset["class_id"]:
        raise NksError("the file does not name a VST3 plug-in")
    end = HEADER + len(state)
    return b"".join(
        (
            b"VST3",
            struct.pack("<i", 1),
            preset["class_id"].encode("ascii"),
            struct.pack("<q", end),
            state,
            b"List",
            struct.pack("<i", 2),
            b"Comp" + struct.pack("<qq", HEADER, len(state)),
            b"Cont" + struct.pack("<qq", end, 0),
        )
    )


def target(library, preset):
    """The type and the plug-in are in the name, because Live's search (and
    find_in_library) looks at names: `massive x bass` finds every bass."""
    kind = "Audio Effects" if preset["effect"] else "Instruments"
    plugin = _clean(preset["plugin"])
    label = f"{plugin} {_clean(preset['type'])}".strip()
    name = f"{_clean(preset['name'])} ({label}).vstpreset"
    return Path(library) / "Presets" / kind / "NKS" / plugin / name


def import_presets(library, folders=(), dry_run=False):
    """Write a .vstpreset for every .nksf file; existing files are never changed."""
    folders = [Path(f).expanduser() for f in folders] or default_folders()
    if not folders:
        raise ValueError("Give the folder that holds the .nksf files.")
    for folder in folders:
        if not folder.is_dir():
            raise ValueError(f"not a folder: {folder}")
    presets, failed = [], []
    for file in sorted({f for folder in folders for f in folder.rglob("*.nksf")}):
        try:
            presets.append((file, read(file)))
        except (OSError, NksError) as err:
            failed.append((file, str(err)))
    # A few old files hold only the VST2 number; the others of the same plug-in say
    # which VST3 it is: a converted VST2 plug-in has that number inside its VST3 id.
    known = {
        bytes.fromhex(p["class_id"])[3:7]: p["class_id"]
        for _, p in presets
        if p["class_id"] and bytes.fromhex(p["class_id"]).startswith(b"VST")
    }
    new, present, taken = Counter(), Counter(), set()
    for file, preset in presets:
        if not preset["class_id"] and preset["magic"]:
            preset["class_id"] = known.get(struct.pack(">I", preset["magic"]))
        try:
            data = vstpreset(preset)
        except NksError as err:
            failed.append((file, str(err)))
            continue
        path = first = target(library, preset)
        number = 2
        while str(path).casefold() in taken:
            path = first.with_name(f"{first.stem} {number}{first.suffix}")
            number += 1
        taken.add(str(path).casefold())
        if path.exists():
            present[preset["plugin"]] += 1
            continue
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        new[preset["plugin"]] += 1
    return {"new": new, "present": present, "failed": failed}


def run(library, folders=(), dry_run=False):
    result = import_presets(library, folders, dry_run)
    print(f"User Library: {library}")
    for plugin in sorted(result["new"] | result["present"]):
        verb = "to add" if dry_run else "added"
        print(
            f"{plugin}: {result['new'][plugin]} {verb}, "
            f"{result['present'][plugin]} already there"
        )
    for file, reason in result["failed"]:
        print(f"Skipped {file}: {reason}", file=sys.stderr)
    if not (result["new"] or result["present"]):
        print("No presets found.")
        return 1
    if not dry_run and result["new"]:
        print("Give Live a minute to read them, then search with refresh=true.")
    return 0


def _clean(text):
    """A name that macOS and Windows both take as a file name."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(text))
    return re.sub(r"\s+", " ", text).strip(" .") or "Unnamed"


def _chunks(data):
    if data[:4] != b"RIFF" or data[8:12] != b"NIKS":
        raise NksError("not an NKS preset")
    parts, at = {}, 12
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4 : at + 8], "little")
        body = data[at + 8 : at + 8 + size]
        if len(body) < size:
            raise NksError("the file is cut short")
        parts[data[at : at + 4].decode("latin-1")] = body[4:]  # after the version
        at += 8 + size + size % 2
    return parts


# --- msgpack, only what these files use -------------------------------------------

_NUMBERS = {
    0xCA: ">f",
    0xCB: ">d",
    0xCC: ">B",
    0xCD: ">H",
    0xCE: ">I",
    0xCF: ">Q",
    0xD0: ">b",
    0xD1: ">h",
    0xD2: ">i",
    0xD3: ">q",
}
_SIZED = {
    0xC4: (bytes, ">B"),
    0xC5: (bytes, ">H"),
    0xC6: (bytes, ">I"),
    0xD9: (str, ">B"),
    0xDA: (str, ">H"),
    0xDB: (str, ">I"),
    0xDC: (list, ">H"),
    0xDD: (list, ">I"),
    0xDE: (dict, ">H"),
    0xDF: (dict, ">I"),
}
_CONSTANTS = {0xC0: None, 0xC2: False, 0xC3: True}


def unpack(data):
    """The one msgpack value in `data`."""
    try:
        return _value(data, 0)[0]
    except (IndexError, struct.error, UnicodeDecodeError, RecursionError) as err:
        raise NksError(f"cannot read the description: {err}") from None


def _value(data, at):
    tag = data[at]
    at += 1
    if tag < 0x80:
        return tag, at
    if tag >= 0xE0:
        return tag - 256, at
    if tag in _CONSTANTS:
        return _CONSTANTS[tag], at
    if tag in _NUMBERS:
        form = _NUMBERS[tag]
        return struct.unpack_from(form, data, at)[0], at + struct.calcsize(form)
    if tag < 0x90:
        kind, size = dict, tag & 15
    elif tag < 0xA0:
        kind, size = list, tag & 15
    elif tag < 0xC0:
        kind, size = str, tag & 31
    elif tag in _SIZED:
        kind, form = _SIZED[tag]
        size = struct.unpack_from(form, data, at)[0]
        at += struct.calcsize(form)
    else:
        raise NksError(f"unknown msgpack type 0x{tag:02x}")
    if kind in (str, bytes):
        raw = bytes(data[at : at + size])
        if len(raw) < size:
            raise NksError("the description is cut short")
        return (raw.decode("utf-8") if kind is str else raw), at + size
    values = []
    for _ in range(size * 2 if kind is dict else size):
        item, at = _value(data, at)
        values.append(item)
    if kind is dict:
        return {str(k): v for k, v in zip(values[::2], values[1::2], strict=True)}, at
    return values, at
