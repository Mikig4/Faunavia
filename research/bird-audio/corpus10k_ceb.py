"""Retain every previously uncatalogued, strongly labelled focal recording from CEB v1.1."""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path
import tarfile
from zipfile import ZIP_STORED, ZipFile

from corpus10k_audio import HERE, inspect_audio, write_rows
from corpus10k_xc import historical_ids, is_scientific_name, overlap_seconds

DOI = "https://doi.org/10.5281/zenodo.21821133"
ASSETS = {"labels": "bed2e0268834cd46dfe8946df6b5ac2e", "audio": "15bea4f2496241a08a49aa392203b6c4"}


def build(labels, source, root):
    for kind, path in (("labels", labels), ("audio", source)):
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "md5").hexdigest() != ASSETS[kind]:
                raise ValueError(f"{kind} differs from the published Zenodo member")
    historical, _ = historical_ids()
    by_member = defaultdict(list)
    licenses = defaultdict(set)
    with labels.open(encoding="utf-8-sig", newline="") as stream:
        for r in csv.DictReader(stream):
            member = r["filepath"]
            if r["license"]:
                licenses[member].add(r["license"])
            if (r["label_status"] == "valid" and r["label_quality"] == "strong"
                    and int(r["xc_id"]) not in historical and is_scientific_name(r["scientific_name"])):
                by_member[member].append(r)
    root.mkdir(exist_ok=True, parents=True)
    rows = []
    seen_pcm = set()
    excluded = {}
    with tarfile.open(source, "r|gz") as archive, ZipFile(root / "ceb.partial", "w", ZIP_STORED) as target:
        for entry in archive:
            member = entry.name
            if member not in by_member:
                continue
            labels_for_member = by_member.pop(member)
            info = labels_for_member[0]
            sid = "XC" + info["xc_id"]
            if len(licenses[member]) != 1 or not info["xc_recordist"]:
                excluded[sid] = "missing or conflicting media attribution"
                continue
            raw = archive.extractfile(entry).read()
            local = root / "checking.flac"
            local.write_bytes(raw)
            try:
                proof = inspect_audio(local, None)
            finally:
                local.unlink(missing_ok=True)
            if proof["pcm_sha256"] in seen_pcm:
                excluded[sid] = "duplicate PCM"
                continue
            seen_pcm.add(proof["pcm_sha256"])
            boxes = []
            for label in labels_for_member:
                start = float(label["start_time"])
                end = float(label["end_time"])
                if 0 <= start < end <= proof["duration_s"] + 1 / proof["sample_rate"]:
                    boxes.append(dict(scientific_name=label["scientific_name"], start_time=start, end_time=end,
                                      low_hz=label["low_freq"], high_hz=label["high_freq"],
                                      vocalization_type=label["ebird#voc_type"]))
            if not boxes:
                excluded[sid] = "no valid interval within the distributed file"
                continue
            rows.append(dict(id=sid, original=info["xc_url"], recordist=info["xc_recordist"],
                             focal_species=info["xc_original_scientific_name"], audio_license=next(iter(licenses[member])),
                             source=DOI, archive_member=member, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                             species=sorted({b["scientific_name"] for b in boxes}), boxes=boxes,
                             max_overlap_s=overlap_seconds(boxes) or 0, **proof))
            target.writestr(member, raw)
        if by_member:
            raise ValueError("Missing annotated FLAC members in complete source")
        if len(rows) != len({r["id"] for r in rows}):
            raise ValueError("Duplicate original XC identifiers")
        rows.sort(key=lambda r: int(r["id"][2:]))
        manifest = HERE / "corpus10k_ceb.jsonl.gz"
        write_rows(manifest, rows)
        target.write(manifest, "manifest.jsonl.gz")
    with ZipFile(root / "ceb.partial") as check:
        if check.testzip() is not None or len(check.namelist()) != len(rows) + 1:
            raise ValueError("Archive verification failed")
    os.replace(root / "ceb.partial", root / "ceb.zip")
    stats = dict(recordings=len(rows), species=len({s for r in rows for s in r["species"]}),
                 multispecies=sum(len(r["species"]) > 1 for r in rows), overlaps=sum(r["max_overlap_s"] >= .1 for r in rows),
                 boxes=sum(len(r["boxes"]) for r in rows), seconds=sum(r["duration_s"] for r in rows),
                 bytes=sum(r["bytes"] for r in rows), source=DOI, exclusions=excluded)
    (HERE / "corpus10k_ceb_summary.json").write_text(json.dumps(stats, indent=2)+"\n", encoding="utf-8")
    print({k:v for k,v in stats.items() if k != "exclusions"}, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("labels", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    build(args.labels, args.archive, args.destination)
