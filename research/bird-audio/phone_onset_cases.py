"""Describe each natural timed target and the species falsely proposed on absent clips."""
from collections import Counter
import json

from onset_evaluate import HERE, LOCK, LOG, MANIFEST, RESULT, canonical, dump, hits, load_log, sha
from recognize_phone import species_events


def describe():
    result=json.loads(RESULT.read_text(encoding="utf-8"))
    if result["sha256"]!=sha(LOG) or result["lock_sha256"]!=sha(LOCK):
        raise ValueError("Frozen decisions do not match the test")
    panel=json.loads(MANIFEST.read_text(encoding="utf-8"))
    dev=json.loads((HERE/"onset_development.json").read_text(encoding="utf-8"))
    scales={r["species"]:r["final_scale"] for r in dev["species"]}
    sources={r["id"]:r for r in map(json.loads,(HERE/"onset_catalogue.jsonl").read_text(encoding="utf-8").splitlines())}
    probes={r["source_id"]:r for r in panel["records"]}
    cases=[]
    counts={b:Counter() for b in ("birdnet","guarded","mined")}
    events=[]
    for prediction in load_log():
        id_=prediction["id"]
        row=probes[id_]
        grid=prediction["windows"]
        if "natural_localized" in row["panels"]:
            r=sources[id_]
            name=canonical(panel["synonyms"].get(row["second"],row["second"]))
            case=dict(id=id_,source=r["source"],device=r["device"],country=r["country"],
                      reference=row["second"],time_s=row["anchor_s"],panels=row["panels"],
                      trained=name in scales,guarded_scale=scales.get(name,0),branches={})
            for b in counts:
                decisions=[set(w["branches"][b]["active"]) for w in grid]
                case["branches"][b]=dict(at_reference=hits(decisions,grid,row["second"],row["anchor_s"],panel["synonyms"]),
                    anywhere=any(name in names for names in decisions))
            cases.append(case)
        if "negative_phone" in row["panels"]:
            for b in counts:
                for event in species_events(grid,b):
                    events.append(dict(id=id_,branch=b,**event))
                    counts[b][event["species"]]+=1
    for b,freq in counts.items():
        if freq.total()!=result["panels"]["negative_phone"]["metrics"][b]["fp"]:
            raise ValueError("Negative event ledger mismatch")
        referred=sum(c["branches"][b]["at_reference"] for c in cases)
        if referred!=result["panels"]["natural_localized"]["metrics"][b]["second"]:
            raise ValueError("Reference-time hits mismatch")
    dump(HERE/"ingressi-per-file.json",dict(test_lock=result["lock_sha256"],prediction_sha256=result["sha256"],
        cases=cases,negative_counts={b:dict(sorted(c.items())) for b,c in counts.items()},
        negative_events=sorted(events,key=lambda e:(e["id"],e["branch"],e["start_s"],e["species"]))))


if __name__=="__main__":
    describe()
