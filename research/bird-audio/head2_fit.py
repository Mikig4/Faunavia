"""Repeat the frozen residual-head recipe with additional development audio."""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from head_evaluate import HERE, dump, sha
from head_features import save_arrays
from head_train import (ARTIFACT_FIELDS, fit, iter_logits, load_data, load_weights,
                        meets_constraints, metrics, validate_data)
from head2_focal import key

STATIC = {"labels_names", "taxonomy", "acoustic_names", "acoustic_families", *ARTIFACT_FIELDS}
REPORT = HERE / "head2-development-results.json"
WEIGHTS = HERE / "head2-weights.npz"


def build_development(paths, dest):
    baseline = json.loads((HERE / "head-development-manifest.json").read_text(encoding="utf-8"))
    if sha(paths[0]) != baseline["features"]["artifact_sha256"]:
        raise ValueError("First input must be the original frozen development set")
    probes = json.loads((HERE / "target-references.json").read_text(encoding="utf-8"))
    synthetic_authors = {key(p["author"]) for p in probes if p.get("probe")}
    inputs = []
    blocks = []
    for path in paths:
        data = load_data(path)
        mask = np.ones(len(data["split"]), dtype=bool)
        # Audio from the same contributor as a controlled mixture must not spill into another CV fold.
        for i in np.flatnonzero(data["domain"] == "CEB-focal-new"):
            source = json.loads(data["provenance"][i])
            if key(data["group_id"][i].removeprefix("XC/")) in synthetic_authors:
                mask[i] = False
            if not source["sha256"]:
                raise ValueError("Missing new XC fingerprint")
        blocks.append({field: values if field in STATIC else values[mask] for field,values in data.items()})
        inputs.append(dict(file=path.name, sha256=sha(path), kept=int(mask.sum()), excluded=int((~mask).sum())))
    common = set.intersection(*(set(b) for b in blocks))
    for name in STATIC:
        if name not in common or any(not np.array_equal(b[name], blocks[0][name]) for b in blocks[1:]):
            raise ValueError(f"Incompatible feature schema: {name}")
    combined = {k:blocks[0][k] if k in STATIC else np.concatenate([b[k] for b in blocks]) for k in sorted(common)}
    for tag in ("labels", "overlap_known", "quality", "provenance"):
        if tag not in combined:
            raise ValueError(f"Missing supervision metadata: {tag}")
    validate_data(combined)
    save_arrays(dest, combined)
    return inputs


def select_and_publish(merged, fitted_weights, report, inputs):
    data = load_data(merged)
    fresh = load_weights(fitted_weights)
    old = load_weights(HERE / "head-weights.npz")
    for field in STATIC | {"threshold", "embedding_size"}:
        if not np.array_equal(fresh[field], old[field]):
            raise ValueError(f"Prior control and expanded model differ on {field}")
    for k,v in old.items():
        if k.startswith("embedding__"):
            fresh["prior_" + k] = v
    names = list(fresh["variants"])
    for k in list(fresh):
        if k.startswith("embedding__"):
            field = k.removeprefix("embedding__")
            fresh["half_embedding__" + field] = fresh[k] * 0.5 if field in ("offset","coefficients") else fresh[k]
    fresh["variants"] = np.asarray(["prior_embedding", *names, "half_embedding"])
    fresh["penalties"] = np.r_[old["penalties"][list(old["variants"]).index("embedding")],
                               fresh["penalties"],fresh["penalties"][names.index("embedding")]]
    original_choice = str(fresh["selected"])
    weak = [set(json.loads(v)) for v in data["weak"]]
    outcomes, guarded = {}, {}
    for split in ("tune", "calibration"):
        ix = np.flatnonzero((data["split"] == split) & (data["pair_id"] == ""))
        part = {k:v if k in STATIC else v[ix] for k,v in data.items()}
        negatives = np.flatnonzero(part["domain"] == "phone-warblr-negative")
        phones = np.flatnonzero(np.isin(part["domain"], ["phone-lg","phone-xc","phone-lg-boxed"]))
        if not len(negatives) or not len(phones):
            raise ValueError("Missing phone development group")
        local_weak = [weak[i] for i in ix]
        outcomes[split], guarded[split] = {}, {}
        for name,values in iter_logits(part, fresh):
            outcomes[split][name] = metrics(part,negatives,values[negatives],local_weak)["verified_false_events"]
            if name in {"birdnet", original_choice, "half_embedding"}:
                guarded[split][name] = {
                    "all": metrics(part,np.arange(len(ix)),values,local_weak),
                    "positive_phones": metrics(part,phones,values[phones],local_weak),
                }
    def safe(name):
        for split in guarded:
            comp, native = guarded[split][name], guarded[split]["birdnet"]
            if outcomes[split][name] > outcomes[split]["birdnet"] or not meets_constraints(comp["all"],native["all"]):
                return False
            for value in ("second", "both", "focal_detected_windows"):
                if comp["positive_phones"][value] < native["positive_phones"][value]:
                    return False
        return guarded["tune"][name]["all"]["second"] > guarded["tune"]["birdnet"]["all"]["second"]
    fresh["selected"] = np.array(next((n for n in (original_choice,"half_embedding") if n!="birdnet" and safe(n)), "birdnet"))
    save_arrays(WEIGHTS, fresh)
    report["expanded"] = dict(components=inputs, merged_sha256=sha(merged),
        old_recipe_selection=original_choice, selected=str(fresh["selected"]), warblr_development_fp=outcomes, safety=guarded,
        prior_control_sha256=sha(HERE / "head-weights.npz"), weights_sha256=sha(WEIGHTS),
        windows_by_domain=dict(Counter(map(str,data["domain"]))),
        groups_by_domain={str(d):len(set(data["group_id"][data["domain"] == d])) for d in np.unique(data["domain"])})
    dump(REPORT, report)
    print("Selected",str(fresh["selected"]),"species",len(report["trainable_species"]),"FP",outcomes,flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work",type=Path)
    cli.add_argument("development", type=Path, nargs="+")
    args = cli.parse_args()
    merged = args.work / "expanded.npz"
    inputs = build_development(args.development, merged)
    core_report, core_weights = args.work / "fit.json", args.work / "fit-weights.npz"
    fit(merged, core_weights, core_report, args.work / "scores.npz", args.work / "review.csv")
    select_and_publish(merged, core_weights, json.loads(core_report.read_text(encoding="utf-8")), inputs)
