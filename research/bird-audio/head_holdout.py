"""Freeze and verify the external evaluation audio for the BirdNET head."""

import argparse
import csv
import hashlib
import io
import json
import re
import struct
import tarfile
import tempfile
import time
import unicodedata
import zipfile
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import soundfile as sf
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "head-holdout.json"
DEFAULT_WORK = Path(tempfile.gettempdir()) / "faunavia-head-v1"
XC = "https://xeno-canto.org"
SONOMA = "https://zenodo.org/records/6512218"
SONOMA_ZIP = SONOMA + "/files/soundscape_test_wavs.zip"
SONOMA_REFERENCE = ("https://raw.githubusercontent.com/pointblue/Soundscapes2Landscapes/"
                    "499e06bbb7e6a669b891325ccf48f3a3c2321348/CNN_Bird_Species/")
EAST = "https://zenodo.org/records/18041381"
EAST_ZIP = EAST + "/files/DatasetACAD_Recordings.zip"
CEB = "https://zenodo.org/records/21821133"
CEB_TAR = CEB + "/files/train_xenocanto.tar.gz"
XC_CACHE = HERE.parent.parent / "verification-work" / "phone-audio"
CC_BY = "https://creativecommons.org/licenses/by/4.0/"
PHONE = re.compile(r"iphone|smartphone|cell ?phone|mobile phone|samsung|redmi|huawei|pixel|xiaomi|"
                   r"oneplus|motorola|android|oppo|galaxy|nokia|cellulare|telefonino|fairphone|"
                   r"\bphone\b", re.I)
ID_SONOMA = re.compile(r"s2llg\d{3}_\d{6}_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}", re.I)
DEVICE_TERMS = ("smartphone", "iphone", "samsung", "huawei", "pixel", "android", "xiaomi",
                "redmi", "motorola", "oppo", "nokia", "oneplus", "fairphone", "cellulare", "phone",
                "galaxy", "smartfon", "pocophone")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rank(value):
    return sha(("head-holdout-v1/" + value).encode())


def author_key(name):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", name).casefold()
                            if not unicodedata.combining(c)).split())


def rows(path, delimiter=","):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=delimiter))


def json_tree(value):
    if isinstance(value, dict):
        yield value
        descendants = value.values()
    elif isinstance(value, list):
        descendants = value
    else:
        return
    for child in descendants:
        yield from json_tree(child)


def history():
    ids, authors, hashes, deployments = set(), set(), set(), set()
    filenames = []
    for path in sorted(HERE.glob("*.json")):
        if path == MANIFEST or "holdout" in path.name or "predictions" in path.name or path.name == "head-warblr.json":
            continue
        content = path.read_text(encoding="utf8")
        records = list(json_tree(json.loads(content)))
        if not records:
            continue
        filenames.append(path.name)
        deployments.update(m.group()[:15].lower() for m in ID_SONOMA.finditer(content))
        ids.update(re.findall(r"\bXC(\d{5,8})\b", content, re.I))
        ids.update(re.findall(r"xeno-canto\.org/(?:sounds/[^\s]+/XC)?(\d{5,8})\b", content, re.I))
        for item in records:
            xc = str(item.get("xc", "")).removeprefix("XC")
            if xc.isdecimal():
                ids.add(xc)
            for field in ("author", "recordist"):
                name = item.get(field)
                if isinstance(name, str) and name:
                    authors.add(author_key(name))
            for key, value in item.items():
                if ("sha256" in key or key == "pcm") and isinstance(value, str) and re.fullmatch(r"[a-f\d]{64}", value):
                    hashes.add(value)
    ids.update(p.name[2:] for p in XC_CACHE.glob("XC*") if p.is_file() and p.name[2:].isdigit())
    return ids, authors, hashes, deployments, filenames


def request(url, headers=None, limit=96 * 1024**2):
    url = quote(url, safe=":/?%&=+#;,@!$'()*[]")
    req = Request(url, headers={"User-Agent": "Faunavia Bird Audio Research/1.0", **(headers or {})})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=45) as response:
                body = response.read(limit + 1)
                if len(body) > limit:
                    raise ValueError(f"Oversize response: {url}")
                return body, response.headers
        except OSError as exc:
            if isinstance(exc, HTTPError) and exc.code in (404, 410):
                raise
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def cached(path, url):
    if not path.exists():
        body = request(url)[0]
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            stream.write(body)
        Path(stream.name).replace(path)
    return path.read_bytes()


class ArchiveTail(io.BytesIO):
    """Present a remote ZIP directory at its original offsets, including ZIP64."""

    def __init__(self, data, prefix):
        super().__init__(data)
        self.prefix = prefix

    def tell(self):
        return super().tell() + self.prefix

    def seek(self, offset, whence=0):
        relative = offset - self.prefix if whence == 0 else offset
        return super().seek(relative, whence) + self.prefix


def archive_directory(work, url):
    key = url.rsplit("/", 1)[-1]
    path = work / (key + ".tail")
    meta = path.with_suffix(".offset")
    if not (path.exists() and meta.exists()):
        data, headers = request(url + "?part=head-holdout-directory", {"Range": "bytes=-262144"}, limit=262144)
        bounds = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", headers.get("Content-Range", ""))
        if not bounds or int(bounds[2]) + 1 != int(bounds[3]) or int(bounds[3]) - int(bounds[1]) != len(data):
            raise ValueError(f"Expected ZIP directory range: {url}")
        path.write_bytes(data)
        meta.write_text(bounds[1], encoding="utf8")
    with zipfile.ZipFile(ArchiveTail(path.read_bytes(), int(meta.read_text(encoding="utf8")))) as archive:
        return {Path(member.filename).name: member for member in archive.infolist() if not member.is_dir()}


