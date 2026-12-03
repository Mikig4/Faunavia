"""Recount all headline decisions independently using exported event intervals only."""
from collections import Counter

from acoustic_map_refs import species
from segmented_panel import HERE, digest, read


def event_count(pairs):
    return sum((name,cell-1) not in pairs for name,cell in pairs)


def main():
    frozen = read(HERE/"drasdic-lock.json")
    results = read(HERE/"drasdic-results.json")
    history = read(HERE/"segmented-historical.json")
    path = HERE/"drasdic-events.json.gz"
    assert results["events_sha256"]==digest(path)
    history_positive = {r["id"]:r for r in history["positive"]}
    history_negative = {r["id"]:r for r in history["negative"]}
    pos = {r["id"]:r for r in results["positive"]}
    neg = {r["id"]:r for r in results["negative"]}
    archive = read(path)
    assert archive["lock"]==digest(HERE/"drasdic-lock.json")
    ids = {r["id"] for r in archive["recordings"]}
    assert ids==set(pos)|set(neg)==set(frozen["test"]) and len(ids)==len(archive["recordings"])==439
    table, negative_changes, false_species = Counter(), Counter(), Counter()
    for r in archive["recordings"]:
        id_ = r["id"]
        assert frozen["test"][id_]==r["sha"]
        if id_ in pos:
            row = history_positive[id_]
            start,end = row["overlap"]
            matching = {frame for ev in r["events"] if ev["name"]==row["secondary"]
                        for a,b in ev["raw_frames"] for frame in range(a,b)
                        if start <= (frame+.5)/50 < end}
            assert sorted(matching)==pos[id_]["confirmed_frames"] and bool(matching)==pos[id_]["detected"]
            table[row["historical"]["branches"]["birdnet"]["second"],bool(matching)]+=1
        else:
            pairs = {(ev["name"],frame//250) for ev in r["events"]
                     for frame in range(ev["start_frame"],ev["end_frame"])}
            base = {(species(n),i) for i,w in enumerate(history_negative[id_]["windows"])
                    for n in w["branches"]["birdnet"]["active"]}
            common = {(n,i) for n,i in base if n in frozen["names"]}
            raw = {(n,i) for n,spans in r["raw"].items() for a,b in spans for i in range(a//250,(b-1)//250+1)}
            for label,pred in (("birdnet",base),("birdnet_25",common),("drasdic",pairs),("union",base|pairs),
                               ("unfiltered",raw)):
                assert event_count(pred)==neg[id_][label],id_
            negative_changes[bool(base),bool(pairs)]+=1
            false_species.update(n for n,cell in pairs if (n,cell-1) not in pairs)
    assert table[False,True]==len(results["summary"]["gained"])
    assert table[True,False]==len(results["summary"]["lost"])
    print("Paired positives:",table,"Paired controls:",negative_changes,"False events:",false_species)


if __name__=="__main__":
    main()
