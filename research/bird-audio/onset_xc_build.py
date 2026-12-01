"""Stage and verify independent, manually annotated phone panels before inference."""

import argparse
import io
import json
import math
import shutil
import tarfile
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

import onset_xc_acquire as discovery

xc = discovery.xc
MANIFEST = xc.HERE / "onset_xc_manifest.json"
RATE = 48000
SECONDS = 8
CLIP_FRAMES = RATE * SECONDS
RETRAINED_TEST_AUTHORS = {"oliver fowler"}
REASSIGNED_TRAIN_AUTHORS = {"karol łanocha"}
OTHER_TEST_AUTHORS = {
    "stef van zimmeren", "scott olmstead", "ivan gutierrez", "maudoc",
    "emganin", "eddy smith", "ruth appleby", "rosemary burk", "james ray",
}
REJECTED = {
    "XC593359": "Original remarks specify a Zoom recorder and a telephone wire as the perch.",
    "XC1184498": "Original annotation export includes explicitly credited BirdNET detections.",
}


def tight_event(event):
    duration = event["end_s"] - event["start_s"]
    low, high = event.get("low_hz"), event.get("high_hz")
    return bool(0.10 <= duration <= 4.5 and low is not None and high is not None
                and 70 <= low < high and high - low <= 12000)


