"""Find and verify explicit recordist timing statements in local Xeno-canto metadata."""

import argparse
import gzip
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

from corpus10k_xc import HERE, WORK, archive_rows, is_scientific_name, recordist_notes


STAMP = re.compile(
    r"(?<![\d:])(?P<minute>\d{1,3}):(?P<clocksecond>[0-5]?\d(?:[.,]\d+)?)(?![\d:])"
    r"|(?<![\d:])(?P<second>\d{1,4}(?:[.,]\d+)?)\s*(?:s|sec|secs|seconds?|secondi?|secondes?|segundos?|sekunden?)\b",
    re.I,
)
ONSET_WORDING = re.compile(r"\b(?:first|start\w*|begin\w*|commenc\w*|comienz\w*|inicia\w*|empieza\w*)\b", re.I)


def time_tokens(note, duration):
    for match in STAMP.finditer(note):
        seconds = float((match["clocksecond"] or match["second"]).replace(",", "."))
        seconds += 60 * int(match["minute"] or 0)
        if 0 <= seconds <= duration + 1:
            yield {"text": match[0], "seconds": seconds}


def scan(archive, catalogues):
    phones = {}
    for path in catalogues:
        with gzip.open(path, "rt", encoding="utf-8") as source:
            for line in source:
                item = json.loads(line)
                if item["phone_family"]:
                    phones[item["id"]] = item
    output = []
    with zipfile.ZipFile(archive) as source:
        for occurrence in archive_rows(source, "Occurrence.txt"):
            xc_id = occurrence["catalogNumber"]
            phone = phones.get(xc_id)
            if not phone or phone["playback_used"] == "yes":
                continue
            duration = re.fullmatch(r"(\d+(?:\.\d+)?) s", phone["duration_archive"])
            if not duration:
                continue
            note, _, _ = recordist_notes(occurrence["fieldNotes"])
            tokens = list(time_tokens(note, float(duration[1])))
            if tokens:
                output.append({"id": xc_id, "note": note, "tokens": tokens, "focal": phone["focal_species"],
                               "focal_common": phone["focal_common_name"], "background": phone["background_species"],
                               "recordist": phone["recordist"], "source_url": phone["observation_url"],
                               "audio_license": phone["audio_license"], "audio_license_url": phone["audio_license_url"],
                               "device": phone["device"], "duration_s": float(duration[1])})
    return len(phones), output


def verify(reviewed, candidates):
    by_id = {row["id"]: row for row in candidates}
    entries = json.loads(reviewed.read_text(encoding="utf-8"))
    seen = set()
    for item in entries:
        source = by_id[item["id"]]
        identity = (item["id"], item["species"], item["seconds"])
        tokens = list(time_tokens(item["evidence"], source["duration_s"]))
        if (identity in seen or not is_scientific_name(item["species"]) or item["evidence"] not in source["note"]
                or item["kind"] not in {"first_onset", "positive_point"}
                or (item["kind"] == "first_onset" and not ONSET_WORDING.search(item["evidence"]))
                or not any(token["seconds"] == item["seconds"] for token in tokens)):
            raise ValueError(f"Invalid or duplicate note evidence: {identity}")
        seen.add(identity)
    print(f"Verified {len(entries)} marks in {len({item['id'] for item in entries})} files")
    print(dict(Counter(item["kind"] for item in entries)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=WORK / "naturalis.dwca.zip")
    parser.add_argument("--candidates", type=Path, default=WORK / "note-time-candidates.jsonl")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    catalogues = [HERE / "corpus10k_xc_catalogue.jsonl.gz", HERE / "corpus10k_xc_remarks.jsonl.gz"]
    total, rows = scan(args.archive, catalogues)
    with args.candidates.open("w", encoding="utf-8") as stream:
        for row in sorted(rows, key=lambda row: int(row["id"][2:])):
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{len(rows)} timestamp candidates on {total} unique phone recordings")
    if args.verify:
        verify(args.verify, rows)


if __name__ == "__main__":
    main()
