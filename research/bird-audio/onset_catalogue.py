"""Export original mobile recordings and their human reference events, before inference."""
from collections import Counter
import json
from pathlib import Path

from onset_fit import group_name

HERE=Path(__file__).resolve().parent
INPUTS=(
    ("onset_sources_sonoma.json","recordings"),
    ("onset_xc_manifest.json","sources"),
    ("onset_reviewed_manifest.json","sources"),
    ("onset_extra_test.json","sources"),
    ("onset_sources_marks.json","recordings"),
)
CATALOGUE=HERE/"onset_catalogue.jsonl"


def build():
    rows=[]
    fingerprints={}
    owners={}
    for filename,field in INPUTS:
        manifest=json.loads((HERE/filename).read_text(encoding="utf-8"))
        for r in manifest[field]:
            split=r["split"]
            original=r["id"]
            owner=group_name(r["group"])
            if owners.setdefault(owner,split)!=split:
                raise ValueError(f"{owner} crosses partitions")
            for identity in {original,r["sha256"],r.get("pcm_sha256"),r.get("original_sha256")} - {None}:
                if identity in fingerprints:
                    raise ValueError(f"Repeated source {original}, {fingerprints[identity]}")
                fingerprints[identity]=original
            events=[]
            for raw in r["events"]:
                start,end=raw["start_s"],raw.get("end_s")
                if not 0<=start<r["duration_s"] or (end is not None and not start<end<=r["duration_s"]):
                    raise ValueError(f"{original}: reference outside audio")
                events.append(dict(species=raw["species"],start_s=start,end_s=end,
                    evidence=raw.get("time_precision") or raw.get("evidence") or raw.get("kind") or
                             raw.get("annotation_method") or r.get("kind"),
                    resolution_s=raw.get("resolution_s"),low_hz=raw.get("low_hz"),high_hz=raw.get("high_hz"),
                    annotator=raw.get("annotator") or (r.get("author") if "annotation_method" not in raw else None),
                    annotation_source=raw.get("annotation_source") or r["source"],
                    annotation_license=raw.get("annotation_license")))
            rows.append(dict(id=original,split=split,group=owner,device=r["device"],country=r["country"],
                author=r.get("author") or r.get("attribution"),source=r["source"],media_url=r["url"],
                archive_member=r.get("member"),license=r["license"],sha256=r["sha256"],
                audio=("xc/" if filename=="onset_xc_manifest.json" else "")+r["audio"],
                duration_s=r["duration_s"],focal=r.get("focal"),background=r.get("background",[]),
                second_target=r.get("second"),target_time_s=r.get("anchor_s"),
                development_eligible=split!="test" and r.get("use_for_fit",True),manifest=filename,
                events=sorted(events,key=lambda e:(e["start_s"],e["species"])) ))
    with CATALOGUE.open("w",encoding="utf-8",newline="\n") as out:
        for r in sorted(rows,key=lambda s:s["id"]):
            out.write(json.dumps(r,ensure_ascii=False,separators=(",",":"))+"\n")
    print(len(rows),"originals;",sum(len(s["events"]) for s in rows),"timing annotations;",
          Counter(s["split"] for s in rows))


if __name__=="__main__":
    build()
