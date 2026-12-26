"""Made-up tracks with a known tempo, groove, key and form, for the sound tests."""

import numpy as np

RATE = 44100


def _place(track, sound, second, level=1.0):
    first = round(second * RATE)
    if 0 <= first < len(track):
        end = min(len(track), first + len(sound))
        track[first:end] += level * sound[: end - first]


def _times(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def kick():
    t = _times(0.25)
    sweep = 2 * np.pi * (50 * t + 150 * 0.03 * (1 - np.exp(-t / 0.03)))
    body = np.sin(sweep) * np.exp(-t / 0.09)
    click = np.random.default_rng(1).normal(size=len(t)) * np.exp(-t / 0.003)
    return body + 0.3 * click


def noise(seconds, low, high, seed=2):
    """A burst of noise between two frequencies: a clap, a hat, a shaker."""
    t = _times(4 * seconds)
    spectrum = np.fft.rfft(np.random.default_rng(seed).normal(size=len(t)))
    freqs = np.fft.rfftfreq(len(t), 1 / RATE)
    spectrum[(freqs < low) | (freqs > high)] = 0
    burst = np.fft.irfft(spectrum, len(t)) * np.exp(-t / seconds)
    return burst / np.abs(burst).max()


def tone(midi, seconds, harmonics=4):
    t = _times(seconds)
    freq = 440 * 2 ** ((midi - 69) / 12)
    wave = sum(np.sin(2 * np.pi * freq * n * t) / n for n in range(1, harmonics + 1))
    edge = np.minimum(1, np.minimum(t, t[-1] - t) / 0.005)
    return wave * edge


def track(
    form,
    bpm=126,
    swing=50,
    kicks=(0, 4, 8, 12),
    claps=(4, 12),
    hats=(2, 6, 10, 14),
    shaker=(),
    bass=((2, 33), (6, 33), (10, 33), (14, 36)),
    chord=(57, 60, 64),
    chords=(0,),
    start=0.0,
    wide=0.0,
):
    """(left, right). `form` is [(bars, layers)], layers from "kchsbm": kick, clap,
    hat, shaker, bass and mid chord. Positions are sixteenths."""
    step = 15 / bpm
    bars = sum(count for count, _ in form)
    middle = np.zeros(round((start + bars * 16 * step + 0.3) * RATE))
    side = np.zeros(len(middle))
    sounds = {
        "k": [(s, kick(), 0.6) for s in kicks],
        "c": [(s, noise(0.05, 900, 5000), 0.3) for s in claps],
        "h": [(s, noise(0.03, 7000, 16000), 0.2) for s in hats],
        "s": [(s, noise(0.012, 7000, 16000, 5), 0.12) for s in shaker],
        "b": [(s, tone(note, 1.6 * step), 0.3) for s, note in bass],
        "m": [(s, sum(tone(n, 3 * step) for n in chord), 0.05) for s in chords],
    }
    bar = 0
    for count, layers in form:
        for index in range(bar, bar + count):
            for layer in layers:
                for slot, sound, level in sounds[layer]:
                    late = slot % 2 * (swing - 50) / 50 * step
                    second = start + (index * 16 + slot) * step + late
                    _place(middle, sound, second, level)
                    if layer in "m":
                        _place(side, sound[::-1], second, level * wide)
        bar += count
    return 0.5 * (middle + side), 0.5 * (middle - side)
