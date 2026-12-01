"""Frozen BirdNET+ and local acoustic descriptors for five-second windows."""

import argparse
import csv
import hashlib
import io
import json
import os
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, islice
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.fft import rfft, rfftfreq
from scipy.ndimage import maximum_filter1d
from scipy.special import logit

from evaluate import Classifier, mono, normalize, recordings, resample, seed, table


HERE = Path(__file__).resolve().parent
RATE = 32000
WINDOW_SECONDS = 5
WINDOW_SAMPLES = RATE * WINDOW_SECONDS
ALIASES = json.loads((HERE / "evaluation-names.json").read_text(encoding="utf8"))["aliases"]
INPUTS = json.loads((HERE / "inputs.json").read_text(encoding="utf8"))
PROBE_SHA = "90e9a13c515513efe48f9447a9557ab9293d45e52ce0d642ec98288741dd72ad"
PHONE_SPLIT_SEED = "head-v1-historical-phones"
CEB_SPLIT = {("50.0", "7.0"): "train", ("50.0", "8.0"): "train",
             ("50.0", "9.0"): "tune", ("51.0", "9.0"): "calibration"}
WABAD_SPLIT = {"COU": "train", "MILLAN": "train", "EMP": "train", "HUAP": "train",
               "DEVA": "tune", "SD": "tune", "OIO": "calibration"}
HOP = RATE // 100
BANDS = (300, 600, 1200, 2400, 4800, 8000, 12000)
TEMPORAL_NAMES = (
    "rms_median_dbfs", "rms_upper_minus_floor_db", "clipped_fraction", "active_fraction",
    "events_count", "events_duration_median_s", "events_duration_max_s",
    "events_attack_median_s", "events_decay_median_s", "events_peak_db",
    "events_spacing_median_s", "events_spacing_irregularity",
)
SPECTRAL_NAMES = tuple(
    f"{ms}ms_{name}" for ms in (20, 80) for name in (
        *(f"band_{low}_{high}_{summary}" for low, high in zip(BANDS, BANDS[1:])
          for summary in ("median_db", "upper_db")),
        "flux_median", "flux_upper", "flatness_median", "flatness_event_median",
        "bandwidth_median_hz", "bandwidth_event_median_hz", "low_band_variation_db",
    )
) + tuple(
    f"ridge_{rank}_{name}" for rank in range(1, 4) for name in (
        "present", "duration_s", "first_hz", "last_hz", "slope_hz_s",
        "curvature_hz", "median_contrast_db", "harmonic_fraction", "coincident_fraction",
    )
)


def canonical(name):
    name = normalize(name)
    return ALIASES.get(name, name)


def verified(path, sha256):
    with path.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if actual != sha256:
        raise ValueError(f"SHA-256 mismatch: {path} ({actual})")
    return path


def framed(samples, size):
    if len(samples) < size:
        samples = np.pad(samples, (0, size - len(samples)))
    return np.lib.stride_tricks.sliding_window_view(samples, size)[::HOP]


def proposals(contrast):
    active = contrast >= 7
    transitions = np.flatnonzero(np.diff(active, prepend=False, append=False))
    events = [(a, b) for a, b in zip(transitions[::2], transitions[1::2]) if b - a >= 3]
    return active, sorted(events, key=lambda span: -float(contrast[span[0]:span[1]].max()))


def temporal_features(samples):
    frames = framed(samples, 640)
    rms_db = 10 * np.log10(np.maximum(np.mean(frames**2, axis=1), 1e-12))
    floor = np.quantile(rms_db, 0.2)
    contrast = rms_db - floor
    active, events = proposals(contrast)
    peaks = np.asarray([a + np.argmax(contrast[a:b]) for a, b in events], dtype=np.int32)
    durations = [(b - a) for a, b in events]
    attacks = [peak - a for (a, _), peak in zip(events, peaks)]
    decays = [b - 1 - peak for (_, b), peak in zip(events, peaks)]
    spacing = np.diff(np.sort(peaks)) / 100
    return (
        np.median(rms_db), np.quantile(contrast, 0.9), np.mean(np.abs(samples) >= 0.999), active.mean(),
        len(events), np.median(durations or [0]) / 100, max(durations or [0]) / 100,
        np.median(attacks or [0]) / 100, np.median(decays or [0]) / 100,
        contrast[peaks].max(initial=0), np.median(spacing) if spacing.size else 0,
        np.std(spacing) / max(np.mean(spacing), 0.01) if spacing.size > 1 else 0,
    )


