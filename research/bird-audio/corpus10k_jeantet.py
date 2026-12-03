"""Verify and acquire the published Jeantet focal-song recordings."""

import argparse
import base64
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
import zipfile

from corpus10k_xc import HERE, classify_device, historical_ids


SOURCE = "https://zenodo.org/records/7828148"
ALP = "https://projects.earthspecies.org/alp-data/1.12.0/datasets-available/#xenocantoannotatedjeantet23"
ASSET_PREFIX = "xeno_canto_annotated_jeantet_2023/"
GCS = "https://storage.googleapis.com/esp-data-274503/"
ARCHIVE_SIZE = 1_375_922_790
CHECKSUMS = {
    "jeantet-annotations.zip": "31606f08b7001d93a4a7796dd77ae18e",
    "jeantet-original-metadata.csv": "73a990e2916aa5dea1a33253b9e9d20e",
}
SOURCE_CATALOGUES = (
    "jeantet.csv", "jeantet-audio-tail.bin", "jeantet-audio-tail.headers",
    "jeantet-esp-objects.json", "jeantet-naturalis.json",
)


class ArchiveSuffix(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.origin = ARCHIVE_SIZE - len(data)

    def tell(self):
        return super().tell() + self.origin

    def seek(self, offset, whence=0):
        if whence == os.SEEK_SET:
            offset -= self.origin
        super().seek(offset, whence)
        return self.tell()


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def csv_rows(path, delimiter=","):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=delimiter))


def known_phone_ids(corpus):
    source_names = ("corpus10k_xc_catalogue", "corpus10k_xc_remarks", "corpus10k_xc_device_extra")
    plans = [HERE / f"{name}.jsonl.gz" for name in source_names]
    plans.extend(sorted((corpus / "fonti").glob("telefoni*.jsonl.gz")))
    result = set()
    for path in plans:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get("phone_family"):
                    result.add(row["id"])
    return result


def timeline(svl, raven):
    tree = ET.fromstring(svl)
    rate = int(tree.find("./data/model").get("sampleRate"))
    raven_events = Counter()
    taxa = set()
    for event in csv.DictReader(io.StringIO(raven), delimiter="\t"):
        start = float(event["Begin Time (s)"]) * rate
        end = float(event["End Time (s)"]) * rate
        if abs(start - round(start)) > 1e-4 or abs(end - round(end)) > 1e-4:
            raise ValueError("A Raven event differs from the original sample grid")
        raven_events[round(start), round(end)] += 1
        taxa.add(event["Species"])
    if len(taxa) != 1:
        raise ValueError("The Raven file does not describe exactly one focal species")
    species = next(iter(taxa))
    annotations = []
    for point in tree.findall("./data/dataset/point"):
        frame = int(point.get("frame"))
        length = int(point.get("duration"))
        label = point.get("label") or ""
        key = (frame, frame + length)
        in_raven = raven_events[key] > 0
        if in_raven:
            raven_events[key] -= 1
        annotations.append(dict(
            species=species, onset_s=frame / rate, offset_s=(frame + length) / rate,
            start_frame=frame, end_frame=frame + length, reference_sample_rate=rate,
            original_label=label, low_hz=float(point.get("value")),
            high_hz=float(point.get("value")) + float(point.get("extent")), raven_verified=in_raven,
            left_censored=frame == 0, positive_duration=length > 0,
            single_sample_mark=length == 1, evidence="human_svl_focal"))
    if any(raven_events.values()) or not annotations:
        raise ValueError("Unexpected Raven or focal label mismatch")
    return annotations


