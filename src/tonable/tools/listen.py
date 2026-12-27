"""listen: record what Live plays, measure the sound and study finished tracks."""

import concurrent.futures
import math
import os
import re
import time
from typing import Annotated, Literal

import anyio
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from tonable.review import bar_beats
from tonable.server import call, mcp
from tonable.tools import changes, text

TRACK_NAME = "Tonable listen"
MAX_SECONDS = 600
SECTION_BARS = 8
WAIT = 40  # seconds one call may wait; clients give up after about a minute
POLL = 1.0
FILE_TRIES = 5
START_TIME = 3.0
MARGIN = 0.5  # seconds recorded after the end, cut before measuring

CLIP = re.compile(r"t\d+/[sa]\d+")
STUDY_NOTE = (
    "Estimates from the mixed sound, 4/4 and one tempo assumed; read `unsure` first. "
    "Groove, density, balance and width describe only the part in `studied`. In groove "
    "each sign is a sixteenth: X in most bars, x in about half, a dot rarely. Several "
    "instruments share a layer: low is kick and bass together. filled is the share of "
    "sixteenths where the layer sounds. Fix the first differences first, one by one, "
    "and study again. Take the feel of a reference, not its melody. Close numbers do "
    "not make a track good: ask the user to listen."
)

# The recording that `start` began: what `finish` needs to know about it.
_job = {}


@mcp.tool(annotations=changes("Listen"))
async def listen(
    action: Annotated[
        Literal["start", "finish", "measure", "study"],
        Field(
            description=(
                "start, then finish; or measure an audio clip; or study a file, alone "
                "or against a reference track."
            )
        ),
    ],
    from_bar: text("For start: first Arrangement bar, from 1. Default 1.") = "",
    bars: text(
        "For start: how many bars. Empty: to the last Arrangement clip, or 8 for a "
        "scene."
    ) = "",
    scene: text("For start: record this Session scene (number) instead.") = "",
    clip: text("For measure: an audio clip, t0/s2 or t0/a1.") = "",
    file: text(
        "For study: an audio file path (WAV, AIFF, MP3, M4A, FLAC), such as the file "
        "that finish returned, or an audio clip, t0/a1."
    ) = "",
    reference: text(
        "For study: a finished track to compare file with, given the same way."
    ) = "",
    tempo: text(
        "For study: BPM of file, only if the estimate is wrong, e.g. half of it."
    ) = "",
    reference_tempo: text("For study: BPM of reference, only if wrong.") = "",
) -> dict:
    """Record the Main output and measure it: loudness (LUFS), true peak, frequency
    bands, stereo, and loudness of every 8 bars.

    start: adds a temporary audio track that records the Main output, and plays the
    Arrangement or a scene out loud in real time (a 3-minute track takes 3 minutes).
    finish: waits up to 40 s; if it answers "recording", call it again. Then it stops
    playback, removes the temporary track and gives the numbers. measure: the file of
    an audio clip, for example a reference track, to compare the numbers.

    study: takes a finished track apart by ear: tempo, key, sections, and for its main
    part the rhythm of each layer, swing, low end, density, balance and width. With
    reference it lists the largest differences and what to try. It says what it is
    unsure of. Works without Live for file paths, and takes 5-30 s per track;
    if it answers "studying", call it again with the same arguments.

    Tell the user before start: Live plays, and must not be used until finish.
    """
    if action == "start":
        return _start(from_bar, bars, scene)
    if action == "finish":
        return await _finish()
    if action == "study":
        return await _study(file, reference, tempo, reference_tempo)
    if not clip.strip():
        raise ToolError("bad_params: measure needs clip, e.g. t0/a0")
    path = _clip_file(clip)
    live_set = call("read_set")
    return await _report(path, live_set["tempo"], _bar(live_set), 1, None)


