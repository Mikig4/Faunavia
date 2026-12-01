"""Copy reviewed iNaturalist bird sounds byte-for-byte from their public source."""

import argparse
import concurrent.futures
import csv
import hashlib
import html
import http.client
import io
import itertools
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path, PurePosixPath

from corpus10k_inat_search import LICENSES, USER_AGENT


CDN_HOSTS = {"static.inaturalist.org", "inaturalist-open-data.s3.amazonaws.com"}
FORMATS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus", ".aif", ".aiff", ".wma", ".mp4"}
ATTACHMENT_COUNTS = Path(__file__).with_name("corpus10k_inat_observation_media.csv")


def json_lines(path):
    if path.exists():
        with path.open(encoding="utf-8") as source:
            return [json.loads(line) for line in source if line.strip()]
    return []


def normalize(text):
    return " ".join(html.unescape(text or "").split())


def load_evidence(path):
    observations = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (int(row.pop("observation_id")), int(row.pop("sound_id")))
            observations[key].append(row)
    return observations


def plan_time_marks(evidence, description, scientific_name, source_url):
    marks = []
    for row in evidence:
        kind = row["kind"]
        start = float(row["start_s"])
        bound = row["end_s"]
        end = bound if bound == "end" else (float(bound) if bound else None)
        status = row["taxon_status"]
        subject = row["scientific_name"] or None
        phrase = normalize(row["source_phrase"])
        if (
            kind not in {"onset", "presence_at", "interval"}
            or not math.isfinite(start) or start < 0
            or (kind == "interval") != (end is not None)
            or end not in (None, "end") and (not math.isfinite(end) or end <= start)
            or status not in {"focal_research_grade_taxon", "recordist_named_species", "unresolved"}
            or (status == "unresolved") != (subject is None)
            or status == "focal_research_grade_taxon" and subject != scientific_name
            or row["source_confidence"] not in {"recordist_reported", "tentative"}
            or not phrase or phrase not in description
        ):
            raise ValueError(f"Invalid observer timing evidence in {source_url}: {row}")
        marks.append({
            **row, "start_s": start, "end_s": end, "scientific_name": subject, "source_phrase": phrase,
            "source_url": source_url, "timebase": "published_audio", "annotation_method": "recordist_description",
        })
    return marks


def materialized_row(row, media):
    bounds = media["duration_s"]
    accepted = []
    outside = []
    for mark in row["time_marks"]:
        end = bounds if mark["end_s"] == "end" else mark["end_s"]
        rendered = {**mark, "end_s": end}
        if mark["start_s"] > bounds or end is not None and not mark["start_s"] < end <= bounds:
            outside.append({**rendered, "reason": "outside_published_audio_duration"})
        else:
            accepted.append(rendered)
    return {**row, **media, "time_marks": accepted, "unvalidated_time_marks": outside}


def identification_evidence(evidence, description, source_url):
    reports = []
    for row in evidence:
        phrase = normalize(row["source_phrase"])
        if (
            row["application"] not in {"Merlin", "BirdNET"}
            or row["method"] not in {"automated_suggestion", "reference_audio_comparison"}
            or row["reported_outcome"] not in {"reported_match", "reported_disagreement_or_alternative", "no_suggestion", "result_not_reported"}
            or row["evidence_scope"] not in {"observation", "related_edited_version"}
            or not phrase or phrase not in description
        ):
            raise ValueError(f"Invalid observer identification evidence in {source_url}: {row}")
        reports.append({**row, "source_phrase": phrase, "source_url": source_url})
    return reports


def automated_identification_assisted(reports):
    automated = [row for row in reports if row["method"] == "automated_suggestion"]
    if not automated:
        return None
    return any(row["reported_outcome"] != "no_suggestion" for row in automated)


def load_attachment_counts(path):
    counts = {}
    if path.is_file():
        for key, rows in load_evidence(path).items():
            if len(rows) != 1:
                raise ValueError(f"Multiple attachment counts for observation and sound {key}")
            row = rows[0]
            if not row["observation_sound_count"]:
                continue
            photos = int(row["observation_photo_count"])
            sounds = int(row["observation_sound_count"])
            counts[key] = {
                "has_photos": photos > 0,
                "observation_photo_count": photos,
                "observation_sound_count": sounds,
                "selected_sound_still_listed": row["selected_sound_still_listed"] == "true",
                "observation_media_checked_on": row["checked_on"],
            }
    return counts


