"""Extract development-only features from new, strongly annotated recording sites."""

import argparse
import csv
import hashlib
import io
import json
import os
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from itertools import chain
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import numpy as np
import soundfile as sf

from evaluate import mono, seed, table
from head_features import (INPUTS, WABAD_SPLIT, WINDOW_SECONDS, BirdnetFeatures, annotation_window,
                           canonical, verified, windows_for_audio, write_features)


HERE = Path(__file__).resolve().parent
DESIGN = HERE / "head2-field-manifest.json"
ARCHIVE_ROOT = "https://zenodo.org/api/records"
SEED = "head-v2/new-fields/v1"


def file_url(record, filename):
    return f"{ARCHIVE_ROOT}/{record}/files/{quote(filename)}/content"


class RemoteArchive(io.RawIOBase):
    """Seek in a published ZIP, fetching its directory and selected members only."""

    def __init__(self, url, size):
        super().__init__()
        self.url = url
        self.size = size
        self.position = 0
        self.buffer_start = 0
        self.buffer = b""

    def tell(self):
        return self.position

    def seekable(self):
        return True

    def seek(self, offset, whence=io.SEEK_SET):
        self.position = {io.SEEK_SET: 0, io.SEEK_CUR: self.position,
                         io.SEEK_END: self.size}[whence] + offset
        if self.position < 0:
            raise OSError("Cannot seek before start of archive")
        return self.position

    def prefetch(self, start, stop):
        stop = min(stop, self.size)
        expected = f"bytes {start}-{stop - 1}/{self.size}"
        request = Request(self.url, headers={"Range": f"bytes={start}-{stop - 1}"})
        for attempt in range(3):
            try:
                with urlopen(request, timeout=30) as reply:
                    if reply.status != 206 or reply.headers.get("Content-Range") != expected:
                        raise ValueError(f"Invalid byte range for {self.url}: {expected}")
                    data = reply.read()
                if len(data) != stop - start:
                    raise OSError(f"Incomplete byte range for {self.url}: {expected}")
                self.buffer_start, self.buffer = start, data
                return
            except (OSError, URLError, IncompleteRead):
                if attempt == 2:
                    raise
                sleep(2 ** attempt)

    def read(self, size=-1):
        start = self.position
        stop = min(self.size, start + size) if size >= 0 else self.size
        if stop <= start:
            return b""
        if not (self.buffer_start <= start and stop <= self.buffer_start + len(self.buffer)):
            self.prefetch(start, max(stop, start + 65536))
        self.position = stop
        return self.buffer[start - self.buffer_start:stop - self.buffer_start]


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def pick_recordings(rows, limit):
    """Sample recordings by hash, spreading picks across dates before repeating any date."""
    dates = defaultdict(list)
    ordered = sorted(rows.items(), key=lambda row: seed(f"{SEED}/{row[0]}"))
    for filename, row in ordered:
        dates[row["date"]].append(filename)
    balanced = sorted(ordered, key=lambda row: dates[row[1]["date"]].index(row[0]))
    return dict(balanced[:limit])


def wav_members(cache, record, filename, size, wanted):
    local = cache / filename
    remote = None if local.exists() else RemoteArchive(file_url(record, filename), size)
    if remote:
        remote.prefetch(max(0, size - (1 << 18)), size)
    with zipfile.ZipFile(remote or local) as archive:
        found = {}
        for info in archive.infolist():
            basename = Path(info.filename).name
            if basename not in wanted or "__MACOSX" in info.filename.split("/"):
                continue
            if basename in found:
                raise ValueError(f"Duplicate recording {basename} in {filename}")
            found[basename] = info
        if set(found) != set(wanted):
            raise ValueError(f"Missing in {filename}: {sorted(set(wanted) - set(found))}")
        for basename, info in sorted(found.items(), key=lambda entry: (entry[1].compress_size, entry[0])):
            relative = Path(filename).stem / Path(basename)
            path = cache / relative
            if not path.exists():
                if remote:
                    remote.prefetch(info.header_offset, info.header_offset + info.compress_size + 65536)
                audio = archive.read(info)
                path.parent.mkdir(parents=True, exist_ok=True)
                pending = path.with_suffix(path.suffix + ".partial")
                pending.write_bytes(audio)
                pending.replace(path)
            yield basename, path


