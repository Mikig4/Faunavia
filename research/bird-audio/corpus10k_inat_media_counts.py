"""Fetch only the attachment counts for reviewed iNaturalist observations."""

import argparse
import csv
import datetime
import json
from pathlib import Path

from corpus10k_inat_search import fetch


ROOT = Path(__file__).parent
BATCH_SIZE = 100


def reviewed_media(reviewed, previous):
    with reviewed.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    rows.extend(json.loads(previous.read_bytes())["iNaturalist_phone"])
    chosen = {int(row["observation_id"]): int(row["sound_id"]) for row in rows}
    if len(chosen) != len(rows):
        raise ValueError("An observation appears twice in the current and previous reviews")
    return chosen


def attachment_counts(batch, selected):
    response = fetch({"id": ",".join(map(str, batch)), "fields": "id,photos.id,sounds.id", "per_page": BATCH_SIZE})
    received = {row["id"]: row for row in response["results"]}
    if not received.keys() <= set(batch):
        raise ValueError("iNaturalist returned unrelated observations")
    checked_on = datetime.date.today().isoformat()
    for observation in batch:
        record = received.get(observation)
        photos = (record.get("photos") or []) if record else None
        sounds = (record.get("sounds") or []) if record else None
        yield {
            "observation_id": observation,
            "sound_id": selected[observation],
            "has_photos": str(bool(photos)).lower() if photos is not None else "",
            "observation_photo_count": len(photos) if photos is not None else "",
            "observation_sound_count": len(sounds) if sounds is not None else "",
            "selected_sound_still_listed": str(any(s["id"] == selected[observation] for s in sounds)).lower() if sounds is not None else "",
            "checked_on": checked_on,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reviewed", type=Path, default=ROOT / "corpus10k_inat_reviewed.csv")
    parser.add_argument("--previous", type=Path, default=ROOT / "corpus10k_apps-media.json")
    args = parser.parse_args()
    selected = reviewed_media(args.reviewed, args.previous)
    identifiers = sorted(selected)
    counts = []
    if args.output.is_file():
        with args.output.open(encoding="utf-8-sig", newline="") as source:
            counts = [row for row in csv.DictReader(source) if row["observation_sound_count"] != ""]
    cached = {int(row["observation_id"]): int(row["sound_id"]) for row in counts}
    if any(selected.get(identifier) != sound for identifier, sound in cached.items()):
        raise ValueError("Cached attachment counts do not match the reviewed observation and sound pairs")
    missing = [identifier for identifier in identifiers if identifier not in cached]
    for offset in range(0, len(missing), BATCH_SIZE):
        batch = missing[offset : offset + BATCH_SIZE]
        counts.extend(attachment_counts(batch, selected))
        temporary = args.output.with_suffix(".writing")
        with temporary.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=counts[0].keys())
            writer.writeheader()
            writer.writerows(sorted(counts, key=lambda row: int(row["observation_id"])))
        temporary.replace(args.output)
        print(f"Fetched attachment counts for {len(counts)} of {len(selected)} observation IDs", flush=True)
    absent = [str(row["observation_id"]) for row in counts if row["observation_sound_count"] == ""]
    if absent:
        print(f"Observation IDs without a current public response: {', '.join(absent)}", flush=True)
    return int(bool(absent))


if __name__ == "__main__":
    raise SystemExit(main())
