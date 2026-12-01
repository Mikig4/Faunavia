"""Find recordist-written timing annotations in worldwide mobile recordings."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

XC = "https://xeno-canto.org"
STAMP = re.compile(r"\b\d{1,2}:\d{2}\b|\b\d+(?:\.\d+)?\s*(?:seconds?|segundos?|secondes?)\b", re.I)


def plain(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def search_page(query, page, cache):
    params = urlencode(dict(query=query, dir=0, order="xc", pg=page))
    path = cache / (hashlib.sha256(params.encode()).hexdigest() + ".html")
    if not path.exists():
        for attempt in range(3):
            try:
                req = Request(XC + "/explore?" + params, headers={"User-Agent": "Faunavia-bioacoustics/1.0"})
                with urlopen(req, timeout=30) as response:
                    data = response.read()
                path.write_bytes(data)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
    return path


def candidates(path):
    for row in re.split(r"<tr\s", path.read_text(encoding="utf-8"))[1:]:
        row = row.partition("</tr>")[0]
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)
        if len(cells) < 12:
            continue
        remarks = re.search(r"<div class=['\"]remarks[^'\"]*['\"]>(.*?)</div>", cells[10], re.S)
        number = re.search(r"\bXC(\d{3,8})\b", cells[-1])
        if not (remarks and number):
            continue
        notes = plain(remarks[1])
        if STAMP.search(notes) and not re.search(r"Lifeplan project|Original time \(UTC\)|Xeno-canto data", notes, re.I):
            yield dict(id="XC"+number[1], focal=plain(cells[1]), author=plain(cells[3]),
                       country=plain(cells[6]), notes=notes, other_species="Other Species" in cells[10],
                       url=XC+"/"+number[1])


def main(work, previous, online):
    cache = work / "remark-pages"
    cache.mkdir(parents=True, exist_ok=True)
    pages = set(cache.glob("*.html"))
    for root in previous:
        pages.update(root.rglob("search-*.html"))
    if online:
        queries = [f"grp:soundscape {field}:{term}" for field in ("dvc","rmk") for term in
                   ("iphone","smartphone","android","samsung","pixel","phone","huawei","xiaomi")]
        queries += [f"grp:birds dvc:{term} rmk:{mark}" for term in ("iphone","phone","samsung","pixel","android")
                    for mark in ("seconds","starting","0:05","0:10","0:01","0:02")]
        def find(q):
            found = []
            for index in range(1,9):
                try:
                    path = search_page(q, index, cache)
                except OSError as err:
                    print(q, index, type(err).__name__, flush=True)
                    break
                found.append(path)
                if not re.search(rf"[&;]pg={index+1}(?:[&'\";]|$)", path.read_text(encoding="utf-8")):
                    break
            return found
        with ThreadPoolExecutor(max_workers=4) as executor:
            for found in executor.map(find, queries):
                pages.update(found)
    rows = {r["id"]:r for path in sorted(pages) for r in candidates(path)}
    (work / "remark-candidates.json").write_text(json.dumps(list(rows.values()),ensure_ascii=False,indent=2),encoding="utf-8")
    print(len(pages), "catalogue pages,", len(rows), "recordings with time-like remarks")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work",type=Path)
    cli.add_argument("previous",type=Path,nargs="*")
    cli.add_argument("--online",action="store_true")
    args = cli.parse_args()
    main(args.work,args.previous,args.online)
