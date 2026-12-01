"""Verify and acquire mobile recordings with recordist-written timing annotations."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

import soundfile as sf
from head_evaluate import HERE, dump, sha
from head_features import BirdnetFeatures, canonical, wav_windows, write_features
from onset_remarks import XC, plain
from head2_focal import key
from urllib.request import Request, urlopen

MARKS = HERE / "onset_reviewed_marks.json"
MANIFEST = HERE / "onset_reviewed_manifest.json"


def fetch(url, path):
    if path.exists():
        return
    with urlopen(Request(url, headers={"User-Agent":"Faunavia-Bird-Research/1.0"}),timeout=90) as response:
        body = response.read()
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)


def acquire(item, work):
    number, review = item
    page = work / "review-pages" / (number + ".html")
    url = XC + "/" + number
    fetch(url, page)
    html = page.read_text(encoding="utf-8")
    fields = {plain(k):plain(v) for k,v in re.findall(
        r"<tr>\s*<td[^>]*>([^<>]+)</td>\s*<td[^>]*>(.*?)</td>", html, re.S)}
    remarks = plain(html.split("Remarks from the Recordist</h2>")[1].split("<h2")[0])
    license_url = re.search(r"https://creativecommons\.org/licenses/[a-z-]+/[\d.]+/",html)[0]
    if ("-nd/" in license_url and review["split"]!="test") or fields.get("Playback used?","").lower()=="yes":
        raise ValueError(f"{number}: unsuitable licence or playback")
    evidence = key(" ".join((fields.get("Device",""),remarks)))
    device = review["device"].split(",")[0]
    if key(device) not in evidence:
        raise ValueError(f"{number}: missing published device evidence for {device}")
    link = re.search(r"data-xc-filepath=['\"]([^'\"]+)['\"]", html)
    if not link:
        link = re.search(r"<meta[^>]+(?:property|name)=['\"]og:audio['\"][^>]+content=['\"]([^'\"]+)",html)
    media = urljoin(url,unescape(link[1]))
    if urlsplit(media).hostname not in ("xeno-canto.org","www.xeno-canto.org") or not media.startswith("https:"):
        raise ValueError(media)
    path = work / "reviewed" / ("XC" + number + Path(urlsplit(media).path).suffix)
    fetch(media,path)
    info = sf.info(path)
    author = fields["Recordist"]
    events,outside = [],[]
    for species, marks in review["marks"].items():
        for mark in marks:
            a,b = mark if isinstance(mark,list) else (mark,None)
            if a<0 or a>=info.duration or b is not None and not a<b<=info.duration:
                outside.append(dict(species=species,mark=mark))
                continue
            events.append(dict(species=species,start_s=a,end_s=b,resolution_s=1,
                               evidence="recordist_interval" if b is not None else "recordist_point"))
    return dict(id="XC"+number,split=review["split"],group="xc/"+key(author),author=author,
                device=device, country=fields["Country"], date=fields["Date"],license=license_url,
                source=url,url=media,page_sha256=sha(page),audio=path.relative_to(work).as_posix(),
                sha256=sha(path),duration_s=info.duration,sample_rate=info.samplerate,channels=info.channels,
                events=sorted(events,key=lambda e:(e["start_s"],e["species"])),outside_release=outside,
                use_for_fit=review["split"]!="test" and not outside,declared_duration=fields.get("Length"),
                **{k:v for k,v in review.items() if k not in ("split","device","marks")})


def features(sources, work, models, output):
    def windows():
        for source in sources:
            if source["split"]=="test" or not source.get("use_for_fit",True):
                continue
            bins = defaultdict(list)
            first_times={}
            for event in source["events"]:
                bins[5*int(event["start_s"]//5)].append(event)
                name=event["species"]
                first_times[name]=min(first_times.get(name,event["start_s"]),event["start_s"])
            times=sorted(set(first_times.values()))
            arrivals=[s for s,t in first_times.items() if len(times)>1 and t==times[1]]
            firsts=[s for s,t in first_times.items() if t==times[0]]
            labels = {start:[e["species"] for e in events] for start,events in bins.items()}
            for w in wav_windows(work/source["audio"], sha256=source["sha256"],clip_id=source["id"],
                    group_id=source["group"],split=source["split"],domain="phone-recordist-time",
                    starts=sorted(labels),per_window=labels,overlap_known=False,
                    provenance={k:source[k] for k in ("id","source","license","sha256","device")}):
                if len(firsts)==1 and firsts[0] in labels[w.start_sec]:
                    w.primary=canonical(firsts[0])
                if len(firsts)==1 and len(arrivals)==1 and 5*int(first_times[arrivals[0]]//5)==w.start_sec:
                    w.secondary=canonical(arrivals[0])
                yield w
    write_features(BirdnetFeatures(models),windows(),work/output)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command",choices=("collect","features","supplement"))
    cli.add_argument("work",type=Path)
    cli.add_argument("models",type=Path)
    args=cli.parse_args()
    if args.command=="collect":
        for directory in ("review-pages","reviewed"):
            (args.work/directory).mkdir(exist_ok=True,parents=True)
        review=json.loads(MARKS.read_text(encoding="utf-8"))
        with ThreadPoolExecutor(max_workers=4) as executor:
            sources=list(executor.map(lambda item:acquire(item,args.work),review["recordings"].items()))
        dump(MANIFEST,dict(created=review["reviewed"],sources=sources))
        print(len(sources),"verified recordings,",sum(len(s["events"]) for s in sources),"timing labels")
    elif args.command=="features":
        features(json.loads(MANIFEST.read_text(encoding="utf-8"))["sources"],args.work,args.models,"new-remarks.npz")
    else:
        extra=json.loads((HERE/"onset_sources_marks.json").read_text(encoding="utf-8"))
        features(extra["recordings"],args.work,args.models,"new-supplemental-marks.npz")
