"""Rebuild BIRDeep original audio from its pinned publisher catalogue."""

import argparse
import concurrent.futures
import csv
import hashlib
import io
import json
import re
import urllib.parse
import wave
from collections import defaultdict
from pathlib import Path, PurePosixPath

from corpus10k_temporal_ena import (
    catalogue_file,
    download_range,
    longest_overlap,
    replace_bytes,
    request,
)


REVISION = "4168dcc5e6c3ac421c24dc83cf72191e8d26f935"
SLUG = "GrunCrow/BIRDeep_AudioAnnotations"
SOURCE = f"https://huggingface.co/datasets/{SLUG}/tree/{REVISION}"
PUBLISHER = f"https://huggingface.co/datasets/{SLUG}/resolve/{REVISION}/"
TREE_URL = f"https://huggingface.co/api/datasets/{SLUG}/tree/{REVISION}/Audios?recursive=true&expand=false&limit=1000"
GCS = "https://storage.googleapis.com/esp-data-274503/birdeep/"
ANNOTATION_BLOB = "83bfc87fbcf9e3161f76774456b676e97f8fe6e2"
AUDIO_PIN_DIGEST = "46ad63b466a2a60248c9e0ce94c66abdc6f9c34edb926fb4285bae99c61fdb39"
RELATIVE_WAV = re.compile(r"AM[0-9]+/[0-9]{4}_[0-9]{2}_[0-9]{2}/AM[0-9]+_[0-9]{8}_[0-9]{6} ?[.]WAV", re.I)
POSITIVE_PARENT_COUNT = 242
# Species in the pinned BIRDeep labels that match the Aves group of BirdNET+ 3.0.
AVIAN_SPECIES = frozenset(
    (
        "Anthus pratensis",
        "Calandrella brachydactyla",
        "Carduelis carduelis",
        "Cettia cetti",
        "Chloris chloris",
        "Ciconia ciconia",
        "Cisticola juncidis",
        "Cyanopica cooki",
        "Emberiza calandra",
        "Falco tinnunculus",
        "Galerida cristata",
        "Galerida theklae",
        "Hippolais polyglotta",
        "Linaria cannabina",
        "Luscinia megarhynchos",
        "Melanocorypha calandra",
        "Merops apiaster",
        "Milvus migrans",
        "Motacilla flava",
        "Parus major",
        "Pica pica",
        "Saxicola rubicola",
        "Serinus serinus",
        "Streptopelia decaocto",
        "Turdus merula",
        "Upupa epops",
    )
)


def publisher_annotations(catalogue):
    def git_id(data):
        return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()

    path = catalogue / "dataset.csv"
    if path.is_file():
        data = path.read_bytes()
        if git_id(data) == ANNOTATION_BLOB:
            return data
    with request(PUBLISHER + "dataset.csv") as response:
        data = response.read(827649)
    if git_id(data) != ANNOTATION_BLOB:
        raise ValueError("The annotation table differs from the pinned publisher Git blob")
    replace_bytes(path, data)
    return data


