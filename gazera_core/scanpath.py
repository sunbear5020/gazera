"""Spatial dispersion and scanpath similarity.

Three descriptions of the same fixations, from three angles:

**How widely did the gaze scatter?**  The bivariate contour ellipse area
(BCEA; Steinman, 1965; Timberlake et al., 2005) fits an ellipse to the fixation
centroids at a stated probability mass.  ``BCEA_68`` covers one standard
deviation, ``BCEA_95`` two; it is reported in ``px²`` and, when a pixel-per-degree
estimate is supplied, in ``deg²``.

    BCEA = 2 π k σ_x σ_y √(1 − ρ²),   k = −ln(1 − P)

**Were the fixations clustered or spread evenly?**  The nearest-neighbour index
(NNI; Clark & Evans, 1954; Di Nocera et al., 2007) compares the observed mean
nearest-neighbour distance with the distance expected under a random
distribution of the same density:

    R = d̄_obs / d̄_exp,   d̄_exp = 0.5 √(A / n)

``R < 1`` clustering, ``R ≈ 1`` random, ``R > 1`` an even spread.  The screen
area ``A`` is the reference region, so R is only meaningful when it is stated
which region the fixations were free to land in.

**Did two people look the same way?**  Each recording becomes a string of AOI
visits; two strings are compared with the normalised Levenshtein distance
(Cristino et al., 2010), giving a similarity in 0–1.  Collapsing consecutive
repeats compares the *order* of areas visited; the uncollapsed string also
weights how long each area held the gaze.

All three are *derived* indices of the I-VT segments.  BC EA and NNI depend on
how many fixations were found and where the AOI/region boundaries lie, and the
string similarity is *exploratory*: with few fixations a short string can match
by chance, so it orders conditions, it does not test them.

License: MIT · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from .metrics import _GROUP_COLUMNS, fixation_aoi_sequence, normalise_aois

__all__ = [
    "BCEA_LEVELS",
    "SpatialScanpath",
    "bcea",
    "bcea_table",
    "inter_subject_similarity",
    "levenshtein",
    "nearest_neighbor_index",
    "nni_table",
    "scanpath_similarity",
    "spatial_scanpath_analysis",
]

#: Coverage levels reported for every recording.
BCEA_LEVELS: tuple[float, ...] = (0.68, 0.95)


def _finite(values: Sequence[float]) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    return arr[np.isfinite(arr)]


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
# BCEA
# --------------------------------------------------------------------------- #
def bcea(
    xs: Sequence[float],
    ys: Sequence[float],
    *,
    level: float = 0.68,
    px_per_deg: float | None = None,
) -> dict[str, Any]:
    """Bivariate contour ellipse area of the given points.

    ``level`` is the probability mass the ellipse should cover (0 < level < 1);
    0.68 gives one standard deviation, 0.95 two.  Fewer than three finite
    points, or a degenerate spread, yield ``NaN`` areas.
    """
    if not 0.0 < level < 1.0:
        raise ValueError("level must be between 0 and 1 (0.68 and 0.95 are the usual choices).")
    x = _finite(xs)
    y = _finite(ys)
    n = int(min(len(x), len(y)))
    result: dict[str, Any] = {
        "level": level,
        "n": n,
        "sd_x_px": math.nan,
        "sd_y_px": math.nan,
        "rho": math.nan,
        "k": float(-math.log(1.0 - level)),
        "area_px2": math.nan,
        "area_deg2": math.nan,
    }
    if n < 3:
        return result
    x, y = x[:n], y[:n]
    sd_x = float(np.std(x, ddof=1))
    sd_y = float(np.std(y, ddof=1))
    result["sd_x_px"] = sd_x
    result["sd_y_px"] = sd_y
    if sd_x == 0 or sd_y == 0:
        result["area_px2"] = 0.0
        result["area_deg2"] = 0.0 if px_per_deg else math.nan
        result["rho"] = 0.0
        return result
    rho = float(np.corrcoef(x, y)[0, 1])
    if not math.isfinite(rho):
        rho = 0.0
    rho = max(-1.0, min(1.0, rho))
    result["rho"] = rho
    area = 2.0 * math.pi * result["k"] * sd_x * sd_y * math.sqrt(max(0.0, 1.0 - rho * rho))
    result["area_px2"] = float(area)
    if px_per_deg:
        result["area_deg2"] = float(area / (float(px_per_deg) ** 2))
    return result


def bcea_table(
    segments: pd.DataFrame,
    *,
    levels: Sequence[float] = BCEA_LEVELS,
    px_per_deg: float | None = None,
) -> pd.DataFrame:
    """One row per recording with the BCEA at every requested level."""
    base_columns = list(_GROUP_COLUMNS)
    columns = base_columns + ["n_fixations", "bcea_68_px2", "bcea_95_px2", "bcea_68_deg2", "bcea_95_deg2"]
    if segments is None or segments.empty or "type" not in segments:
        return pd.DataFrame(columns=columns)
    fix = segments[segments["type"] == "fixation"]
    if fix.empty:
        return pd.DataFrame(columns=columns)
    group_cols = [c for c in _GROUP_COLUMNS if c in fix and fix[c].notna().any()]
    rows: list[dict[str, Any]] = []
    groups = fix.groupby(group_cols, dropna=False, sort=False) if group_cols else [((), fix)]
    for key, sub in groups:
        if not isinstance(key, tuple):
            key = (key,)
        meta = {col: (None if pd.isna(v) else v) for col, v in zip(group_cols, key)}
        values = {
            level: bcea(
                sub["center_x"].to_numpy(float),
                sub["center_y"].to_numpy(float),
                level=level,
                px_per_deg=px_per_deg,
            )
            for level in levels
        }
        row: dict[str, Any] = {**meta, "n_fixations": int(len(sub))}
        for level, item in values.items():
            tag = f"{int(round(level * 100))}"
            row[f"bcea_{tag}_px2"] = item["area_px2"]
            row[f"bcea_{tag}_deg2"] = item["area_deg2"]
        rows.append(row)
    frame = pd.DataFrame(rows)
    wanted = [c for c in columns if c in frame.columns]
    extra = [c for c in frame.columns if c not in wanted]
    return frame[wanted + extra]


# --------------------------------------------------------------------------- #
# nearest-neighbour index
# --------------------------------------------------------------------------- #
def nearest_neighbor_index(
    xs: Sequence[float],
    ys: Sequence[float],
    *,
    area: float | None = None,
    perimeter: float | None = None,
) -> dict[str, Any]:
    """Clark–Evans nearest-neighbour index for a set of fixation points.

    ``area`` is the reference region in px² (normally screen width × height).
    When ``perimeter`` is also given, the Donnelly (1978) edge-corrected
    expectation is reported alongside the plain Clark–Evans one; with fixations
    near the screen border the plain index overstates clustering, so the
    corrected value is the one to read.
    """
    x = _finite(xs)
    y = _finite(ys)
    n = int(min(len(x), len(y)))
    result: dict[str, Any] = {
        "n": n,
        "mean_nn_px": math.nan,
        "expected_nn_px": math.nan,
        "nni": math.nan,
        "nni_edge_corrected": math.nan,
        "z": math.nan,
        "label": "판정 불가",
    }
    if n < 3 or not area or area <= 0:
        return result
    x, y = x[:n], y[:n]
    diff = np.hypot(x[:, None] - x[None, :], y[:, None] - y[None, :])
    np.fill_diagonal(diff, np.inf)
    nearest = diff.min(axis=1)
    mean_nn = float(nearest.mean())
    expected = 0.5 * math.sqrt(area / n)
    result["mean_nn_px"] = mean_nn
    result["expected_nn_px"] = expected
    if expected <= 0:
        return result
    r = mean_nn / expected
    result["nni"] = float(r)
    se = 0.26136 * math.sqrt(area / (n * n))
    result["z"] = float((mean_nn - expected) / se) if se > 0 else math.nan
    if perimeter and perimeter > 0:
        corrected = 0.5 * math.sqrt(area / n) + (0.0514 + 0.0412 / math.sqrt(n)) * perimeter / n
        if corrected > 0:
            result["nni_edge_corrected"] = float(mean_nn / corrected)
    value = result["nni_edge_corrected"] if math.isfinite(result["nni_edge_corrected"]) else r
    result["label"] = "군집 (clustered)" if value < 0.95 else ("균등 (dispersed)" if value > 1.05 else "무작위 근사 (random)")
    return result


def nni_table(
    segments: pd.DataFrame,
    *,
    screen: tuple[float, float],
) -> pd.DataFrame:
    """One row per recording with the nearest-neighbour index of its fixations."""
    columns = list(_GROUP_COLUMNS) + ["n", "mean_nn_px", "expected_nn_px", "nni", "nni_edge_corrected", "label"]
    width, height = float(screen[0]), float(screen[1])
    area = width * height
    perimeter = 2.0 * (width + height)
    if segments is None or segments.empty or "type" not in segments:
        return pd.DataFrame(columns=columns)
    fix = segments[segments["type"] == "fixation"]
    if fix.empty:
        return pd.DataFrame(columns=columns)
    group_cols = [c for c in _GROUP_COLUMNS if c in fix and fix[c].notna().any()]
    rows: list[dict[str, Any]] = []
    groups = fix.groupby(group_cols, dropna=False, sort=False) if group_cols else [((), fix)]
    for key, sub in groups:
        if not isinstance(key, tuple):
            key = (key,)
        meta = {col: (None if pd.isna(v) else v) for col, v in zip(group_cols, key)}
        stats = nearest_neighbor_index(
            sub["center_x"].to_numpy(float),
            sub["center_y"].to_numpy(float),
            area=area,
            perimeter=perimeter,
        )
        rows.append({**meta, **stats})
    frame = pd.DataFrame(rows)
    wanted = [c for c in columns if c in frame.columns]
    extra = [c for c in frame.columns if c not in wanted]
    return frame[wanted + extra]


# --------------------------------------------------------------------------- #
# scanpath strings
# --------------------------------------------------------------------------- #
def _levenshtein_distance(a: Sequence[str], b: Sequence[str]) -> int:
    """Levenshtein edit distance between two label sequences."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, item_a in enumerate(a, start=1):
        current = [i] + [0] * len(b)
        for j, item_b in enumerate(b, start=1):
            cost = 0 if item_a == item_b else 1
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
        previous = current
    return previous[-1]


