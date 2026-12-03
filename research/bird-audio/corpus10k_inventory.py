"""Index downloaded positives by original recording, retaining alternate releases and label scopes."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile

from corpus10k_xc import HERE, overlap_seconds

# Only taxa described as audible in the recordist's note retained in the apps manifest.
INAT_BACKGROUNDS = {
    306187: ["Zenaida macroura"], 306199: ["Buteo lineatus", "Melanerpes formicivorus"],
    698463: ["Catharus guttatus"], 1079660: ["Cardinalis cardinalis"],
    1408505: ["Buteo lineatus", "Polioptila caerulea", "Melanerpes carolinus"],
    1449262: ["Mniotilta varia"], 1527332: ["Thryothorus ludovicianus"],
    1566116: ["Bombycilla cedrorum", "Geothlypis trichas"], 1577073: ["Cardinalis cardinalis"],
    2028126: ["Colinus virginianus"], 2096990: ["Poecile atricapillus"],
    2157748: ["Erithacus rubecula"], 2245130: ["Corvus corone"],
}


def records(path):
    with (gzip.open(path, "rt", encoding="utf-8") if path.suffix==".gz" else path.open(encoding="utf-8")) as stream:
        yield from map(json.loads, stream)


def normalize_species(names):
    return sorted({" ".join(n.split()[:2]) for n in names if n and len(n.split()) >= 2})


def normalized_events(boxes,marks):
    for b in boxes:
        species=b.get("scientific_name") or b.get("species")
        yield dict(species=species,kind="interval" if species else "unresolved_bird_interval",
                   start_s=b.get("start_time",b.get("start_s")),end_s=b.get("end_time",b.get("end_s")),
                   low_hz=b.get("low_hz",b.get("frequency_low")),high_hz=b.get("high_hz",b.get("frequency_high")),
                   annotator=b.get("annotator") or b.get("source_annotator"),note=b.get("evidence"),
                   annotation_license=(b.get("original_set_metadata") or {}).get("set_license"),
                   taxon_status=None,source_confidence=None,source_label=None)
    for m in marks:
        kind=m.get("kind") or "positive_point"
        if "source_phrase" in m:
            kind={"interval":"recordist_reported_interval","presence_at":"recordist_reported_point",
                  "onset":"recordist_reported_onset"}.get(kind,kind)
        yield dict(species=m.get("species") or m.get("scientific_name"),kind=kind,
                   start_s=m.get("seconds",m.get("at_s",m.get("start_s"))),end_s=m.get("end_s"),low_hz=None,high_hz=None,
                   annotator=m.get("recordist"),note=m.get("evidence") or m.get("source_phrase"),annotation_license=None,
                   taxon_status=m.get("taxon_status"),source_confidence=m.get("source_confidence"),source_label=m.get("source_label"))


def entry(iterator, audio_path, source, phone=False, member=None):
    for r in iterator:
        boxes=r.get("usable_timed_boxes",r.get("boxes",r.get("annotations",r.get("timed_boxes",[]))))
        marks=r.get("recordist_time_marks",r.get("time_marks",[]))
        names=list(r.get("species",r.get("background_birds",[])))
        names.extend(b.get("scientific_name") or b.get("species") for b in boxes)
        names.extend(m.get("species") for m in marks)
        names.extend(m.get("scientific_name") for m in marks
                     if m.get("taxon_status") in {"focal_research_grade_taxon","recordist_named_species"}
                     and m.get("source_confidence")=="recordist_reported")
        if source!="ceb-xc":
            names.append(r.get("focal_species"))
        overlap=r.get("max_natural_overlap_s",r.get("max_overlap_s"))
        if overlap is None and r.get("usable_timed_boxes"):
            overlap=overlap_seconds(r["usable_timed_boxes"])
        focal=r.get("focal_species") or r.get("focal_scientific_name")
        events=list(normalized_events(boxes,marks))
        for event in events:
            if not event["annotator"] and event["kind"] not in {"interval","unresolved_bird_interval"}:
                event["annotator"]=r.get("recordist") or r.get("recordist_username")
            named=event["species"]
            if not focal or not named or event["source_confidence"]=="tentative":
                event["role_relative_to_focal"]=None
            elif event["taxon_status"]=="focal_research_grade_taxon" or named.split()[:2]==focal.split()[:2]:
                event["role_relative_to_focal"]="focal"
            else:
                event["role_relative_to_focal"]="different_named_species"
        yield dict(id=r["id"],parent=r.get("parent_id") or r["id"],source=source if source=="ceb-xc" else r.get("source") or source,
                   phone=phone or bool(r.get("phone_verified")),file=audio_path(r),member=member(r) if member else "",
                   focal_species=focal,
                   species=normalize_species(names),boxes=len(boxes),time_marks=len(marks),
                   overlap_100ms=(overlap or 0)>=.1,seconds=r["duration_s"],bytes=r["bytes"],sha256=r["sha256"],
                   pcm_sha256=r.get("pcm_sha256"),pcm_reader_version=r.get("pcm_reader_version"),
                   license=r.get("audio_license") or r.get("license"),author=r.get("attribution") or r.get("recordist"),
                   date=r.get("recording_date") or r.get("date") or r.get("observed_on") or r.get("recording_period"),
                   date_evidence=r.get("date_evidence"),media_creation_date=next(
                       (v[:10] for k,v in (r.get("media_capture_tags") or {}).items() if k.lower() in
                        {"creation_time","com.apple.quicktime.creationdate"} and v[:4].isdigit()),None),
                   country=r.get("country") or r.get("recording_country"),
                   device=r.get("device") or r.get("recorder"),group=r.get("group") or r.get("recordist") or r.get("recordist_username"),
                   device_evidence=r.get("recorder_evidence") or r.get("device_evidence_fragment") or r.get("phone_evidence_text") or r.get("recording_device_evidence"),
                   bird_seen=r.get("animal_seen"),playback=r.get("playback_used",r.get("playback_reported")),
                   identification_assisted=r.get("automated_identification_assisted"),
                   observation_photo_count=r.get("observation_photo_count"),observation_sound_count=r.get("observation_sound_count"),
                   recordist_reported_order=" | ".join((r.get("recordist_reported_order") or [])[:2]) or None,
                   annotation_scope=r.get("annotation_scope") or r.get("label_scope"),
                   url=r.get("observation_url") or r.get("original") or r.get("source_url"),
                   events=events)


def collect_entries(root,phone_manifest=None):
    # Each source manifest uses the time coordinates of the file that it publishes.
    for folder, source, phone in ((Path("."),"xc-phones",True),(Path("ambientali/xc"),"xc-field",False),
                                 (Path("telefoni-temporizzati"),"xc-phone-timed",True)):
        manifest=phone_manifest if source=="xc-phones" and phone_manifest else root/folder/"catalogo.jsonl.gz"
        for r in entry(records(manifest),
                       lambda r:(folder/r["local_audio"]).as_posix(),source,phone):
            yield dict(r,source=source)
    yield from entry(records(HERE/"corpus10k_ceb.jsonl.gz"),lambda r:"ambientali/ceb.zip",
                     "ceb-xc",member=lambda r:r["archive_member"])
    yield from entry(records(HERE/"corpus10k_strong.jsonl.gz"),lambda r:"supplementi.zip",
                     "strong",member=lambda r:"strong/"+r["audio"])
    yield from entry(records(HERE/"corpus10k_scapes_acquired.jsonl.gz"),lambda r:"supplementi.zip",
                     "xc-soundscapes",True,lambda r:"strong/phone-scapes/"+r["audio"])
    with ZipFile(root/"supplementi.zip") as archive:
        apps=json.loads(archive.read("apps/manifest.json"))
    reviewed=json.loads((HERE/"corpus10k_apps-media.json").read_text(encoding="utf-8"))
    app_sounds={r["sound_id"]:r for r in reviewed["iNaturalist_phone"]}
    for r in apps:
        if "sound_id" in r:
            current=app_sounds[r["sound_id"]]
            if (r["sha256"],r["observation_id"])!=(current["sha256"],current["observation_id"]):
                raise ValueError(f"Different iNaturalist attachment: {r['sound_id']}")
            r={**r,**current}
            token="inat-sound:"+str(r["sound_id"])
        else:
            token="uganda:"+r["archive_member"]
        row=dict(r,id=token,focal_species=r["focal_scientific_name"],device=r["recording_device_evidence"],
                 background_birds=INAT_BACKGROUNDS.get(r.get("sound_id"),[]))
        if "observation_id" in row:
            row["parent_id"]="inat:"+str(row["observation_id"])
        elif "archive_member" in row:
            row["group"]="uganda/iphone-x"
        phone_confirmed=r["recording_device_evidence"]!="Merlin Sound ID"
        yield from entry([row],lambda r:"supplementi.zip","phone-apps",phone_confirmed,lambda r:"apps/"+r["local_file"])
    yield from entry(records(HERE/"corpus10k_nbm.jsonl.gz"),
                     lambda r:"ambientali/nbm/"+r["audio"],"nbm")
    panels=HERE/"corpus10k_panels.jsonl.gz"
    if panels.is_file():
        yield from entry(records(panels),lambda r:"ambientali/panels/"+r["audio"],"panels")
    for field in ("birdeep","ena","pteroset"):
        folder=Path("ambientali")/field
        yield from entry(records(root/folder/"verified.jsonl"),lambda r:(folder/r["audio"]).as_posix(),field)
    plutof=Path("telefonia-plutof")
    if (root/plutof/"verified.jsonl.gz").is_file():
        yield from entry(records(root/plutof/"verified.jsonl.gz"),lambda r:(plutof/r["audio"]).as_posix(),"plutof")
    inat=Path("telefoni-inaturalist")
    if (root/inat/"verified.jsonl").is_file():
        yield from entry(records(root/inat/"verified.jsonl"),lambda r:(inat/r["audio"]).as_posix(),"iNaturalist")
    recent=Path("inat-recenti")
    if (root/recent/"verified.jsonl.gz").is_file():
        yield from entry(records(root/recent/"verified.jsonl.gz"),lambda r:(recent/r["audio"]).as_posix(),"iNaturalist-audio-only")
    scapes=Path("telefoni-paesaggi-sonori")
    if (root/scapes/"verified.jsonl.gz").is_file():
        yield from entry(records(root/scapes/"verified.jsonl.gz"),lambda r:(scapes/r["audio"]).as_posix(),"xc-soundscapes",True)
    hardware=Path("telefoni-attrezzatura")
    if (root/hardware/"catalogo.jsonl.gz").is_file():
        for r in entry(records(root/hardware/"catalogo.jsonl.gz"),lambda r:(hardware/r["local_audio"]).as_posix(),"xc-hardware",True):
            yield dict(r,source="xc-hardware")
    global_xc=Path("xc-tutti")
    if (root/global_xc/"verified.jsonl.gz").is_file():
        yield from entry(records(root/global_xc/"verified.jsonl.gz"),lambda r:(global_xc/r["local_audio"]).as_posix(),"xc-global")
    jeantet=Path("ambientali/jeantet")
    manifest=root/jeantet/"corpus10k_jeantet.jsonl.gz"
    if manifest.is_file():
        for r in records(manifest):
            if r["status"]!="materialized" or not r.get("original_audio_license"):
                continue
            boxes=[]
            marks=[]
            for label in r["annotations"]:
                if not label["within_media"]:
                    continue
                if label["positive_duration"] and not label["single_sample_mark"]:
                    boxes.append(dict(label,start_s=label["onset_s"],end_s=label["offset_s"],annotator=r["annotator"]))
                else:
                    marks.append(dict(species=label["species"],at_s=label["onset_s"],kind="annotator_point",
                                      recordist=r["annotator"],evidence=label["evidence"]))
            try:
                recorded=datetime.strptime(r["recorded_date"],"%d/%m/%Y").date().isoformat()
            except (TypeError,ValueError):
                recorded=None
            row=dict(r,species=[r["species"]],focal_species=r["species"],boxes=boxes,time_marks=marks,
                     recording_date=recorded,license=r["original_audio_license"],
                     sha256=r.get("sha256") or r["wav_sha256"],bytes=r.get("bytes") or r["alp_wav_bytes"])
            yield from entry([row],lambda item:(jeantet/item["audio"]).as_posix(),"jeantet",r["phone_confirmed"])


def verify_asset(root, row, archives, rehash, complete_pcm):
    path=(root/row["file"]).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Outside the data directory: {path}")
    if row["member"]:
        if path not in archives:
            archives[path]=ZipFile(path)
        archive=archives[path]
        size=archive.getinfo(row["member"]).file_size
        open_file=lambda:archive.open(row["member"])
    else:
        size=path.stat().st_size
        open_file=lambda:path.open("rb")
    if size!=row["bytes"] or not row["species"] or not row["license"] or not row["sha256"]:
        raise ValueError("Missing or inconsistent verified data: "+row["id"])
    for event in row["events"]:
        start=float(event["start_s"])
        end=event["end_s"]
        if not (0<=start<=row["seconds"]+.001) or end is not None and not (start<float(end)<=row["seconds"]+.001):
            raise ValueError("Timing reference outside the distributed media: "+row["id"])
    if rehash:
        with open_file() as file:
            if hashlib.file_digest(file,"sha256").hexdigest()!=row["sha256"]:
                raise ValueError("Media digest mismatch: "+row["id"])
    if complete_pcm and (not row["pcm_sha256"] or row["pcm_reader_version"]!=2):
        from corpus10k_audio import inspect_audio, inspect_pcm
        if not row["member"]:
            proof=inspect_audio(path,None)
        else:
            try:
                with open_file() as stream:
                    proof=inspect_pcm(stream,None)
            except (ValueError,RuntimeError):
                with tempfile.TemporaryDirectory() as work:
                    local=Path(work)/("member"+Path(row["member"]).suffix)
                    with open_file() as stream, local.open("wb") as target:
                        shutil.copyfileobj(stream,target)
                    proof=inspect_audio(local,None)
        if abs(proof["duration_s"]-row["seconds"])>max(.25,row["seconds"]*.001):
            raise ValueError("Decoded duration differs from the source manifest: "+row["id"])
        row["pcm_sha256"]=proof["pcm_sha256"]
        row["pcm_reader_version"]=2


def second_annotated_species(events):
    """Return a unique second species onset on this release's time axis, with direct overlap evidence."""
    intervals=defaultdict(list)
    labels={}
    unresolved=[]
    for event in events:
        if event["kind"] not in {"interval","unresolved_bird_interval"}:
            continue
        span=(float(event["start_s"]),float(event["end_s"]))
        if event["species"]:
            name=" ".join(event["species"].split()[:2])
            taxon=event.get("ebird_species_code") or name
            intervals[taxon].append(span)
            labels[taxon]=min(labels.get(taxon,(span[0],name)),(span[0],name))
        else:
            unresolved.append(span)
    if len(intervals)<2:
        return None
    onsets=sorted((min(s for s,_ in spans),name) for name,spans in intervals.items())
    first,lead=onsets[0]
    second,entrant=onsets[1]
    if first==second or len(onsets)>2 and second==onsets[2][0]:
        return None
    entrant_end=max(end for start,end in intervals[entrant] if start==second)
    lead_end=max((end for start,end in intervals[lead] if start<second<end),default=second)
    overlap=max(0,min(lead_end,entrant_end)-second)
    return dict(first_species=labels[lead][1],first_annotated_s=first,second_species=labels[entrant][1],second_annotated_s=second,
                first_ebird_species_code=lead if " " not in lead else None,
                second_ebird_species_code=entrant if " " not in entrant else None,
                first_call_of_second_ends_s=entrant_end,overlap_from_entry_s=round(overlap,6),
                overlaps_first_at_entry_100ms=overlap>=.1-1e-9,
                unresolved_intervals_before_or_at_entry=sum(start<=second for start,end in unresolved))


