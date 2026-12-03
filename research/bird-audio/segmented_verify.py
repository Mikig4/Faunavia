"""Recount the sealed holdout from saved decisions, without reading audio or invoking BirdNET."""
from collections import defaultdict
from pathlib import Path
import numpy as np

from segmented_panel import HERE, PANEL, digest, read


def overlap_target(row,names):
    intervals=[(a,b,names.get(s,s)) for a,b,s,k in row["events"] if k in {"interval","recordist_reported_interval"} and b>a]
    for onset in sorted({a for a,_,_ in intervals}):
        first=[(b,n) for a,b,n in intervals if a<onset and b>=onset+.1-1e-8]
        second=[(b,n) for a,b,n in intervals if a==onset and b>=onset+.1-1e-8]
        pairs=[(min(b,z)-onset,str(n),n) for b,n in second for z,m in first if n!=m]
        if pairs:
            length,_,code=min(pairs,key=lambda x:(-x[0],x[1]))
            return onset,onset+length,code
    return None


def verify():
    lock=read(HERE/"segmented-lock.json")
    assert all(digest(HERE/name)==h for name,h in lock["files"].items())
    panel=read(PANEL)["rows"]
    cv=read(HERE/"segmented-cv.json.gz")
    test=read(HERE/"segmented-test.json.gz")
    vocab=read(HERE/"segmented-vocabulary.json")
    dig=digest(HERE/"segmented-lock.json")
    assert test["lock"]==dig
    for key in ("id","sha","pcm","original","parent","group"):
        folds=defaultdict(set)
        for r in panel:
            if r[key]:
                folds[r[key]].add(r["fold"])
        assert all(len(f)==1 for f in folds.values()),key
    dev={r["id"]:r for r in panel if r["fold"]!=5}
    holdout={r["id"]:r for r in panel if r["fold"]==5}
    assert len(cv["files"])==len(dev) and {r["id"] for r in cv["files"]}==set(dev)
    assert len(test["files"])==len(holdout) and {r["id"] for r in test["files"]}==set(holdout)
    assert all(dev[r["id"]]["fold"]==r["fold"] for r in cv["files"])
    names=vocab["names"]
    counted=0
    for saved in test["files"]:
        r=holdout[saved["id"]]
        assert saved["sha"]==r["sha"] and saved["lock"]==dig and saved["group"]==r["group"]
        starts=np.asarray(saved["starts"])
        assert len(starts)==saved["windows"] and starts[0]==0 and np.all(np.diff(starts)>0)
        labels={e[2] for e in r["events"]}
        if r["source"]!="ceb-xc":
            labels.update(r["labels"])
        named={names.get(s,s) for s in labels}
        candidate=names.get(r["focal"],r["focal"])
        focal=candidate if candidate in named else None
        others=named-{focal} if focal is not None else set()
        overlap=overlap_target(r,names)
        for method in ("native","head"):
            result=saved[method]
            pairs=saved[method+"_active"]
            ws=[set() for _ in starts]
            for idx,code in pairs:
                ws[idx].add(code)
            assert sum(map(len,ws))==len(pairs)
            present=set.union(*ws)
            assert result["focal_n"]==int(focal is not None) and result["focal"]==int(focal in present)
            assert result["other_n"]==len(others) and result["other"]==len(others & present)
            assert result["overlap_n"]==int(overlap is not None)
            if overlap:
                a,b,c=overlap
                pick=min(range(len(ws)),key=lambda i:(-round(max(0,min(starts[i]+5,b)-max(starts[i],a)),8),abs(starts[i]+2.5-(a+b)/2)))
                assert result["overlap"]==int(c in ws[pick]),r["id"]
            else:
                assert not result["overlap"]
            false=sum(len(now-(ws[i-1] if i else set())) for i,now in enumerate(ws)) if r["negative"] else 0
            assert result["false_events"]==false and result["false_files"]==int(false>0)
            assert result["negative_n"]==int(r["negative"])
            counted+=1
    for method in ("native","head"):
        for key,value in test["summary"]["all"][method].items():
            assert abs(sum(r[method][key] for r in test["files"])-value)<1e-5
    print(f"{len(dev)} out-of-fold originals, {len(holdout)} unique holdout originals, {counted} model/recording outcomes independently verified.")


if __name__=="__main__":
    verify()
