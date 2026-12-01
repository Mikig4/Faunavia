"""List published original-media objects to find files missing from the June research CSV."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import time

import requests

API="https://storage.googleapis.com/storage/v1/b/esp-data-274503/o"
PREFIX="xeno-canto/v0.1.0/raw/audio/"
CUTS=["","A","C","F","I","L","O","R","U","X","XC1","XC2","XC3","XC4","XC5","XC6","XC7","XC8","XC9","Y","a",None]


def save_page(path, payload):
    temp=path.with_suffix(".partial")
    with temp.open("wb") as file, gzip.GzipFile(filename="",fileobj=file,mode="wb",mtime=0) as out:
        out.write(json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode())
    os.replace(temp,path)


def read_range(task):
    dest,number,lower,upper=task
    params=dict(prefix=PREFIX,startOffset=PREFIX+lower,maxResults=1000,
                fields="nextPageToken,items(name,size,md5Hash,generation)")
    if upper is not None:
        params["endOffset"]=PREFIX+upper
    pages=[]
    with requests.Session() as session:
        session.headers["User-Agent"]="Faunavia-Bioacoustics/1.0"
        while True:
            path=dest/f"{number:02d}-{len(pages):04d}.json.gz"
            if path.exists():
                with gzip.open(path,"rt",encoding="utf-8") as file:
                    page=json.load(file)
            else:
                for attempt in range(5):
                    try:
                        resp=session.get(API,params=params,timeout=(15,100))
                        resp.raise_for_status()
                        page=resp.json()
                        break
                    except (requests.RequestException,ValueError):
                        if attempt==4:
                            raise
                        time.sleep(2**attempt)
                save_page(path,page)
            pages.append(path)
            token=page.get("nextPageToken")
            if not token:
                break
            params["pageToken"]=token
    return pages


def main(cache,output,workers):
    cache.mkdir(parents=True,exist_ok=True)
    tasks=[(cache,index,lower,upper) for index,(lower,upper) in enumerate(zip(CUTS,CUTS[1:]))]
    with ThreadPoolExecutor(workers) as pool:
        pages=list(pool.map(read_range,tasks))
    count=0
    previous=""
    temp=output.with_suffix(".partial")
    with temp.open("wb") as file, gzip.GzipFile(filename="",fileobj=file,mode="wb",mtime=0) as out:
        for paths in pages:
            for path in paths:
                with gzip.open(path,"rt",encoding="utf-8") as part:
                    for row in json.load(part).get("items",[]):
                        if not row["name"].startswith(PREFIX) or row["name"]<=previous:
                            raise ValueError("Invalid listing order or duplicate object: "+row["name"])
                        previous=row["name"]
                        out.write((json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n").encode())
                        count+=1
    os.replace(temp,output)
    with output.open("rb") as result:
        sha=hashlib.file_digest(result,"sha256").hexdigest()
    print(count,"original-media objects indexed;",sha,flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cache",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--workers",type=int,default=5)
    args=cli.parse_args()
    main(args.cache,args.output,args.workers)