def pair_records(source):
    common = {name: source[name] for name in ("split", "panel", "group", "audio")}
    common.update(source_id=source["id"], exhaustive=False)
    if source["label_origin"] == "xc_file_tags":
        background = sorted(source["background"], key=lambda s: discovery.rank(source["id"] + s))
        return [dict(common, id=source["id"] + "/file", pair_kind="file_background",
                     scope="file", focal=source["focal"], second=background[0],
                     anchor_s=None, start_s=0, end_s=source["duration_s"],
                     truth=[source["focal"], *background], primary_for_estimate=True)]
    best = {}
    events = source["events"]
    for first, second in combinations(events, 2):
        if first["species"] == second["species"]:
            continue
        begin = first["start_s"]
        second_begin = second["start_s"]
        overlap = max(0, min(first["end_s"], second["end_s"]) - second_begin)
        grid = 5 * int(second_begin // 5)
        in_grid = first["end_s"] > grid or begin >= grid
        if overlap >= 0.1:
            kind = "overlap"
        elif overlap > 0:
            kind = "brief_overlap"
        elif in_grid and second_begin > begin:
            kind = "ordered_same_window"
        else:
            kind = "ordered_file"
        precise = tight_event(first) and tight_event(second)
        ids = [first["annotation_id"], second["annotation_id"]]
        signature = (kind, first["species"], second["species"], precise)
        entry = dict(
            common, id=f"{source['id']}/{ids[0]}/{ids[1]}", pair_kind=kind,
            scope="timed_pair", focal=first["species"], second=second["species"],
            catalogue_focal=source["focal"], first_annotation=ids[0], second_annotation=ids[1],
            first_onset_s=begin, anchor_s=second_begin, start_s=min(begin, second_begin),
            end_s=max(first["end_s"], second["end_s"]), same_5s_grid=in_grid,
            grid_start_s=grid if in_grid else None, overlap_s=round(overlap, 6),
            temporal_precision="bounded_time_frequency" if precise else "broad_annotation",
            truth=[first["species"], second["species"]],
        )
        # Retain the earliest documented arrival of the second species for each evidence class.
        if signature not in best or second_begin < best[signature]["anchor_s"]:
            best[signature] = entry
    records = sorted(best.values(), key=lambda e: (e["anchor_s"], e["pair_kind"], e["id"]))
    if records:
        priority = {"overlap": 0, "ordered_same_window": 1, "brief_overlap": 2, "ordered_file": 3}
        main = min(records, key=lambda e: (
            e["temporal_precision"] != "bounded_time_frequency", priority[e["pair_kind"]],
            e["anchor_s"], e["id"],
        ))
        for record in records:
            record["primary_for_estimate"] = record is main
    return records


def stage_ceb(work, sources):
    chosen = {s["archive_member"] for s in sources if "archive_member" in s}
    if not chosen:
        return
    destination = work / "ceb_members"
    destination.mkdir(exist_ok=True, parents=True)
    needed = {name for name in chosen if not (destination / Path(name).name).exists()}
    if not needed:
        return
    archive_path = xc.XC_CACHE / "verified-ceb.tar.gz"
    if not archive_path.exists():
        archive_path = work / "train_xenocanto.tar.gz"
    if not archive_path.exists():
        with xc.urlopen(xc.Request(xc.CEB_TAR, headers={"User-Agent": "Faunavia Bird Audio Research/1.0"}),
                        timeout=90) as response:
            temporary = archive_path.with_suffix(".part")
            with temporary.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            temporary.replace(archive_path)
    with tarfile.open(archive_path, "r|gz") as archive:
        for member in archive:
            if member.name not in needed or not member.isfile():
                continue
            with archive.extractfile(member) as stream:
                data = stream.read()
            path = destination / Path(member.name).name
            temporary = path.with_suffix(".part")
            temporary.write_bytes(data)
            temporary.replace(path)
            needed.remove(member.name)
            if not needed:
                return
    raise ValueError(f"Missing CEB FLAC members: {sorted(needed)}")


def stage_audio(work, source, historical_hashes):
    original = (work / "ceb_members" / Path(source["archive_member"]).name).read_bytes() if "archive_member" in source else (
        xc.cached(work / "xc_media" / source["id"], source["url"])
    )
    with sf.SoundFile(io.BytesIO(original)) as audio:
        pcm = audio.read(dtype="int16", always_2d=True)
        rate = audio.samplerate
        channels = audio.channels
    if not len(pcm) or not pcm.any():
        raise ValueError("empty or all-zero recording")
    duration = len(pcm) / rate
    expected = source["known_duration_s"]
    if "archive_member" not in source and abs(duration - expected) > max(0.35, 0.02 * expected):
        raise ValueError(f"decoded duration {duration:.3f}s does not match XC page duration {expected:.3f}s")
    events = []
    duplicate_times = set()
    for event in sorted(source["events"], key=lambda e: (e["start_s"], e["end_s"], e["species"])):
        signature = (event["start_s"], event["end_s"], event["species"])
        if signature in duplicate_times or event["end_s"] > duration + 0.02 or event["start_s"] >= duration:
            continue
        duplicate_times.add(signature)
        events.append({**event, "end_s": min(event["end_s"], duration),
                       "time_precision": "bounded_time_frequency" if tight_event(event) else "broad_annotation"})
    if source["events"] and not events:
        raise ValueError("no event in decoded audio extent")
    extension = "flac" if "archive_member" in source else "wav"
    relative = Path("audio") / source["split"] / (source["id"] + "." + extension)
    path = work / relative
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as stream:
        temporary = Path(stream.name)
    # Preserve the CEB FLAC exactly so that its annotation coordinates still refer to that artifact.
    if extension == "flac":
        temporary.write_bytes(original)
    else:
        sf.write(temporary, pcm, rate, format="WAV", subtype="PCM_16")
    hashes = {
        "sha256": xc.sha(temporary.read_bytes()), "original_sha256": xc.sha(original),
        "pcm_sha256": xc.sha(pcm.astype("<i2", copy=False).tobytes()),
    }
    if set(hashes.values()) & historical_hashes:
        temporary.unlink()
        raise ValueError("historical exact audio match")
    temporary.replace(path)
    return {
        **source, **hashes, "events": events, "audio": relative.as_posix(), "sample_rate": rate,
        "channels": channels, "frames": len(pcm), "duration_s": duration,
        "events_out_of_bounds_or_duplicated": len(source["events"]) - len(events),
    }


def read_candidates(work):
    by_id = {}
    reports = {}
    for kind in ("file", "timed", "ceb"):
        path = work / (kind + "-qualified.json")
        if not path.exists():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        for source in report.pop("sources"):
            by_id[source["id"]] = source
        reports[kind] = report
    return list(by_id.values()), reports


def partition(sources, max_file_sources):
    # Group all files from Oliver together. Historical development audio from this author
    # must be removed upstream before evaluating the new timed test recordings.
    chosen_file = []
    timed = [source for source in sources if source["events"] and source["id"] not in REJECTED]
    authors = {source["group"] for source in timed}
    models_test_timed = set()
    models_train = set()
    for source in timed:
        author = discovery.key(source["author"])
        source["device_key"] = discovery.device_key(source["device"])
        if not source["historical_author"] or author in RETRAINED_TEST_AUTHORS:
            source["split"] = "test"
            source["panel"] = "natural_timed_refit_exclusion" if source["historical_author"] else "natural_timed_new_author"
            models_test_timed.add(source["device_key"])
        else:
            source["split"] = "train"
            source["panel"] = "phone_timed_train"
            models_train.add(source["device_key"])
    # Unspecified models refer to unknown models, so only known model keys can be compared.
    # The handset privacy boundary is instead enforced with recorder account and name.
    known_models = {model for model in models_test_timed & models_train if specific_device(model)}
    for source in timed:
        if source["split"] == "train" and source["device_key"] in known_models:
            source["split"] = "calibration"
            source["panel"] = "phone_timed_development_supplement"
    file_models_to_exclude = {model for model in models_train if specific_device(model)}
    for source in sources:
        source["device_key"] = discovery.device_key(source["device"])
    candidates = [
        s for s in sources if not s["events"] and s["group"] not in authors and s["device_key"] not in file_models_to_exclude
    ]
    countries = Counter()
    file_authors = Counter()
    dates = set()
    while candidates and len(chosen_file) < max_file_sources:
        source = min(candidates, key=lambda s: (
            countries[s["country"]], file_authors[s["group"]], s["date"] < "2026-01-07", discovery.rank(s["id"])
        ))
        candidates.remove(source)
        session = xc.xc_session(source)
        if file_authors[source["group"]] >= 4 or session in dates:
            continue
        source["split"] = "test"
        source["panel"] = "natural_file_background"
        chosen_file.append(source)
        countries[source["country"]] += 1
        file_authors[source["group"]] += 1
        dates.add(session)
    return [s for s in timed + chosen_file if discovery.key(s["author"]) not in OTHER_TEST_AUTHORS]


def specific_device(model):
    return any(c.isdigit() for c in model) or model in {"iphone x", "iphone xr", "iphone xs", "iphone se"}


def usable_events(source):
    events = [
        event for event in source["events"]
        if tight_event(event) and 0.18 <= event["end_s"] - event["start_s"] <= 3.9
        and all(
            other["species"] == event["species"] or min(other["end_s"], event["end_s"]) <= max(
                other["start_s"], event["start_s"])
            for other in source["events"]
        )
    ]
    if not events:
        return []
    by_species = defaultdict(list)
    for event in events:
        by_species[event["species"]].append(event)
    return [
        sorted(entries, key=lambda e: (-(e["end_s"] - e["start_s"]), e["start_s"]))[0]
        for _, entries in sorted(by_species.items())
    ]


def stem(source, event, work):
    start = round(event["start_s"] * source["sample_rate"])
    end = round(event["end_s"] * source["sample_rate"])
    with sf.SoundFile(work / source["audio"]) as audio:
        audio.seek(start)
        values = audio.read(end - start, dtype="float32", always_2d=True).mean(axis=1)
    divisor = math.gcd(RATE, source["sample_rate"])
    if RATE != source["sample_rate"]:
        values = resample_poly(values, RATE // divisor, source["sample_rate"] // divisor)
    fade_n = min(round(0.012 * RATE), len(values) // 4)
    fade = np.linspace(0, 1, num=fade_n, dtype=np.float32)
    values[:fade_n] *= fade
    values[-fade_n:] *= fade[::-1]
    rms = np.sqrt(np.mean(values**2, dtype=np.float64))
    if rms < 1e-5:
        raise ValueError(f"Near silent event {source['id']}/{event['annotation_id']}")
    return values, rms, start, end


def mixture_pairs(sources, split, adapted, limit):
    donors = [(s, e) for s in sources if s["split"] == split for e in usable_events(s)]
    options = []
    for a, b in combinations(donors, 2):
        if a[0]["id"] == b[0]["id"] or a[1]["species"] == b[1]["species"]:
            continue
        if a[0]["group"] == b[0]["group"] and xc.xc_session(a[0]) == xc.xc_session(b[0]):
            continue
        if a[1]["species"] in adapted and b[1]["species"] not in adapted:
            a, b = b, a
        label = f"{a[0]['id']}/{a[1]['annotation_id']}+{b[0]['id']}/{b[1]['annotation_id']}"
        options.append((a, b, label))
    used = Counter()
    chosen = []
    while options and len(chosen) < limit:
        pair = min(options, key=lambda item: (
            max(used[item[0][0]["id"]], used[item[1][0]["id"]]),
            item[0][0]["group"] == item[1][0]["group"], item[1][1]["species"] not in adapted,
            discovery.rank(item[2]),
        ))
        options.remove(pair)
        a, b, label = pair
        used[a[0]["id"]] += 1
        used[b[0]["id"]] += 1
        chosen.append((a, b, label))
    return chosen


def make_mixtures(work, sources, adapted, limit):
    records = []
    cache = {}
    for split in ("train", "test"):
        for pair_index, (a, b, label) in enumerate(mixture_pairs(sources, split, adapted, limit)):
            tags = []
            components = []
            for source, event in (a, b):
                signature = (source["id"], event["annotation_id"])
                if signature not in cache:
                    try:
                        cache[signature] = stem(source, event, work)
                    except ValueError:
                        cache[signature] = None
                if cache[signature] is None:
                    break
                signal, rms, start, end = cache[signature]
                components.append((signal, rms))
                tags.append(dict(
                    source_id=source["id"], source_audio=source["audio"], author=source["author"],
                    group=source["group"], device=source["device"], license=source["license"],
                    source_start_sample=start, source_end_sample=end, source_rate=source["sample_rate"],
                    annotation_source=event["annotation_source"], annotation_license=event["annotation_license"],
                    annotation_id=event["annotation_id"], species=event["species"],
                ))
            if len(components) < 2:
                continue
            (first, rms_first), (second, rms_second) = components
            first_begin = RATE // 2
            for condition, second_begin in (
                ("overlap", first_begin + len(first) // 2),
                ("ordered_same_window", first_begin + len(first) + RATE // 10),
                ("ordered_across_windows", 5 * RATE + RATE // 5),
            ):
                if second_begin + len(second) > CLIP_FRAMES or condition == "ordered_same_window" and second_begin >= 5 * RATE:
                    continue
                for target_db in (0, -6, -12):
                    gain_first = 0.05 / rms_first
                    gain_second = 0.05 / rms_second * 10 ** (target_db / 20)
                    pcm = np.zeros(CLIP_FRAMES, dtype=np.float32)
                    pcm[first_begin:first_begin + len(first)] += gain_first * first
                    pcm[second_begin:second_begin + len(second)] += gain_second * second
                    peak = float(np.max(np.abs(pcm)))
                    attenuation = min(1.0, 0.94 / peak)
                    pcm *= attenuation
                    relative = Path("mixtures") / split / f"{pair_index:03}_{condition}_{target_db:+d}dB.flac"
                    path = work / relative
                    path.parent.mkdir(exist_ok=True, parents=True)
                    temporary = path.with_suffix(".part")
                    sf.write(temporary, pcm, RATE, format="FLAC", subtype="PCM_24")
                    temporary.replace(path)
                    labels = [
                        dict(tag, start_sample=begin, end_sample=begin + len(values),
                             start_s=begin / RATE, end_s=(begin + len(values)) / RATE,
                             gain=gain * attenuation)
                        for tag, begin, values, gain in zip(tags, (first_begin, second_begin),
                                                           (first, second), (gain_first, gain_second))
                    ]
                    records.append(dict(
                        id=f"controlled/{split}/{pair_index:03}/{condition}/{target_db:+d}", split=split,
                        panel="controlled_phone", audio=relative.as_posix(), pair_id=label, pair_kind=condition,
                        group="+".join(sorted({tag["group"] for tag in tags})),
                        donor_groups=sorted({tag["group"] for tag in tags}),
                        source_ids=[tag["source_id"] for tag in tags], source_id=labels[0]["source_id"],
                        focal=labels[0]["species"], second=labels[1]["species"],
                        anchor_s=second_begin / RATE, start_s=0, end_s=SECONDS, scope="controlled",
                        sample_rate=RATE, frames=CLIP_FRAMES, target_to_focal_stem_rms_db=target_db,
                        sha256=xc.sha(path.read_bytes()), events=labels,
                        exhaustive=False, truth=[tag["species"] for tag in tags],
                    ))
    return records


def verify(work, manifest, historical):
    splits = defaultdict(set)
    models = defaultdict(set)
    accounts = defaultdict(set)
    seen = set(historical["hashes"])
    source_by_id = {}
    for source in manifest["sources"]:
        source_by_id[source["id"]] = source
        split = source["split"]
        splits[split].add(source["group"])
        models[split].add(source["device_key"])
        account = discovery.author_account(source)
        if account:
            accounts[split].add(account)
        assert source["number"] not in historical["ids"], source["id"]
        assert discovery.key(source["author"]) not in historical["holdout_authors"], source["id"]
        assert account not in historical["holdout_accounts"], source["id"]
        digests = {source[k] for k in ("sha256", "original_sha256", "pcm_sha256")}
        assert not digests & seen, source["id"]
        seen |= digests
        audio = work / source["audio"]
        assert xc.sha(audio.read_bytes()) == source["sha256"], source["id"]
        with sf.SoundFile(audio) as stream:
            assert source["duration_s"] == len(stream) / stream.samplerate
        for event in source["events"]:
            assert 0 <= event["start_s"] < event["end_s"] <= source["duration_s"], source["id"]
    for left, right in combinations(sorted(splits), 2):
        assert not splits[left] & splits[right], (left, right, splits[left] & splits[right])
        assert not accounts[left] & accounts[right], (left, right, accounts[left] & accounts[right])
    assert not {model for model in models["train"] & models["test"] if specific_device(model)}, models
    reassign = set(manifest["separation"]["remove_from_historical_development"])
    for source in manifest["sources"]:
        if source["split"] == "test" and source["historical_author"]:
            assert source["group"] in reassign
    for record in manifest["records"]:
        source = source_by_id[record["source_id"]]
        assert source["split"] == record["split"]
        if record["panel"] != "controlled_phone":
            assert record["audio"] == source["audio"]
            if record["pair_kind"] != "file_background":
                assert 0 <= record["anchor_s"] < record["end_s"] <= source["duration_s"]
            continue
        assert all(source_by_id[i]["split"] == record["split"] for i in record["source_ids"])
        audio = work / record["audio"]
        assert xc.sha(audio.read_bytes()) == record["sha256"]
        signal, rate = sf.read(audio, dtype="float32")
        assert len(signal) == record["frames"] and rate == record["sample_rate"]
        for event in record["events"]:
            assert 0 <= event["start_sample"] < event["end_sample"] <= len(signal)
            assert event["start_s"] == event["start_sample"] / rate
        first, second = record["events"]
        assert record["anchor_s"] == second["start_sample"] / rate
        mask = np.ones(len(signal), dtype=bool)
        mask[first["start_sample"]:first["end_sample"]] = False
        mask[second["start_sample"]:second["end_sample"]] = False
        assert np.all(signal[mask] == 0) and np.max(np.abs(signal)) <= 0.940001
    return {
        "unique_sources": len(source_by_id), "verified_records": len(manifest["records"]),
        "recordist_groups": {split: len(groups) for split, groups in splits.items()},
        "device_keys": {split: sorted(names) for split, names in models.items()},
    }


def build(work, output, workers, max_file_sources, max_mixtures, fixed_sources=None):
    history = discovery.history()
    candidates, reports = read_candidates(work)
    if fixed_sources:
        previous = json.loads(fixed_sources.read_text(encoding="utf-8"))
        selection = [s for s in previous["sources"] if s["id"] not in REJECTED]
        exclusions = {**previous.get("exclusions", {}), **REJECTED}
    else:
        selection = partition(candidates, max_file_sources)
        exclusions = dict(REJECTED)
    (work / "xc_media").mkdir(exist_ok=True, parents=True)
    stage_ceb(work, selection)
    staged = []
    seen = set(history["hashes"])

    def stage_one(source):
        try:
            return stage_audio(work, source, history["hashes"]), None
        except (OSError, ValueError, sf.LibsndfileError) as error:
            return None, str(error)

    with ThreadPoolExecutor(workers) as executor:
        for original, (source, error) in zip(selection, executor.map(stage_one, selection)):
            if error:
                exclusions[original["id"]] = error
                continue
            digests = {source[k] for k in ("sha256", "original_sha256", "pcm_sha256")}
            if seen & digests:
                exclusions[original["id"]] = "exact match within selected sources"
                continue
            seen |= digests
            staged.append(source)
            print(source["split"], source["id"], source["panel"], len(source["events"]), flush=True)
    adapted = set(json.loads((xc.HERE / "head2-test-lock.json").read_text(encoding="utf-8"))["adapted_species"])
    records = [record for source in staged for record in pair_records(source)]
    records += make_mixtures(work, sorted(staged, key=lambda source: source["id"]), adapted, max_mixtures)
    manifest = dict(
        schema_version=1, created_utc=datetime.now(timezone.utc).isoformat(),
        annotation_scope="Provider boxes and file tags are positive or partially labelled. An unlisted species is not a negative.",
        controlled_scope="Isolated annotated phone intervals mixed at known sample positions. Other unannotated sounds may remain inside the donor intervals.",
        selection_counts=reports, exclusions=exclusions,
        separation={
            "historical_manifests": history["files"],
            "remove_from_historical_development": sorted({
                s["group"] for s in staged if s["split"] == "test" and s["historical_author"]
            }),
            "move_from_historical_calibration_to_train": sorted({
                s["group"] for s in staged if s["split"] == "train"
                and discovery.key(s["author"]) in REASSIGNED_TRAIN_AUTHORS
            }),
            "historical_reassignment_requires_refit": True,
            "serial_number_available": False,
            "known_train_and_test_models_disjoint": True,
        },
        sources=sorted(staged, key=lambda s: (s["split"], s["panel"], s["id"])),
        records=sorted(records, key=lambda r: (r["split"], r["panel"], r["id"])),
    )
    manifest["verification"] = verify(work, manifest, history)
    discovery.write(output, manifest)
    print(Counter((s["split"], s["panel"]) for s in staged), flush=True)
    print(Counter((r["split"], r["panel"], r["pair_kind"]) for r in records), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("--work", type=Path, default=discovery.WORK)
    parser.add_argument("--output", type=Path, default=MANIFEST)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--max-file-sources", type=int, default=100)
    parser.add_argument("--max-mixtures", type=int, default=32)
    parser.add_argument("--fixed-sources", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        build(args.work, args.output, args.workers, args.max_file_sources, args.max_mixtures, args.fixed_sources)
    else:
        manifest = json.loads(args.output.read_text(encoding="utf-8"))
        print(json.dumps(verify(args.work, manifest, discovery.history()), ensure_ascii=True))


if __name__ == "__main__":
    main()
