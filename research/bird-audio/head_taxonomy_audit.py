"""Reconcile two Acadia reference names against saved event proposals only."""
from copy import deepcopy
import gzip
import json

from head_evaluate import LOCK, PREDICTIONS, RESULT, sha, totals

ALIASES = {
    "Dryobates villosus": "Leuconotopicus villosus",
    "Troglodytes hiemalis": "Nannus hiemalis",
}


def audit():
    stored = json.loads(RESULT.read_text(encoding="utf-8"))
    if sha(LOCK) != stored["lock_sha256"] or sha(PREDICTIONS) != stored["predictions_sha256"]:
        raise ValueError("This audit requires the original frozen event log")
    with gzip.open(PREDICTIONS, "rt", encoding="utf-8") as stream:
        original = [row for line in stream if (row := json.loads(line))["panel"] == "acadia_aru"]
    corrected = deepcopy(original)
    for row in corrected:
        row["truth"] = [ALIASES.get(name, name) for name in row["truth"]]
        for role in ("focal", "second"):
            if row[role] in ALIASES:
                name = ALIASES[row[role]]
                for branch in row["branches"].values():
                    # Acadia has one five-second interval per record. Event labels
                    # retain every above-threshold proposal, including ranks >5.
                    branch["target"][role]["hit"] = any(
                        name in window[2] for window in branch["windows"]
                    )
    fields = ("focal", "focal_n", "second", "second_n", "pair", "pair_n", "fp", "seconds")
    for variant, published in stored["panels"]["acadia_aru"]["variants"].items():
        if totals(original, variant) != published:
            raise ValueError(f"Unchanged event log does not reproduce {variant}")
        values = totals(corrected, variant)
        print(variant, {field: values[field] for field in fields})


if __name__ == "__main__":
    audit()
