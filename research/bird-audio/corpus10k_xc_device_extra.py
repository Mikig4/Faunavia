"""Catalogue additional explicit phone devices omitted from the frozen XC manifests."""

import argparse
import gzip
import hashlib
import json
import re
import zipfile
from collections import Counter
from functools import lru_cache
from pathlib import Path

from corpus10k_xc import (
    HERE, OTHER_RECORDER, WORK, annotations, archive_rows, historical_ids,
    manifest_rows, media_candidates, summarize_rows,
)


NON_PHONE = re.compile(r"\b(?:i[ -]?pad|i[ -]?pod|tablet|galaxy\s+tab|laptop|computer|camcorder)\b", re.I)
EXPLICIT_PHONES = [
    ("Apple iPhone", r"\b(?:i[ -]+phone|iphone[ -]?x)(?=\b|\d)"),
    ("Samsung Galaxy", r"\bsamsung\s+\(?j\s*\d|\bgalaxy\s*(?:note\s*\d|x[ -]?cover|z[ -]?(?:flip|fold))\b|\bsamsung\s+x[ -]?cover\b|\bsm-j\d{3}"),
    ("Samsung phone", r"\b(?:samsung\s+(?:mobile\s+)?(?:phone|telephon[eé]|tel[eé]fono|telefon|celular)|(?:phone|telephone|teléfono|telefon|celular)\s+samsung)\b"),
    ("Xiaomi", r"\b(?:mi\s+(?:9|10|11|12|13|14|15)\s*(?:lite|pro|ultra|t|\b)|(?:xiaomi|xioami)\s*\d{1,2}\s*(?:lite|pro|ultra|t)\b)"),
    ("Oukitel", r"\boukitel\s+(?:wp\s*\d|c\s*\d|phone\b)"),
    ("Ulefone", r"\bule(?:f|ph)one\s+armor\s*\w"),
    ("Other named phone", r"\b(?:htc\s+(?:one|desire)|sony\s+ericsson\s+[kw]\d+|google\s+nexus\s*\d|blackview\s+(?:bv|a)\d+)\b"),
    ("Generic phone", r"^\s*(?:['’]?phone|telephone|tel[eé]fono|telefon|g\.?s\.?m\.?|cell-phone|mobile phone|mobile with dolby app)\s*\.?$"),
]
DEVICE_RULES = [(family, re.compile(pattern, re.I)) for family, pattern in EXPLICIT_PHONES]


@lru_cache(maxsize=16384)
def classify_extra(value):
    device, _, mic = value.partition("|")
    device, mic = device.strip(), mic.strip()
    if not device or NON_PHONE.search(device) or OTHER_RECORDER.search(device):
        return device or None, mic or None, None
    family = next((name for name, rule in DEVICE_RULES if rule.search(device)), None)
    return device, mic or None, family


def excluded_ids():
    ids, _ = historical_ids()
    for catalogue in ("corpus10k_xc_catalogue.jsonl.gz", "corpus10k_xc_remarks.jsonl.gz"):
        with gzip.open(HERE / catalogue, "rt", encoding="utf-8") as source:
            ids.update(int(json.loads(line)["id"][2:]) for line in source)
    return ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=WORK / "naturalis.dwca.zip")
    parser.add_argument("--output", type=Path, default=HERE / "corpus10k_xc_device_extra.jsonl.gz")
    args = parser.parse_args()
    count = Counter()
    with zipfile.ZipFile(args.archive) as source:
        media = media_candidates(source, set(), excluded_ids(), count, classifier=classify_extra)
        timed = {row["id"]: annotations(row, count) for row in archive_rows(source, "Occurrence.txt")
                 if row["id"] in media and row["dynamicProperties"]}
        rows = sorted(manifest_rows(source, timed, media, count), key=lambda row: int(row["id"][2:]))
    temporary = args.output.with_suffix(".part")
    with temporary.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
        for row in rows:
            zipped.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    temporary.replace(args.output)
    with args.output.open("rb") as manifest, args.archive.open("rb") as source:
        digest = hashlib.file_digest(manifest, "sha256").hexdigest()
        source_digest = hashlib.file_digest(source, "sha256").hexdigest()
    summary = {"manifest": args.output.name, "manifest_sha256": digest, "archive_sha256": source_digest,
               "archive_counts": dict(count), **summarize_rows(rows)}
    serialized = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    args.output.with_name("corpus10k_xc_device_extra_summary.json").write_text(serialized, encoding="utf-8")
    print(serialized, end="")


if __name__ == "__main__":
    main()
