"""Fit a global BirdNET residual with class-specific phone hard negatives."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from head2_focal import key
from head_evaluate import HERE, dump, sha
from head_features import save_arrays
from head_train import (ARTIFACT_FIELDS, OPERATING_LOGIT, THRESHOLD, design_matrix,
                        load_data, train_columns, validate_data)

STATIC = {"labels_names","taxonomy","acoustic_names","acoustic_families",*ARTIFACT_FIELDS}
FIELDS = ("labels","logits","embeddings","acoustic","split","domain","group_id","clip_id",
          "start_sec","end_sec","secondary","primary","pair_id","weak","overlap")
WEIGHTS = HERE/"onset_weights.npz"
REPORT = HERE/"onset_development.json"
OPTIONS = [(0.0,0.0),(0.5,0.0),(0.5,-0.15),(1.0,0.0),(1.0,-0.15)]


def group_name(value):
    parts=[]
    for donor in str(value).split("+"):
        domain, sep, owner=key(donor).partition("/")
        parts.append(domain+sep+" ".join(re.findall(r"[^\W_]+",owner)))
    return "+".join(sorted(parts))


def load_components(paths, held, reassigned):
    blocks, summary = [], []
    locked = json.loads((HERE/"head2-development-results.json").read_text(encoding="utf-8"))
    if sha(paths[0]) != locked["expanded"]["merged_sha256"]:
        raise ValueError("Unexpected historical development features")
    for i,path in enumerate(paths):
        data = load_data(path)
        groups = np.array([group_name(g) for g in data["group_id"]])
        blocked = set(held)
        if i==0:
            blocked.update(reassigned)
        keep = np.array([not blocked.intersection(group.split("+")) for group in groups])
        if i==0:
            keep &= data["domain"]!="synthetic"
        blocks.append({**{k:data[k][keep] for k in FIELDS},**{k:data[k] for k in STATIC}})
        blocks[-1]["group_id"] = groups[keep]
        summary.append(dict(file=path.name,sha256=sha(path),kept=int(keep.sum()),excluded=int((~keep).sum()),
                            excluded_groups=sorted(set(groups[~keep]))))
    for field in STATIC:
        if any(not np.array_equal(b[field],blocks[0][field]) for b in blocks[1:]):
            raise ValueError("Mismatched feature space "+field)
    combined={**{k:blocks[0][k] for k in STATIC},**{k:np.concatenate([b[k] for b in blocks]) for k in FIELDS}}
    validate_data(combined)
    if any(held.intersection(group.split("+")) for group in combined["group_id"]):
        raise ValueError("Held-out group in development")
    return combined,summary


def fit_class(x, native, target, weights):
    weights = weights/weights.sum()
    def objective(beta):
        z=native+x@beta
        loss=weights @ (np.logaddexp(0,z)-target*z) + 0.5*(beta @ beta)
        return loss, x.T @ ((expit(z)-target)*weights) + beta
    result=minimize(objective,np.zeros(x.shape[1]),method="L-BFGS-B",jac=True)
    if not result.success:
        raise RuntimeError(result.message)
    return result.x


def negative_runs(data, active, tagged):
    indices=np.flatnonzero(active & tagged)
    order=indices[np.lexsort((data["start_sec"][indices],data["clip_id"][indices]))]
    last_clip,last_end=None,-1
    count=0
    for i in order:
        clip,start,end=data["clip_id"][i],data["start_sec"][i],data["end_sec"][i]
        count += int(clip!=last_clip or start>last_end+0.002)
        last_end=end
        last_clip=clip
    return count


def measures(data, rows, col, scores, negative_phones):
    active=(scores>=OPERATING_LOGIT) & rows
    y=data["labels"][:,col]
    return (int(np.sum(active & (data["secondary"]==col) & (y==1))),
            int(np.sum(active & (data["primary"]==col) & (y==1))),
            int(np.sum(active & (y==1))),int(np.sum(active & (y==0))),
            negative_runs(data,active,negative_phones & (y==0)))


def safe(m,ref):
    return all(x>=y for x,y in zip(m[:3],ref[:3])) and all(x<=y for x,y in zip(m[3:],ref[3:]))


def rank(m):
    return m[0],m[2],-m[4],-m[3],m[1]


def fit(paths, test_manifest, work):
    test=json.loads(test_manifest.read_text(encoding="utf-8"))
    held={group_name(g) for g in test["excluded_development_groups"]}
    reassigned={group_name(g) for g in test.get("reassigned_prior_groups",[])}
    data, inputs=load_components(paths,held,reassigned)
    training=np.flatnonzero(data["split"]=="train")
    columns=train_columns(data,training)
    empty=np.array([],dtype=np.int64)
    raw=data["embeddings"][training]
    mean=raw.mean(axis=0,dtype=np.float64).astype(np.float32)
    scale=raw.std(axis=0,dtype=np.float64).astype(np.float32)
    scale[scale<1e-5]=1
    embedding_size=raw.shape[1]
    x=design_matrix(data,empty,embedding_size,mean,scale)
    coefficients=np.zeros((x.shape[1],len(columns)),dtype=np.float32)
    phone=np.char.find(np.char.lower(data["domain"].astype(str)),"phone")>=0
    negphone=np.char.find(np.char.lower(data["domain"].astype(str)),"warblr")>=0
    tune=data["split"]=="tune"
    cal=data["split"]=="calibration"
    gain=np.zeros(len(columns),dtype=np.float32)
    offsets=np.zeros(len(columns),dtype=np.float32)
    ledger=[]
    print(f"Fitting {len(columns)} species with {len(training)} training windows",flush=True)
    for pos,col in enumerate(columns):
        ix=training[data["labels"][training,col]>=0]
        y=data["labels"][ix,col]
        native=data["logits"][:,col]
        is_neg_phone=negphone[ix] & (y==0)
        weights=np.ones(len(ix))
        weights[(y==1)&phone[ix]]*=2
        weights[(y==1)&(data["secondary"][ix]==col)]*=2
        native_p=expit(native[ix])
        weights[is_neg_phone & (native_p>=0.10)]=4
        weights[is_neg_phone & (native_p>=0.25)]=8
        beta=fit_class(x[ix].astype(np.float64),native[ix],y,weights)
        coefficients[:,pos]=beta
        residual=x@coefficients[:,pos]
        native_tune=measures(data,tune,col,native,negphone)
        best=native_tune
        choice=OPTIONS[0]
        for mult,offset in OPTIONS[1:]:
            m=measures(data,tune,col,native+mult*residual+offset,negphone)
            if safe(m,native_tune) and rank(m)>rank(best):
                best,choice=m,(mult,offset)
        native_cal=measures(data,cal,col,native,negphone)
        cal_result=measures(data,cal,col,native+choice[0]*residual+choice[1],negphone)
        if safe(cal_result,native_cal):
            gain[pos],offsets[pos]=choice
        ledger.append(dict(species=str(data["labels_names"][col]),training_positive=int(y.sum()),
                           hard_negative_positive_score=int(np.sum(is_neg_phone & (native_p>=0.25))),
                           tune_option=choice,final_scale=float(gain[pos]),final_offset=float(offsets[pos]),
                           native_tune=native_tune,candidate_tune=best,native_calibration=native_cal,
                           candidate_calibration_before_guard=cal_result))
    model=dict(columns=columns,mean=mean,scale=scale,feature_indices=empty)
    artifact={k:data[k] for k in STATIC}
    artifact.update(version=np.array(1),variants=np.array(["mined","guarded"]),selected=np.array("guarded"),
                    threshold=np.float32(THRESHOLD),embedding_size=np.array(embedding_size))
    for name,beta,offset in (("mined",coefficients,np.zeros_like(gain)),
                            ("guarded",coefficients*gain,offsets)):
        artifact.update({name+"__"+k:v for k,v in dict(**model,coefficients=beta,offset=offset).items()})
    save_arrays(WEIGHTS,artifact)
    dump(REPORT,dict(components=inputs,groups_excluded=sorted(held),weights_sha256=sha(WEIGHTS),
                     split_windows=dict(Counter(data["split"])),split_groups={
                         s:len(set(data["group_id"][data["split"]==s])) for s in np.unique(data["split"])},
                     domains=dict(Counter(data["domain"])),trained=len(columns),guarded=int((gain>0).sum()),
                     measures=["secondary_tp","focal_tp","all_tp","verified_negative_windows","negative_phone_events"],
                     test_manifest_sha256=sha(test_manifest),species=ledger))
    print("Validated gates for",int((gain>0).sum()),"species",flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work",type=Path)
    cli.add_argument("manifest",type=Path)
    cli.add_argument("components",type=Path,nargs="+")
    args=cli.parse_args()
    fit(args.components,args.manifest,args.work)
