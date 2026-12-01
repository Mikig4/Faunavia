"""Fit, choose and freeze residual heads on grouped development audio only.

Scores preserve the native global vocabulary. The cache keeps every native
logit plus only the replacement columns for each experimental variant.
"""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit


NATIVE = "birdnet"
OFFSET = "offset"
THRESHOLD = 0.25
OPERATING_LOGIT = float(logit(THRESHOLD))
PENALTIES = (1.0, 10.0)
OPERATING_OFFSETS = (0.0, -0.25, 0.25, -0.5, 0.5)
CV_SEED = 20261201
MIN_POSITIVE = 4
MIN_NEGATIVE = 4
MIN_GROUPS = 2
PAIR_WEIGHT = 0.5
STABILITY_WEIGHT = 0.1
EMA_MEMORY = 0.25
MIN_CONTINUATION = 8
MIN_CONTINUATION_GROUPS = 3
DIAGNOSTIC_ACOUSTIC = ("rms_median_dbfs",)
FIELDS = (
    "labels_names", "taxonomy", "acoustic_names", "acoustic_families", "clip_id", "group_id",
    "split", "domain", "start_sec", "end_sec", "primary", "secondary", "pair_id", "weak", "overlap",
)
ARTIFACT_FIELDS = ("schema_version", "model_sha256", "class_sha256")
OPTIONAL_FIELDS = (*ARTIFACT_FIELDS, "overlap_known", "quality", "provenance", "silent", "present", "absent")


@dataclass(frozen=True)
class Variant:
    name: str
    families: tuple[str, ...] = ()
    paired: bool = False


VARIANTS = (
    Variant("embedding"),
    Variant("temporal", ("temporal",)),
    Variant("spectral", ("spectral",)),
    Variant("acoustic", ("temporal", "spectral")),
    Variant("paired", ("temporal", "spectral"), paired=True),
)


def load_data(path, expected_splits=None):
    with np.load(path, allow_pickle=False) as archive:
        splits = set(archive["split"])
        if expected_splits is not None and splits != set(expected_splits):
            raise ValueError(f"{path}: unexpected splits {sorted(splits)}")
        data = {field: archive[field] for field in ("logits", "embeddings", "acoustic", *FIELDS)}
        data.update({field: archive[field] for field in ("labels", *OPTIONAL_FIELDS) if field in archive})
    validate_data(data)
    return data


def validate_data(data):
    rows, classes = data["logits"].shape
    if not rows or len(data["labels_names"]) != classes or len(data["taxonomy"]) != classes:
        raise ValueError("Missing windows or inconsistent vocabulary")
    if data["acoustic"].shape[1] != len(data["acoustic_names"]) or (
        len(data["acoustic_names"]) != len(data["acoustic_families"])
    ):
        raise ValueError("Acoustic features and names differ")
    for field in (
        "embeddings", "acoustic", "clip_id", "group_id", "split", "domain", "start_sec",
        "end_sec", "primary", "secondary", "pair_id", "weak", "overlap",
    ):
        if len(data[field]) != rows:
            raise ValueError(f"{field} does not match the number of windows")
    for field in ("logits", "embeddings", "acoustic", "start_sec", "end_sec"):
        if not np.all(np.isfinite(data[field])):
            raise ValueError(f"Nonfinite values in {field}")
    if np.any(data["end_sec"] <= data["start_sec"]):
        raise ValueError("Nonpositive window duration")
    if "labels" in data and (
        data["labels"].dtype != np.int8 or data["labels"].shape != (rows, classes)
        or np.any((data["labels"] < -1) | (data["labels"] > 1))
    ):
        raise ValueError("Labels must be aligned -1 / 0 / 1 values")
    for field in ("primary", "secondary"):
        if not np.issubdtype(data[field].dtype, np.integer) or np.any((data[field] < -1) | (data[field] >= classes)):
            raise ValueError(f"Out-of-vocabulary {field}")
    if data["overlap"].dtype != np.bool_:
        raise ValueError("Overlap indicators must be boolean")
    if len(set(zip(data["clip_id"], data["start_sec"], strict=True))) != rows:
        raise ValueError("Duplicate recording/window starts")
    for field in ("group_id", "clip_id", "pair_id"):
        assigned = {}
        for key, split, group in zip(data[field], data["split"], data["group_id"], strict=True):
            if field == "pair_id" and not key:
                continue
            if assigned.setdefault(key, (split, group)) != (split, group):
                raise ValueError(f"{field} {key} crosses group or split boundaries")


def train_columns(data, rows):
    labels = data["labels"][rows]
    birds = np.char.lower(data["taxonomy"].astype(str)) == "aves"
    positive = np.count_nonzero(labels == 1, axis=0)
    negative = np.count_nonzero(labels == 0, axis=0)
    candidates = np.flatnonzero(birds & (positive >= MIN_POSITIVE) & (negative >= MIN_NEGATIVE))
    groups = data["group_id"][rows]
    return np.array([
        column for column in candidates
        if len(np.unique(groups[labels[:, column] == 1])) >= MIN_GROUPS
        and len(np.unique(groups[labels[:, column] == 0])) >= MIN_GROUPS
    ], dtype=np.int64)


