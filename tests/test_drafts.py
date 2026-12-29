"""The journal of drafts: sounds read from a Live Set, tied to the user's words."""

import gzip
import json
import stat

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_integration import run_tool

from tonable import drafts, taste
from tonable.taste import TasteError

LIBRARY = "/Users/me/Music/Ableton/User Library/Presets/Instruments"


def ref(path, pack="", inside=""):
    return (
        f'<FileRef><RelativePath Value="{inside}"/><Path Value="{path}"/>'
        f'<LivePackName Value="{pack}"/></FileRef>'
    )


def preset(tag, *where, on="true"):
    return (
        f'<{tag}><On><Manual Value="{on}"/></On><LastPresetRef><Value>'
        f"<FilePresetRef>{ref(*where)}</FilePresetRef></Value></LastPresetRef></{tag}>"
    )


def track(name, clips, devices="", tag="MidiTrack", on="true", group="-1"):
    return (
        f'<{tag} Id="1"><TrackGroupId Value="{group}"/>'
        f'<Name><EffectiveName Value="{name}"/></Name>'
        f'<DeviceChain><Mixer><Speaker><Manual Value="{on}"/></Speaker></Mixer>'
        f"<MainSequencer><ClipTimeable><ArrangerAutomation><Events>{clips}</Events>"
        f"</ArrangerAutomation></ClipTimeable></MainSequencer>"
        f"<DeviceChain><Devices>{devices}</Devices></DeviceChain></DeviceChain></{tag}>"
    )


def note(at, length, on="true"):
    return f'<MidiNoteEvent Time="{at}" Duration="{length}" IsEnabled="{on}"/>'


def loop(start, end, skip=0, on="true"):
    return (
        f'<Loop><LoopStart Value="{start}"/><LoopEnd Value="{end}"/>'
        f'<StartRelative Value="{skip}"/><LoopOn Value="{on}"/></Loop>'
    )


def clip(start, end, tag="MidiClip", inside=None, disabled="false"):
    inside = note(0, 500) if inside is None else inside
    return (
        f'<{tag}><CurrentStart Value="{start}"/><CurrentEnd Value="{end}"/>'
        f'<Disabled Value="{disabled}"/>{inside}</{tag}>'
    )


def write_set(path, *tracks):
    """120 BPM, so a beat is half a second."""
    with gzip.open(path, "wt", encoding="utf-8") as file:
        file.write(
            f"<Ableton><LiveSet><Tracks>{''.join(tracks)}</Tracks><MainTrack>"
            '<DeviceChain><Mixer><Tempo><Manual Value="120"/></Tempo></Mixer>'
            "</DeviceChain></MainTrack></LiveSet></Ableton>"
        )
    return path


BASS = preset("InstrumentGroupDevice", f"{LIBRARY}/Kontakt/Deep.adg")
KIT = preset(
    "DrumGroupDevice", "/Packs/Kits/Drums/Loud.adg", "Session Drums", "Drums/Loud.adg"
)
PIANO = preset(
    "OriginalSimpler", "/Applications/Live.app/Core Library/Sounds/Piano.adv"
)


@pytest.fixture
def song(tmp_path):
    sample = f"<SampleRef>{ref('/Music/Samples/Crash.wav')}</SampleRef>"
    return write_set(
        tmp_path / "Song.als",
        track("Bass", clip(0, 40), BASS + "<Eq8/>"),
        track("Drums", clip(40, 80), KIT),
        track("Keys", clip(80, 120) + clip(120, 160), PIANO),
        track("FX", clip(38, 42, "AudioClip", sample), tag="AudioTrack"),
    )


def test_a_set_tells_which_sounds_play_and_when(song):
    found = drafts.read_set(song)
    assert found["tempo"] == 120
    assert {
        p["part"]: (p["sounds"][0]["sound"], p["plays"]) for p in found["parts"]
    } == {
        "Bass": (
            "User Library/Presets/Instruments/Kontakt/Deep.adg",
            [[0, 20]],
        ),
        "Drums": ("Packs/Session Drums/Drums/Loud.adg", [[20, 40]]),
        "Keys": ("Packs/Core Library/Sounds/Piano.adv", [[40, 80]]),
        "FX": ("/Music/Samples/Crash.wav", [[19, 21]]),
    }
    assert found["parts"][0]["effects"] == ["Eq8"]


