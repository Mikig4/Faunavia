"""Offline, paired single-window evaluation of the 4.2 kHz fallback versus build 47.

Keep the reference program, candidate list, audio selection and threshold fixed.
As in 47 this estimates isolated decisions, not streaming memory or microphone gating.
"""
import argparse
import csv
import gzip
import json
import runpy
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import signal

from overlap_panels import N, _audio, windows

reference = runpy.run_path(str(Path(__file__).with_name("verify-overlap-47.py")))


def upper_band(audio, high):
    section = signal.butter(2, 4200, btype="high" if high else "low", fs=44100, output="sos")
    return signal.sosfilt(np.vstack([section, section]), audio)


def paired(bands, first, second):
    if not all(bands):
        return None
    low, high = bands
    for direction, (main, other) in enumerate(((low, high), (high, low))):
        if main[0][0] == first and other[0][0] == second and main[0][1] >= 0.80:
            score = other[0][1]
            margin = score - (other[1][1] if len(other) > 1 else 0.15)
            return direction, score, margin
    return None


class Review(reference["BirdNet"]):
    def classify(self, audio):
        predictions = super().classify(audio)
        self.passes.append(predictions)
        return predictions

    def evaluate(self, audio):
        self.passes = []
        raw, old = self.compare(audio)
        baseline = raw | old
        guesses = self.passes[0]
        if len(guesses) < 2 or len(baseline) != 1:
            return baseline, set()
        (first, _), (second, score) = guesses[:2]
        if score - (guesses[2][1] if len(guesses) > 2 else 0) < 0.08:
            return baseline, set()
        previous = paired(self.passes[1:], first, second) if len(self.passes) == 3 else None
        # The input to the new filter is signed PCM16 in the app.
        pcm = np.rint(np.clip(audio * 32768, -32768, 32767)) / 32768
        if score < 0.20:
            for high in (False, True):
                self.classify(reference["band"](pcm, high))
        original_bands = self.passes[1:3]
        if not any(n == second and s >= 0.20 for band in original_bands for n, s in band):
            return baseline, set()
        high = self.classify(upper_band(pcm, True))
        if not high or high[0][0] not in (first, second):
            return baseline, set()
        low = self.classify(upper_band(pcm, False))
        pair = paired([low, high], first, second)
        if not pair or any(s >= 0.32 and n not in (first, second)
                           for band in self.passes[1:] for n, s in band):
            return baseline, set()
        direction, leader, margin = pair
        supports = any(n == second and s >= 0.20 for n, s in original_bands[1 - direction])
        strong = (supports and (low, high)[direction][0][1] >= 0.85 and
                  leader >= 0.55 and margin >= 0.20)
        consistent = (previous and previous[0] == direction and min(previous[1], leader) >= 0.20
                      and max(previous[1], leader) >= 0.32 and min(previous[2], margin) >= 0.08)
        return baseline, {second} if strong or consistent else set()


def synthetic(root, model):
    with (root / "catalogo-generale.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = [r for r in csv.DictReader(stream)
                if r["file"].startswith("audio/") and r["species"] == r["focal_species"]
                and float(r["seconds"]) >= 6 and not r["license"].upper().startswith("CC0")
                and r["bird_seen"] == "yes" and r["playback"] == "no" and r["species"] in model.labels]
    accepted = []
    rms = reference["rms"]
    for row in sorted(rows, key=lambda r: r["sha256"]):
        audio = reference["first_window"](root, row)
        if len(audio) != reference["N"] or rms(audio) < 0.0001:
            continue
        baseline, added = model.evaluate(audio)
        yield "single", row["id"], "", row["species"], {row["species"]}, baseline, added
        if {name for name, score in model.passes[0] if score >= 0.55} == {row["species"]}:
            accepted.append((audio, row))
    for (a, left), (b, right) in zip(accepted[::2], accepted[1::2]):
        pair = {left["species"], right["species"]}
        if len(pair) == 2:
            for gain in reference["GAINS"]:
                audio = a + b * gain * rms(a) / rms(b)
                outcome = model.evaluate(audio / max(1, abs(audio).max() * 1.02))
                key = f"{left['id']}+{right['id']}@{gain}"
                yield "mix", key, left["species"], right["species"], pair, *outcome


def freefield(root):
    inventory = Path(__file__).with_name("corpus10k_noise_freefield.jsonl.gz")
    with gzip.open(inventory, "rt", encoding="utf-8") as stream:
        rows = sorted(map(json.loads, stream), key=lambda r: r["wav_sha256"])
    folder = (root / "negativi/freefield1010").resolve()
    for row in rows[:1000]:
        path = (folder / row["audio"]).resolve()
        if not path.is_relative_to(folder) or row["annotation_value"] != "hasbird=0":
            raise ValueError(row["id"])
        _, pcm = _audio(path.read_bytes(), dict(row, sha256=row["wav_sha256"]))
        if len(pcm) < N:
            raise ValueError(row["id"])
        yield "freefield", row["id"], "", "", set(), pcm[:N]


def main(args):
    model = Review()
    if args.phones or args.freefield:
        source = freefield(args.root) if args.freefield else windows(args.root, args.phones, args.grid)
        cases = ((panel, key, a, b, names, *model.evaluate(pcm))
                 for panel, key, a, b, names, pcm in source)
    else:
        cases = synthetic(args.root, model)
    results = defaultdict(list)
    for panel, key, first, second, annotated, before, extra in cases:
        row = (first, second, annotated, before, extra)
        results[panel].append(row)
        if extra:
            print(panel, key, "new", sorted(extra), "second", second in extra,
                  "matched", sorted(extra & annotated), "unlisted", sorted(extra - annotated), flush=True)
    if args.phones:
        results["ceb_all"] = results["dev"] + results["ceb"]
    print("panel n build second pair matched unlisted positive_windows")
    for panel, rows in results.items():
        for version in (47, 48):
            totals = np.zeros(5, dtype=int)
            for a, b, expected, before, extra in rows:
                seen = before if version == 47 else before | extra
                totals += [b in seen, {a, b} <= seen, len(expected & seen), len(seen - expected), bool(seen)]
            print(panel, len(rows), version, *totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--freefield", action="store_true", help="Additional negative controls")
    choice.add_argument("--phones", type=Path, help="Local registrazioni-telefono-v3.zip for all natural panels")
    parser.add_argument("--grid", action="store_true", help="Repeat the CEB and external panels on a three-second grid")
    args = parser.parse_args()
    if args.grid and not args.phones:
        parser.error("--grid requires --phones")
    args.root = args.root.resolve()
    main(args)
