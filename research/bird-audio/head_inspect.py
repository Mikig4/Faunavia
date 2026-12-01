"""Inspect native GeM, time and frequency activations on historical development recordings."""
import argparse
import json
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import soundfile as sf
from scipy.special import expit

from head_features import (HERE, INPUTS, WINDOW_SAMPLES, canonical, centered_start, verified,
                           wav_windows)
from evaluate import table

CASES = ("XC785326", "XC807426", "XC746728", "XC1191054")
TENSORS = ("div_2", "sum_1", "sum_2")


def inspect(models, audio, cache, out):
    source = verified(models / "bn3.onnx", INPUTS["bn3.onnx"]["sha256"])
    graph = onnx.load(source)
    graph_names = {name for node in graph.graph.node for name in node.output}
    for name in TENSORS:
        if name not in graph_names:
            raise ValueError(f"Native component missing from the pinned export: {name}")
        graph.graph.output.append(onnx.helper.make_tensor_value_info(name, onnx.TensorProto.FLOAT, [None,11725]))
    diagnostic = cache / "birdnet-native-heads.onnx"
    onnx.save(graph, diagnostic)
    del graph
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(diagnostic), options, providers=["CPUExecutionProvider"])
    labels = [canonical(r["scientific_name"]) for r in table(models / "bn3.csv")]
    manifest = {r["id"]:r for r in json.loads((HERE / "phone-xc.json").read_text(encoding="utf-8"))}
    previous = {r["id"]:r for r in map(json.loads,(HERE / "phone-predictions.jsonl").read_text(encoding="utf-8").splitlines())}
    rows = []
    for identifier in CASES:
        row = manifest[identifier]
        path = verified(audio / row.get("member",identifier),row["sha256"])
        info = sf.info(path)
        start = centered_start(row["center_s"], info.frames, info.samplerate)
        window = next(wav_windows(path, clip_id=identifier, group_id=identifier, split="development",
                                  domain="historical-phone", starts=[start]))
        padded = np.pad(window.samples,(0,WINDOW_SAMPLES-len(window.samples)))
        scores,*components = session.run(["predictions", *TENSORS],{session.get_inputs()[0].name:padded[None,:]})
        scores, components = scores[0], np.stack([c[0] for c in components], axis=1)
        mean = components @ np.asarray([.4,.35,.25],dtype=np.float32)
        max_error = float(np.max(np.abs(expit(mean)-scores)))
        assert max_error < 2e-6
        top = np.argsort(-scores,kind="stable")
        historical = previous[identifier]["raw"]
        assert [labels[i] for i in top[:3]] == historical["top3"]
        assert np.allclose(scores[top[:3]], historical["scores"], atol=1e-5)
        selected = [(canonical(row[key]),role) for key,role in (("focal","focale"),("secondary","seconda"))]
        rival = next(labels[j] for j in top if labels[j] not in {name for name,_ in selected})
        selected.append((rival,"altra proposta"))
        detail = []
        for name, role in selected:
            j = labels.index(name)
            detail.append(dict(name=name, role=role, global_rank=int((scores>scores[j]).sum())+1,
                               fused_score=float(scores[j]), native_logits=components[j].tolist(),
                               fused_logit=float(mean[j])))
        quantiles = np.quantile(components,[0,.25,.5,.75,.99,1],axis=0)
        rows.append(dict(id=identifier,start_s=start,rows=detail, max_reconstruction_error=max_error,
                         classes=len(scores), global_components_quantiles=quantiles.tolist()))
    out.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def plot(rows, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.colors as colors
    fig,axes = plt.subplots(2,2,figsize=(11.8,6.0),layout="constrained")
    fig.suptitle("Da dove viene il punteggio di BirdNET?",weight="bold",fontsize=16)
    for ax, item in zip(axes.flat,rows,strict=True):
        labels = item["rows"]
        values = np.asarray([r["native_logits"]+[r["fused_logit"]] for r in labels])
        ax.imshow(values,cmap="RdBu",norm=colors.Normalize(-6,6),aspect="auto")
        ax.set_yticks(range(3),[r["name"]+"\n"+r["role"] for r in labels],fontsize=9)
        ax.set_xticks(range(4),["Globale","Tempo","Frequenza","Combinato"],fontsize=9)
        ax.set_title(f"{item['id']}  ·  {item['start_s']:.1f}–{item['start_s']+5:.1f} s",fontsize=11)
        for i,j in np.ndindex(values.shape):
            ax.text(j,i,f"{values[i,j]:+.1f}",ha="center",va="center",
                    color="white" if abs(values[i,j])>3.5 else "black")
    fig.supxlabel("Logit nativi per classe. Soglia sul combinato −1,10 (punteggio 0,25).",fontsize=10)
    fig.savefig(path,dpi=155)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("models","audio","cache"):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    out = HERE / "head-development-activations.json"
    inspect(args.models,args.audio,args.cache,out)
    plot(json.loads(out.read_text(encoding="utf-8")), HERE / "head-development-activations.png")
