"""Verify phone provenance for NBM soundscapes linked to original Xeno-canto records."""
import csv
import io
import json
import re
import tempfile
import wave
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote

from head_holdout import CC_BY, author_key, cached, history, interval_pair, sha, xc_details

HERE = Path(__file__).resolve().parent
WORK = Path(tempfile.gettempdir()) / "faunavia-onset-v3"
DATASET = "https://zenodo.org/records/17573913"
ALP = "https://storage.googleapis.com/esp-data-274503/nocturnal_bird_migration/"
SPECIES = re.compile(r"[A-Z][a-z]+ [a-z]+")


def annotations(row, source):
    events = []
    for event in csv.DictReader(io.StringIO(row["selection_table"]), delimiter="\t"):
        species = event["Species"]
        if not SPECIES.fullmatch(species):
            continue
        start, end = float(event["Begin Time (s)"]), float(event["End Time (s)"])
        if 0 <= start < end:
            events.append({
                "species": species, "start_s": start, "end_s": end,
                "low_hz": float(event["Low Frequency (Hz)"]), "high_hz": float(event["High Frequency (Hz)"]),
                "annotation_method": "manual time-frequency box reviewed by NBM authors",
                "annotation_source": source, "annotation_license": CC_BY,
            })
    return events


def independent_ids():
    ids, authors, _, _, _ = history()
    # history() skips the old frozen holdout and its staged source files.
    for path in HERE.glob("*.json"):
        if path.name.startswith(("head-holdout", "head2-phones", "head2-phone-stems", "onset_xc")):
            contents = path.read_text(encoding="utf-8-sig")
            ids.update(re.findall(r"(?i)\bXC(\d{5,8})\b", contents))
            ids.update(re.findall(r"xeno-canto\.org/(\d{5,8})\b", contents))
    return ids, authors


def main():
    location = WORK / "nbm"
    location.mkdir(parents=True, exist_ok=True)
    reserved_ids, reserved_authors = independent_ids()
    candidates = []
    counts = Counter()
    hashes = {}
    for split in ("train_xc", "test"):
        table = WORK / f"nbm-alp-{split}.csv"
        source = f"{ALP}{split}_v2_1.csv"
        data = cached(table, source)
        hashes[split] = sha(data)
        for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")):
            number = row["xeno_canto_id"]
            if number in reserved_ids:
                counts["reserved_id"] += 1
                continue
            events = annotations(row, source)
            species = {e["species"] for e in events}
            if len(species) < 2:
                continue
            near = any(
                a["species"] != b["species"] and abs(a["start_s"] - b["start_s"]) < 5
                for a in events for b in events
            )
            if near:
                candidates.append((number, split, row["audio_path"], events, species))
    print(f"{len(candidates)} XC candidates from NBM with close annotated calls", flush=True)

    def qualify(item):
        number, archive_split, member, events, species = item
        try:
            details = xc_details(dict(number=number, focal=""), location, species, soundscape=True)
        except (URLError, OSError, KeyError, ValueError) as error:
            return "source_error", {"id": "XC" + number, "error": str(error)}
        if details is None:
            return "phone_or_license_unverified", None
        source, _ = details
        if author_key(source["author"]) in reserved_authors:
            return "reserved_recordist", None
        url = ALP + quote(member, safe="/")
        filename = source["id"] + ".wav"
        audio = location / filename
        try:
            data = cached(audio, url)
            with wave.open(io.BytesIO(data)) as original:
                rate, frames = original.getframerate(), original.getnframes()
                pcm_sha256 = sha(original.readframes(frames))
        except (URLError, OSError, EOFError, ValueError, wave.Error) as error:
            return "audio_error", {"id": source["id"], "error": str(error)}
        duration = frames / rate
        if any(event["end_s"] > duration for event in events):
            return "time_out_of_bounds", {"id": source["id"], "duration_s": duration}
        source.update(
            split="test", group="XC/" + author_key(source["author"]),
            domain="phone-nbm-xc", audio=audio.relative_to(WORK).as_posix(), sample_rate_hz=rate,
            audio_url=url, annotation_dataset=DATASET, annotation_split=archive_split,
            annotation_source=events[0]["annotation_source"], annotation_license=CC_BY,
            sha256=sha(data), pcm_sha256=pcm_sha256, duration_s=duration, events=events,
            published_roi_overlap=interval_pair(events, 0, duration)[2],
        )
        print(f"Qualified {filename} from {source['device']}", flush=True)
        return "qualified", source

    recordings, errors = [], []
    with ThreadPoolExecutor(5) as executor:
        for status, value in executor.map(qualify, candidates):
            counts[status] += 1
            if status == "qualified":
                recordings.append(value)
            elif value:
                errors.append(value)
    output = HERE / "onset_sources_nbm.json"
    output.write_text(json.dumps({
        "schema_version": 1, "source": DATASET, "candidate_count": len(candidates),
        "annotation_table_sha256": hashes, "counts": counts, "errors": errors, "recordings": recordings,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(dict(counts), flush=True)


if __name__ == "__main__":
    main()
