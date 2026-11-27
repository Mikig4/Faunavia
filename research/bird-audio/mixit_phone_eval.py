"""Calibrate score caps on four phones, then evaluate the frozen rule on other phones."""
import argparse
import json
import math
from pathlib import Path

from mixit_phone_scores import panels
from observation_adding_pilot import RESEARCH, load_json

BASE = 0.25
CAPS = (1, 1.5, 2, 3, 5, 10, 25, 51, None)


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def read_windows(cache, groups):
    archive = {}
    for line in (RESEARCH / "finetune-predictions.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        archive[row["file"], row["start"]] = row
    output = []
    for group, records in groups.items():
        for rec in records:
            data = load_json(cache / (Path(rec["file"]).stem + ".json"))
            if data["sha256"] != rec["sha256"] or len(data["scores"]) != len(rec["windows"]):
                raise ValueError(f"Cache does not match manifest: {rec['file']}")
            minute = sorted(set().union(*rec["windows"]))
            for j, (truth, scores) in enumerate(zip(rec["windows"], data["scores"])):
                saved = archive[rec["file"], 5*j]
                raw = {name for name, original, stem in scores if original >= BASE}
                if raw != set(saved["raw"]["proposed"]) or truth != saved["truth"]:
                    raise ValueError(f"Baseline mismatch in {rec['file']} at {5*j}s")
                row = dict(file=rec["file"], device=rec["device"], panel=group, start=5*j,
                           truth=truth, minute=minute, scores=scores)
                if j == rec["second"] // 5:
                    row.update(second=rec["secondary"], companion=rec["companion"])
                    if not {row["second"], row["companion"]} <= set(truth):
                        raise ValueError("Pair missing from annotations")
                output.append(row)
    return output


def fused(row, cap):
    by_name = {}
    for name, raw, stem in row["scores"]:
        limited = stem if cap is None else min(stem, cap * raw)
        by_name[name] = max(raw, limited, by_name.get(name, 0))
    return by_name


def decisions(row, cap, threshold):
    return {name for name, s in fused(row, cap).items() if s >= threshold}


def summarize(rows, cap, threshold):
    counts = dict(windows=len(rows), pairs=0, second=0, both=0, gained=0, lost=0,
                  tp=0, fp=0, fp_absent_minute=0)
    for r in rows:
        found = decisions(r, cap, threshold)
        truth = set(r["truth"])
        counts["tp"] += len(found & truth)
        counts["fp"] += len(found - truth)
        counts["fp_absent_minute"] += len(found - set(r["minute"]))
        if "second" in r:
            hit = r["second"] in found
            before = r["second"] in decisions(r, 1, BASE)
            counts["pairs"] += 1
            counts["second"] += hit
            counts["both"] += hit and r["companion"] in found
            counts["gained"] += hit and not before
            counts["lost"] += before and not hit
    return counts


def calibrate(rows):
    budget = summarize(rows, 1, BASE)["fp"]
    grid = []
    for cap in CAPS:
        errors = sorted((s for r in rows for n, s in fused(r, cap).items()
                         if s >= BASE and n not in r["truth"]), reverse=True)
        threshold = math.nextafter(errors[budget], math.inf) if len(errors) > budget else BASE
        grid.append(dict(cap=cap, threshold=threshold, **summarize(rows, cap, threshold)))
    def key(result):
        return (-result["second"], result["fp"], result["cap"])
    finite = [m for m in grid if m["cap"] is not None]
    return dict(budget=budget, devices=sorted({r["device"] for r in rows}),
                winner=min(finite, key=key), capped_candidate=min(finite[1:], key=key),
                uncapped=grid[-1], grid=grid)


def evaluate(rows, lock):
    cal = [r for r in rows if r["panel"] == "cal"]
    if calibrate(cal) != lock:
        raise ValueError("Calibration data/configuration do not reproduce the frozen settings")
    methods = {"raw": (1, BASE), "selected": (lock["winner"]["cap"], lock["winner"]["threshold"]),
               "capped": (lock["capped_candidate"]["cap"], lock["capped_candidate"]["threshold"]),
               "uncapped": (None, lock["uncapped"]["threshold"]), "uncapped_at_base": (None, BASE)}
    def totals(selected):
        results = {}
        for name, params in methods.items():
            counts = summarize(selected, *params)
            added = dropped = 0
            for row in selected:
                before = decisions(row, 1, BASE).difference(row["truth"])
                after = decisions(row, *params).difference(row["truth"])
                added += len(after - before)
                dropped += len(before - after)
            counts.update(fp_added=added, fp_dropped=dropped)
            results[name] = counts
        return results
    results = {p: totals([r for r in rows if r["panel"] == p]) for p in panels()}
    test = [r for r in rows if r["panel"] == "test"]
    by_device = {d: totals([r for r in test if r["device"] == d]) for d in sorted({r["device"] for r in test})}
    return dict(methods={name: list(params) for name, params in methods.items()},
                panels=results, test_by_device=by_device)


def replay(predictions):
    records = {r["file"]: (p, r) for p, members in panels().items() for r in members}
    rows = [json.loads(line) for line in predictions.read_text(encoding="utf8").splitlines()]
    expected = {(f, 5*j) for f, (_, rec) in records.items() for j in range(len(rec["windows"]))}
    if len(rows) != len(expected) or {(r["file"], r["start"]) for r in rows} != expected:
        raise ValueError("Missing or duplicated prediction windows")
    for r in rows:
        panel, rec = records[r["file"]]
        pair_window = rec["second"] // 5 == r["start"] // 5
        if (r["panel"] != panel or r["device"] != rec["device"] or r["truth"] != rec["windows"][r["start"] // 5]
                or r.get("second") != (rec["secondary"] if pair_window else None)
                or r.get("companion") != (rec["companion"] if pair_window else None)):
            raise ValueError(f"Archived metadata mismatch in {r['file']} at {r['start']}s")
        r["minute"] = sorted(set().union(*rec["windows"]))
    return rows


def write_predictions(path, rows):
    with path.open("w", encoding="utf8") as fd:
        for r in rows:
            # The retained class scores reproduce every evaluated method at thresholds >= BASE.
            fd.write(json.dumps({k: v for k, v in r.items() if k != "minute"}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["cal", "evaluate", "replay"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    locked = args.output / "mixit-cap-calibration.json"
    results = args.output / "mixit-cap-results.json"
    predictions = args.output / "mixit-cap-predictions.jsonl"
    if args.stage != "replay" and not args.cache:
        parser.error("--cache is required for cal and evaluate")
    if args.stage == "cal":
        result = calibrate(read_windows(args.cache, {"cal": panels()["cal"]}))
        save(locked, result)
        print(json.dumps(result["winner"]))
    elif args.stage == "evaluate":
        rows = read_windows(args.cache, panels())
        save(results, evaluate(rows, load_json(locked)))
        write_predictions(predictions, rows)
    elif evaluate(replay(predictions), load_json(locked)) != load_json(results):
        raise ValueError("Archived results differ from replay")
    else:
        print("Calibration and all held-out metrics reproduced.")
