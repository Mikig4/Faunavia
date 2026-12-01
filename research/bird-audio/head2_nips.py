"""Rebuild the NIPS4Bplus auxiliary test from the original WAVs and temporal labels."""
import argparse
import csv
import hashlib
import io
import json
import re
import tarfile
import zipfile
from itertools import combinations
from pathlib import Path

import soundfile as sf
from head_features import HERE, canonical

ASSETS = {
    "audio-original.tar.gz": ("https://sabiod.lis-lab.fr/nips4b/media/birds/NIPS4B_BIRD_CHALLENGE_TRAIN_TEST_WAV.tar.gz", "418734b735e278be6e017d4a62a6e5a6666f6a81dc78e3d35604b5d9cb7220be"),
    "temporal_annotations_nips4b.zip": ("https://ndownloader.figshare.com/files/16334603", "899efd2f310f3abb44bdb0419a70bbe6c416fc96a86f5d4e2f18d54e8594933e"),
    "nips4b_birdchallenge_espece_list.csv": ("https://ndownloader.figshare.com/files/13390469", "16c8c6421ebd7cc43f89b92a4ec500db4c8b953ebbbe53f826622c7c0473d3e9"),
    "nips4b_birdchallenge_train_labels.csv": ("https://ndownloader.figshare.com/files/13390472", "af9658832c39590e9fc857b3f07d5e4eb48319adc476e14144a9ce2569a314de"),
}
RENAME = {"Regulus ignicapillus":"Regulus ignicapilla", "Sylvia melanocephala":"Curruca melanocephala",
          "Sylvia undata":"Curruca undata"}
AMBIGUOUS = "Sylvia cantillans"


def build(cache, root):
    for file, (_, digest) in ASSETS.items():
        with (cache/file).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Unexpected NIPS asset: {file}")
    taxa = {}
    with (cache/"nips4b_birdchallenge_espece_list.csv").open(encoding="latin-1", newline="") as stream:
        for r in csv.DictReader(stream):
            name = r["Scientific_name"].strip().capitalize()
            taxa[r["class name"]] = canonical(RENAME.get(name,name)) if r["type"]=="bird" else None
    with (cache/"nips4b_birdchallenge_train_labels.csv").open(encoding="latin-1", newline="") as stream:
        weak = {r[0]:r[2]=="1" for r in csv.reader(stream) if r and r[0].endswith(".wav")}
    events = {}
    with zipfile.ZipFile(cache/"temporal_annotations_nips4b.zip") as archive:
        for entry in archive.namelist():
            match = re.search(r"annotation_train(\d{3})\.csv$",entry)
            if match:
                with archive.open(entry) as stream:
                    lines = csv.reader(io.TextIOWrapper(stream,encoding="utf-8-sig"))
                    events[match[1]] = [(float(a),float(a)+float(d),tag.strip())
                                        for a,d,tag in filter(None,lines)]
    directory = root / "nips"
    directory.mkdir(exist_ok=True,parents=True)
    records, sources = [], []
    with tarfile.open(cache/"audio-original.tar.gz","r|gz") as archive:
        for member in archive:
            name = Path(member.name).name
            match = re.fullmatch(r"nips4b_birds_trainfile(\d{3})\.wav",name)
            if not match or match[1] not in events:
                continue
            labels = events[match[1]]
            if not labels and not weak.get(name):
                continue
            raw = archive.extractfile(member).read()
            info = sf.info(io.BytesIO(raw))
            stop = min(5.0,info.frames/info.samplerate)
            local = [(max(a,0),min(b,stop),tag) for a,b,tag in labels if min(b,stop)>max(a,0)]
            tagged = [(a,b,taxa[tag]) for a,b,tag in local if taxa.get(tag)]
            truth = sorted({n for a,b,n in tagged})
            pairs = [(min(b,d)-max(a,c),max(a,c),min(b,d),s,t)
                     for (a,b,s),(c,d,t) in combinations(sorted(tagged),2) if s!=t and min(b,d)-max(a,c)>=0.1]
            focal, second, span = (truth[0] if len(truth)==1 else None), None, None
            if pairs:
                length, left, right, s, t = min(pairs,key=lambda v:(-v[0],v[1:]))
                durations = {n:max(b-a for a,b,label in tagged if label==n) for n in (s,t)}
                focal,second = sorted((s,t),key=lambda n:(-durations[n],n))
                span = [left,right]
            interference = sorted({tag for a,b,tag in local
                                   if span and (tag == "Human" or (tag != "Empty" and tag in taxa and taxa[tag] is None))
                                   and min(b,span[1]) - max(a,span[0]) >= 0.1})
            exhaustive_scope = (all(tag in taxa or tag=="Human" for a,b,tag in local)
                                and AMBIGUOUS not in truth)
            path = directory/name
            path.write_bytes(raw)
            rel = "nips/"+name
            digest = hashlib.sha256(raw).hexdigest()
            sources.append(dict(audio=rel, id=name, sha256=digest, member=member.name))
            records.append(dict(panel="nips_field", id=name, audio=rel, group="NIPS/"+name, country="France/Spain",
                scope="window", start_s=0, end_s=stop, truth=truth, exhaustive=False, scoped_evaluable=exhaustive_scope,
                focal=focal, second=second, overlap_s=span, interference=interference,
                pair_kind="interval_overlap" if pairs else None))
    result = dict(source="https://doi.org/10.7717/peerj-cs.223", annotations="https://doi.org/10.6084/m9.figshare.6798548",
        retrieved="2026-12-01", annotation_license="CC BY 4.0", audio_source="NIPS4B 2013 challenge, original archive for research; WAV files are cached locally.",
        scope="First up to 5 s; temporal labels of the original 2013 training split, entirely held out from the residual heads. Sites are unavailable in these clip IDs; grouping by clip gives descriptive intervals.",
        scoped_vocabulary=sorted({n for n in taxa.values() if n and n!=AMBIGUOUS}), inputs=ASSETS,
        sources=sorted(sources,key=lambda r:r["id"]), records=sorted(records,key=lambda r:r["id"]))
    (HERE/"head2-nips.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    print(len(records),"files;",sum(r["second"] is not None for r in records),"timed pairs")


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cache",type=Path)
    cli.add_argument("holdout",type=Path)
    args=cli.parse_args()
    build(args.cache,args.holdout)
