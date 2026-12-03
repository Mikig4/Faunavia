"""Replay the frozen segmented BirdNET head on the historical phones and Warblr controls."""
import argparse
import gzip
import json
import math
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.special import expit

from birdcode_phone import load, panel, save, verify
from evaluate import mono, table
from head_features import canonical, windows_for_audio
from recognize_phone import species_events
from segmented_experiment import LOCK, active_decisions, load_locked
from segmented_features import Extractor, MODELS, SIZE
from segmented_head import adjusted, logits
from segmented_panel import HERE, PANEL, digest, read


def windows(samples, rate, starts):
    return list(windows_for_audio(samples, starts=starts, sample_rate=rate, clip_id="historical",
                                  group_id="", split="test", domain="phone"))


class Comparison:
    def __init__(self):
        self.lock, self.w, self.vocab = load_locked()
        self.model = Extractor(self.vocab)
        verify(MODELS / "bn3.csv", self.vocab["label_sha256"])
        self.labels = [canonical(r["scientific_name"] or r["common_name"]) for r in table(MODELS / "bn3.csv")]
        self.columns = {int(code): i for i, code in enumerate(self.w["adapt"]) if self.w["valid"][i]}

    def infer(self, wins, target=None):
        wave = np.zeros((len(wins), SIZE), np.float32)
        for i, win in enumerate(wins):
            wave[i, :len(win.samples)] = win.samples
        valid = np.ptp(wave, axis=1) > 0
        prob = np.zeros((len(wins), len(self.labels)), np.float32)
        emb = np.zeros((len(wins), 1280), np.float32)
        if valid.any():
            prob[valid], emb[valid] = self.model.session.run(["predictions", "embeddings"], {"input": wave[valid]})
        if not (np.isfinite(prob).all() and np.isfinite(emb).all()):
            raise ValueError("Nonfinite BirdNET output")
        birds = self.model.birds
        row, col = np.where(prob[:, birds] >= self.lock["native_threshold"])
        data = dict(prob=prob[:, self.w["adapt"]], active_w=row, active_c=birds[col])
        delta = adjusted(data["prob"], emb, self.w["weight"], self.w["bias"], self.w["valid"])
        native, head = active_decisions(data, self.w, delta, self.lock)
        result = [dict(start=w.start_sec, end=w.end_sec,
                       branches={b: dict(active=[]) for b in ("birdnet", "head")}) for w in wins]
        for branch, pairs in (("birdnet", native), ("head", head)):
            for i, code in pairs:
                result[i]["branches"][branch]["active"].append(self.labels[code])
        for i, out in enumerate(result):
            for branch in out["branches"].values():
                branch["active"] = sorted(set(branch["active"]))
            if target is not None:
                name = self.labels[target]
                base = float(prob[i, target])
                head_score = base
                if target in self.columns:
                    head_score = float(expit(logits(prob[i, target]) + self.lock["scale"] * delta[i, self.columns[target]]))
                for branch, score in (("birdnet", base), ("head", head_score)):
                    decision = out["branches"][branch]
                    decision.update(score=score, second=name in decision["active"])
        return result


def positive_result(model, row, samples, rate, historic):
    baseline = historic["baseline"]
    start = max(row["focal_event_s"][0], row["secondary_event_s"][0])
    end = min(row["focal_event_s"][1], row["secondary_event_s"][1], len(samples) / rate)
    if not (end > start and abs(start - historic["start"]) < .0001 and abs(end - historic["end"]) < .0001):
        raise ValueError(f"Annotation mismatch {row['id']}")
    original, = windows(samples, rate, [baseline["start"]])
    # Mask on the original sampling grid, before filtering/resampling. A sample at end is excluded.
    masked = np.zeros_like(samples)
    a, b = math.ceil(start * rate), math.ceil(end * rate)
    masked[a:b] = samples[a:b]
    starts = [baseline["start"]]
    if start < original.start_sec - 1 / rate or end > original.end_sec + 1 / rate:
        # Cover the full intersection even when it extends beyond the historical window.
        starts.extend(np.arange(start, max(start, end - 5), 5).tolist())
        starts.append(max(start, end - 5))
    isolated = windows(masked, rate, sorted(set(starts)))
    code = model.vocab["names"][row["secondary"]]
    outside = samples.copy()
    outside[a:b] = 0
    outside_window, = windows(outside, rate, [baseline["start"]])
    original_out, outside_out, *isolated_out = model.infer([original, outside_window, *isolated], target=code)
    if original_out["branches"]["birdnet"]["active"] != sorted(baseline["birdnet"]["active"]):
        raise ValueError(f"Historical species mismatch {row['id']}")
    assert original_out["branches"]["birdnet"]["second"] == baseline["birdnet"]["second"]
    return dict(id=row["id"], sha256=row["sha256"], focal=row["focal"], secondary=row["secondary"],
                adapted=code in model.columns, overlap=[start, end], historical=original_out,
                isolated=isolated_out, outside_only=outside_out,
                isolated_second={b: any(w["branches"][b]["second"] for w in isolated_out)
                                 for b in ("birdnet", "head")})


