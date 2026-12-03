"""Freeze prompts, encode unlabeled full queries, and run DRASDIC before opening the annotations."""
import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
import openvino as ov
import torch
from scipy.special import expit

from birdcode_phone import panel
from drasdic_runtime import (CACHE, CHECKPOINT, Decoder, HERE, RATE, REFS, ROOT, UP, digest, join,
                             load_model, query_windows, read, reference_examples, support, waveform)
from segmented_panel import write

LOCK = HERE/"drasdic-lock.json"
MODEL_REV = "2c5a4ae51db093142f2c9b9852e9f1cb98c87c8a"


def paths():
    args = argparse.Namespace(phones=ROOT/"verification-work/phone-audio",
                              noise=Path(tempfile.gettempdir())/"faunavia-onset-v3")
    return {r["id"]:(path,r["sha256"]) for r,path,_ in panel(args)}


def atomic_npz(path, **arrays):
    tmp = path.with_suffix(".partial")
    with tmp.open("wb") as out:
        np.savez(out, **arrays)
    tmp.replace(path)


def initialize():
    CACHE.mkdir(exist_ok=True,parents=True)
    assert subprocess.check_output(["git","-C",str(UP),"rev-parse","HEAD"],text=True).strip()==MODEL_REV
    names = sorted({r["secondary"] for r in read(HERE/"phone-xc.json") if r.get("overlap_s",0)>=.1})
    examples = reference_examples(names)
    source = paths()
    ids, sums = {r["id"] for r in examples}, {r["sha"] for r in examples}
    assert len(names)==25 and len(examples)==75 and len(source)==439
    assert not ids.intersection(source) and not sums.intersection(h for _,h in source.values())
    model = load_model()
    prompts = np.stack([support(model,[r for r in examples if r["name"]==name]).numpy()[0] for name in names])
    assert prompts.shape==(25,450,768) and np.isfinite(prompts).all()
    atomic_npz(CACHE/"prompts.npz",emb=prompts)
    if not (CACHE/"decoder.xml").exists():
        decoder = Decoder(model).eval()
        with torch.inference_mode():
            net = ov.convert_model(decoder,example_input=torch.zeros(1,950,768),input=[(1,950,768)])
        ov.save_model(net,CACHE/"decoder.xml",compress_to_fp16=False)
    lock = dict(revision=MODEL_REV,weights=digest(CHECKPOINT),names=names,examples=examples,
                reference_manifest=digest(REFS),runtime=digest(HERE/"drasdic_runtime.py"),
                prompts=digest(CACHE/"prompts.npz"),decoder=digest(CACHE/"decoder.bin"),
                graph=digest(CACHE/"decoder.xml"),threshold=.5,near_logit=.08,
                test={k:v[1] for k,v in source.items()})
    if LOCK.exists():
        assert read(LOCK)==lock
    else:
        write(LOCK,lock)
    print("Frozen",len(source),"queries and",len(examples),"references",flush=True)


def run_dir():
    path = CACHE/digest(LOCK)[:20]
    path.mkdir(exist_ok=True)
    return path


@torch.inference_mode()
def encode():
    lock = read(LOCK)
    assert digest(CHECKPOINT)==lock["weights"] and digest(HERE/"drasdic_runtime.py")==lock["runtime"]
    model = load_model()
    for i,(id_,(path,sha)) in enumerate(paths().items(),1):
        assert sha==lock["test"][id_] and digest(path)==sha
        out = run_dir()/("input-"+id_+".npz")
        if not out.exists():
            wave,sec = waveform(path)
            windows = query_windows(wave)
            chunks = [model.encode_audio(batch.contiguous()).numpy() for batch in windows.split(2)]
            emb = np.concatenate(chunks)
            assert emb.shape==(len(windows),500,768) and np.isfinite(emb).all()
            atomic_npz(out,emb=emb,seconds=sec,sha=sha)
        if i%100==0 or i==439:
            print("Encoded",i,flush=True)


def kernels(lock):
    assert digest(CACHE/"decoder.bin")==lock["decoder"] and digest(CACHE/"decoder.xml")==lock["graph"]
    core = ov.Core()
    return [core.compile_model(CACHE/"decoder.xml","GPU",{"INFERENCE_PRECISION_HINT":prec}).create_infer_request()
            for prec in ("f16","f32")]


def check_kernels(nets, prompts):
    # Independent reference-only queries exercise positives and a different species.
    model = load_model()
    examples = read(LOCK)["examples"]
    checks = []
    for idx in (0,8,24):
        r = next(r for r in examples if r["name"]==read(LOCK)["names"][idx])
        wave,_ = waveform(ROOT/"verification-work/acoustic-maps"/(r["id"]+".audio"))
        with torch.inference_mode():
            query = query_windows(wave)[:1].contiguous()
            enc = model.encode_audio(query)
            for j in (idx,(idx+1)%len(prompts)):
                ref,_ = model.forward_with_precomputed_support(torch.from_numpy(prompts[j:j+1]),query)
                inp = np.concatenate([prompts[j],enc.numpy()[0]])[None]
                val = [net.infer(inp)[0].copy() for net in nets]
                dif = [float(np.max(np.abs(v-ref.numpy()))) for v in val]
                checks.append(dict(reference=r["id"],prompt=j,errors=dif))
                assert dif[0]<.08 and dif[1]<.002, dif
    write(run_dir()/"checks.json",checks)
    print("Reference CPU / GPU checks",checks,flush=True)


def scan():
    lock = read(LOCK)
    assert digest(CACHE/"prompts.npz")==lock["prompts"]
    prompts = np.load(CACHE/"prompts.npz")["emb"]
    fast, precise = kernels(lock)
    check_kernels([fast,precise],prompts)
    folder = run_dir()
    start = time.monotonic()
    done = 0
    for n,id_ in enumerate(lock["test"],1):
        out = folder/("out-"+id_+".npz")
        if out.exists():
            continue
        path = folder/("input-"+id_+".npz")
        while not path.exists():
            time.sleep(2)
        with np.load(path) as arr:
            assert str(arr["sha"])==lock["test"][id_]
            duration = float(arr["seconds"])
            enc = arr["emb"]
        tracks = []
        corrected = 0
        inp = np.empty((1,950,768),np.float32)
        for prompt in prompts:
            inp[0,:450] = prompt
            windows = []
            for q in enc:
                inp[0,450:] = q
                v = fast.infer(inp)[0][0].copy()
                if np.min(np.abs(v)) <= lock["near_logit"]:
                    v = precise.infer(inp)[0][0].copy()
                    corrected += 1
                windows.append(v)
            tracks.append(join(np.stack(windows),duration))
        value = np.stack(tracks)
        assert np.isfinite(value).all() and value.shape[0]==25
        atomic_npz(out,logits=value,seconds=duration,sha=lock["test"][id_],precise=corrected,windows=len(enc))
        done += 1
        if n%20==0 or n in (1,39,439):
            print(f"{n}/439 complete, {done} this run, {time.monotonic()-start:.0f} seconds",flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("freeze","encode","scan"))
    stage = parser.parse_args().stage
    {"freeze":initialize,"encode":encode,"scan":scan}[stage]()