def member_data(url, member):
    start = member.header_offset
    end = start + member.compress_size + 4095
    data, headers = request(f"{url}?member={start}", {"Range": f"bytes={start}-{end}"})
    if not headers.get("Content-Range", "").startswith(f"bytes {start}-") or data[:4] != b"PK\x03\x04":
        raise ValueError(f"Wrong ZIP range for {member.filename}")
    name_size, extra_size = struct.unpack_from("<HH", data, 26)
    if data[30:30 + name_size].decode() != member.filename:
        raise ValueError(f"Wrong ZIP member: {member.filename}")
    offset = 30 + name_size + extra_size
    blob = data[offset:offset + member.compress_size]
    if member.compress_type == zipfile.ZIP_DEFLATED:
        blob = zlib.decompress(blob, -15)
    elif member.compress_type != zipfile.ZIP_STORED:
        raise ValueError(f"Unsupported ZIP compression: {member.filename}")
    if len(blob) != member.file_size or zlib.crc32(blob) != member.CRC:
        raise ValueError(f"Bad ZIP member checksum: {member.filename}")
    return blob


def interval_truth(events, start, end):
    return sorted({event["species"] for event in events
                   if event["end_s"] > start and event["start_s"] < end})


def interval_pair(events, start, end, preferred=None, counts=None):
    overlaps = []
    for index, first in enumerate(events):
        for second in events[index + 1:]:
            a, b = first["species"], second["species"]
            if a == b:
                continue
            low = max(first["start_s"], second["start_s"], start)
            high = min(first["end_s"], second["end_s"], end)
            if high - low >= 0.1:
                overlaps.append((a, b, low, high))
    if not overlaps:
        return None, None, None
    counts = counts if counts is not None else Counter(e["species"] for e in events)
    preferred_overlaps = [p for p in overlaps if preferred in p[:2]]
    a, b, low, high = min(preferred_overlaps or overlaps, key=lambda p: (
        min(counts[p[0]], counts[p[1]]), -(p[3] - p[2]), p,
    ))
    if a == preferred:
        return a, b, [low, high]
    if b == preferred:
        return b, a, [low, high]
    second, focal = sorted((a, b), key=lambda name: (counts[name], name))
    return focal, second, [low, high]


def record(source, suffix, start, end, exhaustive, truth, focal=None, second=None, overlap=None):
    result = {
        "id": source["id"] + suffix,
        "group": source["group"],
        "audio": source["audio"],
        "country": source["country"],
        "panel": source["panel"],
        "scope": "window" if suffix else "file",
        "start_s": start,
        "end_s": end,
        "focal": focal,
        "second": second,
        "truth": truth,
        "exhaustive": exhaustive,
    }
    if overlap is not None:
        result["overlap_s"] = overlap
    return result


def source_row(source_id, group, country, panel, **provenance):
    return dict(id=source_id, group=group, audio=f"{panel}/{source_id}.wav",
                country=country, panel=panel, **provenance)


def xc_search(query, work, reserved, max_pages, require_background=False):
    found = []
    for pg in range(1, max_pages + 1):
        params = urlencode(dict(query=query, dir=0, order="xc", pg=pg))
        path = work / f"search-{rank(params)[:16]}.html"
        html = cached(path, f"{XC}/explore?{params}").decode("utf8")
        # Some catalogue rows have unbalanced links or spans, so parse each
        # row independently of the adjacent recordings.
        for block in re.split(r"<tr\s", html)[1:]:
            row = BeautifulSoup("<tr " + block.split("</tr>", 1)[0] + "</tr>", "html.parser").tr
            cells = row.find_all("td", recursive=False)
            media = row.select_one("audio[src]")
            sci = row.select_one(".sci-name")
            soundscape = query.startswith("grp:soundscape ")
            license_tag = row.select_one('a[href*="creativecommons.org/licenses/"]')
            if (not media or not (sci or soundscape) or not license_tag or len(cells) < 13
                    or row.select_one('[title="ID under discussion"]')):
                continue
            if require_background and not row.select_one('[data-qtip-header="Other Species"]'):
                continue
            number = media["id"].split("_")[2]
            author = cells[3].get_text(" ", strip=True)
            if number in reserved[0] or author_key(author) in reserved[1]:
                continue
            license_url = license_tag["href"]
            url = media["src"]
            if "/by-" not in license_url and "/by/" not in license_url:
                continue
            if "/by-nd/" in license_url or "by-nc-nd" in license_url or not url.startswith(XC + "/"):
                continue
            found.append(dict(number=number, author=author, date=cells[4].get_text(strip=True),
                              country=cells[6].get_text(strip=True), site=cells[7].get_text(" ", strip=True),
                              quality=(row.select_one(".rating li.selected").get_text(strip=True)
                                       if row.select_one(".rating li.selected") else ""),
                              focal=" ".join(sci.get_text(" ", strip=True).split()[:2]) if sci else "",
                              license=license_url, url=url))
        if not re.search(rf"[&;]pg={pg + 1}(?:[&'\";]|$)", html):
            break
    return found


