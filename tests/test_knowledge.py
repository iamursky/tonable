"""music_guide and review_music, through the real command table and the fake Live."""

import re
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_integration import live, run_tool  # noqa: F401 - live is a fixture

import fake_live
from tonable import guides, review, server, songs
from tonable.tools import knowledge


def note(midi, start, length=1.0, velocity=100, **extra):
    return {
        "pitch": f"{'C C# D D# E F F# G G# A A# B'.split()[midi % 12]}{midi // 12 - 2}",
        "midi": midi,
        "start": start,
        "length": length,
        "velocity": velocity,
        **extra,
    }


def clip(notes, length=16.0, **extra):
    loop = {"start_beats": 0.0, "end_beats": length}
    return {"length_beats": length, "loop": loop, "notes": notes, **extra}


def said(findings):
    return " | ".join(f["what"] for f in findings)


# --- guides ------------------------------------------------------------------


@pytest.mark.parametrize("topic", guides.TOPICS)
def test_guides_are_short_and_name_their_sources(topic):
    body = guides.read(topic)
    assert body.startswith("# ") and "\nSources" in body
    assert len(body.split()) < 600


def test_guides_name_only_real_tools():
    import asyncio

    tools = {tool.name for tool in asyncio.run(server.mcp.list_tools())}
    verbs = r"read|write|update|load|create|review|find|set|configure|music"
    for topic in guides.TOPICS:
        named = set(re.findall(rf"\b(?:{verbs})_[a-z_]+\b", guides.read(topic)))
        assert named <= tools, (topic, named - tools)


def test_guide_works_without_live(monkeypatch, tmp_path):
    from tonable import bridge

    monkeypatch.setattr(server, "bridge", bridge.Bridge(tmp_path / "none.json"))
    assert knowledge.music_guide("drums").startswith("# Drums")


# --- checks ------------------------------------------------------------------


def test_flat_velocity_is_reported_unless_live_varies_it():
    flat = [note(60 + i, i) for i in range(8)]
    assert "same velocity" in said(review.review_clip(clip(flat), False, 4))
    shaped = [{**n, "velocity": 70 + 5 * i} for i, n in enumerate(flat)]
    assert review.review_clip(clip(shaped), False, 4) == []
    random = [{**n, "velocity_deviation": 10.0} for n in flat]
    assert review.review_clip(clip(random), False, 4) == []
    grooved = clip(flat, settings={"groove": "MPC 16 Swing-57"})
    assert review.review_clip(grooved, False, 4) == []


def test_equal_bars_are_reported_with_their_place():
    notes = [note(60, 0), note(62, 1)]
    notes += [note(64, bar * 4) for bar in range(1, 6)]
    found = said(review.review_clip(clip(notes, 24.0), False, 4))
    assert "bars 2-6 have exactly the same notes" in found
    three = [note(64, bar * 4) for bar in range(3)]
    assert review.review_clip(clip(three, 12.0), False, 4) == []


def test_a_steady_kick_may_repeat():
    kick = [note(36, i) for i in range(32)]
    clap = [note(39, 1 + 2 * i) for i in range(16)]
    hat = [note(42, 0.5 + i) for i in range(32)]
    for part in (kick, clap, hat):
        assert review.review_clip(clip(part, 32.0), False, 4) == []
        assert review.review_clip(clip(part, 32.0), True, 4) == []
    busy = [note(42, i / 4) for i in range(128)]
    assert len(review.review_clip(clip(busy, 32.0), True, 4)) == 2


def test_equal_drum_bars_are_judged_by_the_genre():
    def beat(bars):
        hits = [note(36, i, velocity=110) for i in range(bars * 4)]
        hits += [note(42, 0.5 + i, velocity=70) for i in range(bars * 4)]
        return clip(hits, bars * 4.0)

    usual = songs.usual_run("electronic")
    assert "bars 1-8" in said(review.review_clip(beat(8), True, 4))
    assert review.review_clip(beat(8), True, 4, None, usual) == []
    found = said(review.review_clip(beat(16), True, 4, None, usual))
    assert "half of the electronic songs" in found
    # Only drums: a chord or bass part keeps the general rule.
    assert "bars 1-8" in said(review.review_clip(beat(8), False, 4, None, usual))


