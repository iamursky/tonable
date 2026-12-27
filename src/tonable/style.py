"""How close two tracks are in style, by the CLAP sound model.

The model turns 10 seconds of sound into 512 numbers; tracks of one style get similar
numbers. It hears the genre and the kind of sounds, not the quality. The weights
(LAION, Apache 2.0) are not in the package: `tonable models` downloads them. Running
them needs onnxruntime, a part of the optional extra `models`.
"""

import hashlib
import importlib.util
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

import numpy as np

FOLDER = Path("~/.tonable/models").expanduser()
NAME = "clap-music-and-speech.onnx"
# An ONNX copy of laion/larger_clap_music_and_speech, at a fixed revision.
URL = (
    "https://huggingface.co/Xenova/larger_clap_music_and_speech/resolve/"
    "e9fd5ac1dbf3280936a7fc3ec8a020453ff184db/onnx/audio_model.onnx"
)
SHA256 = "3ecc72d27740e2a09ced20cf22fd6244122e5e506008763a0f368b3b4ff6eac8"
MEGABYTES = 282

RATE = 48000
SECONDS = 10
WINDOWS = 3
FFT, HOP, MELS = 1024, 480, 64
RANGE = (50, 14000)  # Hz

# From 26 drafts and 6 finished tracks: tracks of different styles had 0.1-0.7, drafts
# and their reference of the same style 0.7-0.87, two parts of one track 0.8-0.98.
CLOSE, FAR = 0.8, 0.65


def available():
    return (FOLDER / NAME).exists() and _runtime()


def _runtime():
    return importlib.util.find_spec("onnxruntime") is not None


def download():
    """Fetch the weights once, check them, and return their path."""
    target = FOLDER / NAME
    if target.exists():
        return target
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix="download-", dir=FOLDER)
    try:
        with (
            os.fdopen(handle, "wb") as file,
            urllib.request.urlopen(URL, timeout=60) as answer,
        ):
            shutil.copyfileobj(answer, file)
        with open(temporary, "rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != SHA256:
                raise ValueError("the downloaded model is damaged; try again")
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return target


def fingerprint(source, begin, end):
    """The style of the seconds from `begin` to `end` as a list of numbers."""
    import onnxruntime

    size = SECONDS * source.rate
    if source.length < size:
        return None
    last = max(begin, min(end, source.length / source.rate) - SECONDS)
    pictures = []
    for second in np.linspace(begin, last, WINDOWS):
        first = min(max(0, round(second * source.rate)), source.length - size)
        samples = source.read(first, first + size).mean(axis=0)
        pictures.append(_picture(_resample(samples)))
    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3
    session = onnxruntime.InferenceSession(
        str(FOLDER / NAME), options, providers=["CPUExecutionProvider"]
    )
    batch = np.array(pictures, np.float32)[:, None]
    marks = session.run(None, {session.get_inputs()[0].name: batch})[0]
    mean = _unit(_unit(marks).mean(axis=0))
    return [round(float(v), 4) for v in mean]


def compare(mine, theirs):
    value = round(float(np.dot(mine, theirs)), 2)
    if value >= CLOSE:
        meaning = "close in style"
    elif value >= FAR:
        meaning = "related, but not the same style"
    else:
        meaning = "another style"
    return {"similarity": value, "meaning": meaning}


def _unit(rows):
    return rows / np.linalg.norm(rows, axis=-1, keepdims=True)


def _resample(samples):
    """SECONDS of sound at the rate of the model."""
    count = SECONDS * RATE
    spectrum = np.fft.rfft(samples)
    return np.fft.irfft(spectrum, count) * count / len(samples)


def _picture(samples):
    """The log-mel spectrogram the model was trained on."""
    wide = np.pad(samples, FFT // 2, mode="reflect")
    window = np.hanning(FFT + 1)[:-1]
    frames = np.lib.stride_tricks.sliding_window_view(wide, FFT)[::HOP] * window
    power = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    return 10 * np.log10(np.maximum(power @ _mel().T, 1e-10))


def _mel():
    """Triangles on the Slaney mel scale: linear to 1 kHz, logarithmic above."""
    step = np.log(6.4) / 27

    def to_mel(hz):
        return hz * 3 / 200 if hz < 1000 else 15 + np.log(hz / 1000) / step

    mels = np.linspace(to_mel(RANGE[0]), to_mel(RANGE[1]), MELS + 2)
    edges = np.where(mels < 15, mels * 200 / 3, 1000 * np.exp(step * (mels - 15)))
    freqs = np.fft.rfftfreq(FFT, 1 / RATE)
    up = (freqs - edges[:-2, None]) / np.diff(edges)[:-1, None]
    down = (edges[2:, None] - freqs) / np.diff(edges)[1:, None]
    shapes = np.maximum(0, np.minimum(up, down))
    return shapes * 2 / (edges[2:] - edges[:-2])[:, None]
