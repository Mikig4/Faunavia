"""Replay selected complete queries with the original PyTorch support and prediction API."""
import numpy as np
import pandas as pd
import torch
import yaml
from drasdic.inference.interface import InferenceInterface

from drasdic_runtime import CACHE, HERE, RATE, ROOT, SUPPORT_CLIP, UP, digest, load_model, query_windows, read, waveform
from drasdic_trial import LOCK, paths, run_dir
from segmented_panel import write


@torch.inference_mode()
def main():
    frozen = read(LOCK)
    queries = paths()
    control = next(k for k in frozen["test"] if not k.startswith("XC"))
    pairs = [("XC821946","Periparus ater"),("XC1027029","Tesia superciliaris"),
             ("XC264198","Sylvia borin"),(control,"Periparus ater"),(control,"Turdus merula")]
    model = load_model()
    api = InferenceInterface.__new__(InferenceInterface)
    api.args = yaml.safe_load((UP/"weights/drasdic_args.yaml").read_text())
    api.device,api.model = "cpu",model
    records = []
    for id_,name in pairs:
        rows = [r for r in frozen["examples"] if r["name"]==name]
        clips, annotations = [],[]
        for i,r in enumerate(rows):
            wave,_ = waveform(ROOT/"verification-work/acoustic-maps"/(r["id"]+".audio"))
            piece = wave[r["start_sample"]:r["end_sample"]]
            clips.append(torch.nn.functional.pad(piece,(0,SUPPORT_CLIP-len(piece))))
            for a,b in r["positive_samples"]:
                annotations.append({"Begin Time (s)":(i*SUPPORT_CLIP+a)/RATE,
                                    "End Time (s)":(i*SUPPORT_CLIP+b)/RATE,"Annotation":"POS"})
        api.cached_support,api.min_support_vox_dur = [],np.inf
        api.load_support(torch.cat(clips),pd.DataFrame(annotations))
        wav,duration = waveform(queries[id_][0])
        n = len(query_windows(wav))
        query = torch.nn.functional.pad(wav,(0,(n+1)*5*RATE-len(wav)))
        official = api.predict_logits(query,batch_size=1).numpy()
        stored = np.load(run_dir()/("out-"+id_+".npz"))["logits"][frozen["names"].index(name)]
        official = official[:len(stored)]
        diff = np.abs(official-stored)
        flips = int(np.count_nonzero((official>=0)!=(stored>=0)))
        assert flips==0 and np.isfinite(diff).all(),(id_,name,flips)
        records.append(dict(id=id_,name=name,frames=len(stored),threshold_disagreements=flips,
                            max_logit_delta=float(diff.max())))
    write(HERE/"drasdic-replay.json",dict(lock=digest(LOCK),checks=records))
    print(records)


if __name__=="__main__":
    main()
