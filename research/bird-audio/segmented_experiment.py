"""Fit on five development folds, seal the decision, then run one paired holdout pass."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import torch
from threadpoolctl import threadpool_limits

from segmented_features import Extractor, FEATURE_INDEX, MODELS, VOCAB, WORK, cache_file, decode, freeze_development
from segmented_head import Development, EPOCHS, adjusted, first_overlap, fit, logits
from segmented_panel import HERE, PANEL, digest, read, write
from segmented_score import CONFIGS, FIELDS, score, selection, summarize

WEIGHTS=HERE/"segmented-head.npz"
LOCK=HERE/"segmented-lock.json"
CV=HERE/"segmented-cv.json.gz"
TEST=HERE/"segmented-test.json.gz"
SOURCES=("segmented_panel.py","segmented_features.py","segmented_accelerator.py","segmented_head.py","segmented_score.py","segmented_experiment.py","segmented_verify.py","TESTA-SEGMENTATA-PROTOCOLLO.md")


def fingerprint():
    return {f:digest(HERE/f) for f in (*SOURCES,PANEL.name,VOCAB.name,FEATURE_INDEX.name)}


def save_arrays(path,**values):
    tmp=path.with_suffix(".partial")
    with tmp.open("wb") as stream:
        np.savez_compressed(stream,**values)
    tmp.replace(path)


def cv_fit():
    if LOCK.exists():
        raise FileExistsError("Model and holdout are already sealed")
    panel=read(PANEL)
    dev=[r for r in panel["rows"] if r["fold"]!=5]
    missing=[r["id"] for r in dev if not cache_file(r).exists()]
    if missing:
        raise ValueError(f"{len(missing)} development originals still lack features, e.g. {missing[:3]}")
    vocab=read(VOCAB)
    assert vocab["panel_sha256"]==digest(PANEL)
    freeze_development(dev)
    state=fingerprint()
    directory=WORK/("cv-"+hashlib.sha256(json.dumps(state,sort_keys=True).encode()).hexdigest()[:16])
    directory.mkdir(parents=True,exist_ok=True)
    data=Development(dev,vocab)
    all_scores=np.zeros((len(EPOCHS),len(CONFIGS),len(dev),len(FIELDS)),float)
    train_groups={r["group"] for r in dev}
    assert train_groups.isdisjoint({r["group"] for r in panel["rows"] if r["fold"]==5})
    for fold in range(5):
        indexes=[i for i,r in enumerate(dev) if r["fold"]==fold]
        assert {dev[i]["group"] for i in indexes}.isdisjoint({r["group"] for r in dev if r["fold"]!=fold})
        path=directory/f"fold-{fold}.npz"
        if path.exists():
            with np.load(path) as old:
                a=old["scores"]
                assert old["indexes"].tolist()==indexes
        else:
            a=np.zeros((len(EPOCHS),len(CONFIGS),len(indexes),len(FIELDS)))
            def validate(epoch,w,bias,valid):
                for j,i in enumerate(indexes):
                    r=dev[i]
                    with np.load(cache_file(r)) as d:
                        correction=adjusted(d["prob"],d["emb"],w,bias,valid)
                        a[EPOCHS.index(epoch),:,j,:]=score(r,d,vocab,correction,valid)
            fit(data,fold,validate)
            save_arrays(path,scores=a,indexes=indexes)
        assert np.array_equal(a[0,0],a[1,0])
        for j,i in enumerate(indexes):
            all_scores[:,:,i]=a[:,:,j]
        print(f"fold {fold} scored {len(indexes)} held-out originals",flush=True)
    totals=all_scores.sum(axis=2)
    e,j=selection(totals)
    epoch=EPOCHS[e]
    scale,threshold=CONFIGS[j]
    grid=[dict(epoch=ep,scale=s,threshold=t,**summarize(totals[a,b])) for a,ep in enumerate(EPOCHS) for b,(s,t) in enumerate(CONFIGS)]
    fold_reports=[]
    for fold in range(5):
        mask=np.array([r["fold"]==fold for r in dev])
        fold_reports.append(dict(fold=fold,files=int(mask.sum()),groups=len({r["group"] for r in dev if r["fold"]==fold}),
                                 native=summarize(all_scores[e,0,mask].sum(axis=0)),head=summarize(all_scores[e,j,mask].sum(axis=0))))
    write(CV,dict(grid=grid,folds=fold_reports,selection=dict(epoch=epoch,scale=scale,threshold=threshold),
                  files=[dict(id=r["id"],fold=r["fold"],group=r["group"],
                              native=summarize(all_scores[e,0,i]),head=summarize(all_scores[e,j,i])) for i,r in enumerate(dev)]))
    def finish(ep,w,bias,valid):
        assert ep==epoch
        assert np.isfinite(w).all() and np.isfinite(bias).all() and np.any(w[valid]!=0)
        save_arrays(WEIGHTS,weight=w,bias=bias,valid=valid,adapt=vocab["adapt"],scale=scale,threshold=threshold,epoch=epoch)
    fit(data,None,finish,(epoch,))
    with np.load(WEIGHTS) as weights:
        fitted_classes=int(weights["valid"].sum())
    write(LOCK,dict(files=state|{CV.name:digest(CV),WEIGHTS.name:digest(WEIGHTS)},base_sha256=vocab["model_sha256"],
                    epoch=epoch,threshold=threshold,scale=scale,native_threshold=.25,validation_fold_count=5,
                    holdout_fold=5,development_originals=len(dev),development_windows=len(data.x),head_classes=fitted_classes))
    print("LOCKED",read(LOCK),flush=True)


def load_locked():
    lock=read(LOCK)
    for file,h in lock["files"].items():
        if digest(HERE/file)!=h:
            raise ValueError("Frozen experiment differs: "+file)
    if digest(MODELS/"bn3.onnx")!=lock["base_sha256"]:
        raise ValueError("Frozen backbone differs")
    with np.load(WEIGHTS) as weights:
        w={k:weights[k] for k in weights}
    vocab=read(VOCAB)
    assert w["adapt"].tolist()==vocab["adapt"]
    return lock,w,vocab


def paired_results(rows):
    base=np.array([[r["native"][k] for k in FIELDS] for r in rows])
    head=np.array([[r["head"][k] for k in FIELDS] for r in rows])
    outcome=dict(native=summarize(base.sum(0)),head=summarize(head.sum(0)))
    for gained,lost,i in (("overlap_rescued","overlap_lost",4),("new_false_files","cleared_false_files",7)):
        outcome[gained]=int(np.sum((base[:,i]==0)&(head[:,i]>0)))
        outcome[lost]=int(np.sum((base[:,i]>0)&(head[:,i]==0)))
    groups=sorted({r["group"] for r in rows})
    group_index={g:i for i,g in enumerate(groups)}
    by_group=np.zeros((len(groups),len(FIELDS)))
    np.add.at(by_group,[group_index[r["group"]] for r in rows],head-base)
    denominators=np.zeros_like(by_group)
    np.add.at(denominators,[group_index[r["group"]] for r in rows],base)
    rng=np.random.default_rng(128471)
    intervals={}
    for name,i,d,scale in (("overlap_pp",4,5,100),("other_pp",2,3,100),("false_per_min",6,9,60)):
        samples=[]
        for _ in range(20):
            ix=rng.integers(len(groups),size=(100,len(groups)))
            den=denominators[ix,d].sum(1)
            with np.errstate(divide="ignore",invalid="ignore"):
                samples.extend((scale*by_group[ix,i].sum(1)/den)[den>0])
        if samples:
            intervals[name]=np.quantile(samples,[.025,.975]).tolist()
    outcome["paired_group_bootstrap95"]=intervals
    return outcome


def active_decisions(data,w,delta,lock):
    """Keep window decisions for later auditing without reopening the recordings."""
    native=np.column_stack((data["active_w"],data["active_c"])).astype(np.int32)
    codes=w["adapt"][w["valid"]]
    keep=native[~np.isin(native[:,1],codes)]
    raw=data["prob"][:,:len(w["adapt"])][:,w["valid"]]
    mask=logits(raw)+lock["scale"]*delta[:,w["valid"]]>=logits(lock["threshold"])
    row,col=np.where(mask)
    new=np.column_stack((row,codes[col])).astype(np.int32)
    combined=np.vstack((keep,new))
    combined=combined[np.lexsort((combined[:,1],combined[:,0]))]
    return native.tolist(),combined.tolist()


def test_once():
    if TEST.exists():
        raise FileExistsError("The paired test has already been completed")
    lock,w,vocab=load_locked()
    digest_cache=digest(LOCK)
    rows=[r for r in read(PANEL)["rows"] if r["fold"]==5]
    journal=WORK/("test-"+digest(LOCK)[:20])
    journal.mkdir(parents=True,exist_ok=True)
    model=Extractor(vocab)
    out=[]
    for n,r in enumerate(rows,1):
        path=journal/(r["sha"]+".json")
        if path.exists():
            saved=read(path)
            assert saved["id"]==r["id"] and saved["lock"]==digest_cache
        else:
            wave=decode(r)
            # Exclusive claim prevents a second concurrent pass on the same recording.
            claim=path.with_suffix(".running")
            with claim.open("x") as stream:
                stream.write(r["id"])
            data=model.infer(r,wave)
            correction=adjusted(data["prob"],data["emb"],w["weight"],w["bias"],w["valid"])
            pair=score(r,data,vocab,correction,w["valid"],[(0,.25),(lock["scale"],lock["threshold"])])
            saved=dict(id=r["id"],sha=r["sha"],group=r["group"],source=r["source"],phone=r["phone"],negative=r["negative"],
                       windows=len(data["start"]),lock=digest_cache,native=summarize(pair[0]),head=summarize(pair[1]))
            saved["starts"]=data["start"].tolist()
            saved["native_active"],saved["head_active"]=active_decisions(data,w,correction,lock)
            ov=first_overlap(r["events"],vocab["names"])
            if ov:
                a,b,code=ov
                saved["overlap_reference"]=dict(start=a,end=b,species=next(e[2] for e in r["events"] if vocab["names"].get(e[2],e[2])==code))
            write(path,saved)
            claim.unlink()
        out.append(saved)
        if n%100==0 or n==len(rows):
            print(f"test {n}/{len(rows)} paired recordings",flush=True)
    domains={"all":out,"phone":[r for r in out if r["phone"]],"other_recorders":[r for r in out if not r["phone"] and not r["negative"]],
             "bird_absent":[r for r in out if r["negative"]]}
    write(TEST,dict(lock=digest_cache,summary={k:paired_results(v) for k,v in domains.items() if v},files=out))
    print(json.dumps(read(TEST)["summary"]["all"]),flush=True)


def predict(path):
    lock,w,vocab=load_locked()
    path=Path(path).resolve()
    row=dict(id=path.name,file=str(path),member="",sha=digest(path),seconds=None,labels=[],events=[])
    data=Extractor(vocab).infer(row)
    delta=adjusted(data["prob"],data["emb"],w["weight"],w["bias"],w["valid"])
    with (MODELS/"bn3.csv").open(encoding="utf-8-sig",newline="") as stream:
        by_id={int(r["ix"]):r["scientific_name"] for r in csv.DictReader(stream)}
    by_window=[set() for _ in data["start"]]
    _,head=active_decisions(data,w,delta,lock)
    for j,k in head:
        by_window[j].add(k)
    print(json.dumps([dict(start=float(t),end=min(float(t+5),float(data["seconds"])),species=[by_id[k] for k in sorted(b)])
                      for t,b in zip(data["start"],by_window,strict=True)],ensure_ascii=False))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task",choices=["cv","test","predict"])
    parser.add_argument("audio",nargs="?")
    args=parser.parse_args()
    torch.set_num_threads(3)
    with threadpool_limits(limits=3):
        if args.task=="cv":
            cv_fit()
        elif args.task=="test":
            test_once()
        else:
            predict(args.audio)
