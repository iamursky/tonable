"""choose_sound: which sound fits a part."""

from typing import Annotated, Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BeforeValidator, Field

from tonable import soundbook, taste
from tonable.server import mcp, read_only
from tonable.tools import empty_to, text

HINT = (
    "Chosen by tags and by measuring a short recording; nobody has listened. Load two "
    "or three with the part's real notes, compare them in the mix, and let the user "
    "judge. Stop playback before you load a Kontakt sound. Save the user's opinion on "
    "a sound with taste (sound = its path)."
)


@mcp.tool(annotations=read_only("Choose a sound"))
def choose_sound(
    role: Annotated[
        Literal[soundbook.ROLES],
        Field(
            description=(
                "The job of the part. texture: atmosphere without a clear melody. "
                "sequence: plays its own rhythm. riser, impact, fx: transitions."
            )
        ),
    ],
    genre: Annotated[
        Literal[("", *soundbook.GENRES)],
        BeforeValidator(empty_to("")),
        Field(description="Take the nearest one. Empty: any."),
    ] = "",
    words: text(
        "How it should sound, separated by commas, best two to four. Only these: "
        + ", ".join(soundbook.WORDS)
        + ". fast and slow mean the attack."
    ) = "",
    avoid: text("How it must not sound: the same words. Example: distorted") = "",
    like: text(
        "Find sounds similar to this one: a path or name from choose_sound, or an "
        "audio file with that sound alone. Empty: no comparison."
    ) = "",
    limit: Annotated[
        int,
        BeforeValidator(empty_to(8)),
        Field(ge=1, le=30, description="How many to return."),
    ] = 8,
) -> dict:
    """Choose among the sounds of Live, its Packs and the saved plug-in presets
    (Kontakt, Massive X and others) by the job in the track, the genre and the
    character, best first. Returns paths for load_device, with the reasons.

    Use it before find_in_library when a part needs an instrument: names say little.
    Translate the user's wish into words from the list. At most two sounds come from one
    library. measured_as: true by measurement, not by the maker's tag. not_really: a
    wanted word that does not fit. no_tag: the maker does not say. own_rhythm: it plays
    patterns by itself. play: how to play it. Sounds the user liked or disliked move up
    or down. Works without Live; `tonable learn-sounds` builds the catalogue.
    """
    from tonable import sounds  # needs numpy, which the server starts without

    try:
        found = sounds.choose(
            role,
            genre,
            _list(words),
            _list(avoid),
            like.strip(),
            limit,
            taste.sounds(),
        )
    except (soundbook.SoundsError, taste.TasteError) as err:
        raise ToolError(f"choose_sound: {err}") from None
    if not found:
        return {"sounds": [], "hint": f"no saved sound has the role {role}"}
    return {"sounds": found, "hint": HINT}


def _list(words):
    return [w.strip().casefold() for w in words.split(",") if w.strip()]
