"""Prepare bird-absent smartphone recordings and extract development features only."""

import argparse
import csv
import hashlib
import io
import json
import struct
import wave
import zipfile
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copyfile
from tempfile import gettempdir

from head_warblr import ARCHIVE, LABELS, LABEL_SHA, SIZE, TAIL, DirectoryTail, digest, fetch


HERE = Path(__file__).resolve().parent
OLD_MANIFEST = HERE / "head-warblr.json"
OLD_LOCK = HERE / "head-test-lock.json"
DEV_MANIFEST = HERE / "head2-noise-development.json"
TEST_MANIFEST = HERE / "head2-noise-test.json"
SEED = "faunavia-head-v2/warblr-negative/2026-12-01"
PARTITIONS = {"test": 180, "train": 180, "tune": 60, "calibration": 60}
DOMAIN = "phone-warblr-negative"
TEST_PANEL = "Warblr-negative-v2"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    temporary = path.with_suffix(".json.partial")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_cached(path, legacy_path, url, interval=None):
    if not path.is_file():
        temporary = path.with_suffix(".partial")
        if legacy_path.is_file():
            copyfile(legacy_path, temporary)
        else:
            temporary.write_bytes(fetch(url, interval))
        temporary.replace(path)
    return path.read_bytes()


def selected_ids(labels, legacy):
    rows = list(csv.DictReader(io.StringIO(labels.decode("utf-8-sig"))))
    absent = {row["itemid"] for row in rows if row["datasetid"] == "warblrb10k" and row["hasbird"] == "0"}
    old_ids = {row["id"] for row in legacy}
    if len(absent) != 1955 or len(old_ids) != len(legacy) or not old_ids <= absent:
        raise ValueError("The source labels or the legacy Warblr manifest are inconsistent")
    eligible = sorted(absent - old_ids, key=lambda identifier: digest(f"{SEED}/{identifier}".encode()))
    offset = 0
    partitions = {}
    for split, count in PARTITIONS.items():
        partitions[split] = eligible[offset:offset + count]
        offset += count
    if offset > len(eligible):
        raise ValueError("Insufficient eligible Warblr recordings")
    return partitions, len(absent)


def clip_bytes(path, member, source):
    pcm = path.read_bytes() if path.is_file() else b""
    if len(pcm) == member.file_size and zlib.crc32(pcm) == member.CRC:
        return pcm
    start = member.header_offset
    raw = fetch(source, (start, min(SIZE - 1, start + member.compress_size + 4095)))
    if raw[:4] != b"PK\x03\x04":
        raise ValueError(f"Invalid ZIP header for {member.filename}")
    name_len, extra_len = struct.unpack_from("<HH", raw, 26)
    offset = 30 + name_len + extra_len
    encoded = raw[offset:offset + member.compress_size]
    if member.compress_type == zipfile.ZIP_DEFLATED:
        pcm = zlib.decompress(encoded, -15)
    elif member.compress_type == zipfile.ZIP_STORED:
        pcm = encoded
    else:
        raise ValueError(f"Unsupported ZIP compression for {member.filename}")
    if len(pcm) != member.file_size or zlib.crc32(pcm) != member.CRC:
        raise ValueError(f"ZIP CRC mismatch for {member.filename}")
    temporary = path.with_suffix(".wav.partial")
    temporary.write_bytes(pcm)
    temporary.replace(path)
    return pcm


def audio_identity(blob):
    with wave.open(io.BytesIO(blob)) as wav:
        pcm_hash = hashlib.sha256(struct.pack("<III", wav.getframerate(), wav.getnchannels(), wav.getsampwidth()))
        pcm_hash.update(wav.readframes(wav.getnframes()))
        return wav.getnframes() / wav.getframerate(), pcm_hash.hexdigest()


def verify_disjoint(legacy, development, test):
    all_rows = legacy + development + test
    for field in ("id", "sha256", "pcm_sha256"):
        if len({row[field] for row in all_rows}) != len(all_rows):
            raise ValueError(f"Duplicate recording by {field} across the Warblr panels")


