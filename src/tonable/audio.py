"""Measure an audio file: loudness, true peak, frequency balance and stereo.

Loudness follows ITU-R BS.1770-4 (K-weighting, 400 ms blocks, two gates). The file is
read in chunks, so length does not matter for memory.
"""

import struct

import numpy as np

STEP = 0.1  # seconds; four steps make one 400 ms loudness block
CHUNK_STEPS = 100
LEAD = 1.0  # seconds before each chunk, so the filters settle
TAIL = 0.1
SILENCE = -70.0  # LUFS, the absolute gate of BS.1770

BANDS = (
    ("sub 20-60 Hz", 20, 60),
    ("bass 60-160 Hz", 60, 160),
    ("low mid 160-500 Hz", 160, 500),
    ("mid 500-2000 Hz", 500, 2000),
    ("high mid 2-6 kHz", 2000, 6000),
    ("high 6-20 kHz", 6000, 20000),
)
LOW_END = 120  # Hz


class AudioError(Exception):
    pass


class Source:
    """Samples of an uncompressed WAV or AIFF file, as floats, by position."""

    def __init__(self, file):
        self._file = file
        head = file.read(12)
        if head[:4] in (b"RIFF", b"RF64") and head[8:] == b"WAVE":
            self._read_wav()
        elif head[:4] == b"FORM" and head[8:] in (b"AIFF", b"AIFC"):
            self._read_aiff()
        else:
            raise AudioError("not an uncompressed WAV or AIFF file")
        if self._type not in ("i2", "i3", "i4", "f4") or not 1 <= self.channels <= 2:
            raise AudioError(
                "only mono or stereo PCM of 16, 24 or 32 bits is supported"
            )
        # A file whose header was not closed properly says 0 or too much.
        file.seek(0, 2)
        rest = file.tell() - self._start
        size = min(self._size, rest) if self._size else rest
        self.length = size // self._frame

    @property
    def _frame(self):
        return self.channels * int(self._type[1])

    def _chunks(self, order):
        while len(head := self._file.read(8)) == 8:
            name, size = struct.unpack(order + "4sI", head)
            start = self._file.tell()
            yield name, size, start
            self._file.seek(start + size + size % 2)

    def _read_wav(self):
        self._order, self._type = "<", None
        for name, size, start in self._chunks("<"):
            if name == b"fmt ":
                fields = self._file.read(min(size, 40))
                code, self.channels, self.rate, _, _, bits = struct.unpack(
                    "<HHIIHH", fields[:16]
                )
                if code == 0xFFFE and len(fields) >= 26:
                    code = struct.unpack("<H", fields[24:26])[0]
                self._type = {1: "i", 3: "f"}.get(code, "?") + str(bits // 8)
            elif name == b"data" and self._type:
                self._start = start
                self._size = 0 if size == 0xFFFFFFFF else size
                return
        raise AudioError("the WAV file has no audio data")

    def _read_aiff(self):
        self._order, self._type, self._start = ">", None, None
        for name, size, start in self._chunks(">"):
            if name == b"COMM":
                fields = self._file.read(min(size, 22))
                self.channels, _, bits = struct.unpack(">hIh", fields[:8])
                exponent, mantissa = struct.unpack(">HQ", fields[8:18])
                self.rate = round(mantissa * 2.0 ** (exponent - 16383 - 63))
                code = fields[18:22]
                if code == b"sowt":
                    self._order = "<"
                elif code not in (b"", b"NONE", b"fl32", b"FL32"):
                    raise AudioError("the AIFF file is compressed")
                kind = "f" if code.lower() == b"fl32" else "i"
                self._type = kind + str((bits + 7) // 8)
            elif name == b"SSND":
                self._start = start + 8 + struct.unpack(">I", self._file.read(4))[0]
                self._size = max(0, size - 8)
        if self._type is None or self._start is None:
            raise AudioError("the AIFF file has no audio data")

    def read(self, first, last):
        """Samples first..last as an array (channels, samples); zeros outside."""
        out = np.zeros((self.channels, last - first))
        a, b = max(first, 0), min(last, self.length)
        if b <= a:
            return out
        self._file.seek(self._start + a * self._frame)
        raw = self._file.read((b - a) * self._frame)
        if self._type == "i3":
            # Put the three bytes on top of a 32-bit number.
            wide = np.zeros((len(raw) // 3, 4), np.uint8)
            at = slice(1, 4) if self._order == "<" else slice(0, 3)
            wide[:, at] = np.frombuffer(raw, np.uint8).reshape(-1, 3)
            data = wide.view(self._order + "i4").ravel() / 2.0**31
        else:
            data = np.frombuffer(raw, self._order + self._type).astype(float)
            if self._type[0] == "i":
                data /= 2.0 ** (8 * int(self._type[1]) - 1)
        data = data.reshape(-1, self.channels).T
        out[:, a - first : a - first + data.shape[1]] = data
        return out


def measure(path, seconds=None, section=None):
    """Numbers for the first `seconds` of the file (all of it by default), and the
    loudness of each `section` seconds."""
    try:
        with open(path, "rb") as file:
            return _measure(Source(file), seconds, section)
    except (OSError, struct.error) as err:
        raise AudioError(f"cannot read the audio file: {err}") from None


def _measure(source, seconds, section):
    rate = source.rate
    length = source.length
    if seconds is not None:
        length = min(length, round(seconds * rate))
    step = round(rate * STEP)
    steps = length // step
    if steps < 4:
        raise AudioError("less than 0.4 seconds of audio")
    lead, tail, hop = round(LEAD * rate), round(TAIL * rate), CHUNK_STEPS * step
    size = lead + hop + tail
    freqs = np.fft.rfftfreq(size, 1 / rate)
    weight = _k_weighting(freqs, rate)
    # Rows: left power, right power, and what both share.
    power = np.zeros((3, len(freqs)))
    energy = np.zeros(steps)
    peak = 0.0

    for index in range(0, steps, CHUNK_STEPS):
        first = index * step
        count = min(CHUNK_STEPS, steps - index)
        # The part after `length` belongs to nobody, so it must stay silent.
        samples = source.read(first - lead, first + hop + tail)
        samples[:, lead + max(0, length - first) :] = 0
        spectrum = np.fft.rfft(samples)

        weighted = np.fft.irfft(spectrum * weight, size)[:, lead : lead + count * step]
        energy[index : index + count] = (
            (weighted**2).reshape(len(weighted), count, step).mean(axis=2).sum(axis=0)
        )
        fine = np.fft.irfft(spectrum, size * 4) * 4
        peak = max(peak, np.abs(fine[:, lead * 4 : (lead + hop) * 4]).max())

        own = np.fft.rfft(samples[:, lead : lead + hop], size)
        left, right = own[0], own[-1]
        power[0] += np.abs(left) ** 2
        power[1] += np.abs(right) ** 2
        power[2] += (left * right.conj()).real

    out = {
        "seconds": round(length / rate, 1),
        "loudness_lufs": _loudness(energy),
        "true_peak_dbtp": _db(peak**2),
        "bands_db": _bands(power, freqs),
        "stereo": {
            "correlation": _correlation(power),
            "correlation_below_120_hz": _correlation(power[:, freqs < LOW_END]),
        },
    }
    if section:
        out["sections_lufs"] = [
            _loudness(energy[round(at) : round(at + section / STEP)])
            for at in np.arange(0, steps - 4, section / STEP)
        ]
    return out


def _db(power):
    return round(10 * float(np.log10(power)), 1) if power > 1e-12 else None


def _loudness(energy):
    """Gated loudness of 100 ms energies; None for silence."""
    if len(energy) < 4:
        return None
    blocks = np.convolve(energy, np.ones(4) / 4, "valid")
    loud = blocks[_lufs(blocks) > SILENCE]
    if not len(loud):
        return None
    loud = loud[_lufs(loud) > _lufs(loud.mean()) - 10]
    return round(float(_lufs(loud.mean())), 1)


def _lufs(energy):
    return -0.691 + 10 * np.log10(np.maximum(energy, 1e-20))


def _bands(power, freqs):
    """Each band's share of the whole signal, in dB."""
    both = power[0] + power[1]
    total = both.sum()
    if total <= 0:
        return {}
    return {
        name: _db(both[(freqs >= low) & (freqs < high)].sum() / total)
        for name, low, high in BANDS
    }


def _correlation(power):
    """1: mono, 0: unrelated sides, -1: opposite sides. None for silence."""
    left, right, shared = power.sum(axis=1)
    if left <= 0 or right <= 0:
        return None
    return round(float(shared / np.sqrt(left * right)), 2)


def _k_weighting(freqs, rate):
    """The two filters of BS.1770 (a high shelf and a high-pass), at any rate."""
    z = np.exp(-2j * np.pi * freqs / rate)

    k = np.tan(np.pi * 1681.974450955533 / rate)
    q, high = 0.7071752369554196, 10 ** (3.999843853973347 / 20)
    middle = high**0.4996667741545416
    shelf = (
        (high + middle * k / q + k * k)
        + 2 * (k * k - high) * z
        + (high - middle * k / q + k * k) * z**2
    ) / ((1 + k / q + k * k) + 2 * (k * k - 1) * z + (1 - k / q + k * k) * z**2)

    k, q = np.tan(np.pi * 38.13547087602444 / rate), 0.5003270373238773
    a0 = 1 + k / q + k * k
    # BS.1770 gives this filter the numerator 1, -2, 1.
    cut = (1 - z) ** 2 / (
        1 + 2 * (k * k - 1) / a0 * z + (1 - k / q + k * k) / a0 * z**2
    )
    return shelf * cut


def findings(result):
    """Hints for numbers that are a problem in any style."""
    out = []

    def add(what, advice):
        out.append({"what": what, "try": advice})

    if result["loudness_lufs"] is None:
        add(
            "the recording is silent",
            "check that tracks have instruments, are not muted, and reach the Main",
        )
        return out
    peak = result["true_peak_dbtp"]
    if peak > -1:
        add(
            f"true peak is {peak} dBTP",
            "lower the loudest tracks or the Main; aim for -1 dBTP or less at the end",
        )
    low = result["stereo"]["correlation_below_120_hz"]
    if low is not None and low < 0.5:
        add(
            f"the low end differs between left and right (correlation {low})",
            "keep kick and bass mono: Utility with Bass Mono, less chorus or widening",
        )
    sections = [value for value in result.get("sections_lufs", []) if value is not None]
    if len(sections) >= 4 and max(sections) - min(sections) < 2:
        add(
            "all sections have almost the same loudness",
            "make the intro and breaks thinner, unless the style wants a flat line",
        )
    return out
