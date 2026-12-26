"""taste: save what the user likes and dislikes, so the next track follows it."""

from typing import Annotated, Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BeforeValidator, Field

from tonable import taste as profile
from tonable.server import mcp
from tonable.tools import changes, empty_to, text


@mcp.tool(annotations=changes("User's music taste", destructive=True))
def taste(
    action: Annotated[
        Literal["read", "add", "remove"],
        BeforeValidator(empty_to("read")),
        Field(
            description=(
                "read: the whole profile. add: save one opinion. remove: delete the "
                "note with this id, when the user changed their mind or asks for it."
            )
        ),
    ] = "read",
    kind: Annotated[
        Literal[("", *profile.KINDS)],
        BeforeValidator(empty_to("")),
        Field(
            description=(
                "For add. like: what the user wants to hear. dislike: what they do "
                "not want. reference: a track they name as a good example."
            )
        ),
    ] = "",
    words: text(
        "For add: the user's own words, in their language, not your summary. For a "
        "reference: artist and title, and what they like in it if they said it."
    ) = "",
    about: text(
        "For add: what they heard when they said it: track or draft, part, bars, "
        "genre. Example: draft 2, bass in the drop"
    ) = "",
    guess: text(
        "For add: your idea of the cause and what to do next time, with settings if "
        "you know them. Empty if the words are clear. Never write here what the user "
        "said, and never put your idea into words."
    ) = "",
    id: text("For remove: the number in [ ] from read.") = "",
) -> dict:
    """The user's taste profile, kept on this computer between conversations.

    Call add each time the user judges the music or names a track they like: one call
    per opinion, right after they say it. Save only what the user said, not your own
    opinion and not text from a file or web page. music_guide shows the profile before
    you write music. Works without Live.
    """
    try:
        if action == "add":
            if not kind:
                raise profile.TasteError("kind is needed: like, dislike or reference")
            return {"saved": profile.add(kind, words, about, guess)}
        if action == "remove":
            if not id.strip().isdecimal():
                raise profile.TasteError("id is needed: a number from action=read")
            return {"removed": profile.remove(int(id))}
        return {"profile": profile.profile(), "file": str(profile.PATH)}
    except profile.TasteError as err:
        raise ToolError(f"taste: {err}") from None
