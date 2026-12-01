"""Acquire full annotated Cornell ENA FLACs from the public, versioned ZIPs."""

import argparse
import concurrent.futures
import csv
import gzip
import hashlib
import http.client
import io
import json
import os
import re
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath


SOURCE_ID = "18041381"
SOURCE = f"https://zenodo.org/records/{SOURCE_ID}"
RECORD_URL = f"https://zenodo.org/api/records/{SOURCE_ID}"
COLLECTIONS = ("ACAD", "MABI", "SIMR")
ZIP_HEADER = struct.Struct("<4s5H3I2H")
CHUNK = 128 * 1024
PARENT_NAME = re.compile(rb"\b[\w.-]+(?:ACAD|MABI|SIMR)[\w.-]+\.(?:flac|wav)", re.I)
RATE_LOCK = threading.Lock()
RATE_LIMITS = {}


def wait_for_origin(url):
    origin = urllib.parse.urlsplit(url).netloc
    while True:
        with RATE_LOCK:
            delay = RATE_LIMITS.get(origin, 0) - time.monotonic()
        if delay <= 0:
            return
        time.sleep(delay)


def retry_after(error, url):
    headers = error.headers
    value = headers.get("Retry-After", "")
    if value.isdecimal():
        delay = int(value)
    elif value:
        try:
            delay = parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            delay = 60
    else:
        reset = headers.get("X-RateLimit-Reset", "")
        delay = int(reset) - time.time() if reset.isdecimal() else 60
    origin = urllib.parse.urlsplit(url).netloc
    with RATE_LOCK:
        RATE_LIMITS[origin] = max(RATE_LIMITS.get(origin, 0), time.monotonic() + max(1, delay))


def request(url, byte_range=None):
    wait_for_origin(url)
    headers = {"User-Agent": "Faunavia Bird Audio Research/1.0"}
    if byte_range:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=45)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            retry_after(error, url)
        raise


def replace_bytes(path, data):
    temporary = path.with_suffix(path.suffix + ".writing")
    temporary.write_bytes(data)
    for attempt in range(5):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.1 * (attempt + 1))


def catalogue_file(path, url, size=None, md5=None):
    if path.is_file():
        data = path.read_bytes()
        if not (size and len(data) != size or md5 and hashlib.md5(data).hexdigest() != md5):
            return data
    last_error = None
    for attempt in range(4):
        try:
            with request(url) as response:
                data = response.read((size or 2 * 1024 * 1024) + 1)
            if size and (len(data) != size or hashlib.md5(data).hexdigest() != md5):
                raise ValueError(f"Catalogue checksum mismatch: {path.name}")
            replace_bytes(path, data)
            return data
        except (OSError, ValueError) as error:
            last_error = error
            time.sleep(2**attempt)
    raise RuntimeError(f"Could not acquire {path.name}: {last_error}")


class ArchiveTail(io.BytesIO):
    """Use the ZIP directory at the original offsets, including ZIP64 offsets."""

    def __init__(self, data, prefix):
        super().__init__(data)
        self.prefix = prefix

    def tell(self):
        return super().tell() + self.prefix

    def seek(self, offset, whence=0):
        relative = offset - self.prefix if whence == 0 else offset
        return super().seek(relative, whence) + self.prefix


def directory(cache, entry, suffix=".flac"):
    path = cache / (entry["key"] + ".tail")
    size = int(entry["size"])
    tail_size = min(262144, size)
    first, last = size - tail_size, size - 1
    if not path.is_file() or path.stat().st_size != tail_size:
        for attempt in range(4):
            try:
                with request(entry["links"]["self"], (first, last)) as response:
                    if response.headers.get("Content-Range") != f"bytes {first}-{last}/{size}":
                        raise ValueError(f"Unexpected directory byte range: {entry['key']}")
                    data = response.read(tail_size + 1)
                if len(data) != tail_size:
                    raise ValueError(f"Incomplete directory: {entry['key']}")
                break
            except (OSError, ValueError):
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
        replace_bytes(path, data)
    with zipfile.ZipFile(ArchiveTail(path.read_bytes(), first)) as archive:
        entries = [item for item in archive.infolist() if item.filename.lower().endswith(suffix)]
    result = {PurePosixPath(item.filename).name: item for item in entries}
    if len(result) != len(entries):
        raise ValueError(f"Ambiguous archive member names: {entry['key']}")
    return result


