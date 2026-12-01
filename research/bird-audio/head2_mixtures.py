"""Make an amplitude-controlled overlap from human-annotated smartphone calls."""

import argparse
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf

from evaluate import mono, resample
from head2_phones import WORK, rank, write
from head_holdout import HERE, sha

RATE = 32_000
LENGTH = 5 * RATE
CONDITIONS = {"focal_only": None, "0db": 0, "m6db": -6, "m12db": -12}


def disjoint_pairs(sources):
    ordered = sorted(sources, key=lambda source: rank(source["id"]))

    def priority(pairs):
        return -len(pairs), sum(ordered[index]["shares_recordist_with_natural_panel"]
                                for pair in pairs for index in pair), pairs

    @lru_cache(maxsize=None)
    def match(indices):
        if len(indices) < 2:
            return ()
        first = indices[0]
        focal = ordered[first]
        options = [match(indices[1:])]
        for second in indices[1:]:
            added = ordered[second]
            groups = {focal["group"], added["group"]}
            species = {focal["event"]["species"], added["event"]["species"]}
            if len(groups) != 2 or len(species) != 2:
                continue
            rest = tuple(i for i in indices[1:] if ordered[i]["group"] not in groups
                         and ordered[i]["event"]["species"] not in species)
            options.append(((first, second), *match(rest)))
        return min(options, key=priority)

    return [(ordered[first], ordered[second]) for first, second in match(tuple(range(len(ordered))))]


def audio_and_bounds(root, source):
    path = (root / source["audio"]).resolve()
    if not path.is_relative_to(root.resolve()) or sha(path.read_bytes()) != source["sha256"]:
        raise ValueError(f"Invalid source WAV: {source['id']}")
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    if (len(audio), rate, audio.shape[1]) != (source["frames"], source["sample_rate"], source["channels"]):
        raise ValueError(f"Source WAV dimensions changed: {source['id']}")
    samples = resample(mono(audio), rate, RATE)
    event = source["event"]
    a, b = round(event["start_s"] * RATE), round(event["end_s"] * RATE)
    if not 0 <= a < b <= len(samples) or b - a > LENGTH:
        raise ValueError(f"Invalid source interval: {source['id']}")
    return samples, a, b


