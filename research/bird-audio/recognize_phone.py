"""List bird species proposed in a new recording, without species or location hints."""
import argparse
import json
from pathlib import Path
import tempfile

def species_events(windows, branch):
    events=[]
    ongoing={}
    for window in windows:
        names=set(window["branches"][branch]["active"])
        for name in set(ongoing)-names:
            events.append(ongoing.pop(name))
        for name in names:
            if name not in ongoing:
                ongoing[name]=dict(species=name,start_s=window["start"],end_s=window["end"])
            ongoing[name]["end_s"]=window["end"]
    events.extend(ongoing.values())
    return sorted(events,key=lambda e:(e["start_s"],e["species"]))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("audio",type=Path)
    cli.add_argument("--models",type=Path,default=Path(tempfile.gettempdir())/"faunavia-bird-eval")
    cli.add_argument("--system",choices=("birdnet","guarded"),default="birdnet")
    args=cli.parse_args()
    from onset_evaluate import BirdnetFeatures, WEIGHTS, load_weights, recognize

    weights=load_weights(WEIGHTS)
    windows=recognize(BirdnetFeatures(args.models),weights,args.audio)
    print(json.dumps(dict(audio=args.audio.name,system=args.system,threshold=float(weights["threshold"]),
                          window_s=5,events=species_events(windows,args.system)),indent=2,ensure_ascii=False))