def test_what_cannot_be_heard_is_left_out(tmp_path):
    group = track("Group", "", tag="GroupTrack", on="false").replace('Id="1"', 'Id="7"')
    path = write_set(
        tmp_path / "a.als",
        group,
        track("Muted", clip(0, 4), BASS, on="false"),
        track("In a muted group", clip(0, 4), BASS, group="7"),
        track("No notes", clip(0, 4, inside=""), BASS),
        track("Clip off", clip(0, 4, disabled="true"), BASS),
        track("Device off", clip(0, 4), BASS.replace('"true"', '"false"')),
        track("Heard", clip(0, 4), BASS),
    )
    assert [p["part"] for p in drafts.read_set(path)["parts"]] == ["Heard"]


def test_an_instrument_built_by_hand_is_known_by_its_samples(tmp_path):
    pad = f"<SampleRef>{ref('/Music/Samples/Kick.wav')}</SampleRef>"
    path = write_set(
        tmp_path / "a.als",
        track("Kit", clip(0, 4), f"<DrumGroupDevice>{pad}{pad}</DrumGroupDevice>"),
    )
    [sound] = drafts.read_set(path)["parts"][0]["sounds"]
    assert sound["sound"] == ""
    assert sound["samples"] == ["/Music/Samples/Kick.wav"]


def test_one_version_can_be_cut_out_of_a_set(song):
    found = drafts.read_set(song, 20, 41)
    assert {p["part"]: p["plays"] for p in found["parts"]} == {
        "Drums": [[0, 20]],
        "Keys": [[20, 21]],
        "FX": [[0, 1]],
    }


def test_opinions_are_tied_to_the_sounds_they_are_about(song):
    drafts.save("Song 1", song, "techno")
    drafts.judge("song 1", "dislike", "убери", parts=["drums"])
    drafts.judge("Song 1", "dislike", "что это за звук", at="0:30")
    drafts.judge("Song 1", "like", "огонь")
    rows = drafts.examples()
    assert [(r["scope"], r["among"], r["part"]) for r in rows] == [
        ("part", 1, "Drums"),
        ("moment", 1, "Drums"),
        ("draft", 4, "Bass"),
        ("draft", 4, "Drums"),
        ("draft", 4, "Keys"),
        ("draft", 4, "FX"),
    ]
    assert rows[0]["sound"] == "Packs/Session Drums/Drums/Loud.adg"
    assert (rows[0]["genre"], rows[0]["tempo"]) == ("techno", 120)
    summary = drafts.summary()
    assert (summary["opinions"], summary["opinions_about_one_sound"]) == (3, 2)


def test_an_opinion_is_saved_once_and_can_be_forgotten(song):
    drafts.save("Song 1", song)
    first = drafts.judge("Song 1", "like", "огонь")
    assert drafts.judge("Song 1", "like", " огонь ") == first
    assert drafts.forget(first["id"]) == first
    assert drafts.examples() == []
    with pytest.raises(TasteError, match="no opinion"):
        drafts.forget(first["id"])


def test_a_judged_draft_keeps_its_sounds(song, tmp_path):
    other = write_set(tmp_path / "b.als", track("Bass", clip(0, 4), PIANO))
    drafts.save("Song 1", song)
    drafts.save("song 1", other)
    assert len(drafts.load()["drafts"]) == 1
    drafts.judge("Song 1", "like", "огонь")
    drafts.save("Song 1", other, "house")
    with pytest.raises(TasteError, match="new name"):
        drafts.save("Song 1", song)
    [draft] = drafts.load()["drafts"]
    assert (draft["genre"], len(draft["parts"])) == ("house", 1)


def test_mistakes_are_explained(song, tmp_path):
    drafts.save("Song 1", song)
    for call, error in (
        (lambda: drafts.judge("Song 2", "like", "x"), "Last saved: Song 1"),
        (lambda: drafts.judge("Song 1", "like", "x", parts=["Bas"]), "it has: Bass"),
        (lambda: drafts.judge("Song 1", "like", "x", at="bar 3"), "like 2:07"),
        (lambda: drafts.judge("Song 1", "reference", "x"), "like or dislike"),
        (lambda: drafts.judge("Song 1", "like", " "), "empty"),
        (lambda: drafts.save(" ", song), "empty"),
        (lambda: drafts.save("a", song, starts_at="9:00"), "nothing plays"),
        (lambda: drafts.save("a", song, starts_at="1:00", ends_at="0:10"), "after"),
        (lambda: drafts.save("a", tmp_path / "no.als"), "cannot read"),
        (lambda: drafts.save("a", tmp_path / "a.wav"), "not a Live Set"),
    ):
        with pytest.raises(TasteError, match=error):
            call()
    broken = tmp_path / "broken.als"
    broken.write_bytes(b"not gzip")
    with pytest.raises(TasteError, match="cannot read"):
        drafts.read_set(broken)


