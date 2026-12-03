"""Freeze source groups before cutting audio. No predictions are read here."""
import csv
import gzip
import hashlib
import json
import os
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from corpus10k_inventory import collect_entries, records
from corpus10k_xc import HISTORICAL_ID

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("FAUNAVIA_SEGMENT_DATA",
            Path(os.environ.get("LOCALAPPDATA",Path.home()/".local/share"))/"Faunavia/datasets/uccelli-10k"))
PANEL = HERE / "segmented-panel.json.gz"
SEED = "faunavia-segment-v1-20261202"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    with (gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz" else path.open(encoding="utf-8")) as stream:
        return json.load(stream)


def write(path, value):
    temp = path.with_suffix(".partial")
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    temp.write_bytes(gzip.compress(raw, mtime=0) if path.suffix == ".gz" else raw + b"\n")
    temp.replace(path)


def norm(value):
    return " ".join(re.sub(r"[^\w]+", " ", "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c))).split())


class Components:
    def __init__(self):
        self.parent = {}

    def find(self, key):
        self.parent.setdefault(key, key)
        while key != self.parent[key]:
            self.parent[key] = self.parent[self.parent[key]]
            key = self.parent[key]
        return key

    def link(self, keys):
        keys = sorted(set(k for k in keys if k))
        first = self.find(keys[0])
        for key in keys[1:]:
            self.parent[self.find(key)] = first
        return first


def historical_identifiers():
    ids, hashes, inat = set(), set(), set()
    paths = [p for p in HERE.iterdir() if p.suffix in {".json", ".jsonl"} and not p.name.startswith(("corpus10k", "segmented"))]
    paths += [p for p in (HERE.parents[1] / "verification-work/birdnet-finetune").glob("*.json") if "result" not in p.name]
    for path in paths:
        txt = path.read_text(encoding="utf-8-sig")
        ids.update("XC"+str(int(next(x for x in m.groups() if x))) for m in HISTORICAL_ID.finditer(txt))
        hashes.update(re.findall(r'"([0-9a-f]{64})"', txt))
        inat.update(re.findall(r'(?:inaturalist\.org/observations/|inat[:_-]|"observation_id"\s*:\s*"?)' + r'(\d{4,})', txt, flags=re.I))
    cache = HERE.parents[1] / "verification-work/phone-audio"
    ids.update(p.stem.split(".")[0] for p in cache.glob("XC*") if p.is_file())
    return ids | {"inat:"+x for x in inat}, hashes


def make_panel():
    if PANEL.exists():
        raise FileExistsError(PANEL)
    with gzip.open(HERE/"corpus10k_inventory.csv.gz","rt",encoding="utf-8-sig") as stream:
        frozen = {r["sha256"]:r for r in csv.DictReader(stream)}
    with gzip.open(HERE/"corpus10k_events.csv.gz","rt",encoding="utf-8-sig") as stream:
        old_events = defaultdict(list)
        for e in csv.DictReader(stream):
            old_events[(e["file"],e["member"])].append(e)
    audit = Counter()
    media = []
    base = ROOT/"verifiche/terzo-lotto/catalogo.jsonl.gz"
    for r in collect_entries(ROOT, base):
        if not (ROOT/r["file"]).is_file() or not r["sha256"] or not r["license"]:
            audit["not_materialized_or_unlicensed"] += 1
            continue
        prior = frozen.get(r["sha256"], {})
        group = prior.get("group") or r["group"] or r["author"]
        if r["parent"].startswith("XC"):
            group = "person/" + norm((group or "unknown XC").removeprefix("xeno-canto/"))
        elif r["source"].lower().startswith("inat"):
            group = "person/" + norm(group or "unknown iNaturalist")
        elif r["source"] == "plutof":
            group = "person/" + norm((group or "unknown Plutof").removeprefix("plutof/"))
        else:
            group = "site/" + norm(group or r["source"])
        events = []
        for e in (r["events"] or old_events[(r["file"],r["member"])]):
            if not e["species"] or e.get("source_confidence") == "tentative" or e["start_s"] in ("",None):
                continue
            t = float(e["start_s"])
            end = float(e["end_s"]) if e.get("end_s") not in (None,"") else t
            if 0 <= t <= end <= r["seconds"]+.02:
                events.append([t,end,e["species"],e["kind"]])
        if str(r.get("playback")).lower() in {"true","yes"} or str(r.get("identification_assisted")).lower() in {"true","yes"}:
            audit["declared_playback_or_assisted"] += 1
            continue
        media.append(dict(id=r["id"],parent=r["parent"],original=prior.get("original_group") or r["parent"],
                          file=r["file"],member=r["member"],sha=r["sha256"],pcm=prior.get("pcm_sha256") or r["pcm_sha256"],
                          group=group,source=r["source"],seconds=r["seconds"],phone=prior.get("phone")=="True" or r["phone"],
                          focal=r["focal_species"],labels=sorted(set(r["species"]) | ({r["focal_species"]} if r["focal_species"] else set())),
                          events=events,negative=False))
    for r in records(HERE/"corpus10k_noise_freefield.jsonl.gz"):
        assert r["annotation_value"] == "hasbird=0" and r["aves_presence"] == "absent_annotated" and r["freesound_contributor"]
        media.append(dict(id=r["id"],parent=r["id"],original=r["id"],file="negativi/freefield1010/"+r["audio"],
                          member="",sha=r["wav_sha256"],pcm=r["pcm_sha256"],group="freesound/"+norm(r["freesound_contributor"]),
                          source="freefield1010",seconds=r["seconds"],phone=False,focal=None,labels=[],events=[],negative=True))
    identity, groups = Components(), Components()
    for r in media:
        keys = ["id/"+r["id"],"id/"+r["original"],"id/"+r["parent"],"sha/"+r["sha"]]
        if r["pcm"]:
            keys.append("pcm/"+r["pcm"])
        identity.link(keys)
        groups.link(keys + ["group/"+r["group"]])
    old_ids, old_hashes = historical_identifiers()
    buckets = defaultdict(list)
    for r in media:
        buckets[identity.find("id/"+r["id"])].append(r)
    chosen = []
    authors = defaultdict(set)
    for r in media:
        authors[groups.find("id/"+r["id"])].add(r["group"])
    for variants in buckets.values():
        if any(old_ids.intersection([r["id"],r["original"],r["parent"]]) or old_hashes.intersection([r["sha"],r["pcm"]]) for r in variants):
            audit["historic_original"] += 1
            continue
        r = max(variants,key=lambda x:(len(x["events"]),len(x["labels"]),x["seconds"],x["id"]))
        group = min(authors[groups.find("id/"+r["id"])])
        r["group"] = group
        r["fold"] = int.from_bytes(hashlib.sha256((SEED+group).encode()).digest()[:8],"big") % 6
        audit["alternative_editions"] += len(variants)-1
        chosen.append(r)
    chosen.sort(key=lambda r:r["id"])
    assert len({r["id"] for r in chosen})==len(chosen)
    counts = {i:dict(Counter("negative" if r["negative"] else "positive" for r in chosen if r["fold"]==i)) for i in range(6)}
    write(PANEL,dict(seed=SEED,test_fold=5,rows=chosen,counts=counts,exclusions=audit))
    print(len(chosen),counts,audit,digest(PANEL),flush=True)


if __name__ == "__main__":
    make_panel()
