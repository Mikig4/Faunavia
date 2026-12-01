"""Acquire licensed bird sounds attached to the University of Tartu's My Naturesounds observations."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import urlparse
from zipfile import ZipFile

import requests

from corpus10k_audio import HERE, digest, inspect_audio, write_rows

SOURCE = "https://doi.org/10.15468/hnheni"
ARCHIVE = "https://s3.hpc.ut.ee/plutof-public/original/1328e598-5081-4877-8aca-d2e2d9984952.zip"
ARCHIVE_SHA256 = "26355bddbc02fc8b4ac32fc929f440dfaad10bd67d81067c5081b482dc014b92"
TAXONOMY = "https://www.eoy.ee/ET/eesti-linnud/31/eesti-lindude-nimekiri/"
LOCAL = threading.local()
# The Estonian observation or identification note explicitly names these other voices.
BACKGROUND = {
    "OBS2252643": ["Columba palumbus"], "OBS1084405": ["Luscinia luscinia"],
    "OBS2268949": ["Fringilla coelebs"], "OBS1711787": ["Luscinia luscinia"],
    "OBS1676605": ["Phylloscopus collybita"], "OBS1688677": ["Pyrrhula pyrrhula", "Phylloscopus trochilus"],
    "OBS1622606": ["Fringilla coelebs"], "OBS2261701": ["Phylloscopus collybita"],
    "OBS1041755": ["Anser albifrons", "Turdus philomelos"], "OBS827052": ["Garrulus glandarius"],
    "OBS1024828": ["Sitta europaea", "Dendrocopos major", "Lophophanes cristatus"],
    "OBS1045628": ["Erithacus rubecula"], "OBS1161639": ["Emberiza citrinella"],
    "OBS2178771": ["Emberiza citrinella"], "OBS2255397": ["Troglodytes troglodytes", "Emberiza citrinella"],
    "OBS826717": ["Lophophanes cristatus"],
    "OBS1024830": ["Vanellus vanellus", "Grus grus", "Pica pica", "Alauda arvensis"],
    "OBS1676983": ["Fringilla coelebs", "Phylloscopus collybita"], "OBS1677532": ["Phylloscopus trochilus"],
    "OBS1677533": ["Alauda arvensis"], "OBS1737275": ["Turdus pilaris"],
    "OBS2175196": ["Parus major", "Poecile palustris"], "OBS1648019": ["Garrulus glandarius"],
    "OBS826900": ["Cuculus canorus"], "OBS826711": ["Cyanistes caeruleus", "Corvus cornix"],
    "OBS1718733": ["Emberiza citrinella"],
}
# The current identification itself is explicitly qualified or internally disputed.
UNCERTAIN = {"OBS1561060", "OBS826950", "OBS1354187", "OBS826786", "OBS1737586",
             "OBS1080287", "OBS833269"}


def plan(archive):
    if digest(archive) != ARCHIVE_SHA256:
        raise ValueError("Unexpected PlutoF archive revision")
    with ZipFile(archive) as source:
        def table(name):
            return list(csv.DictReader(io.StringIO(source.read(name).decode("utf-8-sig"), newline="")))
        observations = {r["ID"]: r for r in table("occurrences.csv")}
        media = table("media.csv")
    rows = []
    for m in media:
        o = observations.get(m["Core ID"])
        if (not o or o["class"] != "Aves" or o["taxonRank"] not in {"Species", "Subspecies"}
                or o["basisOfRecord"] != "HumanObservation" or o["occurrenceStatus"] != "present"
                or o["ID"] in UNCERTAIN or o["identificationQualifier"] or m["type"] != "Audio"):
            continue
        url = urlparse(m["identifier"])
        if (url.scheme != "https" or url.hostname != "s3.hpc.ut.ee" or not m["creator"]
                or urlparse(m["license"]).hostname != "creativecommons.org"):
            continue
        media_id = m["references"].rsplit("/", 1)[-1]
        if not media_id.isdecimal():
            raise ValueError("Unrecognised original media reference")
        species = " ".join(o["scientificName"].split()[:2])
        project = o["datasetName"]
        rows.append(dict(id="plutof:audio:"+media_id, parent_id="plutof:"+o["ID"], media_id=media_id,
                         source="plutof", source_url=m["references"], original_url=m["identifier"], collection=SOURCE,
                         original_project=project, mobile_capture_project=project == "Minu loodusheli",
                         audio="audio/"+media_id+Path(url.path).suffix.lower(), attribution=m["creator"],
                         recordist=o["recordedBy"], group="plutof/"+(o["recordedBy"] or m["creator"]).casefold(),
                         identified_by=o["identifiedBy"] or None, license=m["license"], recording_date=o["eventDate"],
                         country=o["country"], observation_id=o["ID"], event_url=o["eventID"],
                         focal_species=species, species=sorted({species, *BACKGROUND.get(o["ID"], [])}),
                         background_name_source=TAXONOMY if o["ID"] in BACKGROUND else None,
                         observation_note=o["occurrenceRemarks"], identification_note=o["identificationRemarks"],
                         label_scope="Human species identification attached to an observation with sound",
                         audio_license=m["license"]))
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Resolve repeated PlutoF media identifiers before acquisition")
    return sorted(rows, key=lambda r: (r["observation_id"] not in {"OBS2313882", "OBS1101436"},
                                       len(r["species"]) == 1, not r["identified_by"], r["media_id"]))


def device_metadata(path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        from imageio_ffmpeg import get_ffmpeg_exe
        ffmpeg = get_ffmpeg_exe()
    result = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-i", str(path)], capture_output=True, timeout=30)
    tags = {}
    for line in result.stderr.decode("utf-8", errors="replace").splitlines():
        match = re.match(r"^\s+(?:(?:com\.apple\.quicktime\.|com\.android\.)(?:capture\.)?)?(make|model|manufacturer)\s*:\s*(.+?)\s*$", line, re.I)
        if match:
            tags[match[1].lower()] = match[2]
    model = tags.get("model", "")
    # Generic Android or Apple software tags also occur on tablets.
    phone = bool(re.search(r"\b(iPhone|Pixel (?:[2-9]|10)\w*|SM-[AGS]\d{3}|Galaxy (?:[ASJ]\d+|Note\s*\d+))\b", model, re.I))
    return tags, phone


def attach_times(row):
    row.update(annotations=[], time_marks=[])
    evidence = dict(recordist=row["recordist"], species=row["focal_species"], evidence=row["observation_note"])
    if row["observation_id"] == "OBS2313882" and row["duration_s"] >= 5:
        row["time_marks"] = [dict(evidence, at_s=4, end_s=5, kind="first_onset_rounded_second")]
    if row["observation_id"] == "OBS1101436" and row["duration_s"] >= 19:
        row["annotations"] = [dict(evidence, start_s=start, end_s=end, annotator=row["recordist"])
                              for start, end in [(13, 14), (18, 19)]]
    return row


def save_receipt(receipt,row):
    staged=receipt.with_suffix(".partial")
    staged.write_text(json.dumps(row,ensure_ascii=False),encoding="utf-8")
    os.replace(staged,receipt)
    return row


def acquire(item):
    root, row, verify_only = item
    path = root/row["audio"]
    receipt = root/"receipts"/(row["media_id"]+".json")
    if path.exists() and receipt.exists():
        old = json.loads(receipt.read_bytes())
        if old.get("original_url") == row["original_url"] and digest(path) == old["sha256"]:
            if old.get("pcm_reader_version")==2:
                return old
            proof=inspect_audio(path,None)
            if any(old.get(k)!=v for k,v in proof.items()):
                old["previous_decoded_duration_s"]=old["duration_s"]
            return save_receipt(receipt,attach_times(dict(old,**proof,pcm_reader_version=2)))
    if verify_only:
        raise ValueError("Missing or mismatched previously acquired original")
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()
        LOCAL.session.headers.update({"User-Agent": "Faunavia-Bioacoustics/1.0", "Accept-Encoding": "identity"})
    tmp = path.with_suffix(".partial")
    for attempt in range(4):
        try:
            with LOCAL.session.get(row["original_url"], stream=True, timeout=(15, 75)) as response:
                response.raise_for_status()
                with tmp.open("wb") as target:
                    for block in response.iter_content(128*1024):
                        target.write(block)
                size = tmp.stat().st_size
                if size == 0 or int(response.headers.get("Content-Length", size)) != size:
                    raise OSError("Truncated public audio")
                etag = response.headers.get("ETag", "").strip('"')
                if re.fullmatch(r"[a-fA-F0-9]{32}", etag):
                    with tmp.open("rb") as stream:
                        if hashlib.file_digest(stream, "md5").hexdigest() != etag.lower():
                            raise OSError("Audio differs from the original S3 entity digest")
            break
        except (OSError, requests.RequestException) as exc:
            if attempt == 3 or isinstance(exc, requests.HTTPError) and exc.response.status_code in {403, 404, 410}:
                raise
            time.sleep(2**attempt)
    proof = inspect_audio(tmp, None)
    tags, phone = device_metadata(tmp)
    row = attach_times(dict(row, **proof, sha256=digest(tmp), bytes=size, storage_etag=etag, device_metadata=tags,
                       recorder=tags.get("model"), phone_verified=phone, pcm_reader_version=2))
    os.replace(tmp, path)
    return save_receipt(receipt,row)


def main(root, workers, verify_only):
    rows = plan(root/"fonti/plutof-naturesound.zip")
    folder = root/"telefonia-plutof"
    for child in ("audio", "receipts"):
        (folder/child).mkdir(parents=True, exist_ok=True)
    print(len(rows), "licensed bird audio candidates", flush=True)
    acquired, failures = [], {}
    def publish():
        write_rows(folder/"verified.jsonl.gz", sorted(acquired, key=lambda r:r["id"]))
    with ThreadPoolExecutor(workers) as pool:
        tasks = {pool.submit(acquire, (folder, r, verify_only)):r["id"] for r in rows}
        for task in as_completed(tasks):
            try:
                acquired.append(task.result())
            except Exception as error:
                failures[tasks[task]] = str(error)
                continue
            if len(acquired)%100 == 0:
                if not verify_only:
                    publish()
                print(len(acquired), "verified audio files", flush=True)
    publish()
    write_rows(HERE/"corpus10k_plutof.jsonl.gz", sorted(acquired, key=lambda r:r["id"]))
    (folder/"exclusions.json").write_text(json.dumps(failures, indent=2), encoding="utf-8")
    print("verified", len(acquired), "excluded", len(failures), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--workers", type=int, default=6)
    cli.add_argument("--verify-only",action="store_true",help="Rehash local originals and upgrade legacy audio measurements offline")
    args = cli.parse_args()
    main(args.root, args.workers, args.verify_only)