def spectral_features(samples, size):
    freq = rfftfreq(size, 1 / RATE)
    frames = framed(samples, size)
    power = np.abs(rfft(frames * np.hanning(size).astype(np.float32), axis=1))**2
    floor = np.maximum(np.quantile(power, 0.2, axis=0), 1e-10)
    contrast = 10 * np.log10(np.maximum(power, 1e-10) / floor)
    band_stats = []
    for low, high in zip(BANDS, BANDS[1:]):
        energy = power[:, (freq >= low) & (freq < high)].sum(axis=1)
        power_db = 10 * np.log10(np.maximum(energy, 1e-10))
        band_stats.extend(np.quantile(power_db, (0.5, 0.9)) - np.quantile(power_db, 0.2))
    bird_band = (freq >= BANDS[0]) & (freq <= BANDS[-1])
    signal = np.maximum(power[:, bird_band], 1e-10)
    center_freq = freq[bird_band]
    density = signal / signal.sum(axis=1, keepdims=True)
    centroid = (density * center_freq).sum(axis=1)
    bandwidth = np.sqrt((density * (center_freq - centroid[:, None])**2).sum(axis=1))
    flux = np.abs(np.diff(density, axis=0, prepend=density[:1])).sum(axis=1)
    flatness = np.exp(np.log(signal).mean(axis=1)) / signal.mean(axis=1)
    local_peak_db = contrast[:, bird_band].max(axis=1)
    strong = local_peak_db >= np.quantile(local_peak_db, 0.8)
    low_power_db = 10 * np.log10(np.maximum(power[:, freq < BANDS[0]].sum(axis=1), 1e-10))
    values = (*band_stats, np.median(flux), np.quantile(flux, 0.9), np.median(flatness),
              np.median(flatness[strong]), np.median(bandwidth), np.median(bandwidth[strong]),
              np.ptp(np.quantile(low_power_db, (0.2, 0.9))))
    return values, freq[bird_band], contrast[:, bird_band], signal


def trace_ridges(freq, contrast, power):
    # Follow local maxima in both time directions from strong cells. One missed frame can be bridged.
    local_maximum = power >= maximum_filter1d(power, size=5, axis=1)
    visible = local_maximum & (contrast >= 7) & (power >= 0.01 * power.max(axis=1, keepdims=True))
    candidates = np.where(visible, contrast, 0)
    radius = max(1, round(250 / (freq[1] - freq[0])))
    contours = []

    def follow(time, channel, direction):
        track = []
        for frame in range(time + direction, len(candidates) if direction > 0 else -1, direction):
            steps = abs(frame - time)
            if steps > 2:
                break
            width = steps * radius
            channels = np.arange(max(0, channel - width), min(len(freq), channel + width + 1))
            strength = candidates[frame, channels]
            score = strength - 5 * np.abs(channels - channel) / width
            selected = int(np.argmax(score))
            if strength[selected] > 0:
                channel, time = channels[selected], frame
                track.append((frame, channel))
        return track

    for _ in range(12):
        t, peak = np.unravel_index(np.argmax(candidates), candidates.shape)
        if candidates[t, peak] == 0:
            break
        points = follow(t, peak, -1)[::-1] + [(t, peak)] + follow(t, peak, 1)
        frames, channels = np.asarray(points, dtype=int).T
        for frame, channel in points:
            candidates[frame, max(0, channel - 3):channel + 4] = 0
        if len(points) >= 3:
            contours.append((frames, channels))
        if len(contours) == 3:
            break
    return contours


