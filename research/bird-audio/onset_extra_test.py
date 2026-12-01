"""Discover and stage new phone tests with timings written by human recordists."""

import argparse
import hashlib
import html
import json
import re
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from onset_remarks import plain, search_page

HERE = Path(__file__).resolve().parent
WORK = Path(tempfile.gettempdir()) / "faunavia-onset-v3"
RESULT = HERE / "onset_extra_test.json"
MARKS = HERE / "onset_extra_test.marks.json"
CLOCK = re.compile(r"\b\d{1,2}:\d{2}(?:[.,]\d+)?\b|\b\d+(?:[.,]\d+)?\s*"
                   r"(?:seconds?|segundos?|secondes?|sekunden?|sekundy|sekundzie|"
                   r"second[io]|sekunder|sec|s|秒|seg\.?)(?!\w)", re.I)
TECH_OR_CLOCK = re.compile(r"Lifeplan project|Original time \(UTC\)|Xeno-canto data", re.I)


def write(path, value):
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def normalized(value):
    import unicodedata
    return " ".join(re.sub(r"[^\w]+", " ", "".join(
        c for c in unicodedata.normalize("NFKD", value).casefold() if not unicodedata.combining(c)
    )).split())


def active_exclusions():
    ids, authors, accounts = set(), set(), set()
    for path in sorted(HERE.glob("onset*.json")):
        if path.name.startswith("onset_extra_test"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        for source in data.get("sources", []):
            if not isinstance(source, dict):
                continue
            number = str(source.get("id", source.get("source_id", ""))).removeprefix("XC")
            if number.isdigit():
                ids.add(number)
            for name in (source.get("author"), source.get("recordist"), source.get("group")):
                if isinstance(name, str) and name:
                    authors.add(normalized(name.removeprefix("xc/")))
            account = (source.get("author_page") or "").rstrip("/").split("/")[-1].upper()
            if account:
                accounts.add(account)
        if path.name == "onset_reviewed_marks.json":
            ids.update(data.get("recordings", {}))
    return ids, authors, accounts


def timed_rows(path):
    text = path.read_text(encoding="utf-8")
    for chunk in re.split(r"<tr\s", text)[1:]:
        chunk = chunk.partition("</tr>")[0]
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", chunk, re.S)
        if len(cells) < 12:
            continue
        remarks = re.search(r"<div class=['\"]remarks[^'\"]*['\"]>(.*?)</div>", cells[10], re.S)
        number = re.search(r"\bXC(\d{3,8})\b", cells[-1])
        if not remarks or not number:
            continue
        notes = plain(remarks[1])
        if not CLOCK.search(notes) or TECH_OR_CLOCK.search(notes):
            continue
        yield dict(id=number[1], focal=plain(cells[1]), author=plain(cells[3]),
                   country=plain(cells[6]), notes=notes, background="Other Species" in cells[10])


def query_specs():
    phrases = (
        "background at", "starts at", "begins at", "after 0:", "at 00:", "at 0:",
        "from 0:", "0:00", "in the background", "second bird", "overlap", "seconds",
    )
    phone_terms = ("motorola", "huawei", "nokia", "oppo", "redmi", "realme", "galaxy",
                   "samsung", "pixel", "smartphone", "iphone", "mobile phone")
    for term in phone_terms:
        for phrase in phrases:
            yield f'grp:birds dvc:"{term}" rmk:"{phrase}"', 8
    translated = (
        "im hintergrund", "sekunden", "ab 0:", "bei 0:", "de fondo", "al fondo", "segundos",
        "ao fundo", "aos 0:", "en arrière-plan", "à 0:", "secondes", "in sottofondo", "al secondo",
        "in de achtergrond", "op 0:", "w tle", "od 0:", "sekundzie", "на фоне", "背景", "秒",
    )
    for phrase in translated:
        for term in ("iphone", "samsung", "android", "smartphone", "phone"):
            yield f'grp:birds dvc:"{term}" rmk:"{phrase}"', 6
    for phrase in ("recorded with my phone", "recorded with my iphone", "recorded with my mobile",
                   "gravado com celular", "grabado con celular", "registrato con cellulare"):
        yield f'grp:birds rmk:"{phrase}"', 12
    for term in phone_terms:
        yield f'grp:soundscape dvc:"{term}"', 16
    for field, terms in (
        ("dvc", ("iphone", "samsung", "pixel", "motorola", "huawei", "nokia", "smartphone", "xiaomi")),
        ("mic", ("iphone", "pixel", "phone", "samsung", "smartphone")),
    ):
        for term in terms:
            for phrase in ("0:08", "0:15", "0:20", "0:30", "0:40", "1:00", " heard at", "same time", "call at"):
                yield f'grp:birds {field}:"{term}" rmk:"{phrase}"', 6
    for term in ("arbimon", "lg", "moto", "cell phone", "cellular", "android", "mobile", "handy", "celular"):
        yield f'grp:soundscape dvc:"{term}"', 6


def discover(work, workers):
    target = work / "extra-test"
    cache = target / "pages"
    cache.mkdir(parents=True, exist_ok=True)
    ids, names, _ = active_exclusions()
    checks = Counter()
    selected = {}

    def consume(row, query):
        if row["id"] in ids or normalized(row["author"]) in names:
            return
        current = selected.setdefault(row["id"], {**row, "queries": []})
        if query not in current["queries"]:
            current["queries"].append(query)

    for root in (work / "xc" / "search", work / "remark-pages",
                 work / "supplemental-remark-pages", work.parent / "faunavia-head-v2"):
        for path in root.rglob("*.html") if root.exists() else ():
            if root.name == "faunavia-head-v2" and not path.name.startswith("search-"):
                continue
            for row in timed_rows(path):
                consume(row, "cached catalogue")
            checks["cached_pages"] += 1
    write(target / "screened.json", {"checks": checks, "candidates": list(selected.values())})

    def query(spec):
        text, pages = spec
        hits = []
        for number in range(1, pages + 1):
            try:
                path = search_page(text, number, cache)
            except OSError:
                return text, hits, number - 1, "failed"
            hits.extend(timed_rows(path))
            if not re.search(rf"[&;]pg={number+1}(?:[&'\";]|$)", path.read_text(encoding="utf-8")):
                return text, hits, number, "complete"
        return text, hits, number, "capped"

    with ThreadPoolExecutor(workers) as executor:
        for index, future in enumerate(as_completed([executor.submit(query, q) for q in query_specs()]), start=1):
            text, hits, pages, state = future.result()
            checks[state] += 1
            checks["online_pages"] += pages
            for row in hits:
                consume(row, text)
            if index % 20 == 0:
                print(index, "online queries", len(selected), "timed candidates", checks, flush=True)
                write(target / "screened.json", {"checks": checks, "candidates": list(selected.values())})
    write(target / "screened.json", {"checks": checks, "candidates": list(selected.values())})
    print("discovery complete", len(selected), checks, flush=True)


def original_wav_metadata(page, number, x):
    """Keep the original bytes for licensed WAV releases that prohibit adaptations."""
    data = page.read_bytes()
    doc = x.BeautifulSoup(data, "html.parser")
    field = {}
    for row in doc.select("table.key-value tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) == 2:
            field[cells[0].get_text(" ", strip=True)] = cells[1]

    def value(key):
        return field[key].get_text(" ", strip=True) if key in field else ""

    media = doc.select_one('meta[itemprop="contentURL"][content]')
    tagged = doc.select_one('h1 .sci-name')
    license_tag = doc.select_one('a[href*="creativecommons.org/licenses/"]')
    url = media["content"] if media else ""
    license_url = license_tag["href"] if license_tag else ""
    device = value("Device")
    if not (url.startswith(x.xc.XC + "/") and url.lower().endswith(".wav")
            and "/licenses/by-nc-nd/" in license_url and x.PHONE.search(device)
            and value("Playback used?").lower() != "yes"
            and value("Method") in ("", "field recording")):
        raise ValueError("original WAV or documented natural field provenance missing")
    author = value("Recordist")
    account = field["Recordist"].select_one("a[href]")
    return dict(
        id="XC" + number, number=number, source=x.xc.XC + "/" + number, url=url, author=author,
        author_page=account["href"] if account else None, group="xc/" + x.key(author),
        country=value("Country"), date=value("Date"), time=value("Time"), uploaded=value("Uploaded"),
        site=value("Location"), license=license_url, device=device, device_key=x.device_key(device),
        device_evidence="technical_details_device", microphone=value("Microphone"),
        known_duration_s=float(value("Length").split()[0]),
        focal=x.binomial(tagged.get_text(" ", strip=True)) if tagged else "",
        metadata_sha256=hashlib.sha256(data).hexdigest(),
    )


def build(work, marks, output):
    import numpy as np
    import soundfile as sf
    import onset_xc_acquire as x

    records = json.loads(marks.read_text(encoding="utf-8"))
    if not records:
        raise ValueError("No reviewed extra tests were supplied")
    ids, authors, accounts = active_exclusions()
    history = x.history()
    ids.update(history["ids"])
    authors.update(history["authors"])
    accounts.update(history["accounts"])
    birds = x.bird_names()
    target = work / "extra-test"
    for part in ("catalogue", "media", "audio"):
        (target / part).mkdir(parents=True, exist_ok=True)
    seen = set(history["hashes"])
    sources = []
    rejected = {}
    for number, marks in records.items():
        existing = work / "xc" / "catalogue" / (number + "-detail.html")
        page = target / "catalogue" / existing.name
        if existing.exists() and not page.exists():
            page.write_bytes(existing.read_bytes())
        try:
            source, problem = x.details(target, number, birds)
            if problem == "media_or_license" and marks.get("preserve_original_wav"):
                source, problem = original_wav_metadata(page, number, x), None
            if problem:
                raise ValueError(problem)
            author = normalized(source["author"])
            account = x.author_account(source)
            if number in ids or author in authors or account in accounts:
                raise ValueError("historical or already reserved recording or author")
            assert source["focal"] in (marks["focal"], marks["second"], "")
            notes = page.read_text(encoding="utf-8")
            notes = html.unescape(notes.partition("Remarks from the Recordist</h2>")[2].split("<h2>", 1)[0])
            normalized_page = normalized(plain(notes))
            assert normalized(marks["citation_excerpt"]) in normalized_page
            assert marks["focal"] != marks["second"] and marks["second"] in birds and marks["focal"] in birds
            raw = x.xc.cached(target / "media" / source["id"], source["url"])
            raw_digest = hashlib.sha256(raw).hexdigest()
            with sf.SoundFile(target / "media" / source["id"]) as audio:
                pcm = audio.read(dtype="int16", always_2d=True)
                sample_rate = audio.samplerate
            duration = len(pcm) / sample_rate
            if abs(duration - source["known_duration_s"]) > max(0.35, 0.02 * duration) or not np.any(pcm):
                raise ValueError("audio extent disagrees with catalogue or has no signal")
            assert 0 <= marks["anchor_s"] < duration
            for event in marks["events"]:
                assert 0 <= event["start_s"] < duration and (
                    event["end_s"] is None or event["start_s"] < event["end_s"] <= duration
                )
            pcm_digest = hashlib.sha256(pcm.astype("<i2", copy=False).tobytes()).hexdigest()
            dest = target / "audio" / (source["id"] + ".wav")
            if marks.get("preserve_original_wav"):
                dest.write_bytes(raw)
            else:
                sf.write(dest, pcm, sample_rate, subtype="PCM_16")
            digest = hashlib.sha256(dest.read_bytes()).hexdigest()
            if {digest, raw_digest, pcm_digest} & seen:
                raise ValueError("historical or tranche audio digest match")
            seen.update((digest, raw_digest, pcm_digest))
            ids.add(number)
            authors.add(author)
            if account:
                accounts.add(account)
            sources.append({
                **source, **marks, "split": "test", "audio": dest.relative_to(work).as_posix(),
                "catalogue_focal": source["focal"],
                "sha256": digest, "original_sha256": raw_digest, "pcm_sha256": pcm_digest,
                "page_sha256": source["metadata_sha256"], "duration_s": duration,
                "sample_rate": sample_rate, "channels": pcm.shape[1], "use_for_fit": False,
            })
        except (ValueError, AssertionError, OSError, sf.LibsndfileError) as error:
            rejected[number] = str(error) or "reviewed facts do not match page or audio"
    write(output, {"schema_version": 1, "role": "positive-only additional held-out phone recordings",
                   "sources": sources, "rejected": rejected})
    print(f"{len(sources)} WAV verified", rejected, flush=True)


def verify(work, output):
    import soundfile as sf
    import onset_xc_acquire as x

    manifest = json.loads(output.read_text(encoding="utf-8"))
    ids, authors, accounts = active_exclusions()
    history = x.history()
    ids.update(history["ids"])
    authors.update(history["authors"])
    accounts.update(history["accounts"])
    digests = set(history["hashes"])
    for source in manifest["sources"]:
        number = source["id"].removeprefix("XC")
        author = normalized(source["author"])
        account = x.author_account(source)
        assert number not in ids and author not in authors and account not in accounts, source["id"]
        ids.add(number)
        authors.add(author)
        if account:
            accounts.add(account)
        path = work / source["audio"]
        assert path.is_file() and source["split"] == "test" and not source["use_for_fit"], source["id"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"], source["id"]
        identities = {source[k] for k in ("sha256", "original_sha256", "pcm_sha256")}
        assert not identities.intersection(digests), source["id"]
        digests |= identities
        info = sf.info(path)
        assert info.duration == source["duration_s"] and info.channels == source["channels"], source["id"]
        assert info.samplerate == source["sample_rate"], source["id"]
        assert any(e["species"] == source["second"] and e["start_s"] == source["anchor_s"]
                   for e in source["events"]), source["id"]
        if source.get("preserve_original_wav"):
            assert source["original_sha256"] == source["sha256"], source["id"]
    print(f"{len(manifest['sources'])} independent and hash-matching held-out WAVs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("discover", "build", "verify"))
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--marks", type=Path, default=MARKS)
    parser.add_argument("--output", type=Path, default=RESULT)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.command == "discover":
        discover(args.work, args.workers)
    elif args.command == "build":
        build(args.work, args.marks, args.output)
    else:
        verify(args.work, args.output)


if __name__ == "__main__":
    main()
