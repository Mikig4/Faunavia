"""Acquire documented phone noise diagnostics with no independent Aves absence labels."""

import argparse
import csv
import hashlib
import io
import json
import re
import struct
import zipfile
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import time
from urllib.error import HTTPError
from urllib.parse import urlencode

from head2_noise import audio_identity, write_json
from head_warblr import digest, fetch
from onset_noise import HERE, WORK


JSPAW = "https://github.com/takamichi-lab/j-spaw/blob/main/README_en.md"
JSPAW_LABELS = "https://raw.githubusercontent.com/takamichi-lab/j-spaw/main/eval-package/metadata_LA.txt"
JSPAW_MIRROR = "SpeechAntiSpoofingBenchmarks/J-SPAW_LA"
JSPAW_REV = "7547ff11de2013a7ad05dd4075d446ae801802c4"
JSPAW_ROWS = "https://datasets-server.huggingface.co/rows?"
JSPAW_ENV = {"E1": "indoor quiet with prompted speech", "E2": "indoor air conditioning with prompted speech",
             "E3": "indoor music playback with prompted speech"}
TAU_RECORD = "https://zenodo.org/records/3819968"
TAU_API = "https://zenodo.org/api/records/3819968/files"
TAU_NAME = "TAU-urban-acoustic-scenes-2020-mobile-development"
TAU_META_MD5 = "6eae9db553ce48e4ea246e34e50a3cf5"
TAU_DOC_MD5 = "175f40dc3fec144347abad4d2962b7ae"
TAU_DEVICE = {"b": "Samsung Galaxy S7", "c": "Apple iPhone SE"}
TAU_SCENE = {"street_traffic", "street_pedestrian", "shopping_mall", "bus", "metro", "tram"}


def store(work, collection, identifier, data, **metadata):
    audio = Path(collection) / f"{identifier}.wav"
    path = work / "noise-context" / audio
    path.parent.mkdir(parents=True, exist_ok=True)
    duration, pcm_hash = audio_identity(data)
    if not duration:
        raise ValueError(f"Empty WAV for {identifier}")
    if not path.is_file() or path.read_bytes() != data:
        staging = path.with_suffix(".wav.partial")
        staging.write_bytes(data)
        staging.replace(path)
    return dict(id=identifier, audio=audio.as_posix(), end_s=duration, sha256=digest(data),
                pcm_sha256=pcm_hash, aves_truth="unknown", **metadata)


def jspaw_page(offset, length, **query):
    url = JSPAW_ROWS + urlencode(dict(dataset=JSPAW_MIRROR, config="default", split="test",
                                     offset=offset, length=length, **query))
    return json.loads(fetch(url))["rows"]


def select_jspaw():
    labels = fetch(JSPAW_LABELS)
    upstream = {fields[1]: fields for fields in map(str.split, labels.decode().splitlines()) if fields}

    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = list(pool.map(lambda offset: jspaw_page(offset, 100), range(0, 2397, 100)))
    by_id = {}
    for item in (item for chunk in pages for item in chunk):
        row = item["row"]
        if row["label"] != 0:
            continue
        details = json.loads(row["notes"])
        identifier = details["utterance_id"]
        environment = details["record_env"]
        if environment not in JSPAW_ENV or details["mic"] != "M2":
            continue
        source = upstream[identifier]
        media = row["audio"][0]["src"]
        if not (source[0] == details["speaker_id"] and source[3] == environment and source[5] == "bonafide"
                and f"/--/{JSPAW_REV}/--/" in media and row["path"] == f"ASV/{identifier}.wav"):
            raise ValueError(f"Mirror metadata do not match primary J-SpAW labels: {identifier}")
        by_id[identifier] = (media, details, item["row_idx"])
    source_order = sorted(by_id, key=lambda identifier: digest(f"onset-phone-context/{identifier}".encode()))
    chosen = []
    for environment in JSPAW_ENV:
        speakers = set()
        for identifier in source_order:
            media, row, offset = by_id[identifier]
            speaker = row["speaker_id"]
            if row["record_env"] == environment and speaker not in speakers:
                speakers.add(speaker)
                chosen.append((identifier, media, row, offset))
                if len(speakers) == 16:
                    break
        if len(speakers) != 16:
            raise ValueError(f"Missing J-SpAW phone recordings for {environment}")
    return chosen, digest(labels)


def prepare_jspaw(work):
    selected, labels_hash = select_jspaw()

    def download(item):
        identifier, media, details, offset = item
        environment = details["record_env"]
        path = work / "noise-context" / "jspaw" / f"{identifier}.wav"
        if path.is_file():
            data = path.read_bytes()
        else:
            try:
                data = fetch(media)
            except HTTPError as error:
                if error.code != 403:
                    raise
                row = jspaw_page(offset, 1, fresh=int(time()))[0]["row"]
                current = row["audio"][0]["src"]
                if row["path"] != f"ASV/{identifier}.wav" or f"/--/{JSPAW_REV}/--/" not in current:
                    raise ValueError(f"Mirror revision changed while refreshing URL for {identifier}") from error
                data = fetch(current)
        return store(work, "jspaw", identifier, data, group=details["speaker_id"],
                     device="Apple iPhone 8", classification="controlled indoor speech protocol",
                     source_label=environment, source_sound=JSPAW_ENV[environment])

    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(download, selected))
    return dict(source=JSPAW, labels=JSPAW_LABELS, labels_sha256=labels_hash,
                paper="https://doi.org/10.21437/Interspeech.2025-352", source_year=2025,
                source_license="Non-commercial use only", attribution="Shiota, Horie, Kanno and Takamichi",
                source_audio=f"https://huggingface.co/datasets/{JSPAW_MIRROR}/tree/{JSPAW_REV}",
                sample="16 distinct speakers per E1, E2 and E3, one genuine iPhone recording per speaker per condition",
                recordings=rows)


