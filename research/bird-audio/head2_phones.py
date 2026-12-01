"""Select fresh Xeno-canto phone recordings before any model inference."""

import argparse
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.error import URLError

import head_holdout as v1

WORK = v1.DEFAULT_WORK.with_name("faunavia-head-v2")
MANIFEST = v1.HERE / "head2-phones.json"
CEB_CSV = v1.CEB + "/files/train_xenocanto.csv"
PANELS = {
    "ceb_phones": "Natural phone recordings re-annotated with intervals by CEB.",
    "xc_annotations": "Natural phone recordings with overlapping Xeno-canto annotation boxes.",
    "xc_italy": "Italian focal and background species documented for the whole file.",
    "xc_intl": "Focal and background species documented for the whole file outside Italy.",
    "xc_italy_focal": "Italian focal-only positives with no confirmed background bird in the catalogue.",
}
PLAYBACK = re.compile(r"\b(playback|play-back|imitat|lure|reprodurr|riproduzion)", re.I)
XC_IDS = re.compile(r"\bXC[\s_-]?(\d{4,8})\b|xeno-canto\.org/(?:sounds/[^\s]+/XC)?(\d{4,8})\b", re.I)


def rank(value):
    return v1.sha(("head2-phones/" + value).encode())


def write(path, obj):
    temporary = path.with_suffix(".part")
    temporary.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    temporary.replace(path)


def history():
    ids, authors, hashes, groups, accounts = set(), set(), set(), set(), set()
    paths = sorted(p for p in list(v1.HERE.glob("*.json")) + list(v1.HERE.glob("*.jsonl"))
                   if not p.name.startswith("head2-"))
    for path in paths:
        raw = path.read_text(encoding="utf8")
        ids.update(first or second for first, second in XC_IDS.findall(raw))
        records = (json.loads(line) for line in raw.splitlines() if line.strip()) if path.suffix == ".jsonl" else (json.loads(raw),)
        for value in records:
            for entry in v1.json_tree(value):
                for key in ("author", "recordist", "xc_recordist"):
                    if isinstance(entry.get(key), str) and entry[key].strip():
                        authors.add(v1.author_key(entry[key]))
                for key in ("xc", "xc_id"):
                    xc_id = str(entry.get(key, "")).upper().removeprefix("XC")
                    if xc_id.isdecimal():
                        ids.add(xc_id)
                group = entry.get("group")
                if isinstance(group, str) and group.startswith("xc/"):
                    groups.add(group)
                    authors.add(v1.author_key(group[3:]))
                account = entry.get("author_page")
                if isinstance(account, str):
                    accounts.add(account.removeprefix(v1.XC).rstrip("/"))
                hashes.update(val for key, val in entry.items() if isinstance(val, str)
                              and ("sha256" in key or key == "pcm") and re.fullmatch(r"[a-f\d]{64}", val))
    for directory in (v1.DEFAULT_WORK / "holdout", v1.XC_CACHE):
        ids.update(m.group(1) for path in directory.rglob("XC*") if path.is_file()
                   if (m := XC_IDS.search(path.name)) and m.group(1))
    return ids, authors, hashes, None, paths, groups, accounts


def reserved(source, old):
    account = (source.get("author_page") or "").removeprefix(v1.XC).rstrip("/")
    return (source["id"][2:] in old[0] or v1.author_key(source["author"]) in old[1]
            or source["group"] in old[5] or account in old[6])


def fetch_detail(candidate, work, birds, old, counts, soundscape=False):
    number = candidate["number"]
    cache = work / "catalogue"
    try:
        detail = v1.xc_details(candidate, cache, birds, soundscape=soundscape)
    except (OSError, ValueError, KeyError) as exc:
        counts[type(exc).__name__] += 1
        return None
    if detail is None:
        counts["unverified_device_or_ineligible"] += 1
        return None
    source, background = detail
    if reserved(source, old):
        counts["historical_identity"] += 1
        return None
    raw = (cache / (number + "-detail.html")).read_bytes()
    html = v1.BeautifulSoup(raw, "html.parser")
    heading = html.find("h2", string="Remarks from the Recordist")
    remarks = heading.find_next_sibling().get_text(" ", strip=True) if heading else ""
    if PLAYBACK.search(remarks):
        counts["possible_playback_or_imitation"] += 1
        return None
    source["metadata_sha256"] = v1.sha(raw)
    return source, background


