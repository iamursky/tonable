"""humanize: drummers' timing and velocity on written drum notes."""

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_integration import live, run_tool  # noqa: F401 - live is a fixture

from tonable import feel
from tonable.tools import clips


def bar(midi, step, velocity=100.0, bars=8):
    count = round(bars * 4 / step)
    return [
        {"pitch": "x", "midi": midi, "start": i * step, "length": 0.1}
        | {"velocity": velocity}
        for i in range(count)
    ]


def mean(values):
    values = list(values)
    return sum(values) / len(values)


@pytest.mark.parametrize("style", feel.STYLES)
def test_every_style_keeps_the_beat(style):
    notes = bar(36, 1.0) + bar(38, 0.25) + bar(42, 0.5) + bar(49, 4.0)
    out, changed = feel.humanize(notes, 120, style, 1.0)
    assert changed == len(out) == len(notes)
    for old, new in zip(notes, out, strict=True):
        assert new["start"] >= 0
        # Under 0.125 beats a hit still belongs to its own 16th... with room to spare
        # for the loosest style at full amount.
        assert abs(new["start"] - old["start"]) < 0.2
        assert 1 <= new["velocity"] <= 127


def test_flat_hats_get_an_accent_and_shaped_ones_keep_theirs():
    hats, _ = feel.humanize(bar(42, 0.25, bars=32), 120, "rock", 1.0)
    on = mean(n["velocity"] for n in hats[::4])
    between = mean(n["velocity"] for n in hats[1::2])
    assert between < 0.75 * on
    shaped = bar(42, 0.25, bars=32)
    for i, note in enumerate(shaped):
        note["velocity"] = 60.0 if i % 4 == 0 else 90.0
    out, _ = feel.humanize(shaped, 120, "rock", 1.0)
    assert mean(n["velocity"] for n in out[::4]) < mean(
        n["velocity"] for n in out[1::4]
    )


def test_notes_off_the_grid_and_amount_zero_change_nothing():
    swung = [{**n, "start": n["start"] + 0.05} for n in bar(42, 0.5)]
    assert feel.humanize(swung, 120) == (swung, 0)
    straight = bar(42, 0.5)
    out, _ = feel.humanize(straight, 120, "funk", 0.0)
    assert out == straight


def test_same_notes_give_the_same_result_and_slow_tempo_moves_less_beats():
    notes = bar(38, 0.5)
    slow, _ = feel.humanize(notes, 60)
    assert slow == feel.humanize(notes, 60)[0]
    fast, _ = feel.humanize(notes, 120)
    moved = [
        sum(abs(a["start"] - b["start"]) for a, b in zip(notes, out, strict=True))
        for out in (slow, fast)
    ]
    assert moved[1] == pytest.approx(2 * moved[0], rel=0.05)


def test_pad_names_win_over_note_numbers():
    assert feel.role(36, {}) == "kick"
    assert feel.role(36, {36: "Closed Hat"}) == "cymbal"
    assert feel.role(36, {36: "Conga"}) is None
    assert feel.role(60, {}) is None


def test_note_names_become_numbers():
    assert [clips._midi(n) for n in ("C3", "F#1", "C-2", "G8")] == [60, 42, 0, 127]


def test_humanize_writes_the_clip_and_leaves_other_notes(live):  # noqa: F811
    notes = [
        {"pitch": "C1", "start": i, "length": 0.25, "velocity": 100} for i in range(4)
    ]
    notes += [
        {"pitch": "F#1", "start": i / 2, "length": 0.1, "velocity": 90}
        for i in range(8)
    ]
    notes[0]["probability"] = 0.5
    run_tool("write_clip", clip="t0/s0", notes=notes)
    out = run_tool(
        "edit_notes", action="humanize", clip="t0/s0", pitches=["f#1"], style="funk"
    )
    assert (out["notes_matched"], out["notes_changed"]) == (8, 8)
    after = run_tool("read_clip", clip="t0/s0")["notes"]
    assert len(after) == 12
    kicks = [n for n in after if n["pitch"] == "C1"]
    assert [n["start"] for n in kicks] == [0, 1, 2, 3]
    assert kicks[0]["probability"] == 0.5
    hats = [n for n in after if n["pitch"] == "F#1"]
    assert len({n["velocity"] for n in hats}) > 2
    assert any(n["start"] % 0.5 for n in hats)


def test_humanize_refuses_a_wrong_amount(live):  # noqa: F811
    for value in ("2", "much"):
        with pytest.raises(ToolError, match="bad_params"):
            run_tool("edit_notes", action="humanize", clip="t0/s0", value=value)
