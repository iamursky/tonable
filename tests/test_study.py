"""listen action=study on made-up tracks, where every answer is known."""

import copy
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import sounds
from mcp.server.fastmcp.exceptions import ToolError
from test_audio import studio, write_wav  # noqa: F401 - studio is a fixture
from test_integration import run_tool

from tonable import audio, study

FORM = [(4, "kh"), (8, "kchsbm"), (4, "m"), (8, "kchsbm")]
EVERY = tuple(range(16))


def saved(path, **settings):
    left, right = sounds.track(**settings)
    return str(write_wav(path, left, right, rate=sounds.RATE))


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return tmp_path_factory.mktemp("study")


@pytest.fixture(scope="module")
def house(folder):
    return saved(
        folder / "house.wav", form=FORM, bpm=124, swing=57, shaker=EVERY, start=0.7
    )


@pytest.fixture(scope="module")
def profile(house):
    return study.study(house)


def slots(row):
    """The places of X in a one-bar pattern."""
    return [i for i, mark in enumerate(row.replace(" ", "")) if mark == "X"]


def test_tempo_key_and_form(profile):
    assert profile["tempo"] == {"bpm": 124.0, "sure": "high"}
    assert profile["key"]["best"] == "A minor"
    starts = [(s["from_bar"], s["bars"]) for s in profile["sections"]]
    assert starts == [(1, 4), (5, 8), (13, 4), (17, 8)]
    assert profile["sections"][2]["layers_db"]["low"] < -20
    assert profile["studied"]["from_bar"] in (5, 17)
    assert profile["form"]["seconds_to_first_full_section"] == round(4 * 240 / 124)
    assert profile["form"]["break_drop_db"] > 5


def test_groove_and_low_end(profile):
    assert slots(profile["groove"][study.LOW]) == [0, 2, 4, 6, 8, 10, 12, 14]
    assert slots(profile["groove"][study.HIGH]) == list(EVERY)
    assert profile["swing_percent"] == pytest.approx(57, abs=1)
    gaps = profile["low_end_16ths_db"]
    assert gaps[2] > gaps[1] + 5
    assert profile["low_notes"][0]["note"] == "A0"
    # The kick falls to 50 Hz, the bass plays A between the beats.
    by_beat = profile["low_notes_by_beat"]
    assert by_beat["on_beat"][0]["note"] in ("G0", "G#0")
    assert by_beat["between"][0]["note"] == "A0"


def test_what_is_not_a_whole_tempo_is_kept(folder):
    path = saved(folder / "a.wav", form=FORM, bpm=127.35, shaker=EVERY)
    out = study.study(path)
    assert out["tempo"]["bpm"] == pytest.approx(127.35, abs=0.02)
    assert out["swing_percent"] == pytest.approx(50, abs=1)


def test_broken_beat(folder):
    path = saved(
        folder / "dnb.wav",
        form=[(4, "kh"), (16, "kchb"), (4, "h"), (16, "kchb")],
        bpm=174,
        kicks=(0, 10),
        hats=(0, 2, 4, 6, 8, 10, 12, 14),
        bass=((0, 29), (6, 29)),
    )
    out = study.study(path)
    # The same music can be counted at half tempo, and the result says so.
    assert {out["tempo"]["bpm"], out["tempo"].get("or")} == {174, 87}
    out = study.study(path, tempo=174)
    assert slots(out["groove"][study.LOW]) == [0, 6, 10]
    assert slots(out["groove"][study.HIGH_MID]) == [0, 4, 10, 12]


def test_parts_with_only_the_offbeat_do_not_hide_the_beat(folder):
    # Long parts without a kick, where only the offbeat plays.
    form = [(12, "hb"), (8, "kchsb"), (12, "hb"), (4, "kchsb")]
    out = study.study(saved(folder / "off.wav", form=form, bpm=123))
    assert out["tempo"] == {"bpm": 123.0, "sure": "high"}


def test_a_track_at_half_tempo_is_not_called_denser(profile):
    slow = copy.deepcopy(profile)
    slow["tempo"]["bpm"] /= 2
    for row in slow["density"].values():
        row["hits_per_bar"] *= 2
    slow["low_end_16ths_db"] = [0] * 16
    assert [d["what"] for d in study.compare(profile, slow)] == ["tempo, BPM"]


def test_a_sound_without_a_beat_is_said_so(folder):
    drone = np.random.default_rng(3).normal(size=20 * sounds.RATE) * 0.1
    path = write_wav(folder / "noise.wav", drone, drone, rate=sounds.RATE)
    out = study.study(str(path))
    assert out["tempo"]["sure"] == "low" and "groove" not in out
    assert any("tempo" in line for line in out["unsure"])
    assert out["bands_db"]
    # A comparison still works, with what both have.
    assert all("hits" not in d["what"] for d in study.compare(out, out | {"key": None}))


