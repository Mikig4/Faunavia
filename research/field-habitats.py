"""Export Faunavia habitat affinities from BIRDBASE v2025.1 (CC BY 4.0).

Use the original Figshare workbook. See habitat-faunavia.md for the source,
attribution, ranking rule and limits. Requires openpyxl.
"""
import argparse
import hashlib
from pathlib import Path
import re

from openpyxl import load_workbook


ORIGINAL = "cccb01fe229c7b39156639e001098b29880fa1c91d294c17cb74a4a76381276b"
CREDIT = (
    "# Derived by Faunavia from BIRDBASE v2025.1, Şekercioğlu et al. (2025)\n"
    "# https://doi.org/10.6084/m9.figshare.27051040.v1 CC BY 4.0 https://creativecommons.org/licenses/by/4.0/\n"
    "# 2026-12-14. Top three ranked habitats grouped into flags. See research/habitat-faunavia.md\n"
)
# Match headings, not column order. RV and C have a different order in the legend.
GROUPS = {
    1: ("F", "BM", "WD"),
    2: ("RV", "W"),
    4: ("SV", "G", "PL"),
    8: ("A",),
    16: ("C", "SE"),
    32: ("SH",),
    64: ("R",),
}


def affinities(sheet):
    rows = sheet.iter_rows(min_row=2, max_col=47, values_only=True)
    headings = next(rows)
    columns = {bit: tuple(headings.index(code) for code in codes) for bit, codes in GROUPS.items()}
    names = {}
    groups = 0
    for row in rows:
        if not row[2] or row[15] in {"EX", "EW", "CR (PE)", "CR (PEW)"}:
            continue
        flags = sum(bit for bit, positions in columns.items()
                    if any(row[i] in (1, 2, 3) for i in positions))
        if not flags:
            continue
        groups += 1
        # The source aligns alternative authorities on the same row. Never infer synonyms.
        for name in {s.strip().lower() for s in row[2:7] if s}:
            if not re.fullmatch(r"[a-z]+ [a-z]+", name) or name in names:
                raise ValueError(f"Unexpected or ambiguous name: {name}")
            names[name] = flags
    return groups, names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if hashlib.sha256(args.workbook.read_bytes()).hexdigest() != ORIGINAL:
        raise ValueError("Expected the original BIRDBASE v2025.1 workbook")
    workbook = load_workbook(args.workbook, read_only=True, data_only=True)
    try:
        groups, names = affinities(workbook["Data"])
    finally:
        workbook.close()
    content = CREDIT + "".join(f"{name}\t{names[name]}\n" for name in sorted(names))
    args.output.write_bytes(content.encode("utf-8"))
    print(f"{groups} rows, {len(names)} scientific names")
    print(hashlib.sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
