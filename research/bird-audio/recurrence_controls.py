"""Known-donor diagnostic on Sonoma and paired removal of a synthetic second bird."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly
from threadpoolctl import threadpool_limits

from observation_adding_pilot import RESEARCH, load_json, verify_sha256
from recurrence import BASE, RATE, classifier, compare, descriptors, features, infer, match
from recurrence_eval import save, score, settings


def guided(phones, cache, annotations):
    import soundfile as sf
    from evaluate import mono, resample
    manifest = load_json(RESEARCH/"temporal-phones.json")
    onsets = defaultdict(list)
    with annotations.open(encoding="utf-8-sig", newline="") as f:
        for item in csv.DictReader(f):
            if item["secs"] and item["species"] in manifest["species_codes"]:
                onsets[item["RegistryName"],manifest["species_codes"][item["species"]]].append(int(float(item["secs"])))
    rows = []
    for r in manifest["recordings"]:
        if r["split"]!="test":
            continue
        n, bird, query = r["file"],r["secondary"],r["second"]//5
        data = load_json(cache/(n+".json"))["rows"]
        if data[query].get(bird,{}).get("p",0)>=BASE:
            continue
        times = [t for t in onsets[n,bird] if 0<=t<60 and abs(t//5-query)>=2
                 and data[t//5].get(bird,{}).get("p",0)>=BASE]
        if not times:
            continue
        donor = min(times,key=lambda t:(-data[t//5][bird]["p"],t))
        verify_sha256(phones/n,r["sha256"])
        wave,rate=sf.read(phones/n,always_2d=True,dtype="float32")
        frames=features(resample(mono(wave),rate,RATE)[:RATE*60])
        # The annotator gives the second of onset, then the algorithm picks a 480 ms patch.
        starts=np.arange(100*donor,min((donor+1)*100,(donor//5+1)*500-48)+1,5)
        vecs,norms=descriptors(frames,starts,48)
        vector=vecs[[np.argmax(norms)]]
        def similarity(j):
            _,sim=compare(frames,500*j,500*(j+1),vector)
            return float(sim.max())
        negatives=[similarity(j) for j,v in enumerate(r["windows"]) if bird not in v and abs(j-donor//5)>=2]
        rows.append(dict(file=n,secondary=bird,target_s=5*query,donor_onset_s=donor,
                         positive=similarity(query),unannotated_windows=negatives))
    return rows


def synthetic(probes, models, lock):
    verify_sha256(probes,"90e9a13c515513efe48f9447a9557ab9293d45e52ce0d642ec98288741dd72ad")
    net,names,order,first=classifier(models)
    methods=settings(lock)
    rows=[]
    pairs=[r for r in load_json(RESEARCH/"target-mixtures.json") if r["db"] == -6]
    with np.load(probes) as bank:
        for ix,pair in enumerate(pairs):
            a,b = (bank[pair[k]].astype(np.float32) for k in ("first","second"))
            def centered(clip):
                win=np.zeros(5*RATE,dtype=np.float32)
                start=(len(win)-len(clip))//2
                win[start:start+len(clip)]=clip
                return win
            a,b=centered(a),centered(b)
            common=(a!=0)&(b!=0)
            a*=0.055/np.sqrt(np.mean(a[common]**2))
            b*=(0.055*10**(-6/20))/np.sqrt(np.mean(b[common]**2))
            noise=np.random.default_rng(41813+ix).normal(0,0.002,(3,5*RATE)).astype(np.float32)
            donor=centered(resample_poly(bank[pair["second"]],20,21))
            donor*=0.3/max(float(np.abs(donor).max()),1e-8)
            noise[0]+=donor
            noise[2]+=a
            pos=noise.copy()
            pos[2]+=b
            # Identical gain and identical background in both conditions.
            peak=max(1,float(np.abs(pos).max()),float(np.abs(noise).max()))
            row=dict(first=pair["first"],second=pair["second"])
            for key,scene in (("present",pos),("removed",noise)):
                wave=(scene/peak).reshape(-1)
                raw,short=infer(net,wave,names,order,first)
                evidence=match(wave,raw,short,names)[2].get(pair["second"],{"p":0})
                row[key]={method:score(evidence,op,gain)>=cutoff
                          for method,(op,gain,cutoff) in methods.items() if method!="union"}
                row[key]["donor_p"]=float(raw[0,np.searchsorted(names,pair["second"])])
                row[key]["target_p"]=float(raw[2,np.searchsorted(names,pair["second"])])
                row[key]["evidence"]=evidence
            rows.append(row)
    return rows


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("phones","cache","annotations","probes","models","output"):
        ap.add_argument(k,type=Path)
    args=ap.parse_args()
    with threadpool_limits(limits=1,user_api="blas"):
        result=dict(guided=guided(args.phones,args.cache,args.annotations),
                    removal=synthetic(args.probes,args.models,load_json(args.output/"recurrence-calibration.json")))
    save(args.output/"recurrence-controls.json",result)
