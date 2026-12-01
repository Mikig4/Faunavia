"""Screen the separate Naturalis Soundscapes release for documented phone audio."""

import argparse
import csv
import gzip
import hashlib
import json
import re
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from corpus10k_xc import (
    annotations, archive_rows, background_taxa, classify_device, historical_ids,
    media_license_url, overlap_seconds, recordist_notes,
)
from corpus10k_xc_remarks import capture_evidence


HERE = Path(__file__).resolve().parent
WORK = Path(tempfile.gettempdir()) / "faunavia-corpus10k" / "strong" / "phone-scapes"
SOURCE = "https://api.biodiversitydata.nl/v2/specimen/dwca/getDataSet/wildlife-sounds-soundscapes"
DOI = "https://doi.org/10.15468/9u3zaq"
ADDITIONAL_PHONE_DEVICE = re.compile(
    r"^(?:['’]?phone|telephone|cell-phone|mobile(?: with Dolby app)?|Samsung telephone|"
    r"Samsung XCover Pro|A16 Samsung|i13 phone)$", re.I,
)
APP_DEVICE = re.compile(r"^(?:Merlin|Merlin App|Single)$", re.I)
EXPLICIT_PHONE_MIC = re.compile(r"^(?:Mobile Phone|Generic Motorola|iPhone\s*13)$", re.I)


def species_codes(paths):
    names = set()
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            names.update(" ".join(row["scientific_name"].split()[:2]) for row in csv.DictReader(stream)
                         if row["category"] == "species")
    if not names:
        raise ValueError("Provide at least one populated eBird taxonomy CSV")
    return names


def phone_evidence(sound, notes):
    device, mic, family = classify_device(sound["captureDevice"])
    if family:
        return device, mic, "device_field", device
    if device and ADDITIONAL_PHONE_DEVICE.fullmatch(device):
        return device, mic, "device_field", device
    if device and mic and APP_DEVICE.fullmatch(device) and EXPLICIT_PHONE_MIC.fullmatch(mic):
        return mic, None, "device_named_in_microphone_field", sound["captureDevice"]
    if evidence := capture_evidence(notes):
        name, _, fragment = evidence
        return name, mic, "recordist_capture_note", fragment
    return None


def assess(archive, species, historic):
    count = Counter()
    sound_rows = {}
    for row in archive_rows(archive, "Multimedia.txt"):
        if row["type"] != "Sound":
            continue
        count["sound_rows"] += 1
        sound_rows[row["CoreId"]] = row
    count["sound_ids"] = len(sound_rows)
    candidates = []
    historical_boxes = []
    for row in archive_rows(archive, "Occurrence.txt"):
        count["occurrence_rows"] += 1
        count[row["basisOfRecord"]] += 1
        events = annotations(row, count)
        if events:
            count["occurrences_with_usable_raw_boxes"] += 1
        sound = sound_rows.get(row["id"])
        if sound is None:
            continue
        count["joined_occurrences"] += 1
        notes, _, playback = recordist_notes(row["fieldNotes"])
        evidence = phone_evidence(sound, notes)
        if not evidence:
            continue
        count["phone_occurrences"] += 1
        device, mic, evidence_kind, evidence_text = evidence
        count[f"phone_{evidence_kind}"] += 1
        labels = [event for event in events
                  if " ".join(event["scientific_name"].split()[:2]) in species]
        tags = {name for name in background_taxa(row["Associated Taxa"]) if name in species}
        timed_names = {" ".join(event["scientific_name"].split()[:2]) for event in labels}
        taxa = sorted(tags | timed_names)
        xc_id = row["catalogNumber"]
        if int(xc_id[2:]) in historic:
            count["historical_phone_occurrences"] += 1
            if labels:
                historical_boxes.append({"id": xc_id, "species": sorted(timed_names),
                                         "timed_boxes": len(labels), "overlap_s": overlap_seconds(labels)})
            continue
        if not taxa:
            count["new_phone_without_named_bird"] += 1
            continue
        if playback == "yes":
            count["new_phone_with_reported_playback"] += 1
            continue
        license_url = media_license_url(sound["license"])
        parsed = urlparse(sound["accessURI"])
        if not (license_url and parsed.scheme == "https"
                and parsed.hostname in {"www.xeno-canto.org", "xeno-canto.org"}):
            count["new_phone_without_verified_license_or_audio_url"] += 1
            continue
        count["new_phone_named_bird"] += 1
        count["new_phone_multispecies"] += len(taxa) >= 2
        count["new_phone_formal_boxes"] += bool(labels)
        count["new_phone_two_species_with_formal_boxes"] += len(timed_names) >= 2
        count["new_phone_100ms_formal_overlap"] += overlap_seconds(labels) >= 0.1
        candidates.append({
            "id": xc_id, "parent_id": xc_id, "source": "xeno-canto-soundscapes",
            "source_url": DOI, "observation_url": f"https://xeno-canto.org/{xc_id[2:]}",
            "audio_url": sound["accessURI"], "archive_audio_format": sound["format"],
            "archive_duration": sound["description"], "archive_rating": sound["Rating"],
            "license": sound["license"], "license_url": license_url, "recordist": row["recordedBy"],
            "attribution": sound["rightsHolder"] or sound["creator"], "recording_date": row["eventDate"],
            "country": row["country"], "group": f"xeno-canto/{row['recordedBy'].casefold()}",
            "recorder": device, "microphone": mic, "phone_evidence": evidence_kind,
            "phone_evidence_text": evidence_text, "basis_of_record": row["basisOfRecord"],
            "species": taxa, "background_species": sorted(tags), "timed_boxes": labels,
            "recordist_note": notes or None, "playback_reported": playback,
        })
    return sorted(candidates, key=lambda row: int(row["id"][2:])), count, historical_boxes


