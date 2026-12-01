"""Join reviewed sound descriptions in Naturalis recordist notes to the phone corpus."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
import os
from pathlib import Path
import re
import zipfile

from corpus10k_xc import HERE, WORK, archive_rows, recordist_notes


TERMS = {
    "wind": r"wind(?:y|noise|schutz|geräusch\w*)?|breeze|vento|viento|vent|rafales?",
    "road_traffic": r"traffic|trafic|tráfico|tráfego|traffico|verkehr\w*|car\s+horn\w*"
                    r"|(?:passing|passing-by)\s+(?:car|truck|lorry|bus|vehicle)\w*"
                    r"|trucks?\s+going\s+by|voiture\w+|autoverkeer",
    "human_voice": r"voices?|people\s+(?:talk\w*|speak\w*|chat\w*|laugh\w*|shout\w*)"
                   r"|human speech|conversation\w*|voix|voce|voci|voces?|vozes?|stimmen?"
                   r"|kindergeschrei|gespräche?|sprech\w+|sprechende|hablando|parlando",
    "insects": r"insects?|insectes?|insectos?|insetti?|insekten?|cicad\w+|cricket\w*"
               r"|grasshopper\w*|siricote|katydid\w*|heuschrecken?|grill\w+|cigarr\w+",
    "motor_machinery": r"engines?|motors?|moteur\w*|motore|motoren|motores|tractors?|tracteur\w*"
                       r"|chainsaws?|lawn\s?mowers?|tondeuse\w*|Rasenmäher|maschine\w*"
                       r"|machines?|maschinengeräusch\w*",
    "aircraft": r"aircraft|airplanes?|aeroplanes?|planes?|helicopter\w*|flieger\w*|flugzeug\w*"
                r"|avión|aviones|aereo|avion\w*|avião",
    "water": r"(?:running|flowing|rushing|splashing)\s+water|stream|river|waterfall|surf"
             r"|ruisseau|torrent|fließ\w*\s+wasser|bachrauschen|wasserrauschen"
             r"|acqua\s+(?:corrente|che\s+scorre)|río|riacho",
    "rain": r"rain|raindrops?|regen|pluie|pioggia|lluvia|chuva",
    "handling": r"handling\s+noise|rustl\w*|footsteps?|microphone\s+handling|geräusch\w*"
                r"|manipulation|pas\s+sur|bruit\s+de\s+pas|schritte|步声",
    "nonbird_animals": r"(?:dog\w*\s+bark\w*|barking\s+dog\w*|dogs?|chiens?|aboiement\w*"
                       r"|hund\w*|frosch\w*|frogs?|grenouill\w*|sapos?|rane|boar|wild\s+pig)",
    "music": r"music|musik|musique|música|musica|radio",
    "tonal_hum": r"(?:persistent|constant|background|electrical)\s+hum",
    "rail_traffic": r"train\s+(?:traffic|noise)|rail(?:way|road)\s+noise",
    "drone": r"drone\w*",
    "vegetation": r"falling\s+leaves|trees\s+bending|rustling\s+leaves",
}
KEYWORDS = {category: re.compile(rf"\b(?:{words})\b", re.I) for category, words in TERMS.items()}
SENTENCES = re.compile(r"(?<=[.!?])\s+|[\r\n]+|<br\s*/?>", re.I)
FILTER_HINT = re.compile(
    r"\b(?:filter\w*|noise\s*reduction|high[- ]?pass|low[- ]?pass|denois\w*"
    r"|bruit\s+réduit|réduction\s+du\s+bruit|filtro\w*|filtrag\w*|filtr\w*"
    r"|reducción\s+de\s+ruido|baja\s+frecuencia|Rauschunterdrückung)\b", re.I)
INVENTORY_COLUMNS = ("materialized", "audio_file", "audio_member", "audio_sha256")
EXPORT_COLUMNS = ("id", "category", "language", "evidence", "filter_status", "filter_evidence",
                  "source_url", "archive_row", "recordist", "focal_species", "background_species",
                  "core_plan", *INVENTORY_COLUMNS)


def phone_sources(catalogues, plans):
    phones = {}
    plan_ids = defaultdict(set)
    for path in [*catalogues, *plans]:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                identifier = row["id"]
                if not re.fullmatch(r"XC\d+", identifier) or not row.get("phone_family"):
                    continue
                if row.get("playback_used") == "yes" or row.get("possible_software_identification_in_remarks"):
                    continue
                phones[identifier] = row
                if path in plans:
                    plan_ids[identifier].add(path.name)
    return phones, plan_ids


def materialized_inventory(path, root):
    available = {}
    archives = {}
    open_inventory = gzip.open if path.suffix == ".gz" else Path.open
    with open_inventory(path, "rt", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["phone"] != "True" or not re.fullmatch(r"XC\d+", row["id"]):
                continue
            media = root / row["file"]
            if not row["file"] or not media.is_file() or not row["sha256"]:
                continue
            if row["member"]:
                if media not in archives:
                    with zipfile.ZipFile(media) as bundle:
                        archives[media] = set(bundle.namelist())
                if row["member"] not in archives[media]:
                    continue
            available[row["id"]] = dict(materialized="yes", audio_file=row["file"],
                                        audio_member=row["member"], audio_sha256=row["sha256"])
    return available


def find_candidates(archive, phones, plan_ids, audio):
    candidates = []
    with zipfile.ZipFile(archive) as source:
        for occurrence in archive_rows(source, "Occurrence.txt"):
            identifier = occurrence["catalogNumber"]
            phone = phones.get(identifier)
            if not phone or not occurrence["fieldNotes"]:
                continue
            note, _, playback = recordist_notes(occurrence["fieldNotes"])
            if playback == "yes":
                continue
            for fragment in (part.strip() for part in SENTENCES.split(note)):
                categories = [category for category, pattern in KEYWORDS.items() if pattern.search(fragment)]
                if categories:
                    candidates.append(dict(id=identifier, fragment=fragment, categories=categories,
                                           filter_hint=bool(FILTER_HINT.search(note)), note=note,
                                           source_url=phone["observation_url"],
                                           archive_row=phone["archive_row"],
                                           recordist=phone["recordist"], focal_species=phone["focal_species"],
                                           background_species=phone["background_species"],
                                           core_plan=sorted(plan_ids[identifier]),
                                           **audio.get(identifier, dict(materialized="no"))))
    return candidates


def export_reviews(review_path, candidates, output):
    notes = {row["id"]: row for row in candidates}
    seen = set()
    rows = []
    with review_path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            identifier = row["id"]
            note = notes[identifier]
            key = identifier, row["category"], row["evidence"]
            if (key in seen or row["category"] not in KEYWORDS or not row["evidence"]
                    or row["evidence"] not in note["note"] or (
                        row["filter_evidence"] and row["filter_evidence"] not in note["note"])):
                raise ValueError(f"Unverified or duplicate report for {identifier}")
            if row["filter_status"] not in {"declared_applied", "explicitly_unfiltered", "not_declared"}:
                raise ValueError(f"Unexpected filtration status for {identifier}")
            if bool(row["filter_evidence"]) == (row["filter_status"] == "not_declared"):
                raise ValueError(f"Missing or unexpected filtration evidence for {identifier}")
            seen.add(key)
            combined = {**note, **row}
            for key in ("background_species", "core_plan"):
                combined[key] = " | ".join(combined[key])
            rows.append(combined)
    rows.sort(key=lambda row: (row["materialized"] != "yes", int(row["id"][2:]), row["category"]))
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=EXPORT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(dict(annotations=len(rows), source_ids=len({r["id"] for r in rows}),
                          materialized_ids=len({r["id"] for r in rows if r["materialized"] == "yes"}),
                          categories=Counter(r["category"] for r in rows)), ensure_ascii=False))


def main():
    root = Path(os.environ["LOCALAPPDATA"]) / "Faunavia/datasets/uccelli-10k"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=WORK / "naturalis.dwca.zip")
    parser.add_argument("--inventory", type=Path, default=root / "catalogo-generale.csv")
    parser.add_argument("--root", type=Path, default=root)
    parser.add_argument("--plans", nargs="+", type=Path,
                        default=sorted((root / "fonti").glob("telefoni*.jsonl.gz")))
    parser.add_argument("--candidates", type=Path, default=WORK / "recordist-noise-candidates.jsonl")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "corpus10k_xc_noise_annotations.csv")
    args = parser.parse_args()
    catalogues = [HERE / name for name in ("corpus10k_xc_catalogue.jsonl.gz",
                                          "corpus10k_xc_remarks.jsonl.gz",
                                          "corpus10k_xc_device_extra.jsonl.gz")]
    phones, plan_ids = phone_sources(catalogues, args.plans)
    audio = materialized_inventory(args.inventory, args.root)
    candidates = find_candidates(args.archive, phones, plan_ids, audio)
    candidates.sort(key=lambda row: (row["materialized"] != "yes", not bool(row["core_plan"]),
                                     not bool(row["background_species"]), int(row["id"][2:])))
    with args.candidates.open("w", encoding="utf-8") as stream:
        for index, row in enumerate(candidates, 1):
            row["candidate_number"] = index
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(dict(eligible_phones=len(phones), keyword_fragments=len(candidates),
                          parent_ids=len({row["id"] for row in candidates}),
                          materialized_fragments=sum(row["materialized"] == "yes" for row in candidates))))
    if args.review:
        export_reviews(args.review, candidates, args.output)


if __name__ == "__main__":
    main()
