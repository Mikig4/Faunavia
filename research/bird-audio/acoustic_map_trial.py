"""Calibrate, scan complete recordings, and score frozen detections in separate stages."""
import argparse
import csv
import math
import tempfile
from pathlib import Path

import numpy as np

from acoustic_map_refs import BANK, PHONES, SOURCES, WORK, media_path, species
from acoustic_maps import Matcher, STEP, audio, build
from birdcode_phone import panel, verify
from segmented_panel import HERE, digest, read, write

NOISE = Path(tempfile.gettempdir()) / "faunavia-onset-v3"
LOCK = HERE / "acoustic-map-lock.json"
PRED = HERE / "acoustic-map-peaks.json.gz"
RESULT = HERE / "acoustic-map-results.json"
FILES = [BANK, SOURCES, HERE / "acoustic_maps.py", HERE / "acoustic_map_refs.py", Path(__file__).resolve()]
BUDGET = 1.0  # False species events per minute on the separate Warblr calibration recordings.


def grid(peaks, length):
    cells = [set() for _ in range(math.ceil(length/5))]
    for name, time, *_ in peaks:
        cells[int(time//5)].add(name)
    return cells


def events(cells):
    return sum(len(names - prev) for names, prev in zip(cells, [set(), *cells[:-1]], strict=True))


def panel_files():
    args = argparse.Namespace(phones=PHONES, noise=NOISE)
    return [(r["id"], path, r["sha256"]) for r, path, _ in panel(args)]


def fixtures(matcher):
    silent, _, _ = matcher.detect(np.zeros(24000, np.float32), 1, .30)
    assert not silent
    refs = {r["id"]:r for r in read(SOURCES)["refs"]}
    checks = []
    for i, t in enumerate(matcher.entries):
        if t["species"] != "Periparus ater":
            continue
        wave, _ = audio(media_path(refs[t["id"]]))
        times, scores, _ = matcher.score(wave)
        j = round(t["start"]/STEP) + t["width"]//2
        score = float(scores[matcher.names.index(t["species"]),j])
        assert score > .999, (t, score)
        checks.append(dict(template=i, time=times[j], score=score))
    assert checks
    return checks


def calibrate():
    matcher = Matcher()
    checks = fixtures(matcher)
    roster = panel_files()
    test_ids, test_sha = {r[0] for r in roster}, {r[2] for r in roster}
    split = read(NOISE / "onset_noise_split.json")["partitions"]
    with (NOISE / "noise-source/warblr-labels.csv").open(encoding="utf-8-sig", newline="") as stream:
        absent = {r["itemid"] for r in csv.DictReader(stream) if r["hasbird"] == "0"}
    assert set(split["test"]) <= absent and set(split["test"]) <= test_ids
    thresholds = np.arange(60, 201)/200
    totals = np.zeros(len(thresholds), int)
    records, hashes, seconds = [], set(), 0
    for n, id_ in enumerate(split["calibration"], 1):
        path = NOISE / "noise-source/development/warblr" / (id_+".wav")
        sha = digest(path)
        assert id_ in absent and id_ not in test_ids and sha not in (hashes | test_sha)
        wave, duration = audio(path)
        peaks, _, _ = matcher.detect(wave, duration, thresholds[0])
        # A peak only affects its own grid cell. This compact form is exact for all thresholds.
        vals = np.full((math.ceil(duration/5), len(matcher.names)), -1, np.float32)
        for name, time, value, _ in peaks:
            w, c = int(time//5), matcher.names.index(name)
            vals[w,c] = max(vals[w,c], value)
        selected = vals[None] >= thresholds[:,None,None]
        totals += selected[:,0].sum(axis=1) + (selected[:,1:] & ~selected[:,:-1]).sum(axis=(1,2))
        hashes.add(sha)
        seconds += duration
        records.append(dict(id=id_, sha=sha, seconds=duration))
        if n % 50 == 0:
            print("Calibration", n, flush=True)
    assert len(records) == 125
    idx = np.flatnonzero(totals <= BUDGET*seconds/60)[0]
    lock = dict(files={p.name:digest(p) for p in FILES}, budget=BUDGET, floor=float(thresholds[idx]),
                calibrators=records, calibration_seconds=seconds, calibration_events=int(totals[idx]),
                sweep=[[float(t),int(v)] for t,v in zip(thresholds,totals)], template_identity_checks=checks)
    write(LOCK, lock)
    print("Frozen floor", lock["floor"], "events", totals[idx], "in minutes", seconds/60, flush=True)


def scan():
    lock = read(LOCK)
    assert all(digest(p) == lock["files"][p.name] for p in FILES)
    matcher = Matcher()
    roster = panel_files()
    refs = read(SOURCES)["refs"]
    ids, sums = {r["id"] for r in refs}, {r["sha256"] for r in refs}
    calib_sha = {r["sha"] for r in lock["calibrators"]}
    results = []
    for n, (id_, path, sha) in enumerate(roster, 1):
        assert id_ not in ids and sha not in sums | calib_sha
        verify(path, sha)
        wave, seconds = audio(path)
        peaks, strongest, coal = matcher.detect(wave, seconds, lock["floor"])
        results.append(dict(id=id_, sha=sha, seconds=seconds, peaks=peaks, strongest=strongest, coal=coal))
        if n == 39 or n % 100 == 0:
            print(f"Scanned {n}/{len(roster)} full originals", flush=True)
    assert len(results) == len({r["sha"] for r in results}) == 439
    write(PRED, dict(lock=digest(LOCK), recordings=results))


def evaluate():
    saved = read(PRED)
    assert saved["lock"] == digest(LOCK)
    predictions = {r["id"]:r for r in saved["recordings"]}
    archive = read(HERE / "segmented-historical.json")
    vocab = set(Matcher().names)
    positive, negative = [], []
    for r in archive["positive"]:
        pred = predictions[r["id"]]
        assert pred["sha"] == r["sha256"]
        a,b = r["overlap"]
        name = species(r["secondary"])
        target = [p for p in pred["peaks"] if p[0] == name]
        inside = [p for p in target if a <= p[1] < b]
        strongest = pred["strongest"].get(name)
        best_inside = max(inside, key=lambda x:x[2]) if inside else None
        row = dict(id=r["id"], secondary=name, overlap=[a,b], covered=name in vocab,
                   birdnet=r["historical"]["branches"]["birdnet"]["second"], hit=bool(inside),
                   best_inside=best_inside, file_peak=strongest, file_hit=bool(target),
                   strongest_hit=bool(inside and a <= strongest[0] < b),
                   historical_window_hit=any(r["historical"]["start"] <= p[1] < r["historical"]["end"] for p in target))
        if name == "Periparus ater":
            row["highest_coal_peak_inside_even_below_threshold"] = max(
                (p for p in pred["coal"] if a <= p[0] < b), key=lambda x:x[1], default=None)
        positive.append(row)
    for r in archive["negative"]:
        pred = predictions[r["id"]]
        assert pred["sha"] == r["sha256"] and abs(pred["seconds"]-r["seconds"]) < .001
        maps = grid(pred["peaks"], pred["seconds"])
        base = [{species(s) for s in w["branches"]["birdnet"]["active"]} for w in r["windows"]]
        assert len(base) == len(maps) and events(base) == r["birdnet"]
        negative.append(dict(id=r["id"], seconds=pred["seconds"], maps=events(maps), birdnet=events(base),
                             common_vocab=events([s & vocab for s in base]),
                             union=events([m|b for m,b in zip(maps,base,strict=True)])))
    assert len(positive) == 39 and len(negative) == 400 and sum(r["birdnet"] for r in positive) == 30
    assert all(r["covered"] for r in positive) and sum(r["birdnet"] for r in negative) == 96
    total = dict(gained=[r["id"] for r in positive if r["hit"] and not r["birdnet"]],
                 lost=[r["id"] for r in positive if not r["hit"] and r["birdnet"]],
                 hits=sum(r["hit"] for r in positive), strongest_hits=sum(r["strongest_hit"] for r in positive),
                 five_second_hits=sum(r["historical_window_hit"] for r in positive),
                 anywhere_hits=sum(r["file_hit"] for r in positive), minutes=sum(r["seconds"] for r in negative)/60,
                 false={m:dict(events=sum(r[m] for r in negative), files=sum(r[m]>0 for r in negative))
                        for m in ("maps","birdnet","common_vocab","union")})
    write(RESULT, dict(predictions_sha=digest(PRED),summary=total,positive=positive,negative=negative))
    print(total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build","calibrate","scan","evaluate"))
    stage = parser.parse_args().stage
    {"build": build, "calibrate": calibrate, "scan": scan, "evaluate": evaluate}[stage]()
