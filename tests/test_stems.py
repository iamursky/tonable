"""Parts of a track one by one, and the optional models around them."""

import numpy as np
import pytest
import sounds

from tonable import separate, stems, style
from tonable.audio import AudioError

RATE = sounds.RATE


def times(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def test_buzz_is_a_fast_flutter_not_a_steady_or_slow_sound():
    t = times(20)
    steady = np.sin(2 * np.pi * 220 * t)
    fast = steady * (1 + 0.9 * np.sin(2 * np.pi * 60 * t))
    slow = steady * (1 + 0.9 * np.sin(2 * np.pi * 4 * t))
    levels = [max(v for _, v in stems.buzz(x, x, RATE)) for x in (steady, fast, slow)]
    assert levels[1] > stems.BUZZ_LIMIT
    assert levels[0] < -30 and levels[2] < -30


def test_buzz_tells_where_it_is_and_skips_silence():
    t = times(30)
    part = np.sin(2 * np.pi * 220 * t)
    part[10 * RATE : 20 * RATE] *= 1 + 0.9 * np.sin(2 * np.pi * 60 * t[: 10 * RATE])
    part[20 * RATE :] = 0
    found = stems.buzz(part, part, RATE)
    assert [second for second, _ in found] == [0, 10]
    assert max(found, key=lambda entry: entry[1])[0] == 10


def bass(notes, bars, step):
    out = np.zeros(round((bars * 16 * step + 0.1) * RATE))
    for bar in range(bars):
        for slot, note in notes[bar % len(notes)]:
            sound = sounds.tone(note, 0.95 * step, harmonics=8)
            first = round((bar * 16 + slot) * step * RATE)
            out[first : first + len(sound)] += sound
    return out


def test_bass_line_finds_notes_and_the_length_of_the_loop():
    step = 15 / 134
    loop = [[(2, 30), (3, 30), (6, 33), (15, 42)], [(2, 30), (6, 28), (10, 40)]]
    found = stems.bass_line(bass(loop, 16, step), RATE, 0.0, 16 * step, 16)
    assert (found["bars"], found["follow"]) == (2, 1.0)
    first, second = (row.split() for row in found["line"])
    assert {i: n for i, n in enumerate(first) if n != "."} == {
        2: "F#0",
        3: "F#0",
        6: "A0",
        15: "F#1",
    }
    assert {i: n for i, n in enumerate(second) if n != "."} == {
        2: "F#0",
        6: "E0",
        10: "E1",
    }


def test_no_bass_line_is_better_than_a_wrong_one():
    noise = np.random.default_rng(1).normal(size=RATE * 30)
    found = stems.bass_line(noise, RATE, 0.0, 1.8, 16)
    assert found["line"] is None and found["follow"] < stems.CLEAR
    assert stems.bass_line(np.zeros(RATE * 30), RATE, 0.0, 1.8, 16) is None


def test_split_needs_the_extra(monkeypatch, tmp_path):
    monkeypatch.setattr(separate, "available", lambda: False)
    with pytest.raises(AudioError, match="models"):
        separate.split("x.wav", str(tmp_path))


def test_split_reports_the_last_line_of_the_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(separate, "available", lambda: True)
    monkeypatch.setattr(separate, "MODEL", "none")
    with pytest.raises(AudioError, match="could not be split: .+"):
        separate.split(str(tmp_path / "missing.wav"), str(tmp_path))


def test_style_scale_and_picture():
    assert style.compare([1.0, 0.0], [1.0, 0.0])["meaning"] == "close in style"
    assert style.compare([1.0, 0.0], [0.0, 1.0])["meaning"] == "another style"
    tone = np.sin(2 * np.pi * 1000 * times(style.SECONDS))
    picture = style._picture(style._resample(tone))
    assert picture.shape == (1001, 64)
    centers = np.argmax(style._mel(), axis=1) * style.RATE / style.FFT
    assert centers[picture[500].argmax()] == pytest.approx(1000, abs=60)


def test_a_damaged_download_is_not_kept(monkeypatch, tmp_path):
    bad = tmp_path / "bad.onnx"
    bad.write_bytes(b"not a model")
    monkeypatch.setattr(style, "URL", bad.as_uri())
    with pytest.raises(ValueError, match="damaged"):
        style.download()
    assert list(style.FOLDER.iterdir()) == []
    monkeypatch.setattr(
        style, "SHA256", __import__("hashlib").sha256(b"not a model").hexdigest()
    )
    assert style.download().read_bytes() == b"not a model"
