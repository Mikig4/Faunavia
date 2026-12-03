"""Extract frozen BirdNET+ features; this command exposes development folds only."""
import csv
import hashlib
import io
import math
import os
import tempfile
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import onnxruntime as ort
import soundfile as sf
from scipy.signal import resample_poly

from segmented_panel import HERE, PANEL, ROOT, digest, read, write

WORK = Path(os.environ.get("FAUNAVIA_SEGMENT_WORK", Path(tempfile.gettempdir())/"faunavia-segment-head"))
MODELS = Path(os.environ.get("FAUNAVIA_BIRDNET", Path(tempfile.gettempdir())/"faunavia-bird-eval"))
VOCAB = HERE/"segmented-vocabulary.json"
FEATURE_INDEX = HERE/"segmented-development.json.gz"
RATE = 32000
SIZE = 5*RATE
HOP = SIZE//2
BATCH = 8


def build_vocab(rows):
    with (MODELS/"bn3.csv").open(encoding="utf-8-sig",newline="") as stream:
        taxonomy = list(csv.DictReader(stream))
    bird = [int(r["ix"]) for r in taxonomy if r["taxon_group"]=="Aves"]
    codes = {taxonomy[i]["ebird_code"]:i for i in bird if taxonomy[i]["ebird_code"]}
    names = {taxonomy[i]["scientific_name"]:i for i in bird}
    with (HERE/"corpus10k_taxonomy_aliases.csv").open(encoding="utf-8",newline="") as stream:
        for r in csv.DictReader(stream):
            if r["species_code"] in codes:
                names.setdefault(r["source_name"],codes[r["species_code"]])
                names.setdefault(r["scientific_name"],codes[r["species_code"]])
    if "Phylloscopus sibilatrix" in names:
        names["Phylloscopus sibillatrix"]=names["Phylloscopus sibilatrix"]
    support = defaultdict(set)
    for r in rows:
        if r["fold"] == 5:
            continue
        for name in set(r["labels"]) | {e[2] for e in r["events"]}:
            if name in names:
                support[names[name]].add(r["group"])
    inputs = read(HERE/"inputs.json")
    for p in ("bn3.csv","bn3.onnx"):
        assert digest(MODELS/p)==inputs[p]["sha256"], p
    result = dict(adapt=sorted(i for i,g in support.items() if len(g)>=4),bird=bird,names=names,
                  panel_sha256=digest(PANEL),model_sha256=inputs["bn3.onnx"]["sha256"],
                  label_sha256=inputs["bn3.csv"]["sha256"],rate=RATE,size=SIZE,hop=HOP)
    if VOCAB.exists():
        assert result==read(VOCAB)
    else:
        write(VOCAB,result)
    return result


@lru_cache(maxsize=8)
def archive(path):
    return ZipFile(path)