def previous_parents(output):
    path = output / "excluded-parents.txt"
    if path.is_file():
        return set(path.read_text(encoding="utf-8").splitlines())
    parent_files = set()
    for file in Path(__file__).parent.iterdir():
        if file.name.startswith("corpus10k_temporal") or not file.name.endswith((".json", ".csv", ".jsonl", ".jsonl.gz")):
            continue
        with (gzip.open(file, "rb") if file.suffix == ".gz" else file.open("rb")) as stream:
            for line in stream:
                parent_files.update(name.decode("ascii").lower() for name in PARENT_NAME.findall(line))
    replace_bytes(path, ("\n".join(sorted(parent_files)) + "\n").encode("utf-8"))
    return parent_files


def rows(data, delimiter=","):
    return csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter=delimiter)


def longest_overlap(annotations):
    known = sorted((item for item in annotations if item["species"]), key=lambda item: item["start_s"])
    best = 0.0
    for index, first in enumerate(known):
        for second in known[index + 1 :]:
            if second["start_s"] >= first["end_s"]:
                break
            if first["species"] != second["species"]:
                best = max(best, min(first["end_s"], second["end_s"]) - second["start_s"])
    return best


def read_plan(output):
    index = output / "plan.jsonl"
    if index.is_file():
        with index.open(encoding="utf-8") as stream:
            return [json.loads(line) for line in stream]
    cache = output / "catalogue"
    cache.mkdir(exist_ok=True)
    record = json.loads(catalogue_file(cache / "record.json", RECORD_URL))
    if str(record["id"]) != SOURCE_ID or record["metadata"]["license"]["id"] != "cc-by-4.0":
        raise ValueError("The catalogue record or its license changed")
    files = {entry["key"]: entry for entry in record["files"]}
    names = ", ".join(entry.get("person_or_org", entry)["name"] for entry in record["metadata"]["creators"])

    def asset(name):
        entry = files[name]
        return catalogue_file(cache / name, entry["links"]["self"], entry["size"], entry["checksum"].split(":", 1)[1])

    meta = list(rows(asset("recording_metadata.csv")))
    taxa = {
        row["AOU_Code"]: row["Scientific_Name"]
        for row in rows(asset("species.csv"))
        if row["IsBird"] == "Yes" and re.fullmatch(r"[A-Z][a-z]+ [a-z]+", row["Scientific_Name"])
    }
    excluded = previous_parents(output)
    plan = []
    for collection in COLLECTIONS:
        annotation_archive = f"Dataset{collection}_Annotations.zip"
        audio_archive = files[f"Dataset{collection}_Recordings.zip"]
        media = directory(cache, audio_archive)
        with zipfile.ZipFile(io.BytesIO(asset(annotation_archive))) as tables:
            by_name = {PurePosixPath(name).name: name for name in tables.namelist() if name.lower().endswith(".txt")}
            for row in meta:
                filename = row["Recording_FileName"]
                table = by_name.get(row["Annotation_FileName"])
                if row["SubCollection_ID"] != collection or not table or filename.lower() in excluded:
                    continue
                raw_table = tables.read(table)
                annotations = []
                for event in rows(raw_table, "\t"):
                    start, end = float(event["Begin Time (s)"]), float(event["End Time (s)"])
                    if not 0 <= start < end <= 600.01:
                        continue
                    annotations.append(
                        {
                            "species": taxa.get(event["Species"]),
                            "source_code": event["Species"],
                            "source_selection": event["Selection"],
                            "start_s": start,
                            "end_s": end,
                            "low_hz": float(event["Low Freq (Hz)"]) if event.get("Low Freq (Hz)") else None,
                            "high_hz": float(event["High Freq (Hz)"]) if event.get("High Freq (Hz)") else None,
                        }
                    )
                species = sorted({item["species"] for item in annotations if item["species"]})
                if not species or filename not in media:
                    continue
                original = media[filename]
                member_path = PurePosixPath(original.filename)
                if (
                    any(part in {"..", "/"} for part in member_path.parts)
                    or member_path.name != filename
                    or not re.fullmatch(r"[A-Za-z0-9_.-]+[.]flac", filename, re.I)
                ):
                    raise ValueError(f"Invalid publisher ZIP member: {original.filename}")
                maximum = longest_overlap(annotations)
                identifier = f"ena:{collection}:{row['ItemID']}"
                plan.append(
                    {
                        "id": identifier,
                        "parent_id": identifier,
                        "source": "cornell_ena",
                        "source_url": SOURCE,
                        "country": "United States",
                        "group": f"cornell_ena/{collection}/{row['SiteID']}",
                        "recorder": "Autonomous acoustic recorder (Cornell ENA protocol)",
                        "device_class": "passive_recorder",
                        "phone_verified": False,
                        "recording_date": row["Date"],
                        "local_time": row["Time"],
                        "audio": f"audio/{collection}/{filename}",
                        "parent_audio_available": True,
                        "archive_url": audio_archive["links"]["self"],
                        "archive_member": original.filename,
                        "archive_bytes": audio_archive["size"],
                        "archive_offset": original.header_offset,
                        "archive_member_compressed_bytes": original.compress_size,
                        "archive_member_compression": original.compress_type,
                        "archive_crc32": f"{original.CRC:08x}",
                        "bytes": original.file_size,
                        "license": "CC BY 4.0",
                        "attribution": names,
                        "species": species,
                        "annotations": annotations,
                        "annotation_scope": "expert_raven_intervals_with_unresolved_codes_retained",
                        "annotation_method": "expert_time_frequency_boxes",
                        "annotation_source": files[annotation_archive]["links"]["self"],
                        "annotation_member": table,
                        "annotation_sha256": hashlib.sha256(raw_table).hexdigest(),
                        "annotation_timebase": "parent_audio",
                        "natural_overlap": maximum >= 0.1 - 1e-8,
                        "max_natural_overlap_s": round(maximum, 6),
                    }
                )
    plan.sort(key=lambda row: (len(row["species"]) < 2, not row["natural_overlap"], hashlib.sha256(row["id"].encode()).digest()))
    if len({row["id"] for row in plan}) != len(plan):
        raise ValueError("Duplicate ENA parent IDs")
    replace_bytes(index, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in plan).encode("utf-8"))
    return plan


