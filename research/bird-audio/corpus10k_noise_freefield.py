"""Acquire the Freefield1010 clips annotated bird-absent and audit native BirdNET suggestions."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import struct
import tempfile
import time
import zipfile
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.client import IncompleteRead
from pathlib import Path
from threading import Event
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from head2_noise import audio_identity


HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.gettempdir()) / "faunavia-corpus10k" / "noise"
LABEL_URL = "https://ndownloader.figshare.com/files/10853303"
INDEX_URL = "https://zenodo.org/records/11176811/files/freefield1010_index_1.0.json"
ARCHIVE_URL = "https://archive.org/download/ff1010bird/ff1010bird_wav.zip"
DIRECT_URL = "https://ia800501.us.archive.org/25/items/ff1010bird/ff1010bird_wav.zip"
WAV_MIRROR = "https://dagshub.com/kingabzpro/Bird-Audio-Detection-challenge/raw/master/Data/"
ARCHIVE_MD5 = "1307223a4d18b2e712140241e29d4881"
ARCHIVE_SIZE = 5772437544
TAIL = 2 * 1024**2
LABEL_SHA = "6ce8c7c2aba04e253f771ce110f2ea769421ee1e8b1e16dcd797bd7fa223d697"
INDEX_SHA = "7036116b2a947746160218090cda352edd3a04a56a41bb6642ceca79f4f0b831"
SOURCE_METADATA_MD5 = "79811c51e066110f0e157dacf77b224f"
SOURCE_METADATA_URL = "https://archive.org/download/freefield1010/metadataonly.zip"
SOURCE_PAGE = "https://dcase.community/challenge2018/task-bird-audio-detection"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
THRESHOLD = 0.25
SCORING_METHOD = "native-aves-two-contiguous-windows-v1"
HISTORICAL_ID = re.compile(
    r"freesound\.org/(?:s/|sounds/|people/[^/]+/sounds/)(\d+)"
    r'|"(?:freesound_id|freesoundId|fsID)"\s*:\s*"?(\d+)'
    r'|\b[1-5]-(\d{3,8})-[A-Z]-\d+\.wav\b', re.I
)
HASH_PATTERN = re.compile(r'"(?:[^"]*sha256|pcm)"\s*:\s*"([a-f0-9]{64})"', re.I)


class ZipTail(io.BytesIO):
    def tell(self):
        return super().tell() + ARCHIVE_SIZE - TAIL

    def seek(self, offset, whence=0):
        if whence == os.SEEK_SET:
            offset -= ARCHIVE_SIZE - TAIL
        super().seek(offset, whence)
        return self.tell()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def download(url, start=None, end=None):
    headers = {"User-Agent": "Faunavia Bird Audio Research/1.0"}
    if start is not None:
        headers["Range"] = f"bytes={start}-{end}"
        url += f"?faunavia_range={start}-{end}"
    req = Request(url, headers=headers)
    for delay in (0, 3, 10):
        time.sleep(delay)
        try:
            with urlopen(req, timeout=100) as response:
                if start is not None and (response.status != 206 or
                        response.headers.get("Content-Range") != f"bytes {start}-{end}/{ARCHIVE_SIZE}"):
                    raise OSError("Freefield1010 archive returned a different byte range")
                body = response.read()
            if start is not None and len(body) != end - start + 1:
                raise OSError("Freefield1010 archive range was truncated")
            return body
        except (OSError, IncompleteRead) as error:
            if delay == 10 or (isinstance(error, HTTPError) and error.code in {403, 404, 429}):
                raise


def write_atomic(path, data):
    partial = path.with_name(f"{path.name}.{os.getpid()}.part")
    partial.write_bytes(data)
    partial.replace(path)


def source_data(cache, url, member, expected_sha):
    path = cache / member
    body = path.read_bytes() if path.is_file() else download(url)
    if sha256(body) != expected_sha:
        raise ValueError(f"Unexpected source SHA-256 for {path.name}")
    if not path.is_file():
        write_atomic(path, body)
    return body


def historical_evidence():
    ids, hashes = set(), set()
    for path in HERE.iterdir():
        if path.suffix not in {".json", ".jsonl"} or path.name.startswith("corpus10k"):
            continue
        raw = path.read_text(encoding="utf-8-sig")
        ids.update(next(part for part in m.groups() if part) for m in HISTORICAL_ID.finditer(raw))
        hashes.update(HASH_PATTERN.findall(raw))
    return ids, hashes


def candidates(cache):
    labels = source_data(cache, LABEL_URL, "freefield1010-labels.csv", LABEL_SHA)
    index = json.loads(source_data(cache, INDEX_URL, "freefield1010-index.json", INDEX_SHA))["clips"]
    records = list(csv.DictReader(io.StringIO(labels.decode("utf-8-sig"))))
    if len(records) != 7690 or len({row["itemid"] for row in records}) != len(records):
        raise ValueError("Unexpected Freefield1010 label census")
    absent = {row["itemid"] for row in records if row["datasetid"] == "ff1010bird" and row["hasbird"] == "0"}
    if len(absent) != 5755 or not absent <= index.keys():
        raise ValueError("Freefield1010 absence inventory disagrees with the verified audio index")
    ids, hashes = historical_evidence()
    return {ident: index[ident]["audio"][1] for ident in sorted(absent - ids, key=int)}, hashes, len(absent & ids)


def original_metadata(cache):
    path = cache / "freefield1010-meta.zip"
    if not path.is_file():
        return {}
    with path.open("rb") as archive:
        if hashlib.file_digest(archive, "md5").hexdigest() != SOURCE_METADATA_MD5:
            raise ValueError("Original Freefield1010 metadata ZIP checksum mismatched")
    records = {}
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            name = Path(member)
            if name.suffix == ".json" and name.stem.isdecimal():
                records[name.stem] = json.loads(archive.read(member))
    return records


def walk_groups(members, max_span):
    group = []
    start = end = 0
    for ident, member in sorted(members, key=lambda pair: pair[1].header_offset):
        right = member.header_offset + member.compress_size + 4095
        if group and right - start > max_span:
            yield start, end, group
            group = []
        if not group:
            start = member.header_offset
        group.append((ident, member))
        end = min(right, ARCHIVE_SIZE - 1)
    if group:
        yield start, end, group


def extract_member(blob, start, member):
    offset = member.header_offset - start
    if blob[offset:offset + 4] != b"PK\x03\x04":
        raise ValueError(f"Invalid ZIP header for {member.filename}")
    name_size, extra_size = struct.unpack_from("<HH", blob, offset + 26)
    offset += 30 + name_size + extra_size
    payload = blob[offset:offset + member.compress_size]
    if member.compress_type == zipfile.ZIP_DEFLATED:
        payload = zlib.decompress(payload, -15)
    elif member.compress_type != zipfile.ZIP_STORED:
        raise ValueError(f"Unsupported ZIP compression for {member.filename}")
    if len(payload) != member.file_size or zlib.crc32(payload) != member.CRC:
        raise ValueError(f"ZIP CRC mismatch for {member.filename}")
    return payload


def fetch_audio(cache, root, sources, wanted, workers, max_blocks, mirror_workers):
    path = cache / "freefield1010-wav.tail"
    tail = path.read_bytes() if path.is_file() else b""
    if len(tail) != TAIL:
        tail = download(sources[0], ARCHIVE_SIZE - TAIL, ARCHIVE_SIZE - 1)
        write_atomic(path, tail)
    with zipfile.ZipFile(ZipTail(tail)) as archive:
        members = {Path(m.filename).stem: m for m in archive.infolist() if m.filename.endswith(".wav")}
    if len(members) != 7690 or not wanted.keys() <= members.keys():
        raise ValueError("Unexpected Freefield1010 archive inventory")
    missing = []
    for ident, md5 in wanted.items():
        stored = root / f"{ident}.wav"
        if not stored.is_file() or hashlib.md5(stored.read_bytes()).hexdigest() != md5:
            missing.append((ident, members[ident]))
    groups = list(walk_groups(missing, 8 * 1024**2))
    selection = groups[:max_blocks] if max_blocks else groups
    mirror_count = len(selection) // 2 if mirror_workers else 0
    archive_groups = selection[:len(selection) - mirror_count]
    mirrored = [ident for _, _, group in selection[len(archive_groups):] for ident, _ in group]
    print(f"{len(missing)} unique clips need transfer; {len(archive_groups)} archive ranges and "
          f"{len(mirrored)} checksummed mirror files scheduled", flush=True)

    def retrieve(interval, source):
        start, end, members = interval
        data = download(source, start, end)
        for ident, member in members:
            raw = extract_member(data, start, member)
            if hashlib.md5(raw).hexdigest() != wanted[ident]:
                raise ValueError(f"Soundata waveform MD5 disagrees for {ident}")
            write_atomic(root / f"{ident}.wav", raw)
        return len(members)

    mirror_unavailable = Event()

    def retrieve_mirror(ident):
        if mirror_unavailable.is_set():
            raise OSError("Mirror transfer stopped after a service access or rate-limit response")
        try:
            raw = download(f"{WAV_MIRROR}{ident}.wav")
        except HTTPError as error:
            if error.code in {403, 429}:
                mirror_unavailable.set()
            raise
        if hashlib.md5(raw).hexdigest() != wanted[ident]:
            raise ValueError(f"Mirror waveform MD5 disagrees for {ident}")
        write_atomic(root / f"{ident}.wav", raw)
        return 1

    transferred, failures = 0, []
    with ThreadPoolExecutor(max_workers=workers) as pool, ThreadPoolExecutor(max_workers=mirror_workers or 1) as mirror:
        tasks = {pool.submit(retrieve, group, sources[i % len(sources)]): {"start": group[0], "end": group[1]}
                 for i, group in enumerate(archive_groups)}
        tasks.update({mirror.submit(retrieve_mirror, ident): {"mirror_clip_id": ident} for ident in mirrored})
        for number, task in enumerate(as_completed(tasks), 1):
            try:
                transferred += task.result()
            except (OSError, IncompleteRead, ValueError, zlib.error) as error:
                failures.append({**tasks[task], "reason": str(error)})
            if number % 12 == 0 or number == len(tasks):
                print(f"{number}/{len(tasks)} transfers attempted, {transferred} clips verified, {len(failures)} failures", flush=True)
    return failures


def write_gzip(path, rows):
    temporary = path.with_name(f"{path.name}.{os.getpid()}.part")
    with temporary.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
        for row in rows:
            zipped.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    temporary.replace(path)


def inventory(work, cache, root, wanted, old_hashes, old_ids, failures):
    originals = original_metadata(cache)
    records, duplicates = [], []
    seen = set(old_hashes)
    for ident, md5 in wanted.items():
        path = root / f"{ident}.wav"
        if not path.is_file():
            continue
        body = path.read_bytes()
        if hashlib.md5(body).hexdigest() != md5:
            raise ValueError(f"Waveform MD5 mismatched for {ident}")
        duration, pcm = audio_identity(body)
        digest = sha256(body)
        if digest in seen or pcm in seen:
            duplicates.append(ident)
            continue
        seen.update((digest, pcm))
        original = originals.get(ident, {})
        contributor = original.get("user") or {}
        relative = path.relative_to(work).as_posix()
        records.append(dict(id=f"FF1010-{ident}", freesound_id=ident, dataset="Freefield1010 / DCASE 2018",
                            group=f"Freesound/{ident}", audio=relative, seconds=duration, wav_sha256=digest,
                            pcm_sha256=pcm, validation_md5=md5, device=original.get("device"),
                            source_url=f"https://freesound.org/s/{ident}/", source_license=original.get("license"),
                            freesound_contributor=contributor.get("username"), freesound_uploaded=original.get("created"),
                            original_tags=original.get("tags", []),
                            license_url=LICENSE_URL, attribution="Dan Stowell and Freesound users",
                            annotations=LABEL_URL, annotation_value="hasbird=0", aves_presence="absent_annotated"))
    manifest = HERE / "corpus10k_noise_freefield.jsonl.gz"
    write_gzip(manifest, records)
    summary = dict(source_url=SOURCE_PAGE, archive=ARCHIVE_URL, archive_md5=ARCHIVE_MD5,
                   annotation_url=LABEL_URL, annotation_sha256=LABEL_SHA, validation_index_sha256=INDEX_SHA,
                   reference_metadata_url=SOURCE_METADATA_URL, attribution="Dan Stowell and Freesound users",
                   license_url=LICENSE_URL, labelled_absent=5755, previous_source_ids=old_ids,
                   verified_downloads=len(records), duplicates=duplicates, unretrieved=len(wanted) - len(records) - len(duplicates),
                   hours=sum(row["seconds"] for row in records) / 3600, range_failures=failures,
                   manifest_sha256=sha256(manifest.read_bytes()))
    write_atomic(HERE / "corpus10k_noise_freefield_summary.json",
                 (json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(json.dumps({key: value for key, value in summary.items() if key != "range_failures"}, indent=2), flush=True)


def previous_scores(output, summary, model_sha):
    if not output.is_file() or not summary.is_file():
        return {}
    metadata = json.loads(summary.read_text(encoding="utf-8"))
    if (metadata.get("model_sha256") != model_sha or metadata.get("threshold") != THRESHOLD
            or metadata.get("scoring_method") != SCORING_METHOD
            or metadata.get("scores_sha256") != sha256(output.read_bytes())):
        return {}
    with gzip.open(output, "rt", encoding="utf-8") as source:
        rows = [json.loads(line) for line in source]
    return {(row["id"], row["wav_sha256"]): row for row in rows}


def score(work, models, batch_size):
    import numpy as np
    import soundfile as sf

    from evaluate import Classifier, mono, resample, table
    from head_features import INPUTS, RATE, WINDOW_SECONDS, WINDOW_SAMPLES, canonical, verified

    for asset in ("bn3.onnx", "bn3.csv"):
        verified(models / asset, INPUTS[asset]["sha256"])
    net = Classifier(models, "bn3")
    columns = np.flatnonzero([row["taxon_group"] == "Aves" for row in table(models / "bn3.csv")])
    species_names = np.array([canonical(name) for name in net.labels])
    manifest = HERE / "corpus10k_noise_freefield.jsonl.gz"
    input_sha = sha256(manifest.read_bytes())
    with gzip.open(manifest, "rt", encoding="utf-8") as source:
        records = [json.loads(line) for line in source]
    if not records or not len(columns):
        raise ValueError("No verified absence audio or Aves model classes")
    output = HERE / "corpus10k_noise_freefield_scores.jsonl.gz"
    receipt = HERE / "corpus10k_noise_freefield_score_summary.json"
    model_sha = INPUTS["bn3.onnx"]["sha256"]
    prior = previous_scores(output, receipt, model_sha)
    pending = [row for row in records if (row["id"], row["wav_sha256"]) not in prior]
    for first in range(0, len(pending), batch_size):
        batch = pending[first:first + batch_size]
        audio = np.zeros((len(batch) * 2, WINDOW_SAMPLES), dtype=np.float32)
        for i, row in enumerate(batch):
            path = work / row["audio"]
            if row["annotation_value"] != "hasbird=0" or row["seconds"] != 10.0:
                raise ValueError(f"Unexpected annotated duration or label for {row['id']}")
            wav_bytes = path.read_bytes()
            if sha256(wav_bytes) != row["wav_sha256"]:
                raise ValueError(f"Media SHA-256 mismatched for {row['id']}")
            wave, rate = sf.read(io.BytesIO(wav_bytes), always_2d=True, dtype="float32")
            signal = mono(wave)
            for j in range(2):
                start = WINDOW_SECONDS * rate * j
                audio[i * 2 + j] = resample(signal[start:start + WINDOW_SECONDS * rate], rate, RATE)
        probabilities = net.session.run([net.output], {net.input: audio})[0]
        if not ((0 <= probabilities) & (probabilities <= 1)).all():
            raise ValueError("BirdNET produced an invalid probability")
        for i, row in enumerate(batch):
            proposals = {}
            for j, scores in enumerate(probabilities[i * 2:i * 2 + 2]):
                if np.ptp(audio[i * 2 + j]) == 0:
                    continue
                for column in columns[scores[columns] >= THRESHOLD]:
                    scientific_name = str(species_names[column])
                    peak = float(scores[column])
                    start, end = j * WINDOW_SECONDS, (j + 1) * WINDOW_SECONDS
                    event = proposals.setdefault(scientific_name, [start, end, peak])
                    event[1] = max(event[1], end)
                    event[2] = max(event[2], peak)
            prior[(row["id"], row["wav_sha256"])] = dict(
                id=row["id"], aves_presence=row["aves_presence"], wav_sha256=row["wav_sha256"],
                events=[dict(species=name, start_s=span[0], end_s=span[1], probability=span[2])
                        for name, span in sorted(proposals.items())],
            )
        if first % (batch_size * 16) == 0 or first + len(batch) == len(pending):
            print(f"BirdNET scored {first + len(batch)}/{len(pending)} newly verified negatives", flush=True)
    result = [prior[(row["id"], row["wav_sha256"])] for row in records]
    species = Counter(event["species"] for row in result for event in row["events"])
    write_gzip(output, result)
    minutes = sum(row["seconds"] for row in records) / 60
    summary = dict(model="BirdNET+ 3.0 Global 12K", model_sha256=model_sha, threshold=THRESHOLD,
                   input_manifest_sha256=input_sha, scoring_method=SCORING_METHOD,
                   files=len(records), minutes=minutes, windows=2 * len(records),
                   files_with_proposal=sum(bool(row["events"]) for row in result), events=sum(species.values()),
                   events_per_minute=sum(species.values()) / minutes, events_per_aves_label=dict(species.most_common()),
                   scores_sha256=sha256(output.read_bytes()))
    write_atomic(receipt, (json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(json.dumps({**summary, "events_per_aves_label": species.most_common(10)}, indent=2), flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("collect", "inventory", "score"))
    cli.add_argument("--cache", type=Path, default=TMP)
    cli.add_argument("--work", type=Path, default=Path(os.environ["LOCALAPPDATA"]) / "Faunavia" / "datasets" /
                     "uccelli-10k" / "negativi" / "freefield1010")
    cli.add_argument("--models", type=Path, default=Path(tempfile.gettempdir()) / "faunavia-bird-eval")
    cli.add_argument("--source", action="append", help="Published archive mirror, repeatable")
    cli.add_argument("--workers", type=int, default=8, choices=range(1, 33))
    cli.add_argument("--mirror-workers", type=int, default=0, choices=range(17),
                     help="Concurrent individual WAV requests to the independently verified public mirror")
    cli.add_argument("--max-blocks", type=int)
    cli.add_argument("--batch-size", type=int, default=8)
    args = cli.parse_args()
    if args.max_blocks is not None and args.max_blocks < 1:
        cli.error("--max-blocks must be positive")
    if args.stage == "score":
        if args.batch_size < 1:
            cli.error("--batch-size must be positive")
        score(args.work, args.models, args.batch_size)
        return
    root = args.work / "audio"
    root.mkdir(exist_ok=True, parents=True)
    args.cache.mkdir(exist_ok=True, parents=True)
    wanted, history, old_ids = candidates(args.cache)
    failures = (fetch_audio(args.cache, root, args.source or [DIRECT_URL], wanted, args.workers,
                            args.max_blocks, args.mirror_workers)
                if args.stage == "collect" else [])
    inventory(args.work, args.cache, root, wanted, history, old_ids, failures)
    if failures:
        raise SystemExit(f"{len(failures)} archive ranges failed; verified clips remain ready to resume")


if __name__ == "__main__":
    main()
