"""Take a finished track apart by its sound: tempo, key, groove, low end, density, form
and balance. Used to learn from a reference track and to compare a recording with it.

Everything here is an estimate from the mixed sound, in 4/4 with one steady tempo.
Results say how sure they are. The groove, density and balance numbers come from one
part of the track, its loudest long section, because that is what people compare.
"""

import concurrent.futures
import contextlib
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from tonable import audio, separate, stems, style
from tonable.audio import AudioError

# What the slow split into parts gave, next to the taste profile. Numbers only.
FOLDER = Path("~/.tonable/studies").expanduser()
PARTS_FORMAT = 3  # raise it when the numbers in these files change
MAX_SECONDS = 900
KEPT = 16  # profiles in memory
DECODE_TIMEOUT = 120
HOP = 0.005  # seconds between the frames that carry rhythm
BLOCK = 2000  # frames computed at once
SLOTS = 16  # sixteenths in a bar
TEMPOS = (70, 180)
USUAL_TEMPO = 122  # half and double tempo look alike; the one nearer to this wins
STEADY = 0.45  # below this the beat grid is not trusted
MIN_BARS = 4  # the shortest section
SECTION_COST = 90.0  # higher: fewer, longer sections
FLOOR = -30.0  # dB; quieter than this counts as absent
LISTED = 12  # differences are few on purpose: fix the largest first
PICTURE = 2  # every n-th quick frame also keeps its fine bands and its spectrum
PUNCH = (50, 1500)  # Hz, where hits have their weight
NEAR = 17  # frames or bins: what lasts longer than this one way is not a hit
SAME = 2.0  # dB; blocks of 4 bars that differ less sound like the same block
RISE = 8.0  # dB the low end grows by when a drop begins

# Layers for rhythm. The low one needs a longer window than the others.
LAYERS = {
    "low 30-150 Hz": (30, 150),
    "mid 500-2000 Hz": (500, 2000),
    "high mid 2-6 kHz": (2000, 6000),
    "high 6-20 kHz": (6000, 20000),
}
LOW, MID, HIGH_MID, HIGH = LAYERS

NAMES = "C C# D D# E F F# G G# A A# B".split()
# Krumhansl and Kessler's key profiles.
MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


# --- files -------------------------------------------------------------------


@contextlib.contextmanager
def _uncompressed(path):
    """The path of a WAV or AIFF with the same sound. MP3, M4A, FLAC and others are
    decoded into a temporary file by afconvert (part of macOS) or ffmpeg."""
    path = os.path.abspath(os.path.expanduser(path))
    try:
        with open(path, "rb") as file:
            audio.Source(file)
        ready = True
    except AudioError:
        ready = False
    except OSError as err:
        raise AudioError(f"cannot read the audio file: {err}") from None
    if ready:
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="tonable-") as folder:
        out = os.path.join(folder, "decoded.wav")
        if tool := shutil.which("afconvert"):
            command = [tool, "-f", "WAVE", "-d", "LEI24", path, out]
        elif tool := shutil.which("ffmpeg"):
            command = [tool, "-v", "error", "-nostdin", "-i", path, "-vn"]
            command += ["-c:a", "pcm_s24le", out]
        else:
            raise AudioError("only WAV and AIFF can be read here: ffmpeg is missing")
        try:
            subprocess.run(
                command, check=True, capture_output=True, timeout=DECODE_TIMEOUT
            )
        except (OSError, subprocess.SubprocessError):
            raise AudioError("this file is not audio that can be decoded") from None
        yield out


_workers = concurrent.futures.ThreadPoolExecutor(2, "tonable-study")
_profiles = {}  # what was asked -> future; a reference is asked for many times


def begin(path, tempo=None, split=False):
    """`study` in the background, as a future. The same file is studied once."""
    path = os.path.abspath(os.path.expanduser(path))
    try:
        stat = os.stat(path)
    except (OSError, ValueError) as err:
        raise AudioError(f"cannot read the audio file: {err}") from None
    key = (path, tempo, split, stat.st_mtime_ns, stat.st_size)
    if key not in _profiles:
        while len(_profiles) >= KEPT:
            _profiles.pop(next(iter(_profiles)))
        _profiles[key] = _workers.submit(study, path, tempo, split)
    return _profiles[key]


def study(path, tempo=None, split=False):
    """The profile of one audio file. `tempo` replaces the estimate; `split` also
    studies drums, bass and the rest one by one. Names that start with an underscore
    are for this module, not for the reader."""
    with _uncompressed(path) as ready:
        try:
            with open(ready, "rb") as file:
                source = audio.Source(file)
                if source.length > MAX_SECONDS * source.rate:
                    raise AudioError(f"longer than {MAX_SECONDS // 60} minutes")
                if source.length < 8 * source.rate:
                    raise AudioError("less than 8 seconds of audio")
                quick = _quick(source)
                slow = _slow(source)
        except OSError as err:
            raise AudioError(f"cannot read the audio file: {err}") from None
        whole = audio.measure(ready)
        if whole["loudness_lufs"] is None:
            raise AudioError("the file is silent")
        out = _profile(quick, slow, whole, tempo)
        if style.available():
            with open(ready, "rb") as file:
                out["_style"] = _fingerprint(audio.Source(file), out)
        if split:
            out["parts"] = _split(ready, out.get("_grid"))
    return out


def _fingerprint(source, profile):
    grid = profile.get("_grid")
    first, last = 0.0, source.length / source.rate
    if grid:
        first = grid["begin"]
        last = first + grid["count"] * grid["bar"]
    try:
        return style.fingerprint(source, first, last)
    except Exception:  # an optional hint must not spoil the study
        return None


# --- parts -------------------------------------------------------------------


def _split(path, grid):
    """What drums, bass and the rest tell one by one. Splitting takes minutes, so the
    answer is kept on disk; the split audio itself is deleted."""
    with open(path, "rb") as file:
        digest = hashlib.file_digest(file, "sha256")
    digest.update(json.dumps([PARTS_FORMAT, grid]).encode())
    kept = FOLDER / f"{digest.hexdigest()[:32]}.json"
    with contextlib.suppress(OSError, ValueError):
        return json.loads(kept.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="tonable-") as folder:
        out = _study_parts(separate.split(path, folder), path, grid)
    with contextlib.suppress(OSError):  # it is only saved time
        FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
        kept.write_text(json.dumps(out), encoding="utf-8")
    return out


