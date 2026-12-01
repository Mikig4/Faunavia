"""Rebuild the selected natural PteroSet bursts and their human annotations."""

import argparse
import concurrent.futures
import csv
import hashlib
import io
import json
import struct
import wave
import zlib
from collections import defaultdict
from datetime import datetime
from pathlib import Path, PurePosixPath

from corpus10k_temporal_ena import (
    catalogue_file,
    decompress_member,
    directory,
    download_range,
    longest_overlap,
    replace_bytes,
)


RECORD_ID = 24290526
SOURCE = f"https://zenodo.org/records/{RECORD_ID}"
RECORD = f"https://zenodo.org/api/records/{RECORD_ID}"
TARGETS = (
    ("PPA1", "G6384_20240220.wav"),
    ("MAP1", "Z6-G047_05-28_tlapse.wav"),
    ("MAP1", "Z5-G034_06-03_tlapse.wav"),
    ("MAP1", "P6-G026_06-05_tlapse.wav"),
)
CAPTURE_COUNT = 22
UNRESOLVED_LABELS = frozenset(("Picidae", "Psittacidae sp.", "Tyrannidae sp 1", "–"))
# Spelling and genus variants in the pinned v6 publisher glossary, matched to Aves.
SPECIES_NAMES = {
    "Hypnellus ruficollis": "Hypnelus ruficollis",
    "Icterus cayaensis": "Icterus cayanensis",
    "Megarynchus pitagua": "Megarynchus pitangua",
    "Melanerpes cruentats": "Melanerpes cruentatus",
    "Mesembrinibis cayanensis": "Mesembrinibis cayennensis",
    "Milvago chimachima": "Daptrius chimachima",
    "Phaeomyias murina": "Nesotriccus murinus",
    "Ramphoceaenus melanurus": "Ramphocaenus melanurus",
}


def asset(catalogue, entry, local_name):
    return catalogue_file(
        catalogue / local_name,
        entry["links"]["self"],
        entry["size"],
        entry["checksum"].split(":", 1)[1],
    )


