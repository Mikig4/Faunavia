"""Optional FP32 development extractor. Holdout inference always uses the native ONNX model."""
import os
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import openvino as ov
from onnx import TensorProto, helper, numpy_helper
from scipy.fft import rfft

from segmented_features import MODELS, PANEL, SIZE, VOCAB, WORK, Extractor, decode
from segmented_panel import digest, read, write

WIDTH=16


def convert(directory):
    directory.mkdir(parents=True,exist_ok=True)
    if (directory/"ready.json").is_file():
        return
    model=onnx.load(MODELS/"bn3.onnx")
    graph=model.graph
    nodes=list(graph.node)
    cut=next(i for i,n in enumerate(nodes) if n.op_type=="Conv")
    inp=nodes[cut].input[0]
    stft=next(n for n in nodes[:cut] if n.op_type=="STFT")
    init={i.name:numpy_helper.to_array(i) for i in graph.initializer}
    step=int(init[stft.input[1]].item())
    win=init[stft.input[2]]
    assert step==512 and len(win)==2048
    np.save(directory/"hann.npy",win)
    spec=stft.output[0]
    shape=[WIDTH,3,225,469]
    def export(name,part,inputs,outputs,extras=()):
        keys={i for node in part for i in node.input}
        data=[i for i in graph.initializer if i.name in keys]+list(extras)
        sub=helper.make_model(helper.make_graph(part,name,inputs,outputs,data),opset_imports=model.opset_import)
        sub.ir_version=model.ir_version
        onnx.save(sub,directory/(name+".onnx"))
    export("frontend",[n for n in nodes[:cut] if n is not stft],list(graph.input)+[
        helper.make_tensor_value_info(spec,TensorProto.FLOAT,[None,313,1025,2])],
        [helper.make_tensor_value_info(inp,TensorProto.FLOAT,[None,*shape[1:]])])
    for n in nodes[cut:]:
        if n.op_type=="Conv" and n.input[1]=="_avg_kernel":
            assert init["_avg_kernel"].shape==(1280,1,3) and np.all(init["_avg_kernel"]==np.float32(1/3))
            n.CopyFrom(helper.make_node("AveragePool",[n.input[0]],list(n.output),name=n.name,kernel_shape=[3],
                                        strides=[1],pads=[1,1],count_include_pad=1))
    export("backbone",nodes[cut:],[helper.make_tensor_value_info(inp,TensorProto.FLOAT,shape)],list(graph.output),
           [numpy_helper.from_array(np.array([WIDTH],dtype=np.int64),"val_0")])
    write(directory/"ready.json",dict(model=digest(MODELS/"bn3.onnx"),frontend=digest(directory/"frontend.onnx"),
                                      backbone=digest(directory/"backbone.onnx"),spec=spec))


class Fast:
    def __init__(self):
        self.dir=WORK/"split-fp32-v1"
        convert(self.dir)
        proof=read(self.dir/"ready.json")
        assert proof["model"]==read(VOCAB)["model_sha256"]
        for role in ("frontend","backbone"):
            assert digest(self.dir/(role+".onnx"))==proof[role]
        self.spec=proof["spec"]
        self.win=np.load(self.dir/"hann.npy")
        opt=ort.SessionOptions()
        opt.intra_op_num_threads=2
        opt.inter_op_num_threads=1
        self.front=ort.InferenceSession(str(self.dir/"frontend.onnx"),opt,providers=["CPUExecutionProvider"])
        cache=self.dir/"gpu-cache"
        cache.mkdir(exist_ok=True)
        self.net=ov.Core().compile_model(self.dir/"backbone.onnx","GPU",
                                          {"INFERENCE_PRECISION_HINT":"f32","EXECUTION_MODE_HINT":"ACCURACY","CACHE_DIR":str(cache)})
        self.req=self.net.create_infer_request()

    def run(self,audio):
        padded=np.pad(audio,((0,0),(1024,1024)),mode="reflect")
        frames=np.lib.stride_tricks.sliding_window_view(padded,2048,axis=1)[:,::512,:]
        fft=rfft(frames*self.win,axis=2,workers=2)
        spec=fft.view(np.float32).reshape(*fft.shape,2)
        inp=self.front.run(None,{"input":audio,self.spec:spec})[0]
        if len(inp)<WIDTH:
            inp=np.pad(inp,((0,WIDTH-len(inp)),(0,0),(0,0),(0,0)))
        vals=self.req.infer([inp],share_inputs=True)
        out={o.any_name:a[:len(audio)] for o,a in vals.items()}
        return out["predictions"],out["embeddings"]


