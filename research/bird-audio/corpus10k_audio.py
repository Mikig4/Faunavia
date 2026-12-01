"""Collect and audit identified phone recordings from a published audio mirror."""
import argparse
import base64
from collections import Counter, defaultdict, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import date
import csv
import gzip
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen
import zipfile

import numpy as np
import requests
import soundfile as sf

HERE = Path(__file__).resolve().parent
WORK = Path(tempfile.gettempdir()) / "faunavia-corpus10k" / "xc"
ORIGINALS = "https://storage.googleapis.com/esp-data-274503/xeno-canto/v0.1.0/raw/audio/"
INDEX = "https://storage.googleapis.com/esp-data-274503/xeno-canto/v0.1.0/raw/all_20260622_v1.csv"
INDEX_SHA256 = "3de00ab6c754ea1bce4bc4f6f8d24561f556509417b71576164a11e448311199"
CATALOGUE = HERE / "corpus10k_xc_catalogue.jsonl.gz"
RELEASE = HERE / "corpus10k_recordings.jsonl.gz"
SUMMARY = HERE / "corpus10k_audit.json"
TARGET = 10240
LOCAL = threading.local()
MACHINE_ID = re.compile(r"(?:identif(?:ied|ication)|detect(?:ion|ed))\s+(?:only\s+)?(?:by|with|using|from)\s+(?:the\s+)?(?:merlin|birdnet)|(?:merlin|birdnet)[ -](?:identification|detection)", re.I)
TABLET = re.compile(r"\b(i[ -]?pad|i[ -]?pod|tablet|galaxy\s+tab|matebook|laptop)\b", re.I)
OTHER_CAPTURE = re.compile(r"\b(?:recorded|recording made|captured|enregistré|grabado|registrat[oa])\s+"
                           r"(?:with|on|using|avec|sur|con|su)\s+(?:(?:my|a|an|the|un|una)\s+)?"
                           r"(?:Canon\s+(?:EOS|R\d)|Nikon\s+[DZ]\d|Tascam\s+DR|Zoom\s+[HF]\d|AudioMoth)\b",re.I)
DEVICE_CONFLICTS = {"XC1084919": "The recordist names a Canon R3 in the November Naturalis notes."}
# Orders in the species rows of the published eBird taxonomy used by evaluate.py
# (taxonomy.csv SHA-256 4dc6121e3767b965188da1db0383a5867c905f6128830a4d96bfc0e8a851aedc).
BIRD_ORDERS = set("""ACCIPITRIFORMES AEGOTHELIFORMES ANSERIFORMES APODIFORMES APTERYGIFORMES
BUCEROTIFORMES CAPRIMULGIFORMES CARIAMIFORMES CASUARIIFORMES CATHARTIFORMES CHARADRIIFORMES
CICONIIFORMES COLIIFORMES COLUMBIFORMES CORACIIFORMES CUCULIFORMES EURYPYGIFORMES FALCONIFORMES
GALLIFORMES GAVIIFORMES GRUIFORMES LEPTOSOMIFORMES MESITORNITHIFORMES MUSOPHAGIFORMES
NYCTIBIIFORMES OPISTHOCOMIFORMES OTIDIFORMES PASSERIFORMES PELECANIFORMES PHAETHONTIFORMES
PHOENICOPTERIFORMES PICIFORMES PODARGIFORMES PODICIPEDIFORMES PROCELLARIIFORMES PSITTACIFORMES
PTEROCLIFORMES RHEIFORMES SPHENISCIFORMES STEATORNITHIFORMES STRIGIFORMES STRUTHIONIFORMES
SULIFORMES TINAMIFORMES TROGONIFORMES""".split())


def json_lines(path):
    with gzip.open(path,"rt",encoding="utf-8") as handle:
        yield from map(json.loads,handle)


