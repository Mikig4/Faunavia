"""Recover licensed phone soundscapes by joining original storage objects to Naturalis media IDs."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

from corpus10k_audio import HERE, ORIGINALS, fetch_one, json_lines, write_rows
from corpus10k_esp_objects import PREFIX


def objects(listing, pages):
    if listing.is_file():
        yield from json_lines(listing)
    elif pages and pages.is_dir():
        for path in sorted(pages.glob("*.json.gz")):
            with gzip.open(path,"rt",encoding="utf-8") as file:
                yield from json.load(file).get("items",[])
    else:
        raise FileNotFoundError(listing)


def acquire(root,pages,workers):
    folder=root/"telefoni-paesaggi-sonori"
    folder.mkdir(exist_ok=True,parents=True)
    sources=root/"fonti"
    direct={r["id"] for r in json_lines(HERE/"corpus10k_scapes_acquired.jsonl.gz")}
    candidates={r["id"]:r for r in json_lines(HERE/"corpus10k_scapes_candidates.jsonl.gz")
                if r["id"] not in direct and r["basis_of_record"]=="HumanObservation" and r["playback_reported"]!="yes"}
    matched=defaultdict(list)
    for obj in objects(sources/"esp-oggetti.jsonl.gz",pages):
        basename=obj["name"].rsplit("/",1)[-1]
        match=re.match(r"^(XC\d+)(?!\d)",basename,re.I)
        if match and match[1].upper() in candidates and Path(basename).suffix.lower() in {".mp3",".wav",".flac",".ogg"}:
            matched[match[1].upper()].append(obj)
    jobs=[]
    failures={}
    for sid,listed in matched.items():
        row=candidates[sid]
        original=unquote(urlsplit(row["audio_url"]).path).rsplit("/",1)[-1]
        exact=[o for o in listed if unquote(o["name"].rsplit("/",1)[-1])==original]
        choices=exact or listed
        if len(choices)>1 and len({(o["size"],o.get("md5Hash")) for o in choices})>1:
            failures[sid]="Conflicting releases with the same XC number"
            continue
        obj=sorted(choices,key=lambda o:o["name"])[0]
        storage_path=obj["name"].removeprefix(PREFIX)
        duration=re.fullmatch(r"(\d+(?:\.\d+)?)\s*s",row["archive_duration"] or "")
        audio="audio/"+sid[-2:]+"/"+sid+Path(storage_path).suffix.lower()
        jobs.append(dict(row,audio=audio,local_audio=audio,phone_verified=True,listed_size=int(obj["size"]),
                         listed_generation=obj["generation"],listed_md5=obj.get("md5Hash"),
                         reference_duration_s=float(duration[1]) if duration else None,
                         mirror_url=ORIGINALS+quote(storage_path,safe="/")+"?generation="+obj["generation"],
                         annotation_scope="Named birds audible in the complete file",max_natural_overlap_s=None))
    jobs.sort(key=lambda r:(len(r["species"])<2,r["listed_size"],r["id"]))
    print(len(jobs),"phone soundscape originals with public source objects",flush=True)
    accepted=[]
    def publish():
        write_rows(folder/"verified.jsonl.gz", sorted(accepted,key=lambda r:r["id"]))
    with ThreadPoolExecutor(workers) as pool:
        tasks={pool.submit(fetch_one,(folder,r)):r for r in jobs}
        for task in as_completed(tasks):
            row=tasks[task]
            sid,proof,error=task.result()
            if error:
                failures[sid]=error
            else:
                accepted.append({**row,**proof})
                if len(accepted)%25==0:
                    publish()
                    print(len(accepted),"verified",flush=True)
    publish()
    write_rows(HERE/"corpus10k_scapes_objects.jsonl.gz",sorted(accepted,key=lambda r:r["id"]))
    (folder/"exclusions.json").write_text(json.dumps(failures,indent=2),encoding="utf-8")
    print("verified",len(accepted),"distinct source IDs; skipped",len(failures),flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--pages",type=Path,help="Use completed inventory pages while full listing is in progress")
    cli.add_argument("--workers",type=int,default=10)
    args=cli.parse_args()
    acquire(args.root,args.pages,args.workers)
