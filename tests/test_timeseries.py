"""Time-bin dynamics and coefficient K tests (all synthetic)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import gazera_core as gz


def _segments(rows):
    """Build an I-VT-shaped segment table from compact tuples."""
    return pd.DataFrame(
        [
            {
                "subject": row.get("subject", "S1"),
                "trial": row.get("trial", "T1"),
                "condition": row.get("condition", "A"),
                "type": row["type"],
                "start_ms": row["start"],
                "end_ms": row["start"] + row["duration"],
                "duration_ms": row["duration"],
                "amplitude_deg": row.get("amplitude", 0.0),
                "center_x": row.get("x", 500.0),
                "center_y": row.get("y", 400.0),
            }
            for row in rows
        ]
    )


def _alternating(durations, amplitudes, subject="S1"):
    """Fixation/saccade alternation with the given durations and amplitudes."""
    rows = []
    t = 0.0
    for duration, amplitude in zip(durations, amplitudes):
        rows.append({"type": "fixation", "start": t, "duration": duration, "subject": subject})
        t += duration
        rows.append({"type": "saccade", "start": t, "duration": 30.0, "amplitude": amplitude, "subject": subject})
        t += 30.0
    return rows


# --------------------------------------------------------------------- K


def test_k_is_sum_of_standardised_difference():
    durations = [200, 250, 300, 350]
    amplitudes = [1.0, 2.0, 3.0, 4.0]
    segments = _segments(_alternating(durations, amplitudes))
    table = gz.coefficient_k_table(segments)
    assert len(table) == 4
    z_d = (np.array(durations) - np.mean(durations)) / np.std(durations, ddof=1)
    z_a = (np.array(amplitudes) - np.mean(amplitudes)) / np.std(amplitudes, ddof=1)
    assert np.allclose(table["k"].to_numpy(float), z_d - z_a)


def test_k_sign_means_focal_and_ambient():
    # long fixation -> short saccade (focal, K>0), short fixation -> long saccade (ambient, K<0)
    segments = _segments(
        _alternating([400, 100, 400, 100, 400, 100], [0.5, 6.0, 0.5, 6.0, 0.5, 6.0])
    )
    table = gz.coefficient_k_table(segments)
    focal = table[table["fixation_ms"] == 400]["k"]
    ambient = table[table["fixation_ms"] == 100]["k"]
    assert (focal > 0).all()
    assert (ambient < 0).all()


def test_k_needs_three_pairs_and_nonzero_variance():
    two_pairs = _segments(_alternating([200, 300], [1.0, 2.0]))
    assert gz.coefficient_k_table(two_pairs)["k"].isna().all()
    flat = _segments(_alternating([200, 200, 200], [1.0, 2.0, 3.0]))
    # zero variance in fixation duration -> no z-score, hence no K
    assert gz.coefficient_k_table(flat)["k"].isna().all()


def test_k_summary_focal_ratio_and_label():
    segments = _segments(_alternating([400, 100, 400, 100], [0.5, 6.0, 0.5, 6.0]))
    summary = gz.coefficient_k_summary(segments)
    assert summary["n_pairs"] == 4
    assert summary["n_defined"] == 4
    assert summary["focal_ratio"] == pytest.approx(0.5)
    assert summary["label"] == "균형"
    assert summary["by_recording"][0]["n_defined"] == 4


def test_k_is_computed_within_each_recording():
    rows = _alternating([200, 250, 300, 350], [1.0, 2.0, 3.0, 4.0], subject="S1")
    rows += _alternating([900, 950, 1000, 1050], [1.0, 2.0, 3.0, 4.0], subject="S2")
    summary = gz.coefficient_k_summary(_segments(rows))
    by_subject = {row["subject"]: row for row in summary["by_recording"]}
    assert set(by_subject) == {"S1", "S2"}
    # the same shape of durations gives the same z-scores in both recordings
    assert by_subject["S1"]["mean_k"] == pytest.approx(by_subject["S2"]["mean_k"], abs=1e-9)


def test_k_with_empty_segments_is_safe():
    summary = gz.coefficient_k_summary(pd.DataFrame())
    assert summary["n_pairs"] == 0
    assert summary["label"] == "판정 불가"


# --------------------------------------------------------------- time bins


def test_time_bins_split_by_fixation_start():
    segments = _segments(_alternating([100, 100, 100, 100], [1, 2, 3, 4]))
    result = gz.time_bin_analysis(segments, bin_edges_ms=[0, 130, 260, 390, 520, 650])
    assert result.edges[0] == 0.0
    per_bin = result.per_recording.groupby("bin")["fixation_count"].sum()
    assert per_bin.sum() == 4
    assert set(per_bin.index) >= {0, 1}


def test_time_bins_equal_partition_of_the_longest_recording():
    segments = _segments(_alternating([200] * 6, [1.0] * 6))
    result = gz.time_bin_analysis(segments, n_bins=3)
    assert len(result.edges) == 4
    assert result.edges[0] == 0.0
    assert result.edges[-1] == pytest.approx(segments["end_ms"].max())
    widths = np.diff(result.edges)
    assert np.allclose(widths, widths[0])


def test_time_bin_pupil_delta_uses_baseline():
    # 4 s of samples at 100 Hz with 3.2 mm pupil, then 0.2 mm larger
    times = np.arange(0, 4000, 10.0)
    pupil = np.where(times < 2000, 3.2, 3.4)
    frame = pd.DataFrame(
        {
            "subject": "S1",
            "trial": "T1",
            "condition": "A",
            "time_ms": times,
            "gaze_x": 500.0,
            "gaze_y": 400.0,
            "pupil": pupil,
            "valid": True,
        }
    )
    segments = _segments(_alternating([200] * 10, [1.0] * 10))
    result = gz.time_bin_analysis(
        segments, frame=frame, bin_edges_ms=[0, 2000, 4000], baseline_ms=500.0
    )
    rows = result.per_recording.sort_values("bin")
    assert rows.iloc[0]["pupil_delta_mm"] == pytest.approx(0.0, abs=1e-9)
    assert rows.iloc[1]["pupil_delta_mm"] == pytest.approx(0.2, abs=1e-9)


def test_time_bin_aoi_dwell_ratio_and_bounds():
    segments = _segments(
        [
            {"type": "fixation", "start": 0, "duration": 100, "x": 960, "y": 100},
            {"type": "saccade", "start": 100, "duration": 20, "amplitude": 2.0},
            {"type": "fixation", "start": 120, "duration": 100, "x": 960, "y": 900},
            {"type": "saccade", "start": 220, "duration": 20, "amplitude": 4.0},
        ]
    )
    aois = [
        {"name": "상단", "x": 0, "y": 0, "w": 1, "h": 0.5},
        {"name": "하단", "x": 0, "y": 0.5, "w": 1, "h": 0.5},
    ]
    result = gz.time_bin_analysis(
        segments, aois=aois, screen=(1920, 1080), bin_edges_ms=[0, 110, 300]
    )
    top = result.per_recording[result.per_recording["bin"] == 0]["aoi_상단_dwell_ratio"].iloc[0]
    bottom = result.per_recording[result.per_recording["bin"] == 1]["aoi_하단_dwell_ratio"].iloc[0]
    assert top == pytest.approx(1.0)
    assert bottom == pytest.approx(1.0)
    ratios = [c for c in result.per_recording.columns if c.endswith("_dwell_ratio")]
    values = result.per_recording[ratios].to_numpy(float)
    assert np.all((values[np.isfinite(values)] >= 0) & (values[np.isfinite(values)] <= 1))


def test_time_bin_trend_is_reported_per_condition():
    rows = _alternating([100, 400, 100, 400], [6.0, 0.5, 6.0, 0.5], subject="S1")
    segments = _segments(rows)
    result = gz.time_bin_analysis(segments, bin_edges_ms=[0, 300, 700], n_bins=2)
    assert len(result.trend) == 1
    trend = result.trend[0]
    assert trend["condition"] == "A"
    assert math.isfinite(trend["first_bin_focal_ratio"])
    assert math.isfinite(trend["slope_per_s"])


def test_time_bin_dict_is_json_safe():
    segments = _segments(_alternating([200, 250, 300, 350], [1.0, 2.0, 3.0, 4.0]))
    payload = gz.time_bin_analysis(segments, n_bins=3).to_dict()
    assert payload["edges_ms"][0] == 0.0
    assert "bins" in payload and "trend" in payload and "k_note" in payload
    import json

    json.dumps(payload, ensure_ascii=False)


def test_pipeline_exposes_timeseries_and_marks_defaults(demo_data):
    result = gz.analyze(demo_data)
    assert result.timeseries is not None
    assert result.timeseries.k["n_pairs"] > 0
    assert not result.timeseries.bins.empty
    assert "timeseries" in result.summary()
    assert "TimeBins" in result.sheets()