def timed_row(source, events, preferred):
    windows = []
    counts = Counter(event["species"] for event in events)
    for start in range(0, int(source["known_duration_s"]) - 4, 5):
        window = [e for e in events if e["end_s"] > start and e["start_s"] < start + 5]
        focal, second, overlap = v1.interval_pair(window, start, start + 5, preferred, counts)
        if overlap:
            row = v1.record(source, f"@{start:03d}", start, start + 5, False,
                            v1.interval_truth(window, start, start + 5), focal, second, overlap)
            row["pair_kind"] = "interval_overlap"
            windows.append(row)
    return min(windows, key=lambda row: rank(row["id"]), default=None)


def use_panel(source, panel):
    source.update(panel=panel, audio=f"{panel}/{source['id']}.wav")


def ceb_candidates(work, old, birds, counts):
    table = work / "ceb-train-xc.csv"
    v1.cached(table, CEB_CSV)
    table_hash = v1.sha(table.read_bytes())
    entries = defaultdict(list)
    for entry in v1.rows(table):
        if (entry["label_status"] == "valid" and entry["label_quality"] == "strong"
                and entry["xc_id"] not in old[0] and v1.author_key(entry["xc_recordist"]) not in old[1]
                and entry["scientific_name"] in birds):
            entries[entry["xc_id"]].append(entry)
    qualified = []
    for number, annotations in entries.items():
        raw = annotations[0]
        events = [dict(species=e["scientific_name"], start_s=float(e["start_time"]),
                       end_s=float(e["end_time"]), low_hz=e["low_freq"], high_hz=e["high_freq"],
                       vocalization=e["ebird#voc_type"]) for e in annotations]
        probe = v1.source_row("XC" + number, "", "", "", known_duration_s=5 + max(e["end_s"] for e in events))
        if timed_row(probe, events, raw["xc_original_scientific_name"]):
            qualified.append((number, raw, events))
    print(f"CEB: {len(qualified)} recordings to check for phone provenance", flush=True)

    def prepare(item):
        number, raw, events = item
        focal = raw["xc_original_scientific_name"]
        detail = fetch_detail({"number": number, "focal": focal}, work, birds, old, counts)
        if not detail:
            return None
        source, _ = detail
        use_panel(source, "ceb_phones")
        row = timed_row(source, events, focal)
        if row:
            source.update(tar_member=raw["filepath"], tar_url=v1.CEB_TAR, events=events,
                          annotation_source=CEB_CSV, annotation_sha256=table_hash,
                          annotation_license=v1.CC_BY, annotation_author="CEB dataset annotators",
                          alignment="five-second grid relative to CEB FLAC")
            return source, row
        return None

    with ThreadPoolExecutor(5) as executor:
        return [result for result in executor.map(prepare, qualified) if result]


def search_queries(kind):
    terms = ("iphone", "smartphone", "samsung", "pixel", "huawei", "redmi", "xiaomi", "motorola",
             "oppo", "oneplus", "android", "cellulare", "nokia", "fairphone", "phone", "galaxy")
    if kind == "timed":
        return [(f'{group} {field}:{term} ann_frq_high:">0" len:{duration}', 4)
                for group, duration in (("grp:birds", "5-120"), ("grp:soundscape", "5-900"))
                for field in ("dvc", "mic", "rmk") for term in terms]
    if kind in ("focal", "italy-pairs"):
        tags = ("dvc", "rmk", "mic") if kind == "italy-pairs" else ("dvc", "rmk")
        return [(f"grp:birds cnt:Italy {tag}:{term} len:5-120", 4)
                for term in terms for tag in tags]
    countries = ("Italy", "Brazil", "India", "Australia", "Indonesia", "South Africa", "United States",
                 "Mexico", "Colombia", "Ecuador", "Kenya", "Argentina", "France", "Germany", "Japan",
                 "New Zealand", "Spain", "Canada", "United Kingdom", "Taiwan", "Peru")
    return [(f'grp:birds dvc:{term} len:5-120 since:2026-01-07', 6) for term in terms] + [
        (f'grp:birds cnt:"{country}" {field}:{term} len:5-120', 2)
        for country in countries for field, term in (("dvc", "iphone"), ("dvc", "smartphone"), ("rmk", "smartphone"))]


