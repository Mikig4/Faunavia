"""Verify and retain the independent phone and timed soundscape supplements."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED

HERE=Path(__file__).resolve().parent


def build(cache, destination):
    with gzip.open(HERE/"corpus10k_strong.jsonl.gz","rt",encoding="utf-8") as file:
        strong=list(map(json.loads,file))
    data=json.loads((HERE/"corpus10k_apps-media.json").read_text(encoding="utf-8"))
    phones=data["iNaturalist_phone"]+data["uganda_iPhone_X"]
    with gzip.open(HERE/"corpus10k_scapes_acquired.jsonl.gz","rt",encoding="utf-8") as file:
        scapes=list(map(json.loads,file))
    audio=([("strong/"+r["audio"],r) for r in strong]+[("apps/"+r["local_file"],r) for r in phones]
           +[("strong/phone-scapes/"+r["audio"],r) for r in scapes])
    if len({r["sha256"] for _,r in audio})!=len(audio):
        raise ValueError("Duplicated supplemental audio")
    destination.parent.mkdir(exist_ok=True,parents=True)
    tmp=destination.with_suffix(".partial")
    with ZipFile(tmp,"w",compression=ZIP_STORED,allowZip64=True) as archive:
        for member,row in audio:
            path=(cache/member).resolve()
            if not path.is_relative_to(cache.resolve()):
                raise ValueError(member)
            raw=path.read_bytes()
            if len(raw)!=row["bytes"] or hashlib.sha256(raw).hexdigest()!=row["sha256"]:
                raise ValueError("Invalid source "+member)
            archive.writestr(member,raw)
        archive.write(HERE/"corpus10k_strong.jsonl.gz","strong/manifest.jsonl.gz")
        archive.write(HERE/"corpus10k_scapes_acquired.jsonl.gz","strong/phone-scapes/manifest.jsonl.gz")
        archive.writestr("apps/manifest.json",json.dumps(phones,ensure_ascii=False).encode())
    with ZipFile(tmp) as archive:
        if archive.testzip() is not None or len(archive.namelist())!=len(audio)+3:
            raise ValueError("Damaged supplemental release")
    os.replace(tmp,destination)
    print(len(phones)+len(scapes),"phone recordings;",len(strong),"timed soundscapes;",destination.stat().st_size,"bytes")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cache",type=Path)
    cli.add_argument("destination",type=Path)
    args=cli.parse_args()
    build(args.cache,args.destination)