def test_loudness_agrees_with_measure(folder):
    tone = np.sin(2 * np.pi * 1000 * np.arange(20 * 48000) / 48000) * 10 ** (-23 / 20)
    for channels in ((tone,), (tone, tone)):
        path = write_wav(folder / "tone.wav", *channels)
        with open(path, "rb") as file:
            slow = study._slow(audio.Source(file))
        inside = slow["energy"][5:-5].mean()
        expected = audio.measure(path)["loudness_lufs"]
        assert audio._lufs(inside) == pytest.approx(expected, abs=0.1)


def test_compare_finds_what_was_changed(profile, folder):
    assert study.compare(profile, profile) == []
    path = saved(
        folder / "thin.wav",
        form=[(4, "kh"), (8, "kchb"), (4, "m"), (8, "kchb")],
        bpm=130,
        bass=((2, 33), (6, 33)),
    )
    thin = study.study(path)
    found = {d["what"]: d for d in study.compare(thin, profile)}
    assert found["tempo, BPM"]["reference"] == 124
    assert list(found)[-1] == "tempo, BPM"
    assert found["hits per second, high 6-20 kHz"]["yours"] < 5
    assert "raise" in found["share of mid 500-2000 Hz, dB"]["try"] or (
        "must play" in found["share of mid 500-2000 Hz, dB"]["try"]
    )


def test_bad_files(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"not music")
    short = write_wav(tmp_path / "b.wav", np.ones(48000) * 0.1)
    silent = write_wav(tmp_path / "c.wav", np.zeros(48000 * 10))
    for path in (tmp_path / "a.mp3", tmp_path / "none.wav", tmp_path, short, silent):
        with pytest.raises(audio.AudioError):
            study.study(str(path))


@pytest.mark.skipif(not shutil.which("afconvert"), reason="only on macOS")
def test_compressed_files_are_decoded(house, profile, tmp_path):
    packed = tmp_path / "house.m4a"
    subprocess.run(
        ["afconvert", "-f", "m4af", "-d", "aac", house, str(packed)], check=True
    )
    out = study.study(str(packed))
    assert out["tempo"] == profile["tempo"] and out["groove"] == profile["groove"]


# --- the tool ----------------------------------------------------------------


def test_study_through_the_tool(house, monkeypatch, tmp_path):
    from tonable import bridge, server

    # File paths need no Live.
    monkeypatch.setattr(server, "bridge", bridge.Bridge(tmp_path / "none.json"))
    out = run_tool("listen", action="study", file=house, reference=house)
    assert out["file"]["tempo"]["bpm"] == 124
    assert out["differences"] == [] and "unsure" in out["note"]
    assert "reference" not in run_tool("listen", action="study", file=house)


def test_a_slow_study_answers_before_the_client_gives_up(house, monkeypatch):
    from concurrent.futures import Future

    from tonable.tools import listen

    slow = Future()
    monkeypatch.setattr(study, "begin", lambda path, tempo: slow)
    monkeypatch.setattr(listen, "WAIT", 0.01)
    assert run_tool("listen", action="study", file=house)["studying"]
    slow.set_result({"key": None})
    assert run_tool("listen", action="study", file=house)["file"] == {"key": None}


def test_study_works_anywhere_in_a_batch(house):
    actions = [
        {"command": "listen", "params": {"action": "study", "file": house}},
        {"command": "music_guide", "params": {"topic": "mix"}},
    ]
    out = run_tool("batch", actions=actions)
    assert out["failed"] == 0 and "note" not in out


def test_the_same_file_is_studied_once(house):
    assert study.begin(house) is study.begin(house)
    assert study.begin(house) is not study.begin(house, 124.0)


def test_a_low_end_that_never_stops_is_marked(folder):
    bass = tuple((i, 31) for i in range(16))
    out = study.study(saved(folder / "roll.wav", form=FORM, bpm=138, bass=bass))
    assert all(row["hits_per_bar"] <= 16 for row in out["density"].values())
    assert any(line.startswith("low hits") for line in out["unsure"])


def test_study_reads_an_audio_clip(studio):  # noqa: F811
    studio.create(3)
    studio.track.arm = True
    from types import SimpleNamespace

    studio.track.current_monitoring_state = 2
    studio.track.input_routing_type = SimpleNamespace(display_name="Resampling")
    studio.track.clip_slots[0].fire()
    # The clip's file is found; it is only too short to study.
    with pytest.raises(ToolError, match="t3/s0: less than 8 seconds"):
        run_tool("listen", action="study", file="t3/s0")


def test_study_refuses_bad_arguments(house):
    for arguments, reason in (
        ({}, "needs file"),
        ({"file": str(Path(house).parent / "no.wav")}, "cannot read"),
        ({"file": house, "tempo": "fast"}, "tempo must be"),
        ({"file": house, "tempo": "nan"}, "tempo must be"),
    ):
        with pytest.raises(ToolError, match=reason):
            run_tool("listen", action="study", **arguments)
