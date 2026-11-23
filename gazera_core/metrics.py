"""Descriptive eye-tracking metrics: fixation, saccade and AOI.

Every metric is defined from the canonical frame and the GAZERA I-VT segments,
so results do not depend on which software produced the export.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

__all__ = [
    "AOI",
    "DEFAULT_DVS",
    "TransitionAnalysis",
    "aoi_metrics",
    "aoi_transition_analysis",
    "condition_summary",
    "fixation_aoi_sequence",
    "fixation_summary",
    "gaze_entropy",
    "normalise_aois",
    "saccade_summary",
    "subject_metrics",
    "transition_matrix",
]

#: Dependent variables reported per recording and compared across conditions.
DEFAULT_DVS: tuple[str, ...] = (
    "fixation_count",
    "fixation_mean_ms",
    "fixation_median_ms",
    "fixation_rate_per_s",
    "saccade_count",
    "saccade_amplitude_mean_deg",
    "saccade_peak_velocity_mean_deg_s",
    "aoi_stationary_entropy_bits",
    "aoi_transition_entropy_bits",
)

#: Columns that identify one recording (same convention as the pipeline).
_GROUP_COLUMNS: tuple[str, ...] = ("subject", "trial", "condition")


@dataclass
class AOI:
    """A rectangular area of interest in normalised (0-1) media coordinates."""

    name: str
    x: float
    y: float
    w: float
    h: float
    color: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "x": self.x, "y": self.y, "w": self.w, "h": self.h, **(
            {"color": self.color} if self.color else {}
        )}

    def contains(self, xs: np.ndarray, ys: np.ndarray, width: float, height: float) -> np.ndarray:
        nx = xs / width
        ny = ys / height
        return (nx >= self.x) & (nx <= self.x + self.w) & (ny >= self.y) & (ny <= self.y + self.h)


def default_aois(bands: int = 3) -> list[AOI]:
    """Even horizontal bands across the stimulus (a neutral starting point)."""
    labels = ["상단", "중앙", "하단"] if bands == 3 else [f"영역 {i + 1}" for i in range(bands)]
    height = 1.0 / bands
    return [AOI(labels[i], 0.0, round(i * height, 4), 1.0, round(height, 4)) for i in range(bands)]


def normalise_aois(
    aois: Sequence[AOI | Mapping[str, Any]],
    screen: tuple[float, float] | None = None,
) -> list[AOI]:
    """Accept normalised or pixel rectangles and return normalised AOIs."""
    width, height = (screen or (1.0, 1.0))
    out: list[AOI] = []
    for idx, item in enumerate(aois):
        if isinstance(item, AOI):
            out.append(item)
            continue
        name = str(item.get("name") or f"AOI {idx + 1}")
        x, y = float(item.get("x", 0)), float(item.get("y", 0))
        w, h = float(item.get("w", 0)), float(item.get("h", 0))
        if max(x, y, w, h) > 1.0 and width and height and not math.isnan(width):
            x, w = x / width, w / width
            y, h = y / height, h / height
        out.append(AOI(name, x, y, w, h, item.get("color")))
    return out


def _recording_key(frame: pd.DataFrame) -> pd.Series | None:
    cols = [c for c in ("subject", "trial") if c in frame and frame[c].notna().any()]
    if not cols:
        return None
    return frame[cols].astype(str).agg(" | ".join, axis=1)


def _group_columns(frame: pd.DataFrame | None) -> list[str]:
    if frame is None:
        return []
    return [c for c in _GROUP_COLUMNS if c in frame and frame[c].notna().any()]


def _aoi_for_point(aois: Sequence[AOI], x: float, y: float, width: float, height: float) -> str | None:
    for aoi in aois:
        if aoi.x * width <= x <= (aoi.x + aoi.w) * width and aoi.y * height <= y <= (aoi.y + aoi.h) * height:
            return aoi.name
    return None


def fixation_aoi_sequence(
    segments: pd.DataFrame,
    aois: Sequence[AOI | Mapping[str, Any]],
    *,
    screen: tuple[float, float] | None = None,
) -> pd.DataFrame:
    """Ordered fixation -> AOI labels for every recording.

    One row per fixation segment (saccades are left out), with ``aoi`` set to the
    first AOI whose rectangle contains the fixation centroid, or ``None`` when
    the fixation fell outside every AOI.  The order is the segment start time.
    """
    columns = list(_GROUP_COLUMNS) + ["order", "aoi", "start_ms", "duration_ms"]
    if segments is None or segments.empty or not aois:
        return pd.DataFrame(columns=columns)
    width, height = screen or (np.nan, np.nan)
    if not width or not height or np.isnan(width) or np.isnan(height):
        raise ValueError("Screen size is required for AOI transitions; pass screen=(width, height).")
    aoi_list = normalise_aois(aois, (float(width), float(height)))
    fix = segments[segments["type"] == "fixation"] if "type" in segments else segments
    if fix.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, Any]] = []
    group_cols = _group_columns(fix)
    groups = fix.groupby(group_cols, dropna=False, sort=False) if group_cols else [((), fix)]
    for key, sub in groups:
        if not isinstance(key, tuple):
            key = (key,)
        meta = {col: (None if pd.isna(v) else v) for col, v in zip(group_cols, key)}
        ordered = sub.sort_values("start_ms") if "start_ms" in sub else sub
        for order, (_, seg) in enumerate(ordered.iterrows()):
            label = _aoi_for_point(
                aoi_list, float(seg["center_x"]), float(seg["center_y"]), float(width), float(height)
            )
            rows.append(
                {
                    **meta,
                    "order": order,
                    "aoi": label,
                    "start_ms": float(seg.get("start_ms", np.nan)),
                    "duration_ms": float(seg.get("duration_ms", 0.0)),
                }
            )
    return pd.DataFrame(rows, columns=columns)


def _entropy_from_labels(labels: Sequence[str | None], names: Sequence[str]) -> dict[str, Any]:
    """Transition counts and gaze entropy for one ordered label sequence."""
    n = len(names)
    index = {name: i for i, name in enumerate(names)}
    counts = np.zeros((n, n), dtype=float)
    if n:
        # Only adjacent fixations that are both inside AOIs make a transition;
        # a fixation outside every AOI breaks the chain, and A->A is not a switch.
        for a, b in zip(labels, list(labels)[1:]):
            if a is None or b is None or a == b:
                continue
            if a in index and b in index:
                counts[index[a], index[b]] += 1
    labeled = [label for label in labels if label is not None and label in index]
    visits = np.zeros(n, dtype=float)
    for label in labeled:
        visits[index[label]] += 1
    total = float(visits.sum())
    pi = visits / total if total > 0 else np.zeros(n, dtype=float)

    nonzero = pi[pi > 0]
    stationary = float(-(nonzero * np.log2(nonzero)).sum()) if len(nonzero) else 0.0

    row_sums = counts.sum(axis=1)
    row_entropy = np.zeros(n, dtype=float)
    for i in range(n):
        if row_sums[i] > 0:
            p = counts[i][counts[i] > 0] / row_sums[i]
            row_entropy[i] = float(-(p * np.log2(p)).sum())
    transition = float((pi * row_entropy).sum())

    norm = math.log2(n) if n > 1 else 0.0
    return {
        "counts": counts,
        "fixations": visits,
        "pi": pi,
        "n_fixations": int(len(labeled)),
        "n_transitions": int(counts.sum()),
        "visited_aois": int((visits > 0).sum()),
        "stationary_entropy_bits": stationary,
        "transition_entropy_bits": transition,
        "stationary_entropy_normalized": stationary / norm if norm else 0.0,
        "transition_entropy_normalized": transition / norm if norm else 0.0,
    }


def _aggregate_labels(label_lists: Sequence[Sequence[str | None]], names: Sequence[str]) -> dict[str, Any]:
    """Pool several recordings without counting transitions across their edges."""
    n = len(names)
    counts = np.zeros((n, n), dtype=float)
    visits = np.zeros(n, dtype=float)
    index = {name: i for i, name in enumerate(names)}
    fixations = transitions = 0
    for labels in label_lists:
        stats = _entropy_from_labels(labels, names)
        counts += stats["counts"]
        visits += stats["fixations"]
        fixations += stats["n_fixations"]
        transitions += stats["n_transitions"]
    pi = visits / visits.sum() if visits.sum() > 0 else np.zeros(n, dtype=float)
    nonzero = pi[pi > 0]
    stationary = float(-(nonzero * np.log2(nonzero)).sum()) if len(nonzero) else 0.0
    row_sums = counts.sum(axis=1)
    row_entropy = np.zeros(n, dtype=float)
    for i in range(n):
        if row_sums[i] > 0:
            p = counts[i][counts[i] > 0] / row_sums[i]
            row_entropy[i] = float(-(p * np.log2(p)).sum())
    transition = float((pi * row_entropy).sum())
    norm = math.log2(n) if n > 1 else 0.0
    return {
        "counts": counts,
        "fixations": visits,
        "pi": pi,
        "n_fixations": int(fixations),
        "n_transitions": int(transitions),
        "visited_aois": int((visits > 0).sum()),
        "stationary_entropy_bits": stationary,
        "transition_entropy_bits": transition,
        "stationary_entropy_normalized": stationary / norm if norm else 0.0,
        "transition_entropy_normalized": transition / norm if norm else 0.0,
    }


def transition_matrix(
    sequence: pd.DataFrame | Sequence[str | None],
    aoi_names: Sequence[str],
) -> pd.DataFrame:
    """AOI-to-AOI transition counts (rows = from, columns = to).

    ``sequence`` is either the table returned by :func:`fixation_aoi_sequence`
    (all recordings pooled without cross-recording edges) or one ordered list of
    AOI labels.  Self-transitions and fixations outside every AOI are not counted.
    """
    names = list(aoi_names)
    if isinstance(sequence, pd.DataFrame):
        label_lists = _label_lists(sequence)
        stats = _aggregate_labels(label_lists, names)
    else:
        stats = _entropy_from_labels(list(sequence), names)
    return pd.DataFrame(stats["counts"], index=pd.Index(names, name="aoi_from"), columns=list(names))


def gaze_entropy(
    sequence: pd.DataFrame | Sequence[str | None],
    aoi_names: Sequence[str],
) -> dict[str, Any]:
    """Stationary and transition gaze entropy (Krejtz et al., 2014).

    ``H_s = −Σ π_i log2 π_i`` over the share of fixations per AOI, and
    ``H_t = Σ π_i · (−Σ_j p_ij log2 p_ij)`` over the AOI transition matrix.
    Both are reported in bits and normalised by ``log2(k)`` (k = number of
    defined AOIs); normalised values are 0 when k ≤ 1.
    """
    names = list(aoi_names)
    if isinstance(sequence, pd.DataFrame):
        label_lists = _label_lists(sequence)
        stats = _aggregate_labels(label_lists, names)
    else:
        stats = _entropy_from_labels(list(sequence), names)
    return {
        key: stats[key]
        for key in (
            "n_fixations",
            "n_transitions",
            "visited_aois",
            "stationary_entropy_bits",
            "transition_entropy_bits",
            "stationary_entropy_normalized",
            "transition_entropy_normalized",
        )
    }


def _label_lists(sequence: pd.DataFrame) -> list[list[str | None]]:
    group_cols = _group_columns(sequence)
    if sequence is None or sequence.empty:
        return []
    out: list[list[str | None]] = []
    if group_cols:
        for _, sub in sequence.groupby(group_cols, dropna=False, sort=False):
            ordered = sub.sort_values("order") if "order" in sub else sub
            out.append([None if pd.isna(v) else str(v) for v in ordered["aoi"]])
    else:
        ordered = sequence.sort_values("order") if "order" in sequence else sequence
        out.append([None if pd.isna(v) else str(v) for v in ordered["aoi"]])
    return out


@dataclass
class TransitionAnalysis:
    """AOI transition matrices and gaze entropy for one analysis run."""

    aois: list[str]
    counts: pd.DataFrame
    probabilities: pd.DataFrame
    by_condition: pd.DataFrame
    by_recording: pd.DataFrame
    pooled: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "aois": self.aois,
            "counts": [[None if pd.isna(v) else int(v) for v in row] for row in self.counts.to_numpy()],
            "probabilities": [
                [None if pd.isna(v) else round(float(v), 6) for v in row] for row in self.probabilities.to_numpy()
            ],
            "by_condition": _records(self.by_condition),
            "by_recording": _records(self.by_recording),
            "pooled": {
                k: (round(v, 6) if isinstance(v, float) else v)
                for k, v in self.pooled.items()
                if k not in {"counts", "fixations", "pi"}
            },
            "note": (
                "Transitions are counted only between consecutive fixations that are both inside an AOI "
                "and differ; recordings are pooled without counting edges between them. "
                "Stationary entropy uses the AOI share of fixations, transition entropy the AOI "
                "transition matrix weighted by that share (Krejtz et al., 2014)."
            ),
        }


def aoi_transition_analysis(
    segments: pd.DataFrame,
    aois: Sequence[AOI | Mapping[str, Any]],
    *,
    screen: tuple[float, float] | None = None,
) -> TransitionAnalysis:
    """Transition matrix, per-condition summary and gaze entropy."""
    aoi_list = normalise_aois(aois, screen)
    names = [a.name for a in aoi_list]
    sequence = fixation_aoi_sequence(segments, aoi_list, screen=screen)
    label_lists = _label_lists(sequence)
    pooled = _aggregate_labels(label_lists, names)

    counts = pd.DataFrame(pooled["counts"], index=pd.Index(names, name="aoi_from"), columns=list(names))
    row_sums = counts.sum(axis=1)
    probabilities = counts.div(row_sums.replace(0, np.nan), axis=0).fillna(0.0)

    # per recording
    rec_rows: list[dict[str, Any]] = []
    group_cols = _group_columns(sequence)
    if not sequence.empty:
        groups = sequence.groupby(group_cols, dropna=False, sort=False) if group_cols else [((), sequence)]
        for key, sub in groups:
            if not isinstance(key, tuple):
                key = (key,)
            meta = {col: (None if pd.isna(v) else v) for col, v in zip(group_cols, key)}
            ordered = sub.sort_values("order")
            stats = _entropy_from_labels([None if pd.isna(v) else str(v) for v in ordered["aoi"]], names)
            rec_rows.append(
                {
                    **meta,
                    "recordings": 1,
                    **{k: v for k, v in stats.items() if k not in {"counts", "fixations", "pi"}},
                    "stationary_entropy_bits": round(stats["stationary_entropy_bits"], 4),
                    "transition_entropy_bits": round(stats["transition_entropy_bits"], 4),
                    "stationary_entropy_normalized": round(stats["stationary_entropy_normalized"], 4),
                    "transition_entropy_normalized": round(stats["transition_entropy_normalized"], 4),
                }
            )
    by_recording = pd.DataFrame(rec_rows)

    # per condition (pooled inside each condition, still no cross-recording edges)
    cond_rows: list[dict[str, Any]] = []
    if not sequence.empty and "condition" in sequence and sequence["condition"].notna().any():
        for cond, sub in sequence.groupby("condition", dropna=False, sort=True):
            stats = _aggregate_labels(_label_lists(sub), names)
            cond_rows.append(_condition_rows(cond, stats, names))
    elif not sequence.empty:
        cond_rows.append(_condition_rows("all", pooled, names))
    by_condition = pd.DataFrame([row for rows in cond_rows for row in rows])

    return TransitionAnalysis(
        aois=names,
        counts=counts,
        probabilities=probabilities,
        by_condition=by_condition,
        by_recording=by_recording,
        pooled=pooled,
    )


def _condition_rows(condition: Any, stats: dict[str, Any], names: Sequence[str]) -> list[dict[str, Any]]:
    counts = stats["counts"]
    row_sums = counts.sum(axis=1)
    rows: list[dict[str, Any]] = []
    for i, a in enumerate(names):
        for j, b in enumerate(names):
            rows.append(
                {
                    "condition": None if pd.isna(condition) else str(condition),
                    "aoi_from": a,
                    "aoi_to": b,
                    "count": int(counts[i, j]),
                    "probability": round(float(counts[i, j] / row_sums[i]), 6) if row_sums[i] > 0 else 0.0,
                    "n_transitions": int(stats["n_transitions"]),
                    "stationary_entropy_bits": round(stats["stationary_entropy_bits"], 4),
                    "transition_entropy_bits": round(stats["transition_entropy_bits"], 4),
                    "transition_entropy_normalized": round(stats["transition_entropy_normalized"], 4),
                }
            )
    return rows


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    return df.replace({np.nan: None}).to_dict(orient="records")


def fixation_summary(segments: pd.DataFrame) -> dict[str, Any]:
    """Fixation count and duration statistics (per pooled set of segments)."""
    if segments is None or segments.empty:
        return {
            "fixation_count": 0,
            "fixation_total_ms": 0.0,
            "fixation_mean_ms": 0.0,
            "fixation_median_ms": 0.0,
            "fixation_min_ms": 0.0,
            "fixation_max_ms": 0.0,
            "fixation_rate_per_s": 0.0,
        }
    fix = segments[segments["type"] == "fixation"]
    total = float(fix["duration_ms"].sum()) if not fix.empty else 0.0
    span = float(segments["duration_ms"].sum()) / 1000.0
    return {
        "fixation_count": int(len(fix)),
        "fixation_total_ms": total,
        "fixation_mean_ms": float(fix["duration_ms"].mean()) if not fix.empty else 0.0,
        "fixation_median_ms": float(fix["duration_ms"].median()) if not fix.empty else 0.0,
        "fixation_min_ms": float(fix["duration_ms"].min()) if not fix.empty else 0.0,
        "fixation_max_ms": float(fix["duration_ms"].max()) if not fix.empty else 0.0,
        "fixation_rate_per_s": float(len(fix) / span) if span > 0 else 0.0,
    }


def saccade_summary(segments: pd.DataFrame) -> dict[str, Any]:
    """Saccade frequency, amplitude and velocity statistics."""
    if segments is None or segments.empty:
        return {
            "saccade_count": 0,
            "saccade_rate_per_s": 0.0,
            "saccade_amplitude_mean_deg": 0.0,
            "saccade_amplitude_median_deg": 0.0,
            "saccade_amplitude_max_deg": 0.0,
            "saccade_mean_velocity_deg_s": 0.0,
            "saccade_peak_velocity_mean_deg_s": 0.0,
        }
    sac = segments[segments["type"] == "saccade"]
    span = float(segments["duration_ms"].sum()) / 1000.0
    return {
        "saccade_count": int(len(sac)),
        "saccade_rate_per_s": float(len(sac) / span) if span > 0 else 0.0,
        "saccade_amplitude_mean_deg": float(sac["amplitude_deg"].mean()) if not sac.empty else 0.0,
        "saccade_amplitude_median_deg": float(sac["amplitude_deg"].median()) if not sac.empty else 0.0,
        "saccade_amplitude_max_deg": float(sac["amplitude_deg"].max()) if not sac.empty else 0.0,
        "saccade_mean_velocity_deg_s": float(sac["mean_velocity_deg_s"].mean()) if not sac.empty else 0.0,
        "saccade_peak_velocity_mean_deg_s": float(sac["peak_velocity_deg_s"].mean()) if not sac.empty else 0.0,
    }


def aoi_metrics(
    frame: pd.DataFrame,
    aois: Sequence[AOI | Mapping[str, Any]],
    *,
    segments: pd.DataFrame | None = None,
    screen: tuple[float, float] | None = None,
    min_visit_ms: float = 40.0,
) -> pd.DataFrame:
    """Per recording x AOI metrics: dwell, dwell ratio, visits, TTFF.

    Dwell and visits are computed on fixation segments when they are supplied
    (the standard AOI definition), and on valid samples otherwise.
    """
    width, height = screen or frame.attrs.get("screen", (np.nan, np.nan))
    if (width is None or np.isnan(width)) and "media_width" in frame:
        width = float(frame["media_width"].dropna().median())
    if (height is None or np.isnan(height)) and "media_height" in frame:
        height = float(frame["media_height"].dropna().median())
    if not width or not height or np.isnan(width) or np.isnan(height):
        raise ValueError("Screen size is required for AOI metrics; pass screen=(width, height).")
    aoi_list = normalise_aois(aois, (float(width), float(height)))

    group_cols = [c for c in ("subject", "trial", "condition") if c in frame and frame[c].notna().any()]
    rows: list[dict[str, Any]] = []

    for key, sub in frame.groupby(group_cols, dropna=False, sort=False) if group_cols else [((), frame)]:
        if not isinstance(key, tuple):
            key = (key,)
        meta = {col: (None if pd.isna(v) else v) for col, v in zip(group_cols, key)}
        cond = sub["condition"].iloc[0] if "condition" in sub and len(sub) else None
        valid = sub["valid"].fillna(False).astype(bool) if "valid" in sub else pd.Series(True, index=sub.index)
        base = float(sub["time_ms"].min()) if len(sub) else 0.0

        seg_sub = None
        times = sub["time_ms"].to_numpy(float) if len(sub) else np.array([])
        dts = np.diff(times, append=times[-1] if len(times) else 0.0) if len(times) else np.array([])
        if len(dts):
            dts = np.clip(dts, 0, float(np.nanmedian(dts)) * 2)
        ok = valid & sub["gaze_x"].notna() & sub["gaze_y"].notna() if len(sub) else pd.Series(dtype=bool)
        total_valid_ms = float(np.nansum(dts[ok.to_numpy()])) if len(dts) else 0.0
        if segments is not None and not segments.empty:
            seg_sub = segments
            for col, val in meta.items():
                seg_sub = seg_sub[seg_sub[col] == val]
            seg_sub = seg_sub[seg_sub["type"] == "fixation"]
            total_fix = float(seg_sub["duration_ms"].sum())
        else:
            total_fix = total_valid_ms

        for aoi in aoi_list:
            if seg_sub is not None and not seg_sub.empty:
                inside = aoi.contains(
                    seg_sub["center_x"].to_numpy(float), seg_sub["center_y"].to_numpy(float), float(width), float(height)
                )
                dwell = float(seg_sub.loc[inside, "duration_ms"].sum())
                visits = int(inside.sum())
                first = float(seg_sub.loc[inside, "start_ms"].min()) if inside.any() else math.nan
                durations = seg_sub.loc[inside, "duration_ms"]
                mean_fix = float(durations.mean()) if len(durations) else 0.0
            else:
                inside_mask = pd.Series(False, index=sub.index)
                if ok.any():
                    inside_mask.loc[ok] = aoi.contains(
                        sub.loc[ok, "gaze_x"].to_numpy(float),
                        sub.loc[ok, "gaze_y"].to_numpy(float),
                        float(width),
                        float(height),
                    )
                flag = inside_mask.to_numpy()
                dwell = float(np.nansum(dts[flag])) if len(dts) else 0.0
                visits = 0
                run = 0.0
                run_len = 0
                best = 0.0
                for i, is_in in enumerate(flag):
                    if is_in:
                        run_len += 1
                        run += float(dts[i]) if i < len(dts) else 0.0
                    else:
                        if run_len and run >= min_visit_ms:
                            visits += 1
                            best = max(best, run)
                        run, run_len = 0.0, 0
                if run_len and run >= min_visit_ms:
                    visits += 1
                    best = max(best, run)
                first = float(times[int(np.argmax(flag))]) if flag.any() else math.nan
                mean_fix = best
            rows.append(
                {
                    **meta,
                    "condition": cond,
                    "aoi": aoi.name,
                    "aoi_x": aoi.x,
                    "aoi_y": aoi.y,
                    "aoi_w": aoi.w,
                    "aoi_h": aoi.h,
                    "dwell_ms": dwell,
                    "dwell_ratio": (dwell / total_fix) if total_fix > 0 else 0.0,
                    "visits": visits,
                    "ttff_ms": (first - base) if first == first else math.nan,
                    "mean_dwell_ms": mean_fix,
                }
            )
    return pd.DataFrame(rows)


def subject_metrics(
    frame: pd.DataFrame,
    segments: pd.DataFrame,
    aois: Sequence[AOI | Mapping[str, Any]] | None = None,
    *,
    screen: tuple[float, float] | None = None,
) -> pd.DataFrame:
    """One row per (subject, trial) recording with every headline metric."""
    group_cols = [c for c in ("subject", "trial", "condition") if c in frame and frame[c].notna().any()]
    width, height = screen or frame.attrs.get("screen", (np.nan, np.nan))
    rows: list[dict[str, Any]] = []

    for key, sub in frame.groupby(group_cols, dropna=False, sort=False) if group_cols else [((), frame)]:
        if not isinstance(key, tuple):
            key = (key,)
        meta = {col: (None if pd.isna(v) else v) for col, v in zip(group_cols, key)}
        seg = segments
        if seg is not None and not seg.empty:
            for col, val in meta.items():
                seg = seg[seg[col] == val]
        fix = fixation_summary(seg)
        sac = saccade_summary(seg)
        duration_s = float(sub["time_ms"].max() - sub["time_ms"].min()) / 1000.0 if len(sub) > 1 else 0.0
        valid = float(sub["valid"].fillna(False).mean()) if "valid" in sub and len(sub) else 0.0
        row = {
            **meta,
            "condition": sub["condition"].iloc[0] if "condition" in sub and len(sub) else None,
            "n_samples": int(len(sub)),
            "duration_s": duration_s,
            "valid_ratio": valid,
            **fix,
            **sac,
        }
        if aois:
            tab = aoi_metrics(sub, aois, segments=seg, screen=(float(width), float(height))) if len(sub) else pd.DataFrame()
            for _, aoi_row in tab.iterrows():
                key_name = str(aoi_row["aoi"]).replace(" ", "_")
                row[f"aoi_{key_name}_dwell_ms"] = float(aoi_row["dwell_ms"])
                row[f"aoi_{key_name}_dwell_ratio"] = float(aoi_row["dwell_ratio"])
                row[f"aoi_{key_name}_visits"] = int(aoi_row["visits"])
                row[f"aoi_{key_name}_ttff_ms"] = float(aoi_row["ttff_ms"]) if aoi_row["ttff_ms"] == aoi_row["ttff_ms"] else None
            if width and height and not np.isnan(width) and not np.isnan(height):
                aoi_list = normalise_aois(aois, (float(width), float(height)))
                fix_seg = seg[seg["type"] == "fixation"].sort_values("start_ms") if seg is not None and not seg.empty else None
                labels = [
                    _aoi_for_point(aoi_list, float(r.center_x), float(r.center_y), float(width), float(height))
                    for r in (fix_seg.itertuples() if fix_seg is not None else [])
                ]
                entropy = _entropy_from_labels(labels, [a.name for a in aoi_list])
                row["aoi_transition_count"] = entropy["n_transitions"]
                row["aoi_stationary_entropy_bits"] = round(entropy["stationary_entropy_bits"], 4)
                row["aoi_transition_entropy_bits"] = round(entropy["transition_entropy_bits"], 4)
        rows.append(row)

    out = pd.DataFrame(rows)
    if not out.empty and "subject" not in out and "trial" not in out:
        out.insert(0, "recording", "all")
    return out


def condition_summary(subject_df: pd.DataFrame, dvs: Iterable[str] | None = None) -> pd.DataFrame:
    """Long-format descriptive statistics per condition for each DV."""
    if subject_df is None or subject_df.empty:
        return pd.DataFrame(columns=["metric", "condition", "n", "mean", "sd", "median", "iqr"])
    dvs = list(dvs or DEFAULT_DVS)
    dvs += [c for c in subject_df.columns if c.startswith("aoi_") and c.endswith("_dwell_ratio") and c not in dvs]
    dvs = [d for d in dvs if d in subject_df.columns]
    group = "condition" if "condition" in subject_df and subject_df["condition"].notna().any() else None
    rows = []
    for dv in dvs:
        series_all = pd.to_numeric(subject_df[dv], errors="coerce")
        if group is None:
            values = series_all.dropna()
            rows.append(
                {
                    "metric": dv,
                    "condition": "all",
                    "n": int(values.count()),
                    "mean": float(values.mean()) if len(values) else math.nan,
                    "sd": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                    "median": float(values.median()) if len(values) else math.nan,
                    "iqr": float(values.quantile(0.75) - values.quantile(0.25)) if len(values) else math.nan,
                }
            )
            continue
        for cond, sub in subject_df.groupby(group, sort=True):
            values = pd.to_numeric(sub[dv], errors="coerce").dropna()
            rows.append(
                {
                    "metric": dv,
                    "condition": str(cond),
                    "n": int(values.count()),
                    "mean": float(values.mean()) if len(values) else math.nan,
                    "sd": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                    "median": float(values.median()) if len(values) else math.nan,
                    "iqr": float(values.quantile(0.75) - values.quantile(0.25)) if len(values) else math.nan,
                }
            )
    return pd.DataFrame(rows)