def standardize(raw, mean, scale):
    return np.clip((raw - mean) / scale, -5.0, 5.0)


def design_matrix(data, feature_indices, embedding_size, mean, scale):
    raw = np.column_stack((data["embeddings"], data["acoustic"][:, feature_indices]))
    x = standardize(raw, mean, scale)
    x[:, :embedding_size] *= 8.0 / np.sqrt(embedding_size)
    if len(feature_indices):
        x[:, embedding_size:] *= 8.0 / np.sqrt(len(feature_indices))
    return np.column_stack((x, np.ones(len(x), dtype=x.dtype)))


def pair_rows(data, rows):
    pairs = defaultdict(list)
    for row in rows:
        if data["pair_id"][row]:
            pairs[(data["pair_id"][row], float(data["start_sec"][row]))].append(row)
    return [(members[0], members[1]) for members in pairs.values() if len(members) == 2]


def pair_terms(data, pairs, column):
    contrast = []
    stable = []
    for left, right in pairs:
        first, second = data["labels"][[left, right], column]
        if data["secondary"][left] == data["secondary"][right] == column and {first, second} == {0, 1}:
            contrast.append((left, right) if first == 1 else (right, left))
        if data["primary"][left] == data["primary"][right] == column and first == second == 1:
            stable.append((left, right))
    return np.array(contrast, dtype=np.int64).reshape(-1, 2), np.array(stable, dtype=np.int64).reshape(-1, 2)


def pair_loss(x, native, contrast, stable, weights):
    loss = 0.0
    gradient = np.zeros_like(weights)
    if len(contrast):
        yes, no = contrast.T
        first = OPERATING_LOGIT - native[yes] - x[yes] @ weights
        second = native[no] + x[no] @ weights - OPERATING_LOGIT
        loss += PAIR_WEIGHT * (np.logaddexp(0, first) + np.logaddexp(0, second)).mean()
        gradient += PAIR_WEIGHT * (x[no].T @ expit(second) - x[yes].T @ expit(first)) / len(yes)
    if len(stable):
        left, right = stable.T
        delta = x[left] - x[right]
        change = delta @ weights
        loss += 0.5 * STABILITY_WEIGHT * np.square(change).mean()
        gradient += STABILITY_WEIGHT * delta.T @ change / len(change)
    return loss, gradient


def fit_column(x, native, y, known, pairs, penalty):
    design = x[known]
    initial = native[known]
    target = y[known]

    def objective(weights):
        activation = initial + design @ weights
        error = np.logaddexp(0, activation) - target * activation
        loss = error.mean() + 0.5 * penalty * (weights @ weights)
        gradient = design.T @ (expit(activation) - target) / len(target) + penalty * weights
        extra, extra_gradient = pair_loss(x, native, *pairs, weights)
        return loss + extra, gradient + extra_gradient

    fit = minimize(objective, np.zeros(x.shape[1]), method="L-BFGS-B", jac=True)
    if not fit.success:
        raise RuntimeError(f"Residual head fit failed: {fit.message}")
    return fit.x


def fit_variant(data, rows, columns, variant, penalty):
    indices = np.flatnonzero(
        np.isin(data["acoustic_families"], variant.families)
        & ~np.isin(data["acoustic_names"], DIAGNOSTIC_ACOUSTIC)
    )
    embedding_size = data["embeddings"].shape[1]
    raw = np.column_stack((data["embeddings"][rows], data["acoustic"][np.ix_(rows, indices)]))
    mean = raw.mean(axis=0, dtype=np.float64).astype(np.float32)
    scale = raw.std(axis=0, dtype=np.float64).astype(np.float32)
    scale[scale < 1e-5] = 1.0
    x = design_matrix(data, indices, embedding_size, mean, scale).astype(np.float64)
    source_pairs = pair_rows(data, rows) if variant.paired else []
    weights = np.zeros((x.shape[1], len(columns)), dtype=np.float32)
    for position, column in enumerate(columns):
        y = data["labels"][rows, column]
        known = rows[y != -1]
        native = data["logits"][:, column].astype(np.float64)
        pairs = pair_terms(data, source_pairs, column)
        weights[:, position] = fit_column(x, native, data["labels"][:, column], known, pairs, penalty)
    return {"columns": columns, "feature_indices": indices, "mean": mean, "scale": scale,
            "coefficients": weights}


def raw_correction(data, model):
    native = data["logits"][:, model["columns"]]
    if "coefficients" not in model:
        return native.copy()
    feature_inputs = design_matrix(data, model["feature_indices"], data["embeddings"].shape[1],
                                   model["mean"], model["scale"])
    result = native + feature_inputs @ model["coefficients"]
    if "ema_positions" in model:
        result = ema_scores(data, result, model["ema_positions"])
    return result