def write_rows(path, rows):
    temp = path.with_suffix(".partial")
    with temp.open("wb") as raw, gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as out:
        for row in rows:
            out.write((json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n").encode())
    os.replace(temp,path)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def nominal_seconds(row):
    found=re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*s\s*",row["duration_archive"])
    return float(found[1]) if found else None


def recorded_after_cutoff(row):
    try:
        return date.fromisoformat(row.get("date") or "")>date(2026,1,6)
    except ValueError:
        return False


def diverse_order(rows):
    """Keep discoveries repeatable and spread each priority tier across focal species."""
    tiers=defaultdict(lambda:defaultdict(list))
    for r in rows:
        tier=0 if r["timed_boxes"] else 1 if r["background_birds"] else 2
        tiers[tier][r["focal_species"]].append(r)
    for groups in sorted(tiers):
        species=tiers[groups]
        queues=[]
        for name in sorted(species):
            part=species[name]
            part.sort(key=lambda r:hashlib.sha256(("phones-v4/"+r["id"]).encode()).digest())
            queues.append(deque(part))
        while queues:
            for queue in queues:
                yield queue.popleft()
            queues=[q for q in queues if q]


def binomial(name):
    return " ".join(name.split()[:2])


def known_birds(archive_path, verify_order=False):
    from corpus10k_xc import archive_rows
    with zipfile.ZipFile(archive_path) as archive:
        return {r["genus"]+" "+r["specificEpithet"] for r in archive_rows(archive,"Occurrence.txt")
                if r["collectionCode"]=="Wildlife sounds - Birds" and r["taxonRank"] in {"species","subspecies"}
                and (not verify_order or BIRD_ORDERS.intersection(r["higherClassification"].upper().split("|")))}


def plan(index, destination, catalogues, archive_path, multi_only=False, population="phone"):
    csv.field_size_limit(32_000_000)
    birds=known_birds(archive_path)
    rows={}
    for catalogue in catalogues:
        for r in json_lines(catalogue):
            eligible=r["phone_family"] if population!="timed-field" else not r["phone_family"] and r["timed_boxes"]
            if eligible and r["focal_species"].casefold()!="mystery mystery":
                rows.setdefault(r["id"],r)
    selected={}
    skipped=Counter()
    with index.open(encoding="utf-8-sig",errors="replace" if index.suffix==".part" else "strict",newline="") as stream:
        for m in csv.DictReader(stream):
            if any(value is None for value in m.values()) or None in m:
                continue
            sid="XC"+m["xc_id"].strip()
            if sid not in rows or sid in selected:
                continue
            r=rows[sid]
            license_url=m["media_license_url"].lower().replace("http://","https://").rstrip("/")
            source_license=(r["audio_license_url"] or "").lower().rstrip("/")
            names={v.strip().casefold() for v in (m["species"],m["scientific_name_unified"],m["canonical_name"])}
            rel=m["relative_path"]
            notes=" ".join(m.get(f) or "" for f in ("fieldNotes","description","occurrenceRemarks"))
            old_name=unquote(urlsplit(m.get("media_url") or "").path).rsplit("/",1)[-1]
            source_name=unquote(urlsplit(r["audio_url"]).path).rsplit("/",1)[-1]
            same_filename=bool(source_name and old_name==source_name and
                               source_name==unquote(rel.rsplit("/",1)[-1]))
            playback=r.get("playback_used")=="yes" or bool(re.search(r"playback used:\s*yes",notes,re.I))
            human_mirror=m["basisOfRecord"].upper()=="HUMAN_OBSERVATION"
            mirror_conflict=(m["source_version"]=="xc_api_recovery" and m["basisOfRecord"]=="MachineObservation")
            if population!="timed-field" and (TABLET.search(r["device"]) or OTHER_CAPTURE.search(notes) or sid in DEVICE_CONFLICTS):
                skipped["conflicting_capture_device"]+=1
            elif not all(urlsplit(url).hostname in {"creativecommons.org","www.creativecommons.org"}
                       for url in (license_url,source_license)):
                skipped["licence"]+=1
            elif m["class"].lower()!="aves" or (
                    r["focal_species"].casefold() not in names and not same_filename):
                skipped["missing_audio_or_taxonomy_disagreement"]+=1
            elif (MACHINE_ID.search(notes) or r.get("possible_software_identification_in_remarks")
                  or not (human_mirror or mirror_conflict)
                  or ((mirror_conflict or playback) != (population=="phone-review"))):
                skipped["playback_or_identification_evidence"]+=1
            elif (not rel or Path(rel).suffix.lower() not in {".mp3",".wav",".flac",".ogg"}
                  or not (re.match(rf"^{sid}(?!\d)",rel.rsplit("/",1)[-1],re.I) or same_filename)):
                skipped["media_identity"]+=1
            else:
                backgrounds=sorted({binomial(name) for name in r["background_species"] if binomial(name) in birds}
                                   - {binomial(r["focal_species"]),"Mystery mystery"})
                boxes=[box for box in r["timed_boxes"] if binomial(box["scientific_name"]) in birds]
                if population=="timed-field" and not boxes:
                    skipped["no_accepted_bird_box"]+=1
                    continue
                selected[sid]=dict(r,background_birds=backgrounds,timed_boxes=boxes,
                    original_only_nd=any("-nd" in url for url in (license_url,source_license)),
                    mirror_lists_audio=m["audio_exists"].lower()=="true",
                    mirror_species=m["species"],mirror_species_matches=r["focal_species"].casefold() in names,
                    population=population,phone_evidence=r.get("device_evidence") if r["phone_family"] else None,
                    confirmed_playback_flag=playback,source_type_conflict=mirror_conflict,mirror_basis=m["basisOfRecord"],
                    mirror_url=ORIGINALS+quote(rel,safe="/"),mirror_license=license_url,
                    local_audio="audio/"+sid[-2:]+"/"+sid+Path(rel).suffix.lower(),mirror_index=INDEX,
                    reference_duration_s=nominal_seconds(r))
    ordered=list(diverse_order(r for r in selected.values() if not multi_only or r["background_birds"]))
    write_rows(destination,ordered)
    if index.stat().st_size==1_174_503_110:
        provenance=dict(population=population,metadata_candidates=len(rows),eligible=len(ordered),
                        index=INDEX,index_sha256=digest(index),archive_sha256=digest(archive_path),
                        input_catalogues={c.name:digest(c) for c in catalogues},exclusions=dict(skipped),
                        plan_sha256=digest(destination))
        destination.with_suffix(".source.json").write_text(json.dumps(provenance,indent=2)+"\n",encoding="utf-8")
    print("Selected",len(ordered),population,"originals,",sum(bool(r["background_birds"]) for r in ordered),
          "with backgrounds; exclusions",dict(skipped),flush=True)


def inspect_pcm(path, reference_duration):
    pcm_hash=hashlib.sha256()
    with sf.SoundFile(path) as sound:
        rate,channels=sound.samplerate,sound.channels
        if rate<=0 or channels<=0:
            raise ValueError("Invalid stream geometry")
        pcm_hash.update(f"{rate}/{channels}/s16le\n".encode())
        frames=0
        floor,ceiling=32767,-32768
        # A compressed stream can end sooner than the frame count in its header.
        # SoundFile.blocks uses the requested length even after a short read.
        while len(block:=sound.read(65536,dtype="int16",always_2d=True)):
            frames+=len(block)
            floor=min(floor,int(np.min(block)))
            ceiling=max(ceiling,int(np.max(block)))
            pcm_hash.update(block.astype("<i2",copy=False).tobytes())
        duration=frames/rate
        if not frames or ceiling<=floor or frames!=sound.frames:
            raise ValueError("Silent, empty or truncated audio")
        if reference_duration is not None and abs(duration-reference_duration)>max(1.5,reference_duration*0.04):
            raise ValueError(f"Duration differs from catalogue ({duration:.3f}, {reference_duration})")
    return dict(sample_rate=rate,channels=channels,frames=frames,duration_s=duration,pcm_sha256=pcm_hash.hexdigest())


def inspect_audio(path, reference_duration):
    try:
        return inspect_pcm(path, reference_duration)
    except (ValueError, RuntimeError) as original_error:
        ffmpeg=shutil.which("ffmpeg")
        if not ffmpeg:
            try:
                from imageio_ffmpeg import get_ffmpeg_exe
                ffmpeg=get_ffmpeg_exe()
            except (ImportError,RuntimeError):
                raise original_error
        with tempfile.TemporaryDirectory() as directory:
            wav=Path(directory)/"decoded.wav"
            command=[ffmpeg,"-nostdin","-v","error","-xerror","-i",str(path),"-map","0:a:0",
                     "-c:a","pcm_s16le","-f","wav",str(wav)]
            try:
                result=subprocess.run(command,capture_output=True,timeout=600)
            except subprocess.TimeoutExpired:
                raise ValueError("Secondary decoder timed out") from original_error
            if result.returncode:
                raise original_error
            return inspect_pcm(wav, reference_duration)


def download_part(session,url,temporary,checkpoint,saved,offset):
    chunked=url.startswith(ORIGINALS)
    last=offset+2*1024*1024-1
    headers={"User-Agent":session.headers["User-Agent"],"Accept-Encoding":"identity"}
    if chunked:
        headers["Range"]=f"bytes={offset}-{last}"
    request_url=url
    if offset and "generation=" not in urlsplit(url).query:
        query=urlencode({"generation":saved["storage_generation"]})
        request_url+=("&" if urlsplit(url).query else "?")+query
    with urlopen(Request(request_url,headers=headers),timeout=75) as response:
        generation=response.headers.get("x-goog-generation")
        if response.status==206:
            extent=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",response.headers.get("Content-Range",""))
            if not extent or not chunked or not generation:
                raise OSError("Unverified byte range from media mirror")
            begin,end,total=map(int,extent.groups())
            if begin!=offset or end!=min(last,total-1) or (offset and (
                    total!=saved["bytes"] or generation!=saved["storage_generation"])):
                checkpoint.unlink(missing_ok=True)
                raise OSError("Media range belongs to a different object or offset")
            expected_size=end+1
        else:
            offset=0
            total=int(response.headers["Content-Length"])
            expected_size=total
        if total<=0:
            raise ValueError("Empty storage object")
        if not offset:
            saved=dict(url=url,bytes=total,storage_hash=",".join(response.headers.get_all("x-goog-hash",[])),
                       storage_generation=generation)
            checkpoint.write_text(json.dumps(saved),encoding="utf-8")
        with temporary.open("ab" if offset else "wb") as out:
            while block:=response.read(64*1024):
                out.write(block)
    if temporary.stat().st_size!=expected_size:
        raise OSError("Incomplete byte range")
    return saved


def download_original(session, url, temporary):
    checkpoint=temporary.with_suffix(".transfer")
    saved={}
    if checkpoint.exists():
        try:
            saved=json.loads(checkpoint.read_text(encoding="utf-8"))
        except ValueError:
            pass
    size=temporary.stat().st_size if temporary.exists() else 0
    if not (saved.get("url")==url and saved.get("storage_generation") and 0<size<=saved.get("bytes",0)):
        saved={}
        size=0
    while not saved or size<saved["bytes"]:
        saved=download_part(session,url,temporary,checkpoint,saved,size)
        size=temporary.stat().st_size
    md5=hashlib.md5()
    sha256=hashlib.sha256()
    with temporary.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):
            md5.update(block)
            sha256.update(block)
    expected_hash=saved["storage_hash"]
    if "md5=" in expected_hash and "md5="+base64.b64encode(md5.digest()).decode() not in expected_hash:
        checkpoint.unlink(missing_ok=True)
        raise OSError("Original media hash differs from the storage object")
    return dict(bytes=saved["bytes"],sha256=sha256.hexdigest(),storage_hash=expected_hash,
                storage_generation=saved["storage_generation"])


def fetch_one(task):
    root,r=task
    sid=r["id"]
    path=root/r["local_audio"]
    receipt=path.with_suffix(".json")
    if path.exists() and receipt.exists():
        old=json.loads(receipt.read_text(encoding="utf-8"))
        if old["mirror_url"]==r["mirror_url"] and old["bytes"]==path.stat().st_size:
            return sid,old,None
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".partial")
    if not hasattr(LOCAL,"session"):
        LOCAL.session=requests.Session()
        LOCAL.session.headers.update({"User-Agent":"Faunavia-Bioacoustics/1.0","Accept-Encoding":"identity"})
    no_progress=0
    while no_progress<4:
        initial_size=tmp.stat().st_size if tmp.exists() else 0
        try:
            object_proof=download_original(LOCAL.session,r["mirror_url"],tmp)
            if r.get("listed_generation") and (object_proof["storage_generation"]!=r["listed_generation"] or
                    object_proof["bytes"]!=r["listed_size"] or
                    (r.get("listed_md5") and "md5="+r["listed_md5"] not in object_proof["storage_hash"])):
                raise ValueError("Object does not match the independent media inventory")
            info=inspect_audio(tmp,r["reference_duration_s"])
            proof=dict(id=sid,mirror_url=r["mirror_url"],pcm_reader_version=2,**object_proof,**info)
            os.replace(tmp,path)
            receipt_tmp=receipt.with_suffix(".receipt-partial")
            receipt_tmp.write_text(json.dumps(proof),encoding="utf-8")
            os.replace(receipt_tmp,receipt)
            tmp.with_suffix(".transfer").unlink(missing_ok=True)
            return sid,proof,None
        except (OSError,ValueError,RuntimeError,http.client.HTTPException,requests.RequestException,KeyError) as error:
            reason=str(error)
            if isinstance(error,HTTPError) and error.code in {400,403,404,410}:
                break
            if isinstance(error,(ValueError,sf.LibsndfileError)):
                tmp.unlink(missing_ok=True)
                tmp.with_suffix(".transfer").unlink(missing_ok=True)
                break
            size=tmp.stat().st_size if tmp.exists() else 0
            no_progress=0 if size-initial_size>=65536 and tmp.with_suffix(".transfer").is_file() else no_progress+1
            time.sleep(2**no_progress)
    return sid,None,reason


