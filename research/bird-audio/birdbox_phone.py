"""Reproduce the two BirdBox 2.1 detectors on the frozen Faunavia phone panels."""
import argparse
import csv
import gzip
import json
import math
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from birdcode_phone import HERE, aliases, load, panel, save, verify


MODELS = {
    "Just-Bird": "f1ef6d3f143d044a4c348ec9434ca9336011814739ad2f9a2f32000263faa9a3",
    "Birds-With-Labels": "7167e9e67733f3def876c9a54b1c4fcb3f390e2db33110f88bc250e3a8190ee6",
}


def run(args):
    import soundfile as sf
    import torch
    from inference.detect_birds import BirdCallDetector, resolve_conf
    from inference.utils.spectrogram_render import render_spectrogram_image
    detectors = {}
    for name, digest in MODELS.items():
        path = args.weights / (name + "_fp32.pt")
        verify(path, digest)
        detectors[name] = BirdCallDetector(str(path), name, resolve_conf(name), verbose=False)
    torch.set_num_threads(4)
    first, second = detectors.values()
    assert first._render_kwargs() == second._render_kwargs() and first.settings == second.settings
    sources = list(panel(args))
    for i, (row, path, positive) in enumerate(sources, 1):
        destination = args.output / (row["id"] + ".json")
        if destination.exists():
            saved = json.loads(destination.read_text(encoding="utf-8"))
            assert saved["sha256"] == row["sha256"] and set(saved["models"]) == set(MODELS)
            continue
        verify(path, row["sha256"])
        audio, rate = first.load_audio(str(path))
        sec = len(audio) / rate
        assert abs(sec-sf.info(path).duration) < 1e-8
        clips = first.process_audio_to_clips(audio, rate)
        if not clips:
            raise ValueError(f"No usable windows: {path}")
        raw = {name: [] for name in MODELS}
        with tempfile.TemporaryDirectory(dir=args.output) as tmp:
            for begin in range(0, len(clips), 8):
                group = clips[begin:begin+8]
                images = [str(Path(tmp) / f"{j}.png") for j in range(len(group))]
                for clip, image in zip(group, images, strict=True):
                    render_spectrogram_image(clip["pcen"], image, **first._render_kwargs())
                for name, detector in detectors.items():
                    predictions = detector.model(images, **detector._yolo_batch_kwargs(len(group)))
                    for pred, clip in zip(predictions, group, strict=True):
                        raw[name].extend(detector._parse_box_detections(pred, clip))
        out = {}
        for name, detector in detectors.items():
            merged = detector.merge_overlapping_detections(
                raw[name], merge_mode="reconstruct", file_end=max(c["end_time"] for c in clips))
            out[name] = {stage:[{k:(v.item() if hasattr(v,"item") else v) for k,v in d.items()}
                                for d in detections]
                         for stage,detections in (("raw",raw[name]),("merged",merged))}
        save(destination, dict(id=row["id"], sha256=row["sha256"], seconds=sec, clips=len(clips), models=out))
        if positive or i % 25 == 0:
            print(f"{i}/{len(sources)}  {row['id']}  {len(clips)} windows", flush=True)


def canonical(name):
    name = {"Phylloscopus sibillatrix": "Phylloscopus sibilatrix"}.get(name, name)
    return aliases().get(name, name)


def annotations(args):
    by_id = defaultdict(list)
    with (args.phones / "ceb-xc.csv").open(encoding="utf-8-sig", newline="") as stream:
        for r in csv.DictReader(stream):
            if r["label_status"] == "valid" and all(r[k] for k in ("start_time","end_time","low_freq","high_freq")):
                box = [float(r[k]) for k in ("start_time","end_time","low_freq","high_freq")]
                by_id[r["filepath"]].append((canonical(r["scientific_name"]), box))
    for r in json.loads((args.phones / "candidates.json").read_text(encoding="utf-8")):
        for a in r["anns"]:
            box = [a.get(k) for k in ("start_time","end_time","frequency_low","frequency_high")]
            if all(x is not None for x in box):
                by_id[r["xc"]].append((canonical(a["scientific_name"]), box))
    return by_id


def reference_box(row, role, sources):
    start, end = row[role+"_event_s"]
    boxes = {tuple(b) for name, b in sources[row.get("member", row["id"])]
             if name == canonical(row[role]) and abs(start-b[0]) < 1e-5 and abs(end-b[1]) < 1e-5}
    if len(boxes) != 1:
        raise ValueError(f"{row['id']} {role}: expected a single reference, found {boxes}")
    rect = list(boxes.pop())
    assert rect[0]<rect[1] and 0<=rect[2]<rect[3]
    return rect


def area(box):
    return (box[1]-box[0]) * (box[3]-box[2])


def intersection(a,b):
    return max(0, min(a[1],b[1])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[2],b[2]))


def iou(a,b):
    shared = intersection(a,b)
    return shared / (area(a)+area(b)-shared)