def qualify(engine,ref,dev):
    # Select recordings using source, duration and manifest order alone, before inspecting outputs.
    seen=set()
    waves=[]
    ids=[]
    for r in dev:
        if r["source"] in seen or r["seconds"]<2 or r["seconds"]>70:
            continue
        try:
            x=decode(r)
        except ImportError:
            continue
        z=np.zeros(SIZE,np.float32)
        part=x[max(0,(len(x)-SIZE)//2):][:SIZE]
        z[:len(part)]=part
        waves.append(z)
        seen.add(r["source"])
        ids.append(r["id"])
        if len(waves)==WIDTH:
            break
    wave=np.stack(waves)
    p,e=engine.run(wave)
    p0,e0=ref.session.run(["predictions","embeddings"],{"input":wave})
    cos=np.sum(e*e0,axis=1)/np.maximum(np.linalg.norm(e,axis=1)*np.linalg.norm(e0,axis=1),1e-15)
    proof=dict(files=ids,max_abs_score=float(np.abs(p-p0).max()),max_cosine_distance=float(np.max(1-cos)),
               max_abs_embedding=float(np.abs(e-e0).max()),threshold_disagreements=int(np.sum((p>=.25)!=(p0>=.25))))
    print("FP32 parity",proof,flush=True)
    if len(waves)<10 or not np.isfinite(p).all() or proof["max_abs_score"]>.0002 or proof["max_cosine_distance"]>.00002 or proof["threshold_disagreements"]:
        raise ValueError("Reference check failed")
    write(engine.dir/"qualification.json",proof)


def accelerate():
    v=read(VOCAB)
    rows=[r for r in read(PANEL)["rows"] if r["fold"]!=5]
    out=WORK/"development-gpu"
    out.mkdir(exist_ok=True)
    eng=Fast()
    ref=Extractor(v)
    qualify(eng,ref,rows)
    classes=np.array(v["adapt"])
    bird=np.array(v["bird"])
    total=0
    # A native cache may already exist. Prefer native features when both representations exist.
    pending=[]
    segments=[]
    def flush():
        nonlocal total
        if not segments:
            return
        wave=np.stack(segments)
        valid=np.ptp(wave,axis=1)>0
        pred,emb=eng.run(wave)
        near=valid & np.any(abs(pred[:,bird]-.25)<.00025,axis=1)
        if near.any():
            pred[near],emb[near]=ref.session.run(["predictions","embeddings"],{"input":wave[near]})
        pred[~valid]=0
        emb[~valid]=0
        if not np.isfinite(pred).all() or not np.isfinite(emb).all():
            raise ValueError("Nonfinite BirdNET features")
        for j,(item,idx) in enumerate(pending):
            item["emb"][idx]=emb[j]
            item["prob"][idx]=pred[j,item["cols"]]
            active=bird[pred[j,bird]>=.25]
            item["active_w"].extend([idx]*len(active))
            item["active_c"].extend(active)
            if idx+1==len(item["start"]):
                dst=item.pop("dst")
                item.pop("cols")
                for k in ("active_c","active_w"):
                    item[k]=np.asarray(item[k],np.int32)
                tmp=dst.with_suffix(".partial")
                with tmp.open("wb") as file:
                    np.savez(file,**item)
                tmp.replace(dst)
                total+=1
                if total%250==0:
                    print(f"GPU extracted {total} originals",flush=True)
        pending.clear()
        segments.clear()
    for r in reversed(rows):
        dst=out/(r["sha"]+".npz")
        if dst.exists() or (WORK/"development"/dst.name).exists():
            continue
        try:
            x=decode(r)
        except ImportError:
            continue
        last=max(0,len(x)-SIZE)
        starts=np.unique(np.r_[np.arange(0,last+1,SIZE//2,dtype=np.int64),last])
        target=set(r["labels"])|{e[2] for e in r["events"]}
        extras=sorted({v["names"][n] for n in target if n in v["names"]}-set(classes))
        cols=np.r_[classes,np.asarray(extras,np.int32)]
        item=dict(dst=dst,start=starts/32000,seconds=np.array(len(x)/32000),extra=np.asarray(extras,np.int32),cols=cols,
                  emb=np.empty((len(starts),1280),np.float32),prob=np.empty((len(starts),len(cols)),np.float32),active_w=[],active_c=[])
        for i,t in enumerate(starts):
            wave=x[t:t+SIZE]
            segments.append(np.pad(wave,(0,SIZE-len(wave))))
            pending.append((item,i))
            if len(segments)==WIDTH:
                flush()
    flush()
    print("GPU completed",total,flush=True)


if __name__=="__main__":
    accelerate()
