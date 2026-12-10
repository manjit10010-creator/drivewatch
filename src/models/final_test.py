"""ONE-TIME final test: the frozen production model (registry version 2) on the untouched test month.

Everything was fixed on validation BEFORE this run and nothing is tuned after it:
    model       models:/drivewatch-risk@production = version 2 (final2_base25_s1.txt, 25 features)
    bands       reports/risk_bands_v2.json (high >= 0.3464, medium >= 0.0632, set on validation)
    data        features_daily_all, scoring dates 2026-05-01..2026-05-31, all drive models, 30-day horizon
    measures    the same as validation: PR-AUC, ROC-AUC, recall at 1% / 0.1% false-alarm rate, weekly
                precision at 20/50/100, the business view (weekly replacement simulation against the rule
                smart_5 + smart_197 and random picks), plus recall and false alarms at the FROZEN band
                thresholds and a per-model breakdown.

It refuses to run if the report already exists (the test month is used once) or if the production model is
not version 2. Writes reports/final_test_v2.json and a text copy reports/final_test_v2.txt.

Run from the repo root, inside the drivewatch-ml Docker image, with the app stopped:
    python src/models/final_test.py
"""
import io
import json
import os
import sys
import time
from contextlib import redirect_stdout
from datetime import date

import duckdb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from evaluate import evaluate_scores, print_report
from final_model import simulate
from score_fleet import DB_PATH, date_chunks, load_production_model, predict
from train_lgbm import load_feature_list

TABLE = "features_daily_all"
TEST = (date(2026, 5, 1), date(2026, 5, 31))
EXPECTED_VERSION = 2
FEATURES_FILE = "reports/selected_features_25.txt"
BANDS_FILE = "reports/risk_bands_v2.json"
VALIDATION_REPORT = "reports/final2_base25_validation.json"
OUT_JSON = "reports/final_test_v2.json"
OUT_TXT = "reports/final_test_v2.txt"
KS = (20, 50, 100)
RANDOM_DRAWS = 20


class Tee(io.TextIOBase):
    """Print to the screen and keep a copy for the text report."""
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
        return len(s)

    def flush(self):
        for st in self.streams:
            st.flush()


def at_threshold(y, s, t):
    pos, neg = s[y == 1], s[y == 0]
    flagged = s >= t
    return {"threshold": float(t), "recall": float((pos >= t).mean()) if len(pos) else None,
            "false_alarm_rate": float((neg >= t).mean()) if len(neg) else None,
            "share_flagged": float(flagged.mean()), "precision": float(y[flagged].mean()) if flagged.any() else 0.0}


