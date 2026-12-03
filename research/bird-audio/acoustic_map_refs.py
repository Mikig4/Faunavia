"""Select independent human-labelled references without reading test calls or their timings."""
import argparse
import base64
import csv
import hashlib
import json
import os
import sqlite3
import tarfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

from segmented_panel import HERE, ROOT, digest, norm, read, write

WORK = HERE.parents[1] / "verification-work" / "acoustic-maps"
PHONES = HERE.parents[1] / "verification-work" / "phone-audio"
SOURCES = HERE / "acoustic-map-references.json"
BANK = HERE / "acoustic-map-bank.npz"
ALIAS = {"Nannus troglodytes": "Troglodytes troglodytes", "Pseudoalcippe abyssinica": "Sylvia abyssinica",
         "Sphenocichla humei": "Stachyris humei", "Regulus ignicapillus": "Regulus ignicapilla"}


def species(name):
    binomial = " ".join(name.split()[:2])
    return ALIAS.get(binomial, binomial)


def order(value):
    return hashlib.sha256(("faunavia-maps-v1/" + value).encode()).hexdigest()


def select():
    # File-level labels define the pooled, closed vocabulary. Nothing links candidates to individual queries.
    phones = read(HERE / "phone-xc.json")
    targets = {species(r[k]) for r in phones for k in ("focal", "secondary") if r.get(k)}
    targets.update(species(r["species"]) for r in read(HERE / "target-references.json"))
    excluded = {r["id"] for r in phones}
    authors = {norm(r["author"]) for r in phones}
    by_id = defaultdict(list)
    with (PHONES / "ceb-xc.csv").open(encoding="utf-8-sig", newline="") as stream:
        for r in csv.DictReader(stream):
            if r["label_status"] == "valid":
                by_id[r["xc_id"]].append(r)
    candidates = defaultdict(list)
    for xc, rows in by_id.items():
        r = rows[0]
        name = species(r["xc_original_scientific_name"])
        if name not in targets or any(species(a["scientific_name"]) != name for a in rows):
            continue
        boxes = [[float(a[k]) for k in ("start_time", "end_time", "low_freq", "high_freq")]
                 for a in rows if float(a["end_time"]) - float(a["start_time"]) >= .10]
        if boxes:
            candidates[name].append(dict(id="XC"+xc, species=name, author=r["xc_recordist"], license=r["license"],
                                         url=r["xc_url"], member=r["filepath"], boxes=boxes, source="CEB-XC"))
    db_file = ROOT / "fonti/xc-tutti.sqlite"
    chosen = []
    with sqlite3.connect(db_file.as_uri()+"?mode=ro", uri=True) as db:
        for name in sorted(targets, key=lambda x: (x != "Periparus ater", x)):
            known = set()
            options = candidates[name]
            for (payload,) in db.execute("SELECT payload FROM eligible WHERE species=? AND has_background=0", (name,)):
                r = json.loads(payload)
                if (r["quality"] not in ("4", "5") or not 2 <= (r["reference_duration_s"] or 0) <= 90
                        or r["listed_size"] > 8000000 or r["playback_used"] == "yes"):
                    continue
                options.append(dict(id=r["id"], species=name, author=r["recordist"], license=r["audio_license"],
                                    url=r["observation_url"], date=r["date"], mirror=r["mirror_url"],
                                    md5=r["listed_md5"], bytes=r["listed_size"], local=r["local_audio"],
                                    source="XC-focal", boxes=[]))
            for ref in sorted(options, key=lambda x: (not x["boxes"], order(x["id"]))):
                author = norm(ref["author"])
                if not author or author in authors or author in known or ref["id"] in excluded:
                    continue
                known.add(author)
                chosen.append(ref)
                if len(known) == 3:
                    break
    print("Selected", len(chosen), "references for", len({r["species"] for r in chosen}), "species.",
          "Unsupported:", sorted(targets - {r["species"] for r in chosen}), flush=True)
    return dict(vocabulary=sorted(targets), refs=chosen)


def media_path(r):
    return WORK / (r["id"] + ".audio")


def fetch(r):
    dest = media_path(r)
    local = ROOT / r["local"]
    if local.is_file():
        raw = local.read_bytes()
    elif dest.is_file():
        raw = dest.read_bytes()
    else:
        with urlopen(r["mirror"], timeout=45) as response:
            raw = response.read(r["bytes"] + 1)
    if len(raw) != r["bytes"] or base64.b64encode(hashlib.md5(raw).digest()).decode() != r["md5"]:
        raise ValueError(f"Different source media for {r['id']}")
    if not dest.exists():
        dest.write_bytes(raw)
    r["sha256"] = hashlib.sha256(raw).hexdigest()


def prepare():
    WORK.mkdir(exist_ok=True, parents=True)
    data = select()
    ceb = {r["member"]: r for r in data["refs"] if r["source"] == "CEB-XC"}
    needed = {m: r for m, r in ceb.items() if not media_path(r).is_file()}
    if needed:
        with tarfile.open(PHONES / "verified-ceb.tar.gz", "r|gz") as archive:
            for item in archive:
                if item.name in needed:
                    media_path(needed[item.name]).write_bytes(archive.extractfile(item).read())
    for r in ceb.values():
        r["sha256"] = digest(media_path(r))
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(fetch, [r for r in data["refs"] if r["source"] == "XC-focal"]))
    write(SOURCES, data)
    print("Verified", len(data["refs"]), "originals", flush=True)


if __name__ == "__main__":
    prepare()
