"""Score the sealed frame predictions after the complete roster has been scanned."""
import math
from pathlib import Path

import numpy as np
from scipy.special import expit

from acoustic_map_refs import species
from segmented_panel import HERE, digest, read, write

LOCK = HERE/"drasdic-lock.json"
CACHE = HERE.parents[1]/"verification-work/drasdic-39"


def runs(mask):
    indices = np.flatnonzero(np.diff(np.r_[False,mask,False]))
    return list(zip(indices[::2].tolist(),indices[1::2].tolist(),strict=True))


def detect(raw, duration):
    # Match the release's gap and minimum-length rules, including runs touching either edge.
    # The upstream delete_short can reference an undefined start or drop the last open run.
    hole = int(min(duration*.5,1)*16000//320)
    minlen = int(min(duration*.5,.5)*16000//320)
    keep = raw.copy()
    for a,b in runs(~raw):
        if a and b<len(raw) and b-a<hole:
            keep[a:b] = True
    for a,b in runs(keep):
        if b-a < minlen:
            keep[a:b] = False
    return keep


def count_windows(wins):
    return sum(len(x-y) for x,y in zip(wins,[set(),*wins[:-1]],strict=True))


def evaluate():
    lock = read(LOCK)
    path = CACHE/digest(LOCK)[:20]
    names = lock["names"]
    mindurs = [min((b-a)/16000 for r in lock["examples"] if r["name"]==name for a,b in r["positive_samples"])
               for name in names]
    assert len(list(path.glob("out-*.npz")))==len(lock["test"])==439
    historical = read(HERE/"segmented-historical.json")
    positive = {r["id"]:r for r in historical["positive"]}
    negatives = {r["id"]:r for r in historical["negative"]}
    pos,neg,archive = [],[],[]
    precise = windows = 0
    for id_,sha in lock["test"].items():
        with np.load(path/("out-"+id_+".npz")) as f:
            assert str(f["sha"])==sha
            scores = f["logits"]
            seconds = float(f["seconds"])
            precise += int(f["precise"])
            windows += int(f["windows"])
        times = (.5+np.arange(scores.shape[1]))/50
        assert times[-1] < seconds and seconds-times[-1] <= .021 and np.isfinite(scores).all()
        active = scores>=0
        kept = np.stack([detect(raw,md) for raw,md in zip(active,mindurs,strict=True)])
        cells = [set() for _ in range(math.ceil(seconds/5))]
        events = []
        for i,name in enumerate(names):
            for a,b in runs(kept[i]):
                peak = a+int(scores[i,a:b].argmax())
                evidence = runs(active[i,a:b])
                events.append(dict(name=name,start_frame=a,end_frame=b,peak_frame=peak,
                                   probability=float(expit(scores[i,peak])),
                                   raw_frames=[[a+x,a+y] for x,y in evidence]))
                for j in np.unique((times[a:b]//5).astype(int)):
                    cells[j].add(name)
        raw_events = {name:runs(raw) for name,raw in zip(names,active,strict=True) if raw.any()}
        archive.append(dict(id=id_,sha=sha,seconds=seconds,events=events,raw=raw_events))
        if id_ in positive:
            old = positive[id_]
            name = old["secondary"]
            idx = names.index(name)
            a,b = old["overlap"]
            observed = (times>=a)&(times<b)
            raw = active[idx]&observed
            valid = observed&active[idx]&kept[idx]
            best = np.flatnonzero(observed)[scores[idx,observed].argmax()]
            ev = [e for e in events if e["name"]==name]
            hw = old["historical"]
            pos.append(dict(id=id_,name=name,overlap=[a,b],birdnet=hw["branches"]["birdnet"]["second"],
                            detected=bool(valid.any()),raw=bool(raw.any()),file_detected=bool(ev),
                            window=bool(np.any(kept[idx]&active[idx]&(times>=hw["start"])&(times<hw["end"]))),
                            peak_in_overlap=any(a<=times[e["peak_frame"]]<b for e in ev),
                            highest_inside=float(expit(scores[idx,best])),highest_time=float(times[best]),
                            confirmed_frames=np.flatnonzero(valid).tolist(),target_events=ev))
        else:
            old = negatives[id_]
            assert abs(seconds-old["seconds"]) < .0001 and sha == old["sha256"]
            base = [{species(s) for s in w["branches"]["birdnet"]["active"]} for w in old["windows"]]
            assert len(base)==len(cells) and old["birdnet"]==count_windows(base)
            raw_cells = [set() for _ in cells]
            for name,spans in raw_events.items():
                for a,b in spans:
                    for j in range(a//250,(b-1)//250+1):
                        raw_cells[j].add(name)
            neg.append(dict(id=id_,seconds=seconds,birdnet=count_windows(base),drasdic=count_windows(cells),
                            unfiltered=count_windows(raw_cells),
                            birdnet_25=count_windows([b & set(names) for b in base]),
                            union=count_windows([b|c for b,c in zip(base,cells,strict=True)])))
    assert len(pos)==39 and len(neg)==400 and sum(r["birdnet"] for r in pos)==30
    assert sum(r["birdnet"] for r in neg)==96
    summary = dict(gained=[r["id"] for r in pos if r["detected"] and not r["birdnet"]],
                   lost=[r["id"] for r in pos if r["birdnet"] and not r["detected"]],
                   detected=sum(r["detected"] for r in pos),window=sum(r["window"] for r in pos),
                   raw=sum(r["raw"] for r in pos),file=sum(r["file_detected"] for r in pos),
                   minutes=sum(r["seconds"] for r in neg)/60,windows=windows,precise_pairs=precise,
                   false={m:dict(events=sum(r[m] for r in neg),files=sum(r[m]>0 for r in neg))
                          for m in ("drasdic","birdnet","birdnet_25","union","unfiltered")})
    output = HERE/"drasdic-events.json.gz"
    write(output,dict(lock=digest(LOCK),frame_seconds=.02,recordings=archive))
    write(HERE/"drasdic-results.json",dict(summary=summary,positive=pos,negative=neg,
                                           events_sha256=digest(output),gpu_checks=read(path/"checks.json")))
    print(summary)


if __name__=="__main__":
    evaluate()
