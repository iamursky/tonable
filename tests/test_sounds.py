"""The catalogue of saved plug-in sounds and the choice among them."""

import json
import sqlite3

import numpy as np
import pytest

from tonable import sounds, style, taste
from tonable.tools import sounds as tool

RATE = 44100


def tone(hz, seconds=1.0, attack=0.005, width=0.0):
    t = np.arange(round(seconds * RATE)) / RATE
    mono = 0.5 * np.sin(2 * np.pi * hz * t) * np.minimum(1, t / attack)
    side = width * 0.5 * np.sin(2 * np.pi * hz * 1.5 * t)
    return np.stack([mono + side, mono - side])


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A User Library with three Kontakt sounds, Kontakt's list and recordings."""
    content = tmp_path / "Content"
    user = tmp_path / "User Library"
    database = tmp_path / "komplete.db3"
    made = [
        # name, library, folder, category, mode, saved as
        ("Night Sub", "Nacht", "Bass", ("Bass", "Synth"), "Dark", "Nacht Bass"),
        ("Sun Bass", "Utopia", "Bass", ("Bass", "Synth"), "Bright", "Utopia Bass"),
        ("Night Sub", "Utopia", "Pad", ("Synth Pad", "Basic"), "Airy", "Utopia Pad"),
    ]
    with sqlite3.connect(database) as db:
        db.executescript(
            "CREATE TABLE k_category (id, category, subcategory, subsubcategory);"
            "CREATE TABLE k_mode (id, name);"
            "CREATE TABLE k_sound_info (id, file_name, file_ext);"
            "CREATE TABLE k_sound_info_category (sound_info_id, category_id);"
            "CREATE TABLE k_sound_info_mode (sound_info_id, mode_id);"
        )
        for i, (name, lib, folder, category, mode, label) in enumerate(made):
            file = content / f"{lib} Library/Snapshots/{lib}/{folder}/{name}.nksn"
            recording = file.parent / ".previews" / f"{file.name}.ogg"
            recording.parent.mkdir(parents=True, exist_ok=True)
            recording.write_text(mode)
            db.execute("INSERT INTO k_category VALUES (?, ?, ?, NULL)", (i, *category))
            db.execute("INSERT INTO k_mode VALUES (?, ?)", (i, mode))
            db.execute("INSERT INTO k_sound_info VALUES (?, ?, 'nksn')", (i, str(file)))
            db.execute("INSERT INTO k_sound_info_category VALUES (?, ?)", (i, i))
            db.execute("INSERT INTO k_sound_info_mode VALUES (?, ?)", (i, i))
            preset = user / "Presets/Instruments/Kontakt" / lib
            preset.mkdir(parents=True, exist_ok=True)
            (preset / f"{name} (Kontakt {label}).vstpreset").write_bytes(b"VST3")
    heard = {"Dark": tone(60), "Bright": tone(3000), "Airy": tone(400, attack=0.5)}
    monkeypatch.setattr(sounds, "load", lambda p: (heard[open(p).read()], RATE))
    monkeypatch.setattr(sounds, "PREVIEWS", tmp_path / "none")
    monkeypatch.setattr(sounds, "LIVE_DATA", tmp_path / "none")
    monkeypatch.setattr(sounds.nks, "default_folders", lambda: [])
    monkeypatch.setattr(style, "available", lambda: False)
    monkeypatch.setattr(sounds, "PATH", tmp_path / "sounds.db")
    return user, [database]


def learn(library, **more):
    user, databases = library
    return sounds.learn(user, databases=databases, say=lambda _: None, **more)


def rows():
    with sqlite3.connect(sounds.PATH) as db:
        db.row_factory = sqlite3.Row
        return {r["path"]: r for r in db.execute("SELECT * FROM sounds")}


def test_learn_reads_tags_of_the_right_sound(library):
    assert learn(library)["heard"] == 3
    found = {r["library"] + " " + r["name"]: r for r in rows().values()}
    assert set(found) == {"Nacht Night Sub", "Utopia Sun Bass", "Utopia Night Sub"}
    # Two sounds share a name: the folder and the label tell them apart.
    assert json.loads(found["Nacht Night Sub"]["roles"]) == ["bass"]
    assert json.loads(found["Utopia Night Sub"]["roles"]) == ["pad"]
    assert json.loads(found["Nacht Night Sub"]["words"]) == ["dark"]


def test_learn_again_only_hears_what_is_new(library, monkeypatch):
    learn(library)
    monkeypatch.setattr(sounds, "load", lambda p: pytest.fail("heard twice"))
    assert learn(library)["heard"] == 0
    next(library[0].rglob("Sun Bass*")).unlink()
    assert learn(library)["sounds"] == 2
    assert len(rows()) == 2


def test_unreadable_recording_is_not_tried_forever(library, monkeypatch):
    def broken(_):
        raise sounds.audio.AudioError("no")

    monkeypatch.setattr(sounds, "load", broken)
    assert learn(library)["failed"] == 3
    assert learn(library)["failed"] == 0


def test_measure():
    low, high = sounds.measure(tone(60), RATE), sounds.measure(tone(3000), RATE)
    assert low["low"] > 0.9 > 0.1 > high["low"]
    assert 50 < low["bright"] < 70 and 2900 < high["bright"] < 3100
    assert low["width"] == 0 < sounds.measure(tone(300, width=0.5), RATE)["width"]
    slow = sounds.measure(tone(300, attack=0.6), RATE)
    assert slow["attack"] > 400 > 50 > low["attack"]
    assert sounds.measure(np.zeros((2, RATE)), RATE) is None


