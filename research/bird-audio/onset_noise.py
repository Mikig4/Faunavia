"""Build the third UK smartphone absence panel without scoring its holdout."""

import argparse
import csv
import io
import json
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from tempfile import gettempdir

from head2_noise import audio_identity, clip_bytes, load_cached, load_json, write_json
from head_warblr import ARCHIVE, LABELS, LABEL_SHA, SIZE, TAIL, DirectoryTail, digest


HERE = Path(__file__).resolve().parent
TEMP = Path(gettempdir())
WORK = TEMP / "faunavia-onset-v3"
SEED = "faunavia-onset-v3/warblr-negative/v1"
PARTITIONS = {"test": 400, "tune": 125, "calibration": 125, "train": 465}
DOMAIN = "phone-warblr-negative"
PANEL = "Warblr-negative-v3"
SOURCE = "https://ia803206.us.archive.org/31/items/warblrb10k_public/warblrb10k_public_wav.zip"
HISTORICAL = (
    ("head-test-lock.json", "head-warblr.json", "faunavia-head-v1/holdout", 360),
    ("head2-test-lock.json", "head2-noise-test.json", "faunavia-head-v2/holdout", 180),
    ("head2-test-lock.json", "head2-noise-development.json", "faunavia-head-v2/noise-source/development", 300),
)


def historical_rows():
    rows = []
    locks = {}
    for lock, manifest, directory, count in HISTORICAL:
        blob = (HERE / manifest).read_bytes().replace(b"\r\n", b"\n")
        locks[manifest] = digest(blob)
        lock_data = load_json(HERE / lock)
        if locks[manifest] != (lock_data.get("files") or lock_data["inputs"])[manifest]:
            raise ValueError(f"Historical manifest differs from its test lock: {manifest}")
        records = json.loads(blob)["recordings"]
        if len(records) != count:
            raise ValueError(f"Unexpected historical count: {manifest}")
        for row in records:
            if "pcm_sha256" not in row:
                original = (TEMP / directory / row["audio"]).read_bytes()
                if digest(original) != row["sha256"]:
                    raise ValueError(f"Historical WAV hash mismatch: {row['id']}")
                _, row["pcm_sha256"] = audio_identity(original)
        rows.extend(records)
    for field in ("id", "sha256", "pcm_sha256"):
        if len({row[field] for row in rows}) != len(rows):
            raise ValueError(f"Duplicate historical Warblr recording by {field}")
    return rows, locks


def split_plan(labels, historical, locks):
    if digest(labels) != LABEL_SHA:
        raise ValueError("Unexpected Warblr label table")
    reader = csv.DictReader(io.StringIO(labels.decode("utf-8-sig")))
    absent = {row["itemid"] for row in reader if row["datasetid"] == "warblrb10k" and row["hasbird"] == "0"}
    old_ids = {row["id"] for row in historical}
    if len(absent) != 1955 or not old_ids <= absent:
        raise ValueError("Unexpected historical or published absence inventory")
    eligible = sorted(absent - old_ids, key=lambda identifier: digest(f"{SEED}/{identifier}".encode()))
    if len(eligible) != sum(PARTITIONS.values()):
        raise ValueError("Warblr split does not partition the entire unseen absence inventory")
    offset = 0
    partitions = {}
    for split, count in PARTITIONS.items():
        partitions[split] = eligible[offset:offset + count]
        offset += count
    return dict(seed=SEED, split_counts=PARTITIONS, partitions=partitions, label="hasbird=0",
                source="Warblr / DCASE 2018 Bird Audio Detection",
                documentation="https://dcase.community/challenge2018/task-bird-audio-detection",
                audio=ARCHIVE, archive_md5="7b6b63ac88268f2bbe533435dbc03a77", labels=LABELS,
                labels_sha256=LABEL_SHA, corpus_absent_count=len(absent), excluded_manifest_sha256=locks,
                excluded_recording_count=len(old_ids), license="CC BY 4.0",
                license_url="https://creativecommons.org/licenses/by/4.0/",
                attribution="Dan Stowell and Warblr users", source_period="2015–2016",
                group_definition="Recording identity; collector did not publish recorder, device, session or site IDs.")


def audio_root(work, split):
    return work / ("holdout" if split == "test" else "noise-source/development")