def catalogue_candidates(work, kind, old, birds, counts):
    query_kind = "timed" if kind == "stems" else kind
    search = work / (("focal" if kind == "italy-pairs" else query_kind) + "-search")
    search.mkdir(exist_ok=True)
    query_specs = search_queries(query_kind)

    def find(spec):
        query, pages = spec
        try:
            return [(candidate, query.startswith("grp:soundscape"))
                    for candidate in v1.xc_search(query, search, old, pages,
                                                  require_background=kind in ("pairs", "italy-pairs"))]
        except (URLError, OSError, ValueError) as exc:
            counts["query_" + type(exc).__name__] += 1
            return []

    with ThreadPoolExecutor(5) as executor:
        results = list(executor.map(find, query_specs))
    candidates = {c["number"]: (c, is_soundscape) for result in results for c, is_soundscape in result}
    if query_kind != "timed":
        per_author = Counter()
        spread = {}
        for c, is_soundscape in sorted(candidates.values(), key=lambda item: (
            item[0]["date"] < "2026-11-14", item[0]["date"] < "2026-01-07", rank(item[0]["number"])
        )):
            key = v1.author_key(c["author"])
            if per_author[key] < 12:
                spread[c["number"]] = c, is_soundscape
                per_author[key] += 1
        candidates = spread
    print(f"XC {kind}: {len(candidates)} candidates after catalogue screening", flush=True)

    def prepare(item):
        candidate, soundscape = item
        result = fetch_detail(candidate, work, birds, old, counts, soundscape)
        if not result:
            return None
        source, background = result
        focal = candidate["focal"]
        if query_kind == "timed":
            try:
                annotations, events = v1.xc_events(candidate, work / "catalogue", birds)
            except (OSError, ValueError, KeyError) as exc:
                counts["annotation_" + type(exc).__name__] += 1
                return None
            use_panel(source, "xc_annotations")
            if kind == "stems":
                # Require a named annotator and an isolated, bounded interval.
                choices = [e for e in events if e.get("annotator") and 0 <= e["start_s"] < e["end_s"]
                           <= source["known_duration_s"] and 0.18 <= e["end_s"] - e["start_s"] <= 5
                           and all(other["species"] == e["species"] or other["end_s"] <= e["start_s"]
                                   or other["start_s"] >= e["end_s"] for other in events)]
                if choices:
                    source.update(annotation_sets=annotations, events=events)
                    selected = min(choices, key=lambda e: (e["species"] != focal,
                                   rank(f"{source['id']}/{e['annotation_id']}")))
                    return source, selected
                return None
            row = timed_row(source, events, focal)
            if row:
                source.update(annotation_sets=annotations, events=events, alignment="five-second grid")
                return source, row
        elif focal in birds and bool(background) == (kind in ("pairs", "italy-pairs")):
            panel = ("xc_italy" if source["country"] == "Italy" else "xc_intl") if background else "xc_italy_focal"
            if kind in ("focal", "italy-pairs") and source["country"] != "Italy":
                return None
            use_panel(source, panel)
            source["background_order"] = background
            second = min(background, key=lambda s: rank(source["id"] + "/" + s), default=None)
            row = v1.record(source, "", 0, None, False, sorted({focal, *background}), focal, second)
            if second:
                row["pair_kind"] = "file_background"
            return source, row
        return None

    with ThreadPoolExecutor(5) as executor:
        return [item for item in executor.map(prepare, candidates.values()) if item]


