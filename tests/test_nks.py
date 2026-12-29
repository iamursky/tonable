"""Presets of Native Instruments synths: .nksf files made here, no real ones needed."""

import struct

import pytest

from tonable import __main__, nks

MASSIVE_X = "5653544E6924486D6173736976652078"  # "VSTN" "i$Hm" "assi" "ve x"
MAGIC = int.from_bytes(b"Ni$H", "big")


def pack(value):
    if isinstance(value, dict):
        body = b"".join(pack(k) + pack(v) for k, v in value.items())
        return bytes([0x80 | len(value)]) + body
    if isinstance(value, list):
        return bytes([0x90 | len(value)]) + b"".join(pack(v) for v in value)
    if isinstance(value, int):
        return b"\xce" + struct.pack(">I", value)
    raw = value.encode()
    return b"\xd9" + bytes([len(raw)]) + raw


def chunk(name, body):
    body = struct.pack("<I", 1) + body
    return name + struct.pack("<I", len(body)) + body + b"\0" * (len(body) % 2)


def nksf(name="Bassy Circuit", kind="Bass", state=b"\2\0\0\0state", **plugin):
    plugin = plugin or {
        "VST3.uid": list(struct.unpack(">4I", bytes.fromhex(MASSIVE_X))),
        "pluginName": "Massive X",
    }
    info = {
        "name": name,
        "types": [[kind, "Synth"]],
        "bankchain": ["Massive X"],
        "deviceType": "INST",
    }
    body = b"NIKS" + chunk(b"NISI", pack(info)) + chunk(b"PLID", pack(plugin))
    body += chunk(b"PCHK", state)
    return b"RIFF" + struct.pack("<I", len(body)) + body


@pytest.fixture
def folders(tmp_path):
    source, library = tmp_path / "source", tmp_path / "User Library"
    source.mkdir()
    library.mkdir()
    return source, library


def test_a_bare_state_gets_a_header_and_a_list(folders):
    source, library = folders
    (source / "a.nksf").write_bytes(nksf())
    out = nks.import_presets(library, [source])
    assert (out["new"], out["failed"]) == ({"Massive X": 1}, [])
    file = library / "Presets/Instruments/NKS/Massive X"
    data = (file / "Bassy Circuit (Massive X Bass).vstpreset").read_bytes()
    assert data[:8] == b"VST3\1\0\0\0"
    assert data[8:40].decode() == MASSIVE_X
    at = struct.unpack("<q", data[40:48])[0]
    assert data[48:at] == b"\2\0\0\0state"
    assert data[at : at + 8] == b"List\2\0\0\0"
    assert struct.unpack("<4sqq", data[at + 8 : at + 28]) == (b"Comp", 48, 9)
    assert struct.unpack("<4sqq", data[at + 28 :]) == (b"Cont", at, 0)


def test_a_whole_vstpreset_inside_is_kept(folders):
    source, library = folders
    (source / "a.nksf").write_bytes(nksf(state=b"VST3 whole file"))
    nks.import_presets(library, [source])
    assert next(library.rglob("*.vstpreset")).read_bytes() == b"VST3 whole file"


def test_an_old_file_takes_the_id_from_the_others(folders):
    source, library = folders
    (source / "a.nksf").write_bytes(nksf(name="Init", **{"VST.magic": MAGIC}))
    out = nks.import_presets(library, [source])
    assert "does not name a VST3 plug-in" in out["failed"][0][1]
    (source / "b.nksf").write_bytes(nksf())
    out = nks.import_presets(library, [source])
    assert (out["new"], out["failed"]) == ({"Massive X": 2}, [])
    file = next(library.rglob("Init*.vstpreset"))
    assert file.read_bytes()[8:40].decode() == MASSIVE_X


def test_existing_files_stay_and_equal_names_get_a_number(folders):
    source, library = folders
    (source / "a.nksf").write_bytes(nksf(kind="Piano / Keys"))
    (source / "b.nksf").write_bytes(nksf(kind="Piano / Keys", state=b"other"))
    nks.import_presets(library, [source])
    names = sorted(f.name for f in library.rglob("*.vstpreset"))
    assert names == [
        "Bassy Circuit (Massive X Piano Keys) 2.vstpreset",
        "Bassy Circuit (Massive X Piano Keys).vstpreset",
    ]
    for file in library.rglob("*.vstpreset"):
        file.write_bytes(b"mine")
    out = nks.import_presets(library, [source])
    assert (out["new"], out["present"]) == ({}, {"Massive X": 2})
    assert {f.read_bytes() for f in library.rglob("*.vstpreset")} == {b"mine"}


@pytest.mark.parametrize("data", [b"", b"RIFFxxxxWAVE", nksf()[:-6], nksf()[:60]])
def test_a_broken_file_is_reported_and_skipped(folders, data):
    source, library = folders
    (source / "bad.nksf").write_bytes(data)
    (source / "good.nksf").write_bytes(nksf())
    out = nks.import_presets(library, [source])
    assert out["new"] == {"Massive X": 1}
    assert [f.name for f, _ in out["failed"]] == ["bad.nksf"]


def test_command_line(folders, capsys):
    source, library = folders
    (source / "a.nksf").write_bytes(nksf())
    args = ["import-nks", str(source), "--user-library", str(library)]
    assert __main__.main([*args, "--dry-run"]) == 0
    assert "Massive X: 1 to add" in capsys.readouterr().out
    assert not list(library.rglob("*.vstpreset"))
    assert __main__.main(args) == 0
    assert "Massive X: 1 added, 0 already there" in capsys.readouterr().out
    assert len(list(library.rglob("*.vstpreset"))) == 1


def test_no_folder_on_other_systems(tmp_path):
    assert nks.default_folders("linux") == []