def prepare(work, corpus):
    for asset, expected in CHECKSUMS.items():
        if digest(work / asset, "md5") != expected:
            raise ValueError(f"{asset} differs from its Zenodo checksum")
    body = (work / "jeantet-audio-tail.bin").read_bytes()
    headers = (work / "jeantet-audio-tail.headers").read_text(encoding="ascii")
    expected = f"content-range: bytes {ARCHIVE_SIZE - len(body)}-{ARCHIVE_SIZE - 1}/{ARCHIVE_SIZE}"
    if expected not in headers.lower():
        raise ValueError("The published audio ZIP index was retrieved from a different range")
    with zipfile.ZipFile(ArchiveSuffix(body)) as archive:
        author_audio = {Path(x.filename).stem: x for x in archive.infolist() if not x.is_dir()}
    alp_rows = csv_rows(work / "jeantet.csv")
    original_rows = {f"XC{x['id']}": x for x in csv_rows(work / "jeantet-original-metadata.csv", ";")}
    listing = json.loads((work / "jeantet-esp-objects.json").read_text(encoding="utf-8"))
    if listing.get("nextPageToken"):
        raise ValueError("The public GCS inventory is incomplete")
    wav_objects = {x["name"]: x for x in listing["items"]}
    naturalis = json.loads((work / "jeantet-naturalis.json").read_text(encoding="utf-8"))
    historical, _ = historical_ids()
    known_phones = known_phone_ids(corpus)
    current = {row["id"]: row for row in csv_rows(corpus / "catalogo-generale.csv")
               if row["source"] != "jeantet"}
    plan = []
    with zipfile.ZipFile(work / "jeantet-annotations.zip") as archive:
        author_annotations = {Path(x).stem: x for x in archive.namelist() if x.endswith(".svl")}
        for row in alp_rows:
            identifier = row["xeno_canto_id"]
            if not re.fullmatch(r"XC\d+", identifier):
                raise ValueError(f"Bad Xeno-canto identifier {identifier}")
            original = original_rows[identifier]
            asset = wav_objects[ASSET_PREFIX + row["relative_path"]]
            name = Path(row["audio_file_name"]).stem
            ann = author_annotations[name]
            audio = author_audio[name]
            svl = archive.read(ann)
            annotations = timeline(svl, row["selection_table"])
            if (annotations[0]["species"] != original["Scientifique_name"].strip() or
                    Path(ann).parent.name != Path(audio.filename).parent.name):
                raise ValueError(f"Original annotation, taxonomy or split differs for {identifier}")
            xeno = naturalis.get(identifier, {})
            group = current.get(identifier)
            device = xeno.get("captureDevice") or None
            history = ("historical_xc" if int(identifier[2:]) in historical else
                       "current_catalogue" if group else None)
            plan.append(dict(id=identifier, species=annotations[0]["species"], source="jeantet",
                             source_url=SOURCE, alp_loader=ALP,
                             observation_url=f"https://xeno-canto.org/{identifier[2:]}",
                             annotator="Lorène Jeantet et équipe", recordist=original["rec"],
                             focal_name_author_metadata=original["Scientifique_name"],
                             country=original["cnt"], recorded_date=original["date"],
                             annotation_scope="manual_focal_species_only", device=device,
                             phone_confirmed=(identifier in known_phones or bool(classify_device(device or "")[2])),
                             original_audio_license=xeno.get("license"),
                             release_license="CC BY 4.0", album_split=ann.split("/")[0],
                             author_svl_member=ann, author_svl_sha256=hashlib.sha256(svl).hexdigest(),
                             raven_path=f"raven/{identifier}.txt",
                             raven_sha256=hashlib.sha256(row["selection_table"].encode()).hexdigest(),
                             author_audio_member=audio.filename, author_audio_crc32=f"{audio.CRC:08x}",
                             author_audio_bytes=audio.file_size,
                             author_audio_zip_offset=audio.header_offset,
                             author_audio_compressed_bytes=audio.compress_size,
                             alp_wav_object=asset["name"],
                             alp_wav_generation=asset["generation"], alp_wav_bytes=int(asset["size"]),
                             alp_wav_md5=base64.b64decode(asset["md5Hash"]).hex(),
                             raven_table=row["selection_table"], annotations=annotations,
                             linked_original_id=identifier if history else None,
                             linked_existing_media=group["file"] if group else None,
                             duplicate_class=history))
    if len(plan) != len(wav_objects) or len(plan) != len({row["id"] for row in plan}):
        raise ValueError("The original and ALP inventories are inconsistent")
    return plan


def atomic_write(path, data):
    partial = path.with_name(f"{path.name}.{os.getpid()}.part")
    with partial.open("wb") as stream:
        stream.write(data)
    os.replace(partial, path)