def plan(cache, selection, time_evidence, identification_path, attachment_path=ATTACHMENT_COUNTS):
    observations = {item["id"]: item for item in json.loads(cache.read_bytes())}
    timing = load_evidence(time_evidence)
    identifications = load_evidence(identification_path)
    attachment_counts = load_attachment_counts(attachment_path)
    with selection.open(encoding="utf-8-sig", newline="") as stream:
        reviewed = list(csv.DictReader(stream))
    for row in reviewed:
        observation_id, sound_id = int(row["observation_id"]), int(row["sound_id"])
        observation = observations[observation_id]
        sound = next(item for item in observation["sounds"] if item["id"] == sound_id)
        taxon = observation["taxon"]
        if (
            observation["quality_grade"] != "research"
            or taxon["iconic_taxon_name"] != "Aves"
            or taxon["rank"] not in {"species", "subspecies"}
            or sound["license_code"] not in LICENSES
            or not observation["observed_on"]
        ):
            raise ValueError(f"Observation {observation_id} no longer matches the inclusion criteria")
        quote = normalize(row["evidence"])
        description = normalize(observation.get("description"))
        if not quote or quote not in description or not row["device"].strip():
            raise ValueError(f"Missing or unmatched recorder evidence for observation {observation_id}")
        url = urllib.parse.urlsplit(sound.get("file_url") or "")
        suffix = PurePosixPath(url.path).suffix.lower()
        if url.scheme != "https" or url.hostname not in CDN_HOSTS or suffix not in FORMATS:
            raise ValueError(f"Unexpected source media URL for observation {observation_id}")
        scientific_name = " ".join(taxon["name"].split()[:2])
        source_url = f"https://www.inaturalist.org/observations/{observation_id}"
        provenance_key = (observation_id, sound_id)
        assistance = identification_evidence(identifications.pop(provenance_key, []), description, source_url)
        yield {
            "id": f"inat:{observation_id}:{sound_id}",
            "parent_id": f"inat:{observation_id}",
            "source": "iNaturalist",
            "observation_id": observation_id,
            "sound_id": sound_id,
            "source_url": source_url,
            "url": sound["file_url"],
            "audio": f"audio/{observation_id}-{sound_id}{suffix}",
            "license": sound["license_code"],
            "attribution": sound["attribution"],
            "recording_date": observation["observed_on"],
            "recordist_username": (observation.get("user") or {}).get("login"),
            "quality_grade": observation["quality_grade"],
            "taxon_id": taxon["id"],
            "community_taxon_id": observation.get("community_taxon_id"),
            "focal_scientific_name": scientific_name,
            "species": [scientific_name],
            "reported_taxon_name": taxon["name"],
            "label_scope": "research_grade_observation_focal_taxon",
            "device_class": "phone",
            "phone_verified": True,
            "recorder": row["device"].strip(),
            "recorder_evidence": quote,
            "recordist_declared_processing": row.get("processing") or None,
            "recordist_additional_species_note": row.get("additional_species") or None,
            "recordist_timing_note": row.get("timing") or None,
            "time_marks": plan_time_marks(timing.pop(provenance_key, []), description, scientific_name, source_url),
            "identification_assistance": assistance,
            "automated_identification_assisted": automated_identification_assisted(assistance),
            **attachment_counts.get(provenance_key, {}),
            "matched_search_terms": observation["matched_terms"],
            "media_scope": "published_file_retained_byte_for_byte",
        }
    if timing or identifications:
        raise ValueError(f"Evidence does not join any reviewed sound: {sorted(timing.keys() | identifications.keys())}")


def download(row):
    request = urllib.request.Request(row["url"], headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                final = urllib.parse.urlsplit(response.geturl())
                if final.scheme != "https" or final.hostname not in CDN_HOSTS:
                    raise ValueError("Unexpected destination after the public media redirect")
                data = response.read()
                if response.length not in (0, None):
                    raise OSError("Incomplete sound transfer")
                return data
        except urllib.error.HTTPError as error:
            if attempt == 2 or error.code not in {429, 500, 502, 503, 504}:
                raise
            after = error.headers.get("Retry-After", "")
            time.sleep(max(60, int(after) if after.isdecimal() else 0) if error.code == 429 else 2**attempt)
        except (OSError, http.client.IncompleteRead):
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def verify_audio(data):
    import av

    with av.open(io.BytesIO(data)) as container:
        stream = container.streams.audio[0]
        frames = sum(frame.samples for frame in container.decode(stream))
        if frames <= 0 or stream.sample_rate <= 0:
            raise ValueError("Sound does not contain decodable samples")
        return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                "sample_rate_hz": stream.sample_rate, "duration_s": round(frames / stream.sample_rate, 6),
                "channels": stream.channels}


