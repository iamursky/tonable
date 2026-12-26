"""Tools end to end: MCP arguments -> bridge request -> command table -> fake Live.

The bridge is replaced by a call into the real command table, so a parameter that a
tool sends under one name and a command reads under another fails here, not in Live.
"""

import asyncio
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "remote_script"))

import fake_live  # noqa: E402
from Tonable import clips, dispatch  # noqa: E402
from tonable import bridge, server  # noqa: E402
from Tonable.server import CommandError  # noqa: E402

TOOLS_DIR = Path(__file__).resolve().parents[1] / "src" / "tonable" / "tools"


class DirectBridge:
    """Stands in for the socket: runs the command table in-process."""

    def __init__(self, song):
        self.table = dispatch.commands(SimpleNamespace(song=song, live_version="x"))

    def request(self, command, params=None, long=False):
        handler = self.table.get(command)
        if handler is None:
            raise bridge.BridgeError("unknown_command", command)
        try:
            # a JSON round trip, as on the wire
            result = handler(json.loads(json.dumps(params or {})))
        except CommandError as err:
            raise bridge.BridgeError(err.code, str(err)) from None
        return json.loads(json.dumps(result))


def run_tool(_tool, **arguments):
    result = asyncio.run(server.mcp.call_tool(_tool, arguments))
    if isinstance(result, tuple):
        content, structured = result
        if structured is not None:
            return structured
    else:
        content = result
    return json.loads(content[0].text)


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(clips, "Live", fake_live.FAKE_LIVE_MODULE)
    s = fake_live.writable_song()
    s.tempo = 120.0
    s.is_playing = False
    s.loop = False
    s.loop_start, s.loop_length = 0.0, 16.0
    s.cue_points = []
    s.scenes = [SimpleNamespace(name="Verse", tempo=120.0, tempo_enabled=False)] * 4
    s.record_mode = False
    s.groove_amount = 0.0
    s.view = SimpleNamespace(selected_track=None, selected_scene=None)
    monkeypatch.setattr(server, "bridge", DirectBridge(s))
    return s


def test_every_tool_calls_a_command_that_exists():
    table = dispatch.commands(SimpleNamespace(song=fake_live.song(), live_version="x"))
    called = set()
    for path in TOOLS_DIR.glob("*.py"):
        called |= set(re.findall(r'call\(\s*"([a-z_]+)"', path.read_text()))
    assert called, "found no call(...) sites"
    assert called <= set(table), called - set(table)


def test_every_command_has_a_tool():
    table = dispatch.commands(SimpleNamespace(song=fake_live.song(), live_version="x"))
    tools = {t.name for t in asyncio.run(server.mcp.list_tools())}
    # status is live_status; batch calls the others by name.
    expected = set(table) - {"status", "reload"}
    assert expected <= tools, expected - tools


def test_update_set_arguments_reach_the_command(live):
    out = run_tool("update_set", record="true", punch_in="true", tempo="100")
    assert live.tempo == 100.0 and live.record_mode is True
    assert "tempo" in out["changed"] and "record" in out["changed"]


def test_scene_time_signature_reaches_the_command(live):
    live.scenes = [
        SimpleNamespace(
            name="A",
            tempo=120.0,
            tempo_enabled=False,
            time_signature_enabled=False,
            time_signature_numerator=4,
            time_signature_denominator=4,
        )
    ]
    out = run_tool("scene", action="update", scene="0", time_signature="6/8")
    assert out["time_signature"] == "6/8"


def test_clip_tools_agree_on_names(live):
    run_tool(
        "write_clip",
        track="t0",
        slot="0",
        notes=[
            {
                "pitch": "C3",
                "start": 0,
                "length": 1,
                "velocity": 90,
                "probability": 0.5,
            }
        ],
    )
    read = run_tool("read_clip", clip="t0/s0")
    assert read["notes"][0]["probability"] == 0.5
    run_tool("edit_notes", action="release_velocity", clip="t0/s0", value="20")
    assert (
        run_tool("read_clip", track="t0", slot="0")["notes"][0]["release_velocity"]
        == 20
    )
    live.tracks[0].clip_slots[0].clip.muted = False
    live.tracks[0].clip_slots[0].clip.launch_mode = 0
    out = run_tool("update_clip", clip="t0/s0", name="Riff", launch_mode="Toggle")
    assert out["name"] == "Riff" and out["settings"]["launch_mode"] == "Toggle"


def test_update_track_new_fields_reach_the_command(live):
    track = live.tracks[0]
    track.current_monitoring_state = 1
    track.mixer_device = SimpleNamespace(
        volume=fake_live.Param("V", 0.85, show="0 dB"),
        panning=fake_live.Param("P", 0.0, -1.0, 1.0, show="C"),
        sends=[],
    )
    out = run_tool("update_track", track="t0", monitoring="Off")
    assert out["results"] == [{"field": "monitoring", "now": "Off"}]


def test_arrangement_clip_param_reaches_the_command(live):
    track = live.tracks[0]
    clip = fake_live.MidiClip(4.0)
    clip.name, clip.start_time, clip.end_time = "Intro", 0.0, 4.0
    track.arrangement_clips = [clip]
    track.duplicate_clip_to_arrangement = lambda c, at: c
    out = run_tool("arrangement", action="copy_clip", clip="t0/a0", at_beats="16")
    assert out["copied"] == "t0/a0"