def adjacent_rows(data, rows):
    clips = defaultdict(list)
    for row in rows:
        clips[data["clip_id"][row]].append(row)
    for indices in clips.values():
        ordered = sorted(indices, key=data["start_sec"].__getitem__)
        for previous, current in zip(ordered, ordered[1:]):
            if abs(data["start_sec"][current] - data["end_sec"][previous]) <= 1e-4:
                yield previous, current


def continuation_support(data, rows, columns):
    pairs = np.array(list(adjacent_rows(data, rows)), dtype=np.int64).reshape(-1, 2)
    previous, current = pairs.T
    before = data["labels"][np.ix_(previous, columns)]
    after = data["labels"][np.ix_(current, columns)]
    groups = data["group_id"][current]
    transitions = {
        f"{previous_name}_to_{current_name}": (before == previous_label) & (after == current_label)
        for previous_label, previous_name in enumerate(("negative", "positive"))
        for current_label, current_name in enumerate(("negative", "positive"))
    }
    evidence = {}
    supported = []
    for position, column in enumerate(columns):
        counts = {
            key: {"pairs": int(mask[:, position].sum()), "groups": len(np.unique(groups[mask[:, position]]))}
            for key, mask in transitions.items()
        }
        continuity, endings = counts["positive_to_positive"], counts["positive_to_negative"]
        if all(item["pairs"] >= MIN_CONTINUATION and item["groups"] >= MIN_CONTINUATION_GROUPS
               for item in (continuity, endings)):
            supported.append(position)
        if any(item["pairs"] for item in counts.values()):
            evidence[data["labels_names"][column]] = counts
    return np.array(supported, dtype=np.int64), {
        "consecutive_windows": len(pairs), "groups": len(np.unique(groups)),
        "eligible_species": data["labels_names"][columns[supported]].tolist(),
        "threshold_each_transition": MIN_CONTINUATION, "groups_each_transition": MIN_CONTINUATION_GROUPS,
        "ema_support_requires": ["positive_to_positive", "positive_to_negative"],
        "class_counts": evidence,
        "markov_status": "unfitted",
        "markov_scope": (
            "The selectively sampled sequences and species-scoped negative labels only support a fixed, "
            "causal continuity comparison. A Markov emission model requires calibrated prevalence and transition "
            "estimates on representative continuously verified recordings."
        ),
    }


def ema_scores(data, activation, positions):
    result = activation.copy()
    probability = expit(activation[:, positions].astype(np.float64))
    for previous, current in adjacent_rows(data, np.arange(len(result))):
        probability[current] = (1 - EMA_MEMORY) * probability[current] + EMA_MEMORY * probability[previous]
        result[current, positions] = logit(np.clip(probability[current], 1e-12, 1 - 1e-12))
    return result


def grouped_folds(data, training):
    groups = defaultdict(list)
    for row in training:
        groups[data["group_id"][row]].append(row)
    if len(groups) < 3:
        raise ValueError("Grouped cross-validation requires at least three independent training groups")
    folds = [list() for _ in range(min(5, len(groups)))]
    heldout_sizes = [0] * len(folds)
    ordered = sorted(groups, key=lambda group: (
        -len(groups[group]), hashlib.sha256(f"{CV_SEED}/{group}".encode()).digest()
    ))
    for group in ordered:
        target = min(range(len(folds)), key=heldout_sizes.__getitem__)
        folds[target].append(group)
        heldout_sizes[target] += len(groups[group])
    return [
        (np.array(sorted(row for group in fold for row in groups[group])), fold)
        for fold in folds
    ]


def cross_validate(data, training, columns, variants):
    folds = grouped_folds(data, training)
    position = {column: index for index, column in enumerate(columns)}
    original = data["logits"][:, columns]
    outputs = {(variant.name, penalty): original.copy() for variant in variants for penalty in PENALTIES}
    evidence = []
    known_oof = np.zeros_like(original, dtype=bool)
    for fold_number, (heldout, groups) in enumerate(folds, start=1):
        fitted = np.setdiff1d(training, heldout)
        supported = np.intersect1d(columns, train_columns(data, fitted))
        supported_positions = np.array([position[column] for column in supported], dtype=np.int64)
        selected = np.ix_(heldout, supported)
        known = (data["labels"][selected] != -1) & (data["pair_id"][heldout, None] == "")
        known_oof[np.ix_(heldout, supported_positions)] = known
        entry = {
            "groups": groups, "windows": len(heldout), "training_windows": len(fitted),
            "training_groups": len(np.unique(data["group_id"][fitted])),
            "domains": {str(domain): int(np.count_nonzero(data["domain"][heldout] == domain))
                        for domain in np.unique(data["domain"][heldout])},
            "support": len(supported), "known_natural_labels": int(known.sum()),
            "native_bce": masked_bce(original[np.ix_(heldout, supported_positions)],
                                     data["labels"][selected], known),
            "losses": {},
        }
        for variant in variants:
            for penalty in PENALTIES:
                fitted_model = fit_variant(data, fitted, supported, variant, penalty)
                activation = raw_correction(data, fitted_model)[heldout]
                outputs[variant.name, penalty][np.ix_(heldout, supported_positions)] = activation
                entry["losses"][f"{variant.name}/{penalty:g}"] = masked_bce(
                    activation, data["labels"][selected], known
                )
        evidence.append(entry)
        print(f"CV fold {fold_number}/{len(folds)}: {len(heldout)} windows, {len(supported)} eligible species",
              flush=True)
    penalties, oof, losses = {}, {}, {}
    for variant in variants:
        losses[variant.name] = {
            penalty: masked_bce(outputs[variant.name, penalty], data["labels"][:, columns], known_oof)
            for penalty in PENALTIES
        }
        penalties[variant.name] = min(PENALTIES, key=lambda penalty: (
            losses[variant.name][penalty] if losses[variant.name][penalty] is not None else np.inf, -penalty
        ))
        oof[variant.name] = outputs[variant.name, penalties[variant.name]]
    report = {
        "seed": CV_SEED,
        "folds": evidence,
        "bce": losses,
        "native_bce": masked_bce(original, data["labels"][:, columns], known_oof),
        "known_natural_labels": int(known_oof.sum()),
        "selected_penalty": penalties,
    }
    return penalties, oof, known_oof, report


