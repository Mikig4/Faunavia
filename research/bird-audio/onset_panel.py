"""Join source manifests, keeping device groups and the precision of the reference."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from head_evaluate import HERE, dump, sha
from onset_fit import group_name

MANIFEST=HERE/"onset_panel.json"
SYNONYMS={"Accipiter cooperii":"Astur cooperii"}


def build():
    sources={}
    probes=[]
    held=set()
    def add(source_id,path,digest,group,country,donors=()):
        record=dict(id=source_id,audio=path,sha256=digest,group=group_name(group),country=country)
        if source_id in sources and record!=sources[source_id]:
            raise ValueError(f"Inconsistent test source {source_id}")
        sources[source_id]=record
        held.update(group_name(g) for g in (donors or [group]))
    def probe(source_id,panels,first=None,second=None,anchor=None,first_anchor=None):
        probes.append(dict(source_id=source_id,panels=panels,focal=first,second=second,
                           anchor_s=anchor,first_anchor_s=first_anchor))
    reviewed=[]
    for path in (HERE/"onset_reviewed_manifest.json",HERE/"onset_extra_test.json"):
        reviewed.extend(json.loads(path.read_text(encoding="utf-8"))["sources"])
    for r in reviewed:
        if r["split"]!="test":
            continue
        if r.get("outside_release") or not 0<=r["anchor_s"]<r["duration_s"]:
            raise ValueError(f"Unverified target in released audio {r['id']}")
        add(r["id"],r["audio"],r["sha256"],r["group"],r["country"])
        tags=["natural_localized","recordist_times",r["kind"]]
        if r["kind"] in ("explicit_entry","ordered_points"):
            tags.append("natural_ordered")
        before=[e["start_s"] for e in r["events"] if e["species"]==r["focal"] and e["start_s"]<=r["anchor_s"]]
        probe(r["id"],tags,r["focal"],r["second"],r["anchor_s"],max(before) if before else None)
    xc=json.loads((HERE/"onset_xc_manifest.json").read_text(encoding="utf-8"))
    xm={s["id"]:s for s in xc["sources"]}
    held.update(group_name(s["group"]) for s in xm.values() if s["split"]=="test")
    for r in xc["records"]:
        if r["split"]!="test":
            continue
        if r["panel"]=="controlled_phone":
            # The same birds/recordists can recur across pairs. All connected donors share a cluster.
            groups=r["donor_groups"]
            scene=r["id"]
            add(scene,"xc/"+r["audio"],r["sha256"],"+".join(sorted(groups)),xm[r["source_id"]]["country"],groups)
            probe(scene,["controlled","controlled_"+r["pair_kind"],"controlled_db_"+str(r["target_to_focal_stem_rms_db"])],
                  r["focal"],r["second"],r["anchor_s"],r["events"][0]["start_s"])
            continue
        if not r.get("primary_for_estimate"):
            continue
        s=xm[r["source_id"]]
        add(s["id"],"xc/"+s["audio"],s["sha256"],s["group"],s["country"])
        if r["pair_kind"]=="file_background":
            probe(s["id"],["natural_file_tags"],r["focal"],r["second"])
        elif r.get("temporal_precision")=="bounded_time_frequency":
            tags=["natural_localized","natural_ordered","human_boxes_fine"]
            if r.get("overlap_s",0)>=0.1:
                tags.append("overlap_fine")
            probe(s["id"],tags,r["focal"],r["second"],r["anchor_s"],r["first_onset_s"])
        else:
            probe(s["id"],["human_boxes_coarse_file",r["pair_kind"]+"_coarse_file"],r["focal"],r["second"])
    neg=json.loads((HERE/"onset_noise_test.json").read_text(encoding="utf-8"))
    for r in neg["recordings"]:
        add(r["id"],"holdout/"+r["audio"],r["sha256"],r["group"],r["country"])
        probe(r["id"],["negative_phone"])
    # Connect simulated scenes through every shared donor, even across device-pair names.
    graph=defaultdict(set)
    for s in sources.values():
        if s["id"].startswith("controlled/"):
            donors=s["group"].split("+")
            for donor in donors:
                graph[donor].update(donors)
    for s in sources.values():
        if s["id"].startswith("controlled/"):
            seen=set()
            rest=s["group"].split("+")
            while rest:
                donor=rest.pop()
                if donor not in seen:
                    seen.add(donor)
                    rest.extend(graph[donor]-seen)
            s["group"]="controlled/"+min(seen)
    prior=set()
    for name in ("head-holdout.json","head-warblr.json","head2-phones.json","head2-noise-test.json","head2-controlled.json"):
        obj=json.loads((HERE/name).read_text(encoding="utf-8"))
        for r in obj.get("sources",[])+obj.get("records",[])+obj.get("recordings",[]):
            prior.update(str(r[k]).casefold() for k in ("id","sha256","pcm_sha256","original_sha256") if r.get(k))
    digests=set()
    for s in sources.values():
        if s["sha256"] in digests or s["sha256"] in prior or s["id"].casefold() in prior:
            raise ValueError(f"Duplicate or reused historical test file {s['id']}")
        digests.add(s["sha256"])
    dump(MANIFEST,dict(sources=list(sources.values()),records=probes,excluded_development_groups=sorted(held),
                       reassigned_prior_groups=xc["separation"]["move_from_historical_calibration_to_train"],
                       synonyms=SYNONYMS))
    print(len(sources),"distinct files,",len(probes),"probes")


if __name__=="__main__":
    build()
