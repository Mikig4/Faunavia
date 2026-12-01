"""Discover phone audio with source-native labels without running a recognizer."""

import argparse
import csv
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlencode

from bs4 import BeautifulSoup

import head_holdout as xc

WORK = xc.DEFAULT_WORK.parent / "faunavia-onset-v3" / "xc"
OLD_WORK = xc.DEFAULT_WORK.with_name("faunavia-head-v2")
CEB_TABLE = xc.CEB + "/files/train_xenocanto.csv"
ID = re.compile(r"(?:\bXC[\s_-]?|xeno-canto\.org/(?:sounds/[^\s]+/XC)?)(\d{4,8})\b", re.I)
LICENSE = re.compile(r"creativecommons\.org/(?:licenses/by(?:-nc)?(?:-sa)?|publicdomain/zero)/", re.I)
PHONE = re.compile(
    r"\b(?:i[ -]?phone|smart ?phone|cell ?phone|mobile phone|samsung|redmi|"
    r"huawei|google pixel|pixel\s+\d|xiaomi|oneplus|motorola|\bmoto [egxz]\b|"
    r"oppo|galaxy|nokia|fairphone|pocophone|poco [fmx]|realme|vivo|honor|"
    r"cellulare|telefonino|handy|smartfon|celular|t[eé]l[eé]phone|android|"
    r"sony xperia|asus zenfone|nothing phone|lg (?:g\d|v\d|k\d|q\d))\b", re.I
)
REMARK_PROOF = re.compile(
    r"\b(?:record(?:ed|ing)|captur(?:ed|ing)|gravado|grabado|registrat[oa]|"
    r"enregistr[ée]|aufgenommen|registrad[oa])\b[^.!?\n]{0,80}(?:" + PHONE.pattern + ")",
    re.I,
)
NON_PHONE_USE = re.compile(r"\b(?:telephone (?:wire|pole|line)|tablet|ipad|camera|"
                           r"speakerphone|phone call|samsung (?:nx|wb)\d)\b", re.I)
PLAYBACK = re.compile(
    r"\b(?:playback|play-back|imitat|lure|reprodurr|riproduzion)\w*", re.I
)
PLAYBACK_NEGATED = re.compile(r"\b(?:no|without|kein|sin|sem)\s+(?:playback|play-back)\b", re.I)
MACHINE_LABEL = re.compile(r"bird[ -]?net|merlin|automatic(?:ally)? (?:label|annotat|detect)", re.I)
DEVICE_TERMS = (
    "iphone", "smartphone", "samsung", "pixel", "huawei", "redmi", "xiaomi", "motorola",
    "oppo", "oneplus", "android", "cellulare", "nokia", "fairphone", "phone", "galaxy",
    "pocophone", "poco", "realme", "vivo", "honor", "xperia", "zenfone", "celular",
    "handy", "smartfon", "nothing", "LG",
)
HOLDOUT_MANIFESTS = {
    "head-holdout.json", "head2-phones.json", "head2-phone-stems.json", "head2-controlled.json",
    "recurrence-new-phones.json", "finetune-new-phones.json",
}


def key(name):
    return re.sub(r"[^\w]+", " ", xc.author_key(name)).strip()


def binomial(name):
    return " ".join((name or "").split()[:2])


def rank(value):
    return xc.sha(("onset-xc-v1/" + value).encode())


