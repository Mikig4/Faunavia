"""Recover phone attribution from explicit capture statements by the XC recordist."""

import argparse
import gzip
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

from corpus10k_xc import (
    HERE, OTHER_RECORDER, PHONE_RULES, PLAYBACK_OR_IMITATION, WORK, annotations, archive_rows,
    historical_ids, manifest_rows, media_candidates, recordist_notes, summarize_rows,
)


CAPTURE_VERB = re.compile(
    r"\b(?:record(?:ed|ing)(?:\s+(?:was\s+)?(?:made|done))?\s+(?:with|on|using)|captured\s+(?:with|on|using)|"
    r"registrat[oa]\s+(?:con|su)|grab(?:ad[oa]|ación)\s+con|"
    r"enregistr(?:ée?|ement)\s+(?:avec|sur)|gravad[oa]\s+com|aufgenommen\s+mit|"
    r"opgenomen\s+met|inspelad\s+med|inspelat\s+med)\s+"
    r"(?:(?:a|an|the|my|his|her|our|il|lo|la|un|una|uno|mio|mia|mi|el|su|"
    r"mon|ma|le|mijn|een|der|das|dem|meinem|einem|min|mitt|o|meu|um|uma)\s+)*",
    re.I,
)
STOP = re.compile(
    r"[,;.!?\n\r]|\s+(?:at|around|from|when|while|and|using|via|without|with|on|in|by|amidst|incidentally|set up|"
    r"e|y|en|con|com|sin|et|à|sans|bei|und|avec|met|med)\s+",
    re.I,
)
AMBIGUOUS = re.compile(
    r"\b(?:not|no|niet|nicht|possibly|probably|maybe|talvez|quizás|forse|using dslr|"
    r"reference|speaker|pre.?recorded|rerecorded|dubbed)\b",
    re.I,
)
NEGATED = re.compile(r"\b(?:not|never|non|nicht|nunca|pas|niet)\b(?:\s+\w+){0,2}\s*$", re.I)
DEVICE_PREFIX = re.compile(r"^(?:apple|tel[eé]fono(?: m[oó]vil)?|telefone|téléphone)\s+", re.I)
BUILT_IN_MIC = re.compile(r"(?:internal|built[- ]in)\s+mic(?:rophone)?\s+(?:of|on|in)\s+(?:(?:the|my|a|an)\s+)*", re.I)


def capture_evidence(notes):
    if not notes or PLAYBACK_OR_IMITATION.search(notes):
        return None
    for verb in CAPTURE_VERB.finditer(notes):
        if NEGATED.search(notes[max(0, verb.start() - 32):verb.start()]):
            continue
        mic = BUILT_IN_MIC.match(notes, verb.end())
        start = mic.end() if mic else verb.end()
        device_clause = notes[start:start + 72]
        stop = STOP.search(device_clause)
        device = (device_clause[:stop.start()] if stop else device_clause).strip()
        device = device.rstrip(":)\"”'")
        normalized = DEVICE_PREFIX.sub("", device)
        if not normalized or OTHER_RECORDER.search(device) or AMBIGUOUS.search(device):
            continue
        family = next((name for name, rule in PHONE_RULES if rule.match(normalized)), None)
        if family:
            return device, family, notes[verb.start():start + len(device)]
    return None


def note_candidates(archive, history, count):
    notes, timed = {}, {}
    for row in archive_rows(archive, "Occurrence.txt"):
        remarks, _, playback = recordist_notes(row["fieldNotes"])
        if playback == "yes" or not (evidence := capture_evidence(remarks)):
            continue
        number = row["catalogNumber"][2:]
        if not number.isdigit() or int(number) in history:
            continue
        key = row["id"]
        notes[key] = evidence
        timed[key] = annotations(row, count)
    return notes, timed


def annotate_evidence(row, notes):
    key = f"{row['id'][2:]}@XC"
    device, family, evidence = notes[key]
    row.update(device=device, phone_family=family, device_evidence="recordist_capture_note",
               device_evidence_fragment=evidence)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=WORK / "naturalis.dwca.zip")
    parser.add_argument("--catalogue", type=Path, default=HERE / "corpus10k_xc_catalogue.jsonl.gz")
    parser.add_argument("--output", type=Path, default=HERE / "corpus10k_xc_remarks.jsonl.gz")
    args = parser.parse_args()
    count = Counter()
    history, _ = historical_ids()
    with zipfile.ZipFile(args.archive) as source:
        notes, timed = note_candidates(source, history, count)
        media = {key: value for key, value in media_candidates(source, notes, history, count).items()
                 if key in notes and value[1] is None}
        records = sorted((annotate_evidence(row, notes) for row in manifest_rows(source, timed, media, count)),
                         key=lambda row: int(row["id"][2:]))
    with gzip.open(args.catalogue, "rt", encoding="utf-8") as base:
        existing_ids = {json.loads(line)["id"] for line in base}
    temporary = args.output.with_suffix(".part")
    with temporary.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
        for row in records:
            zipped.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    temporary.replace(args.output)
    with args.output.open("rb") as manifest, args.archive.open("rb") as source:
        manifest_digest = hashlib.file_digest(manifest, "sha256").hexdigest()
        source_digest = hashlib.file_digest(source, "sha256").hexdigest()
    summary = {"manifest": args.output.name, "manifest_sha256": manifest_digest, "archive_sha256": source_digest,
               "capture_phrases_found": len(notes), "existing_catalogue_ids_upgraded": sum(
                   row["id"] in existing_ids for row in records), **summarize_rows(records)}
    text = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    args.output.with_name("corpus10k_xc_remarks_summary.json").write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
