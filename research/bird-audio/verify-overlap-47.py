"""Offline single-window comparison. Use the existing uccelli-10k catalogue, never download recordings.

The local reference uses float64 filter sections and float32 resampling. Android tests cover
the application code, its PCM quantization, the rolling memory and MediaCodec separately.
"""
import argparse
from collections import defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile

import numpy as np
import onnxruntime as rt
import soundfile as sf
from scipy import signal, special


ASSETS = Path(__file__).resolve().parents[2] / "app/src/main/assets"
N = 3 * 44100
PHASE = np.arange(144000) * 147
X = np.arange(16)[None, :] - 7 - np.arange(160)[:, None] / 160
TAPS = np.sinc(X) * (0.5 + 0.5 * np.cos(X * np.pi / 8))
KERNEL = (TAPS / TAPS.sum(axis=1, keepdims=True)).astype("float32")
GAINS = (0.25, 0.5, 1, 2, 4, 8)


def first_window(root, row):
    path = (root / row["file"]).resolve()
    if not path.is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError(f"Unverified input {row['id']}")
    audio, rate = sf.read(path, dtype="float32", always_2d=True, frames=18 * 48000)
    mono = audio.mean(axis=1)
    if rate != 44100:
        mono = signal.resample_poly(mono, 44100, rate)
    return mono[:N].copy()


def band(audio, high):
    kind = "highpass" if high else "lowpass"
    section = signal.butter(2, 1400, btype=kind, fs=44100, output="sos")
    filtered = signal.sosfilt(np.vstack([section, section]), audio)
    energy = (filtered.reshape(30, -1) ** 2).mean(axis=1)
    gains = 0.3 + 0.7 * np.minimum(1, energy / (energy.mean() + 1e-10))
    return filtered * np.interp(np.arange(N), np.arange(30) * 4410 + 2205, gains)


def rms(audio):
    return (audio @ audio / len(audio)) ** 0.5


