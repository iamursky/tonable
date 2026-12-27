"""Split a finished track into drums, bass, vocals and the rest with Demucs.

Demucs is not part of the normal install: it needs the extra `models`. Its code is MIT;
its author does not name a license for the weights, so Tonable never ships them. They
are downloaded once from Hugging Face to this computer. The split runs in a process of
its own, so its memory is free again afterwards, and the audio is deleted after study.
"""

import importlib.util
import os
import subprocess
import sys

from tonable.audio import AudioError

PARTS = ("drums", "bass", "other", "vocals")
MODEL = "htdemucs"
TIMEOUT = 1800
MISSING = (
    "separate needs the optional extra: install tonable[models] (see docs/tools.md), "
    "or study without separate"
)


def available():
    return importlib.util.find_spec("demucs") is not None


def split(path, folder):
    """{part: path of a WAV} in `folder`, all as long as the track."""
    if not available():
        raise AudioError(MISSING)
    command = [sys.executable, "-m", "tonable.separate", path, folder]
    try:
        done = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise AudioError(f"the track could not be split: {err}") from None
    out = {part: os.path.join(folder, f"{part}.wav") for part in PARTS}
    if done.returncode or not all(map(os.path.exists, out.values())):
        last = done.stderr.decode(errors="replace").strip().splitlines()[-1:]
        raise AudioError(f"the track could not be split: {' '.join(last)}")
    return out


def _run(path, folder):
    import torch
    from demucs.separate import main

    if torch.cuda.is_available():
        devices = ["cuda", "cpu"]
    elif torch.backends.mps.is_available():
        devices = ["mps", "cpu"]
    else:
        devices = ["cpu"]
    for device in devices:
        try:
            # Floats without rescaling keep the parts at their level in the track.
            main(
                ["-n", MODEL, "-d", device, "-o", folder, "--float32"]
                + ["--clip-mode", "none", "--filename", "{stem}.{ext}", path]
            )
            break
        except RuntimeError:
            if device == devices[-1]:
                raise
    for part in PARTS:
        name = f"{part}.wav"
        os.replace(os.path.join(folder, MODEL, name), os.path.join(folder, name))


if __name__ == "__main__":
    _run(*sys.argv[1:3])
