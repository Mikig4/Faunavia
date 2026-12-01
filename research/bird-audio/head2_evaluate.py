"""Freeze and score the second benchmark. Replay uses only stored decisions."""
import argparse
from collections import defaultdict
from copy import deepcopy
import gzip
import json
import os
from pathlib import Path

from head_evaluate import (HERE, BirdnetFeatures, classify_file, collect, dump, frozen_order,
                           inventory, load_weights, now, sha, summarize)
from head2_focal import key
from head_features import canonical

LOCK = HERE / "head2-test-lock.json"
RESULT = HERE / "head2-test-results.json"
LOG = HERE / "head2-test-predictions.jsonl.gz"
WEIGHTS = HERE / "head2-weights.npz"
NIPS = HERE / "head2-nips.json"
HISTORICAL = ("head_features.py", "head_train.py", "head_evaluate.py", "evaluate.py",
              "head_holdout.py", "head_warblr.py", "head-weights.npz", "head-development-manifest.json",
              "head_holdout_dedup.py", "target-references.json",
              "head-holdout.json", "head-warblr.json", "evaluation-names.json","inputs.json")


def published_inputs(manifests):
    files = set(HERE / n for n in HISTORICAL)
    files.update(manifests)
    files.update(HERE.glob("head2*.py"))
    files.update(p for p in HERE.glob("head2*.json") if p not in (LOCK,RESULT))
    files.update([HERE/"head2-design.md", WEIGHTS])
    return {p.name:sha(p) for p in sorted(files)}


def separate(manifests):
    prior = collect([HERE/"head-holdout.json",HERE/"head-warblr.json"])
    hashes = {p["sha256"] for p in prior}
    old_ids = {p["id"].split("@")[0].lower() for p in prior}
    old_groups = {key(p["group"].removeprefix("xc/")) for p in prior}
    focal = json.loads((HERE/"head2-focal-manifest.json").read_text(encoding="utf-8"))
    for r in focal["recordings"]:
        old_ids.add(r["id"].lower())
        old_groups.add(key(r["author"]))
        hashes.add(r["sha256"])
    for path in manifests:
        rows = collect([path])
        for r in rows:
            if r["sha256"] in hashes or r["id"].lower().split("@")[0] in old_ids:
                raise ValueError(f"Test asset seen before: {r['id']}")
        source = json.loads(path.read_text(encoding="utf-8"))
        for s in source.get("sources", []):
            if s.get("author") and key(s["author"]) in old_groups:
                raise ValueError(f"Repeated test author: {s['id']}")


def tables(predictions, lock):
    rows = list(predictions)
    nips = json.loads(NIPS.read_text(encoding="utf-8"))
    rated = lock["phone_quality"]
    adapted = set(lock["adapted_species"])
    scope = set(nips["scoped_vocabulary"])
    eligible = {r["id"] for r in nips["records"] if r["scoped_evaluable"]}
    interference = {r["id"] for r in nips["records"] if r["interference"]}
    for r in predictions:
        if r["panel"] in ("xc_italy", "xc_intl") and r["scope"] == "file" and r["second"]:
            quality = rated.get(r["id"])
            if quality in ("A", "B", "C", "D", "E"):
                quality_band = "AB" if quality in ("A", "B") else "CDE"
                rows.append({**r, "panel": "phone_pairs_quality_" + quality_band})
            if canonical(r["second"]) in adapted:
                rows.append({**r, "panel": "phone_pairs_adapted_secondary"})
        if r["panel"] != "nips_field":
            continue
        if r["second"]:
            rows.append({**r,"panel":"nips_timed_pairs"})
            subset = "with" if r["id"] in interference else "without"
            rows.append({**r, "panel": f"nips_pairs_{subset}_tagged_interference"})
        if r["id"] in eligible:
            scoped = deepcopy(r)
            scoped.update(panel="nips_scoped_fp",exhaustive=True)
            for b in scoped["branches"].values():
                for window in b["windows"]:
                    window[2] = sorted(scope.intersection(window[2]))
            rows.append(scoped)
    return summarize(rows,lock)


def freeze(root, manifests):
    if LOCK.exists():
        raise FileExistsError("Second benchmark already frozen")
    rows = collect(manifests)
    separate(manifests)
    inventory(rows,root)
    weights = load_weights(WEIGHTS)
    phone_quality = {}
    for path in manifests:
        source = json.loads(path.read_text(encoding="utf-8"))
        phone_quality.update({s["id"]: s["source_quality"] for s in source.get("sources", [])
                              if s.get("panel") in ("xc_italy","xc_intl") and "source_quality" in s})
    lock = dict(frozen_utc=now(), inputs=published_inputs(manifests), selected=str(weights["selected"]),
                variants=["birdnet",*weights["variants"].tolist()], scope_count=len(rows),
                adapted_species=sorted(set(weights["labels_names"][weights["embedding__columns"]].tolist())),
                phone_quality=phone_quality,
                audio_files=len({r["audio"] for r in rows}), manifests=[p.name for p in manifests])
    with LOCK.open("x", encoding="utf-8") as file:
        json.dump(lock,file,indent=2)
        file.write("\n")


def evaluate(root, models, manifests):
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if published_inputs(manifests)!=lock["inputs"] or [p.name for p in manifests]!=lock["manifests"]:
        raise ValueError("Frozen experiment inputs differ")
    if LOG.exists() or RESULT.exists():
        raise FileExistsError("Replay the saved results")
    rows = collect(manifests)
    inventory(rows,root)
    net, weights = BirdnetFeatures(models), load_weights(WEIGHTS)
    with (root.parent/"head2-test-opened.json").open("x",encoding="utf-8") as marker:
        json.dump(dict(started=now(),lock=sha(LOCK)),marker)
    assets = defaultdict(list)
    for r in frozen_order(rows):
        assets[r["audio"]].append(r)
    path = LOG.with_suffix(".partial")
    with path.open("xb") as file, gzip.GzipFile(filename="",fileobj=file,mode="wb",mtime=0) as stream:
        for i,(name,records) in enumerate(assets.items(),1):
            for row in classify_file(net,weights,records,root/name):
                stream.write((json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n").encode())
            if i%100==0:
                print(f"{i}/{len(assets)} recordings scored", flush=True)
    os.replace(path,LOG)
    with gzip.open(LOG,"rt",encoding="utf-8") as stream:
        predictions=[json.loads(line) for line in stream]
    dump(RESULT,dict(finished=now(),lock_sha256=sha(LOCK),predictions_sha256=sha(LOG),
                     selected=lock["selected"],panels=tables(predictions,lock)))


def replay():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    if sha(LOCK)!=result["lock_sha256"] or sha(LOG)!=result["predictions_sha256"] or sha(NIPS)!=lock["inputs"][NIPS.name]:
        raise ValueError("Result files changed")
    with gzip.open(LOG,"rt",encoding="utf-8") as stream:
        rows=[json.loads(line) for line in stream]
    if tables(rows,lock)!=result["panels"] or len(rows)!=lock["scope_count"]:
        raise ValueError("Replay mismatch")
    print(f"Verified {len(rows)} test records and {len(lock['variants'])} branches.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    commands=cli.add_subparsers(dest="action",required=True)
    commands.add_parser("replay")
    for action in ("freeze","evaluate"):
        command=commands.add_parser(action)
        command.add_argument("root",type=Path)
        command.add_argument("models",type=Path)
        command.add_argument("manifests",type=Path,nargs="+")
    args=cli.parse_args()
    if args.action=="replay":
        replay()
    elif args.action=="freeze":
        freeze(args.root,args.manifests)
    else:
        evaluate(args.root,args.models,args.manifests)