def ridge_features(freq, contrast, power):
    contours = trace_ridges(freq, contrast, power)
    values = []
    counts = np.zeros(len(power), dtype=np.int8)
    for frames, _ in contours:
        counts[frames] += 1
    for frames, channels in contours:
        track = freq[channels]
        spread = freq[1] - freq[0]
        harmonic_bin = np.rint((2 * track - freq[0]) / spread).astype(int)
        in_band = harmonic_bin < len(freq)
        harmonic_bin = np.minimum(harmonic_bin, len(freq) - 1)
        harmonic = in_band & (contrast[frames, harmonic_bin] >= 7)
        harmonic &= power[frames, harmonic_bin] >= 0.025 * power[frames, channels]
        first, last = np.median(track[:2]), np.median(track[-2:])
        steps = frames[-1] - frames[0]
        curvature = np.median(track - (first + (last - first) * (frames - frames[0]) / steps))
        values.extend((1, (steps + 1) / 100, first, last, (last - first) * 100 / steps,
                       curvature, np.median(contrast[frames, channels]), np.mean(harmonic),
                       np.mean(counts[frames] > 1)))
    return (*values, *([0] * (27 - len(values))))


def describe(samples):
    short, _, _, _ = spectral_features(samples, 640)
    long, freq, contrast, power = spectral_features(samples, 2560)
    return np.asarray((*temporal_features(samples), *short, *long, *ridge_features(freq, contrast, power)),
                      dtype=np.float32)


@dataclass
class Window:
    samples: np.ndarray
    clip_id: str
    group_id: str
    split: str
    domain: str
    start_sec: float
    present: tuple = ()
    absent: tuple = ()
    weak: tuple = ()
    primary: str = ""
    secondary: str = ""
    overlap: bool = False
    overlap_known: bool = False
    pair_id: str = ""
    quality: str = "unannotated"
    provenance: dict | None = None
    stop_sec: float | None = None

    @property
    def end_sec(self):
        return self.stop_sec if self.stop_sec is not None else self.start_sec + len(self.samples) / RATE


def annotation_window(events, start, end):
    local = [(max(a, start), min(b, end), canonical(name)) for a, b, name in events
             if min(b, end) > max(a, start)]
    present = tuple(sorted({name for _, _, name in local}))
    pairs = [(max(a, c), min(b, d), s, t)
             for (a, b, s), (c, d, t) in combinations(sorted(local), 2)
             if s != t and min(b, d) - max(a, c) >= 0.1]
    if not pairs:
        return present, "", ""
    _, _, dominant, added = min(pairs, key=lambda row: (row[0] - row[1], *row))
    duration = {name: max(b - a for a, b, event in local if event == name) for name in (dominant, added)}
    primary, secondary = sorted(duration, key=lambda name: (-duration[name], name))
    return present, primary, secondary


