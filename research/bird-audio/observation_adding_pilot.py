"""Compare waveform observation adding and four-stem max fusion on 39 XC phones."""

import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

RESEARCH = Path(__file__).resolve().parent
THRESHOLD = 0.25
METHODS = ("raw", "mixit", "remix")
METRICS = ("top3", "at_025", "top3_at_025")


def load_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def verify_sha256(path, expected):
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"Unexpected SHA-256 for {path}: {actual}")


def load_ceb_events(path, members, canonical):
    events = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["filepath"] in members and row["label_status"] == "valid" and row["label_quality"] == "strong":
                events[row["filepath"]].append((float(row["start_time"]), float(row["end_time"]),
                                                 canonical(row["scientific_name"])))
    if set(events) != members:
        raise ValueError("CEB annotation CSV is missing files from the panel")
    return events


def summarize_row(labels, avian, values, pair, known, ranked_pair):
    row = ranked_pair(labels, values, pair)
    reported = {}
    for index in np.flatnonzero(values >= THRESHOLD):
        name = str(labels[index])
        reported[name] = max(reported.get(name, 0), float(values[index]))
    selections = (set(row["top3"]), set(reported), set(row["top3"]) & set(reported))
    row["at_025"] = reported
    for metric, found in zip(METRICS, selections):
        row[metric + "_second"] = pair[1] in found
        row[metric + "_pair"] = set(pair) <= found
        row[metric + "_unannotated_birds"] = sorted((avian & found) - known)
    return row


def summarize(rows):
    report = {}
    for method in METHODS:
        report[method] = {}
        for metric in METRICS:
            suffix = metric + "_unannotated_birds"
            results = [row[method] for row in rows]
            report[method][metric] = {
                "second": sum(result[metric + "_second"] for result in results),
                "pair": sum(result[metric + "_pair"] for result in results),
                "unannotated_birds": sum(len(result[suffix]) for result in results),
                "new_unannotated_birds_vs_raw": sum(
                    len(set(row[method][suffix]) - set(row["raw"][suffix])) for row in rows),
                "dropped_unannotated_birds_vs_raw": sum(
                    len(set(row["raw"][suffix]) - set(row[method][suffix])) for row in rows),
            }
    return report


def run(audio_dir, models_dir):
    import soundfile as sf
    import torch
    from bird_mixit_pytorch import BirdMixIT

    from evaluate import Classifier, mono, normalize, resample, table
    from phone import ranked_pair
    from separate import SHA256, WEIGHTS, scores

    aliases = load_json(RESEARCH / "evaluation-names.json")["aliases"]

    def canonical(name):
        name = normalize(name)
        return aliases.get(name, name)

    manifest = [entry for entry in load_json(RESEARCH / "phone-xc.json") if entry["panel"] in {"CEB-XC", "XC"}]
    if len(manifest) != 39 or len({row["id"] for row in manifest}) != 39:
        raise ValueError("Expected the 39 unique overlapping XC phone cases")
    archive = (RESEARCH / "phone-predictions.jsonl").read_text(encoding="utf8")
    baseline = {row["id"]: row for row in map(json.loads, archive.splitlines())}
    members = {row["member"] for row in manifest if "member" in row}
    events = load_ceb_events(audio_dir / "ceb-xc.csv", members, canonical)
    inputs = load_json(RESEARCH / "inputs.json")
    for name in ("bn3.onnx", "bn3.csv"):
        verify_sha256(models_dir / name, inputs[name]["sha256"])
    verify_sha256(models_dir / WEIGHTS, SHA256)

    torch.set_num_threads(4)
    separator = BirdMixIT.from_pretrained(str(models_dir.resolve()), num_sources=4).eval()
    birdnet = Classifier(models_dir, "bn3")
    labels = np.array([canonical(label) for label in birdnet.labels])
    birds = np.array([row["taxon_group"] == "Aves" for row in table(models_dir / "bn3.csv")])
    avian_labels = {str(label) for label in labels[birds]}
    results = []
    with torch.inference_mode():
        for entry in manifest:
            key = entry["id"]
            path = audio_dir / entry.get("member", key)
            verify_sha256(path, entry["sha256"])
            with sf.SoundFile(path) as audio:
                rate = audio.samplerate
                start = min(max(0, round((entry["center_s"] - 2.5) * rate)), max(0, len(audio) - 5 * rate))
                audio.seek(start)
                wave = mono(audio.read(5 * rate, dtype="float32", always_2d=True))
            lo, hi = start / rate, (start + len(wave)) / rate
            pair = [canonical(entry["focal"]), canonical(entry["secondary"])]
            original = baseline[key]
            if (lo, hi, pair) != (original["start_s"], original["end_s"], original["pair"]):
                raise ValueError(f"Fixture mismatch for {key}")
            known = set(pair)
            known.update(name for a, b, name in events.get(entry.get("member"), ()) if b > lo and a < hi)

            pcm = resample(wave, rate, 32000)[:160000]
            raw = np.pad(pcm, (0, 160000 - len(pcm)))
            pcm22 = resample(wave, rate, 22050)[:110250]
            mix = np.pad(pcm22, (0, 110250 - len(pcm22)))
            stem22 = separator(torch.from_numpy(mix))[0].numpy()
            if stem22.shape != (4, 110250) or not np.allclose(stem22.sum(0), mix, atol=1e-5, rtol=1e-4):
                raise ValueError(f"Mixture consistency failed for {key}")
            stems = [resample(stem, 22050, 32000) for stem in stem22]
            raw_scores = scores(birdnet, raw)
            values = {
                "raw": raw_scores,
                "mixit": np.maximum.reduce([raw_scores] + [scores(birdnet, stem) for stem in stems]),
                "remix": np.maximum.reduce([raw_scores] + [scores(birdnet, 0.5 * raw + 0.5 * stem) for stem in stems]),
            }
            result = {"id": key, "panel": entry["panel"], "start_s": lo, "end_s": hi,
                      "pair": pair, "known_labels": sorted(known)}
            for method, scores_by_class in values.items():
                result[method] = summarize_row(labels, avian_labels, scores_by_class, pair, known, ranked_pair)
            for field in ("ranks", "top3"):
                if result["raw"][field] != original["raw"][field]:
                    raise ValueError(f"Raw {field} mismatch for {key}")
            if not np.allclose(result["raw"]["scores"], original["raw"]["scores"], atol=1e-5, rtol=1e-5):
                raise ValueError(f"Raw top-three scores mismatch for {key}")
            results.append(result)
            if len(results) % 5 == 0:
                print(f"{len(results)}/{len(manifest)}", flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="Original phone-audio directory containing ceb-xc.csv")
    parser.add_argument("models", type=Path, help="Directory containing BirdNET+ and Bird-MixIT weights")
    parser.add_argument("output", type=Path, help="JSON output path")
    args = parser.parse_args()
    rows = run(args.audio, args.models)
    result = {"windows": len(rows), "raw_remix_weight": 0.5, "threshold": THRESHOLD,
              "summary": summarize(rows), "predictions": rows}
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
