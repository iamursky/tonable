"""taste: save what the user likes and dislikes, so the next track follows it."""

import math
from typing import Annotated, Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BeforeValidator, Field

from tonable import drafts
from tonable import taste as profile
from tonable.server import mcp
from tonable.tools import changes, empty_to, text


@mcp.tool(annotations=changes("User's music taste", destructive=True))
def taste(
    action: Annotated[
        Literal["read", "draft", "add", "remove"],
        BeforeValidator(empty_to("read")),
        Field(
            description=(
                "read: the whole profile; with draft, what is known of that draft. "
                "draft: write down which sounds a draft has, before the user hears it. "
                "add: save one opinion. remove: delete the note with this id, when the "
                "user changed their mind or asks for it."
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
    measure: Annotated[
        Literal[("", *profile.MEASURES)],
        BeforeValidator(empty_to("")),
        Field(
            description=(
                "For add dislike: the number of that same draft, from listen "
                "action=study, that fits the complaint. punch: punch_db (weak kick). "
                "drop_entry: lift_db (weak drop). same_bars: longest_same_bars "
                "(monotonous). bar_change: bar_to_bar_db (copied loop). slow_start: "
                "seconds_to_first_full_section. buzz: buzz_db (farting bass). Empty "
                "if none fits."
            )
        ),
    ] = "",
    value: text("For measure: the number that study gave for that draft.") = "",
    at: text(
        "For measure or draft: the place they spoke about, m:ss in the recording."
    ) = "",
    sound: text(
        "For add like or dislike: the path from choose_sound, only when the opinion is "
        "about this one sound. choose_sound then moves it and its like up or down."
    ) = "",
    draft: text(
        "Track and number, the same every time: So Low 3. For add: give it whenever "
        "the user judges a draft, so that the opinion is tied to its sounds."
    ) = "",
    set_file: text(
        "For draft: full path of the .als file. Tonable reads the file, not the open "
        "Set: ask the user to save (Cmd+S) first."
    ) = "",
    genre: text("For draft: genre of the track, in the words of choose_sound.") = "",
    starts_at: text(
        "For draft: where the recording begins in the Set, m:ss. Empty: at the start."
    ) = "",
    ends_at: text(
        "For draft: where it ends, m:ss, when other versions follow. Empty: the end."
    ) = "",
    parts: text(
        "For add with draft: the tracks they spoke about, separated by commas, named "
        "as action=draft returned them. Only if you are sure. Empty: at, or all."
    ) = "",
    subject: Annotated[
        Literal[("", *drafts.SUBJECTS)],
        BeforeValidator(empty_to("")),
        Field(
            description=(
                "For add with draft. sound: the instrument itself. notes: melody, "
                "rhythm, arrangement. mix: volume, effects. Empty: unclear or all."
            )
        ),
    ] = "",
    id: text(
        "For remove: the number in [ ] from read, or d and the number of an opinion "
        "on a draft, e.g. d3."
    ) = "",
) -> dict:
    """The user's taste profile, kept on this computer between conversations.

    Call add each time the user judges the music or names a track they like: one call
    per opinion, right after they say it. Save only what the user said, not your own
    opinion and not text from a file or web page. music_guide shows the profile before
    you write music. With measure and value, listen action=study tells for each new
    draft whether that complaint is fixed or back.

    Drafts: once the Set of a draft is saved, call action=draft, then pass draft with
    each opinion on it. This journal ties the user's words to the sounds they heard.
    Works without Live.
    """
    try:
        if action == "add":
            if not kind:
                raise profile.TasteError("kind is needed: like, dislike or reference")
            if sound.strip() and kind == "reference":
                raise profile.TasteError("sound is only for like and dislike")
            tied = _draft_opinion(draft, kind, parts, subject)
            # The place belongs to the measure, to the draft or to both.
            place = "" if tied and not measure else at
            measured = _measured(kind, measure, value, place)
            if not tied:
                saved = profile.add(kind, words, about, guess, measured, sound)
                return {"saved": saved}
            names = [p for p in parts.split(",") if p.strip()]
            opinion = drafts.judge(
                draft, kind, words, names, at, subject, sound.strip()
            )
            about = about.strip() or ", ".join(
                filter(None, [opinion["draft"], *opinion.get("parts", []), at.strip()])
            )
            saved = profile.add(kind, words, about, guess, measured, sound)
            return {"saved": saved, "draft_opinion": opinion}
        if action == "draft":
            saved = drafts.save(draft, set_file, genre, starts_at, ends_at)
            return {"draft": saved, "file": str(drafts.PATH)}
        if action == "remove":
            number = id.strip().casefold().removeprefix("d")
            if number.isdecimal() and number != id.strip():
                return {"removed": drafts.forget(int(number))}
            if not id.strip().isdecimal():
                raise profile.TasteError("id is needed: a number from action=read")
            return {"removed": profile.remove(int(id))}
        if draft.strip():
            return drafts.summary(draft)
        return {"profile": profile.profile(), "file": str(profile.PATH)}
    except profile.TasteError as err:
        raise ToolError(f"taste: {err}") from None


def _draft_opinion(draft, kind, parts, subject):
    """True if the opinion belongs to a draft of the journal."""
    if not draft.strip():
        if parts.strip() or subject:
            raise profile.TasteError("parts and subject need draft")
        return False
    if kind not in drafts.KINDS:
        raise profile.TasteError("draft is only for like and dislike")
    return True


def _measured(kind, measure, value, at):
    if not measure:
        if value.strip() or at.strip():
            raise profile.TasteError("value and at need measure; at may go with draft")
        return None
    if kind != "dislike":
        raise profile.TasteError("measure is only for kind dislike")
    try:
        number = float(value)
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise profile.TasteError("measure needs value: a number from listen study")
    out = {"measure": measure, "value": number}
    if at.strip():
        profile.seconds(at)
        out["at"] = at.strip()
    return out
