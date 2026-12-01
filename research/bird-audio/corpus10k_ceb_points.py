"""Resume and validate the point-labelled CEB training soundscapes."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import tarfile
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
SOURCE = "https://zenodo.org/records/21821133"
ARCHIVE = f"{SOURCE}/files/train_soundscape.tar.gz?download=1"
PREVIOUS_ARCHIVE = "https://zenodo.org/api/records/20762099/files/train_soundscape.tar.gz/content"
ANNOTATIONS = f"{SOURCE}/files/train_soundscape.csv?download=1"
ARCHIVE_SIZE = 46_546_155_778
ARCHIVE_MD5 = "56d088cf27def2f22b8a905bb70c925c"
LABELS_MD5 = "55b5e3f99566c5bb3ba4fb5b833424da"
MEMBER = re.compile(r"TR[0-9]+/[0-9]+\.flac")
SLICE = re.compile(r"train_soundscape\.range-([0-9]+)\.gz\.part")
LICENSE = "https://creativecommons.org/licenses/by/4.0/"


class PrefixSnapshot:
    """Keep extraction bounded to the bytes present when it began."""

    def __init__(self, stream, length):
        self.stream = stream
        self.remaining = length

    def read(self, length):
        data = self.stream.read(min(length, self.remaining) if length >= 0 else self.remaining)
        self.remaining -= len(data)
        return data


def md5(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "md5").hexdigest()


def fetch_range(path, start, stop, deadline, url, origin):
    range_start = max(origin, start - 8192)
    request = Request(url, headers={"Range": f"bytes={range_start}-{stop}",
                                        "Accept-Encoding": "identity",
                                        "User-Agent": "Faunavia dataset research (CEB download)"})
    expected_range = f"bytes {range_start}-{stop}/{ARCHIVE_SIZE}"
    with urlopen(request, timeout=30) as response:
        if response.status != 206 or response.headers.get("Content-Range") != expected_range:
            raise ValueError("Zenodo did not return the exact requested range")
        if response.headers.get("Content-Length") != str(stop - range_start + 1):
            raise ValueError("The reported body length differs from the requested range")
        if response.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("Unexpected HTTP encoding for an archive byte range")
        if start > range_start:
            with path.open("rb") as saved:
                saved.seek(range_start - origin)
                expected_overlap = saved.read(start - range_start)
            overlap = response.read(start - range_start)
            if len(overlap) != len(expected_overlap):
                raise OSError("The response ended during the overlap check")
            if overlap != expected_overlap:
                raise ValueError("Zenodo's prefix overlap differs from the saved bytes")
        with path.open("ab") as stream:
            if stream.tell() != start - origin:
                raise ValueError("The prefix changed during the request")
            remaining = stop - start + 1
            while remaining and monotonic() < deadline:
                try:
                    chunk = response.read1(min(65536, remaining))
                except http.client.IncompleteRead as error:
                    chunk = error.partial
                if not chunk:
                    break
                stream.write(chunk)
                remaining -= len(chunk)


def fetch(path, additional_mib, budget_seconds, url, origin):
    path.parent.mkdir(parents=True, exist_ok=True)
    start = origin + (path.stat().st_size if path.exists() else 0)
    if start > ARCHIVE_SIZE:
        raise ValueError("The existing prefix exceeds the published archive size")
    stop = min(ARCHIVE_SIZE, start + additional_mib * 1024**2) - 1
    begin = monotonic()
    deadline = begin + budget_seconds
    offset = start
    consecutive_empty = 0
    while offset <= stop and monotonic() < deadline:
        retry_delay = 10
        try:
            fetch_range(path, offset, stop, deadline, url, origin)
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504}:
                raise
            retry_after = error.headers.get("Retry-After", "")
            retry_delay = max(retry_delay, int(retry_after) if retry_after.isdigit() else 60)
            print(f"HTTP {error.code}, waiting {retry_delay} s before another request", flush=True)
        except (URLError, OSError, http.client.HTTPException) as error:
            print(f"Interrupted transfer ({type(error).__name__})", flush=True)
        end = origin + (path.stat().st_size if path.exists() else 0)
        consecutive_empty = consecutive_empty + 1 if end == offset else 0
        print(json.dumps({"download_url": url, "range_start": offset, "slice_origin": origin,
                          "archive_position": end, "elapsed_s": round(monotonic() - begin, 2)}),
              flush=True)
        offset = end
        if offset > stop or consecutive_empty >= 3 or monotonic() + retry_delay >= deadline:
            break
        sleep(retry_delay)
    if origin == 0 and offset == ARCHIVE_SIZE and md5(path) != ARCHIVE_MD5:
        raise ValueError("The full archive differs from Zenodo's MD5")


def read_labels(path):
    if md5(path) != LABELS_MD5:
        raise ValueError("The labels CSV differs from Zenodo v1.1")
    by_member = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for line, row in enumerate(csv.DictReader(stream), start=2):
            member = row.pop("filepath")
            if (not MEMBER.fullmatch(member) or row["dataset_name"] != "train_soundscape"
                    or row["label_quality"] != "weak" or row["license"] != "CC-BY 4.0"):
                raise ValueError(f"Unexpected label provenance at CSV line {line}")
            row["source_csv_line"] = line
            row["start_time"] = float(row["start_time"])
            row["end_time"] = float(row["end_time"])
            by_member[member].append(row)
    return by_member


def point_labels(labels, duration):
    annotated = []
    for label in labels:
        row = dict(label)
        codes = [x for x in row["ebird_code_multilabel"].split("|") if x]
        start, end = row["start_time"], row["end_time"]
        row["window_midpoint_s"] = round((start + end) / 2, 6)
        row["margin_before_s"] = row["margin_after_s"] = (
            round((end - start) / 2, 6))
        row["distinct_ebird_codes"] = sorted(set(codes))
        row["window_within_media"] = 0 <= start < end <= duration + 0.002
        row["evidence_type"] = "weak_point_centred_window" if codes else "published_window_other"
        if row["label_status"] == "10s_adjusted":
            row["evidence_type"] = "weak_clip_presence_adjusted_window"
        annotated.append(row)
    return annotated


def save_reports(root, rows, info):
    for name in (root, HERE):
        manifest = name / "corpus10k_ceb_points.jsonl.gz"
        temporary = manifest.with_suffix(".tmp")
        with temporary.open("wb") as stream:
            with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as zipped:
                with io.TextIOWrapper(zipped, encoding="utf-8") as text:
                    for row in rows:
                        text.write(json.dumps(row, ensure_ascii=False) + "\n")
        os.replace(temporary, manifest)
        with manifest.open("rb") as stream:
            info["manifest_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        summary = name / "corpus10k_ceb_points_summary.json"
        temporary = summary.with_suffix(".tmp")
        temporary.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, summary)


def extract(prefix, labels_path, root, slices):
    from corpus10k_audio import inspect_pcm
    from corpus10k_ceb_points_slice import recover_members, verify_flac_md5

    by_member = read_labels(labels_path)
    root.mkdir(exist_ok=True, parents=True)
    size = prefix.stat().st_size
    if size > ARCHIVE_SIZE:
        raise ValueError("The archive exceeds its published size")
    verified_archive = size == ARCHIVE_SIZE
    if verified_archive and md5(prefix) != ARCHIVE_MD5:
        raise ValueError("The full archive differs from Zenodo's MD5")
    rows = []
    errors = {}
    seen_pcm = {}
    seen_member = set()
    truncated = False

    def retain(entry, raw, recovery=None):
        target = root / "audio" / entry.name
        target.parent.mkdir(exist_ok=True, parents=True)
        staged = target.with_suffix(".flac.part")
        digest = hashlib.sha256(raw).hexdigest()
        staged.write_bytes(raw)
        try:
            try:
                proof = inspect_pcm(staged, reference_duration=None)
                if recovery:
                    recovery = dict(recovery, flac_streaminfo_md5=verify_flac_md5(staged, raw))
            except (ValueError, RuntimeError) as error:
                errors[entry.name] = str(error)
                return
            os.replace(staged, target)
        finally:
            staged.unlink(missing_ok=True)
        identifier = f"CEB-TRAIN-{entry.name.removesuffix('.flac').replace('/', '-')}"
        project = entry.name.split("/")[0]
        annotations = point_labels(by_member[entry.name], proof["duration_s"])
        codes = {code for row in annotations if row["window_within_media"]
                 for code in row["distinct_ebird_codes"]}
        multi = sum(len(row["distinct_ebird_codes"]) >= 2 and row["window_within_media"]
                    for row in annotations)
        duplicate = seen_pcm.setdefault(proof["pcm_sha256"], identifier)
        rows.append(dict(id=identifier, audio=target.relative_to(root).as_posix(),
                         archive_member=entry.name, project_group=project,
                         parent_session_id=None, device=None, subset="train_soundscape",
                         source_url=SOURCE, annotation_url=ANNOTATIONS,
                         license_url=LICENSE, annotation_author="Ralph Martin",
                         attribution="Ralph Martin and collaborators, Central European Birds v1.1",
                         flac_bytes=entry.size, flac_sha256=digest, **proof,
                         ebird_codes=sorted(codes), multiple_species=len(codes)>=2,
                         multi_label_windows=multi,
                         duplicate_pcm_of=duplicate if duplicate != identifier else None,
                         archive_slice_proof=recovery, annotations=annotations))

    try:
        with prefix.open("rb") as raw_prefix, gzip.GzipFile(
                fileobj=PrefixSnapshot(raw_prefix, size), mode="rb") as archive_stream:
            with tarfile.open(fileobj=archive_stream, mode="r|") as archive:
                for entry in archive:
                    if entry.name not in by_member:
                        if entry.isfile():
                            errors[entry.name] = "Archive member has no annotation"
                        continue
                    if not entry.isfile() or entry.name in seen_member:
                        raise ValueError(f"Unexpected archive entry {entry.name}")
                    raw = archive.extractfile(entry).read()
                    if len(raw) != entry.size:
                        raise EOFError(f"Incomplete member {entry.name}")
                    retain(entry, raw)
                    seen_member.add(entry.name)
            if verified_archive:
                while archive_stream.read(1024**2):
                    pass
    except (EOFError, tarfile.ReadError):
        if verified_archive:
            raise
        truncated = True
    for origin, slice_path in slices:
        try:
            for entry, raw, recovery in recover_members(slice_path, origin):
                if entry.name in by_member and entry.name not in seen_member:
                    retain(entry, raw, recovery)
                    seen_member.add(entry.name)
        except ValueError as error:
            errors[f"archive_slice_{origin}"] = str(error)
    status_counts = Counter(a["label_status"] for annotations in by_member.values()
                            for a in annotations)
    all_codes = {
        member: [set(a["ebird_code_multilabel"].split("|")) - {""} for a in annotations]
        for member, annotations in by_member.items()
    }
    published_multi_counts = [sum(len(codes) >= 2 for codes in annotations)
                              for annotations in all_codes.values()]
    info = dict(source_url=SOURCE, archive_url=ARCHIVE, archive_size=ARCHIVE_SIZE,
                archive_md5=ARCHIVE_MD5, annotation_url=ANNOTATIONS, annotation_md5=LABELS_MD5,
                archive_prefix_bytes=size, verified_archive_md5=verified_archive,
                ended_at_partial_member=truncated, published_files=len(by_member),
                published_annotations=sum(map(len, by_member.values())),
                published_annotation_status=dict(status_counts),
                published_files_with_multiple_codes=sum(len(set().union(*annotations)) >= 2
                                                        for annotations in all_codes.values()),
                published_multi_label_windows=sum(published_multi_counts),
                published_files_with_multi_label_window=sum(bool(n) for n in published_multi_counts),
                decoded_files=len(rows), distinct_pcm_files=len(seen_pcm),
                decoded_files_from_verified_slices=sum(bool(row["archive_slice_proof"]) for row in rows),
                project_groups=sorted({row["project_group"] for row in rows}),
                parent_sessions_verified=0, counted_as_new_originals=0,
                decoded_seconds=round(sum(row["duration_s"] for row in rows), 3),
                decoded_annotations=sum(len(row["annotations"]) for row in rows),
                files_with_multiple_species=sum(row["multiple_species"] for row in rows),
                validated_multi_label_windows=sum(row["multi_label_windows"] for row in rows),
                windows_outside_media=sum(not a["window_within_media"] for row in rows
                                          for a in row["annotations"]),
                annotation_status=dict(Counter(a["label_status"] for row in rows
                                               for a in row["annotations"])),
                exceptions=errors)
    save_reports(root, rows, info)
    print(json.dumps(info, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    local = Path(os.environ["LOCALAPPDATA"]) / "Faunavia/datasets/uccelli-10k"
    destination = local / "ambientali/ceb-points"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "extract"])
    parser.add_argument("--prefix", type=Path, default=destination / "train_soundscape.tar.gz.part")
    parser.add_argument("--labels", type=Path, default=local / "fonti/ceb-soundscape-points.csv")
    parser.add_argument("--root", type=Path, default=destination)
    parser.add_argument("--additional-mib", type=int, default=64)
    parser.add_argument("--budget-seconds", type=int, default=180)
    parser.add_argument("--archive-offset", type=int, default=0,
                        help="Beginning of a separate archive slice, when fetch also has --prefix")
    parser.add_argument("--slice", action="append", nargs=2, default=[], metavar=("OFFSET", "PATH"),
                        help="Also verify and extract complete members from a saved archive slice")
    parser.add_argument("--previous-release", action="store_true",
                        help="Use the byte-identical Zenodo v1 archive")
    args = parser.parse_args()
    if min(args.additional_mib, args.budget_seconds) <= 0:
        parser.error("Transfer limits must be strictly positive")
    if not 0 <= args.archive_offset < ARCHIVE_SIZE or (args.archive_offset and (
            args.command != "fetch" or args.prefix == destination / "train_soundscape.tar.gz.part")):
        parser.error("A nonzero archive offset requires fetching into a separate path")
    if args.command == "fetch":
        url = PREVIOUS_ARCHIVE if args.previous_release else ARCHIVE
        fetch(args.prefix, args.additional_mib, args.budget_seconds, url, args.archive_offset)
    else:
        slices = {Path(path): int(offset) for offset, path in args.slice}
        for path in sorted(args.root.glob("train_soundscape.range-*.gz.part")):
            match = SLICE.fullmatch(path.name)
            if match:
                slices.setdefault(path, int(match[1]))
        extract(args.prefix, args.labels, args.root, [(offset, path) for path, offset in slices.items()])