def build_plan(root):
    catalogue = root / "catalogue"
    catalogue.mkdir(parents=True, exist_ok=True)
    record = json.loads(catalogue_file(catalogue / "ptero.json", RECORD))
    if record["id"] != RECORD_ID or record["metadata"]["license"]["id"] != "cc-by-4.0":
        raise ValueError("Unexpected PteroSet release or license")
    files = {item["key"]: item for item in record["files"]}
    labels = json.loads(asset(catalogue, files["annotations_species.json"], "ptero-labels-full.json"))
    manifest = asset(catalogue, files["segment_manifest.csv"], "ptero-segment-manifest.csv")
    categories = {item["id"]: item for item in labels["categories"]}
    sounds = {item["id"]: item for item in labels["sounds"]}
    by_sound = defaultdict(list)
    for event in labels["annotations"]:
        by_sound[event["sound_id"]].append(event)

    groups = {target: [] for target in TARGETS}
    for row in csv.DictReader(io.StringIO(manifest.decode("utf-8-sig"))):
        key = (row["project"], row["audio_file"])
        if key not in groups:
            continue
        sound_id = int(row["sound_id"])
        sound = sounds[sound_id]
        if (
            PurePosixPath(sound["file_name_path"]).name != key[1]
            or sound["project"] != key[0]
            or str(sound["date_recorded"]) != row["date_recorded"]
        ):
            raise ValueError(f"Different source recording for {row['segment_id']}")
        rate = int(row["source_sample_rate"])
        published_start, published_end = float(row["start_sec_in_file"]), float(row["end_sec_in_file"])
        crossfade = float(row["segment_duration_sec"]) - float(row["segment_stride_sec"])
        start, end = published_start + crossfade, published_end - crossfade
        if (
            rate != sound["sample_rate"]
            or crossfade != (1.0 if key[0] == "PPA1" else 0.0)
            or round(published_start * rate) != int(row["start_sample"])
            or round(published_end * rate) != int(row["end_sample"])
            or not 0 <= published_start <= start < end <= published_end <= sound["duration"]
        ):
            raise ValueError(f"Invalid source offsets for {row['segment_id']}")
        annotations = []
        unresolved = []
        for event in by_sound[sound_id]:
            low, high = float(event["t_min"]), float(event["t_max"])
            if not start <= low < high <= end:
                continue
            category = categories[event["category_id"]]
            label = " ".join(category["species"].split())
            resolved = None if label in UNRESOLVED_LABELS else SPECIES_NAMES.get(label, label)
            interval = {
                "start_s": low - start,
                "end_s": high - start,
                "species": resolved,
                "original_label": category["species"],
                "source_code": category["name"],
                "source_annotation_id": event["anno_id"],
                "low_hz": event["f_min"],
                "high_hz": event["f_max"],
            }
            (annotations if resolved else unresolved).append(interval)
        overlap = longest_overlap(annotations)
        if overlap < 0.1 - 1e-8:
            continue
        segment_id = row["segment_id"]
        groups[key].append(
            {
                "id": f"pteroset:{segment_id}",
                "field_capture_id": segment_id,
                "parent_id": f"pteroset:{key[0]}:{key[1]}",
                "group": f"pteroset/{key[0]}/{row['recorder_id']}",
                "source": "pteroset",
                "source_url": SOURCE,
                "recording_date": datetime.strptime(row["date_recorded"], "%Y%m%d").date().isoformat(),
                "country": "Colombia",
                "recorder": f"AudioMoth {row['recorder_id']}",
                "device_class": "passive_recorder",
                "phone_verified": False,
                "parent_audio_available": True,
                "parent_start_sample": round(start * rate),
                "parent_end_sample": round(end * rate),
                "parent_start_s": start,
                "parent_end_s": end,
                "publisher_window_start_s": published_start,
                "publisher_window_end_s": published_end,
                "excluded_crossfade_s_each_edge": crossfade,
                "sample_rate_hz": rate,
                "species": sorted({event["species"] for event in annotations}),
                "annotations": annotations,
                "unresolved_annotations": unresolved,
                "annotation_source": files["annotations_species.json"]["links"]["self"],
                "segment_manifest_source": files["segment_manifest.csv"]["links"]["self"],
                "annotation_method": "expert_time_frequency_boxes",
                "annotation_scope": "species_intervals_contained_in_non_crossfaded_capture",
                "annotation_timebase": "supplied_audio",
                "natural_overlap": True,
                "max_natural_overlap_s": round(overlap, 6),
                "license": "CC BY 4.0",
            }
        )
    selected = [row for rows in groups.values() for row in rows]
    if len(selected) != CAPTURE_COUNT or len({row["id"] for row in selected}) != CAPTURE_COUNT:
        raise ValueError("Unexpected selected capture identities in the pinned release")
    for rows in groups.values():
        rows.sort(key=lambda row: row["parent_start_sample"])
        if any(first["parent_end_sample"] > second["parent_start_sample"] for first, second in zip(rows, rows[1:])):
            raise ValueError("Two selected captures share source samples")
    replace_bytes(root / "plan.jsonl", "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in selected).encode("utf-8"))
    attribution = ", ".join(creator.get("person_or_org", creator)["name"] for creator in record["metadata"]["creators"])
    return files, attribution, groups


def original_audio(root, key, member, entry, span):
    project, name = key
    relative = Path("source", "pteroset", project, name)
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".zip.part")
    spec = {
        "archive_url": entry["links"]["self"],
        "archive_member": member.filename,
        "archive_bytes": entry["size"],
        "archive_offset": member.header_offset,
        "archive_member_compressed_bytes": member.compress_size,
        "archive_member_compression": member.compress_type,
    }
    if target.is_file():
        raw = target.read_bytes()
        if len(raw) == member.file_size and zlib.crc32(raw) == member.CRC:
            return relative, raw
    compressed = download_range(spec, partial, span=span)
    try:
        raw = decompress_member(spec, compressed)
        if len(raw) != member.file_size or zlib.crc32(raw) != member.CRC:
            raise ValueError(f"CRC mismatch: {member.filename}")
    except (ValueError, zlib.error, struct.error):
        partial.unlink(missing_ok=True)
        raise
    replace_bytes(target, raw)
    partial.unlink(missing_ok=True)
    return relative, raw


