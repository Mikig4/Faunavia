"""Reconcile former scientific names using pinned Cornell eBird species checklists."""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = {
    "14c44b5ae2828465997e03c1e5499a80419eaa15":"e53de643b5ec1fcc1ad521e8963e8b6cd82517ea0d2cd54a195bac0ad5a9aa0f",
    "1a5687bb3349eb91144309c910fa769895b0e8d9":"10edd07fa6c593bdeea3039a1eec56eaae8c92cf6cb2560964c2ed3a46673dd7",
    "20f47c626b9c5068be2a791625f8c308eda5a697":"a0c3b564492019bd946de8dacbe9c3abc779b734f7a014847ac73f3170ad7ab6",
    "7b628f3fe24df71f046b576b3514fbc60141b005":"9ae17587889b6cbfacf9851b9023985f1cacdf91d2f74e061f0bafe6d56db2b6",
    "d05ca525836f2354c3edfcb9740636a6dbc6a116":"8b9743ca323f971e6d37275025ecdca71e724d8d5761d846c27bb2789dc1ec97",
}


def species(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Different eBird release in {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [r for r in csv.DictReader(stream) if r["category"] == "species"]


def build(folder, output):
    release = json.loads((HERE/"inputs.json").read_text(encoding="utf-8"))["taxonomy.csv"]
    current = species(folder/"taxonomy.csv", release["sha256"])
    by_code = {r["species_code"]: r for r in current}
    names = {r["scientific_name"] for r in current}
    history = defaultdict(list)
    for commit, checksum in OLD.items():
        for r in species(folder/f"{commit}-taxonomy.csv", checksum):
            if r["scientific_name"] not in names:
                history[r["scientific_name"]].append((commit, r))
    with output.open("w", encoding="utf-8", newline="") as stream:
        w = csv.writer(stream, lineterminator="\n")
        w.writerow(["source_name","scientific_name","species_code","taxon_concept_id","evidence","checklist_commits"])
        for name, entries in sorted(history.items()):
            codes = {r["species_code"] for _, r in entries}
            if len(codes) != 1:
                continue
            now = by_code.get(next(iter(codes)))
            if not now or not now["taxon_concept_id"]:
                continue
            concepts = {r["taxon_concept_id"] for _, r in entries if r.get("taxon_concept_id")}
            if concepts:
                if concepts != {now["taxon_concept_id"]}:
                    continue
                evidence = "same_taxon_concept_and_species_code"
            else:
                if any((r["common_name"], r["order"]) != (now["common_name"], now["order"]) for _, r in entries):
                    continue
                evidence = "same_species_code_english_name_and_order"
            w.writerow([name, now["scientific_name"], now["species_code"], now["taxon_concept_id"],
                        evidence, " | ".join(sorted({commit for commit,_ in entries}))])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Contains taxonomy.csv and one <commit>-taxonomy.csv per previous checklist")
    cli.add_argument("--output", type=Path, default=HERE/"corpus10k_taxonomy_aliases.csv")
    args = cli.parse_args()
    build(args.folder, args.output)