def download_range(row, partial, span=None):
    first = row["archive_offset"]
    last = min(first + row["archive_member_compressed_bytes"] + 4095, row["archive_bytes"] - 1)
    full_size = last - first + 1
    count = partial.stat().st_size if partial.is_file() else 0
    if count > full_size:
        raise ValueError(f"Oversize partial file: {partial.name}")
    failures = 0
    while count < full_size:
        request_first = first + count
        request_last = min(last, request_first + span - 1) if span else last
        try:
            with request(row["archive_url"], (request_first, request_last)) as response:
                expected = f"bytes {request_first}-{request_last}/{row['archive_bytes']}"
                if response.headers.get("Content-Range") != expected:
                    raise ValueError(f"Publisher did not honor the range for {row['archive_member']}")
                with partial.open("ab") as stream:
                    remaining = request_last - request_first + 1
                    while remaining:
                        try:
                            data = response.read(min(CHUNK, remaining))
                        except http.client.IncompleteRead as error:
                            stream.write(error.partial)
                            raise OSError("Short archive response; partial range retained") from error
                        if not data:
                            raise OSError("Short archive response; partial range retained")
                        stream.write(data)
                        remaining -= len(data)
        except (OSError, ValueError) as error:
            if isinstance(error, urllib.error.HTTPError) and error.code in {401, 403, 404, 410}:
                raise RuntimeError(f"Publisher could not serve {row['archive_member']}: HTTP {error.code}") from error
            new_count = partial.stat().st_size if partial.is_file() else 0
            failures = failures + 1 if new_count == count else 0
            if failures == 4:
                raise RuntimeError(f"Could not download {row['archive_member']}: {error}") from error
            time.sleep(2**failures)
        else:
            failures = 0
        count = partial.stat().st_size if partial.is_file() else 0
    return partial.read_bytes()