class BirdNet:
    def __init__(self):
        options = rt.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.model = rt.InferenceSession(str(ASSETS / "field-call.onnx"), options, providers=["CPUExecutionProvider"])
        lines = (ASSETS / "field-call-it.txt").read_text(encoding="utf-8").splitlines()
        self.labels = [s.split("_")[0] for s in lines]

    def classify(self, audio):
        pcm = np.rint(np.clip(audio * 32768, -32768, 32767)).astype("float32") / 32768
        padded = np.pad(pcm, (7, 8), "edge")
        frames = np.lib.stride_tricks.sliding_window_view(padded, 16)[PHASE // 160]
        samples = (frames * KERNEL[PHASE % 160]).sum(axis=1, dtype="float32")
        logits = self.model.run(None, {"input": samples.reshape(1, 144000)})[0].reshape(-1)
        scores = special.expit(logits)
        return [(self.labels[i], scores[i]) for i in np.argsort(-scores)[:10]
                if scores[i] >= 0.15 and " " in self.labels[i] and not self.labels[i].startswith("Human ")][:3]

    def compare(self, audio):
        guesses = self.classify(audio)
        seen = {name for name, score in guesses if score >= 0.55}
        if len(guesses) < 2 or len(seen) != 1:
            return seen, set()
        first, second = guesses[:2]
        if second[1] < 0.20 or second[1] - (guesses[2][1] if len(guesses) > 2 else 0) < 0.08:
            return seen, set()
        bands = [self.classify(band(audio, high)) for high in (False, True)]
        leaders = {items[0][0]: items for items in bands if items}
        if first[0] not in leaders or second[0] not in leaders:
            return seen, set()
        dominant = leaders[first[0]][0][1]
        alternate = leaders[second[0]]
        score = alternate[0][1]
        rival = alternate[1][1] if len(alternate) > 1 else 0.15
        clear_pair = second[1] >= 0.40 and dominant >= 0.85 and score - rival >= 0.30
        if dominant >= 0.65 and (score >= 0.80 or (score >= 0.60 and clear_pair)):
            return seen, {second[0]}
        return seen, set()


def report(title, results):
    print(title, len(results))
    for mode in ("original", "review"):
        complete = matched = other = 0
        for expected, original, extra in results:
            seen = original if mode == "original" else original | extra
            complete += expected.issubset(seen)
            matched += len(expected & seen)
            other += len(seen - expected)
        print(mode, "complete", complete, "expected labels", matched, "other labels", other)


def verified_audio(archive, member, digest):
    data = archive.read(member)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unverified input {member}")
    audio, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    return mono if rate == 44100 else signal.resample_poly(mono, 44100, rate)


def field_comparison(root, phones):
    """Natural cases and explicitly negative recordings. No threshold fitting."""
    net = BirdNet()
    here = Path(__file__).parent
    cases = json.loads((here / "ingressi-per-file.json").read_text(encoding="utf-8"))["cases"]
    docs = (here / "onset_catalogue.jsonl").read_text(encoding="utf-8").splitlines()
    sources = {r["id"]: r for r in map(json.loads, docs)}

    def anchored(samples, seconds, expected):
        if len(samples) < N:
            return None
        start = min(len(samples) - N, max(0, round((seconds - 1.5) * 44100)))
        return expected, *net.compare(samples[start:start + N])

    with zipfile.ZipFile(phones) as archive:
        results = []
        for case in cases:
            record = sources[case["id"]]
            audio = verified_audio(archive, record["audio"], record["sha256"])
            results.append(anchored(audio, case["time_s"], {case["reference"]}))
        report("phone targets", results)
        plan = json.loads(archive.read("metadata/onset_noise_test.json"))
        empty = []
        for row in plan["recordings"]:
            if row["split"] != "test" or row["label"] != "hasbird=0":
                continue
            audio = verified_audio(archive, "holdout/" + row["audio"], row["sha256"])
            for start in range(0, len(audio) - N + 1, N):
                empty.append(net.compare(audio[start:start + N]))
        print("negative windows", len(empty), "raw flagged", sum(bool(s) for s, _ in empty),
              "raw labels", sum(len(s) for s, _ in empty), "added labels", sum(len(e) for _, e in empty))
    with zipfile.ZipFile(root / "ambientali/ceb.zip") as archive:
        results = []
        annotations = defaultdict(list)
        with (root / "annotazioni-temporali.csv").open(encoding="utf-8-sig", newline="") as stream:
            for entry in csv.DictReader(stream):
                if entry["file"] == "ambientali/ceb.zip" and entry["kind"] == "interval":
                    annotations[entry["member"]].append(entry)
        all_intervals = []
        targets = []
        with (root / "ingressi-annotati.csv").open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["file"] != "ambientali/ceb.zip" or row["overlaps_first_at_entry_100ms"] != "True":
                    continue
                first, second = row["first_species"], row["second_species"]
                if first == second or first not in net.labels or second not in net.labels:
                    continue
                audio = verified_audio(archive, row["member"], row["sha256"])
                result = anchored(audio, float(row["second_annotated_s"]), {first, second})
                if result:
                    results.append(result)
                    _, raw, extra = result
                    targets.append(({second}, raw, extra))
                    start = min(len(audio) - N, max(0, round((float(row["second_annotated_s"]) - 1.5) * 44100)))
                    # The target pair is not necessarily the complete set of audible species.
                    matches = [a for a in annotations[row["member"]]
                               if float(a["start_s"]) < (start + N) / 44100 and float(a["end_s"]) > start / 44100]
                    names = {a["species"] for a in matches}
                    if not {first, second} <= names:
                        raise ValueError(f"Missing timed label for {row['id']}")
                    all_intervals.append((names, raw, extra))
                    if extra:
                        print(row["id"], "added", extra, "matching intervals",
                              [(a["species"], a["start_s"], a["end_s"]) for a in matches if a["species"] in extra])
        report("first pair", results)
        report("second target", targets)
        report("all overlapping intervals", all_intervals)


def main(root):
    net = BirdNet()
    with (root / "catalogo-generale.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = [r for r in csv.DictReader(stream)
                if r["file"].startswith("audio/") and r["species"] == r["focal_species"]
                and float(r["seconds"]) >= 6 and not r["license"].upper().startswith("CC0")
                and r["bird_seen"] == "yes" and r["playback"] == "no" and r["species"] in net.labels]
    singles, accepted, mixes = [], [], []
    for row in sorted(rows, key=lambda r: r["sha256"]):
        audio = first_window(root, row)
        if len(audio) != N or rms(audio) < 0.0001:
            continue
        seen, extra = net.compare(audio)
        singles.append(({row["species"]}, seen, extra))
        if seen == {row["species"]}:
            accepted.append((audio, row))
    report("single", singles)
    for (a, left), (b, right) in zip(accepted[::2], accepted[1::2]):
        expected = {left["species"], right["species"]}
        if len(expected) < 2:
            continue
        for gain in GAINS:
            mixture = a + b * gain * rms(a) / rms(b)
            seen, extra = net.compare(mixture / max(1, abs(mixture).max() * 1.02))
            mixes.append((expected, seen, extra))
            if extra:
                print(left["id"], right["id"], gain, "added", extra, "within labels", extra <= expected)
    report("mix", mixes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogue_root", type=Path)
    parser.add_argument("--field", type=Path, help="Local registrazioni-telefono-v3.zip for the field panels")
    args = parser.parse_args()
    if args.field:
        field_comparison(args.catalogue_root.resolve(), args.field)
    else:
        main(args.catalogue_root.resolve())
