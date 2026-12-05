"""Retrain rule: after a day is scored, decide whether to RECOMMEND retraining the frozen model.

It never trains or promotes anything. Three signals, each must hold on PERSIST scored days in a row:
  input drift  3 or more features above PSI 0.25 (smart_9_raw ignored, temperature counted once)
  band share   high share above 2 times or below 0.5 times the validation share
  performance  recall of the high band below 0.45, over drive-days scored D-59 to D-30
Results go to drift_daily (one row per date) and drift_features (one row per date and feature).
"""
import datetime as dt

from drift import bin_edges, bin_shares, column, psi

PSI_LIMIT = 0.25
MIN_FEATURES = 3
IGNORED = {"smart_9_raw"}  # power-on hours: grows as drives age
TEMPERATURE = {"temp_c", "temp_std_14", "temp_std_30"}
SHARE_HIGH = 2.0
SHARE_LOW = 0.5
MIN_RECALL = 0.45
HORIZON = 30
WINDOW = 30
PERSIST = 7


def load_reference(con, names):
    """{feature: (bin edges, shares)} from the validation period. Load once, reuse for every day."""
    reference = {}
    for name in names:
        values = column(con, name, "features_history")
        edges = bin_edges(values)
        reference[name] = (edges, bin_shares(values, edges))
    return reference


def day_psi(con, day, reference):
    where = f"date = DATE '{day}'"
    return {name: psi(shares, bin_shares(column(con, name, "features_scoring", where), edges))
            for name, (edges, shares) in reference.items()}


def count_drifted(values):
    """Features above the limit, with the temperature features counted as one."""
    over = {n for n, v in values.items() if v > PSI_LIMIT and n not in IGNORED}
    return len(over - TEMPERATURE) + (1 if over & TEMPERATURE else 0)


def share_out_of_range(ratio):
    return ratio > SHARE_HIGH or ratio < SHARE_LOW


def recall_as_of(con, day):
    """(recall, positive drive-days) using only what was known on `day`; (None, 0) if not enough data."""
    start = day - dt.timedelta(days=HORIZON + WINDOW - 1)
    end = day - dt.timedelta(days=HORIZON)
    scored_days = con.execute(
        "SELECT COUNT(DISTINCT date) FROM fleet_scores WHERE date BETWEEN ? AND ?", [start, end]).fetchone()[0]
    if scored_days < WINDOW:
        return None, 0
    positives, hits = con.execute(
        "SELECT COUNT(*), COUNT(*) FILTER (WHERE s.risk_band = 'high') FROM fleet_scores s "
        "JOIN (SELECT serial_number, MIN(failure_date) AS failure_date FROM fact_failures "
        "      GROUP BY serial_number) f ON f.serial_number = s.serial_number "
        f"AND f.failure_date BETWEEN s.date AND s.date + {HORIZON} "
        "WHERE s.date BETWEEN ? AND ?", [start, end]).fetchone()
    return (hits / positives, positives) if positives else (None, 0)


def ensure_tables(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS drift_daily (
            date DATE, features_over INTEGER, high_share DOUBLE, share_ratio DOUBLE,
            recall DOUBLE, positives BIGINT, input_streak INTEGER, share_streak INTEGER,
            perf_streak INTEGER, recommendation VARCHAR)
    """)
    con.execute("CREATE TABLE IF NOT EXISTS drift_features (date DATE, feature VARCHAR, psi DOUBLE)")


def previous_streaks(con, day):
    """Streaks of the previous SCORED date. No row for that date means every streak starts again."""
    previous = con.execute("SELECT MAX(date) FROM fleet_scores WHERE date < ?", [day]).fetchone()[0]
    row = None
    if previous is not None:
        row = con.execute(
            "SELECT input_streak, share_streak, perf_streak FROM drift_daily WHERE date = ?",
            [previous]).fetchone()
    return tuple(row) if row else (0, 0, 0)


def recommendation(input_streak, share_streak, perf_streak):
    fired = [label for label, streak in (("input drift", input_streak), ("band share", share_streak),
                                         ("performance", perf_streak)) if streak >= PERSIST]
    return "RETRAIN recommended: " + ", ".join(fired) if fired else ""


def check_day_drift(con, day, reference, usual_high):
    """Measure one scored date, replace its drift rows and return them as a dict."""
    values = day_psi(con, day, reference)
    total, high = con.execute(
        "SELECT COUNT(*), COUNT(*) FILTER (WHERE risk_band = 'high') FROM fleet_scores WHERE date = ?",
        [day]).fetchone()
    share = high / total
    ratio = share / usual_high
    over = count_drifted(values)
    recall, positives = recall_as_of(con, day)

    before = previous_streaks(con, day)
    now = (over >= MIN_FEATURES, share_out_of_range(ratio), recall is not None and recall < MIN_RECALL)
    streaks = [old + 1 if flag else 0 for old, flag in zip(before, now)]
    text = recommendation(*streaks)

    con.execute("DELETE FROM drift_daily WHERE date = ?", [day])
    con.execute("DELETE FROM drift_features WHERE date = ?", [day])
    con.execute("INSERT INTO drift_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [day, over, share, ratio, recall, positives, *streaks, text])
    con.executemany("INSERT INTO drift_features VALUES (?, ?, ?)",
                    [[day, name, value] for name, value in values.items()])
    return {"features_over": over, "share_ratio": ratio, "recall": recall, "positives": positives,
            "streaks": streaks, "recommendation": text}


def describe(result):
    recall = "not enough data" if result["recall"] is None else f"{result['recall']:.3f}"
    streaks = "/".join(str(s) for s in result["streaks"])
    text = (f"            drift: features over {result['features_over']}  share x{result['share_ratio']:.2f}  "
            f"recall {recall}  streaks {streaks}")
    return text + (f"\n            {result['recommendation']}" if result["recommendation"] else "")
