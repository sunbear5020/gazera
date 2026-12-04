"""BCEA, NNI and scanpath-string similarity tests (all synthetic)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import gazera_core as gz


def _fixations(points, subject="S1", condition="A"):
    """Fixation segments at the given (x, y) pixel centres, 200 ms each."""
    rows = []
    t = 0.0
    for x, y in points:
        rows.append(
            {
                "subject": subject,
                "trial": "T1",
                "condition": condition,
                "type": "fixation",
                "start_ms": t,
                "end_ms": t + 200,
                "duration_ms": 200.0,
                "amplitude_deg": 0.0,
                "center_x": float(x),
                "center_y": float(y),
            }
        )
        t += 200
    return rows


# ------------------------------------------------------------------- BCEA


def test_bcea_of_known_scatter_matches_formula():
    rng = np.random.default_rng(3)
    xs = rng.normal(0, 10, 200)
    ys = rng.normal(0, 5, 200)
    result = gz.bcea(xs, ys, level=0.68)
    sx, sy = np.std(xs, ddof=1), np.std(ys, ddof=1)
    rho = np.corrcoef(xs, ys)[0, 1]
    expected = 2 * math.pi * -math.log(1 - 0.68) * sx * sy * math.sqrt(1 - rho**2)
    assert result["area_px2"] == pytest.approx(expected, rel=1e-9)
    assert result["k"] == pytest.approx(-math.log(0.32))


def test_bcea_95_is_larger_than_68():
    rng = np.random.default_rng(11)
    x = rng.normal(960, 80, 100)
    y = rng.normal(540, 60, 100)
    small = gz.bcea(x, y, level=0.68)
    large = gz.bcea(x, y, level=0.95)
    assert large["area_px2"] > small["area_px2"]
    # ratio of the two k factors
    assert large["area_px2"] / small["area_px2"] == pytest.approx(
        math.log(1 - 0.95) / math.log(1 - 0.68)
    )


def test_bcea_degree_area_uses_px_per_deg():
    points = [(900, 500), (1000, 520), (980, 470), (1020, 540)]
    px = gz.bcea(*zip(*points), level=0.68)
    deg = gz.bcea(*zip(*points), level=0.68, px_per_deg=36.0)
    assert deg["area_deg2"] == pytest.approx(px["area_px2"] / 36.0**2)


def test_bcea_needs_three_points():
    result = gz.bcea([1, 2], [1, 2])
    assert math.isnan(result["area_px2"])
    result = gz.bcea([], [])
    assert result["n"] == 0 and math.isnan(result["area_px2"])


def test_bcea_table_one_row_per_recording_with_units():
    rows = _fixations([(900, 500), (1000, 520), (980, 470), (1020, 540)], subject="S1")
    rows += _fixations([(100, 100), (200, 120), (300, 300)], subject="S2")
    table = gz.bcea_table(pd.DataFrame(rows), px_per_deg=36.0)
    assert len(table) == 2
    assert set(table["subject"]) == {"S1", "S2"}
    for column in ("bcea_68_px2", "bcea_95_px2", "bcea_68_deg2", "bcea_95_deg2"):
        assert column in table
    assert table["bcea_68_deg2"].notna().all()


# -------------------------------------------------------------------- NNI


def test_nni_of_a_regular_grid_is_above_one():
    xs, ys = [], []
    for gx in np.linspace(100, 1800, 10):
        for gy in np.linspace(100, 1000, 6):
            xs.append(gx)
            ys.append(gy)
    result = gz.nearest_neighbor_index(xs, ys, area=1920 * 1080)
    assert result["nni"] > 1.0
    assert result["label"].startswith("균등")


def test_nni_of_a_tight_cluster_is_below_one():
    rng = np.random.default_rng(5)
    xs = 960 + rng.normal(0, 8, 60)
    ys = 540 + rng.normal(0, 8, 60)
    result = gz.nearest_neighbor_index(xs, ys, area=1920 * 1080)
    assert result["nni"] < 1.0
    assert result["label"].startswith("군집")


def test_nni_needs_three_points_and_an_area():
    assert math.isnan(gz.nearest_neighbor_index([1, 2], [1, 2], area=100)["nni"])
    assert math.isnan(gz.nearest_neighbor_index([1, 2, 3], [1, 2, 3])["nni"])


def test_nni_edge_correction_is_reported():
    rng = np.random.default_rng(9)
    xs = rng.uniform(0, 1920, 80)
    ys = rng.uniform(0, 1080, 80)
    result = gz.nearest_neighbor_index(xs, ys, area=1920 * 1080, perimeter=2 * (1920 + 1080))
    assert math.isfinite(result["nni_edge_corrected"])
    # the corrected expectation is larger near the border, so R becomes smaller
    assert result["nni_edge_corrected"] < result["nni"]


# --------------------------------------------------------------- similarity


def test_levenshtein_distance_examples():
    assert gz.levenshtein([], []) == 0
    assert gz.levenshtein(["A", "B"], ["A", "B"]) == 0
    assert gz.levenshtein(["A", "B", "C"], ["A", "C"]) == 1
    assert gz.levenshtein(["A", "B"], ["B", "A"]) == 2


def test_scanpath_similarity_is_bounded_and_symmetric():
    a = ["A", "B", "C", "A"]
    b = ["A", "B", "A", "C"]
    forward = gz.scanpath_similarity(a, b)
    backward = gz.scanpath_similarity(b, a)
    assert 0.0 <= forward <= 1.0
    assert forward == pytest.approx(backward)


def test_scanpath_similarity_collapse_and_uncollapse_differ():
    a = ["A", "A", "A", "B"]
    b = ["A", "B", "B", "B"]
    assert gz.scanpath_similarity(a, b, collapse=True) == pytest.approx(1.0)
    assert gz.scanpath_similarity(a, b, collapse=False) == pytest.approx(0.5)


def test_scanpath_similarity_empty_inputs():
    assert math.isnan(gz.scanpath_similarity([], []))
    assert gz.scanpath_similarity(["A"], []) == 0.0


def test_inter_subject_similarity_averages_pairs():
    sequences = [["A", "B"], ["A", "B"], ["B", "A"]]
    stats = gz.inter_subject_similarity(sequences)
    assert stats["n_pairs"] == 3
    # one identical pair (1.0) and two reversed pairs (0.0 for a 2-item swap)
    assert stats["mean_similarity"] == pytest.approx(1 / 3)


# ------------------------------------------------------------- integration


def test_spatial_analysis_returns_all_three_families():
    rows = _fixations([(300, 200), (900, 300), (1500, 700), (400, 800)], subject="S1")
    rows += _fixations([(320, 220), (880, 320), (1480, 680), (420, 780)], subject="S2")
    aois = [
        {"name": "상단", "x": 0, "y": 0, "w": 1, "h": 0.5},
        {"name": "하단", "x": 0, "y": 0.5, "w": 1, "h": 0.5},
    ]
    spatial = gz.spatial_scanpath_analysis(pd.DataFrame(rows), aois, screen=(1920, 1080), px_per_deg=36.0)
    assert len(spatial.bcea_by_recording) == 2
    assert len(spatial.nni_by_recording) == 2
    assert len(spatial.similarity) == 1
    row = spatial.similarity.iloc[0]
    assert row["n_pairs"] == 1
    assert row["mean_similarity_collapsed"] == pytest.approx(1.0)
    payload = spatial.to_dict()
    assert set(payload) == {"bcea", "nni", "scanpath_similarity", "note"}


def test_pipeline_exposes_spatial_and_sheet(demo_data):
    result = gz.analyze(demo_data)
    assert result.spatial is not None
    assert not result.spatial.bcea_by_condition.empty
    assert "spatial" in result.summary()
    assert "SpatialScanpath" in result.sheets()