def match(boxes, primary, target, correct_codes):
    start, end = max(primary[0],target[0]), min(primary[1],target[1])
    best = {}
    for det in boxes:
        rect = [det[k] for k in ("time_start","time_end","freq_low_hz","freq_high_hz")]
        during_overlap = min(rect[1],end) - max(rect[0],start)
        if area(rect) <= 0 or during_overlap <= 0:
            continue
        secondary_iou, focal_iou = iou(rect,target), iou(rect,primary)
        if secondary_iou<=focal_iou:
            continue
        correct = det["species"] in correct_codes
        for k in (("box","named") if correct else ("box",)):
            if secondary_iou > best.get(k,{}).get("iou",0):
                best[k] = dict(iou=secondary_iou, focal_iou=focal_iou, rect=rect, code=det["species"],
                               overlap_fraction=during_overlap / (end-start),
                               confidence=det.get("confidence",det.get("max_confidence")))
    return dict(best=best)


def noise_grid(boxes, seconds, names, generic=False):
    grid = [set() for _ in range(math.ceil(seconds/5))]
    for d in boxes:
        name = "bird" if generic else names.get(d["species"])
        if not name:
            continue
        start, end = max(0,d["time_start"]), min(seconds,d["time_end"])
        if start<end:
            for j in range(int(start//5), math.ceil(end/5)):
                grid[j].add(name)
    return grid


def event_count(grid):
    previous = set()
    total = 0
    for current in grid:
        total += len(current-previous)
        previous = current
    return total


def summarize(args):
    import config
    import numpy as np
    taxonomy = config.get_species_mapping("Birds-With-Labels")
    names = {code: canonical(taxonomy["ebird_to_name"][code].split("_")[0])
             for code in taxonomy["id_to_ebird"].values() if code!="????"}
    assert len(names)==632
    historic = load("birdcode-phone-results.json")
    pos_ref = {r["id"]:r["baseline"] for r in historic["positives"]}
    neg_ref = {r["id"]:r for r in historic["negatives"]}
    with gzip.open(HERE / "onset_predictions.jsonl.gz","rt", encoding="utf-8") as lines:
        native_grid = {r["id"]:[{canonical(name) for name in w["branches"]["birdnet"]["active"]}
                                for w in r["windows"]] for r in map(json.loads,lines) if r["id"] in neg_ref}
    sources = annotations(args)
    positives, negatives = [], []
    for r, _, positive in panel(args):
        prediction = json.loads((args.output/(r["id"]+".json")).read_text(encoding="utf-8"))
        assert prediction["sha256"] == r["sha256"] and prediction["id"] == r["id"]
        models = prediction["models"]
        if positive:
            primary, target = (reference_box(r,k,sources) for k in ("focal","secondary"))
            codes = sorted(k for k,v in names.items() if v==canonical(r["secondary"]))
            scores = {m:{stage:match(boxes,primary,target,codes) for stage,boxes in preds.items()}
                      for m,preds in models.items()}
            positives.append(dict(id=r["id"], sha256=r["sha256"], source=r["labels"], focal=r["focal"],
                                  secondary=r["secondary"], focal_box=primary, target_box=target,
                                  known_codes=codes, native=pos_ref[r["id"]]["birdnet"]["second"], scores=scores))
            continue
        sec = prediction["seconds"]
        assert abs(neg_ref[r["id"]]["seconds"]-sec)<1e-8
        bwl = models["Birds-With-Labels"]
        named = noise_grid(bwl["raw"],sec,names)
        generic = noise_grid(models["Just-Bird"]["raw"],sec,{},generic=True)
        unknown = noise_grid(bwl["raw"],sec,{"????":"unknown"})
        full = [a|b for a,b in zip(named,unknown,strict=True)]
        joined = [a|b for a,b in zip(named,native_grid[r["id"]],strict=True)]
        native_presence = [{"bird"} if labels else set() for labels in native_grid[r["id"]]]
        assert event_count(native_grid[r["id"]]) == neg_ref[r["id"]]["birdnet"], r["id"]
        negatives.append(dict(id=r["id"],sha256=r["sha256"],seconds=sec,birdnet=neg_ref[r["id"]]["birdnet"],
                              head=neg_ref[r["id"]]["head"],birdcode=neg_ref[r["id"]]["birdcode"],
                              native_presence=event_count(native_presence),
                              generic=event_count(generic),named=event_count(named),unknown=event_count(unknown),
                              all_labels=event_count(full),union=event_count(joined),
                              merged_named_grid=event_count(noise_grid(bwl["merged"],sec,names)),
                              generic_merged=len(models["Just-Bird"]["merged"]),
                              named_merged=sum(d["species"]!="????" for d in bwl["merged"])))
    assert len(positives)==39 and sum(r["native"] for r in positives)==30 and len(negatives)==400
    recaps = {}
    for stage in ("raw","merged"):
        for threshold in (.5,.25):
            for group, rows in (("missed",[r for r in positives if not r["native"]]),("retained",[r for r in positives if r["native"]]),("all",positives)):
                measures = {}
                for model, role in (("Just-Bird","box"),("Birds-With-Labels","box"),("Birds-With-Labels","named")):
                    hits = [r["id"] for r in rows if r["scores"][model][stage]["best"].get(role,{}).get("iou",0)>=threshold]
                    measures[model+"/"+role] = hits
                recaps[f"{group}/{stage}/{threshold}"] = measures
    duration = sum(n["seconds"] for n in negatives)/60
    false = {k:dict(events=sum(n[k] for n in negatives),files=sum(n[k]>0 for n in negatives))
             for k in negatives[0] if k not in ("id","sha256","seconds")}
    boot = np.random.default_rng(20261202).integers(0,400,(10000,400))
    exposure = np.array([n["seconds"]/60 for n in negatives])[boot].sum(axis=1)
    for key in ("named","union"):
        delta = np.array([n[key]-n["birdnet"] for n in negatives])
        false[key]["delta_ci95_per_min"] = np.quantile(delta[boot].sum(axis=1)/exposure,[.025,.975]).tolist()
    report = dict(release="v2.1.0", model_sha256=MODELS, confidence={"Just-Bird":.15,"Birds-With-Labels":.2},
                  nms_iou=.7,reference_iou=.5,negative_minutes=duration,summary=recaps,false_counts=false,
                  positives=positives, negatives=negatives)
    save(HERE/"birdbox-phone-results.json",report)
    print(json.dumps(dict(missed=recaps["missed/raw/0.5"],false_counts=false),indent=2))


def plot(args):
    """Render the nine historical misses with the actual audio, references and predictions."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import soundfile as sf
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    from scipy.signal import stft
    manifest = {r["id"]:r for r in load("phone-xc.json")}
    rows = [r for r in load("birdbox-phone-results.json")["positives"] if not r["native"]]
    fig, axes = plt.subplots(3,3,figsize=(14,9.5), constrained_layout=True)
    colors = ["#bec6ce", "#20dfeb", "#ffae25", "#fb63cf"]
    styles = [":", "-", "--", "-."]
    for ax,r in zip(axes.flat,rows,strict=True):
        primary, ref = r["focal_box"], r["target_box"]
        row = manifest[r["id"]]
        path = args.phones / row.get("member",r["id"])
        with sf.SoundFile(path) as audio:
            rate = audio.samplerate
            start = max(0, ref[0]-.45)
            end = min(len(audio)/rate, ref[1]+.45)
            first = int(start*rate)
            audio.seek(first)
            wave = audio.read(int(end*rate)-first,always_2d=True,dtype="float32").mean(axis=1)
        integer = min(512,len(wave))
        freq,t,spec = stft(wave,fs=rate,nperseg=integer,noverlap=integer*3//4)
        db = 20*np.log10(np.maximum(np.abs(spec),1e-10))
        jb = r["scores"]["Just-Bird"]["raw"]["best"].get("box",{})
        named = r["scores"]["Birds-With-Labels"]["raw"]["best"].get("named",{})
        species_box = named.get("rect") if named.get("iou",0) >= .5 else None
        upper_frequency = max(ref[3], species_box[3] if species_box else ref[3])
        ymax = min(rate/2,max(3500,upper_frequency*1.17))
        ceiling = np.percentile(db[freq<=ymax],99.8)
        ax.pcolormesh(t+first/rate,freq/1000,db,cmap="gray",shading="auto",vmin=ceiling-48,vmax=ceiling)
        ax.hlines(ymax*.97/1000,max(primary[0],ref[0]),min(primary[1],ref[1]),color="#63e197",linewidth=3)
        for i,box in enumerate([primary,ref,jb.get("rect"),species_box]):
            if box:
                ax.add_patch(Rectangle((box[0],box[2]/1000),box[1]-box[0],(box[3]-box[2])/1000,
                                       fill=False,edgecolor=colors[i],linestyle=styles[i],linewidth=1.8))
        ax.set(xlim=(start,end),ylim=(0,ymax/1000),xlabel="Tempo (s)",ylabel="Frequenza (kHz)")
        ax.set_title(f"{r['id']}  ·  {r['secondary']}\nIoU Just-Bird {jb.get('iou',0):.2f}",fontsize=10)
    fig.suptitle("La seconda voce nei nove audio persi da BirdNET",fontsize=17)
    legend = [Line2D([0],[0],color=c,linestyle=s,linewidth=2.3) for c,s in zip(colors,styles)]
    legend.append(Line2D([0],[0],color="#63e197",linewidth=3))
    fig.legend(legend,["Prima specie annotata","Seconda specie annotata","Miglior riquadro Just-Bird",
                       "Riquadro e specie corretti (IoU ≥ 0,50)","Durata della sovrapposizione annotata"],loc="outside lower center",ncol=3)
    fig.savefig(HERE/"birdbox-nove-riquadri.png",dpi=145,bbox_inches="tight")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("run", "summarize", "plot"))
    for name in ("source", "phones", "noise", "weights", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.source / "src"))
    args.output.mkdir(parents=True, exist_ok=True)
    if args.task == "run":
        run(args)
    elif args.task == "summarize":
        summarize(args)
    else:
        plot(args)


if __name__ == "__main__":
    main()