def media_pins(catalogue):
    path = catalogue / "birdeep-audio-tree.json"
    entries = json.loads(catalogue_file(path, TREE_URL))
    pins = {
        row["path"]: (row["size"], row["lfs"]["oid"])
        for row in entries
        if row["type"] == "file" and row["path"].lower().endswith(".wav")
    }
    canonical = json.dumps(pins, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(canonical).hexdigest() != AUDIO_PIN_DIGEST:
        raise ValueError("Publisher media pins do not match the pinned revision")
    return pins


def build_plan(root):
    catalogue = root / "catalogue"
    catalogue.mkdir(parents=True, exist_ok=True)
    data = publisher_annotations(catalogue)
    annotation_sha = hashlib.sha256(data).hexdigest()
    pins = media_pins(catalogue)
    observations = defaultdict(list)
    for ordinal, row in enumerate(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))), 2):
        path = row["path"]
        if not RELATIVE_WAV.fullmatch(path):
            raise ValueError(f"Invalid publisher WAV path: {path}")
        observations[path].append((ordinal, row))
    plan = []
    uncertain = []
    for path, observations_for_file in observations.items():
        first = observations_for_file[0][1]
        annotations = []
        for ordinal, row in observations_for_file:
            if (row["recorder"], row["date"], row["time"]) != (first["recorder"], first["date"], first["time"]):
                raise ValueError(f"Conflicting recording identity for {path}")
            start, end = float(row["start_time"]), float(row["end_time"])
            if not 0 <= start < end <= 60.1:
                continue
            label = row["specie"].strip()
            annotations.append(
                {
                    "species": label if label in AVIAN_SPECIES else None,
                    "original_label": label,
                    "start_s": start,
                    "end_s": end,
                    "low_hz": float(row["low_frequency"]),
                    "high_hz": float(row["high_frequency"]),
                    "source_row": ordinal,
                    "source_annotator": row["annotator"],
                }
            )
        audio = PurePosixPath(path)
        source_path = "Audios/" + path
        size, digest = pins[source_path]
        identifier = "birdeep:" + audio.stem.rstrip()
        named = [row for row in annotations if row["species"]]
        unresolved = [row for row in annotations if not row["species"]]
        source = {
            "id": identifier,
            "parent_id": identifier,
            "source": "birdeep",
            "source_url": SOURCE,
            "group": f"birdeep/{first['recorder']}",
            "parent_audio_available": True,
            "audio": f"audio/birdeep/{audio.name}",
            "bytes": size,
            "sha256": digest,
            "source_path": source_path,
            "publisher_url": PUBLISHER + urllib.parse.quote(source_path),
            "recording_date": first["date"].replace("/", "-"),
            "recording_time_utc": first["time"],
            "country": "Spain",
            "recorder": f"AudioMoth {first['recorder']}",
            "device_class": "passive_recorder",
            "phone_verified": False,
            "license": "MIT",
            "attribution": "Alba Márquez-Rodríguez and BIRDeep Project (EBD-CSIC, Universidad de Córdoba)",
            "annotation_source": PUBLISHER + "dataset.csv",
            "annotation_sha256": annotation_sha,
            "annotation_method": "expert_time_frequency_boxes",
            "annotation_timebase": "parent_audio",
        }
        if named:
            overlap = longest_overlap(named)
            plan.append(
                {
                    **source,
                    "species": sorted({row["species"] for row in named}),
                    "annotations": named,
                    "annotation_scope": "species_intervals_only",
                    "natural_overlap": overlap >= 0.1 - 1e-8,
                    "max_natural_overlap_s": round(overlap, 6),
                }
            )
        if unresolved:
            uncertain.append(
                {
                    **source,
                    "species": [],
                    "positive_parent": bool(named),
                    "annotation_scope": "published_labelled_intervals_only",
                    "whole_recording_bird_absence_confirmed": False,
                    "annotations": [
                        {
                            **row,
                            "source_label_type": (
                                "labelled_no_bird_interval" if row["original_label"] == "No bird" else "taxon_or_sound_unresolved"
                            ),
                        }
                        for row in unresolved
                    ],
                }
            )
    if len(plan) != POSITIVE_PARENT_COUNT or len({row["id"] for row in plan}) != POSITIVE_PARENT_COUNT:
        raise ValueError("Unexpected count or duplicate parents in BIRDeep publisher table")
    plan.sort(key=lambda row: (-row["max_natural_overlap_s"], -len(row["species"]), row["id"]))
    replace_bytes(root / "plan.jsonl", "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in plan).encode("utf-8"))
    replace_bytes(root / "uncertain-plan.jsonl", "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in uncertain).encode("utf-8"))
    return plan


def native_wav(target, row, span):
    mirror = GCS + urllib.parse.quote(row["source_path"])
    publisher = row["publisher_url"]
    if target.is_file():
        raw = target.read_bytes()
        if len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"]:
            return raw, publisher

    error = None
    for url in (mirror, publisher):
        partial = target.with_suffix(".gcs.part" if url == mirror else ".hf.part")
        spec = {
            "archive_url": url,
            "archive_offset": 0,
            "archive_member_compressed_bytes": row["bytes"],
            "archive_bytes": row["bytes"],
            "archive_member": row["source_path"],
        }
        try:
            raw = download_range(spec, partial, span=span)
        except RuntimeError as err:
            error = err
            continue
        if len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"]:
            replace_bytes(target, raw)
            partial.unlink(missing_ok=True)
            return raw, url
        error = ValueError(f"WAV differs from the publisher SHA-256: {row['source_path']}")
        partial.unlink(missing_ok=True)
    raise RuntimeError(f"Could not acquire {row['source_path']}: {error}") from error


def native_pcm(raw, source_path):
    with wave.open(io.BytesIO(raw)) as media:
        channels, rate, width, frames = media.getnchannels(), media.getframerate(), media.getsampwidth(), media.getnframes()
        duration = frames / rate
        if rate != 32000 or not 59 <= duration <= 61 or len(media.readframes(frames)) != frames * channels * width:
            raise ValueError(f"Invalid native PCM in {source_path}")
    return {"duration_s": duration, "channels": channels, "sample_rate_hz": rate}


def materialize(output, row, span):
    target = output / row["audio"]
    target.parent.mkdir(parents=True, exist_ok=True)
    raw, url = native_wav(target, row, span)
    format_info = native_pcm(raw, row["source_path"])
    duration, rate = format_info["duration_s"], format_info["sample_rate_hz"]

    annotations = [event for event in row["annotations"] if event["end_s"] <= duration + 1 / rate]
    species = sorted({event["species"] for event in annotations if event["species"]})
    if not species:
        raise ValueError(f"All species labels fall outside the WAV in {row['source_path']}")
    overlap = longest_overlap(annotations)
    return {
        **row,
        "url": url,
        **format_info,
        "annotations": annotations,
        "excluded_out_of_bounds_annotations": [event for event in row["annotations"] if event["end_s"] > duration + 1 / rate],
        "species": species,
        "natural_overlap": overlap >= 0.1 - 1e-8,
        "max_natural_overlap_s": round(overlap, 6),
    }


def unresolved_for_media(row, media):
    fields = {name: media[name] for name in ("duration_s", "channels", "sample_rate_hz", "url")}
    annotations = [event for event in row["annotations"] if event["end_s"] <= fields["duration_s"] + 1 / fields["sample_rate_hz"]]
    return {**row, **fields, "annotations": annotations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--range-mib", type=int, default=2)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    if args.workers < 1 or args.range_mib < 1:
        parser.error("--workers and --range-mib must be positive")
    plan = build_plan(args.output)
    print(f"Catalogue {len(plan)} parents with pinned original WAV hashes", flush=True)
    if args.plan_only:
        return 0
    span = args.range_mib * 1024 * 1024
    journal = args.output / "verified.jsonl"
    verified = [materialize(args.output, row, span) for row in plan if (args.output / row["audio"]).is_file()]
    known = {row["id"] for row in verified}
    replace_bytes(journal, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in verified).encode("utf-8"))
    with (args.output / "uncertain-plan.jsonl").open(encoding="utf-8") as source:
        uncertain = {row["id"]: row for row in (json.loads(line) for line in source)}
    media_by_id = {row["id"]: row for row in verified}
    uncertain_media = []
    for identifier, row in uncertain.items():
        path = args.output / row["audio"]
        if not path.is_file():
            continue
        media = media_by_id.get(identifier)
        if media is None:
            raw = path.read_bytes()
            if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(f"Uncertain-interval WAV fails its original publisher pin: {path}")
            media = {**native_pcm(raw, row["source_path"]), "url": row["publisher_url"]}
        uncertain_media.append(unresolved_for_media(row, media))
    uncertain_journal = args.output / "uncertain_intervals.jsonl"
    replace_bytes(uncertain_journal, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in uncertain_media).encode("utf-8"))
    pending = [row for row in plan if row["id"] not in known]
    print(f"Reused {len(verified)} pinned originals; {len(pending)} remain", flush=True)
    failures = 0
    with (
        concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor,
        journal.open("a", encoding="utf-8", newline="\n") as output,
        uncertain_journal.open("a", encoding="utf-8", newline="\n") as unresolved_output,
    ):
        futures = {executor.submit(materialize, args.output, row, span): row["id"] for row in pending}
        for future in concurrent.futures.as_completed(futures):
            try:
                row = future.result()
            except (OSError, ValueError, RuntimeError) as error:
                failures += 1
                print(f"FAILED {futures[future]}: {error}", flush=True)
                continue
            known.add(row["id"])
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
            output.flush()
            if row["id"] in uncertain:
                unresolved_output.write(json.dumps(unresolved_for_media(uncertain[row["id"]], row), ensure_ascii=False) + "\n")
                unresolved_output.flush()
            print(f"Verified {len(known)} {row['id']}", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