def transfer_order(rows):
    """Interleave shorter and longer transfers while preserving the original order in each band."""
    queues=[deque() for _ in range(3)]
    for index,row in enumerate(rows):
        size=row.get("listed_size")
        if size is None:
            bytes_per_second=100_000 if row["local_audio"].lower().endswith(".wav") else 20_000
            size=(row.get("reference_duration_s") or 60)*bytes_per_second
        band=0 if size<=512_000 else 1 if size<=4_000_000 else 2
        queues[band].append(index)
    while any(queues):
        for queue,share in zip(queues,(12,3,1)):
            for _ in range(min(share,len(queue))):
                yield queue.popleft()


def collect(plan_path,root,target,workers,all_candidates=False,exclude_plan=None,state_root=None,interleave=False):
    rows=list(json_lines(plan_path))
    if exclude_plan:
        previously_scheduled={r["id"] for r in json_lines(exclude_plan)}
        rows=[r for r in rows if r["id"] not in previously_scheduled]
    state_root=state_root or root
    state_root.mkdir(exist_ok=True,parents=True)
    goal=len(rows) if all_candidates else target
    order=list(transfer_order(rows)) if interleave else range(len(rows))
    root.mkdir(exist_ok=True,parents=True)
    unique=set()
    success=[]
    failures={}
    previous=0
    with ThreadPoolExecutor(workers) as executor, (state_root/"in-corso.jsonl").open("w",encoding="utf-8") as journal:
        cursor=0
        dispatched=0
        pending={}
        completed={}
        while cursor<len(rows) and len(unique)<goal:
            limit=len(rows) if all_candidates else min(len(rows),cursor+workers*12,cursor+goal-len(unique))
            while len(pending)<workers and dispatched<limit:
                index=order[dispatched]
                task=executor.submit(fetch_one,(root,rows[index]))
                pending[task]=index
                dispatched+=1
            if pending:
                finished,_=wait(pending,return_when=FIRST_COMPLETED)
                for task in finished:
                    completed[pending.pop(task)]=task.result()
            while cursor in completed and len(unique)<goal:
                r=rows[cursor]
                sid,proof,error=completed.pop(cursor)
                cursor+=1
                if error:
                    failures[sid]=error
                elif proof["pcm_sha256"] in unique:
                    failures[sid]="duplicate decoded PCM"
                else:
                    unique.add(proof["pcm_sha256"])
                    verified=verified_row(r,proof)
                    success.append(verified)
                    journal.write(json.dumps(verified,ensure_ascii=False,separators=(",",":"))+"\n")
            if len(success)//250!=previous or len(unique)>=goal:
                previous=len(success)//250
                journal.flush()
                print(len(success),"distinct recordings,",len(failures),"skipped",flush=True)
    write_rows(state_root/"recordings.jsonl.gz",success)
    (state_root/"in-corso.jsonl").unlink(missing_ok=True)
    (state_root/"exclusions.json").write_text(json.dumps(failures,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Materialized",len(success),"distinct full recordings",flush=True)
    if len(success)<target:
        raise SystemExit("Available verified files below target; the manifest is retained")


def verified_row(record, proof):
    boxes=[b for b in record["timed_boxes"] if
           0<=b["start_time"]<b["end_time"]<=proof["duration_s"]+1/proof["sample_rate"]]
    return dict(record,usable_timed_boxes=boxes,**{k:v for k,v in proof.items() if k not in record})


def receipt_rows(root,planned):
    rows=[]
    counts=Counter()
    seen=set()
    for r in planned:
        path=root/r["local_audio"]
        receipt=path.with_suffix(".json")
        if not receipt.is_file() or not path.is_file():
            counts["without_completed_receipt"]+=1
            continue
        proof=json.loads(receipt.read_text(encoding="utf-8"))
        if proof["id"]!=r["id"] or proof["mirror_url"]!=r["mirror_url"] or proof["bytes"]!=path.stat().st_size:
            raise ValueError("Receipt differs from media identity: "+r["id"])
        if proof["sha256"] in seen:
            counts["duplicate_bytes"]+=1
            continue
        seen.add(proof["sha256"])
        rows.append(verified_row(r,proof))
    return rows,dict(counts)


def audit(root,minimum,plan_path,population,release,summary,archive_path,from_receipts=False,output=None):
    from corpus10k_xc import historical_ids
    planned={r["id"]:r for r in json_lines(plan_path)}
    rows,pending=receipt_rows(root,planned.values()) if from_receipts else (list(json_lines(root/"recordings.jsonl.gz")),{})
    output=output or root
    output.mkdir(parents=True,exist_ok=True)
    by_id=defaultdict(list)
    note_file=HERE/"corpus10k_xc_note_times.json"
    if note_file.exists():
        for mark in json.loads(note_file.read_text(encoding="utf-8")):
            by_id[mark["id"]].append(mark)
    historic,_=historical_ids()
    avian_names=known_birds(archive_path,verify_order=True)
    if "Vulpes vulpes" in avian_names or "Turdus merula" not in avian_names:
        raise ValueError("Avian classification check failed")
    accepted=[]
    removed_taxa=Counter()
    media_exclusions={}
    corrected_receipts=[]
    seen={k:set() for k in ("id","sha256","pcm_sha256")}
    for r in rows:
        expected=planned.get(r["id"])
        if not expected or any(r.get(k)!=v for k,v in expected.items()) or int(r["id"][2:]) in historic:
            raise ValueError("Recording or annotation differs from the eligible source intersection: "+r["id"])
        if binomial(r["focal_species"]) not in avian_names:
            removed_taxa["focal"]+=1
            continue
        joined=[n for n in r["background_birds"] if binomial(n) in avian_names]
        removed_taxa["background_tags"]+=len(r["background_birds"])-len(joined)
        r["background_birds"]=joined
        r["usable_timed_boxes"]=[b for b in r["usable_timed_boxes"] if binomial(b["scientific_name"]) in avian_names]
        if population=="timed-field" and not r["usable_timed_boxes"]:
            removed_taxa["field_without_usable_bird_boxes"]+=1
            continue
        if (not r["recordist"] or (population!="timed-field" and not r["device"])
                or not r["mirror_url"].startswith(ORIGINALS) or r["population"]!=population):
            raise ValueError("Missing attribution, device or mirror evidence: "+r["id"])
        path=root/r["local_audio"]
        if not path.resolve().is_relative_to(root.resolve()) or digest(path)!=r["sha256"] or path.stat().st_size!=r["bytes"]:
            raise ValueError("Byte verification failed for "+r["id"])
        try:
            decoded=inspect_audio(path,r["reference_duration_s"])
        except (ValueError,RuntimeError) as error:
            media_exclusions[r["id"]]=str(error)
            continue
        if any(r[k]!=v for k,v in decoded.items()):
            if r.get("pcm_reader_version")==2 or inspect_audio(path,r["reference_duration_s"])!=decoded:
                raise ValueError("Non-reproducible audio decode: "+r["id"])
            corrected_receipts.append(r["id"])
            r.update(decoded)
            r["usable_timed_boxes"]=[b for b in r["usable_timed_boxes"] if b["end_time"]<=r["duration_s"]+1/r["sample_rate"]]
            if population=="timed-field" and not r["usable_timed_boxes"]:
                media_exclusions[r["id"]]="All timed bird labels outside the decoded audio"
                continue
        r["pcm_reader_version"]=2
        if not r["focal_species"] or not r["audio_license_url"]:
            raise ValueError("Evidence mismatch for "+r["id"])
        if r["pcm_sha256"] in seen["pcm_sha256"]:
            media_exclusions[r["id"]]="Duplicate decoded PCM"
            continue
        for k,values in seen.items():
            if r[k] in values:
                raise ValueError("Duplicate "+k+" for "+r["id"])
            values.add(r[k])
        r["recordist_time_marks"]=[m for m in by_id[r["id"]] if 0<=m["seconds"]<r["duration_s"]
                                  and binomial(m["species"]) in avian_names]
        accepted.append(r)
    rows=accepted
    if len(rows)<minimum:
        raise ValueError("Fewer than the required distinct recordings")
    write_rows(release,rows)
    shutil.copyfile(release,output/"catalogo.jsonl.gz")
    with (output/"catalogo.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        fields=("id","local_audio","focal_species","background_birds","device","phone_evidence","country","recordist",
                "date","duration_s","quality_rating","animal_seen","playback_used","source_type_conflict",
                "audio_license_url","mirror_license","original_only_nd",
                "observation_url","usable_timed_boxes","recordist_time_marks","sha256")
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(dict(r,background_birds=" | ".join(r["background_birds"]),
                                 usable_timed_boxes=json.dumps(r["usable_timed_boxes"],ensure_ascii=False),
                                 recordist_time_marks=json.dumps(r["recordist_time_marks"],ensure_ascii=False)))
    acquisition=json.loads(plan_path.with_suffix(".source.json").read_text(encoding="utf-8"))
    if acquisition["plan_sha256"]!=digest(plan_path) or acquisition["index_sha256"]!=INDEX_SHA256:
        raise ValueError("Plan or full media index differs from its source digest")
    stats=dict(recordings=len(rows),seconds=sum(s["duration_s"] for s in rows),bytes=sum(s["bytes"] for s in rows),
        focal_species=len({s["focal_species"] for s in rows}),recordists=len({s["recordist"] for s in rows}),
        countries=len({s["country"] for s in rows if s["country"]}),multispecies=sum(bool(s["background_birds"]) for s in rows),
        timed_recordings=sum(bool(s["usable_timed_boxes"]) for s in rows),
        timed_boxes=sum(len(s["usable_timed_boxes"]) for s in rows),
        recordings_with_note_times=sum(bool(s["recordist_time_marks"]) for s in rows),
        note_time_marks=sum(len(s["recordist_time_marks"]) for s in rows),
        file_level_and_note_species=len({binomial(n) for s in rows for n in
             [s["focal_species"],*s["background_birds"],*(m["species"] for m in s["recordist_time_marks"])]}),
        phone_families=dict(Counter(s["phone_family"] for s in rows if s["phone_family"])),
        licences=dict(Counter(s["audio_license"] for s in rows)),
        verified_storage_md5=sum("md5=" in s["storage_hash"] for s in rows),
        verify="Full decode, nonconstant PCM, sample count, source-duration tolerance, file and PCM SHA-256, unique XC IDs",
        phone_evidence=dict(Counter(s["phone_evidence"] for s in rows if s["phone_evidence"])),excluded_historical_ids=len(historic),
        population=population,eligible_candidates=len(planned),original_only_nd=sum(s["original_only_nd"] for s in rows),
        no_nc_or_nd_in_media_licences=sum(not any("nc" in url or "-nd" in url for url in
            ((s["audio_license_url"] or "").lower(),(s.get("mirror_license") or "").lower())) for s in rows),
        since_birdnet_xc_cutoff=sum(recorded_after_cutoff(s) for s in rows),
        since_cutoff_seen_no_playback=sum(recorded_after_cutoff(s) and s.get("animal_seen")=="yes"
            and s.get("playback_used")=="no" for s in rows),
        source=acquisition,receipt_counts=pending,removed_by_species_check=dict(removed_taxa),
        legacy_decodes_recomputed=corrected_receipts,media_exclusions=media_exclusions,manifest_sha256=digest(release))
    summary.write_text(json.dumps(stats,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (output/"verifica.json").write_bytes(summary.read_bytes())
    print(json.dumps(stats,ensure_ascii=False),flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage",choices=("plan","collect","audit"))
    cli.add_argument("--index",type=Path,default=WORK/"esp-all-20260622.csv")
    cli.add_argument("--archive",type=Path,default=WORK/"naturalis.dwca.zip")
    cli.add_argument("--catalogues",type=Path,nargs="+",default=[CATALOGUE])
    cli.add_argument("--plan",type=Path,default=WORK/"audio-plan.jsonl.gz")
    cli.add_argument("--root",type=Path,required=True)
    cli.add_argument("--population",choices=("phone","timed-field","phone-review"),default="phone")
    cli.add_argument("--release",type=Path,default=RELEASE)
    cli.add_argument("--summary",type=Path,default=SUMMARY)
    cli.add_argument("--target",type=int,default=TARGET)
    cli.add_argument("--workers",type=int,default=12)
    cli.add_argument("--multi-only",action="store_true",help="Select named distinct background birds only")
    cli.add_argument("--all",action="store_true",help="Try every eligible source even after reaching the minimum target")
    cli.add_argument("--exclude-plan",type=Path,help="Acquire only the IDs newly added to a revised plan")
    cli.add_argument("--state-root",type=Path,help="Separate journal directory for a disjoint acquisition")
    cli.add_argument("--from-receipts",action="store_true",help="Audit all available receipts against a combined plan")
    cli.add_argument("--audit-dir",type=Path,help="Write the local catalogue in a separate checkpoint directory")
    cli.add_argument("--interleave",action="store_true",help="Give short and long WAV/MP3 transfers separate shares of the queue")
    args=cli.parse_args()
    if args.target<=0 or args.workers<=0:
        cli.error("A positive target and worker count are required")
    if args.interleave and not args.all:
        cli.error("Transfer interleaving requires --all")
    if args.stage=="plan":
        plan(args.index,args.plan,args.catalogues,args.archive,args.multi_only,args.population)
    elif args.stage=="collect":
        collect(args.plan,args.root,args.target,args.workers,args.all,args.exclude_plan,args.state_root,args.interleave)
    else:
        audit(args.root,args.target,args.plan,args.population,args.release,args.summary,args.archive,args.from_receipts,args.audit_dir)
