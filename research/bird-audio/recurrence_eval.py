"""Calibrate the same-recording verifier and replay all paired comparisons."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

from mixit_phone_scores import panels
from observation_adding_pilot import RESEARCH, load_json

BASE = 0.25
GAINS = (0.05, 0.1, 0.2, 0.4, 0.8)
VARIANTS = ("seed", "match", "contrast")


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n", encoding="utf8")


def groups():
    result = panels()
    for r in load_json(RESEARCH/"recurrence-new-phones.json"):
        result.setdefault(r["panel"],[]).append(r)
    return result


def score(d, method, gain):
    p = d["p"]
    if method == "raw" or "seed" not in d:
        return p
    evidence = d["seed"]
    if method in ("match","contrast"):
        evidence *= max(0,(d["pos"]-0.4)/0.6)
    if method == "contrast":
        evidence *= min(1, max(0, (d["pos"]-d["neg"])/0.25))
    return p + gain * (1-p) * evidence


def windows(records, cache):
    rows = []
    for r in records:
        item = load_json(cache/(r["file"]+".json"))
        if r["sha256"] != item["sha256"] or len(item["rows"]) != len(r["windows"]):
            raise ValueError(f"Manifest mismatch for {r['file']}")
        for j, (truth, proposals) in enumerate(zip(r["windows"],item["rows"])):
            win = r.get("target_window",r.get("second",-5)//5)
            row = dict(file=r["file"], device=r["device"], j=j, truth=truth,
                       minute=sorted(set().union(*r["windows"])), scores=proposals)
            if j==win:
                row.update(second=r["secondary"], companion=r["companion"],
                           pair_type=r.get("pair_type","same_second"),
                           repeated=any(r["secondary"] in v for i,v in enumerate(r["windows"]) if i!=j))
            rows.append(row)
    return rows


def selected(row, method, gain, cutoff):
    return {n for n,d in row["scores"].items() if score(d,method,gain)>=cutoff}


def summary(rows, method, gain, threshold):
    counts=Counter(dict(windows=len(rows),pairs=0,second=0,both=0,tp=0,fp=0,absent_minute=0,
                        gained=0,lost=0,added_fp=0,dropped_fp=0))
    changed=[]
    propagated={}
    if method=="union":
        for r in rows:
            propagated.setdefault(r["file"],set()).update(selected(r,"raw",0,BASE))
    for r in rows:
        base=selected(r,"raw",0,BASE)
        pred=propagated[r["file"]] if method=="union" else selected(r,method,gain,threshold)
        counts["tp"]+=len(pred.intersection(r["truth"]))
        counts["fp"]+=len(pred.difference(r["truth"]))
        counts["absent_minute"]+=len(pred.difference(r["minute"]))
        counts["added_fp"]+=len((pred-base).difference(r["truth"]))
        counts["dropped_fp"]+=len((base-pred).difference(r["truth"]))
        if "second" in r:
            n=r["second"]
            hit,before=n in pred,n in base
            for key in (r["pair_type"], "repeated" if r["repeated"] else "isolated"):
                counts[key+"_pairs"]+=1
                counts[key+"_hits"]+=hit
            counts["pairs"]+=1
            counts["second"]+=hit
            counts["both"]+=hit and r["companion"] in pred
            counts["gained"]+=hit and not before
            counts["lost"]+=before and not hit
            if hit!=before:
                changed.append(dict(file=r["file"],start=5*r["j"],species=n,recovered=hit,
                                    evidence=r["scores"].get(n)))
    return {**counts,"changes":changed}


def calibrate(rows):
    budget=summary(rows,"raw",0,BASE)["fp"]
    lock={}
    for method in VARIANTS:
        options=[]
        for gain in GAINS:
            errors=sorted((score(d,method,gain) for r in rows for n,d in r["scores"].items() if n not in r["truth"]),
                          reverse=True)
            threshold=max(BASE,math.nextafter(errors[budget],math.inf)) if len(errors)>budget else BASE
            m=summary(rows,method,gain,threshold)
            options.append(dict(gain=gain,threshold=threshold,second=m["second"],both=m["both"],fp=m["fp"]))
        best=min(options,key=lambda o:(-o["second"],o["fp"],o["gain"]))
        lock[method]=dict(best=best,grid=options)
    return dict(raw_threshold=BASE,budget=budget,primary="contrast",methods=lock)


def settings(lock):
    methods={"raw":("raw",0,BASE),"union":("union",0,BASE)}
    for method,m in lock["methods"].items():
        best=m["best"]
        methods[method]=(method,best["gain"],best["threshold"])
    return methods


def italian(records, cache, methods):
    by_method={}
    for name,params in methods.items():
        if name=="union":
            continue
        out=Counter(files=len(records),second=0,both=0,background_window_suggestions=0)
        for r in records:
            item=load_json(cache/(r["file"]+".json"))
            if item["sha256"]!=r["sha256"]:
                raise ValueError(r["file"])
            decisions=[selected({"scores":s},*params) for s in item["rows"]]
            found=set().union(*decisions)
            out["second"]+=r["secondary"] in found
            out["both"]+={r["secondary"],r["companion"]}<=found
            out["background_window_suggestions"]+=sum(r["secondary"] in f for f in decisions)
        by_method[name]=dict(out)
    return by_method


def device_intervals(rows, contrast):
    import numpy as np
    # Paired resampling keeps every minute from the same physical recorder together.
    grouped=defaultdict(list)
    for r in rows:
        grouped[r["device"]].append(r)
    deltas=[]
    for device,items in sorted(grouped.items()):
        a=summary(items,"raw",0,BASE)
        b=summary(items,*contrast)
        deltas.append([b["second"]-a["second"],a["pairs"],b["fp"]-a["fp"],len(items)/12])
    values=np.asarray(deltas)
    draw=np.random.default_rng(27118).integers(len(values),size=(5000,len(values)))
    sample=values[draw].sum(axis=1)
    valid=sample[:,1]>0
    recall=100*sample[valid,0]/sample[valid,1]
    return dict(devices=len(values),draws=len(sample),draws_with_pairs=int(valid.sum()),
                delta_recall_points_95=np.percentile(recall,[2.5,97.5]).tolist(),
                delta_unmatched_per_minute_95=np.percentile(sample[:,2]/sample[:,3],[2.5,97.5]).tolist())


def evaluate(cache, lock):
    data=groups()
    cal=windows(data["cal"],cache)
    if calibrate(cal)!=lock:
        raise ValueError("Frozen calibration mismatch")
    methods=settings(lock)
    report={}
    for group,recs in data.items():
        if group=="italy":
            report[group]=italian(recs,cache,methods)
            continue
        rows=windows(recs,cache)
        report[group]={k:summary(rows,*params) for k,params in methods.items()}
        if group in ("test","extra_unseen","new_sessions"):
            report[group]["uncertainty"]=device_intervals(rows,methods["contrast"])
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage",choices=["cal","test","replay"])
    ap.add_argument("output",type=Path)
    ap.add_argument("--cache",type=Path)
    args=ap.parse_args()
    locked=args.output/"recurrence-calibration.json"
    results=args.output/"recurrence-results.json"
    evidence=args.output/"recurrence-scores.jsonl"
    if args.stage=="replay":
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)
            for line in evidence.read_text(encoding="utf8").splitlines():
                item=json.loads(line)
                filename=Path(item["file"]).name
                dest=cache/(filename+".json")
                if filename!=item["file"] or dest.exists():
                    raise ValueError("Invalid or duplicate evidence filename")
                dest.write_text(line,encoding="utf8")
            if evaluate(cache,load_json(locked))!=load_json(results):
                raise ValueError("Archived results differ")
        print("Calibration and test reproduced.")
    elif args.stage=="cal":
        lock=calibrate(windows(panels()["cal"],args.cache))
        save(locked,lock)
        print(json.dumps({k:v["best"] for k,v in lock["methods"].items()}))
    else:
        save(results,evaluate(args.cache,load_json(locked)))
        with evidence.open("w",encoding="utf8") as out:
            for recs in groups().values():
                for r in recs:
                    out.write((args.cache/(r["file"]+".json")).read_text(encoding="utf8").strip()+"\n")


if __name__=="__main__":
    main()
