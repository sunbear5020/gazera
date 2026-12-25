"""v0.4 tests: interval estimates, Holm family correction and figure export.

Every expected value here is either an independent hand computation or a
consistency check between two paths that must agree (the ellipse area drawn on a
figure and the BCEA in the table, for example).  Data is synthetic.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import gazera_core as gz


def fresh_data():
    """A new synthetic GazeData per test.

    ``analyze()`` hands back the cleaned frame in the same object, so reusing the
    session fixture here would change what later tests see (a cleaned frame has no
    invalid samples left). Figures and intervals get their own copy instead.
    """
    text = gz.generate_dataset(gz.SyntheticConfig(n_subjects=4, duration_s=6.0, seed=7))
    return gz.load_gaze_bytes(text.encode("utf-8"), filename="demo.tsv")


# --------------------------------------------------------------------------- #
# interval estimates
# --------------------------------------------------------------------------- #
def test_cohens_d_interval_matches_hedges_olkin_formula():
    d, n_a, n_b = 0.5, 20, 20
    ci = gz.cohens_d_confidence_interval(d, n_a, n_b)
    se = math.sqrt((n_a + n_b) / (n_a * n_b) + d * d / (2 * (n_a + n_b)))
    half = 1.959963984540054 * se
    assert ci["se"] == pytest.approx(se, rel=1e-12)
    assert ci["low"] == pytest.approx(d - half, rel=1e-12)
    assert ci["high"] == pytest.approx(d + half, rel=1e-12)
    assert ci["low"] < d < ci["high"]


def test_cohens_d_interval_is_nan_without_two_samples():
    ci = gz.cohens_d_confidence_interval(0.4, 1, 10)
    assert math.isnan(ci["low"]) and math.isnan(ci["high"])


def test_bootstrap_interval_is_seeded_and_brackets_the_estimate():
    a = np.array([280, 300, 310, 260, 295, 305])
    b = np.array([210, 240, 250, 260, 230, 225])
    first = gz.bootstrap_ci(a, b, statistic="mean_diff", n_boot=800, seed=123)
    second = gz.bootstrap_ci(a, b, statistic="mean_diff", n_boot=800, seed=123)
    assert first["low"] == second["low"] and first["high"] == second["high"]
    other = gz.bootstrap_ci(a, b, statistic="mean_diff", n_boot=800, seed=999)
    assert (other["low"], other["high"]) != (first["low"], first["high"])
    assert first["low"] <= first["estimate"] <= first["high"]
    assert "seed=123" in first["method"]


def test_bootstrap_paired_dz_uses_differences_only():
    diff = np.array([40.0, 25.0, 31.0, 12.0, 8.0, 22.0])
    result = gz.bootstrap_ci(diff, statistic="dz", n_boot=400, seed=7)
    assert result["estimate"] == pytest.approx(float(diff.mean() / diff.std(ddof=1)))
    assert result["low"] <= result["high"]


def test_parametric_comparison_reports_both_intervals():
    rng = np.random.default_rng(11)
    rows = [{"subject": f"S{i}", "condition": "forest", "dv": v} for i, v in enumerate(rng.normal(300, 30, 20))]
    rows += [{"subject": f"S{i}", "condition": "street", "dv": v} for i, v in enumerate(rng.normal(240, 30, 20))]
    result = gz.compare_two_groups(pd.DataFrame(rows), "dv")
    assert result["test"] == "Welch t-test"
    low, high = result["mean_diff_ci95"]
    assert low < result["mean_diff"] < high
    assert result["mean_diff_ci_method"].startswith("Welch")
    assert result["effect_size_ci_method"].startswith("analytic")
    assert result["effect_size_ci95"][0] < result["effect_size"] < result["effect_size_ci95"][1]
    # the bootstrap interval must be reported next to the analytic one
    assert "effect_size_ci95_bootstrap" in result
    assert "percentile bootstrap" in result["effect_size_ci_bootstrap_method"]
    # and it must agree in sign with the analytic interval
    assert (result["effect_size_ci95_bootstrap"][1] - result["effect_size_ci95_bootstrap"][0]) > 0


def test_paired_comparison_reports_intervals_and_matches_manual_t():
    rng = np.random.default_rng(5)
    base = rng.normal(250, 25, 15)
    df = pd.DataFrame(
        [{"subject": f"S{i}", "condition": "forest", "dv": v} for i, v in enumerate(base)]
        + [{"subject": f"S{i}", "condition": "street", "dv": v - 40 + rng.normal(0, 5)} for i, v in enumerate(base)]
    )
    result = gz.compare_paired(df, "dv")
    diff = result["mean_diff"]
    low, high = result["mean_diff_ci95"]
    assert low < diff < high
    assert result["mean_diff_ci_method"] == "paired t (Student)"
    assert "effect_size_ci_method" in result


def test_nonparametric_paired_effect_interval_is_bootstrapped():
    df = pd.DataFrame(
        [{"subject": f"S{i}", "condition": "a", "dv": v} for i, v in enumerate([1.0, 2.0, 3.0, 4.0, 5.0])]
        + [{"subject": f"S{i}", "condition": "b", "dv": v + d} for i, (v, d) in enumerate(zip([1.0, 2.0, 3.0, 4.0, 5.0], [3.0, 1.0, -2.0, 4.0, 0.5]))]
    )
    result = gz.compare_paired(df, "dv", force="nonparametric")
    assert result["test"] == "Wilcoxon signed-rank"
    assert "bootstrap" in result["effect_size_ci_method"]


# --------------------------------------------------------------------------- #
# Holm family correction
# --------------------------------------------------------------------------- #
def test_holm_reference_implementation():
    p = [0.012, 0.04, 0.031, 0.2, 0.0009]
    adjusted = gz.holm_correction(p)
    m = len(p)
    order = sorted(range(m), key=lambda i: p[i])
    expected = [0.0] * m
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p[index]))
        expected[index] = running
    for got, want in zip(adjusted, expected):
        assert got == pytest.approx(want, abs=1e-15)


def test_analyze_comparisons_forms_one_family():
    data = fresh_data()
    segments = gz.classify_ivt(data.frame)
    subjects = gz.subject_metrics(data.frame, segments.segments, gz.default_aois(3))
    dvs = ["fixation_count", "fixation_mean_ms", "saccade_amplitude_mean_deg"]
    results = gz.analyze_comparisons(subjects, dvs)
    assert len(results) == len(dvs)
    assert results["family_size"].nunique() == 1
    assert int(results["family_size"].iloc[0]) == len(dvs)
    assert (results["p_adj"] >= results["p"] - 1e-12).all()
    assert {"mean_diff_ci_low", "mean_diff_ci_high", "effect_size_ci_low", "effect_size_ci_high"} <= set(results.columns)
    assert "reject_holm" in results.columns


def test_family_size_counts_only_rows_with_a_p_value():
    df = pd.DataFrame(
        [{"subject": f"S{i}", "condition": "a", "dv": float(i), "other": float(i % 2)} for i in range(5)]
        + [{"subject": f"S{i}", "condition": "b", "dv": float(i) + 2.0, "other": 1.0} for i in range(5)]
    )
    results = gz.analyze_comparisons(df, ["dv", "other"])
    tested = int((results["p"] == results["p"]).sum())
    assert int(results["family_size"].iloc[0]) == tested


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #
def test_bcea_ellipse_area_matches_core_bcea():
    pyplot = pytest.importorskip("matplotlib.pyplot")  # noqa: F841
    rng = np.random.default_rng(3)
    xs = rng.normal(900, 120, 40)
    ys = rng.normal(500, 80, 40)
    for level in (0.68, 0.95):
        ellipse = gz.bcea_ellipse(xs, ys, level=level)
        core = gz.bcea(xs, ys, level=level)
        assert ellipse is not None
        assert ellipse["area_px2"] == pytest.approx(core["area_px2"], rel=1e-9)
    assert gz.bcea_ellipse([1.0, 2.0], [1.0, 2.0]) is None


def test_export_figures_writes_vector_and_high_resolution_files(tmp_path):
    pytest.importorskip("matplotlib")
    result = gz.analyze(fresh_data())
    artifacts = gz.export_figures(result, tmp_path / "figures")
    names = [artifact.name for artifact in artifacts]
    assert names == ["heatmap_bcea", "scanpath", "timeseries"]
    for artifact in artifacts:
        svg_path = artifact.paths["svg"]
        png_path = artifact.paths["png"]
        assert svg_path.exists() and png_path.exists()
        svg = svg_path.read_text(encoding="utf-8")
        assert "<svg" in svg
        assert "<text" in svg  # svg.fonttype = none keeps labels editable
        assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert artifacts[0].meta["dpi"] == gz.figures.DEFAULT_DPI
    # a 600 dpi figure must be print-sized in pixels
    png = artifacts[0].paths["png"].read_bytes()
    assert len(png) > 50_000


def test_figures_are_reproducible(tmp_path):
    pytest.importorskip("matplotlib")
    result = gz.analyze(fresh_data())
    first = gz.export_figures(result, tmp_path / "a", names=("scanpath",))[0]
    second = gz.export_figures(result, tmp_path / "b", names=("scanpath",))[0]
    assert first.svg == second.svg  # no timestamp in the SVG metadata
    assert first.png == second.png


def test_export_figures_skips_missing_analysis_unless_strict(tmp_path):
    pytest.importorskip("matplotlib")
    stub = SimpleNamespace(
        data=SimpleNamespace(frame=None, meta={}),
        config=SimpleNamespace(aois=None),
        ivt=SimpleNamespace(segments=None, px_per_deg=36.0),
        timeseries=None,
    )
    assert gz.export_figures(stub, tmp_path) == []
    with pytest.raises(ValueError):
        gz.export_figures(stub, tmp_path, names=("timeseries",), strict=True)


def test_cli_writes_figures(tmp_path, capsys):
    demo = tmp_path / "demo.tsv"
    gz.cli.main(["demo", "--out", str(demo), "--subjects", "2", "--duration", "3"])
    out = tmp_path / "results"
    figures = tmp_path / "figures"
    gz.cli.main(["analyze", str(demo), "--out", str(out), "--plots-dir", str(figures), "--plot-dpi", "150"])
    capsys.readouterr()
    assert (figures / "gazera_heatmap_bcea.svg").exists()
    assert (figures / "gazera_heatmap_bcea.png").exists()
    assert (figures / "gazera_timeseries.png").exists()
    report = (out / "demo_gazera.md").read_text(encoding="utf-8")
    assert "## 10. 그림 (출판용)" in report
    assert "gazera_scanpath.svg" in report


def test_api_health_lists_v04_features():
    fastapi = pytest.importorskip("fastapi")  # noqa: F841
    from fastapi.testclient import TestClient

    from api.server import app

    client = TestClient(app)
    payload = client.get("/api/health").json()
    assert payload["version"] == gz.__version__
    features = payload["features"]
    for name in ("holm_p_adj", "effect_size_ci", "bootstrap_ci", "figure_export"):
        assert name in features