def masked_bce(activations, labels, known):
    z = activations[known].astype(np.float64)
    return float((np.logaddexp(0, z) - labels[known] * z).mean()) if len(z) else None


def fit_offsets(activation, labels, known, groups):
    offsets = np.zeros(activation.shape[1], dtype=np.float32)
    calibrated = np.zeros(len(offsets), dtype=bool)
    for column in range(len(offsets)):
        correct = known[:, column] & (labels[:, column] == 1)
        absent = known[:, column] & (labels[:, column] == 0)
        use = correct | absent
        if correct.sum() < 2 or absent.sum() < 2 or len(np.unique(groups[use])) < 2:
            continue
        z = activation[use, column].astype(np.float64)
        y = labels[use, column]
        offset = 0.0
        for _ in range(12):
            probability = expit(z + offset)
            derivative = (probability - y).mean() + 0.2 * offset
            curvature = (probability * (1 - probability)).mean() + 0.2
            offset -= derivative / curvature
        offsets[column] = np.clip(offset, -0.75, 0.75)
        calibrated[column] = True
    return offsets, calibrated


def metadata(data):
    return {field: data[field] for field in (*FIELDS, *OPTIONAL_FIELDS) if field in data}


def load_weights(path):
    with np.load(path, allow_pickle=False) as archive:
        weights = dict(archive)
    if weights["version"].item() != 1:
        raise ValueError("Unsupported head weights version")
    return weights


def _read_model(weights, name):
    prefix = f"{name}__"
    return {field.removeprefix(prefix): value for field, value in weights.items() if field.startswith(prefix)}


def iter_logits(data, weights):
    """Yield the full, index-preserving native logit matrix for each frozen variant."""
    for field in ("labels_names", "taxonomy", "acoustic_names", "acoustic_families", *ARTIFACT_FIELDS):
        if field in weights and (field not in data or not np.array_equal(data[field], weights[field])):
            raise ValueError(f"Input and frozen weights disagree on {field}")
    if data["embeddings"].shape[1] != weights["embedding_size"].item():
        raise ValueError("Embedding size differs from training")
    yield NATIVE, data["logits"]
    for name in weights["variants"]:
        model = _read_model(weights, name)
        adjusted = data["logits"].copy()
        adjusted[:, model["columns"]] = raw_correction(data, model) + model["offset"]
        yield str(name), adjusted


def save_scores(path, data, weights, provisional=None):
    cache = {**metadata(data), "native_logits": data["logits"], "selected": weights["selected"],
             "variants": weights["variants"], "threshold": np.float32(THRESHOLD)}
    for name, adjusted in iter_logits(data, weights):
        if name == NATIVE:
            continue
        columns = weights[f"{name}__columns"]
        cache[f"{name}__columns"] = columns
        cache[f"{name}__logits"] = adjusted[:, columns]
        if provisional is not None:
            cache[f"{name}__provisional_logits"] = provisional[name]
    write_npz(path, cache)