def windows_for_audio(samples, *, clip_id, group_id, split, domain, events=(), verified_scope=(),
                      primary="", secondary="", weak=(), provenance=None, starts=None,
                      overlap_known=None, per_window=None, uncertain=(), sample_rate=RATE):
    if starts is None:
        starts = range(0, (len(samples) + sample_rate - 1) // sample_rate, WINDOW_SECONDS)
    if overlap_known is None:
        overlap_known = bool(events)
    scope = {canonical(name) for name in verified_scope}
    for start in starts:
        start_frame = round(start * sample_rate)
        audio = samples[start_frame:start_frame + WINDOW_SECONDS * sample_rate]
        if not len(audio):
            continue
        end = (start_frame + len(audio)) / sample_rate
        present, inferred_primary, inferred_secondary = annotation_window(events, start, end)
        unknown = {canonical(name) for a, b, name in uncertain if a < end and b > start}
        if per_window is not None:
            present = tuple(sorted({canonical(name) for name in per_window.get(start, ())}))
        if primary and secondary:
            common = any(
                min(b, d, end) - max(a, c, start) >= 0.1
                for a, b, s in events if canonical(s) == canonical(primary)
                for c, d, t in events if canonical(t) == canonical(secondary)
            )
        else:
            common = bool(inferred_secondary)
        quality = "strong_scoped" if scope else "event_positive" if events else "unannotated"
        if per_window is not None:
            quality = "onset_positive"
        elif weak and not events:
            quality = "weak_recording"
        if np.ptp(audio) == 0:
            audio = np.zeros_like(audio)
        audio = resample(audio, sample_rate, RATE)[:WINDOW_SAMPLES]
        yield Window(audio, clip_id, group_id, split, domain, start_frame / sample_rate, present,
                     tuple(sorted(scope - set(present) - unknown)), tuple(sorted(map(canonical, weak))),
                     canonical(primary) or inferred_primary, canonical(secondary) or inferred_secondary,
                     common, overlap_known, quality=quality, provenance=provenance, stop_sec=end)


def wav_windows(path, *, sha256=None, **metadata):
    """Use the same frozen preprocessing on a local audio file, with caller-supplied annotations."""
    path = Path(path)
    if sha256 is not None:
        verified(path, sha256)
    samples, sr = sf.read(path, dtype="float32", always_2d=True)
    yield from windows_for_audio(mono(samples), sample_rate=sr, **metadata)


def centered_start(center, frames, rate):
    """Return a five-second window clipped to the recording's native sample grid."""
    return min(max(0, round((center - WINDOW_SECONDS / 2) * rate)),
               max(0, frames - WINDOW_SECONDS * rate)) / rate


class BirdnetFeatures:
    def __init__(self, models):
        models = Path(models)
        for name in ("bn3.onnx", "bn3.csv"):
            verified(models / name, INPUTS[name]["sha256"])
        self.net = Classifier(models, "bn3")
        rows = table(models / "bn3.csv")
        self.labels = np.array([canonical(name) for name in self.net.labels])
        self.taxonomy = np.array([row["taxon_group"] for row in rows])
        self.indices = defaultdict(list)
        for ix, name in enumerate(self.labels):
            self.indices[name].append(ix)

    def infer(self, windows):
        audio = np.zeros((len(windows), WINDOW_SAMPLES), dtype=np.float32)
        for ix, window in enumerate(windows):
            audio[ix, :len(window.samples)] = window.samples
        silent = np.asarray([np.ptp(window.samples) == 0 for window in windows])
        scores = np.full((len(windows), len(self.labels)), 1e-7, dtype=np.float32)
        embeddings = np.zeros((len(windows), 1280), dtype=np.float32)
        if np.any(~silent):
            score, embedding = self.net.session.run(
                [self.net.output, "embeddings"], {self.net.input: audio[~silent]})
            if not (np.isfinite(embedding).all() and ((0 <= score) & (score <= 1)).all()):
                raise ValueError("Invalid BirdNET scores or embeddings on non-silent audio")
            scores[~silent], embeddings[~silent] = score, embedding
        labels = np.full(scores.shape, -1, dtype=np.int8)
        for ix, window in enumerate(windows):
            for name in window.absent:
                labels[ix, self.indices[canonical(name)]] = 0
            for name in window.present:
                labels[ix, self.indices[canonical(name)]] = 1
        acoustic = np.stack([describe(np.zeros_like(window.samples) if quiet else window.samples)
                             for window, quiet in zip(windows, silent)])
        return {"logits": logit(np.clip(scores, 1e-7, 1 - 1e-7)), "embeddings": embeddings,
                "acoustic": acoustic,
                "labels": labels, "silent": silent}

    def index(self, name):
        return next(iter(self.indices[canonical(name)]), -1)


def write_features(extractor, windows, output, batch_size=8, prepare_metadata=None):
    """Write the shared development/inference NPZ format using bounded audio batches."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    chunks = defaultdict(list)
    metadata = defaultdict(list)
    groups = {}
    windows = iter(windows)
    for batch in iter(lambda: list(islice(windows, batch_size)), []):
        for window in batch:
            existing_split = groups.setdefault(window.group_id, window.split)
            if existing_split != window.split:
                raise ValueError(f"Split overlap for group {window.group_id}")
            for key in ("clip_id", "group_id", "split", "domain", "start_sec", "end_sec", "pair_id",
                        "overlap", "overlap_known", "quality"):
                metadata[key].append(getattr(window, key))
            for key in ("present", "absent", "weak", "provenance"):
                metadata[key].append(json.dumps(getattr(window, key), ensure_ascii=False, sort_keys=True))
            metadata["primary"].append(extractor.index(window.primary))
            metadata["secondary"].append(extractor.index(window.secondary))
        for key, values in extractor.infer(batch).items():
            chunks[key].append(values)
        count = len(metadata["split"])
        if count % (batch_size * 16) == 0:
            print(f"Extracted {count} windows ({batch[-1].domain})", flush=True)
    if not chunks:
        raise ValueError("No complete or partial audio windows")
    arrays = {key: np.concatenate(parts) for key, parts in chunks.items()}
    for key, values in metadata.items():
        arrays[key] = np.asarray(values, dtype=np.float32 if key in ("start_sec", "end_sec") else None)
    feature_names = TEMPORAL_NAMES + SPECTRAL_NAMES
    arrays.update(labels_names=extractor.labels, taxonomy=extractor.taxonomy, acoustic_names=feature_names,
                  acoustic_families=["temporal"] * len(TEMPORAL_NAMES) + ["spectral"] * len(SPECTRAL_NAMES),
                  schema_version=1, model_sha256=INPUTS["bn3.onnx"]["sha256"],
                  class_sha256=INPUTS["bn3.csv"]["sha256"])
    if prepare_metadata is not None:
        prepare_metadata(arrays)
    save_arrays(output, arrays)
    print(f"Saved {len(arrays['split'])} windows to {output}", flush=True)


def save_arrays(output, arrays):
    temporary = output.with_name(output.name + ".partial.npz")
    np.savez(temporary, **arrays)
    os.replace(temporary, output)


def field_windows(cache):
    ceb_places = {}
    uncertainties = defaultdict(list)
    for row in table(cache / "ceb.csv"):
        file = row["filepath"]
        place = (row["lat"], row["long"])
        if ceb_places.setdefault(file, place) != place:
            raise ValueError(f"CEB file has inconsistent coordinates: {file}")
        if row["label_status"] != "valid":
            a, b = float(row["start_time"]), float(row["end_time"])
            uncertainties[file].append((a - 0.01, b + 0.01, row["scientific_name"]))
    for domain, file, events, buf in recordings(cache):
        samples, sr = sf.read(buf, dtype="float32", always_2d=True)
        duration = len(samples) / sr
        # Five deterministic uniform starts plus one single and one overlapping scene per recording.
        grid = range(0, int(duration) - WINDOW_SECONDS + 1, WINDOW_SECONDS)
        order = sorted(grid, key=lambda start: seed(f"head-v1/{domain}/{file}/{start}"))
        starts = set(order[:5])
        categories = set()
        for start in order:
            present, _, secondary = annotation_window(events, start, start + WINDOW_SECONDS)
            category = "single" if len(present) == 1 else "overlap" if secondary else ""
            if category and category not in categories:
                starts.add(start)
                categories.add(category)
            if len(categories) == 2:
                break
        if domain == "CEB":
            place = ceb_places[file]
            group, split = "CEB/" + "/".join(place), CEB_SPLIT[place]
            archive, annotations = "ceb.tar.gz", "ceb.csv"
        else:
            site, date, _ = file.split("_", 2)
            group, split = f"WABAD/{site}", WABAD_SPLIT[site]
            archive, annotations = f"{site}.zip", "wab.csv"
        provenance = dict(audio=INPUTS[archive]["url"], annotations=INPUTS[annotations]["url"],
                          audio_sha256=INPUTS[archive]["sha256"], license="CC-BY-4.0")
        if domain == "WABAD":
            provenance["recording_date"] = date
        yield from windows_for_audio(mono(samples), sample_rate=sr, clip_id=f"{domain}/{file}",
                                     group_id=group, split=split, domain=domain, events=events,
                                     verified_scope={name for _, _, name in events}, starts=sorted(starts),
                                     uncertain=uncertainties[file] if domain == "CEB" else (),
                                     provenance=provenance)


def phone_windows(phone_root, lg_root):
    lg = json.loads((HERE / "temporal-phones.json").read_text(encoding="utf8"))
    for row in lg["recordings"]:
        # Historical panels have starts only. Unlabelled windows and species remain unknown.
        annotations = {i * WINDOW_SECONDS: names for i, names in enumerate(row["windows"])}
        yield from wav_windows(lg_root / row["file"], sha256=row["sha256"], clip_id=f"LG/{row['file']}",
                               group_id=f"LG/{row['device']}", split="calibration", domain="phone-lg",
                               starts=annotations, per_window=annotations, primary=row["companion"],
                               secondary=row["secondary"], overlap_known=False,
                               provenance=dict(url=lg["dataset"], deployment=row["deployment"],
                                               device=row["device"], license="CC-BY-4.0",
                                               annotations=lg["source_annotations"],
                                               annotation_sha256=lg["annotation_sha256"],
                                               audio_sha256=row["sha256"]))
    phones = json.loads((HERE / "phone-xc.json").read_text(encoding="utf8"))
    for row in phones:
        path = phone_root / row.get("member", row["id"])
        if not path.is_file():
            raise FileNotFoundError(path)
        events = [(a, b, row[key]) for key, event in (("focal", "focal_event_s"), ("secondary", "secondary_event_s"))
                  if event in row for a, b in (row[event],)]
        weak = (row["focal"], row["secondary"]) if not events else ()
        info = sf.info(path)
        start = centered_start(row["center_s"], info.frames, info.samplerate) if "center_s" in row else 0
        yield from wav_windows(path, sha256=row["sha256"], clip_id=f"XC/{row['id']}",
                               group_id=f"XC/{row['author'].strip().casefold()}", split="calibration",
                               domain="phone-xc", events=events, primary=row["focal"], secondary=row["secondary"],
                               starts=[start], weak=weak, provenance=dict(url=row["source_page"], license=row["media_license"],
                                                         date=row["date"], device=row["device"], author=row["author"],
                                                         annotation=row.get("labels"), audio_sha256=row["sha256"]))


def boxed_phone_windows(phone_root):
    manifest = json.loads((HERE / "phone-lg.json").read_text(encoding="utf8"))
    for row in manifest["recordings"]:
        path = phone_root / "lg" / "source" / f"{row['id']}.wav"
        events = [(event["start_s"], event["end_s"], event["species"]) for event in row["events"]]
        provenance = dict(url=manifest["dataset"], deployment=row["deployment"], device=row["recorder_id"],
                          audio_sha256=row["source_sha256"], license=manifest["audio_license"],
                          recording_date=row["recording_date"], annotation=manifest["annotation_archive_url"],
                          annotation_sha256=manifest["annotation_archive_sha256"],
                          annotation_license=manifest["annotation_license"])
        yield from wav_windows(path, sha256=row["source_sha256"], clip_id=f"LG/{row['id']}.wav",
                               group_id=f"LG/{row['recorder_id']}", split="calibration", domain="phone-lg",
                               starts=[row["start_frame"] / row["source_sample_rate"]], events=events,
                               primary=row["species"][0], secondary=row["species"][1], provenance=provenance)


def phone_split_groups():
    lg = json.loads((HERE / "temporal-phones.json").read_text(encoding="utf8"))
    xc = json.loads((HERE / "phone-xc.json").read_text(encoding="utf8"))
    probes = json.loads((HERE / "target-references.json").read_text(encoding="utf8"))
    probe_groups = {f"XC/{row['author'].strip().casefold()}" for row in probes if row["probe"]}
    partitions = {}
    for domain_groups in ({f"LG/{row['device']}" for row in lg["recordings"]},
                          {f"XC/{row['author'].strip().casefold()}" for row in xc}):
        order = sorted(domain_groups, key=lambda group: (group not in probe_groups,
                                                         seed(f"{PHONE_SPLIT_SEED}/{group}"), group))
        n_train = max(sum(group in probe_groups for group in order), round(0.5 * len(order)))
        n_tune = round(0.2 * len(order))
        partitions.update((group, "train" if i < n_train else "tune" if i < n_train + n_tune else "calibration")
                          for i, group in enumerate(order))
    return partitions


def sonoma_rois(roi_archive):
    manifest = json.loads((HERE / "phone-lg.json").read_text(encoding="utf8"))
    metadata = dict(url=manifest["annotation_archive_url"], sha256=manifest["annotation_archive_sha256"],
                    license=manifest["annotation_license"])
    rows = json.loads((HERE / "temporal-phones.json").read_text(encoding="utf8"))
    files = {row["file"] for row in rows["recordings"]}
    events = defaultdict(set)
    with zipfile.ZipFile(verified(Path(roi_archive), metadata["sha256"])) as archive:
        for member in sorted(archive.namelist()):
            with archive.open(member) as handle:
                for row in csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8-sig")):
                    if row["filename"] in files and row["device"] == "lg" and row["vote"] == "present":
                        name = rows["species_codes"].get(row["birdcode"], row["species"])
                        events[row["filename"]].add((float(row["x1"]), float(row["x2"]), canonical(name)))
    return metadata, events


def finalize_development_metadata(arrays, roi_archive):
    """Assign device/author partitions and merge confirmed ROI presences without re-inference."""
    partitions = phone_split_groups()
    source, rois = sonoma_rois(roi_archive)
    if not set(arrays["split"]) <= {"train", "tune", "calibration"}:
        raise ValueError("Development finalization accepts development partitions only")
    names = {name: ix for ix, name in enumerate(arrays["labels_names"])}
    present, quality, provenance = (arrays[key].tolist() for key in ("present", "quality", "provenance"))
    roi_windows = 0
    phone_rows = np.flatnonzero(np.isin(arrays["domain"], ("phone-lg", "phone-xc")))
    for ix in phone_rows:
        arrays["split"][ix] = partitions[arrays["group_id"][ix]]
        if arrays["domain"][ix] != "phone-lg":
            continue
        file = arrays["clip_id"][ix].removeprefix("LG/")
        start, end = arrays["start_sec"][ix], arrays["end_sec"][ix]
        events = sorted((a, b, name) for a, b, name in rois[file] if a < end and b > start)
        if not events:
            continue
        more, primary, secondary = annotation_window(events, start, end)
        present[ix] = json.dumps(sorted(set(json.loads(present[ix])).union(more)), ensure_ascii=False)
        columns = [names[name] for name in more if name in names]
        arrays["labels"][ix, columns] = 1
        quality[ix] = "onset_and_roi_positive"
        provenance[ix] = json.dumps({**json.loads(provenance[ix]), "roi_archive": source,
                                    "roi_events": events}, ensure_ascii=False, sort_keys=True)
        if secondary:
            arrays["primary"][ix], arrays["secondary"][ix] = names.get(primary, -1), names.get(secondary, -1)
            arrays["overlap"][ix] = arrays["overlap_known"][ix] = True
        roi_windows += 1
    arrays.update(present=present, quality=quality, provenance=provenance, phone_split_seed=PHONE_SPLIT_SEED,
                  roi_annotation_sha256=source["sha256"])
    print(f"Assigned {len(phone_rows)} phone windows by group and added confirmed ROI labels to {roi_windows}", flush=True)


def synthetic_windows(cache, probes):
    references = json.loads((HERE / "target-references.json").read_text(encoding="utf8"))
    references = {row["species"]: row for row in references if row["probe"]}
    pairs = json.loads((HERE / "target-mixtures.json").read_text(encoding="utf8"))
    noise_name = "1-137296-A-16.wav"
    noise, sr = sf.read(verified(cache / noise_name, INPUTS[noise_name]["sha256"]), dtype="float32", always_2d=True)
    noise = resample(mono(noise), sr, RATE)[:WINDOW_SAMPLES]
    with np.load(verified(probes, PROBE_SHA)) as bank:
        def stem(species):
            clip = bank[species].astype(np.float32)
            clip *= np.minimum(1, np.minimum(np.arange(len(clip)), np.arange(len(clip))[::-1]) / 320)
            start = (WINDOW_SAMPLES - len(clip)) // 2
            return np.pad(clip, (start, WINDOW_SAMPLES - start - len(clip))), start, len(clip)

        for ix, pair in enumerate(row for row in pairs if row["db"] == -6):
            primary, secondary = pair["first"], pair["second"]
            a, sa, na = stem(primary)
            b, sb, nb = stem(secondary)
            active = slice(max(sa, sb), min(sa + na, sb + nb))
            rms_a = np.sqrt(np.mean(a[active]**2))
            rms_b = np.sqrt(np.mean(b[active]**2))
            if min(rms_a, rms_b) <= 1e-7:
                raise ValueError(f"Silent overlap in probe pair {primary}, {secondary}")
            a *= 0.055 / rms_a
            background = np.roll(noise, seed(f"probe/{ix}") % len(noise))
            background = background * (0.008 / np.sqrt(np.mean(background**2)))
            for db in (-6, -12, -18):
                negative = a + background
                positive = negative + b * (0.055 * 10**(db / 20) / rms_b)
                gain = max(1, float(np.max(np.abs(positive))), float(np.max(np.abs(negative))))
                pair_id = f"synthetic/{ix}/{db}"
                provenance = dict(primary=references[primary], secondary=references[secondary],
                                  probes_sha256=PROBE_SHA, background=INPUTS[noise_name]["url"],
                                  background_sha256=INPUTS[noise_name]["sha256"],
                                  background_license="CC BY-NC 3.0", common_seconds=(active.stop-active.start) / RATE,
                                  target_db_relative_to_dominant=db)
                # All pairs share the same noise source and therefore the same group.
                for condition, audio in (("present", positive), ("removed", negative)):
                    positive_row = condition == "present"
                    yield Window(audio / gain, f"{pair_id}/{condition}", "synthetic/esc50-shared", "train",
                                 "synthetic", 0, (primary, secondary) if positive_row else (primary,),
                                 () if positive_row else (secondary,), primary=primary, secondary=secondary,
                                 overlap=positive_row and (active.stop-active.start) / RATE >= 0.1,
                                 overlap_known=True, pair_id=pair_id, quality="controlled_pair", provenance=provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Verified benchmark archives, labels and model")
    parser.add_argument("phone_root", type=Path, help="Historical Xeno-canto audio")
    parser.add_argument("lg_root", type=Path, help="Historical Sonoma WAV files")
    parser.add_argument("probes", type=Path, help="Verified probes.npz from the extraction experiment")
    parser.add_argument("output", type=Path)
    parser.add_argument("--roi", required=True, type=Path, help="Verified Sonoma ROI_CSV.zip")
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args()
    if args.batch_size <= 0:
        parser.error("--batch-size must be positive")
    archives = {"ceb.csv", "ceb.tar.gz", "wab.csv", *(f"{site}.zip" for site in WABAD_SPLIT)}
    for name in sorted(archives):
        verified(args.cache / name, INPUTS[name]["sha256"])
    extractor = BirdnetFeatures(args.cache)

    def development_windows():
        yield from synthetic_windows(args.cache, args.probes)
        yield from field_windows(args.cache)
        yield from phone_windows(args.phone_root, args.lg_root)
        yield from boxed_phone_windows(args.phone_root)

    write_features(extractor, development_windows(), args.output, args.batch_size,
                   prepare_metadata=lambda arrays: finalize_development_metadata(arrays, args.roi))


if __name__ == "__main__":
    main()