def wabad_jobs(model_cache, design, bird_names):
    recordings = defaultdict(dict)
    site_table = verified(model_cache / "sites.csv", INPUTS["sites.csv"]["sha256"])
    with site_table.open(encoding="latin-1", newline="") as handle:
        sites = {row["Site ID"]: row for row in csv.DictReader(handle)}
    source = design["sources"]["WABAD"]
    if set(source["sites"]) & set(WABAD_SPLIT):
        raise ValueError("An existing WABAD development site is present in the new source plan")
    for row in table(verified(model_cache / "wab.csv", INPUTS["wab.csv"]["sha256"])):
        site, basename = row["Site"], row["Recording"]
        if site not in source["sites"]:
            continue
        date = basename.split("_")[1]
        entry = recordings[site].setdefault(basename, {"date": date, "events": []})
        entry["events"].append((float(row["Begin_Time_(s)"]), float(row["End_Time_(s)"]),
                                canonical(row["Species"].strip())))
    for site, spec in source["sites"].items():
        filename = f"{site}.zip"
        metadata = sites[site]
        selected = pick_recordings(recordings[site], source["recordings_per_site"])
        for row in selected.values():
            row["unknown"] = [(a, b) for a, b, name in row["events"] if name not in bird_names]
            row["events"] = [(a, b, name) for a, b, name in row["events"] if name in bird_names]
            row.update(group=f"WABAD/{site}", split=spec["split"], domain="WABAD",
                       coords=[float(metadata["Latitude"]), float(metadata["Longitude"])],
                       location=metadata["Study area"], audio=file_url(source["record"], filename),
                       annotation=INPUTS["wab.csv"]["url"], license=source["license"],
                       uniform=source["uniform_windows"])
        yield site, source["record"], filename, spec["archive_bytes"], selected


def northeast_jobs(cache, design, bird_names, available_only):
    source = design["sources"]["NE-USA"]
    if set(source["parks"]) - {"KAWW", "HBEF"}:
        raise ValueError("The Northeastern source plan may only use KAWW and HBEF")
    for name, sha256 in source["inputs"].items():
        path = cache / name
        if not path.exists() and not available_only:
            path.parent.mkdir(parents=True, exist_ok=True)
            pending = path.with_suffix(path.suffix + ".partial")
            with urlopen(file_url(source["record"], name), timeout=30) as reply:
                pending.write_bytes(reply.read())
            verified(pending, sha256).replace(path)
        verified(path, sha256)
    sites = {row["SiteID"]: row for row in table(cache / "site_metadata.csv")}
    taxa = {row["AOU_Code"]: row for row in table(cache / "species_metadata.csv")}
    candidate = defaultdict(dict)
    archive_name = "DatasetSIMR_Recordings.zip"
    audio = file_url(source["record"], archive_name)
    annotations = "DatasetSIMR_Annotations.zip"
    selected = {}
    for row in table(cache / "recording_metadata.csv"):
        park = row["ParkID"]
        if park not in source["parks"] or row["Dataset_ID"] != "DatasetSIMR":
            continue
        coordinates = sites[row["SiteID"]]
        if coordinates["ParkID"] != park:
            raise ValueError(f"Inconsistent park metadata: {row['SiteID']}")
        candidate[(park, row["SiteID"])][row["Recording_FileName"]] = {
            "date": row["Date"], "annotation_member": row["Annotation_FileName"],
            "group": f"NE-USA/{park}/{row['SiteID']}", "split": source["parks"][park],
            "domain": "NE-USA", "coords": [float(coordinates["Latitude"]), float(coordinates["Longitude"])],
            "location": park, "audio": audio, "annotation": file_url(source["record"], annotations),
            "license": source["license"], "uniform": source["uniform_windows"],
        }
    for park in source["parks"]:
        keys = sorted((key for key in candidate if key[0] == park), key=lambda k: seed(f"{SEED}/{k}"))
        for key in keys[:source["sites_per_park"]]:
            selected.update(pick_recordings(candidate[key], source["recordings_per_site"]))
    with zipfile.ZipFile(cache / annotations) as annotated:
        members = {Path(name).name: name for name in annotated.namelist() if not name.startswith("__MACOSX/")}
        for row in selected.values():
            data = annotated.read(members[row["annotation_member"]]).decode("utf-8-sig")
            row["events"], row["unknown"] = [], []
            for value in csv.DictReader(io.StringIO(data), delimiter="\t"):
                taxon = taxa[value["Species"].strip()]
                if taxon["IsBird"] == "No":
                    continue
                start = float(value["Begin Time (s)"])
                stop = float(value["End Time (s)"])
                name = canonical(taxon["Scientific_Name"])
                if taxon["IsBird"] == "Yes" and name in bird_names:
                    row["events"].append((start, stop, name))
                else:
                    row["unknown"].append((start, stop))
    yield "NE-USA", source["record"], archive_name, source["archive_bytes"], selected


def cache_job(cache, job, available_only=False):
    site, record, archive, size, selected = job
    paths = {basename: cache / Path(archive).stem / basename for basename in selected}
    missing = {name for name, path in paths.items() if not path.is_file()}
    if available_only:
        paths = {name: path for name, path in paths.items() if name not in missing}
    elif missing:
        paths.update(wav_members(cache, record, archive, size, missing))
    print(f"Cached {len(paths)}/{len(selected)} recordings for {site}", flush=True)
    return [(basename, path, selected[basename]) for basename, path in sorted(paths.items())]


