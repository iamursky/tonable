"""Audio measuring on made signals, and listen through the real command table."""

import asyncio
import struct
from types import SimpleNamespace

import numpy as np
import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_integration import DirectBridge, run_tool

import fake_live
from tonable import audio, server
from tonable.tools import listen

RATE = 48000


def sine(freq, seconds, level_db=0.0, rate=RATE):
    return 10 ** (level_db / 20) * np.sin(
        2 * np.pi * freq * np.arange(round(seconds * rate)) / rate
    )


def encode(samples, bits, order="<"):
    if bits == "f":
        return samples.astype(order + "f4").tobytes()
    whole = np.round(samples * (2 ** (bits - 1) - 1)).astype(order + "i4")
    if bits == 32:
        return whole.tobytes()
    raw = whole.view(np.uint8).reshape(-1, 4)
    size = bits // 8
    return (raw[:, :size] if order == "<" else raw[:, 4 - size :]).tobytes()


def write_wav(path, *channels, bits=24, rate=RATE):
    data = encode(np.stack(channels).T.ravel(), bits)
    code, width = (3, 32) if bits == "f" else (1, bits)
    frame = len(channels) * width // 8
    fmt = struct.pack("<HHIIHH", code, len(channels), rate, rate * frame, frame, width)
    # An odd chunk before the data, as real files have.
    body = b"WAVE" + b"junk" + struct.pack("<I", 3) + b"abc\0"
    body += b"fmt " + struct.pack("<I", 16) + fmt
    body += b"data" + struct.pack("<I", len(data)) + data
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    return path


def write_aiff(path, *channels, bits=24, rate=RATE):
    data = encode(np.stack(channels).T.ravel(), bits, ">")
    exponent = rate.bit_length() - 1
    ten = struct.pack(">HQ", 16383 + exponent, rate << (63 - exponent))
    comm = struct.pack(">hIh", len(channels), len(channels[0]), bits) + ten
    body = b"AIFF" + b"COMM" + struct.pack(">I", 18) + comm
    body += b"SSND" + struct.pack(">I", len(data) + 8) + bytes(8) + data
    path.write_bytes(b"FORM" + struct.pack(">I", len(body)) + body)
    return path


# --- measuring ---------------------------------------------------------------


@pytest.mark.parametrize("rate", [44100, 48000, 96000])
def test_loudness_matches_the_standard(tmp_path, rate):
    # EBU Tech 3341, case 1: a stereo 1 kHz sine at -23 dBFS is -23 LUFS.
    tone = sine(1000, 20, -23, rate)
    out = audio.measure(write_wav(tmp_path / "a.wav", tone, tone, rate=rate))
    assert out["loudness_lufs"] == pytest.approx(-23, abs=0.1)
    assert out["true_peak_dbtp"] == pytest.approx(-23, abs=0.1)
    assert out["seconds"] == 20


def test_quiet_parts_are_gated(tmp_path):
    # EBU Tech 3341, case 3: -36, -23 and -36 dBFS give -23 LUFS.
    tone = np.concatenate(
        [sine(1000, 10, -36), sine(1000, 60, -23), sine(1000, 10, -36)]
    )
    out = audio.measure(write_wav(tmp_path / "a.wav", tone, tone), section=10)
    assert out["loudness_lufs"] == pytest.approx(-23, abs=0.1)
    assert out["sections_lufs"] == pytest.approx([-36] + [-23] * 6 + [-36], abs=0.2)


def test_true_peak_sees_between_the_samples(tmp_path):
    # At a quarter of the rate and 45 degrees, samples show 3 dB less than the wave.
    wave = 0.5 * np.sin(np.pi / 2 * np.arange(RATE * 2) + np.pi / 4)
    out = audio.measure(write_wav(tmp_path / "a.wav", wave))
    assert np.abs(wave).max() == pytest.approx(0.3536, abs=1e-3)
    assert out["true_peak_dbtp"] == pytest.approx(-6, abs=0.3)


