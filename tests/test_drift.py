"""Tests for the PSI maths in src/pipeline/drift.py."""
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "pipeline"))

import drift  # noqa: E402


def test_bin_edges_merge_repeated_quantiles():
    reference = np.array([0.0] * 95 + [1.0, 2.0, 3.0, 4.0, 5.0])  # mostly zeros, like an error counter
    edges = drift.bin_edges(reference)
    assert 0 < len(edges) < len(drift.QUANTILES)
    assert np.all(np.diff(edges) > 0)


def test_bin_edges_of_an_empty_column():
    assert drift.bin_edges(np.array([np.nan, np.nan])).size == 0


def test_bin_shares_edge_values_go_below_and_missing_is_last():
    edges = np.array([1.0, 2.0])
    values = np.array([1.0, 1.5, 2.0, 3.0, np.nan])
    shares = drift.bin_shares(values, edges)
    np.testing.assert_allclose(shares, [0.2, 0.4, 0.2, 0.2])
    assert shares.sum() == pytest.approx(1.0)


def test_psi_of_identical_shares_is_zero():
    shares = np.array([0.2, 0.3, 0.5])
    assert drift.psi(shares, shares) == pytest.approx(0.0)


def test_psi_known_value():
    # (0.25 - 0.5) * ln(0.5) + (0.75 - 0.5) * ln(1.5)
    assert drift.psi(np.array([0.5, 0.5]), np.array([0.25, 0.75])) == pytest.approx(0.274653, abs=1e-5)


def test_psi_with_an_empty_bin_stays_finite():
    value = drift.psi(np.array([0.5, 0.5]), np.array([1.0, 0.0]))
    assert np.isfinite(value)
    assert value > 0.25


def test_psi_separates_a_shifted_sample_from_a_similar_one():
    rng = np.random.default_rng(0)
    reference = rng.normal(size=5000)
    edges = drift.bin_edges(reference)
    ref_shares = drift.bin_shares(reference, edges)
    same = drift.psi(ref_shares, drift.bin_shares(rng.normal(size=5000), edges))
    moved = drift.psi(ref_shares, drift.bin_shares(rng.normal(loc=1.5, size=5000), edges))
    assert same < 0.1
    assert moved > 0.25


def test_column_gives_nan_for_null():
    duckdb = pytest.importorskip("duckdb")
    pytest.importorskip("pandas")
    con = duckdb.connect()
    con.execute("CREATE TABLE t (date DATE, v INTEGER)")
    con.execute("INSERT INTO t VALUES ('2026-07-01', 1), ('2026-07-01', NULL), ('2026-07-02', 3)")
    values = drift.column(con, "v", "t", "date = DATE '2026-07-01'")
    assert values.dtype == np.float64
    assert len(values) == 2
    assert values[0] == 1.0
    assert np.isnan(values[1])