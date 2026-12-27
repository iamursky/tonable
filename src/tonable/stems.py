"""What one part of a track (drums, bass, the rest) tells that the mixed sound hides:
the bass line, the drum pattern and buzz.

A part comes from a track recorded alone or from separate.py. Everything works on
samples in memory: arrays of mono floats, `rate` per second, on the grid of study.py.
"""

import numpy as np

NAMES = "C C# D D# E F F# G G# A A# B".split()
SLOTS = 16  # sixteenths in a bar
CLEAR = 0.6  # below this share the bass line is not told
BASS_NOTES = np.arange(24, 60)  # MIDI
BASS_SILENCE = 0.03  # of the loud sixteenths' energy
LOOPS = (1, 2, 4)  # bars
LONGER = 0.05  # a longer loop must explain this much more of the sixteenths

# Buzz: a flutter of 25-150 times a second in the body of a sound. The worst 10 seconds
# of the three drafts one listener called "farting" had -9.0, -7.7 and -4.5 dB; six
# finished tracks had -14 to -9.1. The two almost touch, so this is a hint where to
# listen, not a fault. A bass that plays alone also gets a high number.
BUZZ_BAND = (100, 600)  # Hz
BUZZ_SPEED = (25, 150)  # Hz
BUZZ_LIMIT = -9.0  # dB
BUZZ_SECONDS = 10


# --- buzz --------------------------------------------------------------------


def buzz(part, whole, rate):
    """[(second, dB)] every BUZZ_SECONDS: how strong the flutter of `part` is against
    everything that sounds in the same range. Quiet places are left out."""
    length = min(len(part), len(whole))
    size = min(BUZZ_SECONDS * rate, length)
    count = length // size if size >= rate else 0
    out, loud = [], _band_power(whole, rate)
    for i in range(count):
        here = slice(i * size, (i + 1) * size)
        power = _band_power(whole[here], rate)
        if power > loud / 100 and power > 1e-9:
            flutter = _flutter(part[here], rate)
            out.append((i * BUZZ_SECONDS, _db(flutter / power)))
    return out


def _spectrum(samples, rate):
    freqs = np.fft.rfftfreq(len(samples), 1 / rate)
    low, high = BUZZ_BAND
    # Soft edges, like a fourth-order filter used in both directions.
    with np.errstate(divide="ignore"):
        gain = (
            1 / (1 + (low / np.maximum(freqs, 1e-9)) ** 8) / (1 + (freqs / high) ** 8)
        )
    return np.fft.rfft(samples) * gain


def _band_power(samples, rate):
    if not len(samples):
        return 0.0
    return float(2 * (np.abs(_spectrum(samples, rate)) ** 2).sum() / len(samples) ** 2)


def _flutter(samples, rate):
    spectrum = _spectrum(samples, rate)
    # The size of the analytic signal is the outline of the sound.
    both = np.zeros(len(samples), complex)
    both[: len(spectrum)] = 2 * spectrum
    step = max(1, rate // 1100)
    outline = np.abs(np.fft.ifft(both))
    outline = outline[: len(outline) // step * step].reshape(-1, step).mean(axis=1)
    power = np.abs(np.fft.rfft(outline - outline.mean())) ** 2
    speed = np.fft.rfftfreq(len(outline), step / rate)
    inside = (speed > BUZZ_SPEED[0]) & (speed < BUZZ_SPEED[1])
    return float(power[inside].sum()) / len(outline) ** 2


def _db(ratio):
    return round(float(10 * np.log10(max(ratio, 1e-8))), 1)


# --- bass line ---------------------------------------------------------------


def bass_line(samples, rate, start, bar, bars):
    """The bass note of each sixteenth, as the shortest loop that most bars follow.
    One note at a time: the deepest one whose overtones fit best."""
    step = bar / SLOTS
    notes = np.full((bars, SLOTS), -1)
    power = np.zeros((bars, SLOTS))
    size = 2 ** int(np.ceil(np.log2(rate * 0.7)))
    freqs = 440 * 2 ** ((BASS_NOTES - 69) / 12)
    overtones = np.arange(1, 7)
    bins = np.round(freqs[:, None] * overtones * size / rate).astype(int)
    weights = 1 / np.sqrt(overtones)
    for i in range(bars * SLOTS):
        # The edges of a note are left out: they carry the click and the last tail.
        first, last = (round((start + (i + e) * step) * rate) for e in (0.1, 0.85))
        piece = samples[max(0, first) : max(0, last)]
        if len(piece) < 64:
            continue
        spectrum = np.abs(np.fft.rfft(piece * np.hanning(len(piece)), size))
        place = divmod(i, SLOTS)
        notes[place] = BASS_NOTES[(spectrum[bins] @ weights).argmax()]
        low = spectrum[: bins.max() + 1]
        power[place] = (low**2).sum() / len(piece)
    if power.max() <= 0:
        return None
    notes[power < BASS_SILENCE * np.percentile(power, 95)] = -1
    kept = {"follow": -1.0}
    for loop in LOOPS:
        # With fewer repeats, chance alone would look like agreement.
        if loop > 1 and loop * 4 > bars:
            break
        best = np.array(
            [[_common(notes[b::loop, s]) for s in range(SLOTS)] for b in range(loop)]
        )
        follow = float(
            np.mean([notes[b] == best[b % loop] for b in range(bars)], dtype=float)
        )
        found = {"bars": loop, "follow": round(follow, 2)}
        found["line"] = [" ".join(map(_name, row)) for row in best]
        if follow > kept["follow"] + LONGER:
            kept = found
    if kept["follow"] < CLEAR:
        return {"follow": kept["follow"], "line": None}
    return kept


def _common(values):
    names, counts = np.unique(values, return_counts=True)
    return int(names[counts.argmax()])


def _name(note):
    return "." if note < 0 else f"{NAMES[note % 12]}{note // 12 - 2}"