def ensure_wav(row, root):
    from corpus10k_audio import inspect_pcm

    wav = root / "audio" / f"{row['id']}.wav"
    partial = wav.with_suffix(".wav.part")
    if not wav.exists():
        url = GCS + quote(row["alp_wav_object"], safe="/") + "?generation=" + row["alp_wav_generation"]
        expected = row["alp_wav_bytes"]
        for delay in (0, 5, 15):
            time.sleep(delay)
            try:
                count = partial.stat().st_size if partial.exists() else 0
                if count > expected:
                    partial.unlink()
                    count = 0
                if count < expected:
                    headers = {"Accept-Encoding": "identity", "User-Agent": "Faunavia Jeantet research collection"}
                    if count:
                        headers["Range"] = f"bytes={count}-{expected - 1}"
                    request = Request(url, headers=headers)
                    with urlopen(request, timeout=45) as response:
                        if response.headers.get("x-goog-generation") != row["alp_wav_generation"]:
                            raise ValueError("GCS did not return the pinned object")
                        if response.status != (206 if count else 200) or (
                                count and response.headers.get("Content-Range") !=
                                f"bytes {count}-{expected - 1}/{expected}"):
                            raise ValueError("GCS did not return the requested interval")
                        remaining = expected - count
                        if response.headers.get("Content-Length") != str(remaining):
                            raise ValueError("GCS object size differs from the public inventory")
                        with partial.open("ab") as stream:
                            while remaining:
                                block = response.read1(min(65536, remaining))
                                if not block:
                                    raise IOError("Truncated WAV")
                                remaining -= len(block)
                                stream.write(block)
                if digest(partial, "md5") != row["alp_wav_md5"]:
                    partial.unlink()
                    raise IOError("WAV differs from the declared GCS checksum")
                os.replace(partial, wav)
                break
            except (OSError, URLError, http.client.HTTPException) as error:
                if delay == 15 or isinstance(error, HTTPError) and error.code in {403, 404, 429}:
                    raise
    if wav.stat().st_size != row["alp_wav_bytes"] or digest(wav, "md5") != row["alp_wav_md5"]:
        raise ValueError(f"Unexpected local WAV bytes for {row['id']}")
    proof = inspect_pcm(wav, None)
    proof.update(audio=wav.relative_to(root).as_posix(), wav_sha256=digest(wav))
    receipt = root / "receipts" / f"{row['id']}.json"
    atomic_write(receipt, json.dumps(proof).encode())
    return proof


def priority(plan, root):
    by_species = defaultdict(list)
    for row in plan:
        if not (row["duplicate_class"] or (root / "receipts" / f"{row['id']}.json").exists()):
            by_species[row["species"]].append(row)
    queues = [deque(sorted(rows, key=lambda row: row["alp_wav_bytes"]))
              for _, rows in sorted(by_species.items())]
    while any(queues):
        for queue in queues:
            if queue:
                yield queue.popleft()


def representation(root, directory, identifier, audio_key):
    receipt = root / directory / f"{identifier}.json"
    if not receipt.is_file():
        return None
    result = json.loads(receipt.read_text(encoding="utf-8"))
    return result if (root / result[audio_key]).is_file() else None


