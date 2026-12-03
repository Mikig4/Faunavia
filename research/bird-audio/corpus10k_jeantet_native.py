"""Resume and verify byte ranges from the original Jeantet media ZIP."""

import argparse
import http.client
import json
import os
from pathlib import Path
import struct
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import zipfile
import zlib

from corpus10k_jeantet import ARCHIVE_SIZE, SOURCE, ArchiveSuffix, atomic_write, digest, prepare


URL = "https://zenodo.org/api/records/7828148/files/Audio.zip/content"
ARCHIVE_MD5 = "17260b6dbffb367dfaf57d609089cf75"
ZIP_HEADER = struct.Struct("<4s5H3I2H")


def fetch_chunk(target, origin, current, stop, deadline):
    start = max(origin, current - 8192)
    request = Request(URL, headers={"Range": f"bytes={start}-{stop}",
                                    "Accept-Encoding": "identity",
                                    "User-Agent": "Faunavia Jeantet research collection"})
    with urlopen(request, timeout=30) as response:
        if response.status != 206 or response.headers.get("Content-Range") != (
                f"bytes {start}-{stop}/{ARCHIVE_SIZE}"):
            raise ValueError("Unexpected byte range from the original ZIP")
        if response.headers.get("Content-Length") != str(stop - start + 1):
            raise ValueError("Unexpected byte range length from the original ZIP")
        if current > start:
            with target.open("rb") as stream:
                stream.seek(start - origin)
                expected = stream.read(current - start)
            overlap = response.read(current - start)
            if len(overlap) != len(expected):
                raise OSError("Truncated overlap from the original ZIP")
            if overlap != expected:
                raise ValueError("Original ZIP overlap does not match the saved bytes")
        with target.open("ab") as stream:
            if stream.tell() != current - origin:
                raise ValueError("The part changed during the request")
            remaining = stop - current + 1
            while remaining and monotonic() < deadline:
                block = response.read1(min(65536, remaining))
                if not block:
                    break
                stream.write(block)
                remaining -= len(block)


def fetch(target, origin, mib, budget):
    current = origin + (target.stat().st_size if target.exists() else 0)
    stop = min(ARCHIVE_SIZE, current + mib * 1024**2) - 1
    begin = monotonic()
    deadline = begin + budget
    empty_attempts = 0
    while current <= stop and monotonic() < deadline:
        pause = 5
        try:
            fetch_chunk(target, origin, current, stop, deadline)
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504}:
                raise
            delay = error.headers.get("Retry-After", "")
            pause = max(pause, int(delay) if delay.isdigit() else 60)
        except (URLError, OSError, http.client.HTTPException):
            pass
        reached = origin + (target.stat().st_size if target.exists() else 0)
        elapsed = monotonic() - begin
        print(json.dumps({"origin": origin, "from": current, "through_exclusive": reached,
                          "elapsed_s": round(elapsed, 2), "bytes_added": reached - current}), flush=True)
        empty_attempts = empty_attempts + 1 if current == reached else 0
        current = reached
        if current > stop or empty_attempts >= 3 or monotonic() + pause >= deadline:
            break
        sleep(pause)
    if origin == 0 and current == ARCHIVE_SIZE and digest(target, "md5") != ARCHIVE_MD5:
        raise ValueError("The assembled ZIP differs from the published checksum")


def complete_member(stream, origin, limit, entry):
    if entry.header_offset < origin or entry.header_offset + ZIP_HEADER.size > limit:
        return None
    stream.seek(entry.header_offset - origin)
    fields = ZIP_HEADER.unpack(stream.read(ZIP_HEADER.size))
    if fields[0] != b"PK\x03\x04" or fields[3] != entry.compress_type:
        raise ValueError("The local ZIP header differs from the published directory")
    start = entry.header_offset + ZIP_HEADER.size + fields[-2] + fields[-1]
    if start + entry.compress_size > limit:
        return None
    stream.seek(start - origin)
    compressed = stream.read(entry.compress_size)
    if entry.compress_type == zipfile.ZIP_DEFLATED:
        raw = zlib.decompress(compressed, -15)
    elif entry.compress_type == zipfile.ZIP_STORED:
        raw = compressed
    else:
        raise ValueError("Unexpected compression in the author's archive")
    if len(raw) != entry.file_size or (zlib.crc32(raw) & 0xFFFFFFFF) != entry.CRC:
        raise ValueError("Original audio size or CRC differs from the published directory")
    return raw


def extract(root, work, corpus):
    from corpus10k_audio import inspect_audio

    plan = prepare(work, corpus)
    by_member = {r["author_audio_member"]: r for r in plan if not r["duplicate_class"]}
    tail = (work / "jeantet-audio-tail.bin").read_bytes()
    with zipfile.ZipFile(ArchiveSuffix(tail)) as directory:
        entries = [e for e in directory.infolist() if e.filename in by_member]
    fetched = 0
    for path in sorted((root / "fonti").glob("Audio.range-*.zip.part")):
        origin = int(path.name.split("-")[-1].split(".")[0])
        limit = origin + path.stat().st_size
        with path.open("rb") as stream:
            for entry in entries:
                row = by_member[entry.filename]
                identifier = row["id"]
                receipt = root / "receipts-native" / f"{identifier}.json"
                if receipt.exists():
                    continue
                raw = complete_member(stream, origin, limit, entry)
                if raw is None:
                    continue
                ext = Path(entry.filename).suffix.lower()
                path_audio = root / "audio-originale" / (identifier + ext)
                stage = path_audio.with_name(path_audio.stem + ".part" + ext)
                stage.write_bytes(raw)
                try:
                    try:
                        geometry = inspect_audio(stage, None)
                    except (ValueError, RuntimeError) as error:
                        print(json.dumps({"id": identifier, "native_decode_error": str(error)}), flush=True)
                        continue
                    proof = {f"native_{key}": val for key, val in geometry.items()}
                    proof.update(native_audio=path_audio.relative_to(root).as_posix(),
                                 native_sha256=digest(stage), native_media_format=ext[1:],
                                 native_verified=True, native_bytes=len(raw),
                                 native_source_url=SOURCE)
                    os.replace(stage, path_audio)
                    atomic_write(receipt, json.dumps(proof).encode())
                    fetched += 1
                finally:
                    stage.unlink(missing_ok=True)
    print(f"{fetched} additional author-release originals verified", flush=True)


def main():
    corpus = Path(os.environ["LOCALAPPDATA"]) / "Faunavia/datasets/uccelli-10k"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "extract"])
    parser.add_argument("--origin", type=int, default=0)
    parser.add_argument("--mib", type=int, default=16)
    parser.add_argument("--budget-seconds", type=int, default=300)
    args = parser.parse_args()
    if not 0 <= args.origin < ARCHIVE_SIZE or min(args.mib, args.budget_seconds) <= 0:
        parser.error("Use a nonnegative archive offset and positive transfer limits")
    root = corpus / "ambientali/jeantet"
    work = root / "fonti"
    for path in (work, root / "audio-originale", root / "receipts-native"):
        path.mkdir(parents=True, exist_ok=True)
    if args.command == "fetch":
        fetch(work / f"Audio.range-{args.origin}.zip.part", args.origin, args.mib, args.budget_seconds)
    else:
        extract(root, work, corpus)


if __name__ == "__main__":
    main()
