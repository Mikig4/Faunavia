"""Score overlapping LG phone calls with BirdNET+ on the mixture and four stems."""
import argparse
import json
from pathlib import Path

import numpy as np

from observation_adding_pilot import RESEARCH, load_json, verify_sha256


def panels():
    primary = load_json(RESEARCH / "temporal-phones.json")["recordings"]
    extra = load_json(RESEARCH / "finetune-new-phones.json")
    cal = [r for r in primary if r["split"] == "cal"]
    test = [r for r in primary if r["split"] == "test"]
    devices = {r["device"] for r in cal}
    all_files = cal + test + extra
    if (len({r["sha256"] for r in all_files}) != len(all_files)
            or devices.intersection(r["device"] for r in test)
            or {r["deployment"] for r in primary}.intersection(r["deployment"] for r in extra)):
        raise ValueError("Phone partitions overlap")
    return {"cal": cal, "test": test, "extra_unseen": [r for r in extra if r["device"] not in devices],
            "extra_seen": [r for r in extra if r["device"] in devices]}


def make_separator(model, backend):
    import torch
    if backend == "torch":
        return lambda mixture: model(torch.from_numpy(mixture))[0].numpy()
    import openvino as ov
    example = torch.zeros((1, 110250), dtype=torch.float32)
    ir = ov.convert_model(model, example_input=example, input=[example.shape])
    predict = ov.Core().compile_model(ir, "GPU", {"INFERENCE_PRECISION_HINT": "f32"})
    return lambda mixture: predict(mixture[None, :])[0][0]


def score(phones, models, cache, partition, backend):
    import soundfile as sf
    import torch
    from bird_mixit_pytorch import BirdMixIT
    from adapt import canon
    from evaluate import Classifier, mono, resample, table
    from separate import SHA256, WEIGHTS, scores

    inputs = load_json(RESEARCH / "inputs.json")
    for name in ("bn3.onnx", "bn3.csv"):
        verify_sha256(models / name, inputs[name]["sha256"])
    verify_sha256(models / WEIGHTS, SHA256)
    torch.set_num_threads(4)
    model = BirdMixIT.from_pretrained(str(models.resolve()), num_sources=4).eval()
    separator = make_separator(model, backend)
    net = Classifier(models, "bn3")
    labels = [canon(n) for n in net.labels]
    birds = np.array([r["taxon_group"] == "Aves" for r in table(models / "bn3.csv")])
    cache.mkdir(parents=True, exist_ok=True)
    records = [r for group, members in panels().items() if (group == "cal") == (partition == "cal")
               for r in members]
    with torch.inference_mode():
        for index, rec in enumerate(records, 1):
            path = phones / rec["file"]
            verify_sha256(path, rec["sha256"])
            dest = cache / (path.stem + ".json")
            if dest.exists():
                cached = load_json(dest)
                if cached.get("backend", "torch") != backend or cached["sha256"] != rec["sha256"]:
                    raise ValueError(f"Use a separate cache for each backend and manifest: {dest}")
                continue
            data, rate = sf.read(path, always_2d=True, dtype="float32")
            wave = mono(data)
            raw = resample(wave, rate, 32000)[:12 * 160000]
            mix = resample(wave, rate, 22050)[:12 * 110250]
            if len(raw) != 12 * 160000 or len(mix) != 12 * 110250 or len(rec["windows"]) != 12:
                raise ValueError(f"Invalid minute: {path}")
            rows = []
            for original, mixture in zip(raw.reshape(12, -1), mix.reshape(12, -1)):
                stems = separator(mixture)
                if stems.shape != (4, 110250) or not np.allclose(stems.sum(0), mixture, atol=1e-5, rtol=1e-4):
                    raise ValueError(f"Mixture consistency failed: {path}")
                a = scores(net, original)
                batch = np.stack([resample(stem, 22050, 32000) for stem in stems])
                stem_scores = net.session.run([net.output], {net.input: batch})[0]
                if stem_scores.shape != (4, len(labels)) or not np.isfinite(stem_scores).all():
                    raise ValueError(f"Invalid BirdNET stem outputs: {path}")
                b = stem_scores.max(axis=0)
                # All evaluated cutoffs are >= 0.25. Preserve class-level pairs until after capping.
                rows.append([[labels[i], float(a[i]), float(b[i])]
                             for i in np.flatnonzero(birds & (np.maximum(a, b) >= 0.25))])
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps({"sha256": rec["sha256"], "backend": backend, "scores": rows}), encoding="utf8")
            tmp.replace(dest)
            print(f"{partition} {index}/{len(records)} {path.stem}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("phones", "models", "cache"):
        parser.add_argument(name, type=Path)
    parser.add_argument("partition", choices=["cal", "heldout"])
    parser.add_argument("--backend", choices=["torch", "openvino-gpu"], default="torch")
    args = parser.parse_args()
    score(args.phones, args.models, args.cache, args.partition, args.backend)