def prepare(work, source, workers):
    cache = work / "noise-source"
    cache.mkdir(parents=True, exist_ok=True)
    legacy = TEMP / "faunavia-head-v1"
    historical, locks = historical_rows()
    labels = load_cached(cache / "warblr-labels.csv", legacy / "warblr-labels.csv", LABELS)
    plan = split_plan(labels, historical, locks)
    plan_path = work / "onset_noise_split.json"
    if plan_path.is_file() and load_json(plan_path) != plan:
        raise ValueError("Previous Warblr split plan differs from frozen design")
    write_json(plan_path, plan)
    print(f"Frozen before inference: {plan['split_counts']}", flush=True)
    tail = load_cached(cache / "warblr-central.zip", legacy / "warblr-central.zip",
                       source, (SIZE - TAIL, SIZE - 1))
    with zipfile.ZipFile(DirectoryTail(tail)) as archive:
        members = {Path(m.filename).stem: m for m in archive.infolist() if m.filename.endswith(".wav")}
    for split in ("test", "train"):
        (audio_root(work, split) / "warblr").mkdir(parents=True, exist_ok=True)

    def retrieve(split, identifier):
        relative = f"warblr/{identifier}.wav"
        blob = clip_bytes(audio_root(work, split) / relative, members[identifier], source)
        duration, pcm_hash = audio_identity(blob)
        return dict(id=identifier, group=f"Warblr/{identifier}", split=split, scope="file",
                    country="United Kingdom", panel=PANEL, audio=relative, start_s=0, end_s=duration,
                    focal=None, second=None, truth=[], exhaustive=True, sha256=digest(blob),
                    pcm_sha256=pcm_hash, label="hasbird=0", noise_type=None)

    retrieved = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [pool.submit(retrieve, split, identifier) for split, ids in plan["partitions"].items()
                   for identifier in ids]
        for completed in as_completed(pending):
            row = completed.result()
            retrieved[row["id"]] = row
            if len(retrieved) % 50 == 0:
                print(f"Verified {len(retrieved)}/{len(pending)} WAVs", flush=True)

    # The split assignment is immutable. Drop an exact duplicate deterministically from the
    # later partition, or drop it outright if the recording already appeared in a past run.
    seen = {field: {row[field]: row["id"] for row in historical} for field in ("sha256", "pcm_sha256")}
    excluded = []
    accepted = {split: [] for split in PARTITIONS}
    for split, ids in plan["partitions"].items():
        for identifier in ids:
            row = retrieved[identifier]
            matched = {field: seen[field][row[field]] for field in seen if row[field] in seen[field]}
            if matched:
                excluded.append(dict(id=identifier, split=split, exact_duplicates=matched))
                continue
            accepted[split].append(row)
            for field in seen:
                seen[field][row[field]] = identifier

    metadata = {k: v for k, v in plan.items() if k != "partitions"}
    metadata.update(deduplication=["source ID", "WAV SHA-256", "decoded PCM SHA-256 with format"],
                    exclusions=excluded, counts={split: len(rows) for split, rows in accepted.items()},
                    plan_sha256=digest(plan_path.read_bytes()), domain=DOMAIN)
    dev = [row for split, rows in accepted.items() if split != "test" for row in rows]
    if len(accepted["test"]) < 300:
        raise ValueError("Insufficient disjoint Warblr holdout recordings")
    write_json(HERE / "onset_noise_test.json", dict(metadata, recordings=accepted["test"]))
    write_json(HERE / "onset_noise_development.json", dict(metadata, recordings=dev))
    duration = sum(row["end_s"] for row in accepted["test"]) / 60
    print(f"Accepted {metadata['counts']}; held out {duration:.2f} minutes; {len(excluded)} duplicates", flush=True)