def rms(samples):
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def generate_pair(root, output, first, second):
    host, host_a, host_b = audio_and_bounds(root, first)
    guest, guest_a, guest_b = audio_and_bounds(root, second)
    if host_b - host_a < guest_b - guest_a:
        host, guest = guest, host
        host_a, host_b, guest_a, guest_b = guest_a, guest_b, host_a, host_b
        first, second = second, first
    if len(host) < LENGTH:
        raise ValueError(f"Focal context shorter than five seconds: {first['id']}")
    begin = max(0, min((host_a + host_b - LENGTH) // 2, len(host) - LENGTH))
    base = host[begin:begin + LENGTH].astype(np.float64)
    inserted = guest[guest_a:guest_b].astype(np.float64)
    fade = min(round(0.005 * RATE), len(inserted) // 4)
    ramp = np.linspace(0, 1, fade)
    if fade:
        inserted[:fade] *= ramp
        inserted[-fade:] *= ramp[::-1]
    a = (host_a + host_b - len(inserted)) // 2 - begin
    b = a + len(inserted)
    if not 0 <= host_a - begin <= a < b <= host_b - begin <= LENGTH:
        raise ValueError("The inserted call must fit entirely inside the focal annotation")
    host_rms, guest_rms = rms(base[a:b]), rms(inserted)
    if min(host_rms, guest_rms) == 0:
        raise ValueError("An annotated interval is silent")
    mixes = {}
    gains = {}
    for label, db in CONDITIONS.items():
        mixed = base.copy()
        if db is not None:
            gains[label] = (host_rms / guest_rms) * 10 ** (db / 20)
            mixed[a:b] += inserted * gains[label]
        mixes[label] = mixed
    common = min(1.0, 0.98 / max(np.max(np.abs(wave)) for wave in mixes.values()))
    pair = f"{first['id']}-{second['id']}"
    focal = first["event"]["species"]
    bg = second["event"]["species"]
    paths = []
    results = []
    for label, db in CONDITIONS.items():
        source_id = f"{pair}-{label}"
        suffix = f"controlled/{source_id}.wav"
        path = output / suffix
        tmp = path.with_suffix(".part")
        sf.write(tmp, common * mixes[label], RATE, format="WAV", subtype="PCM_16")
        tmp.replace(path)
        paths.append(path)
        record = {
            "id": source_id, "group": "controlled-phone/" + pair,
            "panel": "controlled_phone_" + label, "audio": suffix, "country": first["country"],
            "scope": "window", "start_s": 0, "end_s": 5, "focal": focal,
            "second": bg if db is not None else None, "truth": [focal] if db is None else sorted([focal, bg]),
            "exhaustive": False, "sha256": sha(path.read_bytes()), "relative_rms_db": db,
        }
        if db is not None:
            record.update(pair_kind="synthetic_overlap", overlap_s=[a / RATE, b / RATE])
        results.append(record)
    baseline, sr = sf.read(paths[0], dtype="float64")
    for record, path in zip(results[1:], paths[1:], strict=True):
        waveform, rate = sf.read(path, dtype="float64")
        if (len(waveform) != LENGTH or rate != sr or not np.array_equal(baseline[:a], waveform[:a])
                or not np.array_equal(baseline[b:], waveform[b:]) or np.max(np.abs(waveform)) > 0.981):
            raise ValueError(f"Unexpected waveform change: {path.name}")
        realized = 20 * np.log10(rms(waveform[a:b] - baseline[a:b]) / rms(baseline[a:b]))
        if abs(realized - record["relative_rms_db"]) > 0.3:
            raise ValueError(f"PCM-16 amplitude check failed: {path.name}, {realized:.3f} dB")
        record["measured_relative_rms_db"] = float(realized)
    return {
        "pair": pair, "focal_source": first["id"], "added_source": second["id"],
        "focal_sha256": first["sha256"], "added_sha256": second["sha256"],
        "focal_country": first["country"], "added_country": second["country"],
        "focal_interval_frames_in_context": [host_a - begin, host_b - begin],
        "focal_context_start_frame_at_32000": begin, "added_interval_frames_at_32000": [guest_a, guest_b],
        "overlap_frames": [a, b], "guest_gain_by_panel_suffix": gains, "common_gain": float(common),
        "fade_frames_per_side": fade,
    }, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stems", type=Path, default=WORK / "phone-stems" / "head2-phone-stems.json")
    parser.add_argument("--stem-root", type=Path, default=WORK / "phone-stems")
    parser.add_argument("--holdout", type=Path, default=WORK / "holdout")
    parser.add_argument("--manifest", type=Path, default=HERE / "head2-controlled.json")
    args = parser.parse_args()
    stem_bytes = args.stems.read_bytes()
    sources = json.loads(stem_bytes)["sources"]
    pairs = disjoint_pairs(sources)
    if not pairs:
        raise ValueError("No disjoint pair in the supplied stems")
    (args.holdout / "controlled").mkdir(parents=True, exist_ok=True)
    scenes, records = [], []
    for first, second in pairs:
        scene, rows = generate_pair(args.stem_root, args.holdout, first, second)
        scenes.append(scene)
        records.extend(rows)
    used = {value for scene in scenes for value in (scene["focal_source"], scene["added_source"])}
    write(args.manifest, {
        "version": "head2-controlled-v1", "role": "synthetic control only",
        "stem_manifest_sha256": sha(stem_bytes), "sample_rate": RATE,
        "selection": "Maximum matches with distinct authors and species across pairs, then fewest authors "
                     "in the natural panel, then SHA-256 rank. The longer event anchors the original context.",
        "mixing": "Mono five-second focal context. Center the added annotated call inside the focal annotation. "
                  "Apply short fades to the insertion. Match its RMS against the focal context RMS within the "
                  "intersection, then apply one common peak-limiting gain to all paired conditions.",
        "limits": "The main context can contain additional unlabelled species. The control omits the added call.",
        "sources": [source for source in sources if source["id"] in used], "pairs": scenes, "records": records,
    })
    print(f"Verified {len(pairs)} controlled pairs in {len(records)} WAVs", flush=True)


if __name__ == "__main__":
    main()