def write_audio(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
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


def write_journal(path, rows):
    data = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode()
    write_audio(path, data)


def acquire(executor, targets, workers):
    pending = iter(targets)
    transfers = {executor.submit(download, row): row for row in itertools.islice(pending, workers)}
    while transfers:
        ready, _ = concurrent.futures.wait(transfers, return_when=concurrent.futures.FIRST_COMPLETED)
        for future in ready:
            row = transfers.pop(future)
            following = next(pending, None)
            if following is not None:
                transfers[executor.submit(download, following)] = following
            yield row, future


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("observations", type=Path)
    parser.add_argument("reviewed", type=Path)
    parser.add_argument("--previous", type=Path, default=Path(__file__).with_name("corpus10k_apps-media.json"))
    parser.add_argument("--time-evidence", type=Path, default=Path(__file__).with_name("corpus10k_inat_time_evidence.csv"))
    parser.add_argument("--identification-evidence", type=Path, default=Path(__file__).with_name("corpus10k_inat_identification_assistance.csv"))
    parser.add_argument("--attachment-counts", type=Path, default=ATTACHMENT_COUNTS)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.workers <= 6:
        parser.error("--workers must be between 1 and 6")
    previous = json.loads(args.previous.read_bytes())["iNaturalist_phone"]
    journal = args.output / "verified.jsonl"
    observations = {row["observation_id"] for row in previous}
    sounds = {row["sound_id"] for row in previous}
    hashes = {row["sha256"] for row in previous}
    targets = {}
    for row in plan(args.observations, args.reviewed, args.time_evidence, args.identification_evidence, args.attachment_counts):
        if row["observation_id"] in observations or row["sound_id"] in sounds:
            raise ValueError(f"Observation or sound already represented: {row['id']}")
        observations.add(row["observation_id"])
        sounds.add(row["sound_id"])
        targets[row["id"]] = row
    print(f"Reviewed {len(targets)} nonduplicate observations with evidence of a phone-made recording", flush=True)
    print(f"Validated {sum(len(row['time_marks']) for row in targets.values())} quoted time marks", flush=True)
    print(f"Validated {sum(len(row['identification_assistance']) for row in targets.values())} identification disclosures", flush=True)
    if args.plan_only:
        return 0
    completed = {}
    for row in json_lines(journal):
        expected = targets.get(row["id"])
        if expected is None:
            raise ValueError(f"Previous ingest row missing from the cumulative review: {row['id']}")
        path = args.output / expected["audio"]
        if path.is_file() and path.stat().st_size == row["bytes"] and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]:
            media = {name: row[name] for name in ("duration_s", "sample_rate_hz", "bytes", "channels", "sha256")}
            completed[row["id"]] = materialized_row(expected, media)
            hashes.add(row["sha256"])
    write_journal(journal, completed.values())
    duplicates = {row["id"]: row for row in json_lines(args.output / "duplicate-audio.jsonl")}
    failures = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        pending = [row for row in targets.values() if row["id"] not in completed and row["id"] not in duplicates]
        for row, future in acquire(executor, pending, args.workers):
            try:
                data = future.result()
                verified = materialized_row(row, verify_audio(data))
            except (OSError, EOFError, IndexError, ValueError, http.client.IncompleteRead) as error:
                print(f"Failed {row['id']}: {error}", flush=True)
                failures += 1
                continue
            if verified["sha256"] in hashes:
                duplicates[row["id"]] = verified
                write_journal(args.output / "duplicate-audio.jsonl", duplicates.values())
                print(f"Duplicate bytes for {row['id']}", flush=True)
                continue
            write_audio(args.output / row["audio"], data)
            completed[row["id"]] = verified
            hashes.add(verified["sha256"])
            write_journal(journal, completed.values())
            print(f"Verified {len(completed)} {row['id']} ({verified['duration_s']:.3f}s)", flush=True)
    print(f"Verified {len(completed)} unique sounds; {len(duplicates)} duplicate files; {failures} failures", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