def prepare_tau(work):
    from head2_fields import RemoteArchive

    license_path, license_hash = tau_license(work)
    meta = fetch(f"{TAU_API}/{TAU_NAME}.meta.zip/content")
    if hashlib.md5(meta).hexdigest() != TAU_META_MD5:
        raise ValueError("Unexpected TAU metadata archive")
    with zipfile.ZipFile(io.BytesIO(meta)) as archive:
        labels = list(csv.DictReader(io.TextIOWrapper(archive.open(f"{TAU_NAME}/meta.csv")), delimiter="\t"))
    contents = json.loads(fetch(TAU_API))["entries"]
    archives = {entry["key"]: entry for entry in contents if re.search(r"\.audio\.\d+\.zip$", entry["key"])}
    if len(archives) != 16:
        raise ValueError("Unexpected TAU audio inventory")

    def archive_for(key):
        url = f"{TAU_API}/{key}/content?faunavia=onset-noise-context"
        return zipfile.ZipFile(RemoteArchive(url, archives[key]["size"]))

    def members(key):
        with archive_for(key) as archive:
            return {item.filename.removeprefix(f"{TAU_NAME}/"): (key, item) for item in archive.infolist()
                    if item.filename.endswith(("-b.wav", "-c.wav"))}

    with ThreadPoolExecutor(max_workers=4) as pool:
        index = {name: location for block in pool.map(members, sorted(archives)) for name, location in block.items()}
    labels.sort(key=lambda row: digest(f"onset-phone-context/{row['filename']}".encode()))
    selected = []
    groups = set()
    counts = Counter()
    for row in labels:
        scene, code, group = (row[k] for k in ("scene_label", "source_label", "identifier"))
        if (scene in TAU_SCENE and code in TAU_DEVICE and counts[scene, code] < 3
                and group not in groups and row["filename"] in index):
            selected.append(row)
            counts[scene, code] += 1
            groups.add(group)
    if len(counts) != 12 or set(counts.values()) != {3}:
        raise ValueError("Missing one or more TAU source/device strata")

    def download(row):
        key, item = index[row["filename"]]
        identifier = Path(item.filename).stem
        path = work / "noise-context" / "tau-mobile" / f"{identifier}.wav"
        data = path.read_bytes() if path.is_file() else b""
        if len(data) != item.file_size or zlib.crc32(data) != item.CRC:
            try:
                # Fetch the complete selected member in one request. The public file URL
                # provides a fallback when a distinct interval on the API returns 5xx.
                url = f"{TAU_API}/{key}/content?offset={item.header_offset}"
                remote = RemoteArchive(url, archives[key]["size"])
                remote.prefetch(item.header_offset, item.header_offset + item.compress_size + 4096)
                raw = remote.buffer
                if raw[:4] != b"PK\x03\x04":
                    raise ValueError(f"Invalid local ZIP header for {identifier}")
                name_size, extra_size = struct.unpack_from("<HH", raw, 26)
                start = 30 + name_size + extra_size
                payload = raw[start:start + item.compress_size]
                if item.compress_type == zipfile.ZIP_DEFLATED:
                    data = zlib.decompress(payload, -15)
                elif item.compress_type == zipfile.ZIP_STORED:
                    data = payload
                else:
                    raise ValueError(f"Unsupported ZIP compression for {identifier}")
            except (OSError, ValueError, zlib.error):
                url = f"{TAU_RECORD}/files/{key}?download=1&offset={item.header_offset}"
                try:
                    with zipfile.ZipFile(RemoteArchive(url, archives[key]["size"])) as archive:
                        data = archive.read(item)
                except (OSError, ValueError) as error:
                    return dict(id=identifier, error=f"cannot retrieve WAV: {type(error).__name__}")
        if len(data) != item.file_size or zlib.crc32(data) != item.CRC:
            raise ValueError(f"TAU ZIP CRC mismatch for {identifier}")
        return store(work, "tau-mobile", identifier, data, group=row["identifier"],
                     device=TAU_DEVICE[row["source_label"]], classification="urban scene only",
                     source_label=row["scene_label"], source_sound=None, archive_member=item.filename,
                     source_archive=f"{TAU_API}/{key}/content", source_archive_md5=archives[key]["checksum"])

    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(download, selected))
    failures = [row for row in rows if "error" in row]
    rows = [row for row in rows if "error" not in row]
    if not rows:
        raise ValueError("No TAU sample WAVs could be retrieved")
    return dict(source=TAU_RECORD, labels=f"{TAU_API}/{TAU_NAME}.meta.zip/content", labels_sha256=digest(meta),
                source_year=2020, source_license="TAU use-and-copy terms for experimental non-commercial use",
                license_archive=f"{TAU_API}/{TAU_NAME}.doc.zip/content", license_path=license_path,
                license_sha256=license_hash,
                attribution="Toni Heittola, Annamaria Mesaros, and Tuomas Virtanen; Audio Research Group at Tampere University of Technology",
                sample="3 distinct source location IDs per published scene and real phone model, selected by hash",
                recordings=rows, missing_downloads=failures)


