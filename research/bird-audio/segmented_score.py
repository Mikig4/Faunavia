"""Paired scoring on the same windows, including all untouched BirdNET avian classes."""
import numpy as np
from scipy.special import expit
from segmented_head import first_overlap, logits, truth

FIELDS=("focal","focal_n","other","other_n","overlap","overlap_n","false_events","false_files","negative_n","negative_seconds")
CONFIGS=[(0.,.25)]+[(s,t) for s in (.5,1.) for t in (.20,.25,.30,.35,.40,.50,.65,.80)]


def sequential(windows,classes):
    previous={}
    total=0
    for step,code in zip(windows,classes,strict=True):
        if previous.get(code,-2)!=step-1:
            total+=1
        previous[code]=step
    return total


def score(row,data,vocab,delta,valid,configs=CONFIGS):
    start=data["start"]
    p=data["prob"]
    adapt=vocab["adapt"]
    names=vocab["names"]
    indices={code:j for j,code in enumerate(adapt+data["extra"].tolist())}
    out=np.zeros((len(configs),len(FIELDS)),float)
    if row["negative"]:
        w,c=data["active_w"],data["active_c"]
        adaptable=np.asarray(adapt)[valid]
        inactive=~np.isin(c,adaptable)
        const=sequential(w[inactive],c[inactive])
        relevant=valid & (p[:,:len(adapt)].max(axis=0)>=expit(logits(.2)-2.5)-1e-6)
        b=logits(p[:,:len(adapt)][:,relevant])
        d=delta[:,relevant]
        for j,(scale,threshold) in enumerate(configs):
            if scale==0:
                total=sequential(w,c)
            else:
                active=b+scale*d >= logits(threshold)
                total=const+np.count_nonzero(active[0])+np.count_nonzero(active[1:] & ~active[:-1])
            out[j,6:]=total,int(total>0),1,float(data["seconds"])
        return out
    actual={names.get(n,n) for n in truth(row)}
    focal=names.get(row["focal"],row["focal"])
    if focal not in actual:
        focal=None
    other=actual-{focal} if focal is not None else set()
    overlap=first_overlap(row["events"],names)
    tasks=[]
    if focal is not None:
        tasks.append((0,focal,None))
    tasks.extend((2,n,None) for n in other)
    if overlap:
        a,b,code=overlap
        # Select a window with maximum coverage of the intersection, then nearest true midpoint.
        center=(a+b)/2
        shared=np.maximum(0,np.minimum(start+5,b)-np.maximum(start,a))
        idx=int(np.lexsort((np.abs(start+2.5-center),-np.round(shared,8)))[0])
        tasks.append((4,code,idx))
    for field,code,idx in tasks:
        out[:,field+1]+=1
        if code not in indices:
            continue
        k=indices[code]
        take=slice(None) if idx is None else idx
        base=p[take,k]
        native=bool(np.max(base)>=.25)
        if k>=len(adapt) or not valid[k]:
            out[:,field]+=native
            continue
        b=logits(base)
        d=delta[take,k]
        peaks={s:np.max(b+s*d) for s in {s for s,_ in configs if s}}
        for j,(scale,threshold) in enumerate(configs):
            out[j,field]+=native if scale==0 else peaks[scale]>=logits(threshold)
    return out


def summarize(v):
    return dict(zip(FIELDS,(float(x) if k=="negative_seconds" else int(x) for k,x in zip(FIELDS,v,strict=True)),strict=True))


def selection(totals):
    # Apply the same pooled out-of-fold noise budget to every trained candidate.
    base=totals[0,0]
    choices=[]
    for e,epoch in enumerate((3,7)):
        for j,(scale,threshold) in enumerate(CONFIGS[1:],1):
            v=totals[e,j]
            merit=.5*v[4]/max(1,v[5])+.3*v[2]/max(1,v[3])+.2*v[0]/max(1,v[1])
            key=(max(0,int(v[6]-base[6])),-merit,int(v[6]),epoch,scale,abs(threshold-.25))
            choices.append((key,e,j))
    _,e,j=min(choices)
    return e,j