def write_npz(path, arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / "complete.npz"
        np.savez_compressed(staged, **arrays)
        staged.replace(path)


def read_score_cache(path):
    """Read score cache and reconstruct the native and every adjusted logit matrix."""
    with np.load(path, allow_pickle=False) as archive:
        info = {**metadata(archive), "selected": archive["selected"].item()}
        native = archive["native_logits"]
        result = {NATIVE: native}
        for name in archive["variants"]:
            adjusted = native.copy()
            adjusted[:, archive[f"{name}__columns"]] = archive[f"{name}__logits"]
            result[str(name)] = adjusted
    return info, result


def metric_rows(data, rows):
    return rows[data["pair_id"][rows] == ""]


def activity(data, rows, activations):
    """Return window-level native class indices that cross the operating threshold."""
    birds = np.char.lower(data["taxonomy"].astype(str)) == "aves"
    local, columns = np.nonzero((activations >= np.asarray(OPERATING_LOGIT, dtype=activations.dtype)) & birds)
    return zip(rows[local], columns, strict=True)


def status(data, row, column, weak):
    label = data["labels"][row, column]
    if label == 1:
        return "present"
    if label == 0:
        return "negative"
    return "weak" if data["labels_names"][column] in weak[row] else "unknown"


def merge_events(data, proposals):
    events = defaultdict(list)
    for (row, column), label in proposals.items():
        events[data["clip_id"][row], column].append((
            float(data["start_sec"][row]), float(data["end_sec"][row]), label,
        ))
    counts = defaultdict(int)
    for spans in events.values():
        end = -np.inf
        states = set()
        for start, stop, label in sorted(spans):
            if start > end + 1e-4:
                _count_event(counts, states)
                states = set()
            states.add(label)
            end = max(end, stop)
        _count_event(counts, states)
    return counts


def _count_event(counts, states):
    if not states:
        return
    category = "unknown"
    if "present" in states:
        category = "present"
    elif states == {"negative"}:
        category = "negative"
    elif "weak" in states:
        category = "weak"
    counts[category] += 1


def measured_seconds(data, rows):
    intervals = defaultdict(list)
    for row in rows:
        intervals[data["clip_id"][row]].append((data["start_sec"][row], data["end_sec"][row]))
    total = 0.0
    for spans in intervals.values():
        previous_end = -np.inf
        for start, stop in sorted(spans):
            total += max(0.0, float(stop - max(start, previous_end)))
            previous_end = max(previous_end, stop)
    return total


def metrics(data, rows, activations, weak):
    present = {
        (row, column): status(data, row, column, weak)
        for row, column in activity(data, rows, activations)
    }
    pairs = []
    quality = data.get("quality")
    focal_present = focal_detected = onset_secondary_present = onset_secondary_detected = 0
    for row in rows:
        first, second = data["primary"][row], data["secondary"][row]
        has_focal = first >= 0 and data["labels"][row, first] == 1
        has_secondary = second >= 0 and second != first and data["labels"][row, second] == 1
        if has_focal:
            focal_present += 1
            focal_detected += (row, first) in present
        if has_secondary and quality is not None and quality[row] == "onset_positive":
            onset_secondary_present += 1
            onset_secondary_detected += (row, second) in present
        if has_focal and has_secondary and data["overlap"][row]:
            pairs.append(((row, first) in present, (row, second) in present))
    events = merge_events(data, present)
    minutes = measured_seconds(data, rows) / 60.0
    return {
        "windows": len(rows),
        "groups": len(np.unique(data["group_id"][rows])),
        "minutes": minutes,
        "overlap_pairs": len(pairs),
        "focal": sum(first for first, _ in pairs),
        "second": sum(second for _, second in pairs),
        "both": sum(first and second for first, second in pairs),
        "focal_verified_windows": focal_present,
        "focal_detected_windows": focal_detected,
        "onset_secondary_windows": onset_secondary_present,
        "onset_secondary_detected": onset_secondary_detected,
        "present_events": events["present"],
        "verified_false_events": events["negative"],
        "weak_events": events["weak"],
        "unmatched_events": events["unknown"],
        "uncertain_events": events["weak"] + events["unknown"],
        "verified_false_per_minute": events["negative"] / minutes if minutes else None,
        "unmatched_per_minute": events["unknown"] / minutes if minutes else None,
        "proposed_windows": len(present),
    }


def meets_constraints(candidate, native):
    return (
        candidate["focal"] >= native["focal"] and candidate["both"] >= native["both"]
        and candidate["focal_detected_windows"] >= native["focal_detected_windows"]
        and candidate["second"] >= native["second"]
        and candidate["verified_false_events"] <= native["verified_false_events"]
        and candidate["unmatched_events"] <= native["unmatched_events"]
        and candidate["uncertain_events"] <= native["uncertain_events"]
    )


def ranking(result):
    return (result["second"], result["both"], result["focal"],
            -result["verified_false_events"], -result["unmatched_events"])


def adjusted_rows(data, rows, columns, activation, offset):
    selected = data["logits"][rows]
    selected[:, columns] = activation[rows] + offset
    return selected


def choose_offset(data, rows, columns, activation, known, weak):
    """Fit class offsets on known labels, then choose a bounded shared adjustment."""
    labels = data["labels"][:, columns]
    base, supported = fit_offsets(activation[rows], labels[rows], known[rows], data["group_id"][rows])
    native = metrics(data, rows, data["logits"][rows], weak)
    candidates = []
    for step in OPERATING_OFFSETS:
        offset = base + np.where(supported, step, 0).astype(np.float32)
        outcome = metrics(data, rows, adjusted_rows(data, rows, columns, activation, offset), weak)
        candidates.append((offset, outcome, step, "class_offsets"))
    unchanged = np.zeros_like(base)
    outcome = metrics(data, rows, adjusted_rows(data, rows, columns, activation, unchanged), weak)
    candidates.append((unchanged, outcome, 0.0, "zero_offsets"))
    feasible = [item for item in candidates if meets_constraints(item[1], native)]
    best = max(feasible, key=lambda item: (
        *ranking(item[1]), -abs(item[2]), -float(np.linalg.norm(item[0]))
    )) if feasible else candidates[-1]
    offsets, outcome, step, method = best
    return offsets, {
        "kind": method, "shared_offset": step, "offset_support": int(supported.sum()),
        "valid": bool(feasible), "native": native, "chosen": outcome,
        "grid": [{"method": method, "shared_offset": step, **result} for _, result, step, method in candidates],
    }


def describe(data, rows):
    return {
        "windows": len(rows),
        "groups": sorted(set(data["group_id"][rows])),
        "domains": {str(domain): int(np.count_nonzero(data["domain"][rows] == domain))
                    for domain in np.unique(data["domain"][rows])},
        "known_positive": int(np.count_nonzero(data["labels"][rows] == 1)),
        "known_negative": int(np.count_nonzero(data["labels"][rows] == 0)),
        "unknown": int(np.count_nonzero(data["labels"][rows] == -1)),
    }


def pair_summary(data, rows, activation, columns):
    """Paired threshold crossing for the added source, and retention of the dominant."""
    look_up = {column: index for index, column in enumerate(columns)}
    checked = correct = dominant_kept = dominant_pairs = 0
    for left, right in pair_rows(data, rows):
        second = data["secondary"][left]
        if second < 0 or data["secondary"][right] != second:
            continue
        pair_labels = data["labels"][[left, right], second]
        if set(pair_labels) != {0, 1}:
            continue
        values = data["logits"][[left, right], second] if second not in look_up else (
            activation[[left, right], look_up[second]]
        )
        decisions = expit(values) >= THRESHOLD
        checked += 1
        correct += bool(np.array_equal(decisions, pair_labels == 1))
        first = data["primary"][left]
        if first >= 0 and data["primary"][right] == first and np.all(data["labels"][[left, right], first] == 1):
            values = data["logits"][[left, right], first] if first not in look_up else (
                activation[[left, right], look_up[first]]
            )
            dominant_pairs += 1
            dominant_kept += bool(np.all(expit(values) >= THRESHOLD))
    return {"verified_pairs": checked, "target_crosses_threshold": correct,
            "dominant_pairs": dominant_pairs, "dominant_retained_in_both": dominant_kept}


def write_review(path, data, rows, snapshots, columns, weak):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("snapshot", "variant", "clip", "group", "domain", "start", "end", "overlap",
                         "species_index", "species", "target_role", "label_state", "annotation_quality",
                         "direction", "birdnet_probability", "variant_probability", "birdnet_rank", "variant_rank"))
        raw = data["logits"][:, columns]
        original = expit(raw) >= THRESHOLD
        native_global = data["logits"]
        quality = data.get("quality")
        for snapshot, variants in snapshots.items():
            for name, replacements in variants.items():
                changed = original[rows] != (expit(replacements[rows]) >= THRESHOLD)
                for position, j in zip(*np.nonzero(changed), strict=True):
                    row, column = rows[position], columns[j]
                    role = ""
                    if column == data["primary"][row]:
                        role = "focal"
                    elif column == data["secondary"][row]:
                        role = "second"
                    adjusted = native_global[row].copy()
                    adjusted[columns] = replacements[row]
                    writer.writerow((
                        snapshot, name, data["clip_id"][row], data["group_id"][row], data["domain"][row],
                        float(data["start_sec"][row]), float(data["end_sec"][row]), bool(data["overlap"][row]),
                        int(column), data["labels_names"][column], role, status(data, row, column, weak),
                        quality[row] if quality is not None else "", "removed" if original[row, j] else "added",
                        f"{expit(raw[row, j]):.7f}", f"{expit(replacements[row, j]):.7f}",
                        1 + np.count_nonzero(native_global[row] > raw[row, j]),
                        1 + np.count_nonzero(adjusted > replacements[row, j]),
                    ))