def seed_cache(work):
    cache = work / "catalogue"
    cache.mkdir(exist_ok=True)
    for panel in ("xc_annotations", "xc_soundscapes", "xc_italy", "xc_intl", "ceb_phones"):
        for path in (v1.DEFAULT_WORK / panel).glob("*.html"):
            if path.name.startswith("search-") or (cache / path.name).exists():
                continue
            (cache / path.name).write_bytes(path.read_bytes())
    for path in (v1.DEFAULT_WORK / "xc_annotations").glob("annotation-*.json"):
        if not (cache / path.name).exists():
            (cache / path.name).write_bytes(path.read_bytes())
    table = v1.DEFAULT_WORK / "ceb-train-xc.csv"
    if table.exists() and not (work / table.name).exists():
        (work / table.name).write_bytes(table.read_bytes())


def spread(candidates, limit, occupied):
    by_country = defaultdict(list)
    for source, row in sorted(candidates, key=lambda item: (
        item[0]["date"] < "2026-11-14", item[0]["date"] < "2026-01-07", rank(item[0]["id"])
    )):
        by_country[source["country"]].append((source, row))
    counts = Counter(source["group"] for source, _ in occupied)
    country_counts = Counter(source["country"] for source, _ in occupied)
    ids = {source["id"] for source, _ in occupied}
    sessions = {v1.xc_session(source) for source, _ in occupied}
    chosen = []
    offsets = Counter()
    while len(chosen) < limit:
        countries = [country for country, rows in by_country.items() if offsets[country] < len(rows)]
        if not countries:
            break
        country = min(countries, key=lambda name: (country_counts[name], rank(name)))
        source, row = by_country[country][offsets[country]]
        offsets[country] += 1
        session = v1.xc_session(source)
        if source["id"] in ids or session in sessions or counts[source["group"]] >= 4:
            continue
        chosen.append((source, row))
        counts[source["group"]] += 1
        country_counts[country] += 1
        ids.add(source["id"])
        sessions.add(session)
    return chosen


def download(work, items, hashes):
    v1.stage_tar_members(work, [source for source, _ in items])

    def item_download(item):
        source, row = item
        try:
            v1.new_audio(work, source, {}, hashes)
            if row["scope"] == "file":
                row["end_s"] = source["duration_s"]
            if row["end_s"] > source["duration_s"] + 1e-6:
                raise ValueError("Window extends past audio")
        except (ValueError, OSError, v1.sf.LibsndfileError) as exc:
            print(f"Excluded {source['id']}: {exc}", flush=True)
            return None
        return source, row

    with ThreadPoolExecutor(5) as executor:
        return [item for item in executor.map(item_download, items) if item]


def combine(work, old, output):
    groups = []
    selection_counts = {}
    for kind in ("ceb", "timed", "italy-pairs", "pairs", "focal"):
        path = work / (kind + "-downloaded.json")
        if path.exists():
            payload = json.loads(path.read_text(encoding="utf8"))
            groups += spread(payload["items"], payload["limit"], groups)
            selection_counts[kind] = payload["counts"]
    manifest = {
        "version": "head2-phones-v1",
        "role": "held-out evaluation only",
        "retrieved_on": date.today().isoformat(),
        "panels": {panel: desc for panel, desc in PANELS.items() if any(s["panel"] == panel for s, _ in groups)},
        "selection": {
            "country_spread": "Round-robin by least represented country, hash tie break, at most four sessions per author.",
            "priority": "CEB and XC interval overlap, then XC focal and file background, then XC focal only.",
            "timed": "One hash-selected five-second window per recording with a box overlap of at least 0.1 seconds.",
            "file": "The provider focal and one hash-selected provider background when available. Scope is the entire file.",
            "limits": "Annotations are partial. Relative acoustic strength and actual device serial are unknown.",
            "discovery_counts": selection_counts,
        },
        "separation": {
            "historical_manifests": [p.name for p in old[4]],
            "policy": "Exclude historical XC IDs, authors, XC accounts, XC groups and raw/WAV/PCM digests. "
                      "Keep distinct author/date/site sessions across all selected panels.",
        },
        "sources": [source for source, _ in groups],
        "records": [row for _, row in groups],
    }
    if not groups:
        raise ValueError("No recordings were downloaded")
    verify(work, manifest, old)
    write(output, manifest)
    print(Counter(row["panel"] for _, row in groups), flush=True)
    print(Counter(source["country"] for source, _ in groups), flush=True)


