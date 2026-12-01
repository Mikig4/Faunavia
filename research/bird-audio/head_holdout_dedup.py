"""Screen materialized test audio against locally available development audio."""

import argparse
import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import ndimage, signal

from head_holdout import DEFAULT_WORK

HOP = 160
RATE = 8000
FFT_SIZE = 512
AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".aiff", ".webm", ".mp4"}
EXTENSIONLESS_AUDIO = re.compile(r"(?:XC|IN)\d+", re.I)


def audio_paths(root):
    return sorted(path for path in root.rglob("*")
                  if (path.suffix.lower() in AUDIO_EXTENSIONS or EXTENSIONLESS_AUDIO.fullmatch(path.name))
                  and path.is_file())


def standardized(path):
    data, rate = sf.read(path, dtype="float32", always_2d=True)
    if not len(data):
        raise ValueError(f"No data in {path}")
    divisor = math.gcd(RATE, rate)
    mono = signal.resample_poly(data.mean(axis=1), RATE // divisor, rate // divisor)
    return signal.sosfilt(signal.butter(4, [350, 3600], btype="bandpass", fs=RATE, output="sos"), mono)


def landmarks(audio):
    if len(audio) < FFT_SIZE:
        return []
    frames = np.lib.stride_tricks.sliding_window_view(audio, FFT_SIZE)[::HOP]
    samples = np.abs(np.fft.rfft(frames * np.hanning(FFT_SIZE)))
    maxima = ndimage.maximum_filter(samples, size=(5, 5))
    # Keep one local crest per time step. A wide decay threshold admits both
    # focal calls and background events with sufficient acoustic structure.
    peaks = np.where((samples == maxima) & (samples >= samples.max() * 0.02), samples, 0)
    peaks[:, :18] = 0
    peaks[:, 230:] = 0
    ts = np.flatnonzero(peaks.max(axis=1) > 0)
    fs = peaks[ts].argmax(axis=1)
    hashes = []
    for i, t in enumerate(ts):
        first = max(i + 1, np.searchsorted(ts, t + 5))
        end = np.searchsorted(ts, t + 43)
        for j in range(first, min(end, first + 5)):
            hashes.append(((int(fs[i]) // 2, int(fs[j]) // 2, int(ts[j] - t) // 2), int(t)))
    return hashes


def correlation(left, right, t, lag):
    center = t * HOP
    margin = 4 * HOP
    first = max(0, center - RATE // 4)
    last = first + RATE
    target_start = max(0, first - lag * HOP - margin)
    target_end = min(len(right), last - lag * HOP + margin)
    probe = left[first:last]
    search = right[target_start:target_end]
    if len(probe) < RATE or len(search) < len(probe):
        return 0.0
    numerator = signal.fftconvolve(search, probe[::-1], mode="valid")
    cum_power = np.concatenate(([0.0], np.cumsum(search * search)))
    power = cum_power[len(probe):] - cum_power[:-len(probe)]
    denominator = np.sqrt(np.dot(probe, probe) * power)
    return float(np.max(np.abs(numerator) / np.maximum(1e-10, denominator)))


def screen(held_paths, historical_paths):
    index = defaultdict(list)
    audio = {}
    held = set(held_paths)
    seen_bytes = {}
    historical_digests = set()
    flagged = set()
    checked_history = 0
    unreadable_history = 0
    for path in held_paths + historical_paths:
        is_held = path in held
        raw_hash = hashlib.sha256(path.read_bytes()).digest()
        if raw_hash in seen_bytes:
            flagged.add((str(seen_bytes[raw_hash]), str(path), "exact"))
            continue
        if not is_held and raw_hash in historical_digests:
            continue
        if not is_held:
            historical_digests.add(raw_hash)
        try:
            samples = standardized(path)
        except (sf.LibsndfileError, ValueError):
            if is_held:
                raise
            unreadable_history += 1
            continue
        hashes = landmarks(samples)
        candidates = defaultdict(set)
        for key, t in hashes:
            matches = index.get(key, ())
            if len(matches) <= 64:
                for other, t2 in matches:
                    candidates[other, round((t2 - t) / 3) * 3].add(t)
        shortlist = defaultdict(list)
        for (other, lag), times in candidates.items():
            if len(times) < 8 or max(times) - min(times) < 75:
                continue
            shortlist[other].append((lag, times))
        for other, entries in shortlist.items():
            for lag, times in sorted(entries, key=lambda match: -len(match[1]))[:3]:
                center = sorted(times)[len(times) // 2]
                if correlation(audio[other], samples, center + lag, lag) >= 0.72:
                    flagged.add((str(other), str(path), "waveform"))
                    break
        if is_held:
            audio[path] = samples
            seen_bytes[raw_hash] = path
            for key, t in hashes:
                index[key].append((path, t))
        else:
            checked_history += 1
            if checked_history % 75 == 0:
                print(f"Compared {checked_history} distinct historical files", flush=True)
    return {"held_files": len(held_paths), "historical_files_checked": checked_history,
            "historical_files_unreadable": unreadable_history, "confirmed_matches": sorted(flagged)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=DEFAULT_WORK)
    parser.add_argument("--report", type=Path)
    parser.add_argument("historical_roots", type=Path, nargs="+")
    args = parser.parse_args()
    paths = []
    for path in sorted(args.work.glob("*-staged.json")):
        for source, _ in json.loads(path.read_text(encoding="utf8")):
            paths.append(args.work / "holdout" / source["audio"])
    historical = sorted({path for root in args.historical_roots for path in audio_paths(root)})
    result = screen(paths, historical)
    output = args.report or args.work / "acoustic-overlap-audit.json"
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print("Audio duplicate screen", {**result, "confirmed_matches": len(result["confirmed_matches"])})
    if result["confirmed_matches"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
