"""Recover a small, individually identified panel of phone originals with human timing references."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

import requests

from corpus10k_audio import HERE, TABLET, DEVICE_CONFLICTS, binomial, digest, download_original
from corpus10k_audio import inspect_audio, json_lines, known_birds, nominal_seconds, write_rows


def acquire(root):
    sources=root/"fonti"
    destination=root/"telefoni-temporizzati"
    destination.mkdir(parents=True,exist_ok=True)
    birds=known_birds(sources/"naturalis.dwca.zip",verify_order=True)
    scheduled={r["id"] for f in ("telefoni-con-recupero.jsonl.gz","telefoni-da-rivedere.jsonl.gz")
               for r in json_lines(sources/f)}
    by_id=defaultdict(list)
    for m in json.loads((HERE/"corpus10k_xc_note_times.json").read_text(encoding="utf-8")):
        by_id[m["id"]].append(m)
    rows={}
    failed={}
    catalogues=("corpus10k_xc_catalogue.jsonl.gz","corpus10k_xc_remarks.jsonl.gz","corpus10k_xc_device_extra.jsonl.gz")
    with requests.Session() as session:
        session.headers.update({"User-Agent":"Faunavia-Bioacoustics/1.0","Accept-Encoding":"identity"})
        for catalogue in catalogues:
            for r in json_lines(HERE/catalogue):
                sid=r["id"]
                if (not r["phone_family"] or sid in scheduled or sid in rows or sid in DEVICE_CONFLICTS
                        or TABLET.search(r["device"]) or binomial(r["focal_species"]) not in birds
                        or r["playback_used"]=="yes" or r["possible_software_identification_in_remarks"]):
                    continue
                marks=by_id.get(sid,[])
                if not (marks or r["timed_boxes"]):
                    continue
                url=r["audio_url"]
                parsed=urlsplit(url)
                if parsed.hostname!="xeno-canto.org" or not parsed.path.startswith("/sounds/uploaded/"):
                    failed[sid]="no official public media URL"
                    continue
                ext=Path(parsed.path).suffix.lower()
                if ext not in {".mp3",".wav",".flac",".ogg",".m4a"}:
                    failed[sid]="unrecognized original file extension"
                    continue
                final=destination/(sid+ext)
                try:
                    if not final.exists():
                        temporary=final.with_suffix(".partial")
                        for attempt in range(3):
                            try:
                                download_original(session,url,temporary)
                                break
                            except (OSError,requests.RequestException) as error:
                                if attempt==2 or isinstance(error,requests.HTTPError) and error.response.status_code<500:
                                    raise
                                time.sleep(2**(attempt+1))
                        inspect_audio(temporary,nominal_seconds(r))
                        os.replace(temporary,final)
                        temporary.with_suffix(".transfer").unlink(missing_ok=True)
                        time.sleep(1.25)
                    proof=inspect_audio(final,nominal_seconds(r))
                    boxes=[b for b in r["timed_boxes"] if binomial(b["scientific_name"]) in birds
                           and 0<=b["start_time"]<b["end_time"]<=proof["duration_s"]+1/proof["sample_rate"]]
                    checked=[m for m in marks if binomial(m["species"]) in birds and 0<=m["seconds"]<proof["duration_s"]]
                    if not boxes and not checked:
                        raise ValueError("No reference within the decoded original")
                    rows[sid]=dict(r,local_audio=final.name,bytes=final.stat().st_size,sha256=digest(final),**proof,
                                   usable_timed_boxes=boxes,recordist_time_marks=checked,
                                   background_birds=sorted({binomial(n) for n in r["background_species"] if binomial(n) in birds}))
                except (ValueError,RuntimeError,OSError) as exc:
                    failed[sid]=str(exc)
    unique={}
    for r in rows.values():
        if r["pcm_sha256"] in unique:
            failed[r["id"]]="duplicate decoded PCM"
        else:
            unique[r["pcm_sha256"]]=r
    result=sorted(unique.values(),key=lambda r:r["id"])
    write_rows(HERE/"corpus10k_direct.jsonl.gz",result)
    write_rows(destination/"catalogo.jsonl.gz",result)
    summary=dict(verified=len(result),file_level_multispecies=sum(bool(r["background_birds"]) for r in result),
                 recordings_with_boxes=sum(bool(r["usable_timed_boxes"]) for r in result),
                 boxes=sum(len(r["usable_timed_boxes"]) for r in result),
                 point_marks=sum(len(r["recordist_time_marks"]) for r in result),excluded=failed)
    (HERE/"corpus10k_direct_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(summary)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    acquire(cli.parse_args().root)