def _study_parts(files, path, grid):
    def samples(name):
        with open(name, "rb") as file:
            source = audio.Source(file)
            return source.read(0, source.length).mean(axis=0), source.rate

    whole, rate = samples(path)
    bass, part_rate = samples(files["bass"])
    if part_rate != rate:
        whole = np.interp(
            np.arange(len(bass)) / part_rate, np.arange(len(whole)) / rate, whole
        )
    rest = bass + samples(files["other"])[0]
    out = buzz_report(stems.buzz(rest, whole, part_rate))
    if not grid:
        return out
    begin, bar, count = grid["begin"], grid["bar"], grid["count"]
    out["bass_line"] = stems.bass_line(bass, part_rate, begin, bar, count)
    with open(files["drums"], "rb") as file:
        quick = _quick(audio.Source(file))
    out["drums"] = {}
    strength = {
        name: _strength(energy, quick["rate"], begin, bar, count)
        for name, energy in quick["layers"].items()
    }
    for name, drum in ((LOW, "kick"), (HIGH_MID, "clap_snare"), (HIGH, "hats")):
        clicks = strength[MID] if name == LOW else None
        out["drums"][drum] = _pattern(_loud_hits(strength[name], clicks), count)
    return out


def buzz_report(found, clock=None):
    """The worst place of stems.buzz, and a hint if it is as strong as what was heard
    as a fault."""
    if not found:
        return {"buzz_db": None}
    second, value = max(found, key=lambda entry: entry[1])
    out = {"buzz_db": value, "buzz_at": (clock or _clock)(second)}
    if value >= stems.BUZZ_LIMIT:
        out["buzz_hint"] = (
            "a flutter in the bass or low mids stands out here; listen for a farting "
            "or rattling sound. A bass playing alone can also cause this number"
        )
    return out


# --- spectra -----------------------------------------------------------------


def _frames(source, size, hop, channels=False):
    """Power spectra of Hann windows centered on every `hop` samples, in blocks.
    With `channels`: the complex spectra of each channel."""
    window = np.hanning(size + 1)[:-1]
    window /= np.sqrt((window**2).sum() * size / 2)
    count = source.length // hop
    for first in range(0, count, BLOCK):
        number = min(BLOCK, count - first)
        start = first * hop - size // 2
        samples = source.read(start, start + (number - 1) * hop + size)
        views = np.lib.stride_tricks.sliding_window_view(samples, size, axis=1)
        spectra = np.fft.rfft(views[:, ::hop] * window, axis=2)
        yield spectra if channels else (np.abs(spectra) ** 2).mean(axis=0)


def _size(rate, seconds):
    """Samples per window. The same time at every sample rate: a power of two would
    make the bins of a 48 kHz file wider and its numbers not comparable with 44.1 kHz.
    A multiple of 32 keeps the transform fast."""
    return 32 * round(rate * seconds / 32)


def _band(freqs, low, high):
    return (freqs >= low) & (freqs < high)


def _quick(source):
    """Energy of every layer, HOP seconds apart: enough detail for timing."""
    hop = round(source.rate * HOP)
    layers, fine, picture = {}, [], []
    for size, names in (
        (_size(source.rate, 0.0464), [LOW]),
        (_size(source.rate, 0.0232), [MID, HIGH_MID, HIGH]),
    ):
        freqs = np.fft.rfftfreq(size, 1 / source.rate)
        masks = np.array([_band(freqs, *LAYERS[name]) for name in names], float)
        rows = []
        for power in _frames(source, size, hop):
            rows.append(power @ masks.T)
            if LOW in names:
                some = power[::PICTURE]
                fine.append(some @ _fine_bands(freqs).T)
                # A few bins more than PUNCH: the edges need neighbors.
                top = np.searchsorted(freqs, PUNCH[1]) + NEAR
                picture.append(some[:, :top].astype(np.float32))
        layers |= zip(names, np.concatenate(rows).T, strict=True)
    return {
        "rate": source.rate / hop,
        "layers": layers,
        "fine": np.concatenate(fine),
        "picture": np.concatenate(picture),
        "width": source.rate / _size(source.rate, 0.0464),  # Hz per bin
    }


def _fine_bands(freqs):
    """Masks of 40 bands of equal musical width from 40 Hz to 16 kHz."""
    edges = np.geomspace(40, 16000, 41)
    masks = np.array(
        [_band(freqs, a, b) for a, b in zip(edges[:-1], edges[1:], strict=True)], float
    )
    for row, middle in zip(masks, np.sqrt(edges[:-1] * edges[1:]), strict=True):
        if not row.any():  # low bands are narrower than the bins
            row[np.abs(freqs - middle).argmin()] = 1
    return masks


def _slow(source):
    """Per long frame: loudness, band balance, sides, and the notes that sound."""
    size = _size(source.rate, 0.1858)
    hop = size // 2
    freqs = np.fft.rfftfreq(size, 1 / source.rate)
    weight = np.abs(audio._k_weighting(freqs, source.rate)) ** 2
    masks = np.array([_band(freqs, low, high) for _, low, high in audio.BANDS], float)
    tonal = np.flatnonzero(_band(freqs, 35, 2000))
    rows = {"energy": [], "middle": [], "sides": [], "pitches": []}
    for spectra in _frames(source, size, hop, channels=True):
        left, right = spectra[0], spectra[-1]
        middle = np.abs(left + right) ** 2 / 2
        sides = np.abs(left - right) ** 2 / 2
        both = middle + sides
        if len(spectra) == 1:
            # BS.1770 counts a mono file as one channel.
            rows["energy"].append(both @ weight / 2)
        else:
            rows["energy"].append(both @ weight)
        rows["middle"].append(middle @ masks.T)
        rows["sides"].append(sides @ masks.T)
        rows["pitches"].append(_pitches(both, tonal, freqs[1]))
    out = {name: np.concatenate(parts) for name, parts in rows.items()}
    return out | {"rate": source.rate / hop}