def materialize(root, key, rows, entry, member, attribution, span):
    relative, raw = original_audio(root, key, member, entry, span)
    parent_sha = hashlib.sha256(raw).hexdigest()
    output = root / "audio" / "pteroset" / key[0]
    output.mkdir(parents=True, exist_ok=True)
    with wave.open(io.BytesIO(raw)) as media:
        rate, channels, width = media.getframerate(), media.getnchannels(), media.getsampwidth()
        for row in rows:
            start, end = row["parent_start_sample"], row["parent_end_sample"]
            if rate != row["sample_rate_hz"] or end > media.getnframes():
                raise ValueError(f"Published WAV does not fit {row['field_capture_id']}")
            media.setpos(start)
            pcm = media.readframes(end - start)
            if len(pcm) != (end - start) * channels * width:
                raise ValueError(f"Truncated source PCM for {row['field_capture_id']}")
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as clip:
                clip.setparams((channels, width, rate, 0, "NONE", "not compressed"))
                clip.writeframes(pcm)
            payload = buffer.getvalue()
            path = output / (row["field_capture_id"] + ".wav")
            replace_bytes(path, payload)
            yield {
                **row,
                "audio": path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
                "parent_audio": relative.as_posix(),
                "parent_audio_sha256": parent_sha,
                "archive_url": entry["links"]["self"],
                "archive_member": member.filename,
                "archive_crc32": f"{member.CRC:08x}",
                "channels": channels,
                "duration_s": (end - start) / rate,
                "attribution": attribution,
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--range-mib", type=int, default=4)
    parser.add_argument("--workers", type=int, default=1, help="Number of different publisher ZIP members to transfer concurrently")
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    if args.range_mib < 1 or args.workers < 1:
        parser.error("--range-mib and --workers must be positive")
    root = args.output
    files, attribution, groups = build_plan(root)
    print(f"{sum(len(rows) for rows in groups.values())} captures from {len(groups)} parent members", flush=True)
    if args.plan_only:
        return 0
    journal = root / "verified.jsonl"
    verified = {}
    planned = {row["id"]: row for rows in groups.values() for row in rows}
    if journal.is_file():
        with journal.open(encoding="utf-8") as source:
            for line in source:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                plan = planned.get(row["id"])
                if plan is None or any(row.get(field) != plan[field] for field in ("parent_start_sample", "parent_end_sample", "annotations")):
                    continue
                audio = root / row["audio"]
                if audio.is_file() and hashlib.sha256(audio.read_bytes()).hexdigest() == row["sha256"]:
                    verified[row["id"]] = row
    replace_bytes(journal, "".join(json.dumps(verified[key], ensure_ascii=False) + "\n" for key in sorted(verified)).encode("utf-8"))
    pending = {key: [row for row in rows if row["id"] not in verified] for key, rows in groups.items()}
    archives = {
        project: directory(root / "catalogue", files[project + ".zip"], suffix=".wav")
        for project in sorted({key[0] for key, rows in pending.items() if rows})
    }
    span = args.range_mib * 1024 * 1024
    failures = 0

    def acquire_member(key, rows):
        project, name = key
        return list(materialize(root, key, rows, files[project + ".zip"], archives[project][name], attribution, span))

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(acquire_member, key, rows): key for key, rows in pending.items() if rows}
        for future in concurrent.futures.as_completed(futures):
            try:
                verified.update((row["id"], row) for row in future.result())
            except (OSError, ValueError, RuntimeError) as error:
                failures += 1
                print(f"FAILED {futures[future][1]}: {error}", flush=True)
            replace_bytes(journal, "".join(json.dumps(verified[key], ensure_ascii=False) + "\n" for key in sorted(verified)).encode("utf-8"))
            print(f"Verified {len(verified)} captures", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
