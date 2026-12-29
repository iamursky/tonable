"""batch: several tools in one request, and one undo step where Live allows it.

Most tools are commands of the Remote Script, so a run of them goes to Live as one
request. The tools in OUTSIDE work in this server (they measure, read guides or call
Live several times): the batch is split around them and keeps the order.
"""

import json
from itertools import groupby
from typing import Annotated

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BeforeValidator, Field

from tonable.server import call, mcp
from tonable.tools import changes, empty_to, objects_list

# Commands that may walk the browser get Live's long timeout.
LONG = {"find_in_library", "load_device", "app"}
# They add no undo step in Live. taste writes only its own file.
NO_UNDO = {
    "live_status",
    "choose_sound",
    "music_guide",
    "review_music",
    "inspect_preset_file",
    "taste",
}
OUTSIDE = NO_UNDO | {"listen"}  # and edit_notes humanize

ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "command": {
            "type": "string",
            "description": "A Tonable tool name, e.g. write_clip, update_track",
        },
        "params": {
            "type": "object",
            "description": "That tool's arguments, as you would pass them to it",
        },
    },
    "required": ["command", "params"],
}


@mcp.tool(annotations=changes("Batch", destructive=True))
async def batch(
    actions: objects_list(
        'Actions in order. Example: [{"command": "create_track", "params": {"name": '
        '"Bass"}}, {"command": "write_clip", "params": {"track": "t4", "slot": 0, '
        '"notes": [...]}}]',
        ACTION_SCHEMA,
    ),
    stop_on_error: Annotated[
        bool,
        BeforeValidator(empty_to(False)),
        Field(description="Stop at the first failed action. Default: run them all."),
    ] = False,
) -> dict:
    """Run several Tonable tools in one go, as ONE undo step (one Cmd+Z undoes them
    all). Each action gets its own result; a failed one does not stop the rest
    unless stop_on_error is set. Arguments are passed as given, so use the forms
    the tools document.

    Every tool works here except batch itself. review_music, listen and edit_notes
    humanize split the undo step, so put them last; listen start and finish must be
    the last action.
    """
    parts = [
        (outside, list(group))
        for outside, group in groupby(
            enumerate(actions), lambda item: _outside(item[1])
        )
    ]
    if not any(outside for outside, _ in parts):
        return _in_live(actions, stop_on_error)

    results, undo_steps = [], 0
    for outside, part in parts:
        if outside:
            done = []
            for index, action in part:
                done.append(await _here(index, action, index == len(actions) - 1))
                if stop_on_error and not done[-1]["ok"]:
                    break
            undo_steps += sum(r["ok"] and r["command"] not in NO_UNDO for r in done)
        else:
            first = part[0][0]
            try:
                answer = _in_live([action for _, action in part], stop_on_error)
            except ToolError as err:
                # Keep what the earlier actions answered. Live may be gone: stop.
                results.append({"index": first, "ok": False, "error": str(err)})
                break
            done = [{**r, "index": first + r["index"]} for r in answer["results"]]
            undo_steps += 1
        results += done
        if stop_on_error and not all(r["ok"] for r in done):
            break
    out = {
        "ran": len(results),
        "failed": sum(not r["ok"] for r in results),
        "results": results,
    }
    if undo_steps > 1:
        out["note"] = (
            f"up to {undo_steps} undo steps, not one: some tools here do not run "
            "inside Live's batch"
        )
    return out


def _name(action):
    return str(action.get("command") or action.get("tool"))


def _params(action):
    return action.get("params") or action.get("args") or {}


def _outside(action):
    params = _params(action)
    return _name(action) in OUTSIDE or (
        _name(action) == "edit_notes"
        and isinstance(params, dict)
        and params.get("action") == "humanize"
    )


def _in_live(actions, stop_on_error):
    return call(
        "batch",
        {"actions": actions, "stop_on_error": stop_on_error},
        long=any(_name(action) in LONG for action in actions),
    )


async def _here(index, action, last):
    """Run one tool of this server; its result line looks like one from Live."""
    name, params = _name(action), _params(action)
    line = {"index": index, "command": name}
    if (
        name == "listen"
        and not last
        and isinstance(params, dict)
        and params.get("action") not in ("measure", "study")
    ):
        error = "listen start and finish must be the last action: Live plays meanwhile"
        return {**line, "ok": False, "code": "bad_params", "error": error}
    try:
        answer = await mcp.call_tool(name, params)
    except ToolError as err:
        # FastMCP puts "Error executing tool <name>: " before our own text.
        error = str(err).removeprefix(f"Error executing tool {name}: ")
        return {**line, "ok": False, "error": error}
    return {**line, "ok": True, "result": _result(answer)}


def _result(answer):
    """The tool's own value from FastMCP's (content, structured) or content."""
    content, structured = answer if isinstance(answer, tuple) else (answer, None)
    if structured is not None:
        return structured
    return json.loads(content[0].text)