def _start(from_bar, bars, scene):
    if _job:
        raise ToolError("busy: a recording is open; call listen with action finish")
    live_set = call("read_set")
    if live_set["is_playing"]:
        raise ToolError("playing: Live is playing. Ask the user, then stop it first")
    bar, tempo = _bar(live_set), live_set["tempo"]
    first = _whole(from_bar, "from_bar") if from_bar.strip() else 1
    if scene.strip():
        length = _whole(bars, "bars") if bars.strip() else SECTION_BARS
    elif bars.strip():
        length = _whole(bars, "bars")
    else:
        ends = [
            c["end_beats"]
            for track in call("arrangement", {"action": "list"})["tracks"]
            for c in track["clips"]
        ]
        length = math.ceil(max(ends, default=0) / bar - 1e-6) - first + 1
        if length < 1:
            raise ToolError(
                "empty: no Arrangement clips there; place some or use scene"
            )
    seconds = length * bar * 60 / tempo
    if seconds > MAX_SECONDS:
        raise ToolError(f"too_long: {seconds:.0f} s; the limit is {MAX_SECONDS} s")

    # In real Live 0.7.1 always recorded from bar 1: a clip launched while Live is
    # stopped seems to ignore the playhead. So for a later bar the Arrangement plays
    # first, one bar early, and the clip begins to record on the next bar line.
    lead = 0 if scene.strip() or first == 1 else 1
    if scene.strip():
        call("transport", {"action": "fire_scene", "scene": scene})
    else:
        call("transport", {"action": "back_to_arranger"})
        if not lead:
            call("transport", {"action": "jump", "time_beats": 0})
    made = call("create_track", {"kind": "audio", "name": TRACK_NAME})["created"]
    _job.update(
        seconds=seconds,
        tempo=tempo,
        bar=bar,
        first=first,
        scene=bool(scene.strip()),
        loop=not scene.strip() and live_set["loop"]["on"],
        quantization=_quantization(live_set) if lead else None,
    )
    try:
        if _job["loop"]:
            call("update_set", {"loop": "false"})
        # Monitoring off: the track must not play the Main output back into it.
        ready = call(
            "update_track",
            {
                "track": made,
                "monitoring": "Off",
                "input": "Resampling",
                "arm": "true",
            },
        )
        errors = [r["error"] for r in ready["results"] if "error" in r]
        if errors:
            raise ToolError("not_ready: " + "; ".join(errors))
        if lead:
            if _job["quantization"]:
                done = call("update_set", {"clip_trigger_quantization": "1 Bar"})
                errors = [r["error"] for r in done.get("results", []) if "error" in r]
                if errors:
                    raise ToolError("not_ready: " + "; ".join(errors))
            # In real Live, playback does not start at a place set while stopped, so
            # start it first and jump then.
            call("transport", {"action": "continue"})
            pressed = time.monotonic()
            call(
                "transport",
                {"action": "jump", "time_beats": (first - 1 - lead) * bar},
            )
        call("transport", {"action": "fire_clip", "track": made, "slot": 0})
        if lead:
            _check_place((first - 2) * bar, bar, tempo, time.monotonic() - pressed)
        # Before the clip records, Live may count in, and a clip launched while Live
        # plays waits for the next launch point.
        count_in = str((live_set.get("facts") or {}).get("count_in", ""))
        extra = int(count_in[0]) if count_in[:1].isdigit() else 0
        delay = (extra + (bool(scene.strip()) or lead)) * bar * 60 / tempo
        _job["begun"] = time.monotonic()
        _job["until"] = _job["begun"] + seconds + delay + MARGIN
    except ToolError:
        _clean_up()
        raise
    return {
        "recording": True,
        "bars": length,
        "seconds": round(seconds),
        "next": "call listen with action finish",
    }


def _quantization(live_set):
    """The launch quantization to put back, or None if it is one bar already."""
    now = (live_set.get("settings") or {}).get("clip_trigger_quantization")
    return None if now == "1 Bar" else now


def _check_place(start, bar, tempo, elapsed):
    """The clip was launched in the bar that begins at `start`. If not, the recording
    would begin somewhere else than the report says, so stop here."""
    if elapsed * tempo / 60 >= bar:
        raise ToolError("too_slow: Live answered too late to start on the asked bar")
    position = (call("read_set").get("facts") or {}).get("position_beats")
    # Reading a big Set takes a moment too, so allow for more than this one bar.
    if position is not None and not start <= position < start + 4 * bar:
        raise ToolError(
            f"wrong_place: Live plays from beat {position:g} instead of {start:g}; "
            "nothing was measured, try again"
        )