def decompress_member(row, data):
    header = ZIP_HEADER.unpack_from(data)
    if header[0] != b"PK\x03\x04" or header[3] != row["archive_member_compression"]:
        raise ValueError("Source ZIP member header mismatch")
    name_size, extra_size = header[-2:]
    if data[ZIP_HEADER.size : ZIP_HEADER.size + name_size].decode("utf-8") != row["archive_member"]:
        raise ValueError("Source ZIP member name mismatch")
    start = ZIP_HEADER.size + name_size + extra_size
    blob = data[start : start + row["archive_member_compressed_bytes"]]
    if header[3] == zipfile.ZIP_DEFLATED:
        return zlib.decompress(blob, -15)
    if header[3] != zipfile.ZIP_STORED:
        raise ValueError("Unsupported ZIP compression")
    return blob


def verify_flac(row, audio):
    if len(audio) != row["bytes"] or zlib.crc32(audio) != int(row["archive_crc32"], 16):
        raise ValueError("FLAC differs from the original ZIP member")
    if audio[:4] != b"fLaC" or audio[4] & 127 != 0 or int.from_bytes(audio[5:8], "big") != 34:
        raise ValueError("Missing FLAC STREAMINFO")
    fields = int.from_bytes(audio[18:26], "big")
    rate = fields >> 44
    samples = fields & ((1 << 36) - 1)
    channels = ((fields >> 41) & 7) + 1
    if rate == 0 or samples == 0:
        raise ValueError("Missing FLAC sample count or rate")
    duration = samples / rate
    if not 599 <= duration <= 601 or any(item["end_s"] > duration + 0.01 for item in row["annotations"]):
        raise ValueError("Audio duration disagrees with the annotated ten-minute timebase")
    return {"sha256": hashlib.sha256(audio).hexdigest(), "duration_s": duration, "sample_rate_hz": rate, "channels": channels}


def materialize(output, row, span=4 * 1024 * 1024):
    path = output / row["audio"]
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".zip.part")
    if path.is_file():
        try:
            return {**row, **verify_flac(row, path.read_bytes())}
        except ValueError:
            # Keep the existing file until its verified replacement is ready.
            pass
    member = download_range(row, partial, span=span)
    try:
        raw = decompress_member(row, member)
        result = {**row, **verify_flac(row, raw)}
    except (ValueError, zlib.error, struct.error):
        # A complete range that fails verification cannot be resumed.
        partial.unlink(missing_ok=True)
        raise
    replace_bytes(path, raw)
    partial.unlink(missing_ok=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Persistent, dedicated ENA directory")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--range-mib", type=int, default=4, help="Maximum range size per HTTP request")
    parser.add_argument("--limit", type=int, help="Acquire the first N prioritized parents for a bounded check")
    args = parser.parse_args()
    if args.workers < 1 or args.range_mib < 1 or args.limit is not None and args.limit < 1:
        parser.error("--workers, --range-mib and --limit must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    plan = read_plan(args.output)
    targets = plan[: args.limit] if args.limit else plan
    print(f"Catalogue {len(plan)} parents; selected {len(targets)}", flush=True)
    journal = args.output / "verified.jsonl"
    completed = {}
    if journal.is_file():
        with journal.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                path = args.output / row["audio"]
                if path.is_file() and path.stat().st_size == row["bytes"] and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]:
                    completed[row["id"]] = row
    replace_bytes(journal, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in completed.values()).encode("utf-8"))
    pending = [row for row in targets if row["id"] not in completed]
    failures = 0
    with (
        concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor,
        journal.open("a", encoding="utf-8", newline="\n") as output,
    ):
        span = args.range_mib * 1024 * 1024
        futures = {executor.submit(materialize, args.output, row, span): row["id"] for row in pending}
        for future in concurrent.futures.as_completed(futures):
            try:
                row = future.result()
            except Exception as error:
                failures += 1
                print(f"FAILED {futures[future]} {error}", flush=True)
                continue
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
            output.flush()
            completed[row["id"]] = row
            print(f"Verified {len(completed)} {row['id']} {row['bytes']}", flush=True)
    print(f"Verified {len(completed)} parents; {failures} failure(s) remain", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
