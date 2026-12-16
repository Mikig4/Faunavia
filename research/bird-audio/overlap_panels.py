"""Local three-second panels for BirdNET. No downloads or model-dependent selection."""
from collections import defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

import soundfile as sf
from scipy.signal import resample_poly


HERE = Path(__file__).resolve().parent
RATE = 44_100
N = 3 * RATE


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _audio(data, row, at=None):
    """Match build 47's mono conversion and onset centering. Read all negative clips."""
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError(f"Unverified input {row['id']}")
    with sf.SoundFile(io.BytesIO(data)) as source:
        rate = source.samplerate
        offset, count = 0, -1
        if at is not None and source.format in {"FLAC", "WAV"} and source.frames > 10 * rate:
            # Some field files run for ten minutes. Whole-second offsets align the
            # resampling phase. Keep over one second of filter support on both sides.
            offset = min(int(at), source.frames // rate) - 5
            offset = max(0, offset)
            source.seek(offset * rate)
            count = 10 * rate
        mono = source.read(count, dtype="float32", always_2d=True).mean(axis=1)
    if rate != RATE:
        mono = resample_poly(mono, RATE, rate)
    if at is None:
        return 0, mono
    start = min(len(mono) - N, max(0, round((at - 1.5) * RATE) - offset * RATE))
    return start + offset * RATE, mono[max(0, start):max(0, start) + N].copy()


def _natural(rows, root, labels, used, ceb, grid):
    with ZipFile(root / ("ambientali/ceb.zip" if ceb else "supplementi.zip")) as archive:
        for row in rows:
            if (row["file"] == "ambientali/ceb.zip") != ceb:
                continue
            first, second = row["first_species"], row["second_species"]
            if row["overlaps_first_at_entry_100ms"] != "True" or first == second:
                continue
            if first not in labels or second not in labels:
                continue
            if not ceb and row["unresolved_intervals_before_or_at_entry"] != "0":
                continue
            group = row["original_group"]
            if not group or group in used or row["id"] in used:
                continue
            if row["member"]:
                if row["file"] != ("ambientali/ceb.zip" if ceb else "supplementi.zip"):
                    raise ValueError(f"Unexpected archive for {row['id']}")
                data = archive.read(row["member"])
            else:
                path = (root / row["file"]).resolve()
                if not path.is_relative_to(root):
                    raise ValueError(f"Invalid path for {row['id']}")
                data = path.read_bytes()
            at = float(row["second_annotated_s"])
            # Grid mode uses the three-second block containing the onset, sliding
            # only the final incomplete block back to the last full window.
            start, pcm = _audio(data, row, at if not grid else (at // 3) * 3 + 1.5)
            if len(pcm) != N:
                continue
            used.update((group, row["id"]))
            panel = ("dev" if int(row["sha256"][:2], 16) < 128 else "ceb") if ceb else "external"
            yield panel, row, start, pcm


def _later_entry(events, labels):
    """First unambiguous entry of a new species over an existing voice in this file."""
    seen = set()
    for at, end, second in sorted(events):
        if second in seen:
            continue
        seen.add(second)
        if second not in labels or any(s == at and name != second for s, _, name in events):
            continue
        prior = {name for s, e, name in events if s < at and min(e, end) - at >= 0.1 - 1e-9}
        if len(prior) == 1 and prior <= labels:
            return at, prior.pop(), second
    return None


def _timed(panel, row, first, second, events, start, pcm):
    annotated = {name for a, b, name in events if a < (start + N) / RATE and b > start / RATE}
    if not {first, second} <= annotated:
        raise ValueError(f"Missing timed label for {row['id']}")
    return panel, row["id"], first, second, annotated, pcm


def windows(root: Path, phones: Path, grid=False):
    """Yield (panel, id, first, second, annotated, mono_float32) for the local audio collections.

    Each natural recording contributes one aligned window. Phone labels are timed targets,
    not exhaustive inventories. Negative IDs include the start in seconds within each file.
    """
    root = root.resolve()
    cases = json.loads((HERE / "ingressi-per-file.json").read_text(encoding="utf-8"))["cases"]
    sources = (HERE / "onset_catalogue.jsonl").read_text(encoding="utf-8").splitlines()
    phones_by_id = {r["id"]: r for r in map(json.loads, sources)}
    used = {case["id"] for case in cases}
    if len(used) != len(cases):
        raise ValueError("Duplicate phone recording")
    names = HERE.parents[1] / "app/src/main/assets/field-call-it.txt"
    labels = {line.partition("_")[0] for line in names.read_text(encoding="utf-8").splitlines()}
    intervals = defaultdict(list)
    for row in _rows(root / "annotazioni-temporali.csv"):
        if row["kind"] == "interval":
            intervals[row["file"], row["member"]].append(
                (float(row["start_s"]), float(row["end_s"]), row["species"]))
    entries = list(_rows(root / "ingressi-annotati.csv"))
    for ceb in (True, False):
        for panel, row, start, pcm in _natural(entries, root, labels, used, ceb, grid):
            events = intervals[row["file"], row["member"]]
            yield _timed(panel, row, row["first_species"], row["second_species"], events, start, pcm)

    if grid:
        return
    with ZipFile(phones) as archive:
        for case in cases:
            row = phones_by_id[case["id"]]
            _, pcm = _audio(archive.read(row["audio"]), row, case["time_s"])
            second = case["reference"]
            if len(pcm) != N or second not in labels:
                raise ValueError(f"Unexpected phone target {row['id']}")
            yield "phone", row["id"], "", second, {second}, pcm
        plan = json.loads(archive.read("metadata/onset_noise_test.json"))
        for row in plan["recordings"]:
            if row["split"] != "test" or row["label"] != "hasbird=0":
                continue
            _, mono = _audio(archive.read("holdout/" + row["audio"]), row)
            for start in range(0, len(mono) - N + 1, N):
                yield "negative", f"{row['id']}@{start // RATE}", "", "", set(), mono[start:start + N]

    # Independent originals only. The entrant can be the third or later species.
    with ZipFile(root / "ambientali/ceb.zip") as archive:
        for row in _rows(root / "catalogo-generale.csv"):
            if row["file"] != "ambientali/ceb.zip":
                continue
            group = row["original_group"]
            if not group or group in used or row["id"] in used:
                continue
            events = intervals[row["file"], row["member"]]
            entry = _later_entry(events, labels)
            if entry is None:
                continue
            at, first, second = entry
            start, pcm = _audio(archive.read(row["member"]), row, at)
            if len(pcm) != N:
                continue
            used.update((group, row["id"]))
            yield _timed("later", row, first, second, events, start, pcm)
