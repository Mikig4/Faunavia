"""Find local acoustic matches to a BirdNET detection elsewhere in the recording."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy import ndimage, signal
from threadpoolctl import threadpool_limits

from mixit_phone_scores import panels
from observation_adding_pilot import RESEARCH, load_json, verify_sha256

RATE = 32000
BASE = 0.25
STEPS = np.arange(8, dtype=np.float32)


def frequency_map():
    hz = np.fft.rfftfreq(1024, 1/RATE)
    edges = np.geomspace(320, 12800, 74)
    up = (hz - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
    down = (edges[2:, None] - hz) / (edges[2:] - edges[1:-1])[:, None]
    weights = np.maximum(0, np.minimum(up, down))
    return (weights / np.maximum(weights.sum(1, keepdims=True), 1e-9)).astype("float32")


def features(wave):
    # Centred 32 ms STFT, 10 ms hop. Fit the per-band background on this recording.
    _, _, z = signal.stft(wave, RATE, nperseg=1024, noverlap=704, boundary="zeros")
    bands = frequency_map() @ np.abs(z)
    db = 20*np.log10(np.maximum(bands, 1e-7))
    excess = np.maximum(db - np.percentile(db, 35, axis=1, keepdims=True) - 4, 0)
    peaks = np.maximum(db - ndimage.gaussian_filter1d(db, 2, axis=0), 0)
    foreground = np.sqrt(excess * (1 + peaks)).astype("float32")
    return ndimage.uniform_filter1d(foreground,6,axis=1,mode="nearest").T


def descriptors(frames, starts, span, shift=0):
    offsets = np.floor((STEPS+0.5) * span / len(STEPS)).astype(int)
    blocks = frames[starts[:, None] + offsets]
    if shift:
        blocks = np.roll(blocks, shift, axis=2)
        if shift > 0:
            blocks[:, :, :shift] = 0
        else:
            blocks[:, :, shift:] = 0
    blocks = blocks.reshape(len(starts), -1)
    norms = np.linalg.norm(blocks, axis=1)
    return blocks / np.maximum(norms[:, None], 1e-6), norms


def anchors(frames, valid_frames, raw, short, names):
    out = []
    vectors = []
    for j, bird in zip(*np.nonzero(raw >= BASE)):
        crop = int(np.argmax(short[j, :, bird]))
        lo = (j*5+crop)*100
        hi = min(lo+200, valid_frames, (j+1)*500) - 48
        if hi < lo:
            continue
        starts = np.arange(lo, hi+1, 10)
        vecs, norms = descriptors(frames, starts, 48)
        idx = int(np.argmax(norms))
        if norms[idx] > 0:
            vectors.append(vecs[idx])
            out.append((j, str(names[bird]), int(starts[idx]), float(np.sqrt(raw[j,bird]*short[j,crop,bird]))))
    return out, np.asarray(vectors)


def compare(frames, start, end, templates):
    # Approximate local alignment at three durations and three nearby pitches.
    # Retain the best score for each reference and candidate start time.
    starts = np.arange(start, end-39, 5, dtype=int)
    result = np.zeros((len(templates),len(starts)), np.float32)
    for span in (40, 48, 57):
        ok = starts + span <= end
        if not ok.any():
            continue
        for shift in (-1,0,1):
            desc, _ = descriptors(frames, starts[ok], span, shift)
            result[:,ok] = np.maximum(result[:,ok], templates @ desc.T)
    return starts, np.minimum(result,1)


def match(wave, raw, short, names):
    frames = features(wave)
    end_frame = len(wave)//320
    meta, templates = anchors(frames, end_frame, raw, short, names)
    output = []
    for j in range(len(raw)):
        source = [i for i,m in enumerate(meta) if abs(j-m[0]) >= 2]
        proposals = {str(names[i]): {"p":float(raw[j,i])} for i in np.flatnonzero(raw[j]>=BASE)}
        if source:
            starts, sim = compare(frames, j*500, min(end_frame,(j+1)*500), templates[source])
            if len(starts):
                # One strongest donor per species, chosen without looking at the query similarity.
                chosen = {}
                for i in sorted(range(len(source)), key=lambda k:-meta[source[k]][3]):
                    chosen.setdefault(meta[source[i]][1],i)
                for n, i in chosen.items():
                    column = int(np.argmax(sim[i]))
                    negative = max((float(sim[k,column]) for k in chosen.values() if k != i),default=0.)
                    _, _, donor, strength = meta[source[i]]
                    proposals[n] = dict(p=float(raw[j, np.searchsorted(names,n)]), seed=strength,
                                        pos=float(sim[i,column]), neg=negative,
                                        donor_cs=donor, query_cs=int(starts[column]))
        output.append(proposals)
    return output


def infer(net, audio, names, bird_masks, unique_start):
    """Score full windows and four overlapping two-second crops per window."""
    windows = np.pad(audio, (0, (-len(audio))%(5*RATE))).reshape(-1,5*RATE)
    crops = np.stack([w[k*RATE:(k+2)*RATE] for w in windows for k in range(4)])
    def score(batch):
        parts = []
        for pos in range(0,len(batch),4):
            chunk = batch[pos:pos+4]
            audible = np.any(chunk != 0, axis=1)
            values = np.zeros((len(chunk),len(net.labels)), dtype=np.float32)
            if audible.any():
                values[audible] = net.session.run([net.output],{net.input:chunk[audible]})[0]
            if not np.isfinite(values).all():
                raise ValueError("Non-finite BirdNET scores")
            parts.append(np.maximum.reduceat(values[:,bird_masks], unique_start, axis=1))
        return np.vstack(parts)
    return score(windows), score(crops).reshape(len(windows),4,len(names))


def classifier(models):
    from adapt import canon
    from evaluate import Classifier, table
    inputs = load_json(RESEARCH/"inputs.json")
    for name in ("bn3.onnx","bn3.csv"):
        verify_sha256(models/name,inputs[name]["sha256"])
    net=Classifier(models,"bn3")
    taxonomy=table(models/"bn3.csv")
    indices=np.array([i for i,r in enumerate(taxonomy) if r["taxon_group"]=="Aves"])
    labels=np.array([canon(net.labels[i]) for i in indices])
    order=np.argsort(labels,kind="stable")
    names, first=np.unique(labels[order],return_index=True)
    return net, names, indices[order], first


def run(args):
    import soundfile as sf
    from evaluate import mono, resample
    net,names,indices,first=classifier(args.models)
    groups=panels()
    if args.stage == "cal":
        records=[("cal",r) for r in groups["cal"]]
    else:
        if not (args.output/"recurrence-calibration.json").exists():
            raise ValueError("Freeze calibration before scoring the other phones")
        records=[(k,r) for k,recs in groups.items() if k!="cal" for r in recs]
        records.extend((r["panel"],r) for r in load_json(args.manifest))
    archive={(r["file"],r["start"]):set(r["raw"]["proposed"])
             for r in map(json.loads,(RESEARCH/"finetune-predictions.jsonl").read_text(encoding="utf8").splitlines())}
    args.cache.mkdir(parents=True,exist_ok=True)
    for index,(panel,r) in enumerate(records,1):
        path=(args.extra_audio if panel in {"italy","new_sessions"} else args.phones)/r["file"]
        verify_sha256(path,r["sha256"])
        dest=args.cache/(r["file"]+".json")
        if dest.exists():
            if load_json(dest)["sha256"]!=r["sha256"]:
                raise ValueError(f"Stale audio cache: {dest}")
            continue
        data,rate=sf.read(path,dtype="float32",always_2d=True)
        wave=resample(mono(data),rate,RATE)[:60*RATE]
        raw,short=infer(net,wave,names,indices,first)
        if panel!="italy" and len(raw)!=12:
            raise ValueError(f"Expected one annotated minute: {path}")
        for j,values in enumerate(raw):
            key=r["file"],5*j
            if key in archive and set(names[values>=BASE])!=archive[key]:
                raise ValueError(f"Archived baseline mismatch: {key}")
        with threadpool_limits(limits=1,user_api="blas"):
            scored=match(wave,raw,short,names)
        tmp=dest.with_suffix(".part")
        tmp.write_text(json.dumps(dict(file=r["file"],sha256=r["sha256"],panel=panel,
                                       seconds=len(wave)/RATE,rows=scored)),encoding="utf8")
        tmp.replace(dest)
        if index%5==0 or index==len(records):
            print(f"{panel} {index}/{len(records)}",flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage",choices=["cal","test"])
    for k in ("phones","extra_audio","models","cache","output"):
        ap.add_argument(k,type=Path)
    ap.add_argument("--manifest",type=Path,default=RESEARCH/"recurrence-new-phones.json")
    run(ap.parse_args())
