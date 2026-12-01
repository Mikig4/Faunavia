"""Reproduce the UK smartphone panel annotated as bird-absent, without model inference."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen
import wave
import zipfile
import zlib

ARCHIVE = "https://archive.org/download/warblrb10k_public/warblrb10k_public_wav.zip"
LABELS = "https://ndownloader.figshare.com/files/10853306"
LABEL_SHA = "e43a5542f85275c38b9850d624248d3d3042b9444f31faa19ae3104527331244"
SIZE = 4931169687
COUNT = 360
TAIL = 2 ** 21


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


class DirectoryTail(io.BytesIO):
    """Expose the downloaded end of a ZIP64 file at its original logical offsets."""

    def tell(self):
        return super().tell() + SIZE - TAIL

    def seek(self, offset, whence=0):
        if whence == os.SEEK_SET:
            offset -= SIZE - TAIL
        super().seek(offset, whence)
        return self.tell()


def fetch(url, byte_range=None):
    headers = {"User-Agent": "Faunavia Bird Audio Research/1.0"}
    if byte_range:
        start, end = byte_range
        url += f"?faunavia_range={start}-{end}"
        headers["Range"] = f"bytes={start}-{end}"
    for attempt in range(5):
        try:
            with urlopen(Request(url, headers=headers), timeout=70) as stream:
                if byte_range and stream.headers.get("Content-Range") != f"bytes {start}-{end}/{SIZE}":
                    raise OSError("Requested ZIP interval was not returned")
                return stream.read()
        except OSError:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def download_panel(cache, source, output):
    cache.mkdir(parents=True, exist_ok=True)
    labels = cache / "warblr-labels.csv"
    if not labels.is_file():
        labels.write_bytes(fetch(LABELS))
    if digest(labels.read_bytes()) != LABEL_SHA:
        raise ValueError("Unexpected Warblr label table")
    with labels.open(encoding="utf-8-sig", newline="") as stream:
        absent = [r["itemid"] for r in csv.DictReader(stream) if r["hasbird"] == "0"]
    chosen = sorted(absent, key=lambda x: digest(f"faunavia-head-v1/uk-negative/{x}".encode()))[:COUNT]
    directory = cache / "warblr-central.zip"
    if not directory.is_file():
        directory.write_bytes(fetch(source, (SIZE - TAIL, SIZE - 1)))
    with zipfile.ZipFile(DirectoryTail(directory.read_bytes())) as archive:
        members = {Path(m.filename).stem: m for m in archive.infolist() if m.filename.endswith(".wav")}
    audio_root = cache / "holdout" / "warblr"
    audio_root.mkdir(parents=True, exist_ok=True)

    def get_one(identifier):
        member = members[identifier]
        path = audio_root / f"{identifier}.wav"
        pcm = path.read_bytes() if path.exists() else b""
        if len(pcm) != member.file_size or zlib.crc32(pcm) != member.CRC:
            start = member.header_offset
            raw = fetch(source, (start, min(SIZE - 1, start + member.compress_size + 4095)))
            if raw[:4] != b"PK\x03\x04":
                raise OSError("Unexpected ZIP header")
            name_len, extra_len = struct.unpack_from("<HH", raw, 26)
            offset = 30 + name_len + extra_len
            payload = raw[offset:offset + member.compress_size]
            pcm = zlib.decompress(payload, -15) if member.compress_type == zipfile.ZIP_DEFLATED else payload
            if len(pcm) != member.file_size or zlib.crc32(pcm) != member.CRC:
                raise OSError("ZIP member failed the CRC check")
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(pcm)
            os.replace(tmp, path)
        with wave.open(io.BytesIO(pcm)) as wav:
            end = wav.getnframes() / wav.getframerate()
        return dict(id=identifier, group=identifier, scope="file", country="United Kingdom",
                    panel="Warblr-negative", audio=f"warblr/{path.name}", start_s=0, end_s=end,
                    focal=None, second=None, truth=[], exhaustive=True, sha256=digest(pcm))

    with ThreadPoolExecutor(max_workers=8) as pool:
        recordings = list(pool.map(get_one, chosen))
    if len({r["sha256"] for r in recordings}) != COUNT:
        raise ValueError("Unexpected duplicate audio in deterministic sample")
    metadata = dict(audio=ARCHIVE, labels=LABELS, labels_sha256=LABEL_SHA,
                    archive_md5="7b6b63ac88268f2bbe533435dbc03a77", license="CC BY 4.0",
                    attribution="Warblr / Bird Audio Detection challenge, Dan Stowell et al.",
                    documentation="https://dcase.community/challenge2018/task-bird-audio-detection",
                    sample="First 360 bird-absent IDs in ascending seeded SHA-256 order",
                    eligible_absent=len(absent), recordings=recordings)
    output.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(recordings)} clips, {sum(r['end_s'] for r in recordings)/60:.2f} minutes", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", default=ARCHIVE, help="ZIP URL, including an Archive.org mirror")
    args = parser.parse_args()
    download_panel(args.cache, args.source, args.output)