def write_inventory(plan, root, corpus):
    seen_pcm = {r["pcm_sha256"]: r["parent"] or r["id"]
                for r in csv_rows(corpus / "catalogo-generale.csv")
                if r["pcm_sha256"] and r["source"] != "jeantet"}
    new_pcm = set()
    rows = []
    for row in sorted(plan, key=lambda item: int(item["id"][2:])):
        identifier = row["id"]
        data = {k: v for k, v in row.items() if k != "raven_table"}
        wav = representation(root, "receipts", identifier, "audio")
        native = representation(root, "receipts-native", identifier, "native_audio")
        geometry = ("pcm_sha256", "duration_s", "sample_rate", "frames", "channels")
        if wav:
            data.update({f"wav_{key}": wav[key] for key in (*geometry, "audio")})
            data.update(wav_sha256=wav["wav_sha256"], wav_bytes=row["alp_wav_bytes"])
        if native:
            data.update(native)
        if native or wav:
            if native:
                data.update({key: native[f"native_{key}"] for key in (*geometry, "audio", "sha256", "bytes")})
                data["primary_representation"] = "author_native"
            else:
                data.update({key: wav[key] for key in (*geometry, "audio")})
                data.update(primary_representation="esp_original_rate_wav",
                            sha256=wav["wav_sha256"], bytes=row["alp_wav_bytes"])
            other = seen_pcm.setdefault(data["pcm_sha256"], identifier)
            if other != identifier:
                data["linked_original_id"] = other
                data["duplicate_class"] = "identical_pcm"
            else:
                new_pcm.add(data["pcm_sha256"])
            for event in data["annotations"]:
                wav_bound = wav["duration_s"] + 1 / wav["sample_rate"] if wav else None
                native_bound = native["native_duration_s"] + 1 / native["native_sample_rate"] if native else None
                event["within_wav_media"] = event["offset_s"] <= wav_bound if wav else None
                event["within_native_media"] = event["offset_s"] <= native_bound if native else None
                event["within_media"] = event["within_native_media" if native else "within_wav_media"]
            data["status"] = "materialized"
        elif row["duplicate_class"]:
            data["status"] = "original_link"
        else:
            data["status"] = "audio_pending"
        rows.append(data)

    summary = dict(source_url=SOURCE, alp_loader=ALP, indexed_ids=len(rows),
                   official_svl_rows=sum(len(r["annotations"]) for r in rows),
                   raven_matched_rows=sum(a["raven_verified"] for r in rows for a in r["annotations"]),
                   materialized_files=sum(r["status"] == "materialized" for r in rows),
                   materialized_wav=sum(bool(r.get("wav_audio")) for r in rows),
                   materialized_native=sum(bool(r.get("native_audio")) for r in rows),
                   materialized_dual=sum(bool(r.get("wav_audio") and r.get("native_audio")) for r in rows),
                   materialized_unique_pcm=len({r["pcm_sha256"] for r in rows if r["status"] == "materialized"}),
                   materialized_new_unique_pcm=len(new_pcm),
                   historical_or_current_links=sum(r["status"] == "original_link" for r in rows),
                   available_species=sorted({r["species"] for r in rows if r["status"] == "materialized"}),
                   candidate_species=len({r["species"] for r in rows}),
                   confirmed_phone_ids=sum(r["phone_confirmed"] for r in rows),
                   materialized_annotations=sum(a["within_media"] for r in rows if r["status"] == "materialized"
                                                for a in r["annotations"]),
                   materialized_intervals=sum(a["within_media"] and a["positive_duration"]
                                              and not a["single_sample_mark"]
                                              for r in rows if r["status"] == "materialized"
                                              for a in r["annotations"]),
                   out_of_bounds_annotations=sum(not a["within_media"] for r in rows if r["status"] == "materialized"
                                                 for a in r["annotations"]),
                   time_reference="Author Sonic Visualiser frames, focal species only",
                   status_counts=dict(Counter(r["status"] for r in rows)))
    raw = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode()
    compressed = gzip.compress(raw, mtime=0)
    summary["manifest_sha256"] = hashlib.sha256(compressed).hexdigest()
    for folder in (root, HERE):
        atomic_write(folder / "corpus10k_jeantet.jsonl.gz", compressed)
        atomic_write(folder / "corpus10k_jeantet_summary.json",
                     (json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode())
    print(json.dumps(summary, ensure_ascii=False), flush=True)


def main():
    default_work = Path(os.environ["TEMP"]) / "faunavia-corpus10k/temporal"
    default_corpus = Path(os.environ["LOCALAPPDATA"]) / "Faunavia/datasets/uccelli-10k"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["collect", "inventory"])
    parser.add_argument("--work", type=Path, help="Override the local source cache")
    parser.add_argument("--corpus", type=Path, default=default_corpus)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-files", type=int)
    args = parser.parse_args()
    if args.workers < 1 or (args.max_files is not None and args.max_files < 0):
        parser.error("--workers must be positive and --max-files nonnegative")
    root = args.corpus / "ambientali/jeantet"
    for kind in ("audio", "receipts", "raven", "fonti"):
        (root / kind).mkdir(exist_ok=True, parents=True)
    source_files = (*CHECKSUMS, *SOURCE_CATALOGUES)
    durable = root / "fonti"
    work = args.work
    if work is None:
        work = durable if all((durable / member).is_file() for member in source_files) else default_work
    plan = prepare(work, args.corpus)
    if args.command == "collect":
        from shutil import copyfile

        for asset in source_files:
            original, retained = work / asset, durable / asset
            if original.resolve() != retained.resolve() and not retained.exists():
                copyfile(original, retained)
        for row in plan:
            atomic_write(root / "raven" / f"{row['id']}.txt", row["raven_table"].encode())
        pending = list(priority(plan, root))
        if args.max_files is not None:
            pending = pending[:args.max_files]
        # A row is published only after the WAV, PCM and archive checks pass.
        def acquire(row):
            try:
                ensure_wav(row, root)
                print(json.dumps({"id": row["id"], "status": "verified"}), flush=True)
            except (OSError, ValueError, RuntimeError) as error:
                print(json.dumps({"id": row["id"], "error": str(error)}), flush=True)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(acquire, pending))
    write_inventory(plan, root, args.corpus)


if __name__ == "__main__":
    main()
