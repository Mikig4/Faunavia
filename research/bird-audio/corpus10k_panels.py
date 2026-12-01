"""Verify whole released members with natural overlaps in complementary panels."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import struct
import wave
import zipfile
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

from corpus10k_nbm import DATASET, TEMP, get_overlap, jsonl, species_set, write_manifest
from corpus10k_temporal_ena import decompress_member, download_range, replace_bytes
from corpus10k_xc import is_scientific_name


HERE = Path(__file__).resolve().parent
CACHE = TEMP / "faunavia-corpus10k" / "strong" / "panels"
ROOT = DATASET / "ambientali" / "panels"
SOURCES = {
    "hawaii": ("7078499", "soundscape_data.zip", "CC BY 4.0", "Navine et al.",
               "Wildlife Acoustics Song Meter 2, 4 or Mini; model varies by deployment", 18),
    "hsn": ("7525805", "soundscape_data.zip", "CC BY 4.0", "Clapp et al.",
            "Wildlife Acoustics Song Meter SM2+", 8),
    "pow": ("4656848", "wav_Files.zip", "CC0 1.0", "Chronister et al.", "AudioMoth 1.0", 4),
}
TABLE_MD5 = {
    "hawaii": ("03b5550b6788734c5fe9728a1abc0ca2", "5c21df6024c41556cd334ed3d9efdf42"),
    "hsn": ("0f300f5536784cc34f51f9f42e80756e", "7b534749a91070a9180e7d32be7f3ea9"),
}
POW_PARENT_START = {
    "Recording_1": "2018-04-27T05:32:00-04:00", "Recording_2": "2018-05-08T05:32:00-04:00",
    "Recording_3": "2018-05-28T05:17:00-04:00", "Recording_4": "2018-07-16T06:19:00-04:00",
}
HSN_CONSERVATIVE_GAP = timedelta(hours=24, minutes=10)
MAX_ANNOTATION_ROUNDING_S = 0.01


class DirectorySlice(io.RawIOBase):
    def __init__(self, content, total_bytes):
        self.content = content
        self.total_bytes = total_bytes
        self.position = 0

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = {0: 0, 1: self.position, 2: self.total_bytes}[whence] + offset
        return self.position

    def read(self, length=-1):
        offset = self.position - (self.total_bytes - len(self.content))
        if offset < 0:
            raise OSError("Requested part outside the ZIP directory slice")
        data = self.content[offset:None if length < 0 else offset + length]
        self.position += len(data)
        return data


def directory(cache):
    data = (cache / "audio.tail").read_bytes()
    headers = (cache / "audio.tail.headers").read_text(encoding="utf-8")
    match = re.search(r"(?im)^content-range: bytes (\d+)-(\d+)/(\d+)", headers)
    if not match:
        raise ValueError(f"No publisher range receipt in {cache.name}")
    start, stop, total = map(int, match.groups())
    if stop != total - 1 or len(data) != total - start:
        raise ValueError("Incomplete final ZIP range")
    with zipfile.ZipFile(DirectorySlice(data, total)) as archive:
        members = {Path(item.filename).name.casefold(): item for item in archive.infolist()
                   if item.filename.lower().endswith((".wav", ".flac")) and not item.filename.startswith("__MACOSX/")}
    return members, total


def named_box(name, label, start, end, low, high):
    result = {"species": name if name and is_scientific_name(name) else None,
              "start_s": float(start), "end_s": float(end), "low_hz": float(low), "high_hz": float(high)}
    if result["species"] is None:
        result["original_label"] = label
    return result


def csv_boxes(cache):
    for name, expected in zip(("annotations.csv", "species.csv"), TABLE_MD5[cache.name], strict=True):
        if hashlib.md5((cache / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Publisher MD5 mismatch for {cache.name}/{name}")
    with (cache / "species.csv").open(newline="", encoding="utf-8-sig") as stream:
        names = {row["Species eBird Code"]: row["Scientific Name"] for row in csv.DictReader(stream)}
    with (cache / "annotations.csv").open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            code = row["Species eBird Code"]
            yield row["Filename"].casefold(), named_box(
                names.get(code), code, row["Start Time (s)"], row["End Time (s)"],
                row["Low Freq (Hz)"], row["High Freq (Hz)"],
            )


def powdermill_boxes(cache):
    readme = (cache / "readme.txt").read_text(encoding="utf-8-sig")
    names = dict(re.findall(r"(?m)\t+([A-Z]{4})\t+([A-Z][a-z]+ [a-z]+)\s*$", readme))
    if "EATO" not in names:
        raise ValueError("Missing Powdermill publisher's banding-code dictionary")
    with zipfile.ZipFile(cache / "annotations.zip") as archive:
        for filename in archive.namelist():
            if not filename.endswith(".Table.1.selections.txt"):
                continue
            recording = Path(filename).name.removesuffix(".Table.1.selections.txt").casefold() + ".wav"
            stream = io.StringIO(archive.read(filename).decode("utf-8-sig"))
            for row in csv.DictReader(stream, delimiter="\t"):
                code = row["Species"].strip()
                yield recording, named_box(
                    names.get(code), code, row["Begin Time (s)"], row["End Time (s)"],
                    row["Low Freq (Hz)"], row["High Freq (Hz)"],
                )


def old_audio_names():
    names = set()
    pattern = re.compile(r"(?:UHH_\d+_S\d+_\d{8}_\d{6}\.flac|HSN_\d+_\d{8}_\d{6}\.flac|"
                         r"Recording_\d+_Segment_\d+\.wav)", re.I)
    for path in HERE.iterdir():
        if path.name.startswith("corpus10k_panels") or not path.is_file():
            continue
        if path.name.endswith(".jsonl.gz"):
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                for line in stream:
                    names.update(match.lower() for match in pattern.findall(line))
        elif path.suffix in {".json", ".jsonl"}:
            names.update(match.lower() for match in pattern.findall(path.read_text(encoding="utf-8-sig")))
    return names


def plan(source, cache, old_names):
    record, archive, license_name, author, recorder, limit = SOURCES[source]
    archive_members, archive_bytes = directory(cache)
    annotations = defaultdict(list)
    for name, box in (powdermill_boxes(cache) if source == "pow" else csv_boxes(cache)):
        if 0 <= box["start_s"] < box["end_s"]:
            annotations[name].append(box)
    candidates = []
    counts = Counter({"published_audio_members": len(archive_members), "annotated_files": len(annotations)})
    for name, events in annotations.items():
        if name in old_names:
            counts["known_historical"] += 1
            continue
        member = archive_members.get(name)
        if not member:
            counts["annotation_without_archive_member"] += 1
            continue
        filename = Path(member.filename).name
        parts = filename.split("_")
        site = parts[2] if source == "hawaii" else "Sequoia and Kings Canyon" if source == "hsn" else "Powdermill"
        if source == "hawaii" and site == "S02":
            counts["site_hakalau_excluded"] += 1
            continue
        events.sort(key=lambda event: event["start_s"])
        overlap = get_overlap(events)
        if overlap < 0.1:
            counts["no_overlap_at_100_ms"] += 1
            continue
        identifier = f"{source}:{filename}"
        parent_offset = None
        if source == "pow":
            recording = "_".join(parts[:2])
            parent = f"{source}:{recording}"
            parent_offset = (int(Path(parts[-1]).stem) - 1) * 300
            time = datetime.fromisoformat(POW_PARENT_START[recording]) + timedelta(seconds=parent_offset)
            date, local_time = time.date().isoformat(), time.time().isoformat()
        else:
            parent = identifier
            date = f"{parts[-2][:4]}-{parts[-2][4:6]}-{parts[-2][6:8]}"
            time = Path(parts[-1]).stem
            local_time = f"{time[:2]}:{time[2:4]}:{time[4:6]}"
        candidates.append({
            "id": identifier, "parent_id": parent, "source": source, "source_url": f"https://zenodo.org/records/{record}",
            "license": license_name, "attribution": author, "recorder": recorder, "phone_verified": False,
            "device_class": "passive_recorder", "recording_date": date, "local_time": local_time, "site": site,
            "group": f"{source}/{site}", "audio": f"{source}/{filename}", "archive_member": member.filename,
            "utc_offset": {"hawaii": "-10:00", "hsn": "-07:00", "pow": "-04:00"}[source],
            "archive_url": f"https://zenodo.org/records/{record}/files/{archive}?download=1",
            "archive_offset": member.header_offset, "archive_bytes": archive_bytes,
            "archive_member_compressed_bytes": member.compress_size, "archive_member_compression": member.compress_type,
            "bytes": member.file_size, "archive_crc32": f"{member.CRC:08x}",
            "species": sorted(species_set(events)), "annotations": events,
            "annotation_method": "human_time_frequency_boxes", "annotation_timebase": "released_member",
            "natural_overlap": True, "max_natural_overlap_s": round(overlap, 6),
            "later_entry_while_other_active_100ms": has_later_entry(events),
            "parent_scope": {"pow": "source_continuous_recording", "hsn": "conservative_window",
                             "hawaii": "published_file"}[source],
            "parent_offset_s": parent_offset,
        })
    counts["candidates_with_overlap"] = len(candidates)
    chosen, seen_species, seen_sites, seen_parents = [], set(), set(), set()
    while candidates and len(chosen) < limit:
        row = min(candidates, key=lambda item: (
            item["site"] in seen_sites, -len(set(item["species"]) - seen_species),
            item["archive_member_compressed_bytes"], item["id"],
        ))
        chosen.append(row)
        seen_species.update(row["species"])
        seen_sites.add(row["site"])
        seen_parents.add(row["parent_id"])
        candidates = [item for item in candidates if item["parent_id"] not in seen_parents
                      and (source != "hsn" or start_gap(item, row) >= HSN_CONSERVATIVE_GAP)]
    return chosen, counts


def start_gap(first, second):
    one = datetime.fromisoformat(f"{first['recording_date']}T{first['local_time']}")
    two = datetime.fromisoformat(f"{second['recording_date']}T{second['local_time']}")
    return abs(one - two)


def inspect(raw, row):
    if len(raw) != row["bytes"] or f"{zlib.crc32(raw):08x}" != row["archive_crc32"]:
        raise ValueError("Media differs from the original release member")
    if raw[:4] == b"fLaC" and raw[4] & 127 == 0 and int.from_bytes(raw[5:8], "big") == 34:
        fields = int.from_bytes(raw[18:26], "big")
        rate, frames, channels = fields >> 44, fields & ((1 << 36) - 1), ((fields >> 41) & 7) + 1
    else:
        with wave.open(io.BytesIO(raw), "rb") as wav:
            rate, frames, channels = wav.getframerate(), wav.getnframes(), wav.getnchannels()
            wav.setpos(frames - 1)
            if len(wav.readframes(1)) != channels * wav.getsampwidth():
                raise ValueError("Released WAV ends before its last frame")
    if not rate or not frames:
        raise ValueError("Invalid source duration")
    seconds = frames / rate
    annotations = []
    for box in row["annotations"]:
        if not 0 <= box["start_s"] < min(box["end_s"], seconds):
            raise ValueError("Published annotation has no valid interval in matching audio")
        if box["end_s"] > seconds:
            if box["end_s"] - seconds > MAX_ANNOTATION_ROUNDING_S:
                raise ValueError("Published annotation exceeds matching audio beyond endpoint rounding")
            box = {**box, "source_end_s": box["end_s"], "end_s": seconds}
        annotations.append(box)
    overlap = get_overlap(annotations)
    if overlap < 0.1:
        raise ValueError("No 100 ms overlap between named species within matching audio")
    return {**row, "sha256": hashlib.sha256(raw).hexdigest(),
            "sample_rate_hz": rate, "frames": frames, "channels": channels, "duration_s": seconds,
            "annotations": annotations, "annotation_endpoints_trimmed": sum("source_end_s" in box for box in annotations),
            "max_natural_overlap_s": round(overlap, 6),
            "later_entry_while_other_active_100ms": has_later_entry(annotations)}


def retrieve(cache, root, row):
    path = root / row["audio"]
    if path.is_file():
        try:
            return inspect(path.read_bytes(), row)
        except (ValueError, wave.Error):
            pass
    part = cache / f"{path.name}.member.part"
    member = download_range(row, part, span=2 * 1024 * 1024)
    try:
        raw = decompress_member(row, member)
        result = inspect(raw, row)
    except (ValueError, wave.Error, struct.error, zlib.error):
        part.unlink(missing_ok=True)
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_bytes(path, raw)
    part.unlink(missing_ok=True)
    return result


def release(root):
    seen = set()
    for path in [DATASET / "recordings.jsonl.gz", *HERE.glob("corpus10k_*.jsonl.gz")]:
        if path.is_file() and path.name != "corpus10k_panels.jsonl.gz":
            seen.update(row["sha256"] for row in jsonl(path) if row.get("sha256"))
    old_names = old_audio_names()
    verified, statistics = [], {}
    for source in SOURCES:
        rows, counts = plan(source, CACHE / source, old_names)
        medium = []
        for row in rows:
            path = root / row["audio"]
            if not path.is_file():
                counts["selected_media_missing"] += 1
                continue
            row = inspect(path.read_bytes(), row)
            if row["sha256"] in seen:
                counts["same_media_excluded"] += 1
                continue
            seen.add(row["sha256"])
            medium.append(row)
        counts["selected_parents"] = len(rows)
        counts["verified_parents"] = len(medium)
        counts["human_boxes"] = sum(len(row["annotations"]) for row in medium)
        counts["annotation_endpoints_trimmed"] = sum(row["annotation_endpoints_trimmed"] for row in medium)
        counts["named_species"] = len(set().union(*(set(row["species"]) for row in medium)))
        counts["later_entry_during_other_call"] = sum(row["later_entry_while_other_active_100ms"] for row in medium)
        statistics[source] = dict(counts)
        verified.extend(medium)
    if len(verified) != len({row["parent_id"] for row in verified}):
        raise ValueError("Duplicate recording parent in the panel")
    target = HERE / "corpus10k_panels.jsonl.gz"
    write_manifest(target, verified)
    result = {
        "audio_root": str(root), "manifest_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "files": len(verified), "bytes": sum(row["bytes"] for row in verified),
        "hours": round(sum(row["duration_s"] for row in verified) / 3600, 6),
        "species": len(set().union(*(set(row["species"]) for row in verified))),
        "sources": statistics,
    }
    (HERE / "corpus10k_panels_summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


def has_later_entry(events):
    active = []
    for event in events:
        if not event["species"]:
            continue
        start = event["start_s"]
        active = [other for other in active if other["end_s"] >= start + 0.1]
        if any(other["species"] != event["species"] and start >= other["start_s"] + 0.1
               and event["end_s"] >= start + 0.1 for other in active):
            return True
        active.append(event)
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=(*SOURCES, "release"))
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    if args.source == "release":
        release(ROOT)
        return
    cache = CACHE / args.source
    rows, counts = plan(args.source, cache, old_audio_names())
    print(args.source, dict(counts), "selected", len(rows), sum(row["bytes"] for row in rows), "bytes", flush=True)
    if args.plan_only:
        print([(row["id"], len(row["species"]), row["site"]) for row in rows], flush=True)
        return
    target = cache / "verified.jsonl.gz"
    results = {r["id"]: r for r in jsonl(target)} if target.is_file() else {}
    failures = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = {pool.submit(retrieve, cache, ROOT, row): row["id"] for row in rows}
        for job in as_completed(pending):
            try:
                row = job.result()
            except (OSError, ValueError, RuntimeError, wave.Error, struct.error, zlib.error) as error:
                failures[pending[job]] = str(error)
                print(pending[job], error, flush=True)
                continue
            results[row["id"]] = row
            write_manifest(target, results.values())
            print(row["id"], "verified", len(results), flush=True)
    (cache / "summary.json").write_text(json.dumps({
        "counts": dict(counts), "planned": len(rows), "verified": len(results), "failures": failures,
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