def tau_license(work, docs=None):
    docs = docs if docs is not None else fetch(f"{TAU_API}/{TAU_NAME}.doc.zip/content")
    if hashlib.md5(docs).hexdigest() != TAU_DOC_MD5:
        raise ValueError("Unexpected TAU documentation archive")
    with zipfile.ZipFile(io.BytesIO(docs)) as archive:
        text = archive.read(f"{TAU_NAME}/LICENSE")
    relative = Path("tau-mobile") / "LICENSE"
    path = work / "noise-context" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text)
    return relative.as_posix(), digest(text)


def score_context(work, models):
    import numpy as np
    from scipy.special import expit

    from head_features import INPUTS, WINDOW_SECONDS, BirdnetFeatures, wav_windows
    from head_train import OPERATING_LOGIT, THRESHOLD

    extractor = BirdnetFeatures(models)
    columns = np.flatnonzero(extractor.taxonomy == "Aves")
    catalogues = {}
    for collection in ("jspaw", "tau"):
        path = HERE / f"onset_noise_context_{collection}.json"
        manifest = json.loads(path.read_text(encoding="utf8"))
        records = []
        scenes = {}
        for item in manifest["recordings"]:
            if item["aves_truth"] != "unknown" or not item["audio"].startswith(("jspaw/", "tau-mobile/")):
                raise ValueError(f"Invalid contextual audio: {item['id']}")
            root = (work / "noise-context").resolve()
            path = (root / item["audio"]).resolve()
            if not path.is_relative_to(root):
                raise ValueError(f"Audio outside contextual diagnostic panel: {item['id']}")
            starts = [start for start in range(0, int(item["end_s"]) + 1, WINDOW_SECONDS)
                      if start == 0 or item["end_s"] - start >= 0.25]
            windows = list(wav_windows(path, sha256=item["sha256"], clip_id=item["id"],
                                       group_id=item["group"], split="diagnostic", domain=collection,
                                       starts=starts))
            logits = extractor.infer(windows)["logits"]
            spans = {}
            for window, scores in zip(windows, logits, strict=True):
                active = {}
                for column in columns[scores[columns] >= np.float32(OPERATING_LOGIT)]:
                    species = str(extractor.labels[column])
                    score = float(expit(scores[column]))
                    active[species] = max(score, active.get(species, 0.0))
                for name, score in active.items():
                    previous = spans.setdefault(name, [])
                    if previous and window.start_sec <= previous[-1]["end_s"] + 1e-4:
                        previous[-1]["end_s"] = window.end_sec
                        previous[-1]["native_probability"] = max(score, previous[-1]["native_probability"])
                    else:
                        previous.append(dict(species=name, start_s=window.start_sec, end_s=window.end_sec,
                                             native_probability=score))
            proposals = [p for name in sorted(spans) for p in spans[name]]
            records.append(dict(id=item["id"], device=item["device"], source_label=item["source_label"],
                                sha256=item["sha256"], aves_truth="unknown", proposals=proposals))
            scene = scenes.setdefault(item["source_label"], dict(files=0, seconds=0.0, files_with_proposal=0,
                                                               proposed_species_events=Counter()))
            scene["files"] += 1
            scene["seconds"] += item["end_s"]
            scene["files_with_proposal"] += bool(proposals)
            scene["proposed_species_events"].update(p["species"] for p in proposals)
        for scene in scenes.values():
            scene["proposal_events"] = sum(scene["proposed_species_events"].values())
        catalogues[collection] = dict(scenes=scenes, recordings=records)
        print(collection, json.dumps(scenes, ensure_ascii=False), flush=True)
    write_json(HERE / "onset_noise_context_scores.json",
               dict(model="BirdNET+ 3.0", model_sha256=INPUTS["bn3.onnx"]["sha256"], threshold=THRESHOLD,
                    measure="Species proposals; adjacent threshold crossings of the same species merge per file",
                    aves_truth="unknown", corpora=catalogues))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("jspaw", "tau", "score"))
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--models", type=Path, default=WORK.parent / "faunavia-bird-eval")
    args = parser.parse_args()
    if args.source == "score":
        score_context(args.work, args.models)
        return
    manifest = {"jspaw": prepare_jspaw, "tau": prepare_tau}[args.source](args.work)
    write_json(HERE / f"onset_noise_context_{args.source}.json", manifest)
    print(f"Verified {len(manifest['recordings'])} {args.source} contextual WAVs", flush=True)


if __name__ == "__main__":
    main()