def write(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    temporary = path.with_suffix(".part")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def author_account(entry):
    return ((entry.get("author_page") or "").rstrip("/").split("/")[-1]).upper()


def history():
    ids, authors, test_authors, accounts, test_accounts, hashes = (set() for _ in range(6))
    historical_devices = set()
    files = []
    for path in sorted((*xc.HERE.glob("*.json"), *xc.HERE.glob("*.jsonl"))):
        if path.name.startswith("onset"):
            continue
        files.append(path.name)
        raw = path.read_text(encoding="utf-8-sig")
        ids.update(ID.findall(raw))
        documents = (json.loads(row) for row in raw.splitlines() if row.strip()) if path.suffix == ".jsonl" else [json.loads(raw)]
        for document in documents:
            for entry in xc.json_tree(document):
                pairs = entry.get("pairs")
                if path.name == "head-development-manifest.json" and isinstance(pairs, dict):
                    ids.update(str(i) for pair in pairs.values() for i in pair[:2] if str(i).isdigit())
                for field in ("xc", "xc_id"):
                    value = str(entry.get(field, "")).upper().removeprefix("XC")
                    if value.isdecimal():
                        ids.add(value)
                derived_names = [entry.get(field) for field in ("author", "recordist", "xc_recordist")]
                group = entry.get("group")
                if isinstance(group, str) and group.lower().startswith("xc/"):
                    derived_names.append(group[3:])
                names = {key(name) for name in derived_names if isinstance(name, str) and name.strip()}
                authors.update(names)
                account = author_account(entry)
                if account:
                    accounts.add(account)
                if path.name in HOLDOUT_MANIFESTS:
                    test_authors.update(names)
                    if account:
                        test_accounts.add(account)
                elif isinstance(entry.get("device"), str) and PHONE.search(entry["device"]):
                    historical_devices.add(device_key(entry["device"]))
                hashes.update(
                    val for field, val in entry.items()
                    if isinstance(val, str) and ("sha256" in field or field == "pcm")
                    and re.fullmatch(r"[a-f\d]{64}", val)
                )
    return {
        "ids": ids, "authors": authors, "holdout_authors": test_authors,
        "accounts": accounts, "holdout_accounts": test_accounts, "hashes": hashes,
        "historical_devices": historical_devices, "files": files,
    }


def device_key(device):
    value = key(device).replace("i phone", "iphone")
    value = re.sub(r"\bsamsung ([asjmzf]) ?(\d)", r"samsung galaxy \1\2", value)
    model = re.search(
        r"\b(?:iphone(?: (?:\d{1,2}|[xs][rs]?|se)(?: (?:pro max|pro|plus|mini|s|max|se))?)?|"
        r"(?:google )?pixel(?: \d+a?(?: (?:pro xl|pro|xl))?)?|"
        r"(?:samsung )?galaxy(?: [asjmzf] ?\d+[a-z]?(?: (?:fe|ultra|plus|5g))?)?|"
        r"(?:xiaomi )?(?:redmi|pocophone|poco)(?: (?:note|[fmx])? ?\d+[a-z]?(?: pro)?)?|"
        r"(?:huawei|nokia|motorola|oneplus|oppo|realme|vivo|honor|lg|nothing phone|"
        r"sony xperia|asus zenfone|fairphone)(?: [a-z]? ?\d+[a-z]?(?: pro)?)?)\b", value
    )
    if model:
        return model.group().removeprefix("google ").removeprefix("samsung ").removeprefix("xiaomi ")
    if "samsung" in value:
        return "galaxy"
    return "unspecified phone"


def search_page(work, query, page):
    params = urlencode(dict(query=query, dir=0, order="xc", pg=page))
    path = work / "search" / (rank(params)[:20] + ".html")
    body = xc.cached(path, xc.XC + "/explore?" + params)
    html = body.decode("utf8")
    rows = []
    for block in re.split(r"<tr\s", html)[1:]:
        if "PlayerFor" not in block and "audio_" not in block and "<audio" not in block:
            continue
        row = BeautifulSoup("<tr " + block.split("</tr>", 1)[0] + "</tr>", "html.parser").tr
        cells = row.find_all("td", recursive=False)
        media = row.select_one("audio[src]")
        if not media or len(cells) < 12:
            continue
        recording = re.search(r"_([0-9]+)(?:$|_)", media.get("id", ""))
        if not recording:
            continue
        focal = row.select_one(".sci-name")
        rows.append(dict(
            id="XC" + recording[1], number=recording[1], author=cells[3].get_text(" ", strip=True),
            country=cells[6].get_text(" ", strip=True), date=cells[4].get_text(strip=True),
            focal=binomial(focal.get_text(" ", strip=True)) if focal else "",
            background=bool(row.select_one('[data-qtip-header="Other Species"]')),
            discussion=bool(row.select_one('[title="ID under discussion"]')),
        ))
    total = re.search(r"<h1>Recordings</h1>([\d,]+) results", html)
    if total is None and not rows and "No recordings found" not in html and "0 results" not in html:
        title = BeautifulSoup(html, "html.parser").title
        raise ValueError(f"Unrecognized catalogue result {title and title.get_text()!r}")
    next_page = bool(re.search(rf"[&;]pg={page + 1}(?:[&'\";]|$)", html))
    return rows, next_page, int(total[1].replace(",", "")) if total else 0


def details(work, number, birds):
    path = work / "catalogue" / (number + "-detail.html")
    if not path.exists():
        for directory in (OLD_WORK / "catalogue", *(xc.DEFAULT_WORK / p for p in
                          ("xc_annotations", "xc_intl", "xc_italy", "ceb_phones", "xc_soundscapes"))):
            previous = directory / path.name
            if previous.exists():
                shutil.copyfile(previous, path)
                break
    page = f"{xc.XC}/{number}"
    document = xc.cached(path, page)
    soup = BeautifulSoup(document, "html.parser")
    info = {}
    for row in soup.select("table.key-value tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) == 2:
            info[cells[0].get_text(" ", strip=True)] = cells[1]

    def field(name):
        value = info.get(name)
        return value.get_text(" ", strip=True) if value else ""

    if not all(name in info for name in ("Device", "Length", "Recordist", "Background")):
        return None, "metadata_missing"
    device = field("Device")
    mic = field("Microphone")
    remarks_heading = soup.find("h2", string="Remarks from the Recordist")
    remarks_node = remarks_heading.find_next_sibling() if remarks_heading else None
    remarks = remarks_node.get_text(" ", strip=True) if remarks_node else ""
    proof = "technical_details_device"
    if NON_PHONE_USE.search(device):
        return None, "phone_unverified"
    if not PHONE.search(device):
        mention = REMARK_PROOF.search(remarks)
        if device.lower() not in ("not specified", "") or not mention or NON_PHONE_USE.search(remarks):
            return None, "phone_unverified"
        device = mention[0]
        proof = "recordist_remarks"
    if field("Playback used?").lower() == "yes" or PLAYBACK.search(PLAYBACK_NEGATED.sub("", remarks)):
        return None, "possible_playback"
    if field("Method") and field("Method") != "field recording":
        return None, "non_field"
    if soup.select_one('[title="ID under discussion"]'):
        return None, "identity_under_discussion"
    media = soup.select_one('meta[itemprop="contentURL"][content]')
    tagged = soup.select_one('h1 .sci-name')
    license_tag = soup.select_one('a[href*="creativecommons.org/licenses/"],a[href*="creativecommons.org/publicdomain/zero/"]')
    license_url = license_tag["href"] if license_tag else ""
    if not media or not license_url or not LICENSE.search(license_url):
        return None, "media_or_license"
    try:
        seconds = float(field("Length").split()[0])
    except (ValueError, IndexError):
        return None, "duration_unavailable"
    if not 0.18 <= seconds <= 1800:
        return None, "duration_outside_bounds"
    author = field("Recordist")
    account = info["Recordist"].select_one("a[href]")
    rating = soup.select_one(".rating li.selected")
    background = [binomial(s.get_text(" ", strip=True)) for s in info["Background"].select(".sci-name")]
    focal = binomial(tagged.get_text(" ", strip=True)) if tagged else ""
    annotations_link = soup.select_one('a[href$="/download/annotations"]')
    return dict(
        id="XC" + number, number=number, source=page, url=media["content"], author=author,
        author_page=account["href"] if account else None, group="xc/" + key(author),
        country=field("Country"), date=field("Date"), time=field("Time"), uploaded=field("Uploaded"),
        site=field("Location"), license=license_url, device=device, device_key=device_key(device),
        device_evidence=proof, microphone=mic, known_duration_s=seconds,
        focal=focal, background=sorted({s for s in background if s in birds and s != focal}),
        source_quality=rating.get_text(strip=True) if rating else None,
        metadata_sha256=xc.sha(document), xc_annotations_url=annotations_link["href"] if annotations_link else None,
    ), None


def xc_events(work, source, birds):
    url = source["xc_annotations_url"]
    blob = xc.cached(work / "annotations" / (source["id"] + ".json"), url)
    payload = json.loads(blob)
    if MACHINE_LABEL.search(blob.decode("utf-8")):
        return [], {"rejected_label_origin": "machine_detection_in_annotation_export"}
    events = []
    sets = {}
    for entry in payload["annotations"]:
        meta = entry.get("original_set_metadata") or payload
        license_name = meta.get("set_license") or ""
        species = binomial(entry.get("scientific_name"))
        annotator = entry.get("annotator")
        if (str(entry.get("xc_nr")) != source["number"] or species not in birds
            or not annotator or not license_name.startswith("CC") or "ND" in license_name.upper()):
            continue
        begin, end = entry.get("start_time"), entry.get("end_time")
        if not isinstance(begin, (float, int)) or not isinstance(end, (float, int)) or not 0 <= begin < end:
            continue
        set_uri = meta.get("set_uri") or url
        sets[set_uri] = {k: v for k, v in meta.items() if k.startswith("set_")}
        events.append(dict(
            species=species, start_s=begin, end_s=end, annotation_id=entry["annotation_xc_id"],
            annotator=annotator, low_hz=entry.get("frequency_low"), high_hz=entry.get("frequency_high"),
            vocalization=entry.get("sound_type"), annotation_source=set_uri, annotation_license=license_name,
            annotation_remarks=entry.get("annotation_remarks"),
        ))
    return events, {"annotation_source": url, "annotation_sets": list(sets.values()),
                    "annotation_sha256": xc.sha(blob)}


def bird_names():
    taxonomy = xc.DEFAULT_WORK.with_name("faunavia-bird-eval") / "bn3.csv"
    with taxonomy.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        scientific = next((f for f in fields if f.casefold().replace("_", "") == "scientificname"), None)
        if scientific:
            return {binomial(row[scientific]) for row in reader
                    if row[scientific] and row.get("taxon_group", "Aves") == "Aves"}
        column = next((f for f in fields if "scientific" in f.casefold()), None)
        if not column:
            raise ValueError(f"Cannot find scientific names in {fields}")
        return {binomial(row[column]) for row in reader if row[column]}


def catalogue(work, workers):
    (work / "search").mkdir(exist_ok=True, parents=True)
    queries = [("timed", f"ann:yes {field}:{term}", 80)
               for term in DEVICE_TERMS for field in ("dvc", "rmk", "mic")]
    queries += [("file", f"grp:birds dvc:{term} len:5-240", 14)
                for term in DEVICE_TERMS if term not in ("phone", "android", "LG", "nothing")]
    countries = ("Italy", "Brazil", "India", "Australia", "Indonesia", "South Africa", "United States",
                 "Mexico", "Colombia", "Ecuador", "Kenya", "Argentina", "France", "Germany", "Japan",
                 "New Zealand", "Spain", "Canada", "United Kingdom", "Taiwan", "Peru", "Thailand",
                 "Malaysia", "Chile", "Portugal", "Poland", "Philippines")
    queries += [("file", f'grp:birds cnt:"{country}" dvc:{term} len:5-240', 5)
                for country in countries for term in ("iphone", "smartphone", "samsung")]

    def get(spec):
        panel, query, limit = spec
        found = []
        total = 0
        for page in range(1, limit + 1):
            try:
                rows, next_page, total = search_page(work, query, page)
            except (OSError, ValueError) as error:
                return panel, query, found, {"total": total, "pages": page - 1, "error": str(error)}
            found.extend(rows)
            if not next_page:
                break
        return panel, query, found, {"total": total, "pages": page, "capped": page == limit and next_page}

    by_id = {}
    audit = {}
    with ThreadPoolExecutor(workers) as executor:
        futures = {executor.submit(get, item) for item in queries}
        for count, future in enumerate(as_completed(futures), start=1):
            panel, query, rows, result = future.result()
            audit[query] = {**result, "rows": len(rows)}
            for row in rows:
                if panel == "file" and not row["background"]:
                    continue
                entry = by_id.setdefault(row["number"], {**row, "panels": [], "queries": []})
                if panel not in entry["panels"]:
                    entry["panels"].append(panel)
                entry["queries"].append(query)
            if count % 12 == 0 or count == len(queries):
                print("XC catalogue", count, "/", len(queries), Counter(p for r in by_id.values() for p in r["panels"]), flush=True)
                write(work / "catalogue-search.json", {"rows": list(by_id.values()), "queries": audit})


def ceb_rows(work, birds):
    table = work / "ceb-train-xc.csv"
    if not table.exists():
        for prior in (OLD_WORK / table.name, xc.XC_CACHE / "ceb-xc.csv"):
            if prior.exists():
                shutil.copyfile(prior, table)
                break
    digest = xc.sha(xc.cached(table, CEB_TABLE))
    grouped = defaultdict(list)
    for index, row in enumerate(xc.rows(table), start=2):
        if (row["label_status"] != "valid" or row["label_quality"] != "strong"
            or binomial(row["scientific_name"]) not in birds):
            continue
        begin, end = float(row["start_time"]), float(row["end_time"])
        if not 0 <= begin < end:
            continue
        grouped[row["xc_id"]].append((row, dict(
            species=binomial(row["scientific_name"]), start_s=begin, end_s=end,
            annotation_id=f"CEB/train_xenocanto/{index}", annotator="Ralph Martin (CEB dataset attribution)",
            low_hz=float(row["low_freq"]) if row["low_freq"] else None,
            high_hz=float(row["high_freq"]) if row["high_freq"] else None,
            vocalization=row["ebird#voc_type"], annotation_source=CEB_TABLE, annotation_license=xc.CC_BY,
        )))
    return grouped, digest


def discover(work, workers, kind):
    for directory in ("catalogue", "annotations"):
        (work / directory).mkdir(exist_ok=True, parents=True)
    old = history()
    birds = bird_names()
    found = json.loads((work / "catalogue-search.json").read_text(encoding="utf-8"))["rows"] if kind != "ceb" else []
    ceb, ceb_digest = ceb_rows(work, birds) if kind == "ceb" else ({}, None)
    if kind == "ceb":
        found = [dict(number=number, author=rows[0][0]["xc_recordist"], panels=["ceb"])
                 for number, rows in ceb.items()]
    else:
        found = [row for row in found if kind in row["panels"] and not row["discussion"]]
    chosen = [row for row in found if row["number"] not in old["ids"]
              and key(row["author"]) not in old["holdout_authors"]
              and (kind != "file" or key(row["author"]) not in old["authors"])]
    if kind == "file":
        country_authors = Counter()
        per_author = Counter()
        spread = []
        for row in sorted(chosen, key=lambda row: (row["date"] < "2026-01-07", rank(row["number"]))):
            author = key(row["author"])
            if per_author[author] >= 5 or country_authors[row["country"]] >= 40:
                continue
            per_author[author] += 1
            country_authors[row["country"]] += 1
            spread.append(row)
        chosen = spread
    if kind == "ceb":
        chosen.sort(key=lambda row: (
            len({event["species"] for _, event in ceb[row["number"]]}) < 2, rank(row["number"])
        ))
    print(kind, "candidates", len(chosen), "from", len(found), flush=True)

    def item(row):
        number = row["number"]
        try:
            source, error = details(work, number, birds)
            if error:
                return None, error
            account = author_account(source)
            name = key(source["author"])
            if name in old["holdout_authors"] or account in old["holdout_accounts"]:
                return None, "historical_holdout_author"
            source["historical_author"] = name in old["authors"] or account in old["accounts"]
            if kind == "file":
                if source["historical_author"] or source["focal"] not in birds or not source["background"]:
                    return None, "file_pair_unqualified"
                source.update(events=[], label_origin="xc_file_tags")
            elif kind == "ceb":
                pairs = ceb[number]
                raw, _ = pairs[0]
                if key(raw["xc_recordist"]) != name:
                    return None, "ceb_recordist_disagreement"
                source.update(
                    events=[event for _, event in pairs], label_origin="ceb_strong",
                    annotation_source=CEB_TABLE, annotation_sha256=ceb_digest,
                    archive_member=raw["filepath"], archive_url=xc.CEB_TAR, archive_license=raw["license"],
                )
            else:
                if not source["xc_annotations_url"]:
                    return None, "annotation_link_missing"
                events, provenance = xc_events(work, source, birds)
                if not events:
                    return None, provenance.get("rejected_label_origin", "qualified_timed_event_missing")
                source.update(events=events, label_origin="xc_annota_json", **provenance)
            return source, None
        except (OSError, ValueError, KeyError) as error:
            return None, type(error).__name__ + ": " + str(error)[:160]

    sources = []
    errors = Counter()
    with ThreadPoolExecutor(workers) as executor:
        futures = {executor.submit(item, row) for row in chosen}
        for count, future in enumerate(as_completed(futures), start=1):
            source, error = future.result()
            if source:
                sources.append(source)
                if source["events"]:
                    print(kind, source["id"], source["author"], source["device_key"],
                          sorted({e["species"] for e in source["events"]}), flush=True)
            else:
                errors[error] += 1
            if count % 40 == 0 or count == len(chosen):
                print(kind, count, "/", len(chosen), "qualified", len(sources),
                      "errors", errors.most_common(5), flush=True)
                write(work / (kind + "-qualified.json"),
                      {"sources": sources, "screened": count, "candidates": len(chosen), "exclusions": errors})


def main():
    sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("catalogue", "timed", "ceb", "file"))
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.command == "catalogue":
        catalogue(args.work, args.workers)
    else:
        discover(args.work, args.workers, args.command)


if __name__ == "__main__":
    main()
