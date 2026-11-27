"""Evaluate time-only and time-frequency oracle masks on CEB phone recordings."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import istft, stft

from evaluate import Classifier, mono, normalize, resample
from observation_adding_pilot import load_json, verify_sha256
from phone import ranked_pair
from separate import scores

HERE = Path(__file__).resolve().parent
RATE = 32_000
LENGTH = 5 * RATE
STFT = dict(fs=RATE, window="hann", nperseg=1024, noverlap=768)


def taper(coordinates, start, end, width):
    distance = np.maximum(np.maximum(start - coordinates, coordinates - end), 0)
    return ((1 + np.cos(np.pi * np.minimum(distance / width, 1))) * 0.5).astype(np.float32)


def mask_waveform(wave, boxes):
    frequencies, times, spectrum = stft(wave, **STFT)
    temporal = np.zeros_like(times, dtype=np.float32)
    joint = np.zeros(spectrum.shape, dtype=np.float32)
    for start, end, low, high in boxes:
        envelope = taper(times, start, end, 0.016)
        band = taper(frequencies, low, high, 62.5)
        temporal = np.maximum(temporal, envelope)
        joint = np.maximum(joint, band[:, None] * envelope[None, :])
    return istft(spectrum * temporal[None, :], **STFT)[1], istft(spectrum * joint, **STFT)[1]


def run(audio_dir, model_dir, match_rms):
    aliases = load_json(HERE / "evaluation-names.json")["aliases"]

    def canonical(name):
        name = normalize(name)
        return aliases.get(name, name)

    panel = [row for row in load_json(HERE / "phone-xc.json") if row["panel"] == "CEB-XC"]
    archive = (HERE / "phone-predictions.jsonl").read_text(encoding="utf8")
    baseline = {row["id"]: row for row in map(json.loads, archive.splitlines())}
    annotations = defaultdict(list)
    with (audio_dir / "ceb-xc.csv").open(encoding="utf-8-sig", newline="") as source:
        fields = ("start_time", "end_time", "low_freq", "high_freq")
        for row in csv.DictReader(source):
            if row["label_status"] != "valid" or not all(row[key] for key in fields):
                continue
            start, end, low, high = (float(row[key]) for key in fields)
            if start < end and 0 <= low < high:
                annotations[row["filepath"], canonical(row["scientific_name"])].append((start, end, low, high))

    manifest = load_json(HERE / "inputs.json")
    for filename in ("bn3.onnx", "bn3.csv"):
        verify_sha256(model_dir / filename, manifest[filename]["sha256"])
    model = Classifier(model_dir, "bn3")
    labels = np.array([canonical(label) for label in model.labels])

    def rank(wave, pair):
        values = scores(model, wave.astype(np.float32, copy=False))
        result = ranked_pair(labels, values, pair)
        result["target_scores"] = [float(values[labels == name].max()) for name in pair]
        return result

    for entry in panel:
        identifier = entry["id"]
        reference = baseline[identifier]
        pair = [canonical(entry[key]) for key in ("focal", "secondary")]
        lo, hi = reference["start_s"], reference["end_s"]
        annotated = annotations[entry["member"], pair[1]]
        start, end = entry["secondary_event_s"]
        if not any(abs(start - box[0]) < 1e-5 and abs(end - box[1]) < 1e-5 for box in annotated):
            raise ValueError(f"Missing annotated secondary event for {identifier}")
        boxes = [
            (max(start, lo) - lo, min(end, hi) - lo, low, min(high, RATE // 2))
            for start, end, low, high in annotated if min(end, hi) > max(start, lo) and low < RATE // 2
        ]
        recording = audio_dir / entry["member"]
        verify_sha256(recording, entry["sha256"])
        with sf.SoundFile(recording) as source:
            rate = source.samplerate
            source.seek(round(lo * rate))
            wave = mono(source.read(5 * rate, dtype="float32", always_2d=True))
        samples = resample(wave, rate, RATE)[:LENGTH]
        samples = np.pad(samples, (0, LENGTH - len(samples)))
        temporal, joint = mask_waveform(samples, boxes)
        raw = rank(samples, pair)
        if raw["ranks"] != reference["raw"]["ranks"] or not np.allclose(
            raw["scores"], reference["raw"]["scores"], atol=1e-5
        ):
            raise ValueError(f"Original classification differs for {identifier}")
        views = (samples, temporal, joint)
        rms = np.array([np.sqrt(np.mean(view * view)) for view in views])
        result = dict(id=identifier, pair=pair, boxes=boxes, rms=rms.tolist())
        if match_rms:
            peaks = np.array([np.max(np.abs(view)) for view in views])
            if np.any(rms == 0):
                raise ValueError(f"Cannot match RMS for a silent view of {identifier}")
            target = min(rms[0], 0.999 * np.min(rms / peaks))
            gains = target / rms
            result.update({key: rank(view * gain, pair)
                           for key, view, gain in zip(("raw", "t", "tf"), views, gains, strict=True)})
            result.update(rms=[float(target)] * len(views), gain_db=(20 * np.log10(gains)).tolist())
        else:
            result.update(raw=raw, t=rank(temporal, pair), tf=rank(joint, pair))
        yield result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="Phone-audio directory containing ceb-xc.csv")
    parser.add_argument("models", type=Path, help="Directory containing BirdNET+ weights and labels")
    parser.add_argument("output", type=Path, help="JSONL output path")
    parser.add_argument("--match-rms", action="store_true", help="Use a common RMS that avoids clipping")
    args = parser.parse_args()
    results = list(run(args.audio, args.models, args.match_rms))
    args.output.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in results), encoding="utf8")
    print(f"Wrote {len(results)} CEB-XC windows")


if __name__ == "__main__":
    main()
