"""Acquire fresh Sonoma LG minutes with human-annotated times."""
import argparse
import csv
import io
import json
import re
import tempfile
import wave
import zipfile
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from head_features import BirdnetFeatures, wav_windows, write_features
from head_holdout import (
    CC_BY, ID_SONOMA, SONOMA, SONOMA_REFERENCE, SONOMA_ZIP, archive_directory, member_data, rows, sha,
)

HERE = Path(__file__).resolve().parent
TEMP = Path(tempfile.gettempdir())
ONSET_SOURCE = SONOMA_REFERENCE + "CNN_post-processing/data/gvData.RData"
ROI_SOURCE = SONOMA_REFERENCE + "CNN_melspec_and_inference/ROI_CSV.zip"
METHOD_SOURCE = "https://doi.org/10.1016/j.ecoinf.2023.102065"
AUTHORS = "Matthew Clark, Leonardo Salas, Shrishail Baligar, Colin Quinn"
DEVELOPMENT_SPLITS = {"train", "tune", "calibration"}


def historical_minutes():
    return {
        hit.group()
        for path in HERE.glob("*.json")
        if not path.name.startswith("onset_")
        for hit in ID_SONOMA.finditer(path.read_text(encoding="utf-8-sig"))
    }


def development_groups(path):
    with np.load(path) as arrays:
        groups = arrays["group_id"]
        splits = arrays["split"]
        return {
            group: np.unique(splits[groups == group]).item()
            for group in np.unique(groups)
            if group.startswith("LG/")
        }


def expert_onsets(path, allowed):
    mapping = json.loads((HERE / "temporal-phones.json").read_text(encoding="utf-8"))["species_codes"]
    mapping.update(WEME="Sturnella neglecta", PIWO="Dryocopus pileatus", WITU="Meleagris gallopavo")
    recordings = defaultdict(list)
    for row in rows(path):
        filename = row["RegistryName"]
        if filename not in allowed or not row["secs"]:
            continue
        start = float(row["secs"])
        if 0 <= start < 60:
            recordings[filename].append({
                "species": mapping.get(row["species"]), "species_code": row["species"],
                "start_s": start, "end_s": None, "resolution_s": 1,
                "annotation_method": "expert citizen scientist reviewed soundscape",
                "annotation_source": ONSET_SOURCE, "call": row["call"], "record_id": row["recno"],
            })
    return recordings


def validated_intervals(path, allowed):
    intervals = defaultdict(list)
    with zipfile.ZipFile(path) as archive:
        for member in sorted(name for name in archive.namelist() if name.endswith(".csv")):
            with io.TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    filename = row["filename"]
                    if filename not in allowed or row["vote"] != "present" or not row["species"]:
                        continue
                    start, end = float(row["x1"]), float(row["x2"])
                    if 0 <= start < end <= 60.25:
                        intervals[filename].append({
                            "species": row["species"], "species_code": row["birdcode"],
                            "start_s": start, "end_s": end,
                            "low_hz": float(row["y1"]), "high_hz": float(row["y2"]),
                            "annotation_method": row["method"], "validation": row["type"],
                            "annotation_source": ROI_SOURCE, "annotation_table": member,
                            "annotation_id": row["ID"],
                        })
    return intervals


