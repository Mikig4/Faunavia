"""DRASDIC inference on whole recordings with a fixed, external three-recording prompt."""
import math
import os
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio
import yaml
from torch import nn
from drasdic.models.encoder_decoder import EncoderDecoder

from segmented_panel import HERE, digest, read

ROOT = HERE.parents[1]
UP = ROOT / "verification-work/drasdic-upstream"
CHECKPOINT = UP / "weights/drasdic_weights.pt"
CACHE = ROOT / "verification-work/drasdic-39"
REFS = HERE / "acoustic-map-references.json"
RATE = 16000
FRAME = 320
WINDOW = 10*RATE
HOP = WINDOW//2
SUPPORT_CLIP = 3*RATE


def load_model():
    torch.set_num_threads(4)
    args = yaml.safe_load((UP/"weights/drasdic_args.yaml").read_text())
    state = torch.load(CHECKPOINT, mmap=True, weights_only=True, map_location="cpu")["model_state_dict"]
    model = EncoderDecoder(args).eval()
    missing, extra = model.load_state_dict(state, strict=False)
    # The released checkpoint omits one metadata token. The audio-only branch never reads it.
    assert args["inputs"] == "audio" and missing == ["feat_encoder.type_enc"] and not extra
    return model


def waveform(path):
    a,sr = sf.read(path, dtype="float32", always_2d=True)
    x = torch.from_numpy(a.T.copy())
    if sr != RATE:
        x = torchaudio.functional.resample(x, sr, RATE)
    x = (x - x.mean(dim=-1,keepdim=True)).mean(dim=0)
    assert torch.isfinite(x).all()
    return x, len(a)/sr


def reference_examples(names):
    import json
    with np.load(HERE/"acoustic-map-bank.npz") as bank:
        patches = json.loads(str(bank["entries"]))
    data = read(REFS)["refs"]
    examples = []
    for r in data:
        if r["species"] not in names:
            continue
        path = ROOT/"verification-work/acoustic-maps"/(r["id"]+".audio")
        assert digest(path) == r["sha256"]
        wave,duration = waveform(path)
        if r["boxes"]:
            anchor = min(r["boxes"],key=lambda w:abs(math.log((w[1]-w[0])/.64)))
            centre = (anchor[0]+anchor[1])/2
            boxes = [(b[0],b[1]) for b in r["boxes"]]
            annotation = "timed"
        else:
            patch = max((p for p in patches if p["id"]==r["id"]),key=lambda p:p["width"])
            a = patch["start"]
            b = min(duration,a+patch["width"]*.02)
            centre = (a+b)/2
            boxes = [(a,b)]
            annotation = "focal-salience"
        start = min(max(0,len(wave)-SUPPORT_CLIP), max(0,round(centre*RATE)-SUPPORT_CLIP//2))
        end = min(start+SUPPORT_CLIP,len(wave))
        local = [(max(0,round(a*RATE)-start),min(end-start,round(b*RATE)-start)) for a,b in boxes]
        local = [(a,b) for a,b in local if b-a>=FRAME]
        assert local, r["id"]
        examples.append(dict(id=r["id"],name=r["species"],author=r["author"],sha=r["sha256"],
                             kind=annotation, start_sample=start, end_sample=end, positive_samples=local))
    for n in names:
        rows = [r for r in examples if r["name"]==n]
        assert len(rows)==len({r["author"] for r in rows})==3
    return examples


@torch.inference_mode()
def support(model, examples):
    waves,labels = [],[]
    for r in examples:
        x,_ = waveform(ROOT/"verification-work/acoustic-maps"/(r["id"]+".audio"))
        audio = torch.zeros(SUPPORT_CLIP)
        seg = x[r["start_sample"]:r["end_sample"]]
        audio[:len(seg)] = seg
        mark = torch.zeros_like(audio)
        for a,b in r["positive_samples"]:
            mark[a:b] = 2
        waves.append(audio)
        labels.append(mark)
    return model.encode_support(torch.cat(waves)[None],torch.cat(labels)[None])


class Decoder(nn.Module):
    def __init__(self,model):
        super().__init__()
        self.decoder = model.decoder
        self.head = model.head

    def forward(self, encoded):
        return self.head(self.decoder(encoded)[:, -500:]).squeeze(-1)


def query_windows(wave):
    n = 1+max(0,math.ceil((len(wave)-WINDOW)/HOP))
    length = WINDOW+(n-1)*HOP
    return torch.nn.functional.pad(wave,(0,length-len(wave))).unfold(0,WINDOW,HOP)


def join(windows, seconds):
    # Upstream quarter-window aggregation, cropped to real frame centers including short queries.
    frames = np.concatenate([windows[0,:125], windows[:,125:375].ravel(), windows[-1,375:]])
    return frames[(np.arange(len(frames))+.5)*.02 < seconds]
