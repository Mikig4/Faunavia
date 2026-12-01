"""Extract frozen-backbone features only on the new development phone audio."""

import argparse
import json
from pathlib import Path

from head_features import BirdnetFeatures, centered_start, wav_windows, write_features
from onset_xc_acquire import WORK, xc
from onset_xc_build import MANIFEST


def natural_windows(sources, work):
    for source in sources:
        if source["split"] != "train":
            continue
        path = work / source["audio"]
        events = [(e["start_s"], e["end_s"], e["species"]) for e in source["events"]]
        starts = set()
        for event in source["events"]:
            if event["time_precision"] != "bounded_time_frequency":
                continue
            start = centered_start(event["start_s"], source["frames"], source["sample_rate"])
            starts.add(start)
        grid = {5 * int(start // 5) for start, _, _ in events}
        starts.update(grid)
        for window in wav_windows(
            path, sha256=source["sha256"], clip_id=source["id"], group_id=source["group"],
            split="train", domain="phone-onset-xc-natural", events=events, starts=sorted(starts),
            provenance={k: source[k] for k in ("id", "source", "author", "license", "sha256", "annotation_source")},
        ):
            if not window.present:
                continue
            if window.primary == "":
                window.primary = window.present[0]
            yield window


def controlled_windows(records, work):
    for record in records:
        if record["split"] != "train" or record["panel"] != "controlled_phone":
            continue
        group = record["group"]
        path = work / record["audio"]
        events = [(e["start_s"], e["end_s"], e["species"]) for e in record["events"]]
        for window in wav_windows(
            path, sha256=record["sha256"], clip_id=record["id"], group_id=group,
            split="train", domain="phone-onset-xc-controlled", events=events,
            primary=record["focal"], secondary=record["second"],
            provenance={k: record[k] for k in ("id", "source_ids", "sha256", "events")},
        ):
            if window.present:
                window.pair_id = record["pair_id"]
                yield window


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--model", type=Path, default=xc.DEFAULT_WORK.with_name("faunavia-bird-eval"))
    parser.add_argument("--output", type=Path, default=WORK / "new-xc.npz")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    reserved = {s["group"] for s in manifest["sources"] if s["split"] == "test"}
    for source in manifest["sources"]:
        if source["split"] == "train":
            assert source["group"] not in reserved
    for record in manifest["records"]:
        if record["split"] == "train":
            assert not reserved.intersection(record.get("donor_groups", [record["group"]]))

    def windows():
        yield from natural_windows(manifest["sources"], args.work)
        yield from controlled_windows(manifest["records"], args.work)

    write_features(BirdnetFeatures(args.model), windows(), args.output)


if __name__ == "__main__":
    main()