def prepare(work, legacy_cache, source, workers):
    cache = work / "noise-source"
    development = cache / "development" / "warblr"
    holdout = work / "holdout" / "warblr"
    development.mkdir(parents=True, exist_ok=True)
    holdout.mkdir(parents=True, exist_ok=True)
    prior_text = OLD_MANIFEST.read_bytes()
    prior_digest = digest(prior_text.replace(b"\r\n", b"\n"))
    if prior_digest != load_json(OLD_LOCK)["files"][OLD_MANIFEST.name]:
        raise ValueError("Historical Warblr manifest differs from the frozen test")
    prior = json.loads(prior_text)
    legacy = prior["recordings"]
    if len(legacy) != 360:
        raise ValueError("Expected the locked 360-recording Warblr test manifest")
    labels = load_cached(cache / "warblr-labels.csv", legacy_cache / "warblr-labels.csv", LABELS)
    if digest(labels) != LABEL_SHA:
        raise ValueError("Unexpected Warblr label table")
    partitions, eligible = selected_ids(labels, legacy)
    tail = load_cached(cache / "warblr-central.zip", legacy_cache / "warblr-central.zip",
                       source, (SIZE - TAIL, SIZE - 1))
    with zipfile.ZipFile(DirectoryTail(tail)) as archive:
        members = {Path(member.filename).stem: member for member in archive.infolist()
                   if member.filename.endswith(".wav")}

    for row in legacy:
        blob = (legacy_cache / "holdout" / row["audio"]).read_bytes()
        if digest(blob) != row["sha256"]:
            raise ValueError(f"Legacy Warblr SHA-256 mismatch for {row['id']}")
        _, row["pcm_sha256"] = audio_identity(blob)

    def retrieve(item):
        split, identifier = item
        root = holdout if split == "test" else development
        path = root / f"{identifier}.wav"
        blob = clip_bytes(path, members[identifier], source)
        duration, pcm_hash = audio_identity(blob)
        return dict(id=identifier, group=f"Warblr/{identifier}", split=split, scope="file",
                    country="United Kingdom", panel=TEST_PANEL, audio=f"warblr/{path.name}",
                    start_s=0, end_s=duration, focal=None, second=None, truth=[], exhaustive=True,
                    sha256=digest(blob), pcm_sha256=pcm_hash, label="hasbird=0")

    # Interleave panels so both can make progress under partial connectivity.
    items = sorted(((split, identifier) for split, identifiers in partitions.items() for identifier in identifiers),
                   key=lambda item: members[item[1]].header_offset)
    retrieved = {}
    print(f"Fetching {len(items)} selected recordings from {source}", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(retrieve, items):
            retrieved[row["id"]] = row
            if len(retrieved) % 40 == 0:
                print(f"Verified {len(retrieved)} source WAVs", flush=True)

    test = [retrieved[identifier] for identifier in partitions["test"]]
    dev = [retrieved[identifier] for split, identifiers in partitions.items() if split != "test"
           for identifier in identifiers]
    verify_disjoint(legacy, dev, test)
    metadata = {k: v for k, v in prior.items() if k not in ("recordings", "sample")}
    metadata.update(domain=DOMAIN, sample="Seeded SHA-256 order after excluding the historical test IDs",
                    seed=SEED, split_counts=PARTITIONS, eligible_absent=eligible,
                    excluded_legacy_count=len(legacy), excluded_legacy_manifest_sha256=prior_digest,
                    deduplication=["source ID", "WAV SHA-256", "PCM SHA-256 with format"],
                    grouping="Recording identity. Public labels contain no recorder, device, session or site IDs.")
    write_json(DEV_MANIFEST, dict(metadata, recordings=dev))
    write_json(TEST_MANIFEST, dict(metadata, recordings=test))
    print(f"New development recordings {dict(Counter(r['split'] for r in dev))}; {len(test)} held out", flush=True)


def extract(work, models, batch_size):
    from head_features import WINDOW_SECONDS, BirdnetFeatures, wav_windows, write_features

    manifest = load_json(DEV_MANIFEST)
    recordings = manifest["recordings"]
    counts = Counter(row["split"] for row in recordings)
    expected = {key: count for key, count in PARTITIONS.items() if key != "test"}
    if counts != expected or manifest["seed"] != SEED:
        raise ValueError("Unexpected Warblr development partitions")
    if len({row["id"] for row in recordings}) != len(recordings):
        raise ValueError("Duplicate Warblr development recording")
    audio_root = work / "noise-source" / "development"
    extractor = BirdnetFeatures(models)

    def windows():
        for row in recordings:
            if row["audio"] != f"warblr/{row['id']}.wav" or row["label"] != "hasbird=0":
                raise ValueError(f"Unexpected source data for {row['id']}")
            starts = range(0, int(row["end_s"] - WINDOW_SECONDS) + 1, WINDOW_SECONDS)
            provenance = dict(source="Warblr", id=row["id"], sha256=row["sha256"],
                              source_label="hasbird=0", scope="all BirdNET Aves classes",
                              annotation=manifest["labels"], license=manifest["license"],
                              attribution=manifest["attribution"])
            for window in wav_windows(audio_root / row["audio"], sha256=row["sha256"],
                                      clip_id=row["id"], group_id=row["group"], split=row["split"],
                                      domain=DOMAIN, provenance=provenance, overlap_known=True, starts=starts):
                window.quality = "strong_scoped"
                yield window

    def label_absences(arrays):
        avian = arrays["taxonomy"] == "Aves"
        if not avian.any() or avian.all():
            raise ValueError("Unexpected BirdNET taxon groups")
        arrays["labels"][:, avian] = 0

    write_features(extractor, windows(), work / "new-negatives.npz", batch_size,
                   prepare_metadata=label_absences)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "extract"))
    parser.add_argument("work", type=Path)
    temp = Path(gettempdir())
    parser.add_argument("--legacy-cache", type=Path, default=temp / "faunavia-head-v1")
    parser.add_argument("--models", type=Path, default=temp / "faunavia-bird-eval")
    parser.add_argument("--source", default=ARCHIVE, help="ZIP URL or official Archive.org mirror")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args()
    if args.workers <= 0 or args.batch_size <= 0:
        parser.error("--workers and --batch-size must be positive")
    if args.stage == "prepare":
        prepare(args.work, args.legacy_cache, args.source, args.workers)
    else:
        extract(args.work, args.models, args.batch_size)
