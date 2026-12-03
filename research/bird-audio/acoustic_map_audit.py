"""Recount archived decisions and verify the coal-tit trace by direct patch correlations."""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from acoustic_map_refs import BANK, PHONES, SOURCES, media_path, species
from acoustic_map_trial import LOCK, PRED, RESULT
from acoustic_maps import Matcher, STEP, audio, spectrogram
from segmented_panel import HERE, digest, read

COAL = "Periparus ater"


def independent_events(peaks):
    seen = {(name, int(time // 5)) for name, time, *_ in peaks}
    return sum((n, b-1) not in seen for n,b in seen)


def plot(times, curve, floor, a, b, duration):
    image = Image.new("RGB",(960,400),"white")
    draw = ImageDraw.Draw(image)
    def font(n):
        try:
            return ImageFont.truetype("arial.ttf",n)
        except OSError:
            return ImageFont.load_default(size=n)
    x = lambda t: 76 + round(839*t/duration)
    y = lambda s: 310-round(230*s)
    draw.text((74,18),"Cincia mora · XC821946", font=font(25), fill="#102a36")
    draw.text((74,51),"Somiglianza con il migliore dei sei esempi in ogni istante", font=font(17), fill="#375260")
    draw.rectangle((x(a),y(1),x(b),y(0)), fill="#d9eae3")
    for level in (0,.25,.5,.75,1):
        draw.line((x(0),y(level),x(duration),y(level)), fill="#d3dcde")
        draw.text((64,y(level)),f"{level:.2f}".replace(".",","),font=font(14),fill="#435a65",anchor="rm")
    for second in range(0,math.ceil(duration)):
        draw.text((x(second),y(0)+8),str(second),font=font(14),fill="#435a65",anchor="mt")
    draw.line([(x(t),y(max(0,float(s)))) for t,s in zip(times,curve)], fill="#146b7b", width=3)
    draw.line((x(0),y(floor),x(duration),y(floor)),fill="#ae5027",width=2)
    draw.text((x(duration)-4,y(floor)-4),"Soglia 0,860",fill="#9a3e18",font=font(15),anchor="rb")
    inside = np.flatnonzero((times >= a) & (times < b))
    for j in (inside[curve[inside].argmax()], curve.argmax()):
        t,s = times[j],curve[j]
        draw.ellipse((x(t)-4,y(s)-4,x(t)+4,y(s)+4),fill="#113c48")
        draw.text((x(t)+9,y(s)-3),f"{s:.3f}".replace(".",","),fill="#113c48",font=font(14),anchor="lm")
    draw.rectangle((76,365,92,380),fill="#d9eae3")
    draw.text((100,362),"Sovrapposizione annotata, 1,63–3,53 s",font=font(16),fill="#375260")
    draw.text((x(duration),348),"Tempo dall’inizio (s)",anchor="rm",font=font(15),fill="#435a65")
    image.save(HERE/"acoustic-map-cincia-mora.png")


def main():
    old = read(HERE/"segmented-historical.json")
    results = read(RESULT)
    peaks = read(PRED)
    assert results["predictions_sha"] == digest(PRED) and peaks["lock"] == digest(LOCK)
    saved = {r["id"]:r for r in peaks["recordings"]}
    matched = read(HERE/"acoustic-map-matched.json.gz")
    floor = read(LOCK)["floor"]
    for branch in ("primary","matched"):
        counts = {r["id"]:0 for r in old["negative"]}
        gain = loss = 0
        evidence = {k:v["peaks"] for k,v in saved.items()} if branch=="primary" else matched["peaks"]
        for r in old["positive"]:
            a,b = r["overlap"]
            hit = any(p[0]==species(r["secondary"]) and a<=p[1]<b for p in evidence[r["id"]])
            base = r["historical"]["branches"]["birdnet"]["second"]
            gain += hit and not base
            loss += base and not hit
        for k in counts:
            counts[k] = independent_events(evidence[k])
        target = {r["id"]:r["maps"] for r in results["negative"]} if branch=="primary" else matched["negative"]
        assert counts == target and (gain,loss)==(0,30)
        print(branch,gain,loss,sum(counts.values()),sum(v>0 for v in counts.values()))
    row = next(r for r in old["positive"] if r["id"]=="XC821946")
    source = next(r for r in read(HERE/"phone-xc.json") if r["id"] == row["id"])
    path = PHONES / source.get("member", source["id"])
    assert digest(path) == source["sha256"]
    wave, duration = audio(path)
    spec = spectrogram(wave)
    times = np.maximum(0,(np.arange(len(spec))-.5)*STEP)
    best = np.full(len(times),-1.)
    with np.load(BANK) as bank:
        entries = json.loads(str(bank["entries"]))
        for width in (12,32):
            entries_w = [e for e in entries if e["width"]==width]
            pad = np.pad(spec,((width//2,width//2-1),(0,0)))
            for entry, template in zip(entries_w, bank[f"w{width}"],strict=True):
                if entry["species"] != COAL:
                    continue
                cols = slice(entry["lo"],entry["hi"])
                for j in range(len(times)):
                    patch = pad[j:j+width,cols].astype(np.float64)
                    patch -= patch.mean()
                    if patch.std() >= 1.5:
                        s = np.sum(patch*template[:,cols])/np.linalg.norm(patch)
                        best[j] = max(best[j],s)
    ref = saved[row["id"]]
    for t,s,_ in ref["coal"]:
        j = np.abs(times-t).argmin()
        assert abs(s-best[j]) < .00002
    a,b = row["overlap"]
    assert abs(best.max()-ref["strongest"][COAL][1]) < .00002
    inside = (a<=times)&(times<b)
    print("Coal tit, best inside",times[inside][best[inside].argmax()],best[inside].max())
    plot(times, best, floor, a,b, duration)
    # Remove the recording's own two templates and test generalization across reference authors.
    for r in read(SOURCES)["refs"]:
        if r["species"] != COAL:
            continue
        model = Matcher()
        original = model.groups
        model.groups = []
        for width, ids, maps in original:
            keep = np.array([model.entries[i]["id"] != r["id"] for i in ids])
            model.groups.append((width,ids[keep],maps[:,keep]))
        wave, duration = audio(media_path(r))
        _, strongest,_ = model.detect(wave,duration,floor)
        print("Independent coal-tit references",r["id"],strongest[COAL])


if __name__ == "__main__":
    main()