def test_live_api_refuses_objects_that_are_not_lives(live):
    with pytest.raises(Exception) as err:
        run_tool("live_api", path="song", operation="get", name="tempo")
    assert "not a Live object" in str(err.value)


def test_live_api_arguments_reach_the_command(live, monkeypatch):
    from Tonable import liveapi

    # The fakes are not Live classes; let this one test walk them.
    monkeypatch.setattr(
        liveapi, "is_live_object", lambda obj: type(obj).__name__ == "UndoSong"
    )
    out = run_tool("live_api", path="song", operation="get", name="tempo")
    assert out["value"] == 120.0
    with pytest.raises(Exception) as err:
        run_tool("live_api", path="song", operation="set", name="tempo", value="90")
    assert "needs_write" in str(err.value)
    out = run_tool(
        "live_api", path="song", operation="set", name="tempo", value="90", write=True
    )
    assert live.tempo == 90.0 and out["value"] == 90.0


def test_update_clip_on_an_empty_slot_is_a_readable_error(live):
    with pytest.raises(Exception) as err:
        run_tool("update_clip", clip="t0/s0", name="x")
    assert "empty" in str(err.value)


def test_batch_accepts_the_new_commands(live):
    out = run_tool(
        "batch",
        actions=[
            {"command": "update_set", "params": {"overdub": "true"}},
            {"command": "update_clip", "params": {"clip": "t0/s0", "name": "x"}},
        ],
    )
    assert out["ran"] == 2 and out["failed"] == 1
    assert out["results"][0]["ok"] is True


# --- batch with tools that run in the server -----------------------------------------

NOTES = [{"pitch": "C3", "start": i, "length": 1, "velocity": 90} for i in range(4)]
WRITE = {"command": "write_clip", "params": {"track": "t0", "slot": 0, "notes": NOTES}}


def test_every_tool_can_run_inside_batch(live):
    from tonable.tools import batch

    table = set(dispatch.commands(SimpleNamespace(song=live, live_version="x")))
    tools = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert tools - table == batch.OUTSIDE
    assert not batch.OUTSIDE & table


def test_batch_runs_server_tools_in_order_with_edits(live):
    review = {"command": "review_music", "params": {}}
    guide = {"command": "music_guide", "params": {"topic": "drums"}}
    out = run_tool("batch", actions=[review, WRITE, review, guide])
    assert out["failed"] == 0 and [r["index"] for r in out["results"]] == [0, 1, 2, 3]
    checked = [out["results"][i]["result"]["clips_checked"] for i in (0, 2)]
    assert checked == [0, 1]
    assert out["results"][3]["result"]["result"].startswith("# Drums")
    assert live.undo_steps == 1 and "note" not in out


def test_batch_says_when_it_is_more_than_one_undo_step(live):
    other = {"command": "write_clip", "params": {**WRITE["params"], "slot": 1}}
    out = run_tool(
        "batch", actions=[WRITE, {"command": "review_music", "params": {}}, other]
    )
    assert live.undo_steps == 2 and "2 undo steps" in out["note"]


def test_batch_humanizes(live):
    humanize = {
        "command": "edit_notes",
        "params": {"track": "t0", "slot": 0, "action": "humanize"},
    }
    out = run_tool("batch", actions=[WRITE, humanize])
    assert out["failed"] == 0
    assert out["results"][1]["result"]["notes_matched"] == 4


def test_batch_reports_and_stops_at_a_failed_server_tool(live):
    bad = {"command": "review_music", "params": {"key": "nonsense"}}
    out = run_tool("batch", actions=[bad, WRITE])
    assert (out["ran"], out["failed"]) == (2, 1)
    assert out["results"][0]["error"].startswith("bad_params")
    out = run_tool("batch", actions=[bad, bad, WRITE], stop_on_error=True)
    assert out["ran"] == 1


def test_batch_lets_listen_start_only_at_the_end(live):
    listen = {"command": "listen", "params": {"action": "start"}}
    out = run_tool("batch", actions=[listen, WRITE])
    assert "last action" in out["results"][0]["error"]
    assert out["results"][1]["ok"] and len(live.tracks) == 3
    # Nothing on the timeline: listen itself answers, so it did run.
    live.tracks[0].arrangement_clips = []
    out = run_tool("batch", actions=[WRITE, listen])
    assert out["results"][1]["error"].startswith("empty")


def test_batch_keeps_earlier_results_when_live_goes_away(live, monkeypatch):
    def gone(command, params=None, long=False):
        raise bridge.BridgeError("connection_lost", "gone")

    monkeypatch.setattr(server.bridge, "request", gone)
    guide = {"command": "music_guide", "params": {}}
    out = run_tool("batch", actions=[guide, WRITE])
    assert out["results"][0]["ok"] and "connection_lost" in out["results"][1]["error"]


def test_solo_follows_the_exclusive_solo_preference(live):
    def solo(track, value):
        line = run_tool("update_track", track=track, solo=value)["results"][0]
        return line, [t.solo for t in live.tracks]

    live.exclusive_solo = True
    solo("t0", "true")
    line, now = solo("t1", "true")
    assert now == [False, True, False] and line["unsoloed"] == ["t0"]
    line, now = solo("t0", "add")
    assert now == [True, True, False] and line == {"field": "solo", "now": True}
    assert solo("t0", "false")[1] == [False, True, False]
    live.exclusive_solo = False
    assert solo("t2", "true")[1] == [False, True, True]
