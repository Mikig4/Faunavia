"""Freeze a phone benchmark and evaluate all preselected heads in one pass."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from scipy.special import expit
import soundfile as sf

from evaluate import mono
from head_features import (BirdnetFeatures, INPUTS, TEMPORAL_NAMES, SPECTRAL_NAMES, canonical,
                           windows_for_audio)
from head_train import OPERATING_LOGIT, iter_logits, load_weights

HERE = Path(__file__).resolve().parent
LOCK = HERE / "head-test-lock.json"
RESULT = HERE / "head-test-results.json"
PREDICTIONS = HERE / "head-test-predictions.jsonl.gz"
FROZEN = ("head_features.py", "head_train.py", "head_evaluate.py", "evaluate.py",
          "head_holdout.py", "head_holdout_dedup.py", "head_warblr.py", "evaluation-names.json", "inputs.json",
          "head-test-design.md", "head-development-manifest.json", "head-development-results.json")


def sha(path):
    if path.suffix in (".py", ".md", ".json"):
        # Git may check out the same text with LF or CRLF depending on the host.
        return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dump(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")
    os.replace(temp, path)


def now():
    return datetime.now(timezone.utc).isoformat()


def collect(manifests):
    records = []
    for path in manifests:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data["records"] if "records" in data else data["recordings"]
        sources = {entry["audio"]: entry for entry in data.get("sources", [])}
        for entry in entries:
            row = dict(entry)
            if "sha256" not in row:
                row["sha256"] = sources[row["audio"]]["sha256"]
            records.append(row)
    keys = [(r["panel"], r["id"]) for r in records]
    if len(set(keys)) != len(keys):
        raise ValueError("Nonunique test IDs in a panel")
    return records


def overlap_duration(row):
    span = row.get("overlap_s")
    if span is None:
        return 0.0
    a, b = span
    if not (row["start_s"] <= a < b <= row["end_s"] + 1e-6):
        raise ValueError(f"Overlap outside evaluated interval: {row['id']}")
    return b - a


def inventory(records, root):
    """Validate metadata, grouping, hashes and window limits before inference."""
    assets = {}
    for r in records:
        rel = r["audio"]
        path = (root / rel).resolve()
        if not path.is_relative_to(root.resolve()) or r["scope"] not in ("window", "file"):
            raise ValueError(f"Invalid record: {r['id']}")
        if rel not in assets:
            info = sf.info(path)
            assets[rel] = (sha(path), info.frames / info.samplerate, r["group"])
        hash_value, seconds, group = assets[rel]
        if hash_value != r["sha256"] or group != r["group"]:
            raise ValueError(f"Inconsistent test asset: {rel}")
        a, b = r["start_s"], r["end_s"]
        if not (0 <= a < b <= seconds + 0.02 and (r["scope"] == "file" or b - a <= 5.02)):
            raise ValueError(f"Interval outside asset: {r['id']} ({a},{b}; duration {seconds})")
        overlap_duration(r)
    cross = defaultdict(set)
    for rel, (fingerprint, _, _) in assets.items():
        cross[fingerprint].add(rel)
    if any(len(paths) > 1 for paths in cross.values()):
        raise ValueError("Duplicate audio under different names")


def locks(args):
    paths = [HERE / name for name in FROZEN] + [args.weights, *args.manifests]
    if len({p.name for p in paths}) != len(paths):
        raise ValueError("Duplicate input basename")
    return {p.name: sha(p) for p in paths}


def frozen_order(rows):
    return sorted(rows, key=lambda x: (x["panel"], x["audio"], x["start_s"], x["id"]))


def freeze(args, rows):
    if LOCK.exists():
        raise FileExistsError("This benchmark was already frozen")
    inventory(rows, args.root)
    weights = load_weights(args.weights)
    if not np.isclose(expit(OPERATING_LOGIT), weights["threshold"].item()):
        raise ValueError("Trainer and evaluation threshold differ")
    lock = dict(frozen_utc=now(), files=locks(args), selected=str(weights["selected"].item()),
                variants=["birdnet", *weights["variants"].tolist()], scope_count=len(rows),
                development_sha256=sha(args.development), text_digest="SHA-256 after CRLF to LF")
    with LOCK.open("x", encoding="utf-8") as stream:
        json.dump(lock, stream, indent=2)
        stream.write("\n")


def classify_file(net, weights, records, path):
    samples, sr = sf.read(path, dtype="float32", always_2d=True)
    samples = mono(samples)
    windows, lookup, indices = [], {}, []
    for r in records:
        start = round(r["start_s"] * sr)
        end = min(len(samples), round(r["end_s"] * sr))
        spans = [(a, min(a + 5 * sr, end)) for a in range(start, end, 5 * sr)
                 if a == start or end - a >= sr / 4]
        if not spans:
            raise ValueError(f"Empty interval: {r['id']}")
        row_indices = []
        for a, b in spans:
            if (a,b) not in lookup:
                lookup[a,b] = len(windows)
                window = next(windows_for_audio(samples[a:b], clip_id=r["audio"], group_id=str(r["group"]),
                              split="test", domain=r["panel"], sample_rate=sr, starts=[0]))
                window.start_sec, window.stop_sec = a / sr, b / sr
                windows.append(window)
            row_indices.append(lookup[a,b])
        indices.append(row_indices)
    outputs = [net.infer(windows[i:i + 8]) for i in range(0, len(windows), 8)]
    data = {field: np.concatenate([o[field] for o in outputs]) for field in ("logits", "acoustic", "embeddings")}
    data.update(labels_names=net.labels, taxonomy=net.taxonomy,
                clip_id=np.asarray([w.clip_id for w in windows]), start_sec=np.asarray([w.start_sec for w in windows]),
                end_sec=np.asarray([w.end_sec for w in windows]), model_sha256=INPUTS["bn3.onnx"]["sha256"],
                class_sha256=INPUTS["bn3.csv"]["sha256"], schema_version=np.array(1),
                acoustic_names=np.array(TEMPORAL_NAMES + SPECTRAL_NAMES),
                acoustic_families=np.array(["temporal"] * len(TEMPORAL_NAMES) + ["spectral"] * len(SPECTRAL_NAMES)))
    birds = np.flatnonzero(np.char.lower(net.taxonomy.astype(str)) == "aves")
    result = [{k: r.get(k) for k in ("panel","id","group","country","scope","start_s","end_s",
                                      "audio","truth","exhaustive","focal","second","overlap_s","pair_kind")} for r in records]
    for row in result:
        row["branches"] = {}
    for name, logits in iter_logits(data, weights):
        props = []
        for w, values in zip(windows, logits, strict=True):
            active = sorted(set(net.labels[birds[values[birds] >= OPERATING_LOGIT]].tolist()))
            props.append([w.start_sec, w.end_sec, active])
        for row, ix in zip(result, indices, strict=True):
            scores = logits[ix].max(axis=0)
            best = birds[np.argsort(-scores[birds], kind="stable")[:5]]
            target = {}
            for role in ("focal","second"):
                species = canonical(row[role]) if row[role] else None
                cols = net.indices.get(species)
                target[role] = None if not species else {"p":0.0,"rank":None,"hit":False}
                if cols:
                    value = scores[cols].max()
                    target[role] = dict(p=round(float(expit(value)),6),
                                        rank=int((scores[birds] > value).sum()) + 1,
                                        hit=bool(value >= OPERATING_LOGIT))
            row["branches"][name] = dict(target=target,
                top=[[str(net.labels[j]),round(float(expit(scores[j])),6)] for j in best],
                windows=[props[i] for i in ix])
    return result


def totals(rows, branch):
    """Merge runs of adjacent species proposals only within the same recording and panel."""
    n = defaultdict(int)
    exposure = defaultdict(set)
    runs = defaultdict(dict)
    for row in rows:
        out = row["branches"][branch]
        target = out["target"]
        for role in ("focal","second"):
            if target[role] is not None:
                n[role + "_n"] += 1
                n[role] += target[role]["hit"]
                n[role + "_top1"] += target[role]["rank"] == 1
                n[role + "_top3"] += target[role]["rank"] is not None and target[role]["rank"] <= 3
        if all(target.values()):
            n["pair_n"] += 1
            n["pair"] += target["focal"]["hit"] and target["second"]["hit"]
        truth = {canonical(s) for s in row["truth"]}
        for a, b, suggested in out["windows"]:
            if not row["exhaustive"]:
                continue
            key = row["audio"]
            exposure[key].add((a,b))
            for label in suggested:
                runs[key,label][a,b] = label in truth
    for intervals in exposure.values():
        last = -1
        for a, b in sorted(intervals):
            n["seconds"] += max(0, b - max(a,last))
            last = max(last,b)
    for intervals in runs.values():
        end, matched = -1, False
        for (a,b),hit in sorted(intervals.items()):
            if a > end + 0.002:
                if end >= 0:
                    n["fp"] += int(not matched)
                matched = False
            end, matched = max(end,b), matched or hit
            n["unmatched_windows"] += int(not hit)
        n["fp"] += int(not matched)
    return {k:n[k] for k in ("focal_n","focal","focal_top1","focal_top3","second_n","second",
                             "second_top1","second_top3","pair_n","pair","fp","seconds","unmatched_windows")}


def interval(values):
    good = values[np.isfinite(values)]
    return [float(v) for v in np.quantile(good,[0.025,0.975])] if len(good) else None


def compare(groups, by_branch, native):
    fields = ("focal","second","pair","fp")
    rng = np.random.default_rng(20261201)
    n = len(groups)
    multiplicity = rng.multinomial(n, np.full(n, 1/n), size=4000)
    report = {}
    for field in fields:
        denominator = "seconds" if field == "fp" else field + "_n"
        den = np.array([native[g][denominator] for g in groups])
        if den.sum() == 0:
            continue
        diff = np.array([by_branch[g][field] - native[g][field] for g in groups])
        factor = 60 if field == "fp" else 100
        den_boot = multiplicity @ den
        num_boot = factor * (multiplicity @ diff)
        boot = np.divide(num_boot, den_boot, out=np.full(4000,np.nan), where=den_boot>0)
        report[field] = dict(delta=float(factor*diff.sum()/den.sum()), ci95=interval(boot))
    return report


def discordance(rows, candidate):
    changes = {role: dict(gained=0, lost=0) for role in ("focal", "second", "pair")}
    for row in rows:
        before = row["branches"]["birdnet"]["target"]
        after = row["branches"][candidate]["target"]
        for role, counts in changes.items():
            required = ("focal", "second") if role == "pair" else (role,)
            if any(before[key] is None for key in required):
                continue
            native_hit = all(before[key]["hit"] for key in required)
            new_hit = all(after[key]["hit"] for key in required)
            counts["gained"] += int(new_hit and not native_hit)
            counts["lost"] += int(native_hit and not new_hit)
    return changes


def summarize(predictions, lock):
    panels = defaultdict(list)
    for p in predictions:
        panels[p["panel"]].append(p)
        if p["panel"] in ("xc_annotations", "ceb_phones", "sonoma_minutes") and (
            p.get("pair_kind") == "interval_overlap" and overlap_duration(p) >= 0.1 and p["second"]
        ):
            panels["phone_confirmed_overlap"].append(p)
        if p["panel"] in ("xc_italy", "xc_intl") and p["scope"] == "file" and p["second"]:
            panels["phone_file_pair"].append(p)
        if p["panel"] in ("xc_italy", "xc_intl", "xc_italy_focal") and p["scope"] == "file":
            panels["phone_file_focal"].append(p)
    report = {}
    for panel, rows in panels.items():
        grouped = defaultdict(list)
        for row in rows:
            grouped[row["group"]].append(row)
        summary = {k:{g:totals(sub, k) for g,sub in grouped.items()} for k in lock["variants"]}
        report[panel] = dict(records=len(rows), audio_files=len({p["audio"] for p in rows}),
            groups=len(grouped), countries=sorted({p["country"] for p in rows}),
            variants={k:totals(rows,k) for k in lock["variants"]},
            discordance={k:discordance(rows,k) for k in lock["variants"] if k != "birdnet"},
            paired_delta={k:compare(list(grouped), v, summary["birdnet"]) for k,v in summary.items()
                          if k != "birdnet"})
    return report


def evaluate(args, rows):
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if lock["files"] != locks(args) or lock["scope_count"] != len(rows):
        raise ValueError("Evaluation inputs changed after the lock")
    inventory(rows, args.root)
    weights = load_weights(args.weights)
    net = BirdnetFeatures(args.models)
    if RESULT.exists() or PREDICTIONS.exists():
        raise FileExistsError("Use the existing test output for all reporting")
    marker = args.root.parent / "head-test-opened.json"
    with marker.open("x", encoding="utf-8") as stream:
        json.dump(dict(started=now(), lock=sha(LOCK)),stream)
    by_audio = defaultdict(list)
    for row in frozen_order(rows):
        by_audio[row["audio"]].append(row)
    predictions = []
    for i, (rel, records) in enumerate(by_audio.items(), 1):
        predictions.extend(classify_file(net, weights, records, args.root / rel))
        if i % 100 == 0:
            print(f"Evaluated {i}/{len(by_audio)} recordings", flush=True)
    blob = "".join(json.dumps(p, ensure_ascii=False, separators=(",",":")) + "\n" for p in predictions)
    tmp = PREDICTIONS.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(blob.encode("utf-8"), compresslevel=6, mtime=0))
    os.replace(tmp,PREDICTIONS)
    dump(RESULT, dict(finished=now(), lock_sha256=sha(LOCK), predictions_sha256=sha(PREDICTIONS),
                      selected=lock["selected"], panels=summarize(predictions, lock)))


def replay():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    if result["lock_sha256"] != sha(LOCK) or result["predictions_sha256"] != sha(PREDICTIONS):
        raise ValueError("Frozen artifacts or test predictions changed")
    with gzip.open(PREDICTIONS, "rt", encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    regenerated = summarize(rows, lock)
    if regenerated != result["panels"] or len(rows) != lock["scope_count"]:
        raise ValueError("Metrics differ from the committed one-pass output")
    print(f"Verified {len(rows)} test records and {len(lock['variants'])} branches from stored predictions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("replay", help="Verify saved metrics without opening any test audio")
    for action in ("freeze", "evaluate"):
        command = commands.add_parser(action)
        command.add_argument("--weights", type=Path, required=True)
        command.add_argument("--root", type=Path, required=True)
        command.add_argument("--models", type=Path, required=True)
        command.add_argument("--development", type=Path, required=True)
        command.add_argument("manifests", type=Path, nargs="+")
    args = parser.parse_args()
    if args.command == "replay":
        replay()
    else:
        rows = collect(args.manifests)
        if args.command == "freeze":
            freeze(args, rows)
        else:
            evaluate(args, rows)
