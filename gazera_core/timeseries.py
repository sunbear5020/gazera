"""Temporal dynamics of gaze: the K coefficient and time-bin analysis.

Two questions this module answers
---------------------------------
**Ambient or focal?**  A fixation that lasts longer than the participant's own
usual fixation, followed by a jump smaller than their usual jump, is read as
*focal*: the eyes rest and the next move is a short one, so attention is
concentrated.  The reverse (short dwell, wide jump) is *ambient*: the eyes sweep
and take in the surroundings.  Krejtz et al. (2016) express this as a
within-subject standardised difference

    K_i = z(d_i) − z(a_{i+1})

with ``d_i`` the duration of fixation *i* and ``a_{i+1}`` the amplitude of the
saccade that immediately follows it.  ``K > 0`` → focal, ``K < 0`` → ambient.
Because the z-scores are taken inside one recording, K is comparable across
participants whose overall fixation durations differ.

**How does the pattern move over the viewing?**  Splitting the recording into
time bins (0–2 s, 2–5 s, 5–10 s, or N equal parts) shows whether the viewer
starts ambient and settles into focal inspection, and how pupil size and AOI
dwell shift with it.

Boundary: K is a *derived* index built from I-VT segments, so its value inherits
the I-VT threshold and minimum-duration settings.  The sign convention and the
Ambient/Focal label are an interpretation of that index (Krejtz et al., 2016),
not a measurement of attention, and a recording with fewer than three
fixation–saccade pairs, or with no variance in duration or amplitude, yields
``NaN`` rather than a number.

License: MIT · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
import pandas as pd

from .metrics import _aoi_for_point, normalise_aois

__all__ = [
    "DEFAULT_BIN_EDGES",
    "TimeBinAnalysis",
    "ambient_focal_trend",
    "coefficient_k_summary",
    "coefficient_k_table",
    "time_bin_analysis",
]

#: The bins named in the workflow: 0–2 s, 2–5 s, 5–10 s after the recording starts.
DEFAULT_BIN_EDGES: tuple[float, ...] = (0.0, 2000.0, 5000.0, 10000.0)

_GROUP_COLUMNS: tuple[str, ...] = ("subject", "trial", "condition")

#: Fewer pairs than this and the within-recording z-score is not defined usefully.
MIN_PAIRS = 3


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _record_columns(frame: pd.DataFrame | None) -> list[str]:
    if frame is None:
        return []
    return [c for c in _GROUP_COLUMNS if c in frame and frame[c].notna().any()]


def _iter_recordings(df: pd.DataFrame, columns: Sequence[str]):
    if not columns:
        yield {}, df
        return
    cols = list(columns)
    for key, sub in df.groupby(cols, dropna=False, sort=False):
        if not isinstance(key, tuple):
            key = (key,)
        yield {c: (None if pd.isna(v) else v) for c, v in zip(cols, key)}, sub


def _select(frame: pd.DataFrame, meta: dict[str, Any], columns: Sequence[str]) -> pd.DataFrame:
    sub = frame
    for col in columns:
        value = meta.get(col)
        if value is None:
            sub = sub[sub[col].isna()]
        else:
            sub = sub[sub[col] == value]
    return sub


def _zscore(values: Sequence[float]) -> np.ndarray:
    """Within-recording z-score (sample SD); NaN when variance is zero."""
    arr = np.asarray(values, dtype=float)
    out = np.full(arr.shape, np.nan, dtype=float)
    mask = np.isfinite(arr)
    if mask.sum() < 2:
        return out
    mu = float(arr[mask].mean())
    sigma = float(arr[mask].std(ddof=1))
    if not math.isfinite(sigma) or sigma == 0.0:
        return out
    out[mask] = (arr[mask] - mu) / sigma
    return out


def _jsonable(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if not math.isfinite(float(value)) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    return [{k: _jsonable(v) for k, v in row.items()} for row in df.to_dict(orient="records")]


# --------------------------------------------------------------------------- #
# coefficient K
# --------------------------------------------------------------------------- #
def coefficient_k_table(segments: pd.DataFrame) -> pd.DataFrame:
    """One row per (fixation, following saccade) pair with its K value.

    Columns: the recording identifiers, ``pair``, ``fixation_ms``,
    ``saccade_deg``, ``z_fixation``, ``z_saccade`` and ``k``.  ``k`` is ``NaN``
    when the recording has fewer than :data:`MIN_PAIRS` pairs or no variance in
    fixation duration or saccade amplitude.
    """
    columns = ["pair", "fixation_start_ms", "fixation_ms", "saccade_deg", "z_fixation", "z_saccade", "k"]
    if segments is None or segments.empty or "type" not in segments:
        return pd.DataFrame(columns=list(_GROUP_COLUMNS) + columns)

    group_cols = _record_columns(segments)
    rows: list[dict[str, Any]] = []
    for meta, sub in _iter_recordings(segments, group_cols):
        ordered = sub.sort_values("start_ms") if "start_ms" in sub else sub
        types = ordered["type"].tolist()
        starts = (
            pd.to_numeric(ordered["start_ms"], errors="coerce").to_numpy(float)
            if "start_ms" in ordered
            else np.full(len(ordered), np.nan)
        )
        durations = pd.to_numeric(ordered["duration_ms"], errors="coerce").to_numpy(float)
        amplitudes = (
            pd.to_numeric(ordered["amplitude_deg"], errors="coerce").to_numpy(float)
            if "amplitude_deg" in ordered
            else np.zeros(len(ordered))
        )
        pair_d: list[float] = []
        pair_a: list[float] = []
        pair_t: list[float] = []
        for i in range(len(types) - 1):
            if types[i] == "fixation" and types[i + 1] == "saccade":
                pair_d.append(durations[i])
                pair_a.append(amplitudes[i + 1])
                pair_t.append(starts[i])
        if not pair_d:
            continue
        if len(pair_d) < MIN_PAIRS:
            # a z-score over fewer than three pairs is not a usable standard score
            zd = np.full(len(pair_d), np.nan)
            za = np.full(len(pair_d), np.nan)
        else:
            zd = _zscore(pair_d)
            za = _zscore(pair_a)
        for idx, (d, a, t, z_d, z_a) in enumerate(zip(pair_d, pair_a, pair_t, zd, za)):
            rows.append(
                {
                    **meta,
                    "pair": idx,
                    "fixation_start_ms": t,
                    "fixation_ms": d,
                    "saccade_deg": a,
                    "z_fixation": z_d,
                    "z_saccade": z_a,
                    "k": (z_d - z_a) if np.isfinite(z_d) and np.isfinite(z_a) else np.nan,
                }
            )
    return pd.DataFrame(rows, columns=list(group_cols) + columns)


def coefficient_k_summary(segments: pd.DataFrame) -> dict[str, Any]:
    """Pooled K statistics and one row per recording.

    ``focal_ratio`` is the share of pairs with ``K > 0`` among the pairs whose K
    is defined; ``ambient_ratio`` the share with ``K < 0``.  A recording with no
    defined pair reports ``NaN`` rather than 0.
    """
    table = coefficient_k_table(segments)
    if table.empty:
        return {
            "n_pairs": 0,
            "n_defined": 0,
            "mean_k": math.nan,
            "median_k": math.nan,
            "focal_ratio": math.nan,
            "ambient_ratio": math.nan,
            "label": "판정 불가",
            "by_recording": [],
        }
    valid = table[np.isfinite(table["k"].to_numpy(float))]
    n_defined = int(len(valid))
    mean_k = float(valid["k"].mean()) if n_defined else math.nan
    focal = int((valid["k"] > 0).sum()) if n_defined else 0
    ambient = int((valid["k"] < 0).sum()) if n_defined else 0

    group_cols = _record_columns(table)
    rec_rows: list[dict[str, Any]] = []
    for meta, sub in _iter_recordings(table, group_cols):
        values = sub["k"].to_numpy(float)
        values = values[np.isfinite(values)]
        rec_rows.append(
            {
                **meta,
                "n_pairs": int(len(sub)),
                "n_defined": int(len(values)),
                "mean_k": float(values.mean()) if len(values) else math.nan,
                "focal_ratio": float((values > 0).mean()) if len(values) else math.nan,
                "ambient_ratio": float((values < 0).mean()) if len(values) else math.nan,
            }
        )

    label = "판정 불가"
    if math.isfinite(mean_k):
        # The mean of K over a complete recording is ~0 by construction (the two
        # z-score sets each sum to zero over the same pairs), so the label follows
        # the share of focal pairs, not the sign of the mean.
        focal_ratio = (focal / n_defined) if n_defined else math.nan
        if not math.isfinite(focal_ratio):
            label = "판정 불가"
        elif focal_ratio >= 0.55:
            label = "Focal 우세"
        elif focal_ratio <= 0.45:
            label = "Ambient 우세"
        else:
            label = "균형"
    return {
        "n_pairs": int(len(table)),
        "n_defined": n_defined,
        "mean_k": mean_k,
        "median_k": float(valid["k"].median()) if n_defined else math.nan,
        "focal_ratio": (focal / n_defined) if n_defined else math.nan,
        "ambient_ratio": (ambient / n_defined) if n_defined else math.nan,
        "label": label,
        "by_recording": _records(pd.DataFrame(rec_rows)),
    }


# --------------------------------------------------------------------------- #
# time bins
# --------------------------------------------------------------------------- #
@dataclass
class TimeBinAnalysis:
    """Per-bin temporal dynamics, pooled per condition and per recording."""

    edges: list[float]
    baseline_ms: float | None
    bins: pd.DataFrame
    per_recording: pd.DataFrame
    k: dict[str, Any]
    trend: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "edges_ms": [round(float(e), 3) for e in self.edges],
            "baseline_ms": self.baseline_ms,
            "bins": _records(self.bins),
            "per_recording": _records(self.per_recording),
            "k": {
                key: _jsonable(value) if key != "by_recording" else value
                for key, value in self.k.items()
            },
            "trend": self.trend,
            "note": (
                "시간창은 recording 시작(첫 segment 시각) 기준입니다. 고정 지속시간·도약 진폭·K는 "
                "해당 구간에서 시작한 응시/도약으로 계산하고, Δpupil은 구간 평균 동공 지름에서 "
                "기준선(첫 500 ms 또는 첫 구간) 평균을 뺀 값입니다. AOI 체류 비율은 그 구간의 "
                "응시시간 합 대비입니다. 구간이 짧으면 응시 수가 적어 값이 흔들립니다."
            ),
            "k_note": (
                "K는 고정 지속시간과 도약 진폭의 recording 내 z-score 차이입니다. 전체 recording에 걸쳐 "
                "평균 K를 내면 z-score의 합이 0이므로 구조적으로 0에 가까워집니다. 따라서 신호는 평균 "
                "K가 아니라 Focal 비율(K > 0의 비율)과 시간창별 K·Focal 비율 추이에서 읽습니다."
            ),
        }


def _resolve_edges(
    segments: pd.DataFrame,
    bin_edges_ms: Sequence[float] | None,
    n_bins: int,
) -> list[float]:
    if bin_edges_ms is not None:
        edges = sorted(float(e) for e in bin_edges_ms)
        if len(edges) < 2:
            raise ValueError("bin_edges_ms needs at least two edges (start and end).")
        if edges[0] > 0:
            edges = [0.0] + edges
        return edges
    span = 0.0
    if segments is not None and not segments.empty and "start_ms" in segments and "end_ms" in segments:
        group_cols = _record_columns(segments)
        for _, sub in _iter_recordings(segments, group_cols):
            base = float(sub["start_ms"].min())
            span = max(span, float(sub["end_ms"].max()) - base)
    span = span if span > 0 else 1.0
    count = max(2, int(n_bins))
    return [float(v) for v in np.linspace(0.0, span, count + 1)]


def _bin_index(rel_ms: float, edges: Sequence[float]) -> int | None:
    if not math.isfinite(rel_ms):
        return None
    for i in range(len(edges) - 1):
        last = i == len(edges) - 2
        if (edges[i] <= rel_ms < edges[i + 1]) or (last and rel_ms == edges[i + 1]):
            return i
    return None


def time_bin_analysis(
    segments: pd.DataFrame,
    *,
    frame: pd.DataFrame | None = None,
    aois: Sequence[Any] | None = None,
    screen: tuple[float, float] | None = None,
    bin_edges_ms: Sequence[float] | None = None,
    n_bins: int = 5,
    baseline_ms: float | None = 500.0,
) -> TimeBinAnalysis:
    """Fixation duration, saccade amplitude, K, Δpupil and AOI dwell per time bin.

    ``segments`` are the I-VT segments; ``frame`` (optional) supplies ``pupil``
    for the baseline-corrected pupil change; ``aois`` and ``screen`` (optional)
    add the AOI dwell ratio of each bin.  When ``bin_edges_ms`` is ``None`` the
    span of the longest recording is split into ``n_bins`` equal bins.
    """
    edges = _resolve_edges(segments, bin_edges_ms, n_bins)
    aoi_list = normalise_aois(aois, screen) if aois else []
    aoi_names = [a.name for a in aoi_list]
    group_cols = _record_columns(segments) if segments is not None else []
    frame_cols = _record_columns(frame) if frame is not None else []

    per_rows: list[dict[str, Any]] = []
    if segments is not None and not segments.empty:
        for meta, sub in _iter_recordings(segments, group_cols):
            base = float(sub["start_ms"].min()) if "start_ms" in sub else 0.0
            fix = sub[sub["type"] == "fixation"].copy()
            sac = sub[sub["type"] == "saccade"].copy()
            if "start_ms" in fix:
                fix["rel_ms"] = fix["start_ms"].astype(float) - base
            if "start_ms" in sac:
                sac["rel_ms"] = sac["start_ms"].astype(float) - base

            k_table = coefficient_k_table(sub)

            pupil_values, pupil_times = _pupil_of_recording(frame, meta, frame_cols)
            baseline = _pupil_baseline(pupil_values, pupil_times, edges, baseline_ms)

            labels = []
            if aoi_list:
                w, h = (float(v) for v in (screen or (np.nan, np.nan)))
                if not (w and h) or np.isnan(w) or np.isnan(h):
                    raise ValueError("Screen size is required for AOI time bins; pass screen=(width, height).")
                labels = [
                    _aoi_for_point(aoi_list, float(r.center_x), float(r.center_y), w, h)
                    for r in fix.itertuples()
                ]
                fix = fix.assign(_aoi=labels)

            for i in range(len(edges) - 1):
                lo, hi = edges[i], edges[i + 1]
                fix_in = fix[(fix["rel_ms"] >= lo) & (fix["rel_ms"] < hi)] if "rel_ms" in fix else fix.iloc[0:0]
                sac_in = sac[(sac["rel_ms"] >= lo) & (sac["rel_ms"] < hi)] if "rel_ms" in sac else sac.iloc[0:0]
                total_fix = float(fix_in["duration_ms"].sum()) if not fix_in.empty else 0.0
                row: dict[str, Any] = {
                    **meta,
                    "bin": i,
                    "bin_start_ms": lo,
                    "bin_end_ms": hi,
                    "fixation_count": int(len(fix_in)),
                    "fixation_mean_ms": float(fix_in["duration_ms"].mean()) if not fix_in.empty else math.nan,
                    "saccade_amplitude_mean_deg": (
                        float(sac_in["amplitude_deg"].mean()) if not sac_in.empty else math.nan
                    ),
                    "k_mean": math.nan,
                    "focal_ratio": math.nan,
                    "pupil_delta_mm": _pupil_bin_mean(pupil_values, pupil_times, lo, hi, baseline),
                }
                for name in aoi_names:
                    if "_aoi" in fix_in:
                        dwell = float(fix_in.loc[fix_in["_aoi"] == name, "duration_ms"].sum())
                        row[f"aoi_{str(name).replace(' ', '_')}_dwell_ratio"] = (
                            dwell / total_fix if total_fix > 0 else math.nan
                        )
                    else:
                        row[f"aoi_{str(name).replace(' ', '_')}_dwell_ratio"] = math.nan
                per_rows.append(row)

            # K per bin: the pair table of this recording keeps the within-recording
            # z-scores, and each pair is placed by the start of its fixation.
            if not k_table.empty:
                rel = k_table["fixation_start_ms"].to_numpy(float) - base
                for i in range(len(edges) - 1):
                    lo, hi = edges[i], edges[i + 1]
                    mask = (rel >= lo) & (rel < hi) & np.isfinite(k_table["k"].to_numpy(float))
                    values = k_table["k"].to_numpy(float)[mask]
                    target = per_rows[-(len(edges) - 1) + i]
                    if len(values):
                        target["k_mean"] = float(np.mean(values))
                        target["focal_ratio"] = float(np.mean(values > 0))

    per_recording = pd.DataFrame(per_rows)
    bins = _aggregate_bins(per_recording, edges)
    trend = ambient_focal_trend(per_recording, edges)
    k_summary = coefficient_k_summary(segments) if segments is not None else coefficient_k_summary(None)
    return TimeBinAnalysis(
        edges=edges,
        baseline_ms=baseline_ms,
        bins=bins,
        per_recording=per_recording,
        k=k_summary,
        trend=trend,
    )


def _pupil_of_recording(
    frame: pd.DataFrame | None,
    meta: dict[str, Any],
    frame_cols: Sequence[str],
) -> tuple[np.ndarray | None, np.ndarray | None]:
    if frame is None or "pupil" not in frame or frame.empty:
        return None, None
    sub = _select(frame, meta, frame_cols)
    if sub.empty or "time_ms" not in sub:
        return None, None
    pupil = pd.to_numeric(sub["pupil"], errors="coerce").to_numpy(float)
    valid = sub["valid"].fillna(False).astype(bool).to_numpy() if "valid" in sub else np.ones(len(sub), bool)
    times = sub["time_ms"].to_numpy(float)
    base = float(times.min())
    times = times - base
    pupil = np.where(valid, pupil, np.nan)
    return pupil, times


def _pupil_baseline(
    values: np.ndarray | None,
    times: np.ndarray | None,
    edges: Sequence[float],
    baseline_ms: float | None,
) -> float:
    if values is None or times is None:
        return math.nan
    if baseline_ms is not None and baseline_ms > 0:
        mask = times < baseline_ms
    else:
        mask = (times >= edges[0]) & (times < edges[1])
    selected = values[mask]
    selected = selected[np.isfinite(selected)]
    return float(selected.mean()) if len(selected) else math.nan


def _pupil_bin_mean(
    values: np.ndarray | None,
    times: np.ndarray | None,
    lo: float,
    hi: float,
    baseline: float,
) -> float:
    if values is None or times is None or not math.isfinite(baseline):
        return math.nan
    mask = (times >= lo) & (times < hi)
    selected = values[mask]
    selected = selected[np.isfinite(selected)]
    if not len(selected):
        return math.nan
    return float(selected.mean()) - baseline


def _aggregate_bins(per_recording: pd.DataFrame, edges: Sequence[float]) -> pd.DataFrame:
    columns = ["condition", "bin", "bin_start_ms", "bin_end_ms", "n_recordings"]
    if per_recording is None or per_recording.empty:
        return pd.DataFrame(columns=columns)
    numeric = [
        c
        for c in per_recording.columns
        if c not in {"bin", "bin_start_ms", "bin_end_ms", "condition", "subject", "trial"}
        and pd.api.types.is_numeric_dtype(per_recording[c])
    ]
    grouped = per_recording.copy()
    if "condition" not in grouped or grouped["condition"].isna().all():
        grouped["condition"] = "all"
    rows: list[dict[str, Any]] = []
    for (condition, bin_idx), sub in grouped.groupby(["condition", "bin"], dropna=False, sort=True):
        row: dict[str, Any] = {
            "condition": "all" if pd.isna(condition) else str(condition),
            "bin": int(bin_idx),
            "bin_start_ms": float(edges[int(bin_idx)]),
            "bin_end_ms": float(edges[int(bin_idx) + 1]),
            "n_recordings": int(len(sub)),
        }
        for col in numeric:
            values = pd.to_numeric(sub[col], errors="coerce").to_numpy(float)
            values = values[np.isfinite(values)]
            row[col] = float(values.mean()) if len(values) else math.nan
        rows.append(row)
    return pd.DataFrame(rows)


def ambient_focal_trend(per_recording: pd.DataFrame, edges: Sequence[float]) -> list[dict[str, Any]]:
    """First-bin → last-bin shift of the focal ratio, per condition.

    ``slope_per_s`` is the least-squares slope of the focal ratio against the
    bin midpoints (in seconds).  With fewer than two bins carrying a value the
    slope is ``NaN``.
    """
    if per_recording is None or per_recording.empty or "focal_ratio" not in per_recording:
        return []
    frame = per_recording.copy()
    if "condition" not in frame or frame["condition"].isna().all():
        frame["condition"] = "all"
    out: list[dict[str, Any]] = []
    for condition, sub in frame.groupby("condition", dropna=False, sort=True):
        grouped = sub.groupby("bin")["focal_ratio"].mean()
        grouped = grouped[np.isfinite(grouped.to_numpy(float))]
        if grouped.empty:
            continue
        first = float(grouped.iloc[0])
        last = float(grouped.iloc[-1])
        slope = math.nan
        if len(grouped) >= 2:
            xs = np.array([(edges[int(i)] + edges[int(i) + 1]) / 2000.0 for i in grouped.index], dtype=float)
            ys = grouped.to_numpy(float)
            if np.ptp(xs) > 0:
                slope = float(np.polyfit(xs, ys, 1)[0])
        out.append(
            {
                "condition": "all" if pd.isna(condition) else str(condition),
                "first_bin_focal_ratio": first,
                "last_bin_focal_ratio": last,
                "delta": last - first,
                "slope_per_s": slope,
            }
        )
    return out
