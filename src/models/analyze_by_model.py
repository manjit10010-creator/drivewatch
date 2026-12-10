"""Compare two LightGBM models drive model by drive model on the VALIDATION period (read-only).

Old = by default the version 1 model trained on the 3 development models (data/models/final_s1.txt).
New = by default a model trained on the full fleet (data/models/lgbm_all_s1.txt).
Any two saved models work (--old, --new), also ones that use the manufacturer column; name them in the
table with --old-label and --new-label and in the file names with --tag.

For each model the same global alert threshold is used (the score that only 1% of ALL healthy
drive-days reach, found separately for each model), so you can see where alerts and misses happen:
  recall   share of the failing drive-days that reach the threshold
  FA%      share of the HEALTHY drive-days of that drive model that reach the threshold
  PR-AUC   only where there are at least --min-pos positives

Groups: DEV3 (the three development models), OTHER (all other models that have failures),
NOFAIL (models with no failures in validation, mostly SSDs and boot drives: only false alarms can show).
The test month is never read (validation dates only). Writes reports/by_model_<tag>.txt and .json.

Run from the repo root, inside the drivewatch-ml Docker image:
    python src/models/analyze_by_model.py
"""
import argparse
import json
import time

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from dataset import VAL, chunk_ranges, connect, load_chunk
from train_lgbm import load_feature_list

DEV = {"TOSHIBA MG07ACA14TA", "ST12000NM0008", "TOSHIBA MG08ACA16TA"}


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--table", default="features_daily_all")
    p.add_argument("--features-file", default="reports/selected_features_25.txt")
    p.add_argument("--old", default="data/models/final_s1.txt")
    p.add_argument("--new", default="data/models/lgbm_all_s1.txt")
    p.add_argument("--min-pos", type=int, default=20, help="PR-AUC only for groups with at least this many positives")
    p.add_argument("--top", type=int, default=25, help="how many drive models to list (most positives first)")
    p.add_argument("--tag", default="all_s1", help="used in the output file names")
    p.add_argument("--old-label", default="old", help="short name of the --old model in the table")
    p.add_argument("--new-label", default="new", help="short name of the --new model in the table")
    return p.parse_args()


def summarize(y, scores, thr, min_pos):
    """Rows, positives and, per model: PR-AUC, recall and false-alarm rate at that model's threshold."""
    out = {"rows": int(len(y)), "positives": int(y.sum())}
    for name, s in scores.items():
        healthy = y == 0
        entry = {"false_alarm": float((s[healthy] >= thr[name]).mean()) if healthy.any() else None,
                 "recall": float((s[~healthy] >= thr[name]).mean()) if (~healthy).any() else None,
                 "pr_auc": float(average_precision_score(y, s)) if out["positives"] >= min_pos else None}
        out[name] = entry
    return out


def fmt(v, kind):
    if v is None:
        return "-"
    return f"{v:.1%}" if kind == "pct" else (f"{v:.3f}" if kind == "rec" else f"{v:.4f}")


def main():
    args = parse_args()
    t0 = time.time()
    con = connect()
    feats = load_feature_list(args.features_file)
    boosters = {"old": lgb.Booster(model_file=args.old), "new": lgb.Booster(model_file=args.new)}
    for b in boosters.values():  # load every column either model uses (e.g. manufacturer)
        feats = feats + [f for f in b.feature_name() if f not in feats]

    cats = [r[0] for r in con.execute(f"SELECT DISTINCT model FROM {args.table} ORDER BY model").fetchall()]
    codes, ys = [], []
    scores = {k: [] for k in boosters}
    for a, b in chunk_ranges(*VAL):
        df = load_chunk(con, args.table, feats, a, b)
        if df.empty:
            continue
        codes.append(pd.Categorical(df["model"], categories=cats).codes.astype("int16"))
        ys.append(df["label"].to_numpy().astype("int8"))
        for name, booster in boosters.items():
            X = df[booster.feature_name()].copy()
            for c in X.columns:
                if not pd.api.types.is_numeric_dtype(X[c]):
                    X[c] = X[c].astype("category")  # LightGBM matches the categories it was trained with
            scores[name].append(booster.predict(X, raw_score=True).astype("float32"))
        print(f"  scored {a}..{b}: {len(df):,} rows  [{time.time() - t0:.0f}s]")
    codes, y = np.concatenate(codes), np.concatenate(ys)
    scores = {k: np.concatenate(v) for k, v in scores.items()}
    print(f"Validation: {len(y):,} rows, {int(y.sum()):,} positives ({y.mean():.4%})")

    thr = {k: float(np.quantile(s[y == 0], 0.99)) for k, s in scores.items()}
    print("Threshold = score that 1% of all healthy drive-days reach:", {k: round(v, 4) for k, v in thr.items()})

    groups = pd.DataFrame({"c": codes}).groupby("c").indices
    by_model = {cats[c]: idx for c, idx in groups.items()}
    pos_of = {m: int(y[idx].sum()) for m, idx in by_model.items()}
    dev = [m for m in by_model if m in DEV]
    other = [m for m in by_model if m not in DEV and pos_of[m] > 0]
    nofail = [m for m in by_model if pos_of[m] == 0]

    def pick(models):
        idx = np.concatenate([by_model[m] for m in models]) if models else np.empty(0, dtype="int64")
        return summarize(y[idx], {k: s[idx] for k, s in scores.items()}, thr, args.min_pos)

    rows = {"ALL": summarize(y, scores, thr, args.min_pos),
            "DEV3": pick(dev), f"OTHER ({len(other)} models)": pick(other), f"NOFAIL ({len(nofail)} models)": pick(nofail)}
    listed = sorted(other + dev, key=lambda m: -pos_of[m])[:args.top]
    for m in listed:
        idx = by_model[m]
        rows[m] = summarize(y[idx], {k: s[idx] for k, s in scores.items()}, thr, args.min_pos)

    head = (f"{'group / model':<30}{'rows':>12}{'pos':>8} | {'PR-AUC':>8}{'recall':>8}{'FA%':>8} ({args.old_label})"
            f" | {'PR-AUC':>8}{'recall':>8}{'FA%':>8} ({args.new_label})")
    lines = [head]
    for name, r in rows.items():
        o, n = r["old"], r["new"]
        lines.append(f"{name:<30}{r['rows']:>12,}{r['positives']:>8,} | "
                     f"{fmt(o['pr_auc'], 'pr'):>8}{fmt(o['recall'], 'rec'):>8}{fmt(o['false_alarm'], 'pct'):>8}"
                     f"           | {fmt(n['pr_auc'], 'pr'):>8}{fmt(n['recall'], 'rec'):>8}{fmt(n['false_alarm'], 'pct'):>8}")
    lines.append("")
    lines.append("recall and FA% use one threshold per LightGBM model (old, new): the score that only 1% of ALL")
    lines.append("healthy drive-days reach. FA% = share of that row's healthy drive-days at or above it.")
    report = "\n".join(lines)
    print("\n" + report)

    base = f"reports/by_model_{args.tag}"
    with open(base + ".txt", "w", encoding="utf-8") as f:
        f.write(report + "\n")
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump({"thresholds": thr, "rows": rows}, f, indent=2)
    print(f"\nSaved {base}.txt and {base}.json  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
