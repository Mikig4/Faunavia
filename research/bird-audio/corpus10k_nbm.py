"""Acquire NBM release members whose byte identity and timing can be verified."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import struct
import tempfile
import time
import wave
import zipfile
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from corpus10k_scapes import species_codes
from corpus10k_xc import archive_rows, historical_ids, media_license_url


HERE = Path(__file__).resolve().parent
TEMP = Path(tempfile.gettempdir())
TABLES = TEMP / "faunavia-onset-v3"
DATASET = Path(os.environ["LOCALAPPDATA"]) / "Faunavia" / "datasets" / "uccelli-10k"
ROOT = DATASET / "ambientali" / "nbm"
MIRROR = "https://storage.googleapis.com/esp-data-274503/nocturnal_bird_migration/"
RELEASE = "https://zenodo.org/records/17573913"
ZIP_URL = f"{RELEASE}/files/zenodo_nbm_db.zip?download=1"
ZIP_SIZE = 14982302793
TAIL_SHA256 = "edbdc42370de8512199f65fba62bb14f9f705038c80aea098615bf015a2de2e8"
SPLITS = ("train_nonxc", "train_xc", "test")


class DirectorySlice(io.RawIOBase):
    """Provide the verified end of the published ZIP to the standard ZIP reader."""

    def __init__(self, path):
        self.data = path.read_bytes()
        if hashlib.sha256(self.data).hexdigest() != TAIL_SHA256:
            raise ValueError("Unexpected NBM ZIP central-directory slice")
        self.position = 0

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = {0: 0, 1: self.position, 2: ZIP_SIZE}[whence] + offset
        return self.position

    def read(self, length=-1):
        offset = self.position - (ZIP_SIZE - len(self.data))
        if offset < 0:
            raise OSError("Requested range lies outside the verified ZIP directory")
        stop = None if length < 0 else offset + length
        result = self.data[offset:stop]
        self.position += len(result)
        return result


def jsonl(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def read_table(path, delimiter=",", encoding="utf-8-sig"):
    with path.open(encoding=encoding, newline="") as stream:
        yield from csv.DictReader(stream, delimiter=delimiter)


def parse_boxes(selection_table, accepted_species):
    events = []
    for row in csv.DictReader(io.StringIO(selection_table), delimiter="\t"):
        start, stop = float(row["Begin Time (s)"]), float(row["End Time (s)"])
        if not (math.isfinite(start) and math.isfinite(stop) and 0 <= start < stop):
            continue
        label = row["Species"].strip()
        name = " ".join(label.split()[:2])
        event = {"start_s": start, "end_s": stop, "species": name if name in accepted_species else None}
        for field, column in (("low_hz", "Low Frequency (Hz)"), ("high_hz", "High Frequency (Hz)")):
            if row[column] and math.isfinite(value := float(row[column])):
                event[field] = value
        if event["species"] is None:
            event["original_label"] = label
        events.append(event)
    return sorted(events, key=lambda event: (event["start_s"], event["end_s"], event["species"] or ""))


def species_set(events):
    return {event["species"] for event in events if event["species"]}


def get_overlap(events):
    active = []
    duration = 0.0
    for event in events:
        if event["species"] is None:
            continue
        start = event["start_s"]
        active = [other for other in active if other["end_s"] > start]
        for other in active:
            if other["species"] != event["species"]:
                duration = max(duration, min(other["end_s"], event["end_s"]) - start)
        active.append(event)
    return duration


def prior_sources():
    ids, _ = historical_ids()
    hashes = set()
    for path in (DATASET / "recordings.jsonl.gz", HERE / "corpus10k_scapes_acquired.jsonl.gz",
                 HERE / "corpus10k_strong.jsonl.gz"):
        if not path.is_file():
            continue
        for row in jsonl(path):
            if row.get("source") == "nbm":
                continue
            identity = str(row.get("id", ""))
            if identity.startswith("XC") and identity[2:].isdigit():
                ids.add(int(identity[2:]))
            if row.get("sha256"):
                hashes.add(row["sha256"])
    return ids, hashes


def license_for(value):
    if value.strip().casefold() in {"cc0", "zero 1.0", "cc0 1.0"}:
        return "CC0", media_license_url("CC0")
    form, _, version = value.upper().rpartition(" ")
    license_name = f"CC {form.removeprefix('CC ')} {version}"
    return license_name, media_license_url(license_name)


def xc_attributions(ids, birds):
    authors = {}
    if birds.is_file():
        with zipfile.ZipFile(birds) as archive:
            authors = {row["catalogNumber"]: (row["recordedBy"], "naturalis")
                       for row in archive_rows(archive, "Occurrence.txt")
                       if row["catalogNumber"] in ids and row["recordedBy"]}
    missing = {xc_id[2:] for xc_id in ids - authors.keys()}
    mirror_index = birds.with_name("esp-all-20260622.csv")
    if mirror_index.is_file() and missing:
        for row in read_table(mirror_index):
            number = row["xc_id"]
            if number in missing and (author := row["recordedBy"] or row["media_creator"]):
                authors[f"XC{number}"] = (author, "esp_xeno_canto_index")
    return authors


def plan(tables, all_species, birds):
    historical, historical_hashes = prior_sources()
    metadata = {row["filename"]: row for row in
                read_table(tables / "nbm-metadata.csv", delimiter=";", encoding="latin-1")}
    count = Counter()
    media = {}
    with zipfile.ZipFile(DirectorySlice(tables / "nbm-index.bin")) as archive:
        entries = {item.filename: item for item in archive.infolist()}
    for split in SPLITS:
        for row in read_table(tables / f"nbm-alp-{split}.csv"):
            count[f"metadata_{split}"] += 1
            boxes = parse_boxes(row["selection_table"], all_species)
            species = species_set(boxes)
            if not species:
                count["no_named_birds"] += 1
                continue
            number = row["xeno_canto_id"]
            if number.isdigit() and int(number) in historical:
                count["historical_xc_id"] += 1
                continue
            member = row["audio_path"]
            archive_entry = entries.get(member)
            if archive_entry is None:
                count["missing_archive_member"] += 1
                continue
            name = Path(member).stem
            info = metadata.get(name)
            if not info or (number and info["src"] != "XC") or (not number and info["src"] != "NBM-Orig."):
                count["missing_or_mismatched_metadata"] += 1
                continue
            license_name, license_url = license_for(info["lic"])
            if not license_url:
                count["unresolved_audio_license"] += 1
                continue
            if "-ND" in license_name:
                count["no_derivatives_license"] += 1
                continue
            xc_id = f"XC{number}" if number else None
            identifier = f"nbm:{Path(member).parent.name}:{name}"
            version = {
                "id": identifier, "parent_id": xc_id or identifier, "xc_id": xc_id, "archive_member": member,
                "source": "nbm", "source_url": RELEASE, "source_split": split,
                "mirror_url": MIRROR + quote(member, safe="/"), "audio": f"audio/{split}/{Path(member).name}",
                "archive_crc32": f"{archive_entry.CRC:08x}", "bytes": archive_entry.file_size,
                "archive_member_offset": archive_entry.header_offset,
                "archive_member_compressed_bytes": archive_entry.compress_size,
                "archive_member_compression": archive_entry.compress_type,
                "license": license_name, "license_url": license_url, "country": info["cnt"] or None,
                "locality": info["loc"] or None,
                "recording_date": info["date"] or None, "local_time": info["time"] or None,
                "recorder": None, "phone_verified": False, "device_class": "unverified",
                "annotations": boxes, "species": sorted(species), "annotation_timebase": "published_nbm_wav",
                "annotation_method": "human_time_frequency_boxes", "annotation_scope": "positive_intervals",
                "annotation_table_url": f"{MIRROR}{split}_v2_1.csv", "duplicate_release_ids": [],
            }
            identity = (archive_entry.CRC, archive_entry.file_size)
            previous = media.get(identity)
            if previous is None:
                media[identity] = version
                continue
            count["same_zip_crc_and_size"] += 1
            if (len(version["species"]), len(boxes)) > (len(previous["species"]), len(previous["annotations"])):
                version["duplicate_release_ids"].extend([previous["id"], *previous["duplicate_release_ids"]])
                media[identity] = version
            else:
                previous["duplicate_release_ids"].append(identifier)
    authors = xc_attributions({row["xc_id"] for row in media.values() if row["xc_id"]}, birds)
    for row in media.values():
        xc_id = row["xc_id"]
        author, attribution_source = authors.get(xc_id, (None, None))
        row["attribution"] = author or ("Airale, Pajot, Linossier and NBM contributors" if not xc_id else None)
        row["attribution_source"] = attribution_source or ("nbm_release" if not xc_id else None)
        row["group"] = (f"xeno-canto/{author.casefold()}" if author else
                        "nbm/xc-recordist-unresolved" if xc_id else "nbm/original-deployment-unresolved")
        row["original_source_url"] = f"https://xeno-canto.org/{xc_id[2:]}" if xc_id else RELEASE
        count[f"eligible_{row['source_split']}"] += 1
        count[f"multispecies_{row['source_split']}"] += len(row["species"]) >= 2
    return list(media.values()), count, historical_hashes


def wav_properties(path):
    try:
        with wave.open(str(path), "rb") as audio:
            rate, frames, channels = audio.getframerate(), audio.getnframes(), audio.getnchannels()
            if frames <= 0 or rate <= 0:
                raise ValueError("Empty WAV")
            audio.setpos(frames - 1)
            if len(audio.readframes(1)) != channels * audio.getsampwidth():
                raise ValueError("Missing last PCM frame")
    except wave.Error:
        import av
        with av.open(path) as container:
            audio = container.streams.audio[0]
            audio.codec_context.open()
            rate, channels = audio.codec_context.sample_rate, len(audio.codec_context.layout.channels)
            frames = round(audio.duration * audio.time_base * rate)
    if frames <= 0 or rate <= 0 or channels <= 0:
        raise ValueError("Invalid source duration")
    return {"sample_rate_hz": rate, "frames": frames, "channels": channels, "duration_s": frames/rate}


def digest_media(path):
    crc, sha = 0, hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            crc = zlib.crc32(chunk, crc)
            sha.update(chunk)
    return f"{crc:08x}", sha.hexdigest()


def fetch_zip_member(row, root, historical_hashes):
    """Recover a missing WAV from its verified interval in the primary archive."""
    output = root / row["audio"]
    if output.is_file():
        return fetch(row, root, historical_hashes)
    first = row["archive_member_offset"]
    compressed_size = row["archive_member_compressed_bytes"]
    last = first + compressed_size + 4095
    expected = f"bytes {first}-{last}/{ZIP_SIZE}"
    pending = output.with_suffix(".wav.recovery")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urlopen(Request(ZIP_URL, headers={"Range": f"bytes={first}-{last}"}), timeout=80) as reply:
            if reply.status != 206 or reply.headers.get("Content-Range") != expected:
                raise OSError("Original archive returned an unexpected interval")
            magic, _, _, compression, _, _, _, _, _, name_length, extra_length = struct.unpack(
                "<4s5H3I2H", reply.read(30),
            )
            filename = reply.read(name_length).decode("utf-8")
            if (magic != b"PK\x03\x04" or compression != row["archive_member_compression"]
                    or filename != row["archive_member"]):
                raise ValueError("Unexpected local archive member header")
            reply.read(extra_length)
            if compression not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
                raise ValueError("Unexpected archive compression for WAV recovery")
            decoder = zlib.decompressobj(-15) if compression == zipfile.ZIP_DEFLATED else None
            with pending.open("wb") as stream:
                remaining = compressed_size
                while remaining:
                    packed = reply.read1(min(remaining, 64 * 1024))
                    if not packed:
                        raise OSError("Original archive returned an incomplete interval")
                    remaining -= len(packed)
                    stream.write(decoder.decompress(packed) if decoder else packed)
                if decoder:
                    stream.write(decoder.flush())
                    if not decoder.eof:
                        raise OSError("Original archive returned an incomplete DEFLATE stream")
        crc, _ = digest_media(pending)
        if pending.stat().st_size != row["bytes"] or crc != row["archive_crc32"]:
            raise ValueError("Recovered member size or CRC-32 mismatch")
        if not output.is_file():
            pending.replace(output)
        else:
            pending.unlink()
        results, error = fetch(row, root, historical_hashes)
        if results:
            results["acquired_url"] = ZIP_URL
        return results, error
    except (ValueError, OSError, struct.error, zlib.error) as error:
        return None, str(error)


def fetch(row, root, historical_hashes):
    output = root / row["audio"]
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_suffix(".wav.part")
    for attempt in range(3):
        try:
            path = output if output.is_file() else partial
            if not path.is_file() or path.stat().st_size != row["bytes"]:
                offset = partial.stat().st_size if partial.is_file() else 0
                headers = {"Range": f"bytes={offset}-"} if offset else {}
                with urlopen(Request(row["mirror_url"], headers=headers), timeout=55) as response:
                    if offset and response.status == 206:
                        expected = f"bytes {offset}-{row['bytes']-1}/{row['bytes']}"
                        if response.headers.get("Content-Range") != expected:
                            raise OSError("Unexpected HTTP range for cached partial data")
                    else:
                        offset = 0
                    with partial.open("ab" if offset else "wb") as stream:
                        while block := response.read1(1024 * 1024):
                            stream.write(block)
                path = partial
            if path.stat().st_size != row["bytes"]:
                raise OSError("Incomplete original media")
            crc, sha = digest_media(path)
            if crc != row["archive_crc32"]:
                raise ValueError("Mirror bytes differ from the Zenodo release ZIP member")
            if sha in historical_hashes:
                raise ValueError("Audio byte SHA-256 already present in Faunavia")
            properties = wav_properties(path)
            events = [event for event in row["annotations"] if event["end_s"] <= properties["duration_s"]]
            species = species_set(events)
            if not species:
                raise ValueError("No named annotation fits the same member's duration")
            if path == partial:
                partial.replace(output)
            overlap = get_overlap(events)
            return {**row, **properties, "sha256": sha, "annotations": events, "species": sorted(species),
                    "out_of_bounds_annotations": len(row["annotations"]) - len(events),
                    "natural_overlap": overlap >= 0.1, "max_natural_overlap_s": round(overlap, 6)}, None
        except ValueError as error:
            return None, str(error)
        except OSError as error:
            if attempt == 2:
                return None, str(error)
    raise AssertionError("Download attempts exhausted")


def write_manifest(path, rows):
    tmp = path.with_suffix(".part")
    with tmp.open("wb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as zipped:
        for row in sorted(rows, key=lambda item: item["id"]):
            zipped.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    for attempt in range(7):
        try:
            if path.is_file() and path.read_bytes() == tmp.read_bytes():
                tmp.unlink()
            else:
                tmp.replace(path)
            return
        except PermissionError:
            if attempt == 6:
                raise
            time.sleep(0.2 * (attempt + 1))


def order_for_new_sites(queue, all_rows, root):
    present_ids = {row["id"] for row in all_rows if (root / row["audio"]).is_file()}
    seen = {(row["country"], row["locality"]) for row in all_rows
            if row["id"] in present_ids and row["locality"]}
    preferred = set()
    for row in queue:
        site = (row["country"], row["locality"])
        if row["id"] not in present_ids and row["locality"] and site not in seen:
            seen.add(site)
            preferred.add(row["id"])
    return sorted(queue, key=lambda row: (row["id"] not in present_ids, row["id"] not in preferred))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taxonomy", type=Path, nargs="+", required=True)
    parser.add_argument("--tables", type=Path, default=TABLES)
    parser.add_argument("--birds", type=Path, default=TEMP/"faunavia-corpus10k"/"xc"/"naturalis.dwca.zip")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=HERE / "corpus10k_nbm.jsonl.gz")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--maximum-file-bytes", type=int)
    parser.add_argument("--minimum-file-bytes", type=int, default=0)
    parser.add_argument("--multispecies-only", action="store_true")
    parser.add_argument("--xc-id", action="append", default=[])
    parser.add_argument("--recover-from-release", action="store_true")
    parser.add_argument("--prioritize-new-sites", action="store_true")
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    rows, counts, historical_hashes = plan(args.tables, species_codes(args.taxonomy), args.birds)
    ordered = sorted(rows, key=lambda r: (r["bytes"] > 20_000_000, len(r["species"]) < 2, r["bytes"]))
    queue = [row for row in ordered if args.minimum_file_bytes <= row["bytes"]
             and (not args.maximum_file_bytes or row["bytes"] <= args.maximum_file_bytes)
             and (not args.multispecies_only or len(row["species"]) >= 2)
             and (not args.xc_id or row["xc_id"] in args.xc_id)]
    if args.prioritize_new_sites:
        queue = order_for_new_sites(queue, rows, args.root)
    print(dict(counts), "planned", len(queue), "bytes", sum(row["bytes"] for row in queue), flush=True)
    if args.plan_only:
        return
    if args.output.is_file():
        previous = {row["id"]: row for row in jsonl(args.output)}
    else:
        previous = {}
    eligible_ids = {row["id"] for row in ordered}
    results = {key: row for key, row in previous.items() if key in eligible_ids}
    failures = {}
    download = fetch_zip_member if args.recover_from_release else fetch
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        downloads = {pool.submit(download, row, args.root, historical_hashes): row for row in queue}
        for index, job in enumerate(as_completed(downloads), start=1):
            row, error = job.result()
            if row:
                results[row["id"]] = row
            else:
                identifier = downloads[job]["id"]
                results.pop(identifier, None)
                failures[identifier] = error
            if index % 20 == 0:
                try:
                    write_manifest(args.output, results.values())
                except PermissionError as error:
                    print("Checkpoint temporarily unavailable", error, flush=True)
                print(index, "finished", len(results), "eligible media verified", len(failures), "failed", flush=True)
    write_manifest(args.output, results.values())
    report = {"source": RELEASE, "zip_size": ZIP_SIZE, "zip_tail_sha256": TAIL_SHA256,
              "inventory_counts": dict(counts), "planned": len(queue), "acquired": len(results),
              "acquired_bytes": sum(row["bytes"] for row in results.values()),
              "acquired_by_split": dict(Counter(row["source_split"] for row in results.values())), "failures": failures}
    args.output.with_name("corpus10k_nbm_summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report, flush=True)


if __name__ == "__main__":
    main()