def esp_matches(path, ids):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        header = next(rows)
        if header[0] != "xc_id":
            raise ValueError("ESP index must start with the XC identity field")
        count = 0
        matching = set()
        for row in rows:
            if not row:
                continue
            count += 1
            if row[0] in ids:
                matching.add(f"XC{row[0]}")
    return count, sorted(matching)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=WORK / "naturalis-soundscapes.dwca.zip")
    parser.add_argument("--taxonomy", type=Path, nargs="+", required=True)
    parser.add_argument("--xcdc", type=Path)
    parser.add_argument("--esp", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "corpus10k_scapes_candidates.jsonl.gz")
    args = parser.parse_args()
    historic, _ = historical_ids()
    with zipfile.ZipFile(args.archive) as source:
        candidates, counts, historical_boxes = assess(source, species_codes(args.taxonomy), historic)
        archive_date = source.getinfo("Occurrence.txt").date_time[:3]
        corrupt_member = source.testzip()
        if corrupt_member:
            raise ValueError(f"Bad ZIP member {corrupt_member}")
    path = args.output.with_suffix(".part")
    with path.open("wb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as zipped:
        for row in candidates:
            zipped.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    path.replace(args.output)
    with args.archive.open("rb") as stream:
        archive_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    summary = {"archive_url": SOURCE, "archive_doi": DOI, "archive_date": "%04d-%02d-%02d" % archive_date,
               "archive_sha256": archive_sha256, "counts": dict(counts),
               "historical_phones_with_bird_boxes": historical_boxes,
               "candidate_license_counts": dict(Counter(row["license"] for row in candidates)),
               "candidate_basis_of_record": dict(Counter(row["basis_of_record"] for row in candidates))}
    if args.xcdc:
        with args.xcdc.open(encoding="utf-8-sig", newline="") as stream:
            ids = {f"XC{row['audio_id']}" for row in csv.DictReader(stream)}
        summary["xcdc_index_ids"] = len(ids)
        summary["xcdc_candidate_ids"] = sorted(ids & {row["id"] for row in candidates})
    if args.esp:
        count, matching = esp_matches(args.esp, {row["id"][2:] for row in candidates})
        summary["esp_index_rows"] = count
        summary["esp_candidate_ids"] = matching
    output = args.output.with_name("corpus10k_scapes_summary.json")
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