def run():
    t0 = time.time()
    for path in (OUT_JSON, OUT_TXT):
        if os.path.exists(path):
            raise SystemExit(f"{path} already exists: the test month has been used. Refusing to run it again.")

    booster, version = load_production_model()
    feats = booster.feature_name()
    if version != EXPECTED_VERSION:
        raise SystemExit(f"Production model is version {version}, not the frozen version {EXPECTED_VERSION}. Stopping.")
    if feats != load_feature_list(FEATURES_FILE):
        raise SystemExit(f"Model features differ from {FEATURES_FILE}. Stopping.")
    with open(BANDS_FILE) as fh:
        bands_file = json.load(fh)
    bands = bands_file["thresholds"]
    print("FROZEN SETUP")
    print(f"  model      drivewatch-risk version {version} ({len(feats)} features)")
    print(f"  bands      high >= {bands['high']:.4f}, medium >= {bands['medium']:.4f}  ({BANDS_FILE})")
    print(f"  data       {TABLE}, {TEST[0]}..{TEST[1]}, all drive models")

    con = duckdb.connect(DB_PATH, read_only=True)
    con.execute("SET threads=8")
    cols = ["date", "serial_number", "model", "label"] + feats
    parts = {k: [] for k in ("days", "serial", "model", "y", "s", "rule")}
    for a, b in date_chunks(*TEST):
        df = con.execute(f"SELECT {', '.join(cols)} FROM {TABLE} "
                         f"WHERE date BETWEEN DATE '{a}' AND DATE '{b}'").df()
        if df.empty:
            continue
        parts["days"].append((pd.to_datetime(df["date"]) - pd.Timestamp("1970-01-01")).dt.days.to_numpy("int64"))
        parts["serial"].append(df["serial_number"].to_numpy(object))
        parts["model"].append(df["model"].to_numpy(object))
        parts["y"].append(df["label"].to_numpy("int8"))
        parts["s"].append(predict(booster, df, feats).astype("float64"))
        r = df["smart_5_raw"].fillna(0).clip(lower=0) + df["smart_197_raw"].fillna(0).clip(lower=0)
        parts["rule"].append(np.log1p(r.to_numpy("float64")))
        print(f"  scored {a}..{b}: {len(df):,} rows  ({time.time() - t0:.0f}s)")
    con.close()
    days, serial_str, model, y, s, rule = (np.concatenate(parts[k]) for k in
                                           ("days", "serial", "model", "y", "s", "rule"))
    serials = pd.factorize(serial_str)[0]
    del serial_str
    print(f"\nTest set: {len(y):,} drive-days, {int(y.sum()):,} positives ({y.mean():.4%}), "
          f"{len(np.unique(serials)):,} drives, {len(np.unique(model))} drive models")

    # ---- ranking metrics, same functions as validation
    results = {"model v2 (test)": evaluate_scores(days, serials, y, s, KS),
               "rule smart_5+197 (test)": evaluate_scores(days, serials, y, rule, KS)}
    print_report(results, KS)
    with open(VALIDATION_REPORT) as fh:
        val = json.load(fh)["per_seed"]["seed1"]
    t = results["model v2 (test)"]
    print(f"\n{'measure':<28}{'validation':>12}{'TEST':>10}")
    for name, v, x in (("PR-AUC", val["pr_auc"], t["pr_auc"]), ("ROC-AUC", val["roc_auc"], t["roc_auc"]),
                       ("recall at 1% false alarms", val["recall_at_fpr"]["0.01"], t["recall_at_fpr"][0.01]),
                       ("recall at 0.1% false alarms", val["recall_at_fpr"]["0.001"], t["recall_at_fpr"][0.001])):
        print(f"{name:<28}{v:>12.4f}{x:>10.4f}")
    for k in KS:
        print(f"{'weekly precision at ' + str(k):<28}{val['weekly'][f'top{k}']['mean_precision']:>12.4f}"
              f"{t['weekly'][f'top{k}']['mean_precision']:>10.4f}")

    # ---- the frozen band thresholds
    frozen = {k: at_threshold(y, s, bands[k]) for k in ("high", "medium")}
    print(f"\nAt the FROZEN band thresholds (validation figures in brackets):")
    print(f"{'band':<8}{'threshold':>10}{'recall':>16}{'false alarms':>18}{'flagged':>16}{'precision':>11}")
    for k, f in frozen.items():
        vs = bands_file["stats"][k]
        print(f"{k:<8}{f['threshold']:>10.4f}{f['recall']:>8.3f} ({vs['recall']:.3f}){f['false_alarm_rate']:>10.2%} "
              f"({vs['false_alarm_rate']:.0%}){f['share_flagged']:>9.2%} ({vs['share_flagged']:.2%}){f['precision']:>11.2%}")

    # ---- business view, same simulation as validation
    ud = np.unique(days)
    blocks = (ud - ud[0]) // 7
    starts = [ud[blocks == b][0] for b in np.unique(blocks)]
    total = len(np.unique(serials[y == 1]))
    print(f"\nBusiness view: {len(starts)} weekly decisions; {total} distinct drives fail within the test labels")
    print(f"{'K/week':<8}{'policy':<26}{'caught':>14}{'recall':>9}{'precision':>11}")
    rng = np.random.default_rng(0)
    business = {}
    for k in KS:
        mc, mn = simulate(days, serials, y, s.astype("float32"), k, starts)
        rc, rn = simulate(days, serials, y, (rule + rng.random(len(rule)) * 1e-3).astype("float32"), k, starts)
        rand = [simulate(days, serials, y, rng.random(len(y)).astype("float32"), k, starts) for _ in range(RANDOM_DRAWS)]
        xc, xn = float(np.mean([c for c, _ in rand])), float(np.mean([n for _, n in rand]))
        for name, c, n in (("model v2", mc, mn), ("rule: smart_5 + smart_197", rc, rn),
                           (f"random (mean of {RANDOM_DRAWS})", xc, xn)):
            print(f"{k:<8}{name:<26}{c:>8.1f}/{total:<5}{c / total:>9.1%}{c / max(n, 1):>11.1%}")
        business[k] = {"total_failing": total, "model_caught": float(mc), "model_replaced": float(mn),
                       "rule_caught": float(rc), "random_caught_mean": xc}

    # ---- per drive model
    frame = pd.DataFrame({"model": model, "y": y, "s": s})
    rows = []
    for name, g in frame.groupby("model", sort=False):
        yy, ss = g["y"].to_numpy(), g["s"].to_numpy()
        hi = at_threshold(yy, ss, bands["high"])
        rows.append({"model": name, "rows": int(len(g)), "positives": int(yy.sum()),
                     "pr_auc": float(average_precision_score(yy, ss)) if 0 < yy.sum() < len(yy) else None,
                     "high_recall": hi["recall"] if yy.sum() else None, "high_false_alarms": hi["false_alarm_rate"]})
    rows.sort(key=lambda r: -r["positives"])
    print(f"\nPer drive model (models with test positives, most first):")
    print(f"{'model':<28}{'drive-days':>12}{'positives':>10}{'PR-AUC':>8}{'high recall':>12}{'high f.a.':>10}")
    for r in rows:
        if r["positives"] and r["pr_auc"] is not None:
            print(f"{r['model']:<28}{r['rows']:>12,}{r['positives']:>10,}{r['pr_auc']:>8.3f}"
                  f"{r['high_recall']:>12.3f}{r['high_false_alarms']:>10.2%}")
    nofail = frame[frame["model"].isin([r["model"] for r in rows if not r["positives"]])]
    nf_share = float((nofail["s"] >= bands["high"]).mean()) if len(nofail) else 0.0
    print(f"Models with no test failures: {sum(1 for r in rows if not r['positives'])}, "
          f"{len(nofail):,} drive-days, high-band false alarms {nf_share:.2%}")

    out = {"meta": {"model": "drivewatch-risk", "version": version, "features": feats, "table": TABLE,
                    "test": [str(TEST[0]), str(TEST[1])], "bands": bands, "rows": int(len(y)),
                    "positives": int(y.sum())},
           "ranking": results, "frozen_bands": frozen, "business_view": business, "per_model": rows,
           "no_failure_models_high_false_alarms": nf_share}
    with open(OUT_JSON, "w") as fh:
        json.dump(out, fh, indent=2, default=str)
    print(f"\nSaved {OUT_JSON} and {OUT_TXT}  ({time.time() - t0:.0f}s)")


def main():
    buf = io.StringIO()
    with redirect_stdout(Tee(sys.stdout, buf)):
        run()
    with open(OUT_TXT, "w", encoding="utf-8") as fh:
        fh.write(buf.getvalue())


if __name__ == "__main__":
    main()