def fit(data_path, weights_path, report_path, scores_path, review_path):
    if len({path.resolve() for path in (data_path, weights_path, report_path, scores_path, review_path)}) != 5:
        raise ValueError("Development input and output paths must be distinct")
    data = load_data(data_path, ("train", "tune", "calibration"))
    if "labels" not in data:
        raise ValueError("Training requires explicitly verified labels")
    all_splits = {name: np.flatnonzero(data["split"] == name) for name in ("train", "tune", "calibration")}
    training = all_splits["train"]
    tune = metric_rows(data, all_splits["tune"])
    calibration = metric_rows(data, all_splits["calibration"])
    natural_train = metric_rows(data, training)
    if not len(natural_train) or not len(tune) or not len(calibration):
        raise ValueError("Each development split needs non-counterfactual audio")
    weak = [set(json.loads(names)) for names in data["weak"]]
    columns = train_columns(data, training)
    print(f"Development: {len(training)} training windows, {len(tune)} tune, {len(calibration)} calibration, "
          f"{len(columns)} species with verified positive and negative training support", flush=True)
    verified_pairs = pair_summary(data, training, data["logits"][:, :0], ())
    supported_pairs = sum(len(pair_terms(data, pair_rows(data, training), column)[0]) for column in columns)
    variants = [
        variant for variant in VARIANTS
        if all(family in data["acoustic_families"] for family in variant.families)
        and (not variant.paired or supported_pairs > 0)
    ]
    penalties, oof, known_oof, cv = cross_validate(data, training, columns, variants)
    models = {OFFSET: {"columns": columns}}
    models.update({
        variant.name: fit_variant(data, training, columns, variant, penalties[variant.name])
        for variant in variants
    })
    raw = {name: raw_correction(data, model) for name, model in models.items()}
    oof[OFFSET] = data["logits"][:, columns]
    ema_positions, temporal_support = continuation_support(data, natural_train, columns)
    if len(ema_positions) and cv["known_natural_labels"]:
        parent = min((name for name in models if name != OFFSET), key=lambda name: (
            cv["bce"][name][penalties[name]]
        ))
        models["ema"] = {**models[parent], "ema_positions": ema_positions}
        raw["ema"] = raw_correction(data, models["ema"])
        oof["ema"] = ema_scores(data, oof[parent], ema_positions)
        penalties["ema"] = penalties[parent]
        temporal_support.update({"ema_parent": parent, "ema_memory": EMA_MEMORY})
    tune_native = metrics(data, tune, data["logits"][tune], weak)
    tune_results = {NATIVE: tune_native}
    phone_tune = tune[np.char.startswith(data["domain"][tune].astype(str), "phone-")]
    phone_native = metrics(data, phone_tune, data["logits"][phone_tune], weak)
    phone_results = {NATIVE: phone_native}
    provisional = {}
    offset_oof = {}
    for name in models:
        offsets, offset_oof[name] = choose_offset(data, natural_train, columns, oof[name], known_oof, weak)
        provisional[name] = raw[name] + offsets
        tune_results[name] = metrics(data, tune, adjusted_rows(data, tune, columns, provisional[name], 0), weak)
        phone_results[name] = metrics(
            data, phone_tune, adjusted_rows(data, phone_tune, columns, provisional[name], 0), weak
        )
    eligible = [
        name for name in models
        if cv["known_natural_labels"] and meets_constraints(tune_results[name], tune_native)
        and tune_results[name]["second"] > tune_native["second"]
        and phone_results[name]["focal"] >= phone_native["focal"]
        and phone_results[name]["focal_detected_windows"] >= phone_native["focal_detected_windows"]
    ]
    choice = max(eligible, key=lambda name: ranking(tune_results[name])) if eligible else NATIVE

    calibration_known = data["labels"][:, columns] != -1
    frozen_results = {NATIVE: tune_native}
    calibrated = {}
    for name, model in models.items():
        offset, calibrated[name] = choose_offset(data, calibration, columns, raw[name], calibration_known, weak)
        model["offset"] = offset
        frozen_results[name] = metrics(data, tune, adjusted_rows(data, tune, columns, raw[name], offset), weak)
    freezes_safely = choice == NATIVE or calibrated[choice]["valid"]
    no_calibration_effect = choice == OFFSET and not np.any(models[OFFSET]["offset"])
    selected = choice if freezes_safely else NATIVE
    freeze_reason = "calibration_safety_fallback" if not freezes_safely else (
        "no_development_gain_under_constraints" if choice == NATIVE else "development_gain"
    )
    if no_calibration_effect:
        selected = NATIVE
        freeze_reason = "no_supported_calibration_effect"

    weights = {
        **{field: data[field] for field in (
            "labels_names", "taxonomy", "acoustic_names", "acoustic_families", *ARTIFACT_FIELDS
        ) if field in data},
        "version": np.array(1), "variants": np.asarray(list(models)), "selected": np.array(selected),
        "embedding_size": np.array(data["embeddings"].shape[1]), "threshold": np.float32(THRESHOLD),
        "penalties": np.array([penalties.get(name, 0.0) for name in models]),
    }
    for name, model in models.items():
        weights.update({f"{name}__{field}": value for field, value in model.items()})

    report = {
        "selected": selected, "tune_choice_before_calibration": choice, "reason": freeze_reason,
        "native_signal": "Inverse-sigmoid representation of the native BirdNET+ scores on original 5-second audio",
        "feature_roles": {
            "class_specific": (
                "The native BirdNET+ logit for the species enters with fixed coefficient one. Every fitted "
                "species has its own residual direction over the embedding and optional acoustic descriptors, "
                "intercept and shrunk calibration offset. Each final logit has its own sigmoid."
            ),
            "shared_between_classes": (
                f"The {data['embeddings'].shape[1]}-dimensional frozen embedding and all enabled "
                "time, spectrum, contour and quality "
                "descriptors describe the same input window. The scaler is shared across species within a branch; "
                "tonal tracks are proposed from that audio before species scoring."
            ),
            "grouping_only": "Domain, device, site, author and source metadata identify splits or report strata.",
        },
        "input_sha256": file_sha256(data_path),
        "trainer_sha256": file_sha256(Path(__file__)),
        "model_provenance": {field: data[field].item() for field in ARTIFACT_FIELDS if field in data},
        "operating_probability": THRESHOLD,
        "selection_rule": (
            "On tune with OOF offsets, increase second detections on simultaneous annotated pairs; "
            "focal and full pair detections cannot fall, including focal detections outside confirmed overlaps. "
            "Verified false, unmatched and total uncertain events cannot rise. "
            "The phone subset separately protects focal detections both in confirmed overlaps and all verified windows. "
            "Ties prefer more full pairs, more focal, fewer verified false and unmatched events, then model order. "
            "The chosen branch must pass absolute safety constraints on the calibration split or revert to native."
        ),
        "event_rule": (
            "Merge adjacent proposals for the same species and recording; any verified positive makes it matched, "
            "entirely verified negatives count false, otherwise weak recording labels count weak and "
            "remaining events are unmatched. Unmatched is not a verified false positive."
        ),
        "split": {name: describe(data, rows) for name, rows in all_splits.items()},
        "trainable_species": data["labels_names"][columns].tolist(),
        "diagnostic_features_excluded": list(DIAGNOSTIC_ACOUSTIC),
        "trained_acoustic_features": {
            name: data["acoustic_names"][model["feature_indices"]].tolist()
            for name, model in models.items() if "feature_indices" in model
        },
        "min_support": {"positive_windows": MIN_POSITIVE, "negative_windows": MIN_NEGATIVE,
                        "independent_groups_per_label": MIN_GROUPS},
        "training_pairs": verified_pairs,
        "counterfactual_in_sample_descriptive": {
            NATIVE: verified_pairs,
            **{name: pair_summary(data, training, raw[name] + model["offset"], columns)
               for name, model in models.items()},
        },
        "trainable_pair_targets": supported_pairs,
        "pair_loss_weights": {"target": PAIR_WEIGHT, "dominant": STABILITY_WEIGHT},
        "contiguous_train_support": temporal_support,
        "cv": cv,
        "oof_offset_fit": offset_oof,
        "tune_selection_metrics": tune_results,
        "tune_phone_focal_guard": phone_results,
        "final_calibration": calibrated,
        "tune_after_freeze_descriptive": frozen_results,
        "tune_by_domain_descriptive": {
            domain: {
                NATIVE: metrics(data, selected_rows, data["logits"][selected_rows], weak),
                **{name: metrics(data, selected_rows, adjusted_rows(
                    data, selected_rows, columns, raw[name], model["offset"]
                ), weak) for name, model in models.items()},
            }
            for domain in np.unique(data["domain"][tune])
            for selected_rows in (tune[data["domain"][tune] == domain],)
        },
        "tune_pair_diagnostics": {
            NATIVE: pair_summary(data, all_splits["tune"], data["logits"][:, :0], ()),
            **{name: pair_summary(data, all_splits["tune"], provisional[name], columns) for name in models},
        },
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save_scores(scores_path, data, weights, provisional)
    review_snapshots = {
        "selection": provisional,
        "frozen": {name: raw[name] + model["offset"] for name, model in models.items()},
    }
    write_review(review_path, data, tune, review_snapshots, columns, weak)
    write_npz(weights_path, weights)
    metrics_to_print = (
        "focal", "second", "both", "verified_false_events", "unmatched_events", "uncertain_events"
    )
    print(json.dumps({
        "selected": selected, "reason": freeze_reason, "species": len(columns),
        "tune": {name: {metric: values[metric] for metric in metrics_to_print}
                 for name, values in tune_results.items()},
    }, ensure_ascii=False))


def file_sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    train = commands.add_parser("fit", help="Fit only on a development cache with separate train, tune, calibration")
    score = commands.add_parser("score", help="Score every frozen branch without fitting or modifying the weights")
    for command in (train, score):
        command.add_argument("--data", type=Path, required=True)
        command.add_argument("--weights", type=Path, required=True)
    train.add_argument("--report", type=Path, required=True)
    train.add_argument("--scores", type=Path, required=True)
    train.add_argument("--review", type=Path, required=True)
    score.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "fit":
        fit(args.data, args.weights, args.report, args.scores, args.review)
    else:
        if args.output.resolve() in (args.data.resolve(), args.weights.resolve()):
            raise ValueError("Score output must differ from the feature input and frozen weights")
        data = load_data(args.data)
        save_scores(args.output, data, load_weights(args.weights))


if __name__ == "__main__":
    main()