def levenshtein(a: Sequence[str], b: Sequence[str]) -> int:
    """Levenshtein edit distance between two label sequences."""
    return _levenshtein_distance(a, b)


def _collapse(sequence: Sequence[str | None]) -> list[str]:
    out: list[str] = []
    for label in sequence:
        if label is None:
            continue
        if not out or out[-1] != label:
            out.append(str(label))
    return out


def scanpath_similarity(
    a: Sequence[str | None],
    b: Sequence[str | None],
    *,
    collapse: bool = True,
) -> float:
    """Normalised similarity (0–1) between two AOI visit strings.

    ``1 − d / max(len_a, len_b)`` with the Levenshtein distance ``d``; two empty
    strings give ``NaN``, one empty string gives ``0``.
    """
    seq_a = _collapse(a) if collapse else [str(v) for v in a if v is not None]
    seq_b = _collapse(b) if collapse else [str(v) for v in b if v is not None]
    if not seq_a and not seq_b:
        return math.nan
    if not seq_a or not seq_b:
        return 0.0
    distance = levenshtein(seq_a, seq_b)
    return float(1.0 - distance / max(len(seq_a), len(seq_b)))


def inter_subject_similarity(
    sequences: Sequence[Sequence[str | None]],
    *,
    collapse: bool = True,
) -> dict[str, Any]:
    """Mean pairwise scanpath similarity across recordings (0–1)."""
    lists = [list(seq) for seq in sequences]
    pairs = list(combinations(range(len(lists)), 2))
    values = [
        scanpath_similarity(lists[i], lists[j], collapse=collapse)
        for i, j in pairs
    ]
    values = [v for v in values if math.isfinite(v)]
    return {
        "n_recordings": len(lists),
        "n_pairs": len(values),
        "mean_similarity": float(np.mean(values)) if values else math.nan,
        "sd_similarity": float(np.std(values, ddof=1)) if len(values) > 1 else math.nan,
    }


