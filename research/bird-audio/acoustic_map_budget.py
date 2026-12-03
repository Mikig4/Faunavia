"""Compare a second operating point under the native detector's calibration false-event budget."""
import numpy as np

from acoustic_map_trial import LOCK, NOISE, PRED, audio, events, grid, panel_files
from acoustic_maps import Matcher
from acoustic_map_refs import species
from segmented_panel import HERE, digest, read, write

MATCHED = HERE / "acoustic-map-matched-lock.json"


def match_budget():
    lock = read(LOCK)
    cache = NOISE / "new-noise.npz"
    with np.load(cache) as data:
        assert str(data["model_sha256"]) == read(HERE / "inputs.json")["bn3.onnx"]["sha256"]
        ids, split, starts = data["clip_id"], data["split"], data["start_sec"]
        classes, birds, logits = data["labels_names"], data["taxonomy"]=="Aves", data["logits"]
        counts = {}
        for r in lock["calibrators"]:
            ind = np.flatnonzero((ids==r["id"]) & (split=="calibration"))
            assert len(ind) and starts[ind].min() == 0
            cells = [set(classes[birds & (logits[i] >= np.log(.25/.75))]) for i in ind[np.argsort(starts[ind])]]
            counts[r["id"]] = events(cells)
    base = sum(counts.values())
    floor, maps = next((t,n) for t,n in lock["sweep"] if n <= base)
    result = dict(primary=digest(LOCK), cache_sha256=digest(cache), native_by_id=counts,
                  native_events=base, map_events=maps, floor=floor)
    write(MATCHED, result)
    return result


def check(matched):
    matcher = Matcher()
    primary = read(LOCK)
    old = {r["id"]:r for r in read(PRED)["recordings"]}
    peaks = {}
    for id_,path,sha in panel_files():
        assert digest(path) == sha
        wave, duration = audio(path)
        p,_,_ = matcher.detect(wave,duration,matched["floor"])
        if matched["floor"] <= primary["floor"]:
            assert [list(x) for x in p if x[2] >= primary["floor"]] == old[id_]["peaks"]
        peaks[id_] = p
    results = read(HERE / "segmented-historical.json")
    positives = []
    for row in results["positive"]:
        a,b = row["overlap"]
        hit = any(n==species(row["secondary"]) and a<=t<b for n,t,*_ in peaks[row["id"]])
        positives.append(dict(id=row["id"], native=row["historical"]["branches"]["birdnet"]["second"], hit=hit))
    negatives = {r["id"]: events(grid(peaks[r["id"]],r["seconds"])) for r in results["negative"]}
    summary = dict(gained=sum(r["hit"] and not r["native"] for r in positives),
                   lost=sum(not r["hit"] and r["native"] for r in positives),
                   false_events=sum(negatives.values()), flagged=sum(x>0 for x in negatives.values()))
    write(HERE/"acoustic-map-matched.json.gz", dict(lock=digest(MATCHED),peaks=peaks,positive=positives,
                                                     negative=negatives,summary=summary))
    print(summary)


if __name__ == "__main__":
    check(match_budget())