@pytest.mark.parametrize("bits", [16, 24, 32, "f"])
def test_every_wav_depth_reads_the_same(tmp_path, bits):
    left, right = sine(100, 1, -6), sine(3000, 1, -20)
    path = write_wav(tmp_path / "a.wav", left, right, bits=bits)
    with open(path, "rb") as file:
        samples = audio.Source(file).read(-10, RATE + 10)
    assert np.allclose(samples[:, 10:-10], [left, right], atol=1e-4)
    assert not samples[:, :10].any() and not samples[:, -10:].any()


@pytest.mark.parametrize("bits", [16, 24, 32])
def test_aiff_reads_like_wav(tmp_path, bits):
    left, right = sine(100, 2, -6), sine(3000, 2, -20)
    aiff = write_aiff(tmp_path / "a.aif", left, right, bits=bits, rate=44100)
    wav = write_wav(tmp_path / "a.wav", left, right, bits=bits, rate=44100)
    assert audio.measure(aiff) == audio.measure(wav)


def test_bands_and_stereo(tmp_path):
    low, high = sine(80, 12), sine(1000, 12)
    path = write_wav(tmp_path / "a.wav", 0.3 * (low + high), 0.3 * (high - low))
    out = audio.measure(path)
    assert out["bands_db"]["bass 60-160 Hz"] == pytest.approx(-3, abs=0.2)
    assert out["bands_db"]["mid 500-2000 Hz"] == pytest.approx(-3, abs=0.2)
    assert out["bands_db"]["high 6-20 kHz"] < -30
    assert out["stereo"]["correlation"] == pytest.approx(0, abs=0.05)
    assert out["stereo"]["correlation_below_120_hz"] < -0.9
    assert "low end differs" in audio.findings(out)[0]["what"]


def test_only_the_asked_seconds_count(tmp_path):
    tone = np.concatenate([sine(1000, 12, -30), sine(1000, 3, 0)])
    out = audio.measure(write_wav(tmp_path / "a.wav", tone, tone), seconds=12)
    assert out["loudness_lufs"] == pytest.approx(-30, abs=0.1)
    assert out["true_peak_dbtp"] == pytest.approx(-30, abs=0.3)


def test_silence_and_bad_files(tmp_path):
    out = audio.measure(write_wav(tmp_path / "a.wav", np.zeros(RATE)), section=1)
    assert out["loudness_lufs"] is None and out["true_peak_dbtp"] is None
    assert "silent" in audio.findings(out)[0]["what"]
    (tmp_path / "b.wav").write_bytes(b"ID3 not audio at all")
    for path in (tmp_path / "b.wav", tmp_path / "missing.wav"):
        with pytest.raises(audio.AudioError):
            audio.measure(path)


# --- the tool ----------------------------------------------------------------