async def _finish():
    if not _job:
        raise ToolError("not_started: call listen with action start first")
    waited = 0.0
    while True:
        path = _track()
        if path is None:
            _clean_up()
            raise ToolError("gone: the temporary track was removed; start again")
        left = _job["until"] - time.monotonic()
        # Live needs a moment to start, so do not call it stopped too soon.
        stopped = (
            time.monotonic() > _job["begun"] + START_TIME
            and not (call("read_set")["is_playing"])
        )
        if left <= 0 or stopped:
            break
        if waited >= WAIT:
            return {"recording": True, "seconds_left": round(left)}
        await anyio.sleep(POLL)
        waited += POLL

    job, file = dict(_job), None
    try:
        call("transport", {"action": "stop"})
        for _ in range(FILE_TRIES):
            await anyio.sleep(POLL)
            if not call("read_track", {"track": path})["session_clips"]:
                continue
            clip = call("read_clip", {"track": path, "slot": 0})
            file = (clip.get("audio") or {}).get("file")
            if file and os.path.exists(file):
                break
    finally:
        _clean_up()
    if not file:
        raise ToolError("no_audio: Live recorded nothing; try again and do not stop it")
    out = await _report(file, job["tempo"], job["bar"], job["first"], job["seconds"])
    if out["seconds"] < job["seconds"] - 0.5:
        out["warning"] = (
            f"only {out['seconds']:g} of {job['seconds']:.1f} seconds were recorded"
        )
    out["file"] = file
    return out


def _clean_up():
    """Stop, and remove the temporary track. The audio file stays in the project."""
    scene, loop = _job.get("scene"), _job.get("loop")
    quantization = _job.get("quantization")
    _job.clear()
    call("transport", {"action": "stop"})
    path = _track()
    if path is not None:
        call("delete", {"target": path, "name": TRACK_NAME})
    if scene:
        call("transport", {"action": "stop_all_clips"})
    if loop:
        call("update_set", {"loop": "true"})
    if quantization:
        call("update_set", {"clip_trigger_quantization": quantization})


def _track():
    """The temporary track's address now: the user may have moved tracks."""
    for track in call("read_set")["tracks"]:
        if track["name"] == TRACK_NAME:
            return track["path"]
    return None


def _clip_file(clip):
    path = (call("read_clip", {"clip": clip}).get("audio") or {}).get("file")
    if not path:
        raise ToolError(f"bad_target: {clip} is not an audio clip with a file")
    return path


async def _study(file, reference, tempo, reference_tempo):
    if not file.strip():
        raise ToolError("bad_params: study needs file: a path or an audio clip")
    from tonable import study

    asked = {"file": (file, _bpm(tempo, "tempo"))}
    if reference.strip():
        asked["reference"] = (reference, _bpm(reference_tempo, "reference_tempo"))
    jobs, out = {}, {}
    for name, (target, bpm) in asked.items():
        target = target.strip()
        path = _clip_file(target) if CLIP.fullmatch(target) else target
        try:
            jobs[name] = (target, study.begin(path, bpm))
        except study.AudioError as err:
            raise ToolError(f"bad_audio: {target}: {err}") from None
    futures = [job for _, job in jobs.values()]
    waiting = await anyio.to_thread.run_sync(concurrent.futures.wait, futures, WAIT)
    if waiting.not_done:
        return {"studying": True, "next": "call again with the same arguments"}
    for name, (target, job) in jobs.items():
        try:
            out[name] = job.result()
        except study.AudioError as err:
            raise ToolError(f"bad_audio: {target}: {err}") from None
    if "reference" in out:
        out["differences"] = study.compare(out["file"], out["reference"])
    out["note"] = STUDY_NOTE
    return out


def _bpm(value, name):
    if not value.strip():
        return None
    try:
        bpm = float(value)
    except ValueError:
        bpm = 0
    if not 40 <= bpm <= 250:
        raise ToolError(f"bad_params: {name} must be a number from 40 to 250")
    return bpm


async def _report(path, tempo, bar, first, seconds):
    # numpy is only needed here, so the server starts without it.
    from tonable import audio

    section = SECTION_BARS * bar * 60 / tempo
    try:
        out = await anyio.to_thread.run_sync(audio.measure, path, seconds, section)
    except audio.AudioError as err:
        raise ToolError(f"bad_audio: {err}") from None
    found = audio.findings(out)
    out["sections_lufs"] = [
        {"from_bar": first + i * SECTION_BARS, "lufs": value}
        for i, value in enumerate(out["sections_lufs"])
    ]
    out["findings"] = found
    out["note"] = (
        "Bars assume one tempo. Bands are shares of the whole sound: compare them with "
        "a reference track, there is no single right balance. Numbers do not say "
        "whether the music is good; ask the user to listen."
    )
    return out


def _bar(live_set):
    return bar_beats(live_set["time_signature"])


def _whole(value, name):
    if not value.strip().isdigit() or int(value) < 1:
        raise ToolError(f"bad_params: {name} must be a whole number from 1")
    return int(value)