def extract(work, models, batch_size):
    import numpy as np
    from scipy.special import expit

    from head_features import INPUTS, WINDOW_SECONDS, BirdnetFeatures, wav_windows, write_features
    from head_train import OPERATING_LOGIT, THRESHOLD, activity, merge_events

    manifest = load_json(HERE / "onset_noise_development.json")
    plan_path = work / "onset_noise_split.json"
    plan = load_json(plan_path)
    eligible = {identifier: split for split, ids in plan["partitions"].items() if split != "test"
                for identifier in ids}
    recordings = {row["id"]: row for row in manifest["recordings"]}
    counts = Counter(row["split"] for row in recordings.values())
    if (digest(plan_path.read_bytes()) != manifest["plan_sha256"] or plan["seed"] != SEED
            or counts != {k: v for k, v in manifest["counts"].items() if k != "test"}
            or len(recordings) != len(manifest["recordings"])
            or not set(recordings) <= eligible.keys()
            or any(row["split"] != eligible[identifier] for identifier, row in recordings.items())):
        raise ValueError("Development data are inconsistent with the frozen split")

    def windows():
        for row in recordings.values():
            split, identifier = row["split"], row["id"]
            relative = f"warblr/{identifier}.wav"
            if row["audio"] != relative or row["label"] != "hasbird=0":
                raise ValueError(f"Unexpected source data for {identifier}")
            starts = [start for start in range(0, int(row["end_s"]) + 1, WINDOW_SECONDS)
                      if start == 0 or row["end_s"] - start >= 0.25]
            provenance = dict(source="Warblr", id=identifier, sha256=row["sha256"],
                              pcm_sha256=row["pcm_sha256"], source_label="hasbird=0", noise_type=None,
                              scope="all BirdNET Aves classes", annotation=manifest["labels"],
                              source_period=manifest["source_period"], license=manifest["license"],
                              attribution=manifest["attribution"])
            for window in wav_windows(audio_root(work, split) / relative, sha256=row["sha256"],
                                      clip_id=identifier, group_id=row["group"], split=split,
                                      domain=DOMAIN, provenance=provenance, overlap_known=True, starts=starts):
                window.quality = "strong_scoped"
                yield window

    ledger = []
    summary = {}

    def supervise(arrays):
        aves = np.char.lower(arrays["taxonomy"].astype(str)) == "aves"
        if not aves.any() or aves.all():
            raise ValueError("Unexpected BirdNET taxon groups")
        arrays["labels"][:, aves] = 0
        peak_logit = arrays["logits"][:, aves].max(axis=1)
        native_peak = expit(peak_logit)
        train = arrays["split"] == "train"
        above = peak_logit >= np.float32(OPERATING_LOGIT)
        weights = np.ones(len(train), dtype=np.float32)
        weights[train & above] = 2.0
        weights[train & (native_peak >= 0.75)] = 3.0
        arrays["noise_train_weight"] = weights

        canonical_indices = {name: j for j, name in enumerate(arrays["labels_names"])}
        for split in counts:
            rows = np.flatnonzero(arrays["split"] == split)
            index = {}
            for i, j in activity(arrays, rows, arrays["logits"][rows]):
                identifier = str(arrays["clip_id"][i])
                row = recordings[identifier]
                species = str(arrays["labels_names"][j])
                probability = float(expit(arrays["logits"][i, j]))
                key = (i, species)
                if key not in index or probability > index[key]["native_probability"]:
                    index[key] = dict(id=identifier, split=split, species=species,
                                      start_s=float(arrays["start_sec"][i]), end_s=float(arrays["end_sec"][i]),
                                      native_probability=probability, threshold=THRESHOLD,
                                      source_label="hasbird=0", label_source=manifest["labels"], noise_type=None,
                                      sha256=row["sha256"], pcm_sha256=row["pcm_sha256"])
            proposals = {(i, canonical_indices[species]): "negative" for i, species in index}
            events = merge_events(arrays, proposals)["negative"]
            seconds = sum(row["end_s"] for row in recordings.values() if row["split"] == split)
            summary[split] = dict(files=counts[split], minutes=seconds / 60, windows=len(rows),
                                  native_false_windows=len(index), native_false_events=events,
                                  native_fp_per_min=events / (seconds / 60),
                                  files_with_native_false=len({entry["id"] for entry in index.values()}),
                                  weights=dict(Counter(map(int, weights[rows]))))
            ledger.extend(index.values())

    output = work / "new-noise.npz"
    write_features(BirdnetFeatures(models), windows(), output, batch_size, prepare_metadata=supervise)
    write_json(HERE / "onset_noise_confusions.json",
               dict(model="BirdNET+ 3.0", threshold=THRESHOLD,
                    scope="Development only; adjacent 5-second false windows of same class form one event",
                    model_sha256=INPUTS["bn3.onnx"]["sha256"], summary=summary, confusions=ledger))
    print(json.dumps(summary, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "extract"))
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--models", type=Path, default=TEMP / "faunavia-bird-eval")
    parser.add_argument("--source", default=SOURCE, help="Published Warblr ZIP or an Archive.org mirror")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args()
    if args.workers < 1 or args.batch_size < 1:
        parser.error("--workers and --batch-size must be positive")
    if args.stage == "prepare":
        prepare(args.work, args.source, args.workers)
    else:
        extract(args.work, args.models, args.batch_size)


if __name__ == "__main__":
    main()
