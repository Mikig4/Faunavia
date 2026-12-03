"""Reproduce the 39 paired phone comparisons and the independent Warblr noise control."""
import argparse
import csv
import gzip
import hashlib
import json
from functools import cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL_SHA = "c7cf01801ecbecc34fde2b656f50df6f69cfef3369b559d31da1cc85c6ad2e88"
THRESHOLD = 0.5
IOC_GENERA = {
    # IOC World Bird List, Taxonomic Updates. Both sister taxa remain separate in the checkpoint.
    "Pseudoalcippe abyssinica": "Sylvia abyssinica",
    "Sphenocichla humei": "Stachyris humei",
}


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def verify(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum mismatch: {path}")


def panel(args):
    positives = [r for r in load("phone-xc.json") if r.get("overlap_s", 0) >= 0.1]
    manifest = load("onset_panel.json")
    neg_ids = {r["source_id"] for r in manifest["records"] if "negative_phone" in r["panels"]}
    negatives = [r for r in manifest["sources"] if r["id"] in neg_ids]
    if len(positives) != 39 or len(negatives) != 400:
        raise ValueError("Unexpected panel size")
    for r in positives:
        yield r, args.phones / r.get("member", r["id"]), True
    for r in negatives:
        yield r, args.noise / r["audio"], False


def save(path, value):
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    staging.replace(path)


def baseline(args):
    import soundfile as sf
    from scipy.special import expit
    from head_features import (BirdnetFeatures, INPUTS, SPECTRAL_NAMES, TEMPORAL_NAMES,
                               canonical, windows_for_audio)
    from head_train import iter_logits, load_weights
    from evaluate import mono
    from recognize_phone import species_events

    reference = {r["id"]: r for r in load("audit-separation-results.json")["phone_mixit_and_remix"]}
    verify(HERE / "onset_weights.npz", load("onset_test_lock.json")["files"]["onset_weights.npz"])
    verify(HERE / "onset_predictions.jsonl.gz", load("onset_results.json")["sha256"])
    weights = load_weights(HERE / "onset_weights.npz")
    net = BirdnetFeatures(args.models)
    birds = np.flatnonzero(net.taxonomy == "Aves")
    metadata = dict(labels_names=net.labels, taxonomy=net.taxonomy, schema_version=np.array(1),
                    model_sha256=INPUTS["bn3.onnx"]["sha256"], class_sha256=INPUTS["bn3.csv"]["sha256"],
                    acoustic_names=np.array(TEMPORAL_NAMES + SPECTRAL_NAMES),
                    acoustic_families=np.array(["temporal"]*len(TEMPORAL_NAMES) + ["spectral"]*len(SPECTRAL_NAMES)))
    positives = []
    noise = {}
    with gzip.open(HERE / "onset_predictions.jsonl.gz", "rt", encoding="utf-8") as lines:
        archived = {r["id"]: r["windows"] for r in map(json.loads, lines)}
    for r, path, positive in panel(args):
        verify(path, r["sha256"])
        if not positive:
            windows = archived[r["id"]]
            noise[r["id"]] = dict(duration=windows[-1]["end"],
                                  **{b: len(species_events(windows, b)) for b in ("birdnet", "guarded")})
            continue
        ref = reference[r["id"]]
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        win = list(windows_for_audio(mono(data), sample_rate=sr, starts=[ref["start_s"]],
                                     clip_id="input", group_id="input", domain="phone", split="test"))
        features = net.infer(win) | metadata
        out = dict(id=r["id"], start=ref["start_s"], end=ref["end_s"])
        for b, logits in iter_logits(features, weights):
            if b not in ("birdnet", "guarded"):
                continue
            scores = expit(logits[0])
            active = sorted(set(net.labels[birds[scores[birds] >= .25]].tolist()))
            out[b] = dict(active=active, second=canonical(r["secondary"]) in active,
                          focal=canonical(r["focal"]) in active)
        if out["birdnet"]["second"] != ref["raw"]["at_025_second"]:
            raise ValueError(f"Historical mismatch: {r['id']}")
        positives.append(out)
    assert sum(r["birdnet"]["second"] for r in positives) == 30
    assert [sum(r[b] for r in noise.values()) for b in ("birdnet", "guarded")] == [96, 95]
    save(args.output / "baseline.json", dict(positive=positives, noise=noise))


def tuned(args):
    """Check the separately fine-tuned native head mentioned alongside the guarded head."""
    import onnxruntime as ort
    import soundfile as sf
    from evaluate import mono, table
    from head_features import canonical, windows_for_audio

    original = load("finetune-results.json")
    verify(args.tuned_model, original["training"]["model_sha256"])
    verify(args.models / "bn3.csv", load("inputs.json")["bn3.csv"]["sha256"])
    names = table(args.models / "bn3.csv")
    birds = np.array([s["taxon_group"] == "Aves" for s in names])
    species = np.array([canonical(s["scientific_name"] or s["common_name"]) for s in names])
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = 2
    settings.inter_op_num_threads = 1
    net = ort.InferenceSession(str(args.tuned_model), settings, providers=["CPUExecutionProvider"])
    target = next(n.name for n in net.get_outputs() if n.shape[-1] == len(species))
    with (HERE / "finetune-predictions.jsonl").open(encoding="utf-8") as lines:
        expected = {r["file"]:r for r in map(json.loads, lines) if r["panel"] in ("XC","CEB-XC")}
    scores = {}
    for r, path, positive in panel(args):
        verify(path, r["sha256"])
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        starts = [expected[r["id"]]["start"]] if positive else None
        windows = windows_for_audio(mono(data), clip_id="input", group_id="input", split="test",
                                    domain="phone", starts=starts, sample_rate=sr)
        previous = set()
        count = 0
        for w in windows:
            active = set()
            if np.ptp(w.samples) > 0:
                wave = np.pad(w.samples, (0,160000-len(w.samples)))[None]
                values = net.run([target], {net.get_inputs()[0].name:wave})[0][0]
                assert np.isfinite(values).all()
                active = set(species[birds & (values.astype(np.float64) >= original["threshold"])].tolist())
            count += len(active-previous)
            previous = active
        if positive:
            assert active == set(expected[r["id"]]["tuned"]["proposed"]), r["id"]
        scores[r["id"]] = dict(active=sorted(previous)) if positive else count
    save(args.output / "native-tuned.json", scores)


@cache
def aliases():
    with (HERE / "corpus10k_taxonomy_aliases.csv").open(encoding="utf-8", newline="") as stream:
        return {r["source_name"]: r["scientific_name"] for r in csv.DictReader(stream)} | IOC_GENERA


def label_indices(labels, name):
    alias = aliases()
    canonical = alias.get(name, name)
    return [i for i, label in enumerate(labels) if alias.get(label, label) == canonical]


def load_detector(args):
    import torch
    from transformers import ConvNextConfig, ConvNextModel
    from sound_event_detection.models.audioprotopnet_frame_detector import (
        AudioProtoPNetEncoder, FrameDetector, _LinearLayerWithoutNegativeConnections)

    config = json.loads((args.checkpoint / "config.json").read_text(encoding="utf-8"))
    labels = (args.checkpoint / "labels.txt").read_text(encoding="utf-8").splitlines()
    assert config["labels"] == labels and config["encoder"]["type"] == "audioprotopnet_frame"
    verify(args.checkpoint / "best_model.pt", MODEL_SHA)
    verify(args.checkpoint / "convnext-config.json", "aae81bea8a908d02f855ac5c654394a4198cb358bae0f2c0481748f8af8c1a4b")
    backbone_config = ConvNextConfig.from_json_file(str(args.checkpoint / "convnext-config.json"))
    backbone_config.num_channels = 1
    backbone = ConvNextModel(backbone_config)
    count = config["encoder"]["num_prototypes"]
    # The upstream factory replaces a temporary dense head with this sparse per-class head.
    # Construct that discarded head on meta to avoid an unused 7 GB allocation.
    proto = torch.nn.Parameter(torch.empty(count, backbone_config.hidden_sizes[-1], 1, 1, device="meta"))
    encoder = AudioProtoPNetEncoder(backbone, torch.nn.Upsample(scale_factor=2, mode="bilinear"),
                                   proto, torch.device("cpu"))
    with torch.device("meta"):
        model = FrameDetector(encoder, labels)
        model.classifier = _LinearLayerWithoutNegativeConnections(count, len(labels), bias=True)
    state = torch.load(args.checkpoint / "best_model.pt", weights_only=True, mmap=True, map_location="cpu")
    model.load_state_dict(state.get("model_state_dict", state), strict=True, assign=True)
    assert model.frame_rate == 7.6
    return model.eval()


def extract_scores(r, output, duration, labels, frame_rate, window):
    times = (np.arange(len(output)) + 0.5) / frame_rate
    start = max(r["focal_event_s"][0], r["secondary_event_s"][0])
    end = min(r["focal_event_s"][1], r["secondary_event_s"][1], duration)
    inside = (times >= start) & (times < end)
    touching = (times + .5 / frame_rate > start) & (times - .5 / frame_rate < end)
    historical = (times >= window["start_s"]) & (times < window["end_s"])
    peaks = {}
    paired = []
    for role in ("focal", "secondary"):
        indices = label_indices(labels, r[role])
        values = output[:, indices].max(axis=1) if indices else np.zeros(len(output))
        peaks[role] = dict(name=r[role], labels=[labels[k] for k in indices],
                           peak=float(values[inside].max()) if inside.any() and indices else None,
                           touching_peak=float(values[touching].max()) if touching.any() and indices else None,
                           historical_peak=float(values[historical].max()) if historical.any() and indices else None,
                           whole_file_peak=float(values.max()) if indices else None,
                           frames=[[float(t), float(v)] for t,v in zip(times[inside], values[inside])])
        paired.append(values >= THRESHOLD)
    return dict(start=start, end=end, center_frames=int(inside.sum()), **peaks,
                both_same_frame=bool(np.any(paired[0] & paired[1] & inside)))


def noise_counts(output, duration, rate, labels):
    # Count contiguous calls by species and compare on the same 5 s grid as BirdNET.
    times = (np.arange(len(output)) + .5) / rate
    active = output[times < duration] >= THRESHOLD
    times = times[times < duration]
    events = int(active[0].sum() + (active[1:] & ~active[:-1]).sum()) if len(active) else 0
    grouped = np.array([active[(times >= s) & (times < s + 5)].any(axis=0)
                        for s in range(0, int(np.ceil(duration)), 5)])
    grid_events = int(grouped[0].sum() + (grouped[1:] & ~grouped[:-1]).sum())
    proposals = [[labels[i] for i in np.flatnonzero(row)] for row in grouped]
    return dict(frame_events=events, grid_events=grid_events, any_alarm=bool(active.any()), grid=proposals)


def birdcode(args):
    import torch
    import soundfile as sf
    import librosa
    import time
    torch.set_num_threads(args.threads)
    model = load_detector(args)
    reference = {r["id"]: r for r in load("audit-separation-results.json")["phone_mixit_and_remix"]}
    if args.gpu:
        from birdcode_phone_gpu import activate
        comparison = activate(model)
        save(args.output / "gpu-verification.json", comparison)
    rows = list(panel(args))
    for i, (r, path, positive) in enumerate(rows, 1):
        result = args.output / (r["id"] + ".json")
        if result.exists():
            saved = json.loads(result.read_text(encoding="utf-8"))
            if not positive and saved.get("frame_events") == 0 and "cli_events" not in saved:
                # The CLI only merges and suppresses existing detections.
                saved["cli_events"] = 0
                save(result, saved)
            current_names = (positive and all(saved[k]["labels"] == [model.labels[j] for j in
                             label_indices(model.labels, r[k])] for k in ("focal", "secondary")))
            if (not positive and "grid" in saved and "cli_events" in saved) or (current_names and "historical_peak" in saved["secondary"]):
                continue
        started = time.monotonic()
        verify(path, r["sha256"])
        audio, sr = sf.read(path, dtype="float32", always_2d=True)
        duration = len(audio) / sr
        audio = audio.mean(axis=1)
        if sr != model.sample_rate:
            audio = librosa.resample(audio, orig_sr=sr, target_sr=model.sample_rate, scale=True, res_type="kaiser_best")
        with torch.inference_mode():
            decision = model.run(np.ascontiguousarray(audio)[None], batch_size=1, overlap=.5)
        scores = decision.predictions[0]
        if not np.isfinite(scores).all():
            raise ValueError(f"Nonfinite scores: {r['id']}")
        info = (extract_scores(r, scores, duration, model.labels, model.frame_rate, reference[r["id"]]) if positive
                else noise_counts(scores, duration, model.frame_rate, model.labels))
        if not positive:
            info["cli_events"] = 0
            if info["frame_events"]:
                from sound_event_detection.inference.lsi_postprocess_cli import postprocess_and_convert_detector_output_to_selection_table
                table = postprocess_and_convert_detector_output_to_selection_table(
                    decision, THRESHOLD, {"merge_max_gap": 1.0, "nms": {"iou_threshold": .8}})
                info["cli_events"] = len(table.strip().splitlines()) - 1
        save(result, dict(id=r["id"], sha256=r["sha256"], duration=duration, **info))
        if positive or i % 20 == 0:
            print(f"{i}/{len(rows)} {r['id']}  {time.monotonic()-started:.1f} s", flush=True)


def summarize(args):
    base = json.loads((args.output / "baseline.json").read_text(encoding="utf-8"))
    refs = {r["id"]: r for r in base["positive"]}
    tuned_native = json.loads((args.output / "native-tuned.json").read_text(encoding="utf-8"))
    with gzip.open(HERE / "onset_predictions.jsonl.gz", "rt", encoding="utf-8") as lines:
        noise_windows = {r["id"]: r["windows"] for r in map(json.loads, lines) if r["id"] in base["noise"]}
    positive = []
    noise = []
    names = aliases()
    for r, _, is_positive in panel(args):
        prediction = json.loads((args.output / (r["id"]+".json")).read_text(encoding="utf-8"))
        assert prediction["sha256"] == r["sha256"] and prediction["id"] == r["id"]
        if is_positive:
            baseline_row = refs[r["id"]]
            assert prediction["secondary"]["name"] == r["secondary"]
            prediction["baseline"] = baseline_row
            prediction["native_tuned"] = tuned_native[r["id"]]
            positive.append(prediction)
            continue
        comparison = base["noise"][r["id"]]
        assert abs(comparison["duration"] - prediction["duration"]) < 1e-8
        previous = set()
        union = 0
        for win, detected in zip(noise_windows[r["id"]], prediction["grid"], strict=True):
            now = {names.get(n, n) for n in win["branches"]["birdnet"]["active"]+detected}
            union += len(now-previous)
            previous = now
        noise.append(dict(id=r["id"], seconds=prediction["duration"], birdnet=comparison["birdnet"],
                          head=comparison["guarded"], birdcode=prediction["grid_events"],
                          frame_events=prediction["frame_events"], cli_events=prediction["cli_events"],
                          native_tuned=tuned_native[r["id"]], union=union))
    assert len(positive) == 39 and len(noise) == 400
    missed = {r["id"] for r in positive if not r["baseline"]["birdnet"]["second"]}
    known = set(refs) - missed
    statistics = {}
    for key in ("peak", "historical_peak", "touching_peak", "whole_file_peak"):
        hits = {r["id"] for r in positive if (r["secondary"][key] or 0.) >= THRESHOLD}
        statistics[key] = dict(total=len(hits), recovered=sorted(hits & missed),
                               lost=sorted(known-hits), kept=len(hits & known))
    both = sum(r["both_same_frame"] for r in positive)
    assert all(r["center_frames"] for r in positive)
    minutes = sum(r["seconds"] for r in noise)/60
    false_counts = {k:dict(events=sum(r[k] for r in noise), files=sum(r[k]>0 for r in noise))
                    for k in ("birdnet", "head", "native_tuned", "birdcode", "frame_events", "cli_events", "union")}
    boot = np.random.default_rng(20261202).integers(0, len(noise), (10000, len(noise)))
    exposure = np.array([r["seconds"]/60 for r in noise])[boot].sum(axis=1)
    for method in ("birdnet", "head", "union"):
        a = "union" if method == "union" else "birdcode"
        b = "birdnet" if method == "union" else method
        delta = np.array([r[a]-r[b] for r in noise])
        false_counts[a][f"delta_per_min_vs_{b}"] = float(delta.sum()/minutes)
        false_counts[a][f"ci95_vs_{b}"] = np.quantile(delta[boot].sum(axis=1)/exposure, [.025,.975]).tolist()
    tuned_info = load("finetune-results.json")
    report = dict(model_sha256=MODEL_SHA, checkpoint_revision="fd16e12a98360db51b4b6e9c23e29309a804661d",
                  source_revision="617c6408fdd1b56c3873ef2d17006ffbaee61783",
                  head_sha256=load("onset_test_lock.json")["files"]["onset_weights.npz"],
                  native_tuned_sha256=tuned_info["training"]["model_sha256"],
                  thresholds=dict(birdcode=THRESHOLD, birdnet=.25, head=.25, native_tuned=tuned_info["threshold"]),
                  head_file="onset_weights.npz", head_variant="guarded", frame_hz=7.6,
                  minutes_negative=minutes, both_same_frame=both, summary=statistics,
                  false_counts=false_counts, positives=positive, negatives=noise)
    save(HERE / "birdcode-phone-results.json", report)
    print(json.dumps({k:v for k,v in report.items() if k not in ("positives","negatives")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("baseline", "tuned", "birdcode", "summarize"))
    for key in ("phones", "noise", "models", "checkpoint", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--gpu", action="store_true", help="Use the locally verified FP32 prototype kernel")
    parser.add_argument("--tuned-model", type=Path, help="Local birdnet-finetuned.onnx for the tuned command")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.task == "tuned" and args.tuned_model is None:
        parser.error("tuned requires --tuned-model")
    {"baseline": baseline, "tuned": tuned, "birdcode": birdcode, "summarize": summarize}[args.task](args)