# --------------------------------------------------------------------------- #
# combined analysis
# --------------------------------------------------------------------------- #
@dataclass
class SpatialScanpath:
    """BCEA, NNI and scanpath consistency for one analysis run."""

    bcea_by_recording: pd.DataFrame
    bcea_by_condition: pd.DataFrame
    nni_by_recording: pd.DataFrame
    nni_by_condition: pd.DataFrame
    similarity: pd.DataFrame

    def to_dict(self) -> dict[str, Any]:
        return {
            "bcea": {
                "by_recording": _records(self.bcea_by_recording),
                "by_condition": _records(self.bcea_by_condition),
            },
            "nni": {
                "by_recording": _records(self.nni_by_recording),
                "by_condition": _records(self.nni_by_condition),
            },
            "scanpath_similarity": _records(self.similarity),
            "note": (
                "BCEA는 고정 중심점의 타원 면적(px², deg²)이며 68%·95% 두 수준을 보고합니다. "
                "NNI는 화면 전체를 기준 영역으로 한 Clark–Evans 비율(테두리 보정값 병기)로, "
                "1보다 작으면 군집입니다. 스캔패스 유사도는 AOI 방문 문자열의 정규화 편집거리"
                "(1 − d/max len)이며, 응시가 적으면 우연 일치가 커져 탐색적으로만 읽습니다."
            ),
        }