def test_choose_by_genre_and_words(library):
    learn(library)
    assert sounds.choose("bass", "techno")[0]["library"] == "Nacht"
    assert sounds.choose("bass", "trance")[0]["library"] == "Utopia"
    assert sounds.choose("bass", words=["bright"])[0]["name"] == "Sun Bass"
    assert sounds.choose("bass", avoid=["bright"])[0]["name"] == "Night Sub"
    best = sounds.choose("pad", "trance")[0]
    assert best["genre"] == "made for it"
    assert best["path"].startswith("User Library/Presets/Instruments/Kontakt/Utopia/")
    assert sounds.choose("organ") == []


def test_choose_follows_the_users_opinion(library):
    learn(library)
    first = sounds.choose("bass", "techno")[0]
    after = sounds.choose("bass", "techno", opinions=[(first["path"], False)])
    assert after[0]["name"] == "Sun Bass"
    assert "disliked" in after[-1]["user"]
    # A sound deleted since then is ignored.
    assert sounds.choose("bass", "techno", opinions=[("gone", False)])[0] == first


def test_choose_refuses_unknown_words_and_a_missing_catalogue(library):
    with pytest.raises(sounds.SoundsError, match="learn-sounds"):
        sounds.choose("bass")
    learn(library)
    with pytest.raises(sounds.SoundsError, match="unknown word 'fluffy'"):
        sounds.choose("bass", words=["fluffy"])


def test_like_and_opinions_reach_similar_sounds(library):
    learn(library)
    near, far = np.eye(512)[0], np.eye(512)[1]
    marks = {"Night Sub": near, "Sun Bass": far}
    with sqlite3.connect(sounds.PATH) as db:
        for name, mark in marks.items():
            blob = mark.astype(np.float16).tobytes()
            db.execute("UPDATE sounds SET mark = ? WHERE name = ?", (blob, name))
    assert sounds.choose("bass", like="Sun Bass")[0]["alike"] == 1
    with pytest.raises(sounds.SoundsError, match="give a path"):
        sounds.choose("bass", like="Night Sub")
    pad = next(p for p in rows() if "Pad" in p)
    best = sounds.choose("bass", "trance", opinions=[(pad, True)])
    assert "liked" in next(b for b in best if b["name"] == "Night Sub")["user"]


def test_live_sounds_come_with_tags_and_recordings(library, tmp_path):
    pack = tmp_path / "Night Pack"
    recording = pack / "Ableton Folder Info/Previews/Sounds/Deep One.adg.ogg"
    recording.parent.mkdir(parents=True)
    recording.write_text("Dark")
    database = tmp_path / "Live-files-1.db"
    tag, up = sounds.KEYWORD, len(pack.parts)
    files = [  # id, parent, type, place, device type, name
        *((i, i - 1 or None, 0, 0, 0, n) for i, n in enumerate(pack.parts, 1)),
        (50, up, 0, up, 0, "Sounds"),
        (51, 50, 0, up, 1, "Deep One.adg"),
        (52, 50, 0, up, 1, "Kick One.adg"),
        (53, 50, 0, up, 2, "Hall.adv"),
        (60, None, tag, 0, 0, "Bass"),
        (61, 60, tag, 0, 0, "Synth Bass"),
        (62, None, tag, 0, 0, "Character"),
        (63, 62, tag, 0, 0, "Dark"),
        (64, None, tag, 0, 0, "Drums"),
        (65, 64, tag, 0, 0, "Kick"),
        (66, None, tag, 0, 0, "Genres"),
        (67, 66, tag, 0, 0, "Techno"),
    ]
    with sqlite3.connect(database) as db:
        db.executescript(
            "CREATE TABLE files (file_id, parent_id, file_type, place_id, device_type, "
            "name); CREATE TABLE keywords (file_id, keyw_id);"
            "CREATE TABLE places (file_id, name, folder_kind);"
        )
        db.executemany("INSERT INTO files VALUES (?, ?, ?, ?, ?, ?)", files)
        db.execute("INSERT INTO places VALUES (?, 'Night Pack', 0)", (up,))
        tagged = [(51, 61), (51, 63), (51, 67), (52, 65), (53, 63)]
        db.executemany("INSERT INTO keywords VALUES (?, ?)", tagged)
    learn(library, live=database)
    path = "Packs/Night Pack/Sounds/Deep One.adg"
    row = rows()[path]
    assert row["preview"] == str(recording)
    assert (row["roles"], row["words"]) == ('["bass"]', '["dark"]')
    assert len(rows()) == 4  # no single kick, no effect
    best = sounds.choose("bass", "techno", ["dark"])
    assert (best[0]["path"], best[0]["genre"]) == (path, "made for it")


def test_knowledge_is_consistent():
    facts = sounds.KNOWLEDGE
    for name, library in facts["libraries"].items():
        assert set(library["core"] + library["also"]) <= set(sounds.GENRES), name
        assert not set(library["core"]) & set(library["also"]), name
        assert library["about"], name
    for genre, words in facts["genres"].items():
        assert words and set(words) <= set(sounds.WORDS), genre
    assert set(facts["mode_roles"].values()) <= set(sounds.ROLES)


def test_tool_uses_the_taste_profile(library, monkeypatch, tmp_path):
    learn(library)
    monkeypatch.setattr(taste, "PATH", tmp_path / "taste.json")
    first = tool.choose_sound(role="bass", genre="techno")["sounds"][0]
    taste.add("dislike", "too thin", sound=first["path"])
    assert "too thin" in taste.profile() and first["path"] in taste.profile()
    second = tool.choose_sound(role="bass", genre="techno")["sounds"][0]
    assert second["name"] != first["name"]