class Recorder:
    """A song that records a file when the slot of a new audio track is fired."""

    def __init__(self, song, file):
        self.song, self.file, self.log, self.alone = song, file, [], []
        song.tempo, song.is_playing, song.loop = 240.0, False, True
        song.loop_start, song.loop_length, song.cue_points = 0.0, 4.0, []
        song.scenes = [SimpleNamespace(name="A", fire=lambda: self.play("scene"))]
        song.current_song_time, song.back_to_arranger = 0.0, True
        song.create_audio_track = self.create
        song.delete_track = lambda i: song.tracks.pop(i)
        song.clip_trigger_quantization, song.lost = 1, False
        song.start_playing = lambda: self.play("play")
        song.continue_playing = self.go_on
        song.stop_playing = self.stop
        song.stop_all_clips = lambda: self.log.append("stop_all_clips")

    def play(self, what):
        self.log.append((what, self.song.current_song_time, self.song.loop))
        self.song.is_playing = True

    def go_on(self):
        # As in Live: from where it stopped last, not from a jump made since.
        self.song.current_song_time = 0.0
        self.play("continue")

    def stop(self):
        self.song.is_playing = False

    def create(self, index):
        track = fake_live.Track("Audio", kind="audio")
        slot = fake_live.ClipSlot()
        slot.fire = lambda: self.record(track, slot)
        track.clip_slots = [slot]
        names = ("Ext. In", "Resampling")
        track.available_input_routing_types = [
            SimpleNamespace(display_name=n) for n in names
        ]
        track.current_monitoring_state = 1
        track.available_input_routing_types += [
            SimpleNamespace(display_name=f"{i + 1}-Live's own name", attached_object=t)
            for i, t in enumerate(self.song.tracks)
        ]
        track.available_input_routing_channels = [
            SimpleNamespace(display_name=n) for n in ("Pre FX", "Post Mixer")
        ]
        self.song.tracks.insert(index, track)
        self.track = track

    def record(self, track, slot):
        assert track.arm and track.current_monitoring_state == 2
        source = getattr(track.input_routing_type, "attached_object", None)
        if source is None:
            assert track.input_routing_type.display_name == "Resampling"
        else:
            assert track.input_routing_channel.display_name == "Post Mixer"
            self.alone.append(source)
        # As seen in Live: from stop, a launched clip starts the song from the start;
        # while it plays, the clip waits for the next bar.
        if not self.song.is_playing or self.song.lost:
            self.song.current_song_time = 0.0
        elif self.song.clip_trigger_quantization == 4 and source is None:
            self.song.current_song_time += 4.0
        self.play("record")
        slot.clip = fake_live.clip("rec", midi=False)
        slot.clip.is_audio_clip = True
        slot.clip.loop_start, slot.clip.loop_end = 0.0, 16.0
        slot.clip.file_path = str(self.file)


@pytest.fixture
def studio(monkeypatch, tmp_path):
    tone = sine(1000, 4, -20)
    song = fake_live.writable_song()
    recorder = Recorder(song, write_wav(tmp_path / "rec.wav", tone, tone))
    monkeypatch.setattr(server, "bridge", DirectBridge(song))
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(listen.time, "monotonic", lambda: clock.now)

    async def sleep(seconds):
        clock.now += seconds

    monkeypatch.setattr(listen.anyio, "sleep", sleep)
    listen._job.clear()
    recorder.clock = clock
    yield recorder
    listen._job.clear()


def test_listen_records_measures_and_cleans_up(studio):
    begun = run_tool("listen", action="start", from_bar="3", bars="4")
    assert begun["recording"] and begun["seconds"] == 4
    assert studio.log == [("continue", 0.0, False), ("record", 8.0, False)]
    assert studio.song.clip_trigger_quantization == 4
    out = run_tool("listen", action="finish")
    assert out["loudness_lufs"] == pytest.approx(-20, abs=0.2)
    assert out["sections_lufs"][0]["from_bar"] == 3
    assert "warning" not in out
    song = studio.song
    assert len(song.tracks) == 3 and song.loop is True and not song.is_playing
    assert song.clip_trigger_quantization == 1


def test_listen_from_the_first_bar_needs_no_bar_before(studio):
    run_tool("listen", action="start", bars="4")
    assert studio.log == [("record", 0.0, False)]


def test_listen_records_tracks_one_by_one(studio):
    before = list(studio.song.tracks)
    begun = run_tool("listen", action="start", bars="4", tracks="t0, t2")
    # Bar 1 cannot be started together, so bars 2 to 4 are left.
    assert (begun["from_bar"], begun["bars"]) == (2, 3)
    assert studio.alone == [before[0], before[2]]
    assert studio.log[0] == ("continue", 0.0, False)
    out = run_tool("listen", action="finish")
    rows = out["tracks"]
    assert [row["track"] for row in rows] == ["t0", "t2"]
    assert rows[0]["name"] == before[0].name
    assert rows[0]["loudness_lufs"] == pytest.approx(-20, abs=0.2)
    assert rows[0]["bands_db"] and rows[0]["buzz_db"] < -30
    assert studio.song.tracks == before and listen._job == {}