def publish_tables(root):
    assets={}
    for local,repo in (("catalogo-generale","inventory"),("annotazioni-temporali","events"),("ingressi-annotati","entries")):
        dest=HERE/("corpus10k_"+repo+".csv.gz")
        staged=dest.with_suffix(".partial")
        with (root/(local+".csv")).open("rb") as src, staged.open("wb") as raw:
            with gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as writer:
                shutil.copyfileobj(src,writer)
        os.replace(staged,dest)
        with dest.open("rb") as stream:
            assets[dest.name]=hashlib.file_digest(stream,"sha256").hexdigest()
    return assets


def build(root, rehash, phone_manifest=None, complete_pcm=False):
    from corpus10k_audio import digest,known_birds
    rows=list(collect_entries(root,phone_manifest))
    plan=root/"fonti/telefoni-completo.jsonl.gz"
    if not plan.exists():
        plan=root/"fonti/telefoni-con-recupero.jsonl.gz"
    phone_evidence={r["id"]:r for r in records(plan)}
    for catalogue in ("telefoni-hardware-completo.jsonl.gz","telefoni-hardware-indice.jsonl.gz"):
        if (root/"fonti"/catalogue).exists():
            phone_evidence.update((r["id"],r) for r in records(root/"fonti"/catalogue))
            break
    noises=defaultdict(set)
    with (HERE/"corpus10k_xc_noise_annotations.csv").open(newline="",encoding="utf-8-sig") as file:
        for note in csv.DictReader(file):
            noises[note["id"]].add(note["category"])
    for row in rows:
        original=phone_evidence.get(row["parent"])
        row["device_source"]=None
        # A note about ambient sound on a full original cannot identify noise in a shortened release.
        original_sound=row["source"] in {"xc-phones","xc-phone-timed","xc-hardware","xeno-canto-soundscapes"}
        row["recordist_reported_noises"]=" | ".join(sorted(noises.get(row["id"],()))) if original_sound else ""
        if original and row["source"] in {"nbm","ceb-xc"}:
            row.update(phone=True,device=original["device"],device_source=original["observation_url"],
                       device_evidence=original["device_evidence_fragment"])
        if row["parent"].startswith("XC") and row["parent"][2:].isdigit() and row["author"]:
            recordist=original["recordist"] if original else row["author"]
            row["group"]="xeno-canto/"+recordist.strip().casefold()
        try:
            captured=date.fromisoformat((row["date"] or "")[:10])
        except ValueError:
            captured=None
        try:
            media_created=date.fromisoformat(row["media_creation_date"] or "")
        except ValueError:
            media_created=None
        row["media_predates_observation"]=bool(media_created and captured and (captured-media_created).days>1) if media_created else None
        cutoff=(date(2026,1,6) if row["parent"].startswith("XC") else
                date(2026,1,12) if row["parent"].startswith("inat:") else None)
        date_for_cutoff=min(captured,media_created) if captured and row["media_predates_observation"] else captured
        row["after_reported_source_cutoff"]=date_for_cutoff>cutoff if date_for_cutoff and cutoff else None
        row["after_model_release"]=date_for_cutoff>date(2026,11,13) if date_for_cutoff else None
    birds=known_birds(root/"fonti/naturalis.dwca.zip",verify_order=True)
    checklist=root/"fonti/ebird-taxonomy.csv"
    source=json.loads((HERE/"inputs.json").read_text(encoding="utf-8"))["taxonomy.csv"]
    if digest(checklist)!=source["sha256"]:
        raise ValueError("eBird taxonomic reference differs from inputs.json")
    with checklist.open(encoding="utf-8-sig",newline="") as file:
        current={r["scientific_name"]:r["species_code"] for r in csv.DictReader(file) if r["category"]=="species"}
    ebird=dict(current)
    with (HERE/"corpus10k_taxonomy_aliases.csv").open(newline="",encoding="utf-8") as file:
        for alias in csv.DictReader(file):
            if alias["source_name"] in ebird or current[alias["scientific_name"]]!=alias["species_code"]:
                raise ValueError(f"Inconsistent eBird species crosswalk: {alias['source_name']}")
            ebird[alias["source_name"]]=alias["species_code"]
    for r in rows:
        r["ebird_species_codes"]=" | ".join(sorted({ebird[n] for n in r["species"] if n in ebird}))
        r["names_without_ebird_match"]=" | ".join(n for n in r["species"] if n not in ebird)
        focal=ebird.get(" ".join((r["focal_species"] or "").split()[:2]))
        for e in r["events"]:
            e["ebird_species_code"]=ebird.get(" ".join((e["species"] or "").split()[:2]))
            if focal and e["ebird_species_code"]==focal and e["role_relative_to_focal"]=="different_named_species":
                e["role_relative_to_focal"]="focal"
    genera={n.split()[0] for n in birds if n.strip()}
    unresolved_names=sorted({n for r in rows for n in r["species"] if n not in birds})
    unexpected=[n for n in unresolved_names if n not in ebird and n.split()[0] not in genera]
    if unexpected:
        raise ValueError("Check species with an unresolved bird genus: "+", ".join(unexpected))
    archives={}
    try:
        for row in rows:
            verify_asset(root,row,archives,rehash,complete_pcm)
    finally:
        for archive in archives.values():
            archive.close()
    # Link records with the same published original ID or the exact same bytes.
    parents={}
    def representative(key):
        parents.setdefault(key,key)
        while parents[key]!=key:
            parents[key]=parents[parents[key]]
            key=parents[key]
        return key
    for r in rows:
        parents[representative("sha256:"+r["sha256"])]=representative(r["parent"])
        if r["pcm_sha256"]:
            parents[representative("pcm:"+r["pcm_sha256"])]=representative(r["parent"])
    groups=defaultdict(list)
    for r in rows:
        groups[representative(r["parent"])].append(r)
    temporary=root/"catalogo-generale.partial"
    timing_tmp=root/"annotazioni-temporali.partial"
    with temporary.open("w",encoding="utf-8-sig",newline="") as stream, timing_tmp.open("w",encoding="utf-8-sig",newline="") as timed:
        writer=csv.DictWriter(stream,fieldnames=("original_group",*(k for k in rows[0] if k!="events")),extrasaction="ignore")
        time_writer=csv.DictWriter(timed,fieldnames=("original_group","source","id","file","member","species","kind","start_s",
                                                     "end_s","low_hz","high_hz","annotator","note","annotation_license",
                                                     "taxon_status","source_confidence","source_label","role_relative_to_focal","ebird_species_code"))
        writer.writeheader()
        time_writer.writeheader()
        for key in sorted(groups):
            for r in groups[key]:
                writer.writerow(dict(r,original_group=key,species=" | ".join(r["species"])))
                for event in r["events"]:
                    time_writer.writerow(dict(event,original_group=key,source=r["source"],id=r["id"],file=r["file"],member=r["member"]))
    os.replace(temporary,root/"catalogo-generale.csv")
    os.replace(timing_tmp,root/"annotazioni-temporali.csv")
    entrances=[]
    for key,group in sorted(groups.items()):
        for row in group:
            event=second_annotated_species(row["events"])
            if event:
                entrances.append(dict(original_group=key,source=row["source"],id=row["id"],file=row["file"],
                                      member=row["member"],sha256=row["sha256"],phone=row["phone"],**event))
    entrance_tmp=root/"ingressi-annotati.partial"
    fields=("original_group","source","id","file","member","sha256","phone","first_species",
            "first_annotated_s","second_species","second_annotated_s","first_call_of_second_ends_s",
            "overlap_from_entry_s","overlaps_first_at_entry_100ms","unresolved_intervals_before_or_at_entry",
            "first_ebird_species_code","second_ebird_species_code")
    with entrance_tmp.open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=fields)
        writer.writeheader()
        writer.writerows(entrances)
    os.replace(entrance_tmp,root/"ingressi-annotati.csv")
    clear_entries=[e for e in entrances if e["overlaps_first_at_entry_100ms"] and not e["unresolved_intervals_before_or_at_entry"]]
    noted_others=[(key,e["kind"]) for key,group in groups.items() for r in group if r["phone"] for e in r["events"]
                  if e["role_relative_to_focal"]=="different_named_species" and e["kind"]!="interval"]
    source_groups=defaultdict(set)
    phone_source_groups=defaultdict(set)
    for key,group in groups.items():
        for r in group:
            source_groups[r["source"]].add(key)
            if r["phone"]:
                phone_source_groups[r["source"]].add(key)
    stats=dict(checkpoint=bool(phone_manifest),originals=len(groups),published_files=len(rows),unique_file_hashes=len({r["sha256"] for r in rows}),
               representations_with_pcm_digest=sum(bool(r["pcm_sha256"]) for r in rows),
               phone_originals=sum(any(r["phone"] for r in group) for group in groups.values()),
               multispecies_originals=sum(any(len(r["species"])>1 for r in group) for group in groups.values()),
               phone_multispecies_originals=sum(any(r["phone"] and len(r["species"])>1 for r in group)
                                                for group in groups.values()),
               originals_with_two_resolved_ebird_species=sum(
                   any(" | " in r["ebird_species_codes"] for r in group) for group in groups.values()),
               phones_with_two_resolved_ebird_species=sum(
                   any(r["phone"] and " | " in r["ebird_species_codes"] for r in group) for group in groups.values()),
               interval_originals=sum(any(r["boxes"] for r in group) for group in groups.values()),
               overlap_originals=sum(any(r["overlap_100ms"] for r in group) for group in groups.values()),
               phone_originals_with_timestamps=sum(any(r["phone"] and r["events"] for r in group) for group in groups.values()),
               phone_originals_with_recordist_reported_noise=sum(
                   any(r["phone"] and r["recordist_reported_noises"] for r in group) for group in groups.values()),
               phone_originals_with_timed_recordist_note_on_another_species=len({key for key,kind in noted_others}),
               phone_originals_with_recordist_onset_of_another_species=len({key for key,kind in noted_others
                    if kind in {"first_onset","first_onset_rounded_second","recordist_reported_onset"}}),
               phone_originals_with_timed_overlap=sum(any(r["phone"] and r["overlap_100ms"] for r in group) for group in groups.values()),
               phone_originals_after_reported_source_cutoff=sum(any(r["phone"] and r["after_reported_source_cutoff"] for r in group) for group in groups.values()),
               phone_originals_after_model_release=sum(any(r["phone"] and r["after_model_release"] for r in group) for group in groups.values()),
               originals_after_model_release=sum(any(r["after_model_release"] for r in group) for group in groups.values()),
               originals_with_recordist_reported_species_order=sum(any(r["recordist_reported_order"] for r in group) for group in groups.values()),
               ordered_second_species_originals=len({e["original_group"] for e in entrances}),
               second_entries_during_first_without_prior_unresolved=len({e["original_group"] for e in clear_entries}),
               phone_second_entries_during_first_without_prior_unresolved=len({e["original_group"] for e in clear_entries if e["phone"]}),
               source_files=dict(Counter(r["source"] for r in rows)),
               source_originals={src:len(ids) for src,ids in sorted(source_groups.items())},
               source_phone_originals={src:len(ids) for src,ids in sorted(phone_source_groups.items())},
               temporal_references_by_kind=dict(Counter(e["kind"] for r in rows for e in r["events"])),
               source_names_without_exact_naturalis_match=unresolved_names,
               unique_scientific_names=len({n for r in rows for n in r["species"]}),
               unique_resolved_ebird_species=len({ebird[n] for r in rows for n in r["species"] if n in ebird}),
               names_without_ebird_match=sorted({n for r in rows for n in r["species"] if n not in ebird}),
               bytes_unique_files=sum(dict((r["sha256"],r["bytes"]) for r in rows).values()),
               seconds_unique_files=sum(dict((r["sha256"],r["seconds"]) for r in rows).values()),
               catalogues_sha256=publish_tables(root))
    text=json.dumps(stats,ensure_ascii=False,indent=2)+"\n"
    (root/"riepilogo-generale.json").write_text(text,encoding="utf-8")
    (HERE/"corpus10k_inventory.json").write_text(text,encoding="utf-8")
    print(text)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--rehash",action="store_true",help="Recompute every individual media hash")
    cli.add_argument("--complete-pcm",action="store_true",help="Compare the full decoded signal across all releases")
    cli.add_argument("--phone-checkpoint",type=Path,help="Use an already audited subset and mark the output provisional")
    args=cli.parse_args()
    build(args.root,args.rehash,args.phone_checkpoint,args.complete_pcm)