def test_a_kick_that_holds_the_beat_is_found():
    kick = [note(36, i) for i in range(16) if i != 15]
    assert review.holds_the_beat(clip(kick), True)
    assert review.holds_the_beat(clip(kick), False)
    hats = [note(42, i / 4) for i in range(64)]
    assert not review.holds_the_beat(clip(hats), True)
    assert not review.holds_the_beat(clip(hats), False)
    assert not review.holds_the_beat(clip([note(36, 4 * i) for i in range(4)]), True)
    assert not review.holds_the_beat(clip([]), False)


def test_low_thirds_are_reported_and_low_fifths_are_not():
    assert "below C2" in said(
        review.review_clip(clip([note(40, 0), note(43, 0)]), 0, 4)
    )
    assert review.review_clip(clip([note(40, 0), note(47, 0)]), False, 4) == []


def test_jumping_chords_are_reported_and_close_voicings_are_not():
    def chords(*groups):
        return clip([note(p, i * 4, 4) for i, g in enumerate(groups) for p in g])

    blocks = chords((60, 64, 67), (67, 71, 74), (69, 72, 76), (65, 69, 72))
    assert "semitones on average" in said(review.review_clip(blocks, False, 4))
    smooth = chords((60, 64, 67), (59, 62, 67), (60, 64, 69), (60, 65, 69))
    assert review.review_clip(smooth, False, 4) == []


def test_key_check_names_outside_notes_and_skips_drums():
    notes = clip([note(57, 0), note(61, 1)])
    a_minor = review.parse_key("a  Minor")
    found = said(review.review_clip(notes, False, 4, a_minor))
    assert "1 of 2 notes are outside the key: C#" in found
    assert review.review_clip(notes, True, 4, a_minor) == []
    # G Ab B C D Eb F, the scale of the techno example in the guides.
    assert review.parse_key("G phrygian dominant") == {7, 8, 11, 0, 2, 3, 5}
    assert review.parse_key("Cb major") == review.parse_key("B major")
    for bad in ("A", "H minor", "A blues-ish"):
        with pytest.raises(ValueError, match="not understood"):
            review.parse_key(bad)


def test_only_notes_inside_the_loop_count():
    looped = clip([note(60, 0), note(62, 5), note(64, 6, mute=True)])
    looped["loop"] = {"start_beats": 4.0, "end_beats": 8.0}
    assert [(n["midi"], n["start"]) for n in review.heard_notes(looped)] == [(62, 1.0)]
    plain = {
        "length_beats": 4.0,
        "settings": {"start_marker": 4.0},
        "notes": [note(60, 0), note(62, 5)],
    }
    assert [n["midi"] for n in review.heard_notes(plain)] == [62]


def test_two_low_parts_together_are_reported():
    bass, pad = clip([note(36, 0, 2)]), clip([note(40, 1, 4)])
    found = review.low_overlap([("Bass", bass), ("Pad", pad)])
    assert "Bass and Pad play below C2" in said(found)
    late = clip([note(40, 2, 4)])
    assert review.low_overlap([("Bass", bass), ("Pad", late)]) == []


def timeline(**spans):
    return [
        {
            "name": name,
            "clips": [{"start_beats": s * 4.0, "end_beats": e * 4.0} for s, e in pairs],
        }
        for name, pairs in spans.items()
    ]


