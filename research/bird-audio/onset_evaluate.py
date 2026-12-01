"""One-pass, annotation-blind recognition on complete phone recordings."""
import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from scipy.special import expit
import soundfile as sf
from evaluate import mono
from head_evaluate import HERE, compare, dump, now, sha
from head_features import (BirdnetFeatures, INPUTS, SPECTRAL_NAMES, TEMPORAL_NAMES,
                           canonical, windows_for_audio)
from head_train import OPERATING_LOGIT, iter_logits, load_weights
from onset_fit import REPORT, WEIGHTS
from onset_panel import MANIFEST

LOCK=HERE/"onset_test_lock.json"
LOG=HERE/"onset_predictions.jsonl.gz"
RESULT=HERE/"onset_results.json"
BASE="birdnet"
METRICS=("focal","second","pair","fp","seconds","focal_n","second_n","pair_n")

def locked_digest(path):
    if path.suffix==".jsonl":
        return hashlib.sha256(path.read_bytes().replace(b"\r\n",b"\n")).hexdigest()
    return sha(path)


def inventory(work, sources):
    seen=set()
    for s in sources:
        path=(work/s["audio"]).resolve()
        if not path.is_relative_to(work.resolve()) or sha(path)!=s["sha256"] or s["sha256"] in seen:
            raise ValueError(f"Unverified or repeated input {s['id']}")
        seen.add(s["sha256"])
        if sf.info(path).frames<=0:
            raise ValueError(f"Empty recording {s['id']}")


def freeze(work):
    m=json.loads(MANIFEST.read_text(encoding="utf-8"))
    development=json.loads(REPORT.read_text(encoding="utf-8"))
    if development["weights_sha256"]!=sha(WEIGHTS) or development["test_manifest_sha256"]!=sha(MANIFEST):
        raise ValueError("Mismatched fitted weights or development partition")
    inventory(work,m["sources"])
    files=[MANIFEST,WEIGHTS,REPORT,HERE/"onset_catalogue.jsonl",HERE/"onset_design.md",HERE/"head_features.py",HERE/"head_train.py",
           HERE/"evaluate.py",HERE/"head_evaluate.py",HERE/"evaluation-names.json",HERE/"inputs.json"]
    files.extend(HERE.glob("onset*.py"))
    files.extend(p for p in HERE.glob("onset*.json") if p not in (LOCK,RESULT) and p not in files)
    w=load_weights(WEIGHTS)
    lock=dict(timestamp=now(),files={p.name:locked_digest(p) for p in sorted(set(files))},
              branches=[BASE,*w["variants"].tolist()],candidate=str(w["selected"]),
              recordings=len(m["sources"]),independent_inference_fields=["audio","id","sha256"])
    with LOCK.open("x", encoding="utf-8") as file:
        json.dump(lock,file,indent=2)
        file.write("\n")