def _pitches(power, bins, width):
    """Amplitude at every tenth of a semitone from MIDI 24 to 96, from the peaks of
    each spectrum. Peaks are placed between the bins, so low notes are told apart."""
    logs = np.log(power + 1e-20)
    here = logs[:, bins]
    before, after = logs[:, bins - 1], logs[:, bins + 1]
    # Only clear peaks: louder than the neighborhood two bins away.
    around = np.maximum(logs[:, bins - 2], logs[:, bins + 2])
    frame, at = np.nonzero((here > before) & (here >= after) & (here > around + 1.5))
    a, b, c = before[frame, at], here[frame, at], after[frame, at]
    shift = 0.5 * (a - c) / (a - 2 * b + c)
    midi = 69 + 12 * np.log2((bins[at] + shift) * width / 440)
    place = np.round((midi - 24) * 10).astype(int)
    good = (place >= 0) & (place < 720)
    out = np.zeros((len(power), 720), np.float32)
    np.add.at(out, (frame[good], place[good]), np.exp(b[good] / 2))
    return out


# --- beat grid ---------------------------------------------------------------


def _onsets(energy, rate):
    """How suddenly the energy grows at each frame."""
    top = np.percentile(energy, 95)
    if top <= 0:
        return np.zeros(len(energy))
    # A log scale lets soft hits count, but not noise 35 dB under the loud ones.
    level = np.log10(energy / top + 10**-3.5)
    lag = max(1, round(0.02 * rate))
    rise = np.maximum(0, level[lag:] - level[:-lag])
    out = np.zeros(len(energy))
    out[lag // 2 : lag // 2 + len(rise)] = rise
    kernel = np.hanning(7)[1:-1]
    return np.convolve(out, kernel / kernel.sum(), "same")


def _tempo(onsets, rate):
    """(bpm, how steady the beat is 0-1, another likely bpm or None)."""
    signal = onsets - onsets.mean()
    size = 2 ** math.ceil(math.log2(2 * len(signal)))
    match = np.fft.irfft(np.abs(np.fft.rfft(signal, size)) ** 2, size)
    match = match[: len(signal)] / max(match[0], 1e-12)
    # Longer distances overlap less; make them comparable.
    match = match / (1 - np.arange(len(signal)) / len(signal)).clip(0.1)
    tempos = np.arange(TEMPOS[0], TEMPOS[1], 0.1)
    beat = 60 * rate / tempos
    lags = np.arange(len(signal))
    score = sum(np.interp(beat * n, lags, match) for n in (1, 2, 4, 8)) / 4
    usual = np.exp(-0.5 * (np.log2(tempos / USUAL_TEMPO) / 0.6) ** 2)
    left, found = score * usual, []
    for _ in range(4):
        at = int(left.argmax())
        if left[at] <= 0:
            break
        bpm = _refine(signal, rate, tempos[at])
        steady = _steadiness(onsets, rate, bpm)
        # Rhythms in threes also repeat at a wrong tempo, but no beat stays on it.
        found.append((float(left[at]) * (0.2 + steady), bpm, steady))
        left[np.abs(tempos / tempos[at] - 1) < 0.04] = 0
    if not found:
        return float(USUAL_TEMPO), 0.0, None
    found.sort(reverse=True)
    likely = len(found) > 1 and found[1][0] > 0.75 * found[0][0]
    return found[0][1], found[0][2], round(found[1][1]) if likely else None


def _refine(signal, rate, bpm):
    """The tempo near `bpm` at which the whole track stays on one grid."""
    times = np.arange(len(signal)) / rate
    for reach, step in ((1.0, 0.05), (0.06, 0.005)):
        tempos = np.arange(bpm - reach, bpm + reach + step / 2, step)
        scores = [
            sum(
                np.abs(signal @ np.exp(-2j * np.pi * times * tempo / 60 * n))
                for n in (1, 2, 4)
            )
            for tempo in tempos
        ]
        bpm = float(tempos[int(np.argmax(scores))])
    whole = round(bpm)
    return float(whole) if abs(bpm - whole) <= 0.02 else round(bpm, 2)


def _steadiness(onsets, rate, bpm):
    """0-1: how well the parts of the track agree on one grid."""
    times = np.arange(len(onsets)) / rate
    flat, best = onsets - onsets.mean(), 0.0
    # Beats, eighths and sixteenths: when one part has the kick and another only the
    # offbeat, they disagree about the beat but still share the finer grid.
    for n in (1, 2, 4):
        turn = flat * np.exp(-2j * np.pi * times * bpm / 60 * n)
        parts = np.array([part.sum() for part in np.array_split(turn, 12)])
        total = np.abs(parts).sum()
        agree = abs(parts.sum()) / total if total > 0 else 0.0
        # A track without beats has parts that agree by chance, but weakly.
        strong = np.abs(turn.sum()) / max(1e-12, onsets.sum())
        best = max(best, agree * min(1.0, strong / 0.1))
    return float(best)


def _first_beat(layers, rate, bpm):
    """(seconds from the start of the file to the first beat, is it clear)."""
    beat, places = 60 * rate / bpm, 96
    total = np.zeros(places)
    lag = max(1, round(0.02 * rate))
    for name in (LOW, MID, HIGH_MID):
        # Plain amplitude, not a log scale: a loud kick must beat a soft offbeat part
        # that starts from silence. Hats often mark the offbeat, so they do not vote.
        level = np.sqrt(layers[name])
        rise = np.maximum(0, level[lag:] - level[:-lag])
        at = (np.arange(len(rise)) + lag / 2) / beat % 1 * places
        fold = np.bincount(at.astype(int) % places, rise, places)
        if fold.sum() > 0:
            total += fold / fold.sum()
    kernel = np.hanning(9)
    smooth = np.convolve(np.tile(total, 3), kernel, "same")[places : 2 * places]
    best = int(smooth.argmax())
    other = np.roll(smooth, places // 2 - best)
    # The strongest place at least an eighth of a beat away from the chosen one.
    other[places // 2 - places // 8 : places // 2 + places // 8] = 0
    clear = other.max() < 0.8 * smooth[best]
    return (best + 0.5) / places * 60 / bpm, bool(clear)


def _downbeat(levels, claps):
    """(which of the first four beats starts a bar, is it clear). Parts enter and
    leave at bar lines, and claps sit on beats 2 and 4."""
    beats = levels.shape[1]
    change = np.zeros(beats)
    for at in range(4, beats - 4):
        before = levels[:, max(0, at - 8) : at].mean(axis=1)
        after = levels[:, at : at + 8].mean(axis=1)
        change[at] = ((after - before) ** 2).sum()
    peaks = [
        at for at in range(4, beats - 4) if change[at] == change[at - 3 : at + 4].max()
    ]
    peaks = sorted(peaks, key=lambda at: -change[at])[:12]
    score = np.zeros(4)
    for at in peaks:
        score[at % 4] += math.sqrt(change[at])
    score /= max(1e-9, score.sum())
    pairs = np.array([claps[first::2].mean() for first in (0, 1)])
    lean = (pairs[1] - pairs[0]) / max(1e-9, pairs.sum())
    score += 0.4 * lean * np.array([1, -1, 1, -1])
    order = np.argsort(-score)
    return int(order[0]), bool(score[order[0]] - score[order[1]] > 0.15)


# --- form --------------------------------------------------------------------


def _sections(levels):
    """[(first bar, end bar)]: the cheapest split of the bars (columns) into parts
    that stay the same inside."""
    bars = levels.shape[1]
    if bars < 2 * MIN_BARS:
        return [(0, bars)]
    sums = np.concatenate([np.zeros((len(levels), 1)), levels.cumsum(axis=1)], axis=1)
    squares = np.concatenate([[0], (levels**2).sum(axis=0).cumsum()])
    cost, back = np.full(bars + 1, np.inf), np.zeros(bars + 1, int)
    cost[0] = 0
    for end in range(MIN_BARS, bars + 1):
        starts = np.arange(0, end - MIN_BARS + 1)
        inside = squares[end] - squares[starts]
        spread = ((sums[:, [end]] - sums[:, starts]) ** 2).sum(axis=0)
        total = cost[starts] + inside - spread / (end - starts) + SECTION_COST
        best = int(total.argmin())
        cost[end], back[end] = total[best], starts[best]
    out, end = [], bars
    while end > 0:
        out.append((int(back[end]), end))
        end = int(back[end])
    return out[::-1]


def _full(parts, by_bar):
    """The sections where the low end plays and the layers together are near the top.
    Loudness alone does not tell: a kick under a limiter is as loud as a drop."""
    levels = np.array([by_bar[:, first:end].mean(axis=1) for first, end in parts])
    together = levels.mean(axis=1)
    lows = levels[:, list(LAYERS).index(LOW)]
    best = together[lows >= -4].max() if (lows >= -4).any() else together.max()
    full = [
        part
        for part, low, level in zip(parts, lows, together, strict=True)
        if level >= best - 2 and (low >= -4 or level == best)
    ]
    return full or [parts[int(together.argmax())]]


def _drops(parts, full, low, fine, rate, start, beat):
    """Where the low end comes back into a full section, and how much louder its first
    8 beats are than the beat before: silence there makes the entry hit."""
    power, out = fine.sum(axis=1), []
    for index, (first, end) in enumerate(parts):
        if not index or (first, end) not in full:
            continue
        # Sections are found by whole bars; a fill can move the entry a few bars.
        near = range(max(4, first * 4 - 8), min(len(low) - 8, first * 4 + 17))
        if not near:
            continue
        rise = [low[at : at + 4].mean() - low[at - 4 : at].mean() for at in near]
        at = near[int(np.argmax(rise))]
        before, after = (
            _per_slot(power, rate, start + a * beat, n * beat, 1)[0]
            for a, n in ((at - 1, 0.95), (at, 8))
        )
        lift = round(float(_decibels(after, max(before, after / 1e4))), 1)
        # At least two of: the low end returns, the section before was thinner, the
        # entry is louder than what comes just before it.
        signs = (max(rise) >= RISE, parts[index - 1] not in full, lift >= 3)
        if sum(map(bool, signs)) >= 2:
            place = {"at": _clock(start + at * beat), "bar": at // 4 + 1}
            out.append(place | {"lift_db": lift})
    return out


def _change(fine, rate, start, bar, bars, full):
    """How much the music changes from bar to bar and from block to block."""
    cells = np.array(
        [_per_slot(row, rate, start, bar / SLOTS, bars * SLOTS) for row in fine.T]
    )
    tops = np.percentile(cells, 95, axis=1, keepdims=True)
    cells = _decibels(cells + 1e-4 * tops + 1e-15).reshape(len(cells), bars, SLOTS)

    def apart(a, b):
        return float(np.abs(a - b).mean())

    # Each full bar against the most similar of the 8 bars before it.
    nearest = [
        min(apart(cells[:, i], cells[:, j]) for j in range(max(0, i - 8), i))
        for first, end in full
        for i in range(max(1, first), end)
    ]
    blocks = [cells[:, i : i + 4].mean(axis=1) for i in range(0, bars - 3, 4)]
    best, run = (0, 1), 0
    for i, block in enumerate(blocks[1:], 1):
        run = run if apart(block, blocks[i - 1]) < SAME else i
        best = max(best, (i - run + 1, -run))
    count, first = best[0], -best[1]
    if count < 2:
        count = first = 0
    return {
        # Below about 0.5 the bars are copies; the ear needs small changes.
        "bar_to_bar_db": round(float(np.median(nearest)), 1) if nearest else None,
        "longest_same_bars": count * 4,
        "same_from": _clock(start + first * 4 * bar) if count else None,
    }


def _main(sections, loudness):
    """The loudest section, where a longer one wins over a slightly louder one."""

    def value(section):
        first, end = section
        return loudness[first:end].mean() + 1.5 * min(1.0, (end - first) / 16)

    return max(sections, key=value)


# --- groove ------------------------------------------------------------------


def _hits(onsets, rate, start, bar, bars):
    """[(bar, sixteenth, distance from it in seconds)] of one layer."""
    first, last = round(start * rate), round((start + bars * bar) * rate)
    first, last = max(first - 8, 0), min(last, len(onsets))
    part = onsets[first:last]
    if len(part) < 3 or part.max() < 0.15:
        return []
    inner = np.flatnonzero((part[1:-1] > part[:-2]) & (part[1:-1] >= part[2:])) + 1
    reach = round(0.04 * rate)
    peaks = [i for i in inner if part[i] == part[max(0, i - reach) : i + reach].max()]
    limit = max(0.12, 0.3 * np.percentile(part[peaks], 90)) if peaks else 0
    step, out = bar / SLOTS, {}
    for i in peaks:
        if part[i] < limit:
            continue
        a, b, c = part[i - 1 : i + 2] if 0 < i < len(part) - 1 else (0, part[i], 0)
        bend = a - 2 * b + c
        exact = i + (0.5 * (a - c) / bend if bend else 0)
        time = (first + exact) / rate - start
        slot = round(time / step)
        if 0 <= slot < bars * SLOTS:
            # One hit per sixteenth: a deep note pulses faster than that.
            if slot not in out or part[i] > out[slot][0]:
                out[slot] = (part[i], time - slot * step)
    return [(s // SLOTS, s % SLOTS, late) for s, (_, late) in sorted(out.items())]


def _strength(energy, rate, start, bar, bars):
    """How much the sound jumps up at each sixteenth."""
    lag = max(1, round(0.02 * rate))
    level = np.sqrt(energy)
    rise = np.maximum(0, level[lag:] - level[:-lag])
    reach = round(0.03 * rate)
    places = (start + np.arange(bars * SLOTS) * bar / SLOTS) * rate - lag / 2
    return np.array(
        [
            rise[max(0, at - reach) : max(0, at + reach + 1)].max(initial=0)
            for at in np.round(places).astype(int)
        ]
    )


def _loud_hits(strength, clicks=None):
    """Like _hits, but only what is at least half as strong as the strong hits. In a
    split drum part the soft ones are mostly tails and leftovers of other parts.
    `clicks` is the strength in a higher layer: the tail of a kick can swell right
    after the hit, as loud as the hit itself, but it has no click."""
    hits = (strength > 0.5 * np.percentile(strength, 95)) & (strength > 0)
    if clicks is not None:
        dull = clicks < 0.3 * np.percentile(clicks, 95)
        hits[1:] &= ~(dull[1:] & hits[:-1])
    return [(int(i) // SLOTS, int(i) % SLOTS, 0.0) for i in np.flatnonzero(hits)]


def _pattern(hits, bars):
    """The hits as text: X in most bars, x in about half, a dot for rarely. Two bars
    when odd and even bars differ."""
    counts = np.zeros((2, SLOTS))
    for bar, slot, _ in hits:
        counts[bar % 2, slot] += 1
    share = counts / np.array([[max(1, (bars + 1) // 2)], [max(1, bars // 2)]])
    if bars < 4 or (np.abs(share[0] - share[1]) > 0.6).sum() == 0:
        share = counts.sum(axis=0, keepdims=True) / bars
    marks = [
        "".join("X" if s >= 0.75 else "x" if s >= 0.4 else "." for s in row)
        for row in share
    ]
    return " | ".join(
        " ".join(row[i : i + 4] for i in range(0, SLOTS, 4)) for row in marks
    )


def _swing(hits, step, bars):
    """MPC-style swing in percent (50 is straight), or None if no odd sixteenth of
    this layer returns in most bars."""
    counts = np.bincount([slot for _, slot, _ in hits], minlength=SLOTS)
    steady = counts >= max(4, 0.6 * bars)
    odd = np.array([late for _, s, late in hits if s % 2 and steady[s]])
    even = np.array([late for _, s, late in hits if not s % 2 and steady[s]])
    if not len(odd) or not len(even):
        return None
    # Hits spread over a wide range are not one groove.
    if np.subtract(*np.percentile(odd, [75, 25])) > 0.025:
        return None
    late = float(np.median(odd) - np.median(even))
    return round(50 + 50 * late / step, 1)


def _per_slot(energy, rate, start, step, count):
    """Mean energy in each of `count` sixteenths from `start`."""
    sums = np.concatenate([[0], np.cumsum(energy)])
    edges = np.round((start + step * np.arange(count + 1)) * rate).astype(int)
    edges = edges.clip(0, len(energy))
    return (sums[edges[1:]] - sums[edges[:-1]]) / np.maximum(1, np.diff(edges))


def _punch(picture, width):
    """dB: how much of the sound at 50-1500 Hz is hits. A hit is short and wide, a note
    is long and narrow, so each bin is compared with its neighbors in time and pitch."""
    if len(picture) < NEAR:
        return None
    size = np.sqrt(picture)
    around = [(NEAR // 2, NEAR // 2), (0, 0)]
    windows = np.lib.stride_tricks.sliding_window_view

    def median(padding, axis):
        wide = np.pad(size, padding, mode="symmetric")
        return np.median(windows(wide, NEAR, axis=axis), axis=-1)

    notes, hits = median(around, 0), median(around[::-1], 1)
    share = hits**2 / (hits**2 + notes**2 + 1e-20)
    inside = _band(np.arange(size.shape[1]) * width, *PUNCH)
    whole = float(picture[:, inside].sum())
    if whole <= 0:
        return None
    return round(float(_decibels((picture * share)[:, inside].sum(), whole)), 1)


# --- key ---------------------------------------------------------------------


def _key(pitches):
    """{"best", "sure"} from the notes of the whole track."""
    # Each frame counts the same, so a loud drop does not hide the rest.
    size = pitches.sum(axis=1, keepdims=True)
    total = (np.sqrt(pitches) / np.sqrt(np.maximum(size, 1e-9))).sum(axis=0)
    if total.sum() <= 0:
        return None
    # Tracks are not always tuned to 440 Hz: find the common shift first.
    turn = (total * np.exp(2j * np.pi * np.arange(720) / 10)).sum()
    shift = np.angle(turn) / (2 * np.pi) * 10
    semitone = np.round((np.arange(720) - shift) / 10).astype(int) % 12
    chroma = np.bincount(semitone, total, 12)
    scores = {}
    for name, profile in (("major", MAJOR), ("minor", MINOR)):
        for root in range(12):
            fit = np.corrcoef(np.roll(profile, root), chroma)[0, 1]
            scores[f"{NAMES[root]} {name}"] = float(np.nan_to_num(fit))
    best, second, *_ = sorted(scores, key=scores.get, reverse=True)
    lead = scores[best] - scores[second]
    sure = "low"
    if scores[best] > 0.6 and lead > 0.05:
        sure = "high" if scores[best] > 0.75 and lead > 0.12 else "medium"
    return {"best": best, "or": second, "sure": sure}


def _low_notes(pitches):
    """Strongest notes from D0 to D2 (C3 = 60; 37-147 Hz), with their share."""
    first, last = 15, 265  # tenths of a semitone above MIDI 24
    low = pitches[:, first:last].sum(axis=0)
    notes = {}
    for at, value in enumerate(low):
        midi = round(24 + (first + at) / 10)
        notes[midi] = notes.get(midi, 0) + float(value)
    total = sum(notes.values())
    if total <= 0:
        return []
    top = sorted(notes, key=notes.get, reverse=True)[:4]
    return [
        {"note": f"{NAMES[n % 12]}{n // 12 - 2}", "share": round(notes[n] / total, 2)}
        for n in top
        if notes[n] > 0.08 * total
    ]


def _by_beat(slow, frames, begin, beat):
    """The low notes in the first and in the second half of the beats. With a kick on
    every beat, the first are mostly the kick and the second mostly the bass."""
    at = np.arange(max(0, frames[0]), min(frames[1], len(slow["pitches"])))
    place = (at / slow["rate"] - begin) / beat % 1
    pitches = slow["pitches"][at[0] : at[-1] + 1]
    at_beat = (place > 0.05) & (place < 0.4)
    return {
        "on_beat": _low_notes(pitches[at_beat]),
        "between": _low_notes(pitches[(place > 0.55) & (place < 0.9)]),
    }


def _close_notes(notes):
    names = [(NAMES.index(n["note"].rstrip("-012")), n["share"]) for n in notes[:2]]
    return len(names) == 2 and (names[0][0] - names[1][0]) % 12 in (1, 11)


# --- the profile -------------------------------------------------------------


def _decibels(power, reference=1.0):
    return 10 * np.log10(np.maximum(power, 1e-20) / max(reference, 1e-20))


def _profile(quick, slow, whole, tempo):
    rate, layers = quick["rate"], quick["layers"]
    onsets = {name: _onsets(energy, rate) for name, energy in layers.items()}
    mixed = sum(row / row.mean() for row in onsets.values() if row.mean() > 0)
    out = {
        "seconds": whole["seconds"],
        "loudness_lufs": whole["loudness_lufs"],
        "true_peak_dbtp": whole["true_peak_dbtp"],
        "key": _key(slow["pitches"]),
        "unsure": [],
    }
    if np.ndim(mixed) == 0:
        raise AudioError("no change in the sound: nothing to study")
    if tempo:
        # The given number may be rounded; keep the grid on the recording.
        bpm, other = _refine(mixed - mixed.mean(), rate, tempo), None
        if abs(bpm - tempo) > 0.6:
            bpm = float(tempo)
        steady = _steadiness(mixed, rate, bpm)
    else:
        bpm, steady, other = _tempo(mixed, rate)
    out["tempo"] = {"bpm": bpm, "sure": "high" if steady > 0.7 else "medium"}
    if other:
        out["tempo"]["or"] = other
    if out["key"] and out["key"]["sure"] == "low":
        out["unsure"].append("key: too few clear notes, or two keys fit equally")
    if steady < STEADY:
        out["tempo"]["sure"] = "low"
        out["unsure"].append(
            "tempo: no steady beat was found, so groove, density and sections are "
            "left out; pass tempo if you know it"
        )
        first, end = 0, len(slow["energy"])
        return out | _sound(slow, first, end)

    beat = 60 / bpm
    start, clear = _first_beat(layers, rate, bpm)
    if not clear:
        out["unsure"].append(
            "beat: two places in the beat are almost equally strong, so patterns may "
            "be shifted by part of a beat"
        )
    beats = int((len(mixed) / rate - start) / beat)
    levels = np.array(
        [_per_slot(row, rate, start, beat, beats) for row in layers.values()]
    )
    # In the loudness of the beat's own layer, quiet parts bounded.
    tops = np.percentile(levels, 95, axis=1, keepdims=True)
    levels = np.maximum(_decibels(levels / np.maximum(tops, 1e-20)), FLOOR)
    claps = np.array(
        [
            onsets[HIGH_MID][max(0, i - 6) : i + 7].max()
            for i in np.round((start + beat * np.arange(beats)) * rate).astype(int)
        ]
    )
    if beats < 8 * MIN_BARS:
        raise AudioError(f"too short: {beats} beats, at least {8 * MIN_BARS} needed")
    down, clear = _downbeat(levels, claps)
    if not clear:
        out["unsure"].append(
            "bar lines: beat 1 is a guess, so patterns may be shifted by whole beats"
        )
    start += down * beat
    bar = 4 * beat
    if start > 0.9 * bar:
        # The file starts just after a bar line, for example with a cut first kick.
        start -= bar
    bars = int((len(mixed) / rate - start) / bar + 0.05)

    by_bar = np.array(
        [_per_slot(row, rate, start, bar, bars) for row in layers.values()]
    )
    tops = np.percentile(by_bar, 90, axis=1, keepdims=True)
    by_bar = np.maximum(_decibels(by_bar / np.maximum(tops, 1e-20)), FLOOR)
    loud = _per_slot(slow["energy"], slow["rate"], start, bar, bars)
    loudness = audio._lufs(loud)
    parts = _sections(by_bar)
    full = _full(parts, by_bar)
    fine, fine_rate = quick["fine"], rate / PICTURE
    out["form"] = _form(parts, full, loudness, bar)
    lows = _per_slot(layers[LOW], rate, start, beat, bars * 4)
    lows = np.maximum(_decibels(lows, np.percentile(lows, 95)), FLOOR)
    out["form"]["drops"] = _drops(parts, full, lows, fine, fine_rate, start, beat)
    out["change"] = _change(fine, fine_rate, start, bar, bars, full)
    out["sections"] = [
        _section(first, end, start, bar, by_bar, loud, onsets[LOW], rate)
        for first, end in parts
    ]
    first, end = _main(parts, np.maximum(loudness, -70))
    begin, count = start + first * bar, end - first
    out["studied"] = {"from_bar": first + 1, "bars": count, "at": _clock(begin)}
    if count < 8:
        out["unsure"].append("groove: read from fewer than 8 bars")
    out["_grid"] = {
        "begin": round(float(begin), 4),
        "bar": round(float(bar), 5),
        "count": count,
    }
    out |= _groove(layers, onsets, rate, begin, bar, count)
    if out["low_end_16ths_db"][0] <= -8:
        out["unsure"].append(
            "beat: the low end is weak on beat 1; the rhythm avoids it, or the grid is "
            "shifted"
        )
    if out["density"][LOW]["filled"] >= 0.95:
        out["unsure"].append(
            "low hits: the low end hardly ever stops, so its pulsing can count as hits"
        )
    frames = [max(0, round(t * fine_rate)) for t in (begin, begin + count * bar)]
    out["punch_db"] = _punch(quick["picture"][slice(*frames)], quick["width"])
    frames = [round(t * slow["rate"]) for t in (begin, begin + count * bar)]
    out |= _sound(slow, *frames)
    out["low_notes_by_beat"] = _by_beat(slow, frames, begin, beat)
    if _close_notes(out["low_notes"]):
        out["unsure"].append(
            "low notes: kick and bass overlap, a note can be a semitone off"
        )
    return out


def _section(first, end, start, bar, by_bar, loud, low_onsets, rate):
    hits = _hits(low_onsets, rate, start + first * bar, bar, end - first)
    on_beat = sum(1 for _, slot, _ in hits if slot % 4 == 0) / (4 * (end - first))
    levels = by_bar[:, first:end].mean(axis=1)
    return {
        "from_bar": first + 1,
        "bars": end - first,
        "at": _clock(start + first * bar),
        "lufs": round(float(audio._lufs(loud[first:end].mean())), 1),
        "low_hits_on_beats": round(on_beat, 2),
        # Against the loud bars of the same layer; -30 means it is not there.
        "layers_db": {
            name: round(float(value))
            for name, value in zip(
                ("low", "mid", "high_mid", "high"), levels, strict=True
            )
        },
    }


def _form(parts, full, loudness, bar):
    """How the energy is spread over time."""
    levels = [float(loudness[first:end].mean()) for first, end in parts]
    top = max(levels)
    inside = [
        level
        for (first, _), level in zip(parts, levels, strict=True)
        if full[0][0] < first < full[-1][0]
    ]
    return {
        "seconds_to_first_full_section": round(full[0][0] * bar),
        "full_share": round(sum(end - first for first, end in full) / parts[-1][1], 2),
        "break_drop_db": round(top - min(inside), 1) if inside else 0.0,
    }


def _clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def _groove(layers, onsets, rate, begin, bar, count):
    step, groove, density = bar / SLOTS, {}, {}
    hits = {
        name: _hits(row, rate, begin, bar, count) if layers[name].max() > 0 else []
        for name, row in onsets.items()
    }
    for name in LAYERS:
        energy = _per_slot(layers[name], rate, begin, step, count * SLOTS)
        top = np.percentile(energy, 95)
        between = sum(1 for _, slot, _ in hits[name] if slot % 4)
        groove[name] = _pattern(hits[name], count)
        density[name] = {
            "hits_per_bar": round(len(hits[name]) / count, 1),
            "off_beat_share": round(between / max(1, len(hits[name])), 2),
            # Sixteenths where the layer is within 10 dB of its loud moments.
            "filled": round(float((energy > top / 10).mean()), 2) if top > 0 else 0.0,
        }
    slots = _per_slot(layers[LOW], rate, begin, step, count * SLOTS)
    fold = slots.reshape(count, SLOTS).mean(axis=0)
    swings = (_swing(hits[name], step, count) for name in (HIGH, HIGH_MID, MID))
    swing = next((value for value in swings if value is not None), None)
    return {
        "groove": groove,
        "swing_percent": swing,
        "density": density,
        "low_end_16ths_db": [round(float(v)) for v in _decibels(fold, fold.max())],
        "mid_dip_after_beat_db": _dip(layers[MID], rate, begin, bar / 4, count * 4),
    }


def _dip(energy, rate, begin, beat, beats):
    """How much quieter the mid is just after the beat than before the next one."""
    parts = _per_slot(energy, rate, begin, beat / 8, beats * 8).reshape(beats, 8)
    parts = np.median(parts, axis=0)
    if parts.max() <= 0:
        return None
    return round(float(_decibels(parts[5:].mean(), parts[1:4].min())), 1)


def _sound(slow, first, end):
    middle = slow["middle"][first:end].sum(axis=0)
    sides = slow["sides"][first:end].sum(axis=0)
    both = middle + sides
    names = [name for name, _, _ in audio.BANDS]
    energy = slow["energy"][first:end]
    return {
        "loudness_there_lufs": round(float(audio._lufs(energy.mean())), 1),
        "bands_db": {
            name: round(float(value), 1)
            for name, value in zip(names, _decibels(both, both.sum()), strict=True)
        },
        # Sides against the middle: -30 or less is mono, 0 is very wide.
        "width_db": {
            name: round(max(-40.0, float(_decibels(s, m))), 1)
            for name, s, m in zip(names, sides, middle, strict=True)
        },
        "low_notes": _low_notes(slow["pitches"][first:end]),
    }


# --- comparison --------------------------------------------------------------

BAND_ADVICE = {
    "sub 20-60 Hz": (
        "raise or lengthen the sub: a deeper bass note, a longer kick tail",
        "shorten the kick tail or bass notes, or lower the bass; the sub eats headroom",
    ),
    "bass 60-160 Hz": (
        "raise the kick body or the bass, or add harmonics to the sub with Saturator",
        "lower the bass or the kick body; it covers the parts above it",
    ),
    "low mid 160-500 Hz": (
        "give the bass more harmonics or add a part here (tom, stab, low vocal)",
        "cut 200-400 Hz on the parts that only pass through here",
    ),
    "mid 500-2000 Hz": (
        "something must play here most of the time: a stab, percussion (tom, conga, "
        "rim), a chopped vocal, or a dirtier bass",
        "take out or lower a chord or lead part; leave room for one idea",
    ),
    "high mid 2-6 kHz": (
        "raise the clap or snare, add bite to a stab, open the filter",
        "lower or darken claps, leads and noise; this range tires the ear",
    ),
    "high 6-20 kHz": (
        "raise hats or add a shaker or a ride",
        "lower hats or use darker samples",
    ),
}


def compare(yours, reference):
    """What differs most, the largest first, as {"what", "reference", "yours", "try"}.
    Each limit is about the smallest difference one would hear or that the estimate can
    tell; they were chosen for Tonable, not taken from a source."""
    found = []

    def add(what, mine, theirs, limit, more, less):
        """`more` is the advice when the reference has more of it."""
        if mine is None or theirs is None:
            return
        size = abs(theirs - mine) / limit
        if size >= 1:
            row = {"what": what, "reference": theirs, "yours": mine}
            found.append((size, row | {"try": more if theirs > mine else less}))

    add(
        "loudness of the studied part, LUFS",
        yours["loudness_there_lufs"],
        reference["loudness_there_lufs"],
        1.5,
        "fix balance and density first; then more Limiter or saturation on the Main",
        "less limiting on the Main: the hits get more punch",
    )
    for name, (more, less) in BAND_ADVICE.items():
        add(
            f"share of {name}, dB",
            yours["bands_db"][name],
            reference["bands_db"][name],
            2.5,
            more,
            less,
        )
        if name not in ("sub 20-60 Hz", "bass 60-160 Hz"):
            add(
                f"width of {name}, dB (sides against middle)",
                yours["width_db"][name],
                reference["width_db"][name],
                4,
                "spread parts here: pan layers, stereo reverb or delay, Utility width",
                "bring the main part here back to the center",
            )
    mine, theirs = ((p.get("parts") or {}).get("buzz_db") for p in (yours, reference))
    if mine is not None and theirs is not None and mine > theirs:
        add(
            "buzz in the bass and low mids, dB against the mix there",
            mine,
            theirs,
            3,
            "",
            "less drive on the bass, a more open filter; listen at buzz_at",
        )
    if "groove" not in yours or "groove" not in reference:
        return _largest(found)

    mine, theirs = yours["tempo"]["bpm"], reference["tempo"]["bpm"]
    for name in LAYERS:
        a, b = yours["density"][name], reference["density"][name]
        # Per second, so a track counted at half tempo is not twice as dense.
        add(
            f"hits per second, {name}",
            round(a["hits_per_bar"] * mine / 240, 1),
            round(b["hits_per_bar"] * theirs / 240, 1),
            1.3,
            "add hits between the ones you have; see groove for where",
            "remove hits: fewer, stronger ones",
        )
        add(
            f"share of time filled, {name}",
            a["filled"],
            b["filled"],
            0.2,
            "longer notes, tails or a quiet layer in the gaps",
            "shorter notes and real gaps between them",
        )
    # Places in the beat mean the same only when the beat has about the same length.
    if 0.8 < mine / theirs < 1.25:
        add(
            "swing, percent",
            yours["swing_percent"],
            reference["swing_percent"],
            2.5,
            "delay the odd sixteenths: a groove from the pool, on hats and percussion",
            "put the odd sixteenths closer to the grid",
        )
        add(
            "share of low hits off the beat",
            yours["density"][LOW]["off_beat_share"],
            reference["density"][LOW]["off_beat_share"],
            0.2,
            "move bass notes off the beat; see groove, low",
            "let more bass notes land on the beat; see groove, low",
        )
        add(
            "low end between the beats, dB against its loudest sixteenth",
            _between(yours),
            _between(reference),
            5,
            "hold the bass longer between kicks or duck it less",
            "leave more silence between kick and bass, or duck the bass deeper",
        )
        add(
            "mid just after the beat against before the next one, dB",
            yours["mid_dip_after_beat_db"],
            reference["mid_dip_after_beat_db"],
            3,
            "duck pads, stabs or the music group from the kick (sidechain), or put "
            "more of it on the offbeat",
            "duck the mid less, or put more of it on the beat",
        )
    add(
        "punch: share of hits in 50-1500 Hz, dB",
        yours["punch_db"],
        reference["punch_db"],
        1.0,
        "shorter bass and stabs around the kick, deeper sidechain, less limiting, a "
        "kick with a clearer attack",
        "it hits harder than the reference; keep it if the user likes that",
    )
    add(
        "difference between neighboring bars, dB",
        yours["change"]["bar_to_bar_db"],
        reference["change"]["bar_to_bar_db"],
        0.6,
        "bars are close to copies: vary velocity, filter, hits and fills",
        "fewer changes from bar to bar; let the loop settle",
    )
    add(
        "longest stretch without a change, bars",
        yours["change"]["longest_same_bars"],
        reference["change"]["longest_same_bars"],
        8,
        "the reference stays on one loop longer; keep yours unless it feels busy",
        "add, remove or change a part at least every 8-16 bars; see change, same_from",
    )
    lifts = [
        min((d["lift_db"] for d in p["form"]["drops"]), default=None)
        for p in (yours, reference)
    ]
    add(
        "weakest drop entry: first 8 beats against the beat before, dB",
        *lifts,
        3,
        "leave the last beat before the drop almost empty and bring kick and bass in "
        "together",
        "the gap before the drop can be smaller",
    )
    form, other = yours["form"], reference["form"]
    add(
        "seconds to the first full section",
        form["seconds_to_first_full_section"],
        other["seconds_to_first_full_section"],
        15,
        "a longer intro that adds one layer at a time",
        "reach the main part sooner",
    )
    add(
        "share of the track at full energy",
        form["full_share"],
        other["full_share"],
        0.2,
        "shorter breaks, or a break that keeps the drums",
        "longer intro, breaks or outro",
    )
    add(
        "how far the quietest break falls, dB",
        form["break_drop_db"],
        other["break_drop_db"],
        4,
        "take more out in the break, so the return hits harder",
        "keep a part of the drums or bass in the break",
    )
    rows = _largest(found)
    if abs(mine - theirs) > 2:
        # Last, whatever its size: the tempo is a choice, not a fault.
        rows.append(
            {
                "what": "tempo, BPM",
                "reference": theirs,
                "yours": mine,
                "try": "keep yours unless the user wants another style; patterns of "
                "tracks far apart in tempo should not be copied",
            }
        )
    return rows


def _between(profile):
    rest = [v for i, v in enumerate(profile["low_end_16ths_db"]) if i % 4]
    return round(float(np.median(rest)), 1)


def _largest(found):
    found.sort(key=lambda entry: -entry[0])
    return [row for _, row in found[:LISTED]]
