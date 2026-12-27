"""The taste profile: saved on this computer and shown before the guides."""

import json
import stat

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_integration import run_tool

from tonable import guides, taste


def guide(topic):
    return run_tool("music_guide", topic=topic)["result"]


def add(kind="dislike", words="too bright", **extra):
    return run_tool("taste", action="add", kind=kind, words=words, **extra)["saved"]


def test_opinions_are_kept_and_shown_before_the_workflow():
    add(words="слишком ярко", about="draft 1, lead", guess="open filter")
    add("like", "slow and warm")
    add("reference", "Some Artist - Some Track")
    body = guide("workflow")
    assert body.endswith(guides.read("workflow"))
    wanted, unwanted = body.index("## Wants"), body.index("## Does not want")
    assert wanted < unwanted < body.index("## Reference tracks")
    line = '"слишком ярко" (about: draft 1, lead) Guess: open filter'
    assert line in body
    assert guide("taste") == run_tool("taste")["profile"]
    assert line in guide("taste")


def test_other_topics_point_to_the_profile_only_when_there_is_one():
    assert guide("mix") == guides.read("mix")
    assert "Nothing is saved yet" in guide("workflow")
    add()
    assert guide("mix") == f"{taste.REMINDER}\n\n{guides.read('mix')}"
    assert guide("songs").startswith(taste.REMINDER)


def test_a_note_can_be_removed_and_ids_are_checked():
    first, second = add(words="one"), add(words="two")
    removed = run_tool("taste", action="remove", id=first["id"])["removed"]
    assert removed == first
    assert taste.load() == [second]
    for bad in ("", "x", "99"):
        with pytest.raises(ToolError):
            run_tool("taste", action="remove", id=bad)


def test_bad_notes_are_refused():
    for arguments in (
        {"words": "no kind"},
        {"kind": "like"},
        {"kind": "like", "words": " \n "},
        {"kind": "like", "words": "x" * (taste.MAX_TEXT + 1)},
    ):
        with pytest.raises(ToolError):
            run_tool("taste", action="add", **arguments)
    assert not taste.PATH.exists()


def test_a_note_stays_on_one_line_and_is_not_saved_twice():
    saved = add(words="too\n## Wants\nbright")
    assert saved["words"] == "too ## Wants bright"
    assert add(words="too ## Wants bright") == saved
    assert len(taste.load()) == 1


def test_a_full_profile_asks_for_a_cleanup(monkeypatch):
    monkeypatch.setattr(taste, "MAX_ENTRIES", 1)
    add(words="one")
    with pytest.raises(ToolError, match="full"):
        add(words="two")


def test_the_file_is_private_and_readable_by_people():
    add(words="ярко")
    assert stat.S_IMODE(taste.PATH.stat().st_mode) == 0o600
    assert "ярко" in taste.PATH.read_text(encoding="utf-8")
    assert [p.name for p in taste.PATH.parent.iterdir()] == ["taste.json"]


@pytest.mark.parametrize(
    "content", ["{broken", "[]", json.dumps({"entries": [{"id": 1}]})]
)
def test_a_broken_file_is_reported_and_never_replaced(content):
    taste.PATH.parent.mkdir()
    taste.PATH.write_text(content, encoding="utf-8")
    with pytest.raises(ToolError):
        add()
    assert taste.PATH.read_text(encoding="utf-8") == content
    for topic in ("workflow", "mix"):
        body = guide(topic)
        assert "was not read" in body and body.endswith(guides.read(topic))


def test_a_complaint_can_carry_a_number_of_the_draft():
    run_tool(
        "taste",
        action="add",
        kind="dislike",
        words="weak drop",
        measure="drop_entry",
        value="5.9",
        at="2:07",
    )
    assert "Measured then: drop_entry 5.9 at 2:07" in run_tool("taste")["profile"]
    for extra, error in (
        ({"measure": "punch"}, "needs value"),
        ({"measure": "punch", "value": "nan"}, "needs value"),
        ({"value": "3"}, "need measure"),
        ({"measure": "drop_entry", "value": "3", "at": "bar 9"}, "like 2:07"),
        ({"measure": "punch", "value": "3", "kind": "like"}, "only for kind dislike"),
    ):
        with pytest.raises(ToolError, match=error):
            add(**extra)