def xc_details(candidate, work, birds, soundscape=False):
    number = candidate["number"]
    page = f"{XC}/{number}"
    try:
        document = cached(work / (number + "-detail.html"), page)
    except HTTPError as exc:
        if exc.code in (404, 410):
            return None
        raise
    soup = BeautifulSoup(document, "html.parser")
    info = {}
    for row in soup.select("table.key-value tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) == 2:
            info[cells[0].get_text(" ", strip=True)] = cells[1]
    if any(key not in info for key in ("Device", "Length", "Background", "Recordist")):
        return None
    device = info["Device"].get_text(" ", strip=True)
    microphone = info["Microphone"].get_text(" ", strip=True)
    if not PHONE.search(device + " " + microphone) and device == "not specified":
        heading = soup.find("h2", string="Remarks from the Recordist")
        notes = heading.find_next_sibling().get_text(" ", strip=True) if heading else ""
        proof = re.search(r"(?:record(?:ed|ing)|captur(?:ed|ing)|gravado|grabado|registrat[oa]|"
                          rf"enregistr[ée])[^.!?\n]{{0,80}}(?:{PHONE.pattern})", notes, re.I)
        if proof:
            device = "Recordist remarks: " + proof[0]
    playback = info.get("Playback used?")
    if not PHONE.search(device + " " + microphone) or playback and playback.get_text(strip=True) == "yes":
        return None
    if info.get("Method") and info["Method"].get_text(strip=True) != "field recording":
        return None
    seconds = float(info["Length"].get_text(strip=True).split()[0])
    if not 5 <= seconds <= (900 if soundscape else 120):
        return None
    background = [s.get_text(" ", strip=True) for s in info["Background"].select(".sci-name")]
    background = list(dict.fromkeys(" ".join(s.split()[:2]) for s in background))
    author = info["Recordist"].get_text(" ", strip=True)
    author_link = info["Recordist"].select_one("a[href]")
    license_tag = soup.select_one('a[href*="creativecommons.org/licenses/"]')
    if not license_tag or re.search(r"(?:/by-nd/|/by-nc-nd/)", license_tag["href"]):
        return None
    rating = soup.select_one(".rating li.selected")
    source = source_row("XC" + number, "xc/" + author_key(author), info["Country"].get_text(strip=True), "",
                        author=author, author_page=author_link.get("href") if author_link else None,
                        device=device, microphone=microphone, date=info["Date"].get_text(strip=True),
                        time=info["Time"].get_text(strip=True), site=info["Location"].get_text(" ", strip=True),
                        source=page, url=candidate.get("url") or f"{page}/download", license=license_tag["href"],
                        source_quality=rating.get_text(strip=True) if rating else None,
                        uploaded=info["Uploaded"].get_text(strip=True), known_duration_s=seconds)
    return source, [s for s in background if s in birds and s != candidate["focal"]]


def xc_events(candidate, work, birds):
    number = candidate["number"]
    blob = cached(work / (number + "-player.html"), f"{XC}/{number}/player")
    sets = sorted(set(re.findall(rb"/annotation/set/(\d+)", blob)))
    annotations = []
    events = []
    for set_id in sets:
        set_id = set_id.decode()
        data = cached(work / f"annotation-{set_id}.json", f"{XC}/annotation/set/{set_id}/download")
        obj = json.loads(data)
        if not (obj.get("set_license") and "ND" not in obj["set_license"].upper()):
            continue
        entries = [entry for entry in obj["annotations"] if str(entry["xc_nr"]) == number]
        if not entries:
            continue
        annotations.append({**{k: v for k, v in obj.items() if k != "annotations"}, "sha256": sha(data)})
        for e in entries:
            species = " ".join((e["scientific_name"] or "").split()[:2])
            if species in birds and e["start_time"] < e["end_time"]:
                events.append(dict(species=species, start_s=e["start_time"], end_s=e["end_time"],
                                   annotator=e["annotator"], annotation_id=e["annotation_xc_id"],
                                   set_id=set_id))
    return annotations, sorted(events, key=lambda e: (e["start_s"], e["end_s"], e["species"]))


def candidate_groups(work, reserved, birds, panel):
    work.mkdir(parents=True, exist_ok=True)
    queries = []
    for term in DEVICE_TERMS:
        if panel in ("xc_italy", "xc_italy_focal"):
            queries.extend(f"grp:birds cnt:Italy {tag}:{term} len:10-90" for tag in ("dvc", "rmk", "mic"))
        elif panel == "xc_annotations":
            queries.extend(f'grp:birds {tag}:{term} ann_frq_high:">0" len:5-120'
                           for tag in ("dvc", "mic", "rmk"))
        elif panel == "xc_soundscapes":
            queries.extend(f'grp:soundscape {tag}:{term} ann_frq_high:">0" len:5-900'
                           for tag in ("dvc", "mic", "rmk"))
        else:
            queries.extend(f"grp:birds {tag}:{term} len:10-90 since:2026-10-01" for tag in ("dvc", "mic"))
    if panel == "xc_soundscapes":
        queries.append('grp:soundscape cnt:Italy ann_frq_high:">0" len:5-900')
    with ThreadPoolExecutor(4) as executor:
        groups = list(executor.map(lambda query: xc_search(query, work, reserved, 6, panel == "xc_intl"), queries))
    candidates = {c["number"]: c for group in groups for c in group}
    if panel in ("xc_italy", "xc_annotations") and (XC_CACHE / "candidates.json").exists():
        archived = json.loads((XC_CACHE / "candidates.json").read_text(encoding="utf8"))
        for item in archived:
            number = item["xc"][2:]
            qualifies = item["ov"] if panel == "xc_annotations" else (
                item["country"] == "Italy" and item["bg"])
            if qualifies and number not in reserved[0] and author_key(item["author"]) not in reserved[1]:
                candidates.setdefault(number, dict(number=number, focal=item["sp"], url=item["url"]))
    print(f"{panel}: {len(candidates)} candidates after source-ID and author exclusion", flush=True)

    def prepare(c):
        detail = xc_details(c, work, birds, soundscape=panel == "xc_soundscapes")
        if not detail:
            return None
        source, background = detail
        if author_key(source["author"]) in reserved[1]:
            return None
        source.update(panel=panel, audio=f"{panel}/{source['id']}.wav")
        if panel in ("xc_annotations", "xc_soundscapes"):
            annotations, events = xc_events(c, work, birds)
            counts = Counter(e["species"] for e in events)
            choices = []
            for start in range(0, int(source["known_duration_s"]) - 4, 5):
                window = [e for e in events if e["end_s"] > start and e["start_s"] < start + 5]
                focal, second, overlap = interval_pair(window, start, start + 5, c["focal"], counts)
                if second:
                    choices.append(record(source, f"@{start:03d}", start, start + 5, False,
                                          interval_truth(window, start, start + 5), focal, second, overlap))
            if not choices:
                return None
            selected = min(choices, key=lambda r: rank(r["id"]))
            selected["pair_kind"] = "interval_overlap"
            source.update(annotation_sets=annotations, events=events, alignment="five-second grid")
            return source, [selected]
        if panel == "xc_intl" and source["country"] == "Italy":
            return None
        if c["focal"] not in birds or not background and panel != "xc_italy_focal":
            return None
        second = min(background, key=lambda s: rank(source["id"] + "/" + s), default=None)
        if panel == "xc_italy_focal" and second is not None:
            return None
        source["background_order"] = background
        return source, [record(source, "", 0, None, False, sorted({c["focal"], *background}),
                               c["focal"], second)]

    with ThreadPoolExecutor(4) as executor:
        prepared = [item for item in executor.map(prepare, candidates.values()) if item]
    return sorted(prepared, key=lambda item: (
        item[0]["date"] < "2026-11-14", item[0]["uploaded"] < "2026-11-14", rank(item[0]["id"]),
    ))


def ceb_phones(work, reserved, birds):
    work.mkdir(parents=True, exist_ok=True)
    table_path = work / "ceb-xc.csv"
    cached(table_path, CEB + "/files/train_xenocanto.csv")
    entries = defaultdict(list)
    for r in rows(table_path):
        if (r["label_status"] == "valid" and r["xc_id"] not in reserved[0]
                and author_key(r["xc_recordist"]) not in reserved[1] and r["scientific_name"] in birds):
            entries[r["xc_id"]].append(r)
    qualified = []
    for number, annotations in entries.items():
        events = sorted((dict(species=r["scientific_name"], start_s=float(r["start_time"]),
                              end_s=float(r["end_time"]), vocalization=r["ebird#voc_type"])
                         for r in annotations), key=lambda e: e["start_s"])
        preferred = annotations[0]["xc_original_scientific_name"]
        counts = Counter(e["species"] for e in events)
        windows = []
        for start in range(0, int(max(e["end_s"] for e in events)), 5):
            window = [e for e in events if e["start_s"] < start + 5 and e["end_s"] > start]
            focal, second, overlap = interval_pair(window, start, start + 5, preferred, counts)
            if overlap:
                windows.append((start, focal, second, overlap, interval_truth(window, start, start + 5)))
        if windows:
            qualified.append((number, annotations[0], events, windows))

    def prepare(item):
        number, raw, events, windows = item
        detail = xc_details(dict(number=number, focal=raw["xc_original_scientific_name"]), work, birds)
        if not detail:
            return None
        source, _ = detail
        if author_key(source["author"]) in reserved[1]:
            return None
        windows = [window for window in windows if window[0] + 5 <= source["known_duration_s"]]
        if not windows:
            return None
        start, focal, second, overlap, truth = min(windows, key=lambda r: rank(f"{number}/{r[0]}"))
        source.update(panel="ceb_phones", audio=f"ceb_phones/{source['id']}.wav", tar_member=raw["filepath"],
                      tar_url=CEB_TAR, events=events, alignment="five-second grid",
                      annotation_source=CEB + "/files/train_xenocanto.csv", annotation_license=CC_BY,
                      annotation_author="Ralph Martin")
        row = record(source, f"@{start:03d}", start, start + 5, False, truth, focal, second, overlap)
        row["pair_kind"] = "interval_overlap"
        return source, [row]

    print(f"ceb_phones: {len(qualified)} overlaps to screen for explicit capture devices", flush=True)
    with ThreadPoolExecutor(4) as executor:
        result = [item for item in executor.map(prepare, qualified) if item]
    return sorted(result, key=lambda item: rank(item[0]["id"]))


def sonoma(work, cache, reserved):
    directory = archive_directory(work, SONOMA_ZIP)
    remaining = {name for name in directory if ID_SONOMA.fullmatch(Path(name).stem)
                 and name[:15] not in reserved[3]}
    print(f"sonoma_minutes: {len(remaining)} untouched deployments/candidate files", flush=True)
    onsets = defaultdict(list)
    roi = defaultdict(list)
    old = json.loads((HERE / "temporal-phones.json").read_text(encoding="utf8"))
    names = dict(old["species_codes"], WEME="Sturnella neglecta", PIWO="Dryocopus pileatus")
    for r in rows(cache / "gvedf.csv"):
        if r["RegistryName"] in remaining and r["secs"] and 0 <= float(r["secs"]) < 60:
            onsets[r["RegistryName"]].append(dict(species=names[r["species"]], start_s=float(r["secs"]),
                                                   call=r["call"], expert_record=r["recno"]))
    with zipfile.ZipFile(cache / "ROI_CSV.zip") as annotation_archive:
        for table in sorted(annotation_archive.namelist()):
            if not table.endswith(".csv"):
                continue
            with io.TextIOWrapper(annotation_archive.open(table), encoding="utf-8-sig", newline="") as stream:
                for r in csv.DictReader(stream):
                    if r["filename"] not in remaining or r["vote"] != "present" or r["species"] not in names.values():
                        continue
                    roi[r["filename"]].append(dict(species=r["species"], start_s=float(r["x1"]),
                                                   end_s=float(r["x2"]), annotation_id=r["ID"],
                                                   validation=r["type"], annotation_table=table))
    result = []
    annotation_digests = {name: sha((cache / name).read_bytes()) for name in ("gvedf.csv", "ROI_CSV.zip")}
    for name in sorted(remaining & (onsets.keys() | roi.keys())):
        source = source_row(Path(name).stem, "sonoma/" + name[:15], "United States", "sonoma_minutes",
                            author="Matthew Clark, Leonardo Salas, Shrishail Baligar, Colin Quinn",
                            date=name[16:26], device="LG Android with external microphone",
                            deployment=name[:15], source=SONOMA, license=CC_BY, url=SONOMA_ZIP,
                            member=directory[name].filename, annotation_source=[
                                SONOMA_REFERENCE + "CNN_post-processing/data/gvData.RData",
                                SONOMA_REFERENCE + "CNN_melspec_and_inference/ROI_CSV.zip",
                            ], annotation_sha256=annotation_digests, onsets=onsets[name],
                            intervals=roi[name], alignment="five-second grid",
                            source_quality="Expert onsets and expert or volunteer-validated target ROIs")
        counts = Counter(e["species"] for e in source["onsets"] + source["intervals"])
        windows = []
        for start in range(0, 60, 5):
            end = start + 5
            selected = [e for e in roi[name] if e["start_s"] < end and e["end_s"] > start]
            focal, second, overlap = interval_pair(selected, start, end, counts=counts)
            second_bins = defaultdict(set)
            for event in onsets[name]:
                if start <= event["start_s"] < end:
                    second_bins[int(event["start_s"])].add(event["species"])
            truth = sorted(set(interval_truth(selected, start, end)).union(*second_bins.values()))
            same_second = [t for t, species in second_bins.items() if len(species) >= 2]
            pair_kind = "interval_overlap" if overlap else None
            if second is None and same_second:
                t = min(same_second, key=lambda t: rank(f"{name}/{t}"))
                second, focal = sorted(second_bins[t], key=lambda species: (counts[species], species))[:2]
                pair_kind = "onsets_same_second"
            row = record(source, f"@{start:03d}", start, end, False, truth, focal, second, overlap)
            if pair_kind:
                row["pair_kind"] = pair_kind
            windows.append(row)
        result.append((source, windows))
    return result


def acadia(work):
    archive_path = work / "east-DatasetACAD_Annotations.zip"
    cached(archive_path, EAST + "/files/DatasetACAD_Annotations.zip")
    metadata = work / "east-recording_metadata.csv"
    cached(metadata, EAST + "/files/recording_metadata.csv")
    species_path = work / "east-species.csv"
    cached(species_path, EAST + "/files/species.csv")
    species = {r["AOU_Code"]: r for r in rows(species_path)}
    directory = archive_directory(work, EAST_ZIP)
    recordings = defaultdict(list)
    result = []
    with zipfile.ZipFile(archive_path) as archive:
        annotations = {Path(filename).name: filename for filename in archive.namelist()}
        for r in rows(metadata):
            if (r["SubCollection_ID"] == "ACAD" and r["Recording_FileName"] in directory
                    and r["Annotation_FileName"] in annotations):
                recordings[r["SiteID"]].append(r)
        for site in sorted(recordings, key=rank)[:18]:
            r = min(recordings[site], key=lambda r: rank(r["Recording_FileName"]))
            filename = r["Recording_FileName"]
            archive_id = annotations[r["Annotation_FileName"]]
            minute = int(rank("minute/" + filename)[:10], 16) % 10
            start_s = minute * 60
            annotation = archive.read(archive_id)
            source = source_row(f"ACAD-{r['ItemID']}-m{minute}", "acadia/" + site, "United States", "acadia_aru",
                                author="Pooja Panwar, Wyatt J. Cummings, Sharon Martinson, David A. Lutz, "
                                       "Hannah ter Hofstede, Aaron Weed, Matthew P. Ayres, Laurel B. Symes",
                                date=r["Date"], site=site, device="Autonomous acoustic recorder",
                                source=EAST, url=EAST_ZIP, member=directory[filename].filename,
                                license=CC_BY, clip_start_s=start_s, clip_duration_s=60,
                                annotation_source=EAST + "/files/DatasetACAD_Annotations.zip",
                                annotation_member=archive_id, annotation_sha256=sha(annotation),
                                alignment="five-second grid relative to the extracted minute",
                                source_quality="Expert interval annotations of identified avian vocalizations")
            events, unknown = [], []
            for event in csv.DictReader(io.StringIO(annotation.decode("utf-8-sig"), newline=None), delimiter="\t"):
                low = float(event["Begin Time (s)"]) - start_s
                high = float(event["End Time (s)"]) - start_s
                if high <= 0 or low >= 60:
                    continue
                code = event["Species"]
                if code in species and species[code]["IsBird"] == "No":
                    continue
                item = dict(start_s=max(0, low), end_s=min(60, high), annotation_id=event["Selection"])
                if code not in species or species[code]["IsBird"] != "Yes":
                    unknown.append({**item, "code": code})
                else:
                    events.append({**item, "species": species[code]["Scientific_Name"]})
            source.update(events=events, unknown_events=unknown)
            counts = Counter(e["species"] for e in events)
            windows = []
            for start in range(0, 60, 5):
                selected = [e for e in events if e["start_s"] < start + 5 and e["end_s"] > start]
                exhaustive = not any(e["start_s"] < start + 5 and e["end_s"] > start for e in unknown)
                focal, second, overlap = interval_pair(selected, start, start + 5, counts=counts)
                row = record(source, f"@{start:03d}", start, start + 5, exhaustive,
                             interval_truth(selected, start, start + 5), focal, second, overlap)
                if overlap:
                    row["pair_kind"] = "interval_overlap"
                windows.append(row)
            result.append((source, windows))
    return result


PANEL_LIMITS = {
    "xc_italy": 32, "xc_annotations": 24, "xc_soundscapes": 24, "xc_intl": 32,
    "xc_italy_focal": 24, "ceb_phones": 24,
}
PANEL_DESCRIPTIONS = {
    "xc_italy": "Natural Italian smartphone files with provider focal and background positives. "
                 "Species present at some time in the file; timing, overlap, and completeness are unknown.",
    "xc_italy_focal": "Italian smartphone files with one provider focal positive and unknown background. "
                       "These files measure focal retention only.",
    "xc_intl": "Natural international smartphone files with provider focal and background positives. "
                "Timing, overlap, and completeness are unknown.",
    "xc_annotations": "Natural smartphone intervals on a disjoint five-second grid. The fixed pair has "
                      "an intersection of at least 100 ms within the window. Human ROI annotations are partial.",
    "xc_soundscapes": "Natural smartphone soundscapes with independent positive ROI labels. The pair has "
                      "an intersection of at least 100 ms inside a disjoint five-second window.",
    "ceb_phones": "Natural smartphone focal recordings from Xeno-canto annotated by CEB, including "
                  "background-to-background pairs. Timings are applied to the archived CEB FLAC. The fixed "
                  "pair has an intersection of at least 100 ms within its five-second window.",
    "sonoma_minutes": "Untouched deployments of previously represented LG Android equipment with external "
                      "microphones. Whole first minute in twelve five-second windows. Expert onsets and "
                      "validated intervals are positive references only; shared onset bins do not prove overlap.",
    "acadia_aru": "Supplementary non-phone group from Acadia National Park (Maine). One uniform hash-selected "
                  "minute per distinct site. All identified avian species are annotated in scope; windows with "
                  "an unknown or ambiguous event are excluded from exhaustive false-positive counts.",
}


def stage_tar_members(work, sources):
    names = {source["tar_member"] for source in sources if "tar_member" in source}
    if not names:
        return
    root = work / "ceb_members"
    root.mkdir(exist_ok=True)
    needed = {name for name in names if not (root / Path(name).name).exists()}
    if not needed:
        return
    archive_path = XC_CACHE / "verified-ceb.tar.gz"
    if not archive_path.exists():
        archive_path = work / "train_xenocanto.tar.gz"
        if not archive_path.exists():
            tmp = archive_path.with_suffix(".part")
            req = Request(CEB_TAR, headers={"User-Agent": "Faunavia Bird Audio Research/1.0"})
            with urlopen(req, timeout=90) as stream, tmp.open("wb") as target:
                while block := stream.read(1024**2):
                    target.write(block)
            tmp.replace(archive_path)
    with tarfile.open(archive_path, "r|gz") as archive:
        for member in archive:
            if member.name in needed and member.isfile():
                with archive.extractfile(member) as stream:
                    (root / Path(member.name).name).write_bytes(stream.read())
                needed.remove(member.name)
                if not needed:
                    break
    if needed:
        raise ValueError(f"{len(needed)} selected CEB archive members are missing")


def new_audio(work, source, directory, reserved_hashes):
    relative = Path(source["audio"])
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".wav":
        raise ValueError(f"Invalid holdout WAV path: {relative}")
    dest = work / "holdout" / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    if "sha256" in source and dest.exists() and sha(dest.read_bytes()) == source["sha256"]:
        return
    if "tar_member" in source:
        data = (work / "ceb_members" / Path(source["tar_member"]).name).read_bytes()
    elif "member" in source:
        data = member_data(source["url"], directory[Path(source["member"]).name])
    else:
        raw = work / "xc_media"
        raw.mkdir(exist_ok=True)
        data = cached(raw / source["id"], source["url"])
    original_hash = sha(data)
    if original_hash in reserved_hashes:
        raise ValueError(f"{source['id']} matches a historical audio digest")
    if source.get("original_sha256") and original_hash != source["original_sha256"]:
        raise ValueError(f"{source['id']} source digest mismatch")
    with sf.SoundFile(io.BytesIO(data)) as audio:
        if "clip_start_s" in source:
            audio.seek(round(source["clip_start_s"] * audio.samplerate))
            frames = audio.read(round(source["clip_duration_s"] * audio.samplerate), dtype="int16", always_2d=True)
            if len(frames) != round(source["clip_duration_s"] * audio.samplerate):
                raise ValueError(f"{source['id']} source clip is truncated")
        else:
            frames = audio.read(dtype="int16", always_2d=True)
        rate = audio.samplerate
        channels = audio.channels
    if not len(frames) or not frames.any():
        raise ValueError(f"{source['id']} contains no PCM audio")
    pcm_hash = sha(frames.astype("<i2", copy=False).tobytes())
    if pcm_hash in reserved_hashes:
        raise ValueError(f"{source['id']} matches historical PCM")
    tmp = dest.with_suffix(".part")
    sf.write(tmp, frames, rate, format="WAV", subtype="PCM_16")
    wav_hash = sha(tmp.read_bytes())
    if wav_hash in reserved_hashes:
        raise ValueError(f"{source['id']} matches a historical WAV")
    if source.get("sha256") and wav_hash != source["sha256"]:
        raise ValueError(f"{source['id']} generated WAV digest mismatch")
    tmp.replace(dest)
    source.update(original_sha256=original_hash, sha256=wav_hash, pcm_sha256=pcm_hash, frames=len(frames),
                  channels=channels, sample_rate=rate, duration_s=len(frames) / rate)


def xc_session(source):
    return source["group"], source["date"], source["site"].casefold()


def spread_xc(candidates, panel, selected):
    by_author = defaultdict(list)
    sessions = {xc_session(source) for source, _ in selected}
    existing_counts = Counter(source["group"] for source, _ in selected)
    for source, records in candidates:
        session = xc_session(source)
        if session in sessions:
            continue
        sessions.add(session)
        by_author[source["group"]].append((source, records))
    spread = list(selected)
    for position in range(3):
        for author, files in by_author.items():
            offset = position - existing_counts[author]
            if 0 <= offset < len(files):
                spread.append(files[offset])
    return spread[:PANEL_LIMITS[panel]]


def stage(work, panel, sonoma_cache, taxonomy_path, refresh=False):
    reserved = history()
    if panel == "sonoma_minutes":
        candidates = sonoma(work, sonoma_cache, reserved)
    elif panel == "acadia_aru":
        candidates = acadia(work)
    else:
        snapshot = work / (panel + "-prepared.json")
        if snapshot.exists() and not refresh:
            candidates = json.loads(snapshot.read_text(encoding="utf8"))
        else:
            birds = {r["scientific_name"] for r in rows(taxonomy_path) if r["category"] == "species"}
            catalogue = "xc_italy" if panel == "xc_italy_focal" else panel
            if panel == "ceb_phones":
                candidates = ceb_phones(work / panel, reserved, birds)
            else:
                candidates = candidate_groups(work / catalogue, reserved, birds, panel)
            snapshot.write_text(json.dumps(candidates, ensure_ascii=False), encoding="utf8")
        selected = []
        occupied = []
        for path in sorted([*work.glob("xc_*-staged.json"), *work.glob("ceb_phones-staged.json")]):
            prior = json.loads(path.read_text(encoding="utf8"))
            occupied.extend(source for source, _ in prior)
            if path.name == panel + "-staged.json":
                selected = prior
        ids = {source["id"] for source in occupied}
        sessions = {xc_session(source) for source in occupied}
        candidates = [item for item in candidates if item[0]["id"] not in ids and xc_session(item[0]) not in sessions]
        candidates = spread_xc(candidates, panel, selected)
        stage_tar_members(work, [source for source, _ in candidates])
    directory = archive_directory(work, candidates[0][0]["url"]) if candidates and "member" in candidates[0][0] else {}

    def download(item):
        source, records = item
        previously_frozen = "sha256" in source
        try:
            if panel == "xc_intl" and source["country"] == "Italy":
                return None
            new_audio(work, source, directory, reserved[2])
            for row in records:
                if row["scope"] == "file":
                    row["end_s"] = source["duration_s"]
                if not 0 <= row["start_s"] < row["end_s"] <= source["duration_s"] + 1e-6:
                    raise ValueError("Window falls outside of its audio")
        except (ValueError, sf.LibsndfileError, HTTPError) as exc:
            if panel not in PANEL_LIMITS or previously_frozen:
                raise
            print(f"{panel}: excluded one unavailable or invalid recording ({type(exc).__name__})", flush=True)
            return None
        return source, records

    with ThreadPoolExecutor(4) as executor:
        result = [item for item in executor.map(download, candidates) if item]
    path = work / (panel + "-staged.json")
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(f"{panel}: {len(result)} audio files, {len({s['group'] for s, _ in result})} groups, "
          f"{sum(len(records) for _, records in result)} labels verified", flush=True)


def verify(work, manifest):
    ids, authors, historical, deployments, _ = history()
    sources = {}
    source_hashes = set()
    source_pcm_hashes = set()
    source_ids, xc_sessions = set(), set()
    for source in manifest["sources"]:
        audio = source["audio"]
        if audio in sources or source["id"] in source_ids or Path(audio).is_absolute() or ".." in Path(audio).parts:
            raise ValueError(f"Invalid or duplicate audio path: {audio}")
        if source["id"].startswith("XC"):
            session = xc_session(source)
            if source["id"][2:] in ids or author_key(source["author"]) in authors or session in xc_sessions:
                raise ValueError(f"Duplicate session or historical recording or author: {source['id']}")
            xc_sessions.add(session)
        if source.get("deployment") in deployments:
            raise ValueError(f"Historical deployment: {source['id']}")
        if (source["original_sha256"] in historical or source["sha256"] in historical
                or source["pcm_sha256"] in historical or source["sha256"] in source_hashes
                or source["pcm_sha256"] in source_pcm_hashes):
            raise ValueError(f"Duplicated recording: {source['id']}")
        path = work / "holdout" / audio
        info = sf.info(path)
        if sha(path.read_bytes()) != source["sha256"] or (
            info.frames, info.samplerate, info.channels, info.format, info.subtype
        ) != (source["frames"], source["sample_rate"], source["channels"], "WAV", "PCM_16"):
            raise ValueError(f"WAV validation failed: {audio}")
        sources[audio] = source
        source_ids.add(source["id"])
        source_hashes.add(source["sha256"])
        source_pcm_hashes.add(source["pcm_sha256"])
    row_ids = set()
    for row in manifest["records"]:
        source = sources[row["audio"]]
        if row["id"] in row_ids or any(row[k] != source[k] for k in ("panel", "group", "country")):
            raise ValueError(f"Invalid or duplicate record: {row['id']}")
        if (not 0 <= row["start_s"] < row["end_s"] <= source["duration_s"] + 1e-6
                or any(row[k] is not None and row[k] not in row["truth"] for k in ("focal", "second"))
                or row["scope"] not in ("window", "file")
                or row["scope"] == "window" and row["end_s"] - row["start_s"] != 5):
            raise ValueError(f"Invalid labels or coordinates: {row['id']}")
        row_ids.add(row["id"])
    print("Verified", len(sources), "audio files and", len(row_ids), "evaluation records", flush=True)


def freeze(work, panels, audit_path):
    groups = []
    for panel in panels:
        path = work / (panel + "-staged.json")
        groups.extend(json.loads(path.read_text(encoding="utf8")))
    if not groups:
        raise ValueError("No audio to freeze")
    manifest = {
        "version": "head-holdout-v1",
        "role": "held-out evaluation only",
        "wav_encoding": "Native channel count and sample rate, PCM signed 16-bit. Acadia WAVs contain the selected minute.",
        "retrieved_on": "2026-12-01",
        "panels": {panel: PANEL_DESCRIPTIONS[panel] for panel in panels},
        "selection": {
            "alignment": "Every window occupies five seconds on a non-overlapping grid starting at t=0 of its WAV.",
            "overlap_pairs": "Prefer a documented provider focal species if it participates. Choose a pair by "
                             "the lower annotation count, then by the longer intersection within the window. "
                             "For pairs with no provider focal, the less frequently annotated species is second.",
            "file_pairs": "The provider focal and one background species fixed by SHA-256 rank, without using scores.",
            "limits": "The second role is an annotation-based target. Relative acoustic strength is unverified.",
        },
        "separation": {
            "historical_manifests": history()[-1],
            "policy": "Exclude matching XC IDs, previous XC authors, previous Sonoma deployments, and "
                      "exact raw or decoded hashes from existing manifests. Within XC, keep sessions separate. "
                      "Acadia uses distinct new sites and excludes MABI, which overlaps WABAD in source geography.",
            "limits": "Sonoma equipment recurs in new deployments. XC contributor identities can have aliases. "
                      "Only locally available decodable historical audio can be compared acoustically. "
                      "BirdNET pretraining membership cannot be confirmed for older files.",
        },
        "sources": [source for source, _ in groups],
        "records": [row for _, records in groups for row in records],
    }
    if audit_path is not None:
        audit = json.loads(audit_path.read_text(encoding="utf8"))
        if audit["confirmed_matches"] or audit["held_files"] != len(manifest["sources"]):
            raise ValueError("The acoustic duplicate audit does not match the final sources")
        manifest["separation"]["acoustic_screen"] = audit
    verify(work, manifest)
    temporary = MANIFEST.with_suffix(".part")
    temporary.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    temporary.replace(MANIFEST)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=DEFAULT_WORK)
    parser.add_argument("--sonoma-cache", type=Path, default=DEFAULT_WORK.parent / "faunavia-sonoma")
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_WORK.parent / "faunavia-bird-eval" / "taxonomy.csv")
    parser.add_argument("--audit", type=Path, help="Fold a completed acoustic duplicate screen into the manifest")
    parser.add_argument("--refresh", action="store_true", help="Refresh metadata selection while preserving staged audio")
    parser.add_argument("action", choices=("stage", "freeze", "fetch", "verify"))
    parser.add_argument("panels", nargs="*", choices=tuple(PANEL_DESCRIPTIONS))
    args = parser.parse_args()
    if args.action in ("stage", "freeze") and not args.panels:
        parser.error(f"{args.action} requires at least one panel")
    args.work.mkdir(parents=True, exist_ok=True)
    if args.action == "stage":
        for panel in args.panels:
            stage(args.work, panel, args.sonoma_cache, args.taxonomy, args.refresh)
    elif args.action == "freeze":
        freeze(args.work, args.panels, args.audit)
    else:
        manifest = json.loads(MANIFEST.read_text(encoding="utf8"))
        if args.action == "fetch":
            reserved = history()[2]
            stage_tar_members(args.work, manifest["sources"])
            directories = {url: archive_directory(args.work, url)
                           for url in {s["url"] for s in manifest["sources"] if "member" in s}}
            with ThreadPoolExecutor(4) as executor:
                list(executor.map(lambda source: new_audio(args.work, source, directories.get(source["url"], {}),
                                                          reserved), manifest["sources"]))
        verify(args.work, manifest)


if __name__ == "__main__":
    main()