def test_timeline_sections_and_findings():
    sections, found = review.review_timeline(
        timeline(Kick=[(0, 8), (12, 40)], Bass=[(4, 8), (12, 40)]), 4
    )
    assert [(s["from_bar"], s["bars"], s["playing"]) for s in sections] == [
        (1, 4, ["Kick"]),
        (5, 4, ["Bass", "Kick"]),
        (9, 4, []),
        (13, 28, ["Bass", "Kick"]),
    ]
    assert "nothing plays for 4 bars from bar 9" in said(found)
    assert "no clip starts or ends for 28 bars from bar 13" in said(found)
    _, found = review.review_timeline(timeline(A=[(0, 8)], B=[(0, 8)], C=[(0, 8)]), 4)
    assert "every track plays from start to end" in said(found)
    assert review.review_timeline([], 4) == ([], [])


# --- the tool ----------------------------------------------------------------


def write(track, slot, notes, **extra):
    run_tool("write_clip", track=track, slot=str(slot), notes=notes, **extra)


def test_review_reads_a_session(live):  # noqa: F811
    kit = fake_live.DrumRack("Kit", {36: fake_live.pad(36, "Kick")})
    live.tracks[0].devices = [kit]
    beat = [
        {"pitch": "C1", "start": i / 2, "length": 0.25, "velocity": 100}
        for i in range(32)
    ]
    write("t0", 0, beat, name="Beat")
    write("t0", 1, beat, name="Beat")
    bass = [{"pitch": "C#1", "start": 0, "length": 4, "velocity": 90}]
    write("t1", 0, bass, name="Bass")
    out = run_tool("review_music", key="A minor")
    assert out["clips_checked"] == 3
    where = [f["where"] for f in out["findings"]]
    # Drums get no key check, and the copied beat is reported once.
    assert where == ["t0/s0 Beat", "t0/s0 Beat", "t1/s0 Bass"]
    assert "outside the key: C#" in out["findings"][2]["what"]
    assert run_tool("review_music", scene="1")["clips_checked"] == 1


def test_review_reads_the_timeline(live):  # noqa: F811
    part = fake_live.MidiClip(80.0)
    part.name, part.start_time, part.end_time = "Pad", 0.0, 80.0
    part.add_new_notes(
        [SimpleNamespace(pitch=60, start_time=0, duration=4, velocity=90, mute=False)]
    )
    live.tracks[1].arrangement_clips = [part]
    out = run_tool("review_music", where="arrangement")
    assert out["sections"] == [{"from_bar": 1.0, "bars": 20.0, "playing": ["2-MIDI"]}]
    assert out["clips_checked"] == 1
    assert "20 bars" in out["findings"][0]["what"]


def test_review_changes_nothing_and_refuses_bad_arguments(live):  # noqa: F811
    write("t0", 0, [{"pitch": "C3", "start": 0, "length": 1, "velocity": 90}])
    steps = live.undo_steps
    run_tool("review_music")
    assert live.undo_steps == steps
    for arguments in (
        {"key": "nonsense"},
        {"scene": "99"},
        {"scene": "Verse"},
        {"where": "arrangement", "scene": "0"},
    ):
        with pytest.raises(ToolError):
            run_tool("review_music", **arguments)


def test_review_says_when_it_skips_clips(live, monkeypatch):  # noqa: F811
    monkeypatch.setattr(knowledge, "MAX_CLIPS", 1)
    for slot in (0, 1):
        write("t0", slot, [{"pitch": "C3", "start": 0, "length": 1, "velocity": 90}])
    out = run_tool("review_music")
    assert out["clips_checked"] == 1 and out["clips_skipped"] == 1


# --- numbers from songs ------------------------------------------------------


@pytest.mark.parametrize("genre", songs.GENRES)
def test_song_numbers_are_complete_and_name_their_sources(genre):
    body = songs.guide(genre)
    assert len(body.split()) < 650 and "nan" not in body.lower()
    for part in ("Form", "Drums", "Bass", "Melody", "Voicing", "Chord progressions"):
        assert f"## {part}" in body
    assert "CC BY 4.0" in body and "CC BY-NC 4.0" in body


def test_song_guide_works_without_the_noncommercial_file(monkeypatch):
    monkeypatch.setattr(songs, "_chords", dict)
    body = songs.guide("pop")
    assert "## Bass" in body
    assert "progressions" not in body and "Chordonomicon" not in body


