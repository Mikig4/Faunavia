"""Download the pinned Earth Species Project Xeno-canto media index in resumable ranges."""

import argparse
import hashlib
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from corpus10k_xc import WORK


LENGTH = 1174503110
GENERATION = 1783102772636112
URL = ("https://storage.googleapis.com/esp-data-274503/xeno-canto/v0.1.0/raw/"
       f"all_20260622_v1.csv?generation={GENERATION}")
CHUNK_SIZE = 8 * 1024**2
USER_AGENT = "Faunavia Bird Audio Research/1.0"


def download_range(folder, start):
    end = min(start + CHUNK_SIZE, LENGTH) - 1
    name = folder / f"{start:012d}-{end:012d}.chunk"
    size = end - start + 1
    if name.is_file() and name.stat().st_size == size:
        return name

    request = Request(URL, headers={"Range": f"bytes={start}-{end}", "User-Agent": USER_AGENT})
    partial = name.with_suffix(".part")
    for delay in (0, 3, 10):
        time.sleep(delay)
        try:
            with urlopen(request, timeout=100) as response:
                if response.status != 206 or response.headers.get("Content-Range") != f"bytes {start}-{end}/{LENGTH}":
                    raise ValueError(f"Unexpected response for bytes {start}-{end}")
                with partial.open("wb") as target:
                    shutil.copyfileobj(response, target, 1024**2)
            if partial.stat().st_size != size:
                raise OSError(f"Incomplete transfer for bytes {start}-{end}")
            partial.replace(name)
            return name
        except (URLError, OSError):
            if delay == 10:
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=WORK / "esp-all-20260622.csv")
    parser.add_argument("--workers", type=int, default=8, choices=range(1, 17))
    args = parser.parse_args()
    output = args.output
    if output.is_file() and output.stat().st_size == LENGTH:
        print(f"Cached: {output}")
    else:
        folder = output.parent / f"esp-ranges-{GENERATION}"
        folder.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = [executor.submit(download_range, folder, start) for start in range(0, LENGTH, CHUNK_SIZE)]
            chunks = []
            for done in as_completed(futures):
                chunks.append(done.result())
                if len(chunks) % 8 == 0 or len(chunks) == len(futures):
                    print(f"{len(chunks)}/{len(futures)} ranges available", flush=True)
        partial = output.with_suffix(".assembling")
        with partial.open("wb") as merged:
            for chunk in sorted(chunks):
                with chunk.open("rb") as source:
                    shutil.copyfileobj(source, merged, 1024**2)
        if partial.stat().st_size != LENGTH:
            raise ValueError(f"Invalid index size for {partial}")
        partial.replace(output)
    with output.open("rb") as index:
        print(f"{hashlib.file_digest(index, 'sha256').hexdigest()}  {output}")


if __name__ == "__main__":
    main()