def recognize(net, weights, path):
    """This entry point has no access to species, locations, annotations or expected count."""
    data,sr=sf.read(path,dtype="float32",always_2d=True)
    samples=mono(data)
    windows=list(windows_for_audio(samples,sample_rate=sr,clip_id="input",group_id="input",split="test",
                                  domain="phone",starts=range(0,(len(samples)+sr-1)//sr,5)))
    birds=np.flatnonzero(net.taxonomy=="Aves")
    decisions=[]
    for begin in range(0,len(windows),8):
        batch=windows[begin:begin+8]
        features=net.infer(batch)
        features.update(labels_names=net.labels,taxonomy=net.taxonomy,schema_version=np.array(1),
                        model_sha256=INPUTS["bn3.onnx"]["sha256"],class_sha256=INPUTS["bn3.csv"]["sha256"],
                        acoustic_names=np.array(TEMPORAL_NAMES+SPECTRAL_NAMES),
                        acoustic_families=np.array(["temporal"]*len(TEMPORAL_NAMES)+["spectral"]*len(SPECTRAL_NAMES)))
        rows=[dict(start=float(w.start_sec),end=float(min(w.start_sec+5,len(samples)/sr)),branches={}) for w in batch]
        for name,logits in iter_logits(features,weights):
            for row,values in zip(rows,logits,strict=True):
                active=birds[values[birds]>=OPERATING_LOGIT]
                best=birds[np.argsort(-values[birds],kind="stable")[:5]]
                row["branches"][name]=dict(active=sorted(set(net.labels[active].tolist())),
                    top=[[str(net.labels[b]),round(float(expit(values[b])),6)] for b in best])
        decisions.extend(rows)
    return decisions


def hits(proposal_sets, grid, species, anchor, synonyms):
    if not species:
        return None
    name=canonical(synonyms.get(species,species))
    if anchor is None:
        return any(name in v for v in proposal_sets)
    ix=int(anchor//5)
    if ix>=len(grid) or not grid[ix]["start"]<=anchor<grid[ix]["end"]:
        raise ValueError(f"Annotation {anchor} outside its input grid")
    return name in proposal_sets[ix]


def measure(record, windows, name, synonyms):
    active=[set(w["branches"][name]["active"]) for w in windows]
    focal=hits(active,windows,record["focal"],record["first_anchor_s"],synonyms)
    second=hits(active,windows,record["second"],record["anchor_s"],synonyms)
    pair=focal is not None and second is not None
    result=dict(focal=int(bool(focal)),second=int(bool(second)),pair=int(bool(focal and second)),
                focal_n=int(focal is not None),second_n=int(second is not None),pair_n=int(pair),fp=0,seconds=0.0)
    if "negative_phone" in record["panels"]:
        previous=set()
        for w,labels in zip(windows,active,strict=True):
            result["fp"]+=len(labels-previous)
            result["seconds"]+=w["end"]-w["start"]
            previous=labels
    return result


def sum_metrics(rows):
    return {k:sum(r[k] for r in rows) for k in METRICS}


def aggregate(predictions, manifest, branches):
    probes={r["source_id"]:r for r in manifest["records"]}
    if len(probes)!=len(manifest["records"]):
        raise ValueError("Multiple primary references for the same recording")
    sources={s["id"]:s for s in manifest["sources"]}
    by_panel=defaultdict(list)
    for output in predictions:
        sid=output["id"]
        row=probes[sid]
        computed={name:measure(row,output["windows"],name,manifest["synonyms"]) for name in branches}
        for panel in row["panels"]:
            by_panel[panel].append((sources[sid]["group"],computed))
    if len(predictions)!=len(probes) or set(o["id"] for o in predictions)!=set(probes):
        raise ValueError("Missing or repeated audio decision")
    report={}
    for name,pairs in sorted(by_panel.items()):
        by_group=defaultdict(list)
        for group,computed in pairs:
            by_group[group].append(computed)
        sums={v:{g:sum_metrics([r[v] for r in part]) for g,part in by_group.items()} for v in branches}
        panel=dict(records=len(pairs),groups=len(by_group),metrics={v:sum_metrics(list(sums[v].values())) for v in branches},
                   delta={},discordance={})
        for v in branches[1:]:
            panel["delta"][v]=compare(list(by_group),sums[v],sums[BASE])
            if len(by_group)<2:
                for estimate in panel["delta"][v].values():
                    estimate["ci95"]=None
            panel["discordance"][v]={k:dict(gained=sum(r[v][k]>r[BASE][k] for _,r in pairs),
                lost=sum(r[v][k]<r[BASE][k] for _,r in pairs)) for k in ("second","focal","pair")}
        report[name]=panel
    return report


def load_log():
    with gzip.open(LOG,"rt",encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def evaluate(work, models):
    lock=json.loads(LOCK.read_text(encoding="utf-8"))
    if any(locked_digest(HERE/file)!=digest for file,digest in lock["files"].items()):
        raise ValueError("Inputs changed after freeze")
    manifest=json.loads(MANIFEST.read_text(encoding="utf-8"))
    inventory(work,manifest["sources"])
    if RESULT.exists():
        raise FileExistsError("Use replay for this benchmark")
    net=BirdnetFeatures(models)
    w=load_weights(WEIGHTS)
    marker=work/"onset-opened.json"
    if marker.exists():
        if json.loads(marker.read_text(encoding="utf-8"))["lock_sha256"]!=sha(LOCK):
            raise ValueError("Cannot resume a run with different inputs")
    else:
        with marker.open("x",encoding="utf-8") as handle:
            json.dump(dict(started=now(),lock_sha256=sha(LOCK)),handle)
    cache=work/"onset-decisions"/sha(LOCK)
    cache.mkdir(parents=True,exist_ok=True)
    for i,s in enumerate(manifest["sources"],1):
        out=cache/(s["sha256"]+".json")
        if not out.exists():
            windows=recognize(net,w,work/s["audio"])
            tmp=out.with_suffix(".partial")
            tmp.write_text(json.dumps(dict(id=s["id"],windows=windows),separators=(",",":")),encoding="utf-8")
            os.replace(tmp,out)
        if i%50==0:
            print(i,"/",len(manifest["sources"]),"recordings processed",flush=True)
    partial=LOG.with_suffix(".partial")
    if not LOG.exists():
        with partial.open("wb") as file, gzip.GzipFile(filename="",fileobj=file,mode="wb",mtime=0) as stream:
            for s in manifest["sources"]:
                stream.write((cache/(s["sha256"]+".json")).read_bytes()+b"\n")
        os.replace(partial,LOG)
    dump(RESULT,dict(finished=now(),sha256=sha(LOG),lock_sha256=sha(LOCK),
                     panels=aggregate(load_log(),manifest,lock["branches"])))


def replay():
    lock=json.loads(LOCK.read_text(encoding="utf-8"))
    r=json.loads(RESULT.read_text(encoding="utf-8"))
    if sha(LOCK)!=r["lock_sha256"] or sha(LOG)!=r["sha256"] or sha(MANIFEST)!=lock["files"][MANIFEST.name]:
        raise ValueError("Test evidence changed")
    rows=load_log()
    if aggregate(rows,json.loads(MANIFEST.read_text(encoding="utf-8")),lock["branches"])!=r["panels"]:
        raise ValueError("Replay mismatch")
    print("Verified",len(rows),"recordings and",len(lock["branches"]),"branches")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cmd=cli.add_subparsers(dest="action",required=True)
    cmd.add_parser("replay")
    cmd.add_parser("freeze").add_argument("work",type=Path)
    run=cmd.add_parser("evaluate")
    run.add_argument("work",type=Path)
    run.add_argument("models",type=Path)
    args=cli.parse_args()
    if args.action=="replay":
        replay()
    elif args.action=="freeze":
        freeze(args.work)
    else:
        evaluate(args.work,args.models)