def verify(work, manifest, old):
    if any(reserved(source, old) for source in manifest["sources"]):
        raise ValueError("Historical recording, author, account or group in the phone manifest")
    digests = set(old[2])
    sessions, sources, ids, row_ids = set(), {}, set(), set()
    for source in manifest["sources"]:
        session = v1.xc_session(source)
        audio = Path(source["audio"])
        values = {source[k] for k in ("original_sha256", "sha256", "pcm_sha256")}
        if (digests.intersection(values) or session in sessions or audio in sources or source["id"] in ids
                or audio.is_absolute() or ".." in audio.parts or audio.suffix != ".wav"):
            raise ValueError(f"Duplicate recording, session or invalid path: {source['id']}")
        path = work / "holdout" / audio
        info = v1.sf.info(path)
        if v1.sha(path.read_bytes()) != source["sha256"] or (
            info.frames, info.samplerate, info.channels, info.format, info.subtype
        ) != (source["frames"], source["sample_rate"], source["channels"], "WAV", "PCM_16"):
            raise ValueError(f"WAV validation failed: {audio}")
        digests.update(values)
        sessions.add(session)
        ids.add(source["id"])
        sources[audio] = source
    for row in manifest["records"]:
        source = sources[Path(row["audio"])]
        if (row["id"] in row_ids or any(row[k] != source[k] for k in ("panel", "group", "country"))
                or not 0 <= row["start_s"] < row["end_s"] <= source["duration_s"] + 1e-6
                or any(row[k] is not None and row[k] not in row["truth"] for k in ("focal", "second"))
                or row["scope"] not in ("window", "file")
                or row["scope"] == "window" and row["end_s"] - row["start_s"] != 5):
            raise ValueError(f"Invalid or duplicate labels: {row['id']}")
        row_ids.add(row["id"])
    print(f"Verified {len(sources)} WAVs and {len(row_ids)} evaluation records", flush=True)


def acoustic_screen(work, path, old):
    from head_holdout_dedup import audio_paths, screen

    manifest = json.loads(path.read_text(encoding="utf8"))
    verify(work, manifest, old)
    prior = v1.HERE.parent.parent / "verification-work"
    roots = [v1.DEFAULT_WORK / name for name in ("holdout", "excluded_audio", "xc_media")]
    roots += [prior / name for name in ("phone-audio", "recurrence-audio", "temporal-birds", "birdnet-finetune")]
    prior_audio = sorted({file for root in roots for file in audio_paths(root)})
    held = [work / "holdout" / source["audio"] for source in manifest["sources"]]
    result = screen(held, prior_audio)
    print(result, flush=True)
    if result["confirmed_matches"]:
        raise ValueError("An acoustic match must be reviewed before freezing the manifest")
    manifest["separation"]["acoustic_screen"] = result
    write(path, manifest)


