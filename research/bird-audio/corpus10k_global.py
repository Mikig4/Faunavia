"""Index public, individually licensed avian originals across recording devices."""
import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import csv
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote, unquote, urlsplit
from zipfile import ZipFile

from corpus10k_audio import HERE, INDEX_SHA256, ORIGINALS, binomial, digest, fetch_one, json_lines, known_birds, write_rows
from corpus10k_esp_objects import PREFIX
from corpus10k_xc import SOFTWARE_IDENTIFICATION, annotations, archive_rows, background_taxa, historical_ids, media_license_url, recordist_notes

HASHES={"naturalis.dwca.zip":"a06de454e5f097d73b0f21591ee468bf692d1c0f410de19f25ff516088ed97fa",
        "esp-oggetti.jsonl.gz":"9d282cd290f4e17e11c29aa8a10ace81f11225367e37d1e6679d83a1031db685",
        "esp-all-20260622.csv":INDEX_SHA256}


def index(root):
    sources=root/"fonti"
    for name,checksum in HASHES.items():
        if digest(sources/name)!=checksum:
            raise ValueError(f"Different source edition: {name}")
    path=sources/"xc-tutti.sqlite"
    stage=path.with_suffix(".building")
    con=sqlite3.connect(stage)
    con.executescript("""
        PRAGMA journal_mode=memory;
        DROP TABLE IF EXISTS objects; DROP TABLE IF EXISTS media; DROP TABLE IF EXISTS mirror; DROP TABLE IF EXISTS eligible;
        CREATE TABLE objects(name TEXT PRIMARY KEY,xc TEXT,base TEXT,bytes INTEGER,md5 TEXT,generation TEXT);
        CREATE TABLE media(id TEXT PRIMARY KEY,url TEXT,base TEXT,rights TEXT,creator TEXT,seconds REAL,quality TEXT);
        CREATE TABLE mirror(id TEXT,rel TEXT,basis TEXT);
        CREATE TABLE eligible(id TEXT PRIMARY KEY,species TEXT,has_background INTEGER,has_intervals INTEGER,
            bytes INTEGER,source_md5 TEXT,reserved INTEGER,recordist TEXT,payload TEXT);
    """)
    print("Indexing verified public object listing",flush=True)
    def objects():
        for r in json_lines(sources/"esp-oggetti.jsonl.gz"):
            name=r["name"].removeprefix(PREFIX)
            base=unquote(name.rsplit("/",1)[-1])
            match=re.match(r"^(XC\d+)(?!\d)",base,re.I)
            if Path(base).suffix.lower() in {".wav",".mp3",".ogg",".flac",".m4a"} and r.get("md5Hash"):
                yield name,match[1].upper() if match else None,base,int(r["size"]),r["md5Hash"],r["generation"]
    con.executemany("INSERT INTO objects VALUES(?,?,?,?,?,?)",objects())
    con.execute("CREATE INDEX objects_id ON objects(xc,base)")
    csv.field_size_limit(32_000_000)
    with (sources/"esp-all-20260622.csv").open(newline="",encoding="utf-8-sig") as file:
        con.executemany("INSERT INTO mirror VALUES(?,?,?)",
                        (("XC"+r["xc_id"],r["relative_path"],r["basisOfRecord"]) for r in csv.DictReader(file)
                         if r["xc_id"].isdigit() and r["relative_path"] and r["class"].lower()=="aves"))
    con.execute("CREATE INDEX mirror_id ON mirror(id)")
    con.commit()
    birds=known_birds(sources/"naturalis.dwca.zip",verify_order=True)
    historic,_=historical_ids()
    reserved={"XC"+str(i) for i in historic}
    for manifest in (sources/"telefoni-completo.jsonl.gz",sources/"telefoni-hardware-completo.jsonl.gz",
                     sources/"telefoni-da-rivedere.jsonl.gz",sources/"intervalli-con-recupero.jsonl.gz",
                     HERE/"corpus10k_ceb.jsonl.gz",HERE/"corpus10k_direct.jsonl.gz",HERE/"corpus10k_nbm.jsonl.gz",
                     HERE/"corpus10k_jeantet.jsonl.gz"):
        if manifest.exists():
            for record in json_lines(manifest):
                reserved.update(str(record.get(k)) for k in ("id","parent_id") if str(record.get(k)).startswith("XC"))
    counts=Counter()
    with ZipFile(sources/"naturalis.dwca.zip") as source:
        def media():
            for r in archive_rows(source,"Multimedia.txt"):
                if r["type"]!="Sound" or not r["creator"] or not media_license_url(r["license"]):
                    continue
                url=urlsplit(r["accessURI"])
                if url.scheme!="https" or url.hostname not in {"xeno-canto.org","www.xeno-canto.org"}:
                    continue
                duration=re.fullmatch(r"([\d.]+)\s*s",r["description"])
                yield ("XC"+r["CoreId"].partition("@")[0],r["accessURI"],unquote(url.path.rsplit("/",1)[-1]),
                       r["license"],r["creator"],float(duration[1]) if duration else None,r["Rating"])
        con.executemany("INSERT OR IGNORE INTO media VALUES(?,?,?,?,?,?,?)",media())
        con.commit()
        print("Joining species and individual media licences",flush=True)
        for i,r in enumerate(archive_rows(source,"Occurrence.txt"),1):
            focal=r["genus"]+" "+r["specificEpithet"]
            if (r["basisOfRecord"]!="HumanObservation" or r["identificationRemarks"] or not r["recordedBy"]
                    or r["taxonRank"] not in {"species","subspecies"} or focal not in birds):
                counts["without_human_species_identity"]+=1
                continue
            note,seen,playback=recordist_notes(r["fieldNotes"])
            if playback=="yes" or SOFTWARE_IDENTIFICATION.search(note):
                counts["declared_playback_or_software_identification"]+=1
                continue
            sid=r["catalogNumber"]
            m=con.execute("SELECT url, base,rights,creator,seconds,quality FROM media WHERE id=?",(sid,)).fetchone()
            if not m:
                counts["no_licensed_media"]+=1
                continue
            url,base,licence,creator,seconds,quality=m
            listed=con.execute("SELECT name,bytes,md5,generation FROM objects WHERE xc=? AND base=?",(sid,base)).fetchall()
            if not listed:
                # Older sources often lack an XC number in the filename. Require the exact catalogue
                # filename and an independent XC ID-to-path join through the ESP metadata.
                for rel,basis in con.execute("SELECT rel,basis FROM mirror WHERE id=?",(sid,)):
                    if unquote(rel.rsplit("/",1)[-1])!=base:
                        continue
                    for candidate in {rel,unquote(rel)}:
                        listed.extend(con.execute("SELECT name,bytes,md5,generation FROM objects WHERE name=? AND base=?",
                                                  (candidate,base)).fetchall())
            if not listed or len({(n,md5) for _,n,md5,_ in listed})!=1:
                counts["absent_or_ambiguous_source_object"]+=1
                continue
            name,size,md5,generation=min(listed)
            others=sorted({binomial(n) for n in background_taxa(r["Associated Taxa"]) if binomial(n) in birds}-{focal})
            events=[b for b in annotations(r,counts) if binomial(b["scientific_name"]) in birds]
            row=dict(id=sid,parent_id=sid,source="xc-global",focal_species=focal,background_birds=others,
                     local_audio=f"audio/{sid[-2:]}/{sid}{Path(base).suffix.lower()}",reference_duration_s=seconds,
                     archive_audio_url=url,observation_url=f"https://xeno-canto.org/{sid[2:]}",
                     date=r["eventDate"],country=r["country"],recordist=r["recordedBy"],attribution=creator,
                     audio_license=licence,media_license_url=media_license_url(licence),quality=quality,
                     animal_seen=seen,playback_used=playback,timed_boxes=events,listed_size=size,
                     listed_generation=generation,listed_md5=md5,mirror_url=ORIGINALS+quote(name,safe="/")+"?generation="+generation)
            con.execute("INSERT INTO eligible VALUES(?,?,?,?,?,?,?,?,?)",(sid,focal,bool(others),bool(events),size,
                        md5,sid in reserved,r["recordedBy"],json.dumps(row,ensure_ascii=False,separators=(",",":"))))
            if i%100000==0:
                con.commit()
                print(i,"source occurrences processed",flush=True)
    con.commit()
    stat=con.execute("SELECT COUNT(*),COUNT(DISTINCT source_md5),COUNT(DISTINCT species),SUM(has_background),SUM(has_intervals),SUM(bytes),SUM(reserved) FROM eligible").fetchone()
    fields=("source_ids","source_content_md5s","focal_names","with_named_background","with_annotator_intervals","media_bytes","reserved_for_existing_cohorts")
    summary={**dict(zip(fields,stat)), "inputs_sha256":HASHES,"source_exclusions":dict(counts)}
    for table in ("objects","media","mirror"):
        con.execute("DROP TABLE "+table)
    con.execute("CREATE INDEX eligible_priority ON eligible(species,has_intervals DESC,has_background DESC,bytes,id)")
    con.commit()
    con.execute("VACUUM")
    con.close()
    os.replace(stage,path)
    with sqlite3.connect(path) as con:
        catalogue=sources/"xc-tutti-annotati.jsonl.gz"
        write_rows(catalogue,(json.loads(row[0]) for row in con.execute("SELECT payload FROM eligible ORDER BY id")))
    summary["local_catalogue"]=catalogue.name
    summary["catalogue_sha256"]=digest(catalogue)
    (HERE/"corpus10k_global_index.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(summary,flush=True)


def selection(con,byte_limit):
    # Visit a broad range of species and recordists before collecting repeats from a single contributor.
    # The window functions sort only keys and scalar evidence. Fetch JSON after choosing an original.
    query="""
        WITH uniq AS (
            SELECT id,species,bytes,recordist,has_intervals,has_background,
                   row_number() OVER (PARTITION BY source_md5 ORDER BY reserved DESC,has_intervals DESC,has_background DESC,id) AS dupe,
                   reserved FROM eligible
        ), author_rank AS (
            SELECT *,row_number() OVER (PARTITION BY species,recordist ORDER BY has_intervals DESC,
                (has_background AND bytes<=1000000) DESC,bytes,id) AS ar
            FROM uniq WHERE dupe=1 AND reserved=0
        ), taxon_rank AS (
            SELECT *,row_number() OVER (PARTITION BY species ORDER BY has_intervals DESC,
                (has_background AND bytes<=1000000) DESC,ar,bytes,id) AS sr FROM author_rank
        ) SELECT id,bytes FROM taxon_rank ORDER BY CASE WHEN has_intervals THEN 0
                WHEN sr=1 THEN 1 WHEN sr<=3 THEN 2 WHEN has_background AND bytes<=1000000 THEN 3 ELSE 4 END,
                sr,bytes,id
    """
    used=0
    for sid,size in con.execute(query):
        if size<=0 or used+size>byte_limit:
            continue
        used+=size
        yield sid


def global_row(row,proof):
    boxes=[box for box in row["timed_boxes"] if 0<=box["start_time"]<box["end_time"]<=proof["duration_s"]]
    return dict(row,**{k:v for k,v in proof.items() if k not in row},usable_timed_boxes=boxes,
                annotation_scope="Focal species and named background birds for the entire recording; expert intervals when supplied")


def acquire(root,byte_limit,workers):
    destination=root/"xc-tutti"
    destination.mkdir(parents=True,exist_ok=True)
    state=sqlite3.connect(destination/"verificati.sqlite")
    state.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,payload TEXT NOT NULL)")
    seen={r[0] for r in state.execute("SELECT id FROM receipts")}
    def publish():
        state.commit()
        write_rows(destination/"verified.jsonl.gz",(json.loads(r[0]) for r in state.execute("SELECT payload FROM receipts ORDER BY id")))
    with sqlite3.connect(root/"fonti/xc-tutti.sqlite") as db:
        db.execute("PRAGMA temp_store=MEMORY")
        planned=list(selection(db,byte_limit))
        ids=iter(sid for sid in planned if sid not in seen)
        print(len(planned),"selected distinct source objects;",len(seen),"already indexed locally",flush=True)
        errors={}
        with ThreadPoolExecutor(workers) as pool:
            pending={}
            while True:
                while len(pending)<workers:
                    sid=next(ids,None)
                    if sid is None:
                        break
                    row=json.loads(db.execute("SELECT payload FROM eligible WHERE id=?",(sid,)).fetchone()[0])
                    pending[pool.submit(fetch_one,(destination,row))]=row
                if not pending:
                    break
                completed,_=wait(pending,return_when=FIRST_COMPLETED)
                for task in completed:
                    row=pending.pop(task)
                    sid,proof,error=task.result()
                    if error:
                        errors[sid]=error
                        continue
                    accepted=global_row(row,proof)
                    state.execute("INSERT INTO receipts VALUES(?,?)",(sid,json.dumps(accepted,ensure_ascii=False,separators=(",",":"))))
                    seen.add(sid)
                    if len(seen)%100==0:
                        state.commit()
                    if len(seen)%2000==0 or len(seen)==100:
                        publish()
                        print(len(seen),"verified originals",flush=True)
    publish()
    state.close()
    (destination/"excluded.json").write_text(json.dumps(errors,indent=2),encoding="utf-8")
    print(len(seen),"verified;",len(errors),"excluded",flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--collect-gb",type=float,help="Cumulative decimal gigabytes of original media in this cohort")
    cli.add_argument("--workers",type=int,default=32)
    args=cli.parse_args()
    if args.collect_gb is None:
        index(args.root)
    elif args.collect_gb>0 and args.workers>0:
        acquire(args.root,int(args.collect_gb*1_000_000_000),args.workers)
    else:
        cli.error("A positive transfer volume and worker count are required")
