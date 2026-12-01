"""Reconcile the public GCS object inventory with phone originals missing from the research CSV."""
import argparse
from collections import defaultdict, Counter
import csv
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

from corpus10k_audio import HERE, INDEX_SHA256, CATALOGUE, ORIGINALS, TABLET, DEVICE_CONFLICTS
from corpus10k_audio import binomial, digest, diverse_order, json_lines, known_birds, nominal_seconds, write_rows
from corpus10k_esp_objects import PREFIX, API


def build(folder,base=None,merged=None,catalogues=None):
    base=base or folder/"telefoni-con-recupero.jsonl.gz"
    reviewed=folder/"telefoni-da-rivedere.jsonl.gz"
    originals=list(json_lines(base))
    excluded={r["id"] for r in originals}
    excluded.update(r["id"] for r in json_lines(reviewed))
    direct=HERE/"corpus10k_direct.jsonl.gz"
    if direct.exists():
        excluded.update(r["id"] for r in json_lines(direct))
    # Candidates already in the CSV but excluded from both transfer cohorts retain their original exclusions.
    indexed=set()
    with (folder/"esp-all-20260622.csv").open(encoding="utf-8-sig",newline="") as stream:
        for item in csv.DictReader(stream):
            indexed.add("XC"+item["xc_id"].strip())
    archive=folder/"naturalis.dwca.zip"
    birds=known_birds(archive,verify_order=True)
    candidates={}
    for catalogue in catalogues or (CATALOGUE,HERE/"corpus10k_xc_remarks.jsonl.gz",HERE/"corpus10k_xc_device_extra.jsonl.gz"):
        for r in json_lines(catalogue):
            if (r["id"] not in indexed and r["id"] not in excluded and r["id"] not in DEVICE_CONFLICTS
                    and r["phone_family"] and not TABLET.search(r["device"]) and r["playback_used"]!="yes"
                    and not r["possible_software_identification_in_remarks"] and binomial(r["focal_species"]) in birds
                    and urlsplit(r["audio_license_url"] or "").hostname=="creativecommons.org"):
                candidates[r["id"]]=r
    by_id=defaultdict(list)
    listing=folder/"esp-oggetti.jsonl.gz"
    for obj in json_lines(listing):
        basename=obj["name"].rsplit("/",1)[-1]
        match=re.match(r"^(XC\d+)(?!\d)",basename,re.I)
        if match and match[1].upper() in candidates and Path(basename).suffix.lower() in {".mp3",".wav",".ogg",".flac"}:
            by_id[match[1].upper()].append(obj)
    added=[]
    counts=Counter()
    for sid,objects in by_id.items():
        r=candidates[sid]
        source=unquote(urlsplit(r["audio_url"]).path).rsplit("/",1)[-1]
        exact=[o for o in objects if unquote(o["name"].rsplit("/",1)[-1])==source]
        choices=exact or objects
        if len(choices)>1 and len({(o.get("md5Hash"),o["size"]) for o in choices})>1:
            counts["multiple_distinct_objects"]+=1
            continue
        obj=sorted(choices,key=lambda o:o["name"])[0]
        rel=obj["name"].removeprefix(PREFIX)
        suffix=Path(rel).suffix.lower()
        backgrounds=sorted({binomial(n) for n in r["background_species"] if binomial(n) in birds}-{r["focal_species"]})
        added.append(dict(r,background_birds=backgrounds,population="phone",phone_evidence=r["device_evidence"],
                          timed_boxes=[b for b in r["timed_boxes"] if binomial(b["scientific_name"]) in birds],
                          original_only_nd="-nd" in r["audio_license_url"],mirror_lists_audio=False,
                          mirror_species=None,mirror_species_matches=None,mirror_license=None,mirror_index=API,
                          recovered_from_object_inventory=True,listed_generation=obj["generation"],
                          listed_md5=obj.get("md5Hash"),listed_size=int(obj["size"]),
                          mirror_url=ORIGINALS+quote(rel,safe="/")+"?generation="+obj["generation"],
                          reference_duration_s=nominal_seconds(r),local_audio=f"audio/{sid[-2:]}/{sid}{suffix}"))
    merged=merged or folder/"telefoni-completo.jsonl.gz"
    write_rows(merged,diverse_order(originals+added))
    source=json.loads(base.with_suffix(".source.json").read_text(encoding="utf-8"))
    if source["index_sha256"]!=INDEX_SHA256:
        raise ValueError("Unexpected base index")
    source.update(eligible=len(originals)+len(added),base_plan_sha256=digest(base),plan_sha256=digest(merged),
                  object_inventory_sha256=digest(listing),additional_phone_ids=len(added),recovery_exclusions=dict(counts))
    merged.with_suffix(".source.json").write_text(json.dumps(source,indent=2)+"\n",encoding="utf-8")
    print(len(candidates),"records absent from the source CSV;",len(added),"unique additional phone originals",flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sources",type=Path)
    cli.add_argument("--base",type=Path)
    cli.add_argument("--merged",type=Path)
    cli.add_argument("--catalogues",type=Path,nargs="+")
    args=cli.parse_args()
    build(args.sources,args.base,args.merged,args.catalogues)