def decode(r):
    path = ROOT/r["file"]
    raw = archive(path).read(r["member"]) if r["member"] else path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=r["sha"]:
        raise ValueError(f"Media hash mismatch {r['id']}")
    try:
        data,rate=sf.read(io.BytesIO(raw),dtype="float32",always_2d=True)
        if r["seconds"] is not None and abs(len(data)/rate-r["seconds"])>.08:
            raise ValueError("Incomplete primary decode")
        x=data.mean(axis=1)
        if rate!=RATE:
            g=math.gcd(RATE,rate)
            x=resample_poly(x,RATE//g,rate//g)
    except (RuntimeError, ValueError):
        import av
        with av.open(io.BytesIO(raw)) as container:
            conv=av.AudioResampler(format="fltp",layout="mono",rate=RATE)
            frames=[]
            for packet in container.demux(audio=0):
                try:
                    decoded=packet.decode()
                except av.error.InvalidDataError:
                    continue
                for frame in decoded:
                    frames.extend(f.to_ndarray().ravel() for f in conv.resample(frame))
            frames.extend(f.to_ndarray().ravel() for f in conv.resample(None))
            x=np.concatenate(frames)
    bad_duration = r["seconds"] is not None and abs(len(x)/RATE-r["seconds"])>max(.18,.002*r["seconds"])
    if not len(x) or not np.isfinite(x).all() or bad_duration:
        raise ValueError(f"Invalid decoded duration {r['id']}: {len(x)/RATE} versus {r['seconds']}")
    return x


class Extractor:
    def __init__(self,vocab):
        self.vocab=vocab
        self.birds=np.asarray(vocab["bird"])
        opt=ort.SessionOptions()
        opt.intra_op_num_threads=6
        opt.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(MODELS/"bn3.onnx"),opt,providers=["CPUExecutionProvider"])

    def infer(self,r,wave=None):
        x=decode(r) if wave is None else wave
        last=max(0,len(x)-SIZE)
        starts=np.unique(np.r_[np.arange(0,last+1,HOP,dtype=np.int64),last])
        target=set(r["labels"]) | {e[2] for e in r["events"]}
        extras=sorted({self.vocab["names"][n] for n in target if n in self.vocab["names"]}-set(self.vocab["adapt"]))
        cols=self.vocab["adapt"]+extras
        embeds,probs,active_w,active_c=[],[],[],[]
        for offset in range(0,len(starts),BATCH):
            chunk=starts[offset:offset+BATCH]
            audio=np.zeros((len(chunk),SIZE),np.float32)
            for i,t in enumerate(chunk):
                part=x[t:t+SIZE]
                audio[i,:len(part)]=part
            valid=np.ptp(audio,axis=1)>0
            scores=np.zeros((len(chunk),len(cols)),np.float32)
            features=np.zeros((len(chunk),1280),np.float32)
            if valid.any():
                pred,emb=self.session.run(["predictions","embeddings"],{"input":audio[valid]})
                if not np.isfinite(pred).all() or not np.isfinite(emb).all():
                    raise ValueError(f"Nonfinite output {r['id']}")
                scores[valid]=pred[:,cols]
                features[valid]=emb
                w,c=np.where(pred[:,self.birds]>=.25)
                active_w.extend(offset+np.flatnonzero(valid)[w])
                active_c.extend(self.birds[c])
            probs.append(scores)
            embeds.append(features)
        return dict(start=starts/RATE,seconds=np.array(len(x)/RATE),emb=np.concatenate(embeds),
                    prob=np.concatenate(probs),extra=np.asarray(extras,np.int32),
                    active_w=np.asarray(active_w,np.int32),active_c=np.asarray(active_c,np.int32))


def cache_file(r):
    key=r["sha"]+".npz"
    if FEATURE_INDEX.exists():
        return WORK/indexed_paths()[r["sha"]]/key
    native=WORK/"development"/key
    gpu=WORK/"development-gpu"/key
    return native if native.exists() or not gpu.exists() else gpu


@lru_cache(maxsize=1)
def indexed_paths():
    return {sha:backend for sha,backend,_ in read(FEATURE_INDEX)["features"]}


def freeze_development(rows):
    if FEATURE_INDEX.exists():
        index=read(FEATURE_INDEX)
        assert index["vocabulary"]==digest(VOCAB) and {x[0] for x in index["features"]}=={r["sha"] for r in rows}
        for sha,backend,h in index["features"]:
            assert digest(WORK/backend/(sha+".npz"))==h
        return
    inventory=[]
    for r in rows:
        path=cache_file(r)
        inventory.append((r["sha"],path.parent.name,digest(path)))
    proof=WORK/"split-fp32-v1/qualification.json"
    write(FEATURE_INDEX,dict(vocabulary=digest(VOCAB),features=inventory,
                             gpu_parity=read(proof) if any(x[1]=="development-gpu" for x in inventory) else None))


def development():
    rows=read(PANEL)["rows"]
    vocab=build_vocab(rows)
    extractor=Extractor(vocab)
    cache=WORK/"development"
    cache.mkdir(parents=True,exist_ok=True)
    key=cache/"vocabulary.sha256"
    if key.exists() and key.read_text()!=digest(VOCAB):
        raise ValueError("Feature cache refers to a different split or vocabulary")
    key.write_text(digest(VOCAB))
    dev=[r for r in rows if r["fold"]!=5]
    print(f"{len(dev)} development originals, {len(vocab['adapt'])} adaptable species",flush=True)
    for i,r in enumerate(dev,1):
        path=cache_file(r)
        if not path.exists():
            arrays=extractor.infer(r)
            temp=path.with_suffix(".partial")
            with temp.open("wb") as stream:
                np.savez(stream,**arrays)
            temp.replace(path)
        if i%250==0 or i==len(dev):
            print(f"{i}/{len(dev)} {r['id']}",flush=True)


if __name__=="__main__":
    development()