def _condition_mean(frame: pd.DataFrame, columns: Sequence[str]) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["condition", *columns])
    work = frame.copy()
    if "condition" not in work or work["condition"].isna().all():
        work["condition"] = "all"
    rows: list[dict[str, Any]] = []
    for condition, sub in work.groupby("condition", dropna=False, sort=True):
        row: dict[str, Any] = {"condition": "all" if pd.isna(condition) else str(condition), "n_recordings": int(len(sub))}
        for col in columns:
            if col not in sub:
                continue
            values = pd.to_numeric(sub[col], errors="coerce").to_numpy(float)
            values = values[np.isfinite(values)]
            row[col] = float(values.mean()) if len(values) else math.nan
        rows.append(row)
    return pd.DataFrame(rows)


def spatial_scanpath_analysis(
    segments: pd.DataFrame,
    aois: Sequence[Any],
    *,
    screen: tuple[float, float],
    px_per_deg: float | None = None,
    levels: Sequence[float] = BCEA_LEVELS,
) -> SpatialScanpath:
    """BCEA and NNI per recording/condition, and inter-recording scanpath similarity."""
    aoi_list = normalise_aois(aois, screen)
    bcea_rec = bcea_table(segments, levels=levels, px_per_deg=px_per_deg)
    bcea_cols = [f"bcea_{int(round(l * 100))}_px2" for l in levels] + [
        f"bcea_{int(round(l * 100))}_deg2" for l in levels
    ]
    bcea_cond = _condition_mean(bcea_rec, bcea_cols)

    nni_rec = nni_table(segments, screen=screen)
    nni_cond = _condition_mean(nni_rec, ["nni", "nni_edge_corrected", "mean_nn_px", "expected_nn_px"])

    similarity = _similarity_table(segments, aoi_list, screen)
    return SpatialScanpath(
        bcea_by_recording=bcea_rec,
        bcea_by_condition=bcea_cond,
        nni_by_recording=nni_rec,
        nni_by_condition=nni_cond,
        similarity=similarity,
    )


def _similarity_table(
    segments: pd.DataFrame,
    aois: Sequence[Any],
    screen: tuple[float, float],
) -> pd.DataFrame:
    columns = [
        "condition",
        "n_recordings",
        "n_pairs",
        "mean_similarity_collapsed",
        "sd_similarity_collapsed",
        "mean_similarity_uncollapsed",
    ]
    sequence = fixation_aoi_sequence(segments, aois, screen=screen)
    if sequence is None or sequence.empty:
        return pd.DataFrame(columns=columns)
    group_cols = [c for c in _GROUP_COLUMNS if c in sequence and sequence[c].notna().any()]
    per_recording: list[dict[str, Any]] = []
    groups = sequence.groupby(group_cols, dropna=False, sort=False) if group_cols else [((), sequence)]
    for key, sub in groups:
        if not isinstance(key, tuple):
            key = (key,)
        meta = {col: (None if pd.isna(v) else v) for col, v in zip(group_cols, key)}
        ordered = sub.sort_values("order") if "order" in sub else sub
        per_recording.append(
            {
                **meta,
                "labels": [None if pd.isna(v) else str(v) for v in ordered["aoi"]],
            }
        )
    if len(per_recording) < 2:
        rows = [
            {
                "condition": "all" if not rec.get("condition") else str(rec["condition"]),
                "n_recordings": 1,
                "n_pairs": 0,
                "mean_similarity_collapsed": math.nan,
                "sd_similarity_collapsed": math.nan,
                "mean_similarity_uncollapsed": math.nan,
            }
            for rec in per_recording
        ]
        return pd.DataFrame(rows, columns=columns)

    by_condition: dict[str, list[list[str | None]]] = {}
    for rec in per_recording:
        condition = "all" if not rec.get("condition") else str(rec["condition"])
        by_condition.setdefault(condition, []).append(rec["labels"])
    rows = []
    for condition, lists in by_condition.items():
        collapsed = inter_subject_similarity(lists, collapse=True)
        uncollapsed = inter_subject_similarity(lists, collapse=False)
        rows.append(
            {
                "condition": condition,
                "n_recordings": collapsed["n_recordings"],
                "n_pairs": collapsed["n_pairs"],
                "mean_similarity_collapsed": collapsed["mean_similarity"],
                "sd_similarity_collapsed": collapsed["sd_similarity"],
                "mean_similarity_uncollapsed": uncollapsed["mean_similarity"],
            }
        )
    return pd.DataFrame(rows, columns=columns)