def populate(work, cache, index_cache, prior_features):
    audio = work / "sonoma"
    audio.mkdir(parents=True, exist_ok=True)
    history = historical_minutes()
    old_deployments = {minute[:15] for minute in history}
    old_groups = development_groups(prior_features)
    members = archive_directory(index_cache, SONOMA_ZIP)
    allowed = {
        name for name in members
        if ID_SONOMA.fullmatch(Path(name).stem) and Path(name).stem not in history
    }
    onset_csv = cache / "gvedf.csv"
    raw_onsets = cache / "gvData.RData"
    roi_zip = cache / "ROI_CSV.zip"
    onsets = expert_onsets(onset_csv, allowed)
    intervals = validated_intervals(roi_zip, allowed)

    def stage(filename):
        path = audio / filename
        member = members[filename]
        if path.is_file():
            contents = path.read_bytes()
        else:
            contents = member_data(SONOMA_ZIP, member)
        if len(contents) != member.file_size or zlib.crc32(contents) != member.CRC:
            raise ValueError(f"WAV checksum mismatch: {filename}")
        with wave.open(io.BytesIO(contents)) as original:
            frames = original.getnframes()
            rate = original.getframerate()
            if (rate, original.getnchannels(), original.getsampwidth()) != (44100, 1, 2):
                raise ValueError(f"Unexpected WAV format: {filename}")
            pcm_sha256 = sha(original.readframes(frames))
        if not path.is_file():
            partial = path.with_suffix(".partial")
            partial.write_bytes(contents)
            partial.replace(path)
        phone = filename[:8]
        group = f"LG/{phone}"
        print(f"Acquired {filename}", flush=True)
        annotations = sorted(onsets[filename], key=lambda event: (event["start_s"], event["species_code"]))
        return {
            "id": path.stem, "group": group, "deployment": filename[:15], "device_id": phone,
            "device": "LG Android smartphone in hard case, external microphone",
            "country": "United States", "date": filename[16:26], "domain": "phone-lg",
            "split": old_groups.get(group, "test_transfer"),
            "deployment_previously_seen": filename[:15] in old_deployments,
            "audio": path.relative_to(work).as_posix(), "sha256": sha(contents),
            "pcm_sha256": pcm_sha256, "size_bytes": len(contents), "sample_rate_hz": rate,
            "duration_s": frames / rate, "license": CC_BY, "attribution": AUTHORS,
            "source": SONOMA, "url": SONOMA_ZIP, "member": member.filename,
            "recording_scope": "positive named onsets at published one-second precision",
            "events": [event for event in annotations if event["species"]],
            "unmapped_events": [event for event in annotations if not event["species"]],
            "intervals": sorted(intervals[filename], key=lambda event: (event["start_s"], event["species"])),
        }

    with ThreadPoolExecutor(max_workers=5) as executor:
        recordings = list(executor.map(stage, sorted(onsets)))
    output = HERE / "onset_sources_sonoma.json"
    manifest = {
        "schema_version": 1, "recording_source": SONOMA, "method_source": METHOD_SOURCE,
        "annotation_sha256": {
            path.name: sha(path.read_bytes()) for path in (onset_csv, raw_onsets, roi_zip)
        },
        "previous_development_sha256": sha(prior_features.read_bytes()),
        "historical_minutes_excluded": len(history),
        "recordings": recordings,
    }
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(Counter(row["split"] for row in recordings), flush=True)
    return manifest


def extract_development(manifest, work, models):
    def windows():
        for recording in manifest["recordings"]:
            if recording["split"] not in DEVELOPMENT_SPLITS:
                continue
            labels = defaultdict(set)
            arrivals = defaultdict(list)
            for event in recording["events"]:
                start = 5 * int(event["start_s"] // 5)
                labels[start].add(event["species"])
                arrivals[start].append((event["start_s"], event["species"]))
            for window in wav_windows(
                work / recording["audio"], sha256=recording["sha256"],
                clip_id=recording["id"], group_id=recording["group"], split=recording["split"],
                domain=recording["domain"], per_window=labels, starts=sorted(labels),
                overlap_known=False,
                provenance={
                    key: recording[key] for key in ("source", "url", "member", "sha256", "license", "deployment")
                } | {"annotation_method": "expert human onset, 1-second resolution", "annotation_source": ONSET_SOURCE},
            ):
                ordered = sorted(arrivals[window.start_sec])
                first_time, species = ordered[0]
                if len({s for t,s in ordered if t == first_time}) == 1:
                    window.primary = species
                    later = [(t,s) for t,s in ordered if t > first_time and s != species]
                    if later:
                        next_time = later[0][0]
                        other = {s for t,s in later if t == next_time}
                        if len(other) == 1:
                            window.secondary = other.pop()
                yield window

    write_features(BirdnetFeatures(models), windows(), work / "new-sonoma.npz")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "features"])
    parser.add_argument("--work", type=Path, default=TEMP / "faunavia-onset-v3")
    parser.add_argument("--cache", type=Path, default=TEMP / "faunavia-sonoma")
    parser.add_argument("--index-cache", type=Path, default=TEMP / "faunavia-head-v1")
    parser.add_argument("--prior-features", type=Path, default=TEMP / "faunavia-head-v2" / "expanded.npz")
    parser.add_argument("--models", type=Path, default=TEMP / "faunavia-bird-eval")
    args = parser.parse_args()
    if args.command == "fetch":
        populate(args.work, args.cache, args.index_cache, args.prior_features)
    else:
        manifest = json.loads((HERE / "onset_sources_sonoma.json").read_text(encoding="utf-8"))
        extract_development(manifest, args.work, args.models)


if __name__ == "__main__":
    main()