def test_genre_belongs_to_the_songs_topic():
    def read(**arguments):
        return run_tool("music_guide", **arguments)["result"]

    assert read(topic="songs", genre="rock") == songs.guide("rock")
    assert read(topic="songs") == songs.guide("any")
    assert read(topic="mix", genre="rock") == guides.read("mix")


def test_parts_are_found_by_name():
    names = ("Sub Bass", "808", "Bass_1", "Lead Synth", "Vocals", "Bass Drum", "Pad")
    found = [songs.role(name) for name in names]
    assert found == ["bass", "bass", "bass", "melody", "melody", None, None]


def test_unusual_parts_are_compared_with_songs():
    busy = [note(60 + 12 * (i % 2), i / 4) for i in range(64)]
    found = said(songs.compare(busy, "melody", "any"))
    assert "16.0 notes per bar" in found and "larger than a fourth" in found
    # Eight notes in two bars: two repeats, steps, one leap back, half off the beat.
    line = [(0, 64), (1, 64), (1.5, 62), (2.5, 60), (4, 62), (5, 64), (5.5, 67)]
    line += [(6.5, 65)]
    usual = [note(p, s + 8 * n) for n in range(4) for s, p in line]
    assert songs.compare(usual, "melody", "any") == []
    assert songs.compare(busy[:8], "melody", "any") == []


def test_review_compares_named_parts_only_with_a_genre(live):  # noqa: F811
    notes = [
        {"pitch": "C1", "start": i / 4, "length": 0.2, "velocity": 60 + i % 40}
        for i in range(64)
    ]
    write("t1", 0, notes, name="Bass")

    def compared(**extra):
        return "most rock songs have" in said(
            run_tool("review_music", **extra)["findings"]
        )

    assert compared(genre="rock") and not compared()


def test_off_beat_bass_is_fine_over_a_steady_kick(live):  # noqa: F811
    bass = [
        {"pitch": "C1", "start": i + 0.5, "length": 0.4, "velocity": 80 + i % 9}
        for i in range(32)
    ]
    write("t1", 0, bass, name="Bass")

    def off_beat():
        found = run_tool("review_music", genre="electronic")["findings"]
        return "off the beat" in said(found)

    assert off_beat()
    kick = [
        {"pitch": "C3", "start": i, "length": 0.2, "velocity": 110} for i in range(32)
    ]
    write("t0", 0, kick, name="Kick")
    assert not off_beat()


def test_a_groove_counts_only_when_the_set_uses_it(live):  # noqa: F811
    notes = [
        {"pitch": f"{p}3", "start": i, "length": 1, "velocity": 90}
        for i, p in enumerate("CDEFGABC")
    ]
    write("t0", 0, notes)
    live.tracks[0].clip_slots[0].clip.groove = SimpleNamespace(name="Swing 16ths 66")

    def flat():
        return "same velocity" in said(run_tool("review_music")["findings"])

    live.groove_amount = 0.0
    assert flat()
    live.groove_amount = 1.0
    assert not flat()


def test_chord_names_of_the_dataset():
    path = Path(__file__).parents[1] / "scripts/chord_stats.py"
    chord_stats = SimpleNamespace(**runpy.run_path(str(path)))
    parse = chord_stats.parse
    assert parse("Csus4") == (0, "maj", "sus4", False)
    assert parse("Csmin7/B") == (1, "min", "min7", True)
    assert parse("Bbdim")[:2] == (10, "dim") and parse("sC") is None
    chords = [parse(c) for c in "Amin F C G Amin F C G".split()]
    key = chord_stats.find_key(chords)
    assert key == (9, "minor")
    names = [chord_stats.degree(c, *key) for c in chords]
    assert chord_stats.find_loop(names) == ("i", "VI", "III", "VII")
    assert chord_stats.find_loop(names[:6]) is None
