"""Drift report: how different are a day's model inputs from the validation period?

Reference = features_history (January to March 2026, the period the risk bands were set on).
For each feature it computes PSI (population stability index): split the reference values into
bins, then compare the share of rows in each bin on the chosen day. 0 means identical.
A common rule of thumb (a convention, not a law): under 0.1 stable, 0.1 to 0.25 some shift,
above 0.25 large shift. Missing values get their own bin.

Read-only. Run from the repo root, inside the drivewatch-ml Docker image:
    python src/pipeline/drift.py --dates 2026-06-30 2026-07-01
"""
import argparse
import datetime as dt
import json

import numpy as np

DB_PATH = "data/gold/drivewatch.duckdb"
FEATURES_FILE = "reports/selected_features_25.txt"
BANDS_FILE = "reports/risk_bands_v2.json"  # model version 2
QUANTILES = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 0.999]
FLOOR = 1e-4  # smallest share used for a bin, so an empty bin does not give infinity


def bin_edges(reference):
    """Bin edges from the reference values. Repeated quantiles (mostly-zero counters) merge."""
    present = reference[~np.isnan(reference)]
    return np.unique(np.quantile(present, QUANTILES)) if present.size else np.array([])


def bin_shares(values, edges):
    """Share of rows per bin. A value equal to an edge goes below it; missing is the last bin."""
    index = np.searchsorted(edges, values, side="left")
    index[np.isnan(values)] = len(edges) + 1
    return np.bincount(index, minlength=len(edges) + 2) / len(values)


def psi(reference_shares, current_shares):
    r = np.clip(reference_shares, FLOOR, None)
    c = np.clip(current_shares, FLOOR, None)
    return float(np.sum((c - r) * np.log(c / r)))


def column(con, name, table, where="TRUE"):
    frame = con.execute(f"SELECT CAST({name} AS DOUBLE) AS v FROM {table} WHERE {where}").df()
    return frame["v"].to_numpy(dtype="float64", na_value=np.nan)


def main():
    import duckdb

    from_args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    from_args.add_argument("--dates", nargs="+", required=True, type=dt.date.fromisoformat)
    args = from_args.parse_args()

    with open(FEATURES_FILE, encoding="utf-8") as fh:
        names = [t for line in fh if not line.startswith("#") for t in line.replace(",", " ").split()]
    with open(BANDS_FILE) as fh:
        usual_high = json.load(fh)["stats"]["high"]["share_flagged"]

    con = duckdb.connect(DB_PATH, read_only=True)
    for day in args.dates:
        total, high = con.execute(
            "SELECT COUNT(*), COUNT(*) FILTER (WHERE risk_band = 'high') FROM fleet_scores WHERE date = ?",
            [day]).fetchone()
        if total == 0:
            raise SystemExit(f"{day} has no scores; run daily.py for it first")
        print(f"{day}: {total:,} drives, high band {high / total:.2%} "
              f"({high / total / usual_high:.2f} times the validation share {usual_high:.2%})")

    print(f"\n{'PSI by feature':<28}" + "".join(f"{str(d):>12}" for d in args.dates))
    rows = []
    for name in names:
        reference = column(con, name, "features_history")
        edges = bin_edges(reference)
        ref_shares = bin_shares(reference, edges)
        values = [psi(ref_shares, bin_shares(column(con, name, "features_scoring", f"date = DATE '{d}'"), edges))
                  for d in args.dates]
        rows.append((name, values))
    for name, values in sorted(rows, key=lambda r: -r[1][-1]):
        print(f"{name:<28}" + "".join(f"{v:>12.3f}" for v in values))

    for label, low in (("above 0.25", 0.25), ("above 0.10", 0.10)):
        print(f"\nFeatures {label:<12}" + "".join(
            f"{sum(r[1][i] > low for r in rows):>10}" for i in range(len(args.dates))), end="")
    print()
    con.close()


if __name__ == "__main__":
    main()
