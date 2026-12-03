"""Deterministic spectrogram matching. Scanning takes a waveform and one fixed reference bank."""
import math
from pathlib import Path

import numpy as np
import soundfile as sf
from numpy.lib.stride_tricks import sliding_window_view
from scipy.fft import rfft
from scipy.ndimage import median_filter
from scipy.signal import find_peaks, resample_poly

from acoustic_map_refs import BANK, SOURCES, media_path
from segmented_panel import digest, read

RATE, FFT, HOP, BINS = 24000, 1024, 480, 64
STEP = HOP / RATE
EDGES = np.geomspace(275, 11400, BINS + 2)
FREQ = np.fft.rfftfreq(FFT, 1/RATE)
FILTERS = np.maximum(0, np.minimum((FREQ[:, None] - EDGES[:-2]) / np.diff(EDGES)[:-1],
                                    (EDGES[2:] - FREQ[:, None]) / np.diff(EDGES)[1:])).astype("float32")
FILTERS /= np.maximum(FILTERS.sum(axis=0), 1e-8)
WINDOW = np.hanning(FFT).astype("float32")


def audio(path):
    samples, sr = sf.read(path, dtype="float32", always_2d=True)
    wave = samples.mean(axis=1)
    if not wave.size or not np.isfinite(wave).all():
        raise ValueError(f"Invalid audio {path}")
    if sr != RATE:
        g = math.gcd(sr, RATE)
        wave = resample_poly(wave, RATE//g, sr//g)
    return wave, len(samples)/sr


def spectrogram(wave):
    # Frame i is centered at i*STEP. Subtract the file's per-band noise floor
    # and broad-band transients; keep a compact time-frequency pattern in dB.
    frames = sliding_window_view(np.pad(wave, FFT//2), FFT)[::HOP]
    energy = np.abs(rfft(frames * WINDOW, axis=1))**2 @ FILTERS
    db = 10*np.log10(np.maximum(energy, 1e-9))
    above = db - np.percentile(db, 20, axis=0).astype("float32")
    broadband = median_filter(above, size=(1, 15), mode="nearest")
    return np.clip(above - .65*broadband - 4, 0, 40).astype("float32")


def make_template(spec, first, last, low, high, width):
    lo_t = max(0, int(np.ceil(first / STEP)))
    hi_t = min(len(spec), int(np.floor(last / STEP)) + 1)
    if hi_t <= lo_t:
        return None
    lo, hi = np.searchsorted(EDGES[1:-1], [low, high])
    lo, hi = max(0, int(lo)-2), min(BINS, int(hi)+2)
    if hi-lo < 4:
        return None
    region = spec[lo_t:hi_t, lo:hi]
    energy = np.sum(region**2, axis=1)
    span = min(width, len(energy))
    start = lo_t + int(np.convolve(energy, np.ones(span), "valid").argmax()) - (width-span)//2
    start = max(0, min(len(spec)-width, start))
    if len(spec) < width:
        return None
    patch = spec[start:start+width, lo:hi].copy()
    # Limit support to bands containing the reference call.
    power = (patch**2).sum(axis=0)
    if power.sum() <= 0:
        return None
    cum = np.cumsum(power) / power.sum()
    a = max(0, int(np.searchsorted(cum, .03))-2)
    b = min(hi-lo, max(a+5, int(np.searchsorted(cum, .97))+3))
    patch = patch[:, a:b].copy()
    patch -= patch.mean()
    norm = np.linalg.norm(patch)
    if norm <= 1e-5:
        return None
    weights = np.zeros((width, BINS), np.float32)
    weights[:, lo+a:lo+b] = patch/norm
    return weights, lo+a, lo+b, start*STEP


def build():
    entries, weights = [], []
    sources = read(SOURCES)
    for r in sources["refs"]:
        path = media_path(r)
        assert digest(path) == r["sha256"]
        wave, duration = audio(path)
        spec = spectrogram(wave)
        boxes = sorted(r["boxes"], key=lambda b: -(b[1]-b[0]))
        for width_index, width in enumerate((12, 32)):
            if boxes:
                # Sample different annotated calls, favoring a duration close to the query template.
                a, b, low, high = min(boxes, key=lambda x: abs(math.log((x[1]-x[0])/(width*STEP))))
            else:
                # Focal attribution is weak. Use distinct halves of these single-labelled recordings.
                a, b = (0, duration/2) if width_index == 0 else (duration/2, duration)
                low, high = EDGES[0], EDGES[-1]
            t = make_template(spec, a, b, low, high, width)
            if t is None:
                continue
            w, lo, hi, start = t
            entries.append(dict(id=r["id"], species=r["species"], width=width, lo=lo, hi=hi, start=start))
            weights.append(w)
    import json
    with BANK.open("wb") as out:
        np.savez_compressed(out, entries=json.dumps(entries, sort_keys=True), refs_sha=digest(SOURCES),
                            **{f"w{n}": np.stack([w for w in weights if len(w)==n]) for n in (12,32)})
    print(f"{len(entries)} maps for {len({e['species'] for e in entries})} species", flush=True)


class Matcher:
    def __init__(self):
        import json
        with np.load(BANK) as bank:
            assert str(bank["refs_sha"]) == digest(SOURCES)
            self.entries = json.loads(str(bank["entries"]))
            self.names = sorted({e["species"] for e in self.entries})
            self.groups = []
            for width in (12, 32):
                ids = [i for i,e in enumerate(self.entries) if e["width"] == width]
                maps = bank[f"w{width}"].reshape(len(ids), -1).T.copy()
                self.groups.append((width, np.array(ids), maps))

    def score(self, wave):
        spec = spectrogram(wave)
        # Both template widths are even. Their frame midpoints fall half a hop before j.
        times = np.maximum(0, (np.arange(len(spec))-.5)*STEP)
        scores = np.full((len(self.names), len(times)), -1, np.float32)
        winners = np.full_like(scores, -1, dtype=np.int16)
        for width, ids, maps in self.groups:
            padded = np.pad(spec, ((width//2, width-1-width//2), (0,0)))
            # 2D integral images permit normalization on each reference's own frequency support.
            def integral(x):
                return np.pad(x.cumsum(axis=0, dtype=np.float64).cumsum(axis=1), ((1,0),(1,0)))
            summed, squared = integral(padded), integral(padded**2)
            lows = np.array([self.entries[j]["lo"] for j in ids])
            highs = np.array([self.entries[j]["hi"] for j in ids])
            classes = np.array([self.names.index(self.entries[j]["species"]) for j in ids])
            tiles = sliding_window_view(padded, width, axis=0).transpose(0,2,1)
            for off in range(0, len(spec), 512):
                tile = tiles[off:off+512]
                indices = np.arange(off, off+len(tile))[:,None]
                def rect(z):
                    return z[indices+width,highs]-z[indices,highs]-z[indices+width,lows]+z[indices,lows]
                var = np.maximum(0, rect(squared) - rect(summed)**2/((highs-lows)*width))
                dot = np.ascontiguousarray(tile).reshape(len(tile), -1) @ maps
                rms = np.sqrt(var/((highs-lows)*width))
                sim = np.where(rms >= 1.5, dot/np.sqrt(np.maximum(var,1e-6)), -1)
                for c in np.unique(classes):
                    cols = np.flatnonzero(classes == c)
                    best = cols[np.argmax(sim[:,cols], axis=1)]
                    v = sim[np.arange(len(tile)), best]
                    target = scores[c, off:off+len(tile)]
                    better = v > target
                    target[better] = v[better]
                    winners[c, off:off+len(tile)][better] = ids[best[better]]
        return times, scores, winners

    def detect(self, wave, duration, floor):
        times, scores, winners = self.score(wave)
        result, strongest, coal = [], {}, []
        for i, name in enumerate(self.names):
            # Boundaries count as eligible local maxima. A reported peak is a timestamp, not a 5 s window.
            peaks = find_peaks(np.r_[-2, scores[i], -2], distance=6)[0]-1
            peaks = peaks[(times[peaks] < duration) & (winners[i,peaks] >= 0)]
            if len(peaks):
                j = peaks[np.argmax(scores[i,peaks])]
                strongest[name] = [float(times[j]), float(scores[i,j]), int(winners[i,j])]
            if name == "Periparus ater":
                coal = [[float(times[j]),float(scores[i,j]),int(winners[i,j])] for j in peaks]
            for j in peaks:
                if scores[i,j] >= floor:
                    result.append((name, float(times[j]), float(scores[i,j]), int(winners[i,j])))
        return sorted(result, key=lambda r: (r[1], r[0])), strongest, coal
