"""Add new time-annotated XC recordings from contributors already barred from the phone holdout."""
import argparse
import csv
import hashlib
import io
import json
import re
import tarfile
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

from evaluate import mono
from head_features import BirdnetFeatures, HERE, annotation_window, windows_for_audio, write_features

URL = "https://zenodo.org/records/21821133"
MANIFEST = HERE / "head2-focal-manifest.json"


def key(text):
    letters = unicodedata.normalize("NFKD", text).casefold()
    return " ".join("".join(c for c in letters if not unicodedata.combining(c)).split())


def items(node):
    if isinstance(node, dict):
        yield node
        node = node.values()
    elif not isinstance(node, list):
        return
    for child in node:
        yield from items(child)


def select(audio_table, original):
    holdout = json.loads((HERE / "head-holdout.json").read_text(encoding="utf-8"))
    old_authors = set()
    used = {s["id"].removeprefix("XC") for s in holdout["sources"]}
    for name in holdout["separation"]["historical_manifests"]:
        data = (HERE / name).read_text(encoding="utf-8")
        used.update(re.findall(r"(?:\bXC|xeno-canto\.org/)(\d{5,8})\b", data, re.I))
        for row in items(json.loads(data)):
            if "xc" in row:
                used.add(str(row["xc"]).removeprefix("XC"))
            for field in ("author", "recordist"):
                if isinstance(row.get(field), str):
                    old_authors.add(key(row[field]))
    old_authors -= {key(s.get("author", "")) for s in holdout["sources"]}
    with np.load(original, allow_pickle=False) as archive:
        previous = {key(g[3:]): (str(g), str(s)) for g, s in zip(archive["group_id"], archive["split"])
                    if g.startswith("XC/")}
    allowed = old_authors - {name for name, (_, s) in previous.items() if s != "train"}
    by_file = defaultdict(list)
    with audio_table.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["xc_id"] not in used and key(row["xc_recordist"]) in allowed:
                by_file[row["filepath"]].append(row)
    choices = []
    for member, annotations in by_file.items():
        good = [r for r in annotations if r["label_status"] == "valid" and r["label_quality"] == "strong"]
        if not good:
            continue
        r = good[0]
        events = [(float(e["start_time"]), float(e["end_time"]), e["scientific_name"]) for e in good]
        starts = set(int(a // 5) * 5 for a, b, species in events)
        def priority(t):
            positives, _, second = annotation_window(events, t, t + 5)
            return (-int(bool(second)), -len(positives), hashlib.sha256(f"{member}/{t}".encode()).digest())
        t = min(starts, key=priority)
        author = key(r["xc_recordist"])
        choices.append(dict(member=member, id="XC" + r["xc_id"], author=r["xc_recordist"],
                            group=previous.get(author, ("XC/" + author, "train"))[0], start=t,
                            license=r["license"], source=r["xc_url"], events=events))
    return choices


def build(args):
    choices = select(args.csv, args.original)
    selected = {c["member"]:c for c in choices}
    print(f"Selected {len(choices)} previously unused focal recordings", flush=True)
    net = BirdnetFeatures(args.models)
    def windows():
        with tarfile.open(args.archive, "r|gz") as archive:
            for entry in archive:
                record = selected.get(entry.name)
                if record is None:
                    continue
                raw = archive.extractfile(entry).read()
                record["sha256"] = hashlib.sha256(raw).hexdigest()
                samples, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
                start = min(record["start"], max(0, (len(samples) - 1) // sr // 5 * 5))
                record["start"] = start
                window = next(windows_for_audio(mono(samples), clip_id="XC/" + record["id"],
                    group_id=record["group"], split="train", domain="CEB-focal-new", sample_rate=sr,
                    events=record["events"], starts=[start], provenance={k:record[k] for k in ("id","license","source","sha256")}))
                if window.present and window.primary == "":
                    window.primary = window.present[0]
                yield window
    write_features(net, windows(), args.output)
    assert all("sha256" in c for c in choices)
    info = dict(source=URL, annotation_license="CC BY 4.0", captured="2026-12-01",
                table_sha256=hashlib.sha256(args.csv.read_bytes()).hexdigest(),
                rule="All eligible recordings, one positive window each. Prior contributors only, excluding old final-test and tune/calibration contributors. Positive labels only. Prefer a timed pair then more annotated species, deterministic tie break.",
                clips=len(choices), groups=len({c["group"] for c in choices}), recordings=choices)
    MANIFEST.write_text(json.dumps(info,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("csv","archive","original","models","output"):
        parser.add_argument(name, type=Path)
    build(parser.parse_args())