def test_listen_checks_the_tracks_it_is_given(studio):
    for tracks, scene, error in (
        ("t9", "", "no track t9"),
        ("t0", "0", "Arrangement"),
        (" ".join(f"t{i}" for i in range(9)), "", "at most 8"),
    ):
        with pytest.raises(ToolError, match=error):
            run_tool("listen", action="start", bars="4", tracks=tracks, scene=scene)
    assert len(studio.song.tracks) == 3 and studio.log == []


def test_listen_stops_when_live_plays_from_another_place(studio):
    studio.song.lost = True
    with pytest.raises(ToolError, match="wrong_place"):
        run_tool("listen", action="start", from_bar="9", bars="4")
    song = studio.song
    assert len(song.tracks) == 3 and not song.is_playing and listen._job == {}
    assert song.loop is True and song.clip_trigger_quantization == 1


def test_listen_stops_when_live_answers_too_late(studio):
    create = studio.song.create_audio_track

    def slow_to_fire(index):
        create(index)
        slot = studio.track.clip_slots[0]
        fire = slot.fire

        def slow():
            studio.clock.now += 2
            fire()

        slot.fire = slow

    studio.song.create_audio_track = slow_to_fire
    with pytest.raises(ToolError, match="too_slow"):
        run_tool("listen", action="start", from_bar="9", bars="4")
    assert len(studio.song.tracks) == 3 and listen._job == {}


def test_listen_takes_the_length_from_the_arrangement(studio):
    part = SimpleNamespace(name="x", start_time=0.0, end_time=30.0)
    studio.song.tracks[0].arrangement_clips = [part]
    assert run_tool("listen", action="start")["bars"] == 8


def test_listen_plays_a_scene(studio):
    run_tool("listen", action="start", scene="0", bars="4")
    assert [entry[0] for entry in studio.log] == ["scene", "record"]
    run_tool("listen", action="finish")
    assert studio.log[-1] == "stop_all_clips"


def test_long_recording_answers_before_the_client_gives_up(studio):
    run_tool("listen", action="start", bars="100")
    out = run_tool("listen", action="finish")
    assert out == {"recording": True, "seconds_left": 60}
    assert studio.song.is_playing and len(studio.song.tracks) == 4


def test_recording_stopped_by_the_user_is_reported(studio):
    run_tool("listen", action="start", bars="100")
    studio.clock.now += 5
    studio.stop()
    out = run_tool("listen", action="finish")
    assert "only 4 of 100.0 seconds" in out["warning"]


def test_failed_start_leaves_nothing_behind(studio, monkeypatch):
    create = studio.song.create_audio_track

    def without_resampling(index):
        create(index)
        studio.track.available_input_routing_types.clear()

    studio.song.create_audio_track = without_resampling
    with pytest.raises(ToolError, match="Resampling"):
        run_tool("listen", action="start", bars="4")
    assert len(studio.song.tracks) == 3 and studio.song.loop is True
    assert listen._job == {}


def test_listen_refuses_what_it_cannot_do(studio):
    for arguments, reason in (
        ({"action": "finish"}, "not_started"),
        ({"action": "start"}, "empty"),
        ({"action": "start", "bars": "9999"}, "too_long"),
        ({"action": "start", "bars": "x"}, "whole number"),
        ({"action": "measure"}, "needs clip"),
    ):
        with pytest.raises(ToolError, match=reason):
            run_tool("listen", **arguments)
    studio.song.is_playing = True
    with pytest.raises(ToolError, match="playing"):
        run_tool("listen", action="start", bars="4")


def test_measure_reads_an_audio_clip(studio):
    studio.create(3)
    studio.track.arm, studio.track.current_monitoring_state = True, 2
    studio.track.input_routing_type = SimpleNamespace(display_name="Resampling")
    studio.track.clip_slots[0].fire()
    out = run_tool("listen", action="measure", clip="t3/s0")
    assert out["seconds"] == 4 and len(studio.song.tracks) == 4


def test_server_starts_without_numpy():
    import subprocess
    import sys

    code = "import sys, tonable.server; assert 'numpy' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)
    assert asyncio.run(server.mcp.list_tools())
