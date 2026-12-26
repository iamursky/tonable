"""music_guide and review_music: what to aim for, and a check of the notes."""

from typing import Annotated, Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BeforeValidator, Field

from tonable import guides, review, songs, taste
from tonable.server import call, mcp, read_only
from tonable.tools import empty_to, text

# Each clip is one request to Live, so a huge Set is reviewed in parts.
MAX_CLIPS = 100
TOPICS = (*guides.TOPICS, "songs", "taste")

NOT_CHECKED = (
    "Only notes and clip positions were checked. Sound, balance, loudness, audio clips "
    "and automation were not: ask the user to listen. A finding is a hint, not an "
    "error; keep what the genre or the user wants."
)


@mcp.tool(annotations=read_only("Music production guide"))
def music_guide(
    topic: Annotated[
        Literal[TOPICS],
        BeforeValidator(empty_to("workflow")),
        Field(
            description=(
                "workflow: the steps from idea to full track. drums: patterns, swing, "
                "velocity. harmony: chords and voicing. melody_bass. sound: presets "
                "and synth settings per role. arrangement: sections and energy. "
                "mix: low end, space, levels. genres: tempo, drums and shape. "
                "songs: numbers measured in thousands of songs, for `genre`. "
                "taste: what this user likes and dislikes."
            )
        ),
    ] = "workflow",
    genre: Annotated[
        Literal[songs.GENRES],
        BeforeValidator(empty_to("any")),
        Field(description="Only for topic=songs. Take the nearest one."),
    ] = "any",
) -> str:
    """Short production guide with numbers you can use in Tonable calls.

    Read workflow and genres before you write a track, beat or loop, then the topic
    for each part just before you write it. workflow starts with the user's taste.
    Works without Live.
    """
    if topic == "taste":
        return taste.with_guide("", full=True).strip()
    body = songs.guide(genre) if topic == "songs" else guides.read(topic)
    return taste.with_guide(body, full=topic == "workflow")


@mcp.tool(annotations=read_only("Review the music"))
def review_music(
    where: Annotated[
        Literal["session", "arrangement"],
        BeforeValidator(empty_to("session")),
        Field(
            description=(
                "session: MIDI clips in scenes. arrangement: MIDI clips on the "
                "timeline, and how sections change."
            )
        ),
    ] = "session",
    scene: text(
        "For session: only this scene, number from 0. Empty: every scene."
    ) = "",
    key: text(
        'Check notes against this key, e.g. "A minor" or "F# dorian". Empty: no check.'
    ) = "",
    genre: Annotated[
        Literal[("", *songs.GENRES)],
        BeforeValidator(empty_to("")),
        Field(
            description=(
                "Compare bass and melody parts with songs of this genre: density, "
                "rhythm, range, leaps. Parts are found by track or clip name (bass, "
                "808, sub; lead, melody, vocal, hook). Equal drum bars are judged by "
                "the genre too: use electronic for house and techno. 4/4 only. "
                "Empty: no comparison."
            )
        ),
    ] = "",
) -> dict:
    """Check written MIDI for common weak points: flat velocity, bars that repeat
    without change, close chords in the low register, chords that jump, notes outside
    the key, two parts sharing the low end, and an arrangement that does not change.
    With genre, also bass and melody parts that differ from most songs. A steady kick,
    clap or off-beat hat may repeat, and a bass may stay off the beat over such a kick.

    Use it after writing parts and again after the arrangement. It reads notes only and
    cannot hear sound. Nothing in Live changes.
    """
    try:
        pitches = review.parse_key(key) if key.strip() else None
    except ValueError as err:
        raise ToolError(f"bad_params: {err}") from None
    scene = scene.strip()
    if scene and (where != "session" or not scene.isdigit()):
        raise ToolError("bad_params: scene is a number from 0, for where=session only")

    live_set = call("read_set")
    bar = review.bar_beats(live_set["time_signature"])
    tracks = {track["path"]: track for track in live_set["tracks"]}
    findings, out = [], {}
    if where == "session":
        groups = _scene_clips(live_set["scenes"], scene)
    else:
        timeline = call("arrangement", {"action": "list"})["tracks"]
        out["sections"], found = review.review_timeline(timeline, bar)
        findings += [{"where": "arrangement", **f} for f in found]
        groups = [
            (
                "arrangement",
                [
                    (track["track"], clip["address"])
                    for track in timeline
                    for clip in track["clips"]
                    if not clip.get("muted")
                ],
            )
        ]

    # With the Set's groove amount at 0 a clip's groove does nothing.
    groove_off = (live_set.get("settings") or {}).get("groove_amount") == 0
    drums, read = {}, []
    checked = skipped = 0
    for group, addresses in groups:
        clips = []
        for path, address in addresses:
            if tracks[path]["kind"] != "midi":
                continue
            if checked == MAX_CLIPS:
                skipped += 1
                continue
            clip = call("read_clip", {"clip": address})
            checked += 1
            if path not in drums:
                drums[path] = _has_drum_rack(call("read_track", {"track": path}))
            if groove_off:
                (clip.get("settings") or {}).pop("groove", None)
            clips.append((path, address, clip))
        read.append((group, clips))
    beat_held = any(
        review.holds_the_beat(clip, drums[path])
        for _, clips in read
        for path, _, clip in clips
    )

    usual_run = songs.usual_run(genre) if genre and bar == 4 else None
    seen = set()
    for group, clips in read:
        pitched = []
        for path, address, clip in clips:
            name = tracks[path]["name"]
            if not drums[path]:
                pitched.append((name, clip))
            # A copied clip gets its findings once, at its first place.
            content = (path, clip["length_beats"], repr(clip["notes"]))
            if content in seen:
                continue
            seen.add(content)
            findings += [
                {"where": f"{address} {clip['name'] or name}", **f}
                for f in review.review_clip(clip, drums[path], bar, pitches, usual_run)
            ]
            part = songs.role(clip["name"] or "") or songs.role(name)
            if genre and part and not drums[path] and bar == 4:
                findings += [
                    {"where": f"{address} {clip['name'] or name}", **f}
                    for f in songs.compare(
                        review.heard_notes(clip), part, genre, beat_held
                    )
                ]
        if where == "session":
            findings += [{"where": group, **f} for f in review.low_overlap(pitched)]

    out |= {"clips_checked": checked, "findings": findings}
    if skipped:
        out["clips_skipped"] = skipped
        out["hint"] = "too many clips for one call: review one scene at a time"
    out["not_checked"] = NOT_CHECKED
    return out


def _scene_clips(scenes, only):
    """[(scene label, [(track path, clip address)])]"""
    if only:
        if int(only) >= len(scenes):
            raise ToolError(f"not_found: scenes are 0-{len(scenes) - 1}")
        scenes = [scenes[int(only)]]
    return [
        (
            f"scene {scene['index']} {scene['name']}".strip(),
            [(path, f"{path}/s{scene['index']}") for path in scene["clips"]],
        )
        for scene in scenes
    ]


def _has_drum_rack(holder):
    return any(
        device.get("rack") == "drum_rack"
        or any(_has_drum_rack(chain) for chain in device.get("chains", []))
        for device in holder.get("devices", [])
    )