def test_the_journal_is_private_and_never_replaced_when_broken(song):
    drafts.save("Песня 1", song)
    assert stat.S_IMODE(drafts.PATH.stat().st_mode) == 0o600
    assert "Песня" in drafts.PATH.read_text(encoding="utf-8")
    for content in ("{broken", "[]", json.dumps({"drafts": [{}], "opinions": []})):
        drafts.PATH.write_text(content, encoding="utf-8")
        with pytest.raises(TasteError):
            drafts.save("Song 2", song)
        assert drafts.PATH.read_text(encoding="utf-8") == content


def test_the_taste_tool_ties_an_opinion_to_a_draft(song):
    saved = run_tool(
        "taste", action="draft", draft="Song 1", set_file=str(song), genre="techno"
    )
    assert [p["part"] for p in saved["draft"]["parts"]] == [
        "Bass",
        "Drums",
        "Keys",
        "FX",
    ]
    answer = run_tool(
        "taste",
        action="add",
        kind="dislike",
        words="убери",
        draft="Song 1",
        parts="Drums, FX",
        at="0:20",
        subject="sound",
    )
    assert answer["saved"]["about"] == "Song 1, Drums, FX, 0:20"
    assert answer["draft_opinion"]["parts"] == ["Drums", "FX"]
    rows = drafts.examples()
    assert [(r["part"], r["subject"], r["among"]) for r in rows] == [
        ("Drums", "sound", 2),
        ("FX", "sound", 2),
    ]
    assert rows[0]["roles"] == ["drums"]
    shown = run_tool("taste", draft="song 1")["drafts"]
    assert [d["opinions"][0]["words"] for d in shown] == ["убери"]
    # The note may go to make room; what was learned about the sounds stays.
    run_tool("taste", action="remove", id="1")
    assert len(drafts.examples()) == 2
    run_tool("taste", action="remove", id="d1")
    assert drafts.examples() == []


def test_an_opinion_on_a_preset_finds_its_part(song):
    drafts.save("Song 1", song)
    kit = "Packs/Session Drums/Drums/Loud.adg"
    said = {"action": "add", "kind": "like", "words": "огонь", "draft": "Song 1"}
    answer = run_tool("taste", **said, sound=kit)
    assert answer["draft_opinion"]["parts"] == ["Drums"]
    assert taste.sounds() == [(kit, True)]
    with pytest.raises(ToolError, match="does not play"):
        run_tool("taste", **said, sound="Packs/Other.adg")


def test_the_tool_refuses_a_loose_opinion_and_saves_nothing(song):
    drafts.save("Song 1", song)
    for extra, error in (
        ({"parts": "Drums"}, "need draft"),
        ({"subject": "mix"}, "need draft"),
        ({"at": "0:20"}, "need measure"),
        ({"draft": "Song 2"}, "save it first"),
        ({"draft": "Song 1", "parts": "Oboe"}, "no part"),
        ({"draft": "Song 1", "kind": "reference"}, "only for like"),
        ({"draft": "Song 1", "measure": "punch"}, "needs value"),
    ):
        with pytest.raises(ToolError, match=error):
            run_tool(
                "taste", **{"action": "add", "kind": "dislike", "words": "x"} | extra
            )
    assert taste.load() == [] and drafts.load()["opinions"] == []


@pytest.mark.parametrize(
    ("inside", "plays"),
    [
        # Clip from beat 40 to 80, so from 20 to 40 seconds.
        (note(0, 4) + note(20, 4), [[20, 22], [30, 32]]),
        (note(0, 4, on="false") + note(20, 40), [[30, 40]]),
        (loop(0, 16) + note(0, 4) + note(16, 4), [[20, 22], [28, 30], [36, 38]]),
        (loop(0, 16, skip=2) + note(0, 4), [[20, 21], [27, 29], [35, 37]]),
        (loop(8, 48, on="false") + note(0, 4) + note(8, 4), [[20, 22]]),
        (note(0, 1) + note(4, 1), [[20, 22.5]]),
    ],
)
def test_a_part_plays_only_where_its_notes_are_on(tmp_path, inside, plays):
    path = write_set(
        tmp_path / "a.als", track("Bass", clip(40, 80, inside=inside), BASS)
    )
    assert drafts.read_set(path)["parts"][0]["plays"] == plays