def summary(pos, neg):
    def hits(r, b):
        return r["historical"]["branches"][b]["second"]

    missed = [r for r in pos if not hits(r, "birdnet")]
    detected = [r for r in pos if hits(r, "birdnet")]
    gained = [r for r in missed if hits(r, "head")]
    return dict(missed=len(missed), detected=len(detected), gained=[r["id"] for r in gained],
                lost=[r["id"] for r in detected if not hits(r, "head")],
                confirmed_gains=[r["id"] for r in gained if r["isolated_second"]["head"]],
                isolated={g: {b: [r["id"] for r in rows if r["isolated_second"][b]] for b in ("birdnet", "head")}
                          for g, rows in (("missed", missed), ("detected", detected))},
                false_events={b: sum(r[b] for r in neg) for b in ("birdnet", "head")},
                false_files={b: sum(r[b] > 0 for r in neg) for b in ("birdnet", "head")},
                newly_flagged=sum(r["head"] > 0 and r["birdnet"] == 0 for r in neg),
                cleared=sum(r["birdnet"] > 0 and r["head"] == 0 for r in neg),
                increased=sum(r["head"] > r["birdnet"] for r in neg),
                reduced=sum(r["head"] < r["birdnet"] for r in neg),
                minutes=sum(r["seconds"] for r in neg) / 60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phones", type=Path, default=HERE.parents[1] / "verification-work/phone-audio")
    parser.add_argument("--noise", type=Path, default=Path(tempfile.gettempdir()) / "faunavia-onset-v3")
    args = parser.parse_args()
    model = Comparison()
    hist = load("birdcode-phone-results.json")
    historic = {r["id"]: r for r in hist["positives"] + hist["negatives"]}
    verify(HERE / "onset_predictions.jsonl.gz", load("onset_results.json")["sha256"])
    with gzip.open(HERE / "onset_predictions.jsonl.gz", "rt", encoding="utf-8") as lines:
        archive = {r["id"]: r["windows"] for r in map(json.loads, lines) if r["id"] in historic}
    segmented_rows = read(PANEL)["rows"]
    original_ids = {r[k] for r in segmented_rows for k in ("id", "parent", "original")}
    original_hashes = {r["sha"] for r in segmented_rows}
    pos, neg = [], []
    for row, path, positive in panel(args):
        assert row["id"] not in original_ids and row["sha256"] not in original_hashes
        verify(path, row["sha256"])
        data, rate = sf.read(path, dtype="float32", always_2d=True)
        samples = mono(data)
        ref = historic[row["id"]]
        if positive:
            pos.append(positive_result(model, row, samples, rate, ref))
            continue
        old = archive[row["id"]]
        outputs = model.infer(windows(samples, rate, [w["start"] for w in old]))
        for out, expected in zip(outputs, old, strict=True):
            assert abs(out["start"] - expected["start"]) < .0001 and abs(out["end"] - expected["end"]) < .0001
            assert out["branches"]["birdnet"]["active"] == sorted(expected["branches"]["birdnet"]["active"]), row["id"]
        counts = {b: len(species_events(outputs, b)) for b in ("birdnet", "head")}
        assert counts["birdnet"] == ref["birdnet"] and abs(len(data) / rate - ref["seconds"]) < .0001
        neg.append(dict(id=row["id"], sha256=row["sha256"], seconds=ref["seconds"], windows=outputs, **counts))
        if len(neg) % 100 == 0:
            print(f"{len(pos)} historical positives and {len(neg)} Warblr controls", flush=True)
    totals = summary(pos, neg)
    assert len(pos) == 39 and len(neg) == 400 and totals["detected"] == 30
    assert totals["false_events"]["birdnet"] == 96 and totals["false_files"]["birdnet"] == 82
    save(HERE / "segmented-historical.json", dict(lock_sha256=digest(LOCK), summary=totals, positive=pos, negative=neg))
    print(json.dumps(totals, ensure_ascii=False))


if __name__ == "__main__":
    main()