def stage_stems(work, items, old, natural_manifest, limit):
    natural = json.loads(natural_manifest.read_text(encoding="utf8"))["sources"]
    groups = {source["group"] for source in natural}
    input_ids = {source["id"] for source in natural}
    digests = old[2].union(s[key] for s in natural for key in ("original_sha256", "sha256", "pcm_sha256"))
    chosen = []
    stem_root = work / "phone-stems"
    (stem_root / "holdout").mkdir(parents=True, exist_ok=True)
    by_author = defaultdict(list)
    sessions = set()
    for source, event in sorted(items, key=lambda pair: (
        pair[0]["group"] in groups, pair[0]["date"] < "2026-01-07", rank(pair[0]["id"]),
    )):
        session = v1.xc_session(source)
        if source["id"] in input_ids or session in sessions:
            continue
        sessions.add(session)
        by_author[source["group"]].append((source, event))
    ranked = [pairs[index] for index in range(2) for pairs in by_author.values() if len(pairs) > index]
    for source, event in ranked:
        use_panel(source, "xc_stems")
        try:
            v1.new_audio(stem_root, source, {}, digests)
        except (ValueError, OSError, v1.sf.LibsndfileError) as exc:
            print(f"Excluded stem {source['id']}: {exc}", flush=True)
            continue
        if event["end_s"] > source["duration_s"]:
            continue
        source["audio"] = "holdout/" + source["audio"]
        source["event"] = event
        source["shares_recordist_with_natural_panel"] = source["group"] in groups
        digests.update(source[key] for key in ("original_sha256", "sha256", "pcm_sha256"))
        chosen.append(source)
        if len(chosen) == limit:
            break
    write(stem_root / "head2-phone-stems.json", {"role": "synthetic control sources", "sources": chosen})
    print(f"Verified {len(chosen)} stem sources, {sum(s['shares_recordist_with_natural_panel'] for s in chosen)} "
          "with recordist also in the natural phone panel", flush=True)


def fetch_stems(work, manifest, old):
    root = work / "phone-stems"
    root.mkdir(exist_ok=True)
    sources = json.loads(manifest.read_text(encoding="utf8"))["sources"]
    for source in sources:
        if reserved(source, old) or not source["audio"].startswith("holdout/xc_stems/"):
            raise ValueError(f"Invalid stem identity or path: {source['id']}")
        local = dict(source, audio=source["audio"].removeprefix("holdout/"))
        v1.new_audio(root, local, {}, old[2])
        audio = v1.sf.info(root / source["audio"])
        event = source["event"]
        if not 0 <= event["start_s"] < event["end_s"] <= audio.frames / audio.samplerate:
            raise ValueError(f"Invalid stem timing: {source['id']}")
    print(f"Verified {len(sources)} WAVs for controlled overlaps", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("ceb", "timed", "pairs", "italy-pairs", "focal", "combine", "fetch", "verify",
                                          "acoustic-screen", "stems", "fetch-stems"))
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--limit", type=int, default=72)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    old = history()
    print(f"Historical exclusions: {len(old[0])} XC IDs, {len(old[1])} author names, "
          f"{len(old[6])} XC accounts and {len(old[2])} digests", flush=True)
    if args.action == "combine":
        combine(args.work, old, args.manifest)
    elif args.action == "acoustic-screen":
        acoustic_screen(args.work, args.manifest, old)
    elif args.action == "fetch-stems":
        fetch_stems(args.work, args.manifest, old)
    elif args.action in ("fetch", "verify"):
        manifest = json.loads(args.manifest.read_text(encoding="utf8"))
        if args.action == "fetch":
            by_audio = {source["audio"]: source for source in manifest["sources"]}
            download(args.work, [(by_audio[row["audio"]], row) for row in manifest["records"]], old[2])
        verify(args.work, manifest, old)
    else:
        seed_cache(args.work)
        taxonomy = v1.DEFAULT_WORK.parent / "faunavia-bird-eval" / "taxonomy.csv"
        birds = {row["scientific_name"] for row in v1.rows(taxonomy) if row["category"] == "species"}
        counts = Counter()
        candidates = (ceb_candidates(args.work, old, birds, counts) if args.action == "ceb" else
                      catalogue_candidates(args.work, args.action, old, birds, counts))
        if args.action == "stems":
            stage_stems(args.work, candidates, old, args.manifest, args.limit)
            return
        counts["eligible"] = len(candidates)
        items = spread(candidates, args.limit + 8, [])
        downloaded = download(args.work, items, old[2])
        counts["downloaded"] = len(downloaded)
        write(args.work / (args.action + "-downloaded.json"),
              {"items": downloaded, "limit": args.limit, "counts": counts})
        print(args.action, dict(counts), flush=True)


if __name__ == "__main__":
    main()