def recording_windows(basename, path, row):
    audio_sha256 = digest(path)
    if row.get("locked_sha256", audio_sha256) != audio_sha256:
        raise ValueError(f"SHA-256 mismatch for locked audio member: {basename}")
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    starts = range(0, len(audio) // rate - WINDOW_SECONDS + 1, WINDOW_SECONDS)
    order = sorted(starts, key=lambda start: seed(f"{SEED}/{basename}/{start}"))
    selected = set(order[:row["uniform"]])
    strata = set()
    for start in order:
        present, _, secondary = annotation_window(row["events"], start, start + WINDOW_SECONDS)
        stratum = "overlap" if secondary else "multiple" if len(present) > 1 else "single" if present else "none"
        unknown = any(a < start + WINDOW_SECONDS and b > start for a, b in row["unknown"])
        if stratum not in strata and not unknown:
            selected.add(start)
            strata.add(stratum)
    scope = {name for _, _, name in row["events"]}
    provenance = {
        "audio": row["audio"], "audio_member": basename, "audio_member_sha256": audio_sha256,
        "annotations": row["annotation"], "license": row["license"], "recording_date": row["date"],
        "site_coordinates": row["coords"], "location": row["location"],
    }
    if "annotation_member" in row:
        provenance["annotation_member"] = row["annotation_member"]
    for window in windows_for_audio(
        mono(audio), sample_rate=rate, clip_id=f"{row['domain']}/{basename}",
        group_id=row["group"], split=row["split"], domain=row["domain"], events=row["events"],
        verified_scope=scope, starts=sorted(selected), overlap_known=True, provenance=provenance,
    ):
        if any(a < window.end_sec and b > window.start_sec for a, b in row["unknown"]):
            window.absent = ()
            window.overlap_known = window.overlap
            window.quality = "event_positive" if window.present else "unannotated"
        yield window


def summaries(arrays):
    groups = {}
    for group in np.unique(arrays["group_id"]):
        chosen = arrays["group_id"] == group
        values = arrays["labels"][chosen]
        counts = (values == 1).sum(axis=1)
        groups[group] = {
            "split": str(arrays["split"][chosen][0]), "recordings": int(np.unique(arrays["clip_id"][chosen]).size),
            "windows": int(chosen.sum()), "windows_with_species": int((counts > 0).sum()),
            "windows_with_multiple_species": int((counts > 1).sum()),
            "confirmed_overlap_windows": int(arrays["overlap"][chosen].sum()),
            "windows_with_scoped_absences": int((values == 0).any(axis=1).sum()),
            "windows_with_only_scoped_absences": int(((counts == 0) & (values == 0).any(axis=1)).sum()),
            "positive_species": int((values == 1).any(axis=0).sum()),
            "positive_targets": int(counts.sum()), "scoped_negative_targets": int((values == 0).sum()),
        }
    originals = sorted(set(zip(arrays["clip_id"], arrays["provenance"])))
    return {"groups": groups, "split_windows": dict(Counter(arrays["split"])),
            "recordings": {clip: json.loads(record) for clip, record in originals}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--source", choices=("WABAD", "NE-USA"), action="append")
    parser.add_argument("--site", action="append", help="Limit extraction/download to named archive jobs")
    parser.add_argument("--available-only", action="store_true", help="Use only completely downloaded recordings")
    parser.add_argument("--locked", nargs="?", const="main", choices=("main", "extra"),
                        help="Reproduce an exact recording inventory in the manifest")
    parser.add_argument("--exclude-report", type=Path, help="Use no recording listed in this earlier extraction report")
    args = parser.parse_args()
    design = json.loads(DESIGN.read_text(encoding="utf8"))
    classes = table(verified(args.models / "bn3.csv", INPUTS["bn3.csv"]["sha256"]))
    bird_names = {canonical(row["scientific_name"]) for row in classes if row["taxon_group"] == "Aves"}
    sources = args.source or list(design["sources"])
    jobs = []
    if "WABAD" in sources:
        jobs.extend(wabad_jobs(args.models, design, bird_names))
    if "NE-USA" in sources:
        jobs.extend(northeast_jobs(args.cache, design, bird_names, args.available_only))
    if args.site:
        jobs = [job for job in jobs if job[0] in args.site]
    expected = design["acquisitions"][args.locked]["audio_member_sha256"] if args.locked else {}
    earlier = (json.loads(args.exclude_report.read_text(encoding="utf8"))["recordings"]
               if args.exclude_report else {})
    if expected or earlier:
        matched = set()
        for _, _, _, _, selected in jobs:
            for basename, row in list(selected.items()):
                clip_id = f"{row['domain']}/{basename}"
                if clip_id in expected:
                    row["locked_sha256"] = expected[clip_id]
                    matched.add(clip_id)
                elif expected or clip_id in earlier:
                    del selected[basename]
        if matched != set(expected):
            parser.error(f"Locked inventory entries missing from selected jobs: {sorted(set(expected) - matched)}")
        if args.locked and args.available_only:
            parser.error("--locked requires every recording in the recorded inventory")
    if not jobs:
        parser.error("No jobs match the selected sources and sites")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        downloaded = list(pool.map(lambda job: cache_job(args.cache, job, args.available_only), jobs))
    if args.output:
        records = list(chain.from_iterable(downloaded))
        report = {}
        write_features(BirdnetFeatures(args.models),
                       chain.from_iterable(recording_windows(*record) for record in records),
                       args.output, prepare_metadata=lambda arrays: report.update(summaries(arrays)))
        if args.report:
            temp = args.report.with_suffix(".json.partial")
            temp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
            os.replace(temp, args.report)


if __name__ == "__main__":
    main()
