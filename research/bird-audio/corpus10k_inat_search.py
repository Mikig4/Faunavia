"""Find research-grade iNaturalist bird sounds with possible phone recorder evidence."""

import argparse
import concurrent.futures
import gzip
import hashlib
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path


API = "https://api.inaturalist.org/v2/observations"
USER_AGENT = "Faunavia Bird Audio Research/1.0"
LICENSES = frozenset({"cc0", "cc-by", "cc-by-nc", "cc-by-sa", "cc-by-nd", "cc-by-nc-sa", "cc-by-nc-nd"})
TERMS = (
    "iPhone", "smartphone", "phone", "Android", "Samsung", "Google Pixel", "Galaxy", "cellphone",
    "cell phone", "mobile phone", "cellular phone", "voice memo", "iOS", "mobile recording",
    "celular", "teléfono", "telefono", "móvil", "movil", "telefone", "telemóvel", "cel",
    "cellulare", "telefonino", "téléphone", "téléphone portable", "portable", "telephone", "téléphone mobile",
    "Handy", "Mobiltelefon", "Mobilfunktelefon", "telefoon", "mobieltje", "telefon", "mobiltelefon",
    "komórka", "telefonem", "puhelin", "телефон", "смартфон", "телефоном", "смартфоном",
    "携帯電話", "スマホ", "スマートフォン", "手機", "手机", "智能手机", "핸드폰", "휴대폰", "스마트폰",
    "هاتف", "الجوال", "الهاتف", "โทรศัพท์", "ponsel", "handphone", "cep telefonu", "τηλέφωνο", "telefón",
    "โทรศัพท", "телефона", "mobil", "mobiiltelefon", "मोबाइल", "मोबाईल", "Huawei", "Xiaomi", "Redmi",
    "OnePlus", "Motorola", "Realme", "Nokia", "Essential Phone", "Fairphone", "Oppo", "Sony Xperia",
    "Pixel", "smart phone", "mobile", "voice recorder", "GSM", "cellular", "telefone celular", "telemovel",
)
FIELDS = (
    "id,description,observed_on,quality_grade,community_taxon_id,user.login,"
    "taxon.id,taxon.name,taxon.rank,taxon.iconic_taxon_name,"
    "sounds.id,sounds.attribution,sounds.license_code,sounds.file_url"
)
PAGE_SIZE = 200
LOCK = threading.Lock()
NEXT_REQUEST = 0.0


def rate_limit():
    global NEXT_REQUEST
    with LOCK:
        time.sleep(max(0, NEXT_REQUEST - time.monotonic()))
        NEXT_REQUEST = time.monotonic() + 2.0


def fetch(params):
    url = f"{API}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(4):
        rate_limit()
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if attempt == 3 or error.code not in {429, 500, 502, 503, 504}:
                raise
            wait = error.headers.get("Retry-After", "")
            if error.code == 429:
                defer_requests(max(60, int(wait) if wait.isdecimal() else 0))
            else:
                time.sleep(2**attempt)
        except (OSError, ValueError):
            if attempt == 3:
                raise
            time.sleep(2**attempt)


def defer_requests(seconds):
    global NEXT_REQUEST
    with LOCK:
        NEXT_REQUEST = max(NEXT_REQUEST, time.monotonic() + seconds)


def search(cache, term):
    key = hashlib.sha256(term.encode()).hexdigest()[:16]
    params = {
        "taxon_id": 3, "quality_grade": "research", "sounds": "true", "sound_license": ",".join(sorted(LICENSES)),
        "search_on": "description", "q": term, "fields": FIELDS, "order_by": "id", "order": "asc", "per_page": PAGE_SIZE,
    }
    cursor = 0
    found = []
    total = None
    while True:
        page = cache / f"{key}-{cursor}.json.gz"
        if page.is_file():
            result = json.loads(gzip.decompress(page.read_bytes()))
        else:
            result = fetch({**params, **({"id_above": cursor} if cursor else {})})
            staged = page.with_suffix(".writing")
            staged.write_bytes(gzip.compress(json.dumps(result, ensure_ascii=False).encode(), mtime=0))
            staged.replace(page)
        if total is None:
            total = result["total_results"]
        batch = result["results"]
        ids = [row["id"] for row in batch]
        if ids and (ids[0] <= cursor or ids != sorted(set(ids))):
            raise ValueError(f"Unstable iNaturalist pagination for {term!r}")
        found.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
        cursor = ids[-1]
    return term, total, found


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".writing")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--term", action="append", help="Run only the specified search terms")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.workers <= 3:
        parser.error("--workers must be between 1 and 3")
    cache = args.output / "pages"
    cache.mkdir(parents=True, exist_ok=True)
    terms = tuple(dict.fromkeys(args.term or TERMS))
    observations = {}
    matched = {}
    counts = {}
    errors = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(search, cache, term): term for term in terms}
        for future in concurrent.futures.as_completed(futures):
            term = futures[future]
            try:
                _, total, found = future.result()
            except (OSError, ValueError) as error:
                errors[term] = str(error)
                print(f"Failed {term!r}: {error}", flush=True)
                continue
            counts[term] = {"reported_matches": total, "retrieved": len(found)}
            print(f"{term!r}: {len(found)} retrieved, {total} reported", flush=True)
            for record in found:
                observation_id = record["id"]
                sounds = record.get("sounds") or []
                if record.get("quality_grade") != "research" or (record.get("taxon") or {}).get("iconic_taxon_name") != "Aves":
                    continue
                if not any(sound.get("license_code") in LICENSES for sound in sounds):
                    continue
                observations[observation_id] = record
                matched.setdefault(observation_id, set()).add(term)
            write_json(args.output / "observations.json", [
                {**observations[i], "matched_terms": sorted(matched[i])} for i in sorted(observations, reverse=True)
            ])
            write_json(args.output / "counts.json", {
                "queries": counts, "errors": errors, "observations": len(observations),
                "sound_license_counts": dict(Counter(
                    sound["license_code"] for record in observations.values() for sound in record["sounds"]
                    if sound.get("license_code") in LICENSES
                )),
            })
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
