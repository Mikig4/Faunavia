"""Build a provenance-preserving phone and timing catalogue from the Naturalis export."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import tempfile
import unicodedata
import zipfile
from collections import Counter
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse


HERE = Path(__file__).resolve().parent
WORK = Path(tempfile.gettempdir()) / "faunavia-corpus10k" / "xc"
ARCHIVE_URL = "https://api.biodiversitydata.nl/v2/specimen/dwca/getDataSet/wildlife-sounds-birds"
ARCHIVE_DOI = "https://doi.org/10.15468/qv0ksn"
HISTORICAL_ID = re.compile(
    r'\bXC[\s_-]?(\d{1,8})\b|xeno-canto\.org/(?:sounds/[^\s\"\']+/XC)?(\d{1,8})\b'
    r'|"xc(?:_id)?"\s*:\s*"?(\d{1,8})\b', re.I
)
PHONE_PATTERNS = {
    "Apple iPhone": r"\biphone(?=\W|\d|se|$)",
    "Samsung Galaxy": r"\b(?:samsung\s+|galaxy\s*)[asmfz]\s*\d|\bsamsung\s+galaxy\b",
    "Google Pixel": r"\bgoogle\s+pixel\b|\bpixel\s*(?:\d|phone)",
    "Xiaomi": r"\b(?:xiaomi\s+(?:mi|redmi|poco|phone|note|\d)|redmi|pocophone|poco\s+[fmxc]\d)",
    "Huawei": r"\bhuawei\s*(?:p\s*\d|mate\b|nova\b|y\s*\d|phone\b|honor\b)",
    "Honor": r"\bhonor\s*(?:\d|magic\b|play\b|x\d)",
    "Motorola": r"\b(?:motorola|moto)\s*(?:g\d|g\s+\d|edge\b|one\b|razr\b|mobile|phone)",
    "LG": r"\blg\s*(?:velvet\b|[gvk]\s*\d|wing\b|cell\s*phone|smartphone)",
    "Sony Xperia": r"\bxperia\b",
    "OnePlus": r"\bone\s*plus\b",
    "OPPO": r"\boppo\s*(?:a?\d|find\b|reno\b|phone\b)",
    "realme": r"\brealme\b",
    "Nokia": r"\bnokia\s*(?:\d|[cgx]\d|lumia\b|phone\b)",
    "Vivo": r"\bvivo\s*[xvy]\d",
    "Other named phone": r"\b(?:fairphone|blackberry|pocophone|zenfone|tecno\s+spark)\b",
    "Generic phone": (
        r"\b(?:smart\s*phone|cell\s*phone|mobile\s*phone|android\s+phone|handphone|"
        r"cellular(?:e)?|celular|telefonino|smartfon|téléphone|mobiltelefon|handy)\b|^phone$"
    ),
}
PHONE_RULES = [(name, re.compile(pattern, re.I)) for name, pattern in PHONE_PATTERNS.items()]
OTHER_RECORDER = re.compile(r"\b(?:zoom|tascam|olympus|mixpre|audiomoth|pcm-\w+|roland)\b", re.I)
BINOMIAL = re.compile(r"^[A-Z][a-z]+ [a-z]+(?: [a-z]+)?$")
PLACEHOLDER_GENERA = {"Mystery", "Unknown", "Unidentified", "Soundscape", "Bird"}
LICENSE = re.compile(r"CC (BY(?:-NC)?(?:-SA|-ND)?) (\d\.\d)")
AUTO_ANNOTATION = re.compile(
    r"\b(?:automati(?:c|cally|on)|automated|(?:ai|model|machine)[ -]generated|pseudo[ -]?label\w*|bird[ -]?net)\b",
    re.I,
)
PLAYBACK_OR_IMITATION = re.compile(r"\b(playback|play-back|imitat|lure|reprodurr|riproduzion)", re.I)
IDENTIFICATION_SOFTWARE = re.compile(r"\b(?:bird\s*net|merlin|birdweather|bird\s*id|warblr)\b", re.I)
RECORDIST_FLAG = re.compile(
    r"(?:^|;)\s*(animal seen|playback used):\s*(yes|no|unknown)(?=\s*(?:;|$))", re.I
)
ID_ACTION = r"\b(?:identified|identification|ID(?:['’]?d|ed)?|suggested|recognised|recognized)\b"
SOFTWARE_IDENTIFICATION = re.compile(
    rf"{ID_ACTION}[^.;!?]{{0,42}}{IDENTIFICATION_SOFTWARE.pattern}|"
    rf"{IDENTIFICATION_SOFTWARE.pattern}[^.;!?]{{0,42}}{ID_ACTION}", re.I
)


def archive_rows(archive, member):
    with archive.open(member) as binary, io.TextIOWrapper(binary, encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def historical_ids():
    paths = sorted(path for path in HERE.iterdir() if path.suffix in {".json", ".jsonl"}
                   and not path.name.startswith("corpus10k"))
    ids = {int(next(group for group in match.groups() if group))
           for path in paths for match in HISTORICAL_ID.finditer(path.read_text(encoding="utf-8-sig"))}
    cache = HERE.parents[1] / "verification-work" / "phone-audio"
    ids.update(int(match.group(1)) for path in cache.rglob("XC*") if path.is_file()
               and (match := re.match(r"XC(\d+)", path.name, re.I)))
    return ids, [path.name for path in paths]


def media_license_url(value):
    if value == "CC0":
        return "https://creativecommons.org/publicdomain/zero/1.0/"
    match = LICENSE.fullmatch(value)
    return f"https://creativecommons.org/licenses/{match[1].lower()}/{match[2]}/" if match else None


@lru_cache(maxsize=16384)
def classify_device(value):
    device, _, mic = value.partition("|")
    device, mic = device.strip(), mic.strip()
    family = next((name for name, rule in PHONE_RULES if rule.search(device)), None)
    if family and OTHER_RECORDER.search(device):
        family = None
    return device or None, mic or None, family


def is_scientific_name(value):
    return bool(BINOMIAL.fullmatch(value) and value.split()[0] not in PLACEHOLDER_GENERA)


def recordist_notes(value):
    flags = {field.lower(): status.lower() for field, status in RECORDIST_FLAG.findall(value)}
    return RECORDIST_FLAG.sub("", value).strip(" ;"), flags.get("animal seen"), flags.get("playback used")


def annotations(row, count):
    if not row["dynamicProperties"]:
        return []
    values = json.loads(row["dynamicProperties"]).get("annotationSet", {}).get("annotations", [])
    accepted = []
    for event in values:
        start, end = event.get("start_time"), event.get("end_time")
        valid = (event.get("annotator") and start is not None and end is not None and 0 <= start < end
                 and is_scientific_name(event.get("scientific_name") or "")
                 and str(event.get("xc_nr")) == row["catalogNumber"][2:])
        count["source_timed_boxes"] += 1
        if valid:
            set_meta = event.get("original_set_metadata", {})
            annotation_text = " ".join(str(value) for value in (
                event["annotator"], event.get("annotation_remarks"), set_meta.get("set_name"),
                set_meta.get("set_source"), set_meta.get("set_remarks"),
            ) if value)
            if AUTO_ANNOTATION.search(annotation_text):
                count["timed_boxes_explicit_automation"] += 1
                continue
            accepted.append(event)
        else:
            count["unusable_timed_boxes"] += 1
    return accepted


def occurrence_candidates(archive, history, count):
    timed = {}
    for row in archive_rows(archive, "Occurrence.txt"):
        count["source_occurrences"] += 1
        if not row["dynamicProperties"] or not row["catalogNumber"][2:].isdigit():
            continue
        events = annotations(row, count)
        if events and int(row["catalogNumber"][2:]) not in history:
            timed[row["id"]] = events
    return timed


def media_candidates(archive, timed, history, count, classifier=classify_device):
    media = {}
    for row in archive_rows(archive, "Multimedia.txt"):
        if row["type"] != "Sound":
            continue
        count["source_sound_rows"] += 1
        key = row["CoreId"]
        device, mic, family = classifier(row["captureDevice"])
        if family:
            count["source_phone_sound_rows"] += 1
        if not (family or key in timed):
            continue
        number, separator, namespace = key.partition("@")
        if separator != "@" or namespace != "XC" or not number.isdigit():
            raise ValueError(f"Invalid media join key {key!r}")
        if int(number) in history:
            count["historical_phone_or_timed_rows"] += 1
            continue
        uri = urlparse(row["accessURI"])
        license_url = media_license_url(row["license"])
        if uri.scheme != "https" or uri.hostname not in {"xeno-canto.org", "www.xeno-canto.org"} or not license_url:
            count["source_candidates_without_public_licensed_audio"] += 1
            continue
        value = (row, device, mic, family, license_url)
        if key in media and media[key] != value:
            raise ValueError(f"Multiple different sound assets for {key}")
        media[key] = value
    return media


def background_taxa(value):
    names = re.split(r"\s*[|;,]\s*|\s*has background sounds:\s*", value)
    return sorted({name for name in names if is_scientific_name(name)})


def overlap_seconds(events):
    maximum = 0.0
    active = []
    for event in sorted(events, key=lambda row: row["start_time"]):
        start = event["start_time"]
        active = [other for other in active if other["end_time"] > start]
        for other in active:
            if other["scientific_name"].split()[:2] != event["scientific_name"].split()[:2]:
                maximum = max(maximum, min(event["end_time"], other["end_time"]) - start)
        active.append(event)
    return round(maximum, 6)


def manifest_rows(archive, timed, media, count):
    yielded = set()
    for row in archive_rows(archive, "Occurrence.txt"):
        key = row["id"]
        if key not in media:
            continue
        sound, device, mic, family, license_url = media[key]
        focal = f"{row['genus']} {row['specificEpithet']}"
        if not (row["collectionCode"] == "Wildlife sounds - Birds" and row["basisOfRecord"] == "HumanObservation"
                and is_scientific_name(focal) and row["taxonRank"] in {"species", "subspecies"}
                and row["recordedBy"] and not row["identificationRemarks"]):
            count["source_candidates_without_confirmed_focal_or_recordist"] += 1
            continue
        xc_id = row["catalogNumber"]
        if xc_id in yielded or key != f"{xc_id[2:]}@XC":
            raise ValueError(f"Invalid or duplicate occurrence join for {xc_id}")
        yielded.add(xc_id)
        background = [name for name in background_taxa(row["Associated Taxa"]) if " ".join(name.split()[:2]) != focal]
        events = timed.get(key, [])
        remarks, animal_seen, playback = recordist_notes(row["fieldNotes"])
        yield {
            "id": xc_id,
            "source": "xeno-canto",
            "observation_url": f"https://xeno-canto.org/{xc_id[2:]}",
            "archive_row": row["occurrenceID"],
            "audio_url": sound["accessURI"],
            "audio_format": sound["format"],
            "audio_license": sound["license"],
            "audio_license_url": license_url,
            "audio_creator": sound["creator"],
            "audio_rights_holder": sound["rightsHolder"],
            "recordist": row["recordedBy"],
            "date": row["eventDate"] or None,
            "time_of_day": row["eventTime"] or None,
            "country": row["country"] or None,
            "locality": row["locality"] or None,
            "quality_rating": sound["Rating"] or None,
            "duration_archive": sound["description"],
            "focal_species": focal,
            "focal_taxon": row["scientificName"],
            "focal_common_name": row["vernacularName"] or None,
            "background_species": background,
            "associated_taxa_raw": row["Associated Taxa"] or None,
            "recording_method": row["preparations"] or None,
            "vocalization_type": row["behavior"] or None,
            "animal_seen": animal_seen,
            "playback_used": playback,
            "possible_playback_or_imitation_in_remarks": bool(PLAYBACK_OR_IMITATION.search(remarks)),
            "identification_software_mentioned_in_remarks": bool(IDENTIFICATION_SOFTWARE.search(remarks)),
            "possible_software_identification_in_remarks": bool(SOFTWARE_IDENTIFICATION.search(remarks)),
            "capture_device_raw": sound["captureDevice"] or None,
            "phone_family": family,
            "device_evidence": "device_field" if family else None,
            "device_evidence_fragment": device if family else None,
            "device": device,
            "microphone": mic,
            "recording_technique": sound["resourceCreationTechnique"] or None,
            "recording_environment": sound["physicalSetting"] or None,
            "timed_boxes": events,
            "max_different_species_overlap_s": overlap_seconds(events) if events else None,
        }


def summarize_rows(rows):
    counts = Counter()
    devices, licenses, species, recordists = Counter(), Counter(), set(), set()
    for row in rows:
        phone = bool(row["phone_family"])
        focal = row["focal_species"]
        background = bool(row["background_species"])
        timed = len(row["timed_boxes"])
        overlaps = (row["max_different_species_overlap_s"] or 0) >= 0.1
        counts.update({"catalogue_rows": 1, "phone_rows": phone, "with_background_species": background,
                       "phone_with_background_species": phone and background, "with_timed_boxes": bool(timed),
                       "phone_with_timed_boxes": phone and bool(timed), "timed_boxes": timed,
                       "with_100ms_overlap": overlaps, "phone_with_100ms_overlap": phone and overlaps,
                       "audio_allows_derivatives": "-ND" not in row["audio_license"],
                       "phone_allows_derivatives": phone and "-ND" not in row["audio_license"]})
        if phone:
            devices[row["phone_family"]] += 1
        licenses[row["audio_license"]] += 1
        species.add(focal)
        recordists.add(unicodedata.normalize("NFKC", row["recordist"]).casefold())
    return {"counts": dict(counts), "phone_families": dict(devices.most_common()),
            "audio_licenses": dict(licenses.most_common()), "focal_species": len(species),
            "recordists_by_name": len(recordists)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=WORK / "naturalis.dwca.zip")
    parser.add_argument("--output", type=Path, default=HERE / "corpus10k_xc_catalogue.jsonl.gz")
    args = parser.parse_args()
    count = Counter()
    historic, history_paths = historical_ids()
    with zipfile.ZipFile(args.archive) as archive:
        timed = occurrence_candidates(archive, historic, count)
        media = media_candidates(archive, timed, historic, count)
        rows = sorted(manifest_rows(archive, timed, media, count), key=lambda row: int(row["id"][2:]))
        snapshot_date = list(archive.getinfo("Occurrence.txt").date_time[:3])
    temporary = args.output.with_suffix(".part")
    with temporary.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
        for row in rows:
            zipped.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    temporary.replace(args.output)
    with args.archive.open("rb") as source, args.output.open("rb") as manifest:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        manifest_digest = hashlib.file_digest(manifest, "sha256").hexdigest()
    summary = {"archive_url": ARCHIVE_URL, "archive_doi": ARCHIVE_DOI, "archive_sha256": digest,
               "archive_member_date": "-".join(f"{part:02d}" for part in snapshot_date),
               "archive_counts": dict(count), "occurrences_with_usable_new_boxes": len(timed),
               "historical_xc_ids": len(historic), "historical_project_manifests": history_paths,
               "manifest": args.output.name, "manifest_sha256": manifest_digest, **summarize_rows(rows)}
    serialized = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    args.output.with_name("corpus10k_xc_summary.json").write_text(serialized, encoding="utf-8")
    print(serialized, end="")


if __name__ == "__main__":
    main()
