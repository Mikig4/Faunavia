"""Fit a bounded residual to frozen BirdNET logits with recording-level and timed supervision."""
import math
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np
import torch
from scipy.special import expit
from torch.nn import functional as F

from segmented_features import cache_file

EPOCHS = (3, 7)
BOUND = 2.5


def truth(row):
    # CEB distributes cuts of XC originals. Its focal metadata can refer to a call outside the cut.
    if row["source"] == "ceb-xc":
        return {e[2] for e in row["events"]}
    return set(row["labels"]) | {e[2] for e in row["events"]}


def scaled(embedding):
    length = np.linalg.norm(embedding, axis=1, keepdims=True)
    return embedding / np.maximum(length, 1e-8)


def logits(probs):
    p = np.clip(probs, 1e-7, 1.-1e-7)
    return np.log(p) - np.log1p(-p)


def first_overlap(events, names):
    timed = sorted(((a,b,names.get(n,n)) for a,b,n,kind in events if kind in {"interval","recordist_reported_interval"} and b>a),
                   key=lambda e:(e[0],e[1],str(e[2])))
    active = []
    pairs = []
    for a,b,n in timed:
        active = [event for event in active if event[1]>=a+.1-1e-8]
        for u,v,other in active:
            length = min(b,v)-a
            if u<a and other!=n and length>=.1-1e-8:
                pairs.append((a,-length,str(n),n,min(b,v)))
        active.append((a,b,n))
        if pairs and a>pairs[0][0]:
            break
    if not pairs:
        return None
    a,_,_,n,b = min(pairs)
    return (a,b,n)


@dataclass
class Item:
    row: dict
    first: int
    length: int
    start: np.ndarray
    labels: list
    timed: dict
    overlap: tuple | None
    hot: np.ndarray


def make_item(row, data, vocab, positions, first):
    start=data["start"]
    names=vocab["names"]
    labels=sorted({positions[names[name]] for name in truth(row) if names.get(name) in positions})
    timed=defaultdict(list)
    for a,b,name,_ in row["events"]:
        if names.get(name) in positions:
            timed[positions[names[name]]].append((a,b))
    ov=first_overlap(row["events"],names)
    hot=np.argsort(np.max(data["prob"][:,:len(positions)],axis=0))[-12:]
    return Item(row,first,len(start),start,labels,dict(timed),ov,hot)


class Development:
    def __init__(self, rows, vocab):
        assert all(r["fold"]!=5 for r in rows)
        self.vocab=vocab
        self.lookup={code:k for k,code in enumerate(vocab["adapt"])}
        self.items=[]
        count=sum(max(1,2+int(r["seconds"]/2.5)) for r in rows)
        self.x=np.empty((count,1280),np.float32)
        self.base=np.empty((count,len(self.lookup)),np.float32)
        first=0
        for row in rows:
            with np.load(cache_file(row)) as d:
                item=make_item(row,d,vocab,self.lookup,first)
                end=first+item.length
                self.x[first:end]=scaled(d["emb"])
                self.base[first:end]=logits(d["prob"][:,:len(self.lookup)])
                self.items.append(item)
                first=end
        self.x=self.x[:first]
        self.base=self.base[:first]


def candidates(starts,a,b):
    if a==b:
        hits=np.flatnonzero((starts<=a)&(starts+5>=a))
    else:
        hits=np.flatnonzero(np.minimum(starts+5,b)-np.maximum(starts,a)>=min(.1,(b-a)*.49))
    if not len(hits):
        return np.array([int(abs(starts+2.5-(a+b)/2).argmin())])
    return hits


def fit(data, fold, emit, epochs=EPOCHS):
    selected=[it for it in data.items if it.row["fold"]!=fold]
    groups=defaultdict(set)
    for it in selected:
        for k in it.labels:
            groups[k].add(it.row["group"])
    valid=np.array([len(groups[k])>=4 for k in range(len(data.lookup))])
    ids=np.flatnonzero(valid)
    torch.manual_seed(17891)
    rng=np.random.default_rng(17891)
    x=torch.from_numpy(data.x)
    native=torch.from_numpy(data.base)
    w=torch.nn.Parameter(torch.zeros((len(valid),x.shape[1])))
    bias=torch.nn.Parameter(torch.zeros(len(valid)))
    optimizer=torch.optim.AdamW([w,bias],lr=.012,weight_decay=.04)
    for epoch in range(1,max(epochs)+1):
        jobs=[]
        for item in selected:
            win=np.arange(item.first,item.first+item.length)
            hot=[k for k in item.hot if valid[k]]
            if item.row["negative"]:
                # All bird classes are human-confirmed absent here. Include hard and uniform negatives.
                for k in set(hot[-4:]) | set(rng.choice(ids,4,replace=False)):
                    jobs.append((win,k,0,1.0))
                continue
            labels=[k for k in item.labels if valid[k]]
            # Each original has a bounded total contribution. Rare species receive limited additional weight.
            for k in labels:
                weight=min(2.5,math.sqrt(24/len(groups[k])))/math.sqrt(len(labels))
                times=item.timed.get(k)
                if times:
                    a,b=times[rng.integers(len(times))]
                    local=candidates(item.start,a,b)
                    jobs.append((np.array([item.first+rng.choice(local)]),k,1,weight))
                else:
                    # The recording-level label applies to the bag of ALL its windows.
                    jobs.append((win,k,1,weight))
            if item.overlap:
                a,b,code=item.overlap
                k=data.lookup.get(code)
                if k is not None and valid[k]:
                    j=int(rng.choice(candidates(item.start,a,b)))
                    jobs.append((np.array([item.first+j]),k,1,1.0))
            for k in set(hot[-3:]) | set(rng.choice(ids,2,replace=False)):
                if k not in labels:
                    # Preserve the teacher on unlabelled classes instead of asserting absence.
                    j=int(rng.choice(win))
                    jobs.append((np.array([j]),k,2,.75))
        rng.shuffle(jobs)
        total=0.
        for left in range(0,len(jobs),192):
            batch=jobs[left:left+192]
            loc=torch.from_numpy(np.concatenate([t[0] for t in batch]))
            lengths=np.asarray([len(t[0]) for t in batch])
            cls=torch.tensor([t[1] for t in batch],dtype=torch.long)
            idx=torch.from_numpy(np.repeat(np.arange(len(batch)),lengths))
            cat=cls[idx]
            delta=BOUND*torch.tanh(((x[loc]*w[cat]).sum(1)+bias[cat])/BOUND)
            original=native[loc,cat]
            pred=torch.full((len(batch),),-100.,dtype=torch.float32).scatter_reduce(0,idx,original+delta,reduce="amax")
            target=torch.tensor([t[2] for t in batch])
            weights=torch.tensor([t[3] for t in batch],dtype=torch.float32)
            anchor=torch.zeros_like(pred).scatter_reduce(0,idx,delta.square(),reduce="amax")
            loss=torch.where(target==2,anchor,F.binary_cross_entropy_with_logits(pred,(target==1).float(),reduction="none"))
            loss=(weights*loss).mean()
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_([w,bias],2.)
            optimizer.step()
            total+=float(loss.detach())*len(batch)
        print(f"fold {fold} epoch {epoch}: {len(jobs)} bags/anchors, loss {total/len(jobs):.4f}",flush=True)
        if epoch in epochs:
            emit(epoch,w.detach().numpy().copy(),bias.detach().numpy().copy(),valid.copy())


def adjusted(original, embedding, w, bias, valid):
    correction=BOUND*np.tanh((scaled(embedding) @ w.T+bias)/BOUND)
    correction[:,~valid]=0
    return correction
