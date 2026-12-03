"""Collect post-release, audio-only community identifications across all countries."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from corpus10k_audio import HERE, digest, inspect_audio, write_rows
from corpus10k_inat_acquire import CDN_HOSTS, FORMATS, download
from corpus10k_inat_search import FIELDS, LICENSES, fetch, write_json

FIRST, LAST = "2026-11-14", "2026-11-30"
MODEL = re.compile(r"\b(iPhone(?:\s*\d+[\w,+ -]*)?|Pixel\s+(?:[2-9]|10)\w*(?:\s+Pro)?|"
                   r"SM-[AGS]\d{3}[A-Z0-9/]*|Galaxy\s+(?:[ASJ]\d+|Note\s*\d+)|"
                   r"(?:Redmi\s+(?:Note\s+)?|Xperia\s+)\d+[\w+ -]*)\b", re.I)


def observations(folder):
    pages = folder/"pages"
    pages.mkdir(parents=True,exist_ok=True)
    last_id = 0
    while True:
        cache = pages/f"after-{last_id}.json"
        if cache.exists():
            response = json.loads(cache.read_bytes())
        else:
            query = dict(taxon_id=3,quality_grade="research",sounds="true",photos="false",
                         d1=FIRST,d2=LAST,sound_license=",".join(sorted(LICENSES)),per_page=200,
                         order_by="id",order="asc",fields=FIELDS+",photos.id,sounds.file_content_type")
            if last_id:
                query["id_above"]=last_id
            response=fetch(query)
            write_json(cache,response)
        batch=response["results"]
        ids=[r["id"] for r in batch]
        if ids and (min(ids)<=last_id or ids!=sorted(set(ids))):
            raise ValueError("Non-monotonic iNaturalist result page")
        yield from batch
        if len(batch)<200:
            return
        last_id=ids[-1]


def known_attachments():
    known={r["sound_id"] for r in json.loads((HERE/"corpus10k_apps-media.json").read_bytes())["iNaturalist_phone"]}
    with (HERE/"corpus10k_inat_reviewed.csv").open(newline="",encoding="utf-8-sig") as file:
        known.update(int(row["sound_id"]) for row in csv.DictReader(file))
    return known


def plan(folder):
    known=known_attachments()
    seen=set()
    review=json.loads((HERE/"corpus10k_inat_recent_review.json").read_bytes())
    for r in observations(folder):
        taxon=r.get("taxon") or {}
        if (r.get("photos") or r["quality_grade"]!="research" or taxon.get("iconic_taxon_name")!="Aves"
                or taxon["rank"] not in {"species","subspecies"} or r["community_taxon_id"]!=taxon["id"]
                or not FIRST<=(r.get("observed_on") or "")<=LAST):
            continue
        key=str(r["id"])
        note=" ".join((r.get("description") or "").split())
        def reviewed(field):
            fact=review[field].get(key)
            if fact is not None and (fact if isinstance(fact,str) else fact[-1]) not in note:
                raise ValueError(f"{field} evidence absent from observation {key}")
            return fact
        if reviewed("re_recorded") or re.search(r"Automatic recording via BirdNET-Go|Recorded by FALCON, an experimental",note,re.I):
            continue
        recordist_device=reviewed("capture")
        assistance=re.search(r"(?:ID (?:by|via|suggested by)|identified (?:by|via)|Identification confirmed through|according to the) "
                             r"(?:the )?(?:Merlin|BirdNET)|(?:Merlin|BirdNET) (?:says|ID\b)|Per Merlin",note,re.I)
        failed_app=re.search(r"Merlin couldn't identify it|Merlin ID cant identify the bird",note,re.I)
        for s in r["sounds"]:
            url=urlsplit(s.get("file_url") or "")
            ext=Path(url.path).suffix.lower()
            if (s["id"] in seen or s["id"] in known or s.get("license_code") not in LICENSES or not s.get("attribution")
                    or url.scheme!="https" or url.hostname not in CDN_HOSTS or ext not in FORMATS):
                continue
            seen.add(s["id"])
            name=" ".join(taxon["name"].split()[:2])
            extra=reviewed("other_species")
            order=reviewed("order_only")
            timing=reviewed("timing")
            if (extra or order or timing) and len(r["sounds"])!=1:
                raise ValueError(f"Ambiguous audio attachment for reported evidence in {key}")
            marks=[]
            if timing:
                kind,times,evidence=timing
                for t in (times[:1] if kind=="interval" else times):
                    marks.append(dict(kind=kind,scientific_name=name,start_s=t,end_s=times[1] if kind=="interval" else None,
                                      taxon_status="focal_research_grade_taxon",source_confidence="recordist_reported",
                                      source_phrase=evidence,recordist=r["user"]["login"]))
            yield dict(id=f"inat:{r['id']}:{s['id']}",parent_id=f"inat:{r['id']}",source="iNaturalist-audio-only",
                       observation_id=r["id"],sound_id=s["id"],source_url=f"https://www.inaturalist.org/observations/{r['id']}",
                       url=s["file_url"],recording_date=r["observed_on"],date_evidence="observer's observed_on date",
                       species=[name,*(extra[0] if extra else [])],focal_scientific_name=name,
                       reported_taxon_name=taxon["name"],community_taxon_id=taxon["id"],
                       other_species_evidence=extra[-1] if extra else None,recordist_reported_order=order,
                       time_marks=marks,recordist_device=recordist_device,
                       automated_identification_assisted=False if failed_app else True if assistance else None,
                       identification_evidence=(failed_app or assistance).group() if failed_app or assistance else None,
                       quality_grade=r["quality_grade"],observed_taxon_rank=taxon["rank"],recordist_username=r["user"]["login"],
                       observation_photo_count=0,observation_sound_count=len(r["sounds"]),has_photos=False,
                       label_scope="Research Grade taxon for an observation with only audio attachments",
                       license=s["license_code"],attribution=s["attribution"],audio=f"audio/{s['id']}{ext}")


def hardware(path):
    import av
    with av.open(str(path)) as media:
        tags={**media.metadata,**media.streams.audio[0].metadata}
    tags={k:v.strip() for k,v in tags.items() if k.lower() in {
        "model","com.apple.quicktime.model","com.android.model","manufacturer","make","com.apple.quicktime.make",
        "creation_time","com.apple.quicktime.creationdate","com.android.manufacturer"}}
    for k,v in tags.items():
        if k.lower().endswith("model") and MODEL.search(v):
            return tags,v,f"{k}={v}"
    return tags,None,None


def acquire(folder,r):
    path=folder/r["audio"]
    receipt=folder/"receipts"/f"{r['sound_id']}.json"
    if path.exists() and receipt.exists():
        old=json.loads(receipt.read_bytes())
        if old["url"]==r["url"] and digest(path)==old["sha256"]:
            return old
    temp=path.with_suffix(".partial")
    data=download(r)
    temp.write_bytes(data)
    proof=inspect_audio(temp,None)
    tags,device,evidence=hardware(temp)
    row=dict(r,**proof,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),pcm_reader_version=2,
             media_capture_tags=tags,phone_verified=bool(device or r["recordist_device"]),
             recorder=device or (r["recordist_device"] or [None])[0],
             recorder_evidence=evidence or (r["recordist_device"] or [None])[-1])
    marks=[m for m in r["time_marks"] if 0<=m["start_s"]<row["duration_s"]
           and (m["end_s"] is None or m["start_s"]<m["end_s"]<=row["duration_s"])]
    row.update(time_marks=marks,unvalidated_time_marks=[m for m in r["time_marks"] if m not in marks])
    os.replace(temp,path)
    write_json(receipt,row)
    return row


def main(root,workers):
    folder=root/"inat-recenti"
    for name in ("audio","receipts"):
        (folder/name).mkdir(parents=True,exist_ok=True)
    rows=list(plan(folder))
    print(len(rows),"eligible audio-only attachments after release",flush=True)
    accepted,failures=[],{}
    def publish():
        write_rows(folder/"verified.jsonl.gz",sorted(accepted,key=lambda r:r["sound_id"]))
    with ThreadPoolExecutor(workers) as pool:
        jobs={pool.submit(acquire,folder,r):r for r in rows}
        for job in as_completed(jobs):
            try:
                accepted.append(job.result())
            except Exception as error:
                failures[jobs[job]["id"]]=str(error)
                continue
            if len(accepted)%100==0:
                publish()
                print(len(accepted),"decoded",flush=True)
    publish()
    write_rows(HERE/"corpus10k_inat_recent.jsonl.gz",sorted(accepted,key=lambda r:r["sound_id"]))
    write_json(folder/"exclusions.json",failures)
    print(len(accepted),"complete files;",len(failures),"excluded",flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--workers",type=int,default=5)
    args=cli.parse_args()
    main(args.root,args.workers)
