"""Prepare the independent Sonoma sessions and the Italian file-label check."""
import argparse
import csv
import hashlib
import json
import re
import struct
import zipfile
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen
from time import sleep

HERE = Path(__file__).resolve().parent
SONOMA = "https://zenodo.org/records/6512218/files/soundscape_test_wavs.zip"


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf8"))


def rank(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fresh_sonoma(annotation_csv):
    old = load("temporal-phones.json")
    prior = {r["file"] for r in old["recordings"] + load("finetune-new-phones.json")}
    prior.update(r["id"] + ".wav" for r in load("phone-lg.json")["recordings"])
    sessions = {(n[:8], n[16:26]) for n in prior}
    devices = {r["device"] for r in old["recordings"] if r["split"] == "test"}
    names = dict(old["species_codes"], WEME="Sturnella neglecta", PIWO="Dryocopus pileatus")
    records = defaultdict(lambda: defaultdict(set))
    with annotation_csv.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            n = r["RegistryName"]
            if n[:8] in devices and (n[:8], n[16:26]) not in sessions and r["secs"]:
                t = float(r["secs"])
                if 0 <= t < 60:
                    records[n][int(t)].add(r["species"])
    out = []
    for n, events in sorted(records.items()):
        wins = [set().union(*(v for t,v in events.items() if t//5 == j)) for j in range(12)]
        row = dict(file=n, device=n[:8], deployment=n[:15], panel="new_sessions",
                   windows=[sorted(names[c] for c in win) for win in wins], pair_type=None)
        simultaneous = [t for t, v in events.items() if len(v) >= 2]
        nearby = [j for j, v in enumerate(wins) if len(v) >= 2]
        if nearby:
            if simultaneous:
                t = min(simultaneous, key=lambda t: rank(f"pair/{n}/{t}"))
                pair, window, kind = events[t], t//5, "same_second"
            else:
                window = min(nearby, key=lambda j: rank(f"recurrence-window/{n}/{j}"))
                pair, kind = wins[window], "same_window"
            counts = Counter(c for v in events.values() for c in v)
            a,b = sorted(pair, key=lambda c:(counts[c],c))[:2]
            row.update(target_window=window, secondary=names[a], companion=names[b], pair_type=kind)
        out.append(row)
    return out


def italian(candidates, labels):
    with labels.open(encoding="utf-8-sig", newline="") as f:
        birds = {r["scientific_name"] for r in csv.DictReader(f) if r["taxon_group"] == "Aves"}
    old = {r["id"] for r in load("phone-xc.json") + load("temporal-xc.json")}
    phone = re.compile(r"iphone|smartphone|\bphone\b|mobile|samsung|redmi|huawei|pixel|xiaomi|oneplus|motorola|android|oppo|galaxy|nokia|cellulare|telefonino|fairphone", re.I)
    rows = []
    for r in json.loads(candidates.read_text(encoding="utf8")):
        dur = re.fullmatch(r"(\d+) s", r["duration"] or "")
        bg = r["bg"].removeprefix("has background sounds: ").strip()
        if (r["country"] == "Italy" and r["xc"] not in old and phone.search(r["device"])
            and dur and 15 <= int(dur[1]) <= 60 and r["sp"] in birds and bg in birds
            and r["sp"] != bg and r["url"].startswith("https://xeno-canto.org/")
            and r["license"].startswith("CC") and "playback used:yes" not in r["notes"].lower()):
            rows.append(dict(file=r["xc"], device=r["device"], panel="italy", secondary=bg,
                             companion=r["sp"], author=r["author"], date=r["date"], license=r["license"],
                             url=r["url"], page="https://xeno-canto.org/"+r["xc"][2:]))
    picked = []
    for limit in (1,2):
        for r in sorted(rows, key=lambda r:rank("recurrence-italy-v1/"+r["file"])):
            if (len(picked) < 20 and sum(x["author"] == r["author"] for x in picked) < limit
                and all((r["author"],r["date"]) != (x["author"],x["date"]) for x in picked)):
                picked.append(r)
    return picked


def fetch_all(rows, work, index):
    work.mkdir(parents=True, exist_ok=True)
    tail = index.read_bytes()
    offset = struct.unpack_from("<I", tail, len(tail)-6)[0] - tail.find(b"PK\x01\x02")
    with zipfile.ZipFile(index) as z:
        members = {r["file"]: z.getinfo("soundscape_test_wavs/"+r["file"]) for r in rows if r["panel"] != "italy"}
    def fetch(r):
        name = r["file"]
        path = work/name
        for trial in range(3):
            try:
                if not path.exists():
                    if name in members:
                        m = members[name]
                        start = offset + m.header_offset
                        req = Request(f"{SONOMA}?member={start}", headers={"Range":f"bytes={start}-{start+m.compress_size+400}"})
                        with urlopen(req, timeout=45) as f:
                            if f.status != 206 or not f.headers["Content-Range"].startswith(f"bytes {start}-"):
                                raise ValueError("Invalid ZIP range")
                            data = f.read()
                        a,b = struct.unpack_from("<HH",data,26)
                        if data[:4] != b"PK\x03\x04" or data[30:30+a].decode() != m.filename:
                            raise ValueError("Invalid ZIP entry")
                        data = zlib.decompress(data[30+a+b:30+a+b+m.compress_size],-15)
                        if len(data) != m.file_size or zlib.crc32(data) != m.CRC:
                            raise ValueError("ZIP member checksum failed")
                    else:
                        with urlopen(Request(r["url"],headers={"User-Agent":"Faunavia audio research/1.0"}),timeout=45) as f:
                            data = f.read()
                        if not data or data.lstrip().startswith(b"<"):
                            raise ValueError("Expected audio")
                    tmp = path.with_suffix(".part")
                    tmp.write_bytes(data)
                    tmp.replace(path)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if "sha256" in r and r["sha256"] != digest:
                    raise ValueError(f"Manifest checksum mismatch for {name}")
                r["sha256"] = digest
                return
            except (ValueError, OSError) as exc:
                if trial == 2:
                    raise RuntimeError(f"{name}: {exc}") from exc
                sleep(2**trial)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch,rows))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="action", required=True)
    build = sub.add_parser("build", help="Recreate the selection from the archived source tables")
    for key in ("annotations", "index", "candidates", "labels", "audio", "output"):
        build.add_argument(key,type=Path)
    fetch = sub.add_parser("fetch", help="Retrieve exactly the files in the published manifest")
    fetch.add_argument("audio", type=Path)
    fetch.add_argument("--index", type=Path, help="Previously cached final 100000 bytes of the Sonoma ZIP")
    args = ap.parse_args()
    if args.action == "build":
        rows = fresh_sonoma(args.annotations) + italian(args.candidates,args.labels)
    else:
        rows = load("recurrence-new-phones.json")
        if not args.index:
            args.audio.mkdir(parents=True,exist_ok=True)
            args.index = args.audio/"sonoma-zip-tail.bin"
            if not args.index.exists():
                req=Request(SONOMA+"?part=recurrence-directory",headers={"Range":"bytes=-100000"})
                with urlopen(req,timeout=45) as f:
                    if f.status!=206 or not f.headers.get("Content-Range","").startswith("bytes "):
                        raise ValueError("Server did not return the requested ZIP directory")
                    data=f.read(100001)
                if len(data)!=100000 or data[-22:-18]!=b"PK\x05\x06":
                    raise ValueError("Incomplete ZIP directory")
                args.index.write_bytes(data)
    print(Counter(r["panel"] for r in rows), flush=True)
    fetch_all(rows,args.audio,args.index)
    if args.action=="build":
        args.output.write_text(json.dumps(rows,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
