"""Publication figures: heatmap + BCEA, scanpath and time-bin trends.

A result that only exists in a table is hard to put in a paper.  This module
turns one analysis run into three figures, each written twice — as **SVG** (vector
text stays editable in Illustrator/Inkscape, which most journals want) and as a
**high-resolution PNG** (default 600 dpi, the usual print requirement):

``heatmap_bcea``
    Gaze density over the stimulus, with the bivariate contour ellipse (BCEA) at
    68% and 95% drawn over it and the AOI boxes labelled.
``scanpath``
    The fixation sequence of one recording: numbered fixations, the saccades that
    join them and the AOI boundaries they fell in.
``timeseries``
    Per time bin: mean coefficient K (ambient/focal) on one panel and the pupil
    change on the other, one line per condition.

Why matplotlib
--------------
The figures are drawn with matplotlib (a BSD/PSF-licensed scientific plotting
library) through the Agg backend, so nothing is copied from a vendor tool and the
same script reproduces the same figure on any machine.  Everything that is
*plotted* is computed here from the analysis tables — the ellipse parameters come
from the same covariance as :func:`gazera_core.scanpath.bcea`, so the area printed
on the figure and the area in the Excel sheet are the same number.

Boundaries
----------
* The heatmap is a kernel-density picture of the valid gaze samples of one
  recording.  Its colour scale is relative to that recording's own maximum, so
  two heatmaps are comparable in *pattern*, not in absolute dwell time.
* The ellipses are a normal-theory summary of the fixation centroids; with fewer
  than three fixations nothing is drawn and the figure says so.
* The scanpath is a summary of the I-VT segmentation: change the velocity
  threshold and the sequence changes.  Only the first ``max_fixations`` fixations
  are numbered, and later ones are drawn unnumbered so the figure stays legible.
* The time-bin panel inherits every boundary of ``timeseries.py``: bins are
  relative to the recording start, K is standardised inside each recording, and
  the pupil change is not corrected for luminance or viewing distance.

License: MIT · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

from . import provenance

__all__ = [
    "FIGURE_FORMATS",
    "FigureArtifact",
    "FigureBackendError",
    "bcea_ellipse",
    "export_figures",
    "heatmap_bcea_figure",
    "scanpath_figure",
    "timeseries_figure",
    "figure_backend_available",
]

#: Formats written for every figure.
FIGURE_FORMATS: tuple[str, ...] = ("svg", "png")

#: Print resolution used for the PNG files.
DEFAULT_DPI = 600

_FIGURE_DPI_SCREEN = 100.0


class FigureBackendError(RuntimeError):
    """Raised when matplotlib is not installed."""


def figure_backend_available() -> bool:
    """True when matplotlib can be imported (figures are an optional extra)."""
    try:  # pragma: no cover - trivial
        import matplotlib  # noqa: F401

        return True
    except Exception:  # pragma: no cover - trivial
        return False


def _plt():
    try:
        import matplotlib

        matplotlib.use("Agg", force=False)
        from matplotlib import pyplot as plt
    except Exception as exc:  # pragma: no cover - depends on the environment
        raise FigureBackendError(
            "Figure export needs matplotlib: pip install 'gazera[figures]'"
        ) from exc
    return plt


KOREAN_FONT_CANDIDATES: tuple[str, ...] = (
    "Noto Sans CJK KR",
    "Malgun Gothic",
    "Apple SD Gothic Neo",
    "AppleGothic",
    "NanumGothic",
    "Source Han Sans KR",
    "UnDotum",
    "Gulim",
)


def available_korean_font() -> str | None:
    """First installed Korean-capable font, or ``None``.

    AOI names and recording labels are Korean in the lab's data, so the figures
    prefer a Hangul-capable face and keep DejaVu Sans as the fallback for the
    Latin axis labels.
    """
    try:
        from matplotlib import font_manager

        installed = {font.name for font in font_manager.fontManager.ttflist}
    except Exception:  # pragma: no cover - matplotlib missing
        return None
    for name in KOREAN_FONT_CANDIDATES:
        if name in installed:
            return name
    return None


def _style(plt) -> None:
    korean = available_korean_font()
    sans = ([korean] if korean else []) + ["DejaVu Sans", "Arial", "Helvetica"]
    plt.rcParams.update(
        {
            "figure.dpi": _FIGURE_DPI_SCREEN,
            "savefig.dpi": DEFAULT_DPI,
            "savefig.bbox": "tight",
            "font.family": "sans-serif",
            "font.sans-serif": sans,
            "font.size": 8,
            "axes.titlesize": 9,
            "axes.labelsize": 8,
            "axes.linewidth": 0.6,
            "axes.edgecolor": "#3d3b36",
            "axes.labelcolor": "#26251f",
            "xtick.color": "#3d3b36",
            "ytick.color": "#3d3b36",
            "xtick.labelsize": 7,
            "ytick.labelsize": 7,
            "legend.fontsize": 7,
            "legend.frameon": False,
            "svg.fonttype": "none",  # keep text as text for journals
            "svg.hashsalt": "gazera",  # stable ids: the same input gives the same bytes
        }
    )


# --------------------------------------------------------------------------- #
# geometry
# --------------------------------------------------------------------------- #
def _finite(values: Iterable[Any]) -> np.ndarray:
    arr = pd.to_numeric(pd.Series(list(values)), errors="coerce").to_numpy(dtype=float)
    return arr[np.isfinite(arr)]


def bcea_ellipse(
    xs: Sequence[float],
    ys: Sequence[float],
    *,
    level: float = 0.68,
) -> dict[str, Any] | None:
    """Ellipse parameters for the BCEA of a set of points.

    Returns ``center``, ``width``/``height`` (full axis lengths in px), ``angle``
    (degrees, major axis) and ``area_px2`` — the same area
    :func:`gazera_core.scanpath.bcea` reports, because both come from the sample
    covariance.  ``None`` when fewer than three finite points are given.
    """
    if not 0.0 < level < 1.0:
        raise ValueError("level must be between 0 and 1")
    x = _finite(xs)
    y = _finite(ys)
    n = int(min(len(x), len(y)))
    if n < 3:
        return None
    x, y = x[:n], y[:n]
    if float(np.std(x, ddof=1)) == 0.0 and float(np.std(y, ddof=1)) == 0.0:
        return {
            "level": float(level),
            "n": n,
            "center": (float(x.mean()), float(y.mean())),
            "width": 0.0,
            "height": 0.0,
            "angle": 0.0,
            "area_px2": 0.0,
        }
    cov = np.cov(x, y, ddof=1)
    eigenvalues, eigenvectors = np.linalg.eigh(cov)
    eigenvalues = np.clip(eigenvalues, 0.0, None)
    k = -math.log(1.0 - level)
    major = math.sqrt(max(0.0, 2.0 * k * float(eigenvalues[1])))
    minor = math.sqrt(max(0.0, 2.0 * k * float(eigenvalues[0])))
    angle = math.degrees(math.atan2(float(eigenvectors[1, 1]), float(eigenvectors[0, 1])))
    return {
        "level": float(level),
        "n": n,
        "center": (float(x.mean()), float(y.mean())),
        "width": float(2.0 * major),
        "height": float(2.0 * minor),
        "angle": float(angle),
        "area_px2": float(math.pi * major * minor),
    }


def _kde_heatmap(
    xs: np.ndarray,
    ys: np.ndarray,
    screen: tuple[float, float],
    *,
    bins: int = 180,
    sigma_bins: float = 5.0,
) -> np.ndarray:
    """Gaussian-smoothed sample density on a screen-sized grid (row 0 = top)."""
    width, height = float(screen[0]), float(screen[1])
    if width <= 0 or height <= 0:
        raise ValueError("screen size must be positive")
    inside = (xs >= 0) & (xs <= width) & (ys >= 0) & (ys <= height)
    x = xs[inside]
    y = ys[inside]
    grid_y = max(20, int(bins * height / max(width, 1.0)))
    if len(x) == 0:
        return np.zeros((grid_y, bins))
    hist, _, _ = np.histogram2d(
        y,
        x,
        bins=[grid_y, bins],
        range=[[0.0, height], [0.0, width]],
    )
    try:
        from scipy.ndimage import gaussian_filter

        smooth = gaussian_filter(hist, sigma=(sigma_bins, sigma_bins), mode="nearest")
    except Exception:  # pragma: no cover - scipy is a hard dependency
        smooth = hist
    return smooth


# --------------------------------------------------------------------------- #
# artifact container
# --------------------------------------------------------------------------- #
@dataclass
class FigureArtifact:
    """One rendered figure, in memory, with the paths it was written to."""

    name: str
    caption: str
    svg: bytes = b""
    png: bytes = b""
    meta: dict[str, Any] = field(default_factory=dict)
    paths: dict[str, Path] = field(default_factory=dict)

    @property
    def stem(self) -> str:
        return f"gazera_{self.name}"

    def write(self, directory: str | Path, *, formats: Sequence[str] = FIGURE_FORMATS) -> dict[str, Path]:
        """Write the requested formats and remember where they went."""
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        for fmt in formats:
            fmt = fmt.lower().lstrip(".")
            if fmt not in FIGURE_FORMATS:
                raise ValueError(f"unsupported figure format: {fmt}")
            payload = getattr(self, fmt)
            if not payload:
                continue
            path = target / f"{self.stem}.{fmt}"
            path.write_bytes(payload)
            self.paths[fmt] = path
        return self.paths

    def to_manifest(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "caption": self.caption,
            "files": {fmt: str(path) for fmt, path in self.paths.items()},
            "bytes": {"svg": len(self.svg), "png": len(self.png)},
            **self.meta,
        }


def _render(plt, fig, *, name: str, caption: str, dpi: int, meta: dict[str, Any]) -> FigureArtifact:
    svg_buf = io.BytesIO()
    fig.savefig(svg_buf, format="svg", metadata={"Date": None, "Creator": None})
    png_buf = io.BytesIO()
    fig.savefig(png_buf, format="png", dpi=int(dpi), facecolor="white")
    plt.close(fig)
    return FigureArtifact(
        name=name,
        caption=caption,
        svg=svg_buf.getvalue(),
        png=png_buf.getvalue(),
        meta={"dpi": int(dpi), **meta},
    )


def _footer(fig, *, source: str, extra: str = "") -> None:
    text = (
        f"GAZERA v{provenance_version()} · MIT · FEI · HEL Lab, Gyeongsang National University  |  "
        f"source: {source}"
    )
    if extra:
        text = f"{text}  |  {extra}"
    fig.text(0.005, -0.005, text, ha="left", va="bottom", fontsize=5.6, color="#6b6a66")


def provenance_version() -> str:
    """The package version, without importing the package (avoids a cycle)."""
    return provenance.SCHEMA_VERSION


# --------------------------------------------------------------------------- #
# recordings
# --------------------------------------------------------------------------- #
def _group_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in ("subject", "trial", "condition") if c in frame and frame[c].notna().any()]


def _recording_options(result: Any) -> list[dict[str, Any]]:
    segments = getattr(result.ivt, "segments", None)
    if segments is None or segments.empty:
        return []
    cols = _group_columns(segments)
    options: list[dict[str, Any]] = []
    grouped = segments.groupby(cols, dropna=False, sort=False) if cols else [((), segments)]
    for key, sub in grouped:
        if not isinstance(key, tuple):
            key = (key,)
        meta = {col: (None if pd.isna(v) else v) for col, v in zip(cols, key)}
        fixations = sub[sub["type"] == "fixation"]
        options.append(
            {
                **meta,
                "n_fixations": int(len(fixations)),
                "n_saccades": int((sub["type"] == "saccade").sum()),
                "duration_ms": float(sub["end_ms"].max() - sub["start_ms"].min()) if len(sub) else math.nan,
            }
        )
    return options


def _pick_recording(
    result: Any,
    *,
    subject: str | None = None,
    condition: str | None = None,
) -> tuple[dict[str, Any], pd.DataFrame]:
    segments = getattr(result.ivt, "segments", None)
    if segments is None or segments.empty:
        raise ValueError("no I-VT segments in this result — run the analysis first")
    cols = _group_columns(segments)
    options = _recording_options(result)
    chosen = None
    for option in options:
        if subject is not None and str(option.get("subject")) != str(subject):
            continue
        if condition is not None and str(option.get("condition")) != str(condition):
            continue
        chosen = option
        break
    if chosen is None:
        raise ValueError(
            f"no recording matches subject={subject!r} condition={condition!r}; "
            f"available: {[ {k: o.get(k) for k in ('subject', 'condition')} for o in options ]}"
        )
    sub = segments
    for col in cols:
        value = chosen.get(col)
        if value is None:
            sub = sub[sub[col].isna()]
        else:
            sub = sub[sub[col] == value]
    return chosen, sub


def _recording_samples(result: Any, meta: dict[str, Any]) -> pd.DataFrame:
    frame = getattr(result.data, "frame", None)
    if frame is None or frame.empty:
        return pd.DataFrame()
    sub = frame
    for col in _group_columns(frame):
        value = meta.get(col)
        if value is None:
            sub = sub[sub[col].isna()]
        else:
            sub = sub[sub[col] == value]
    return sub


def _screen(result: Any) -> tuple[float, float]:
    frame = getattr(result.data, "frame", None)
    attrs = getattr(frame, "attrs", {}) if frame is not None else {}
    width, height = attrs.get("screen", (math.nan, math.nan))
    if frame is not None and "media_width" in frame:
        if not math.isfinite(float(width)) and frame["media_width"].notna().any():
            width = float(frame["media_width"].dropna().median())
        if not math.isfinite(float(height)) and frame["media_height"].notna().any():
            height = float(frame["media_height"].dropna().median())
    if not math.isfinite(float(width)) or not math.isfinite(float(height)):
        raise ValueError("screen size unknown: pass screen=(w, h) to the analysis config")
    return float(width), float(height)


def _aois(result: Any) -> list[dict[str, Any]]:
    aois = getattr(result.config, "aois", None)
    if aois:
        from .metrics import normalise_aois

        screen = _screen(result)
        return [aoi.as_dict() for aoi in normalise_aois(aois, screen)]
    from .metrics import default_aois, normalise_aois

    screen = _screen(result)
    return [aoi.as_dict() for aoi in normalise_aois(default_aois(3), screen)]


def _label(meta: dict[str, Any]) -> str:
    parts = [str(meta[k]) for k in ("subject", "condition") if meta.get(k) is not None]
    return " · ".join(parts) if parts else "all recordings"


# --------------------------------------------------------------------------- #
# 1. heatmap + BCEA
# --------------------------------------------------------------------------- #
def heatmap_bcea_figure(
    result: Any,
    *,
    subject: str | None = None,
    condition: str | None = None,
    dpi: int = DEFAULT_DPI,
    bins: int = 200,
) -> FigureArtifact:
    """Gaze-density heatmap of one recording with 68% / 95% BCEA ellipses."""
    plt = _plt()
    _style(plt)
    from matplotlib.patches import Ellipse, Rectangle

    meta, segments = _pick_recording(result, subject=subject, condition=condition)
    samples = _recording_samples(result, meta)
    if samples is None or samples.empty:
        raise ValueError("no samples for the selected recording")
    screen = _screen(result)
    valid = samples["valid"].astype(bool).to_numpy() if "valid" in samples else np.ones(len(samples), bool)
    xs = pd.to_numeric(samples["gaze_x"], errors="coerce").to_numpy(float)[valid]
    ys = pd.to_numeric(samples["gaze_y"], errors="coerce").to_numpy(float)[valid]
    density = _kde_heatmap(xs, ys, screen, bins=bins)

    fixations = segments[segments["type"] == "fixation"]
    centers_x = fixations["center_x"].to_numpy(float) if len(fixations) else np.array([])
    centers_y = fixations["center_y"].to_numpy(float) if len(fixations) else np.array([])

    px_per_deg = float(getattr(result.ivt, "px_per_deg", math.nan))
    fig, ax = plt.subplots(figsize=(7.2, 7.2 * screen[1] / screen[0] + 0.6))
    ax.imshow(
        density,
        extent=(0.0, screen[0], screen[1], 0.0),
        cmap="magma",
        origin="upper",
        interpolation="bilinear",
        aspect="equal",
        alpha=0.92,
    )
    ax.set_xlim(0.0, screen[0])
    ax.set_ylim(screen[1], 0.0)
    ax.set_xlabel("gaze x (px)")
    ax.set_ylabel("gaze y (px)")

    for aoi in _aois(result):
        x = aoi["x"] * screen[0]
        y = aoi["y"] * screen[1]
        w = aoi["w"] * screen[0]
        h = aoi["h"] * screen[1]
        ax.add_patch(
            Rectangle((x, y), w, h, fill=False, edgecolor="#f4f1e8", linewidth=0.8, linestyle=(0, (4, 3)), alpha=0.9)
        )
        ax.text(x + 6, y + 14, str(aoi["name"]), color="#f4f1e8", fontsize=7, ha="left", va="top")

    legend_bits = []
    for level, color, style in ((0.68, "#f4a259", "-"), (0.95, "#8ecae6", "--")):
        ellipse = bcea_ellipse(centers_x, centers_y, level=level)
        if ellipse is None:
            continue
        ax.add_patch(
            Ellipse(
                ellipse["center"],
                width=max(ellipse["width"], 1.0),
                height=max(ellipse["height"], 1.0),
                angle=ellipse["angle"],
                fill=False,
                edgecolor=color,
                linewidth=1.1,
                linestyle=style,
            )
        )
        deg2 = ellipse["area_px2"] / (px_per_deg**2) if math.isfinite(px_per_deg) and px_per_deg else math.nan
        label = f"BCEA {int(round(level * 100))}% = {ellipse['area_px2']:,.0f} px²"
        if math.isfinite(deg2):
            label += f" ({deg2:,.2f} deg²)"
        legend_bits.append((color, style, label))

    legend_handles = []
    for color, style, label in legend_bits:
        (handle,) = ax.plot([], [], color=color, linestyle=style, linewidth=1.2, label=label)
        legend_handles.append(handle)

    ax.set_title(
        f"Gaze density with BCEA — {_label(meta)}"
        + (f" · {len(fixations)} fixations" if len(fixations) else " · no fixations"),
        loc="left",
    )
    if legend_handles:
        fig.legend(
            handles=legend_handles,
            loc="lower center",
            ncol=2,
            bbox_to_anchor=(0.5, -0.045),
            fontsize=6.8,
            handlelength=2.4,
            frameon=False,
        )
    _footer(
        fig,
        source=str(getattr(result.data, "meta", {}).get("filename") or "(unnamed)"),
        extra=(
            f"{len(xs):,} valid samples · density relative to this recording · "
            "ellipses summarise fixation centroids (normal theory)"
        ),
    )
    caption = (
        f"힛트맵과 BCEA(68%·95%) — {_label(meta)}, 응시 {len(fixations)}회. "
        "색은 이 recording 안에서의 상대 밀도이며, 타원은 응시 중심점의 정규분포 가정 아래 면적입니다."
    )
    return _render(
        plt,
        fig,
        name="heatmap_bcea",
        caption=caption,
        dpi=dpi,
        meta={"recording": meta, "n_fixations": int(len(fixations)), "n_samples": int(len(xs))},
    )


# --------------------------------------------------------------------------- #
# 2. scanpath
# --------------------------------------------------------------------------- #
def scanpath_figure(
    result: Any,
    *,
    subject: str | None = None,
    condition: str | None = None,
    dpi: int = DEFAULT_DPI,
    max_fixations: int = 40,
    number_limit: int = 15,
) -> FigureArtifact:
    """Numbered fixation sequence, saccade path and AOI boxes of one recording."""
    plt = _plt()
    _style(plt)
    from matplotlib.patches import Rectangle

    meta, segments = _pick_recording(result, subject=subject, condition=condition)
    fixations = segments[segments["type"] == "fixation"].sort_values("start_ms")
    if fixations.empty:
        raise ValueError("the selected recording has no fixations to draw")
    screen = _screen(result)
    visible = fixations.iloc[: int(max_fixations)]
    xs = visible["center_x"].to_numpy(float)
    ys = visible["center_y"].to_numpy(float)
    durations = visible["duration_ms"].to_numpy(float)

    fig, ax = plt.subplots(figsize=(7.2, 7.2 * screen[1] / screen[0] + 0.35))
    ax.set_facecolor("#faf9f5")
    ax.set_xlim(0.0, screen[0])
    ax.set_ylim(screen[1], 0.0)
    ax.set_aspect("equal")
    ax.set_xlabel("gaze x (px)")
    ax.set_ylabel("gaze y (px)")

    for aoi in _aois(result):
        x = aoi["x"] * screen[0]
        y = aoi["y"] * screen[1]
        w = aoi["w"] * screen[0]
        h = aoi["h"] * screen[1]
        ax.add_patch(Rectangle((x, y), w, h, fill=True, facecolor="#d97757", alpha=0.05, edgecolor="#b4552f", linewidth=0.8, linestyle=(0, (4, 3))))
        ax.text(x + 6, y + 14, str(aoi["name"]), color="#8c3c1e", fontsize=7, ha="left", va="top")

    ax.plot(xs, ys, color="#141413", linewidth=0.9, alpha=0.55, zorder=2, solid_capstyle="round")
    sizes = np.clip(durations / 8.0, 18.0, 150.0)
    ax.scatter(xs, ys, s=sizes, color="#d97757", edgecolor="#faf9f5", linewidth=0.7, zorder=3)
    ax.scatter(xs[:1], ys[:1], s=sizes[:1] * 1.6, facecolor="#141413", edgecolor="#faf9f5", linewidth=0.8, zorder=4)

    for index in range(min(len(xs), int(number_limit))):
        ax.annotate(
            str(index + 1),
            (xs[index], ys[index]),
            textcoords="offset points",
            xytext=(6, 5),
            fontsize=6.5,
            color="#141413",
        )

    total_duration = float(visible["duration_ms"].sum())
    ax.set_title(
        f"Scanpath — {_label(meta)} · {len(visible)} of {len(fixations)} fixations",
        loc="left",
    )
    _footer(
        fig,
        source=str(getattr(result.data, "meta", {}).get("filename") or "(unnamed)"),
        extra=(
            f"I-VT threshold inherited from config · {total_duration / 1000:.1f} s of fixations shown · "
            f"markers scale with duration, first fixation dark, numbering stops at {min(len(xs), int(number_limit))}"
        ),
    )
    caption = (
        f"스캔패스 — {_label(meta)}, 응시 {len(fixations)}회 중 {len(visible)}회 표시(처음 {min(len(xs), int(number_limit))}개 번호). "
        "표식 크기는 응시 지속시간, 선은 도약 경로, 점선 상자는 AOI 경계입니다."
    )
    return _render(
        plt,
        fig,
        name="scanpath",
        caption=caption,
        dpi=dpi,
        meta={"recording": meta, "n_fixations": int(len(fixations)), "n_shown": int(len(visible))},
    )


# --------------------------------------------------------------------------- #
# 3. time-bin trends
# --------------------------------------------------------------------------- #
def timeseries_figure(
    result: Any,
    *,
    dpi: int = DEFAULT_DPI,
    show_focal_ratio: bool = True,
) -> FigureArtifact:
    """Per time bin: mean coefficient K (with focal ratio) and pupil change.

    Two stacked panels share the time axis: the upper one carries the mean K per
    condition (and, on a right-hand axis, the share of pairs with ``K > 0``), the
    lower one the pupil change in mm against the recording's own baseline.
    """
    plt = _plt()
    _style(plt)

    timeseries = getattr(result, "timeseries", None)
    if timeseries is None or timeseries.bins is None or timeseries.bins.empty:
        raise ValueError("no time-bin analysis in this result — run the analysis first")
    bins = timeseries.bins.copy()
    bins["mid_s"] = (bins["bin_start_ms"] + bins["bin_end_ms"]) / 2000.0
    conditions = [c for c in pd.unique(bins["condition"].astype(str)) if c and c != "nan"]
    if not conditions:
        conditions = ["all"]
        bins["condition"] = "all"
    palette = ["#d97757", "#141413", "#6e7b8b", "#bd8b5e", "#4c6a5a", "#9a5b6b"]

    fig, (ax_k, ax_p) = plt.subplots(
        2,
        1,
        figsize=(7.2, 5.0),
        sharex=True,
        gridspec_kw={"height_ratios": [1.35, 1.0], "hspace": 0.18},
    )

    for index, condition in enumerate(conditions):
        sub = bins[bins["condition"].astype(str) == condition].sort_values("bin")
        color = palette[index % len(palette)]
        ax_k.plot(sub["mid_s"], sub["k_mean"], marker="o", markersize=4, linewidth=1.2, color=color, label=str(condition))
        ax_p.plot(sub["mid_s"], sub["pupil_delta_mm"], marker="o", markersize=4, linewidth=1.2, color=color, label=str(condition))

    ax_k.axhline(0.0, color="#3d3b36", linewidth=0.7)
    ax_k.fill_between([bins["mid_s"].min(), bins["mid_s"].max()], 0, 0.02, color="#d97757", alpha=0.0)
    ax_k.set_ylabel("mean coefficient K")
    ax_k.text(0.995, 0.05, "K > 0 focal · K < 0 ambient", transform=ax_k.transAxes, ha="right", va="bottom", fontsize=6.5, color="#6b6a66")
    ax_k.legend(loc="upper left", ncol=min(3, len(conditions)), fontsize=6.5)

    if show_focal_ratio:
        ax_ratio = ax_k.twinx()
        for index, condition in enumerate(conditions):
            sub = bins[bins["condition"].astype(str) == condition].sort_values("bin")
            ax_ratio.plot(
                sub["mid_s"],
                sub["focal_ratio"],
                linestyle=(0, (3, 2)),
                linewidth=0.9,
                color=palette[index % len(palette)],
                alpha=0.8,
            )
        ax_ratio.set_ylim(-0.02, 1.02)
        ax_ratio.set_ylabel("focal ratio (dashed)", fontsize=7)
        ax_ratio.tick_params(labelsize=6.5)

    ax_p.axhline(0.0, color="#3d3b36", linewidth=0.7)
    ax_p.set_ylabel("Δpupil (mm)")
    ax_p.set_xlabel("time from recording start (s)")
    baseline = getattr(timeseries, "baseline_ms", None)
    ax_p.text(
        0.995,
        0.05,
        f"baseline: first {baseline:g} ms" if baseline else "baseline: first bin",
        transform=ax_p.transAxes,
        ha="right",
        va="bottom",
        fontsize=6.5,
        color="#6b6a66",
    )

    edges = [float(e) for e in getattr(timeseries, "edges", [])]
    for ax in (ax_k, ax_p):
        for edge in edges:
            ax.axvline(edge / 1000.0, color="#c9c5b8", linewidth=0.5, zorder=0)

    ax_k.set_title(f"Ambient / focal dynamics — {len(conditions)} condition(s), {len(edges) - 1} time bins", loc="left")
    _footer(
        fig,
        source=str(getattr(result.data, "meta", {}).get("filename") or "(unnamed)"),
        extra="K is standardised inside each recording; Δpupil is not luminance-corrected",
    )
    caption = (
        f"시간창별 K-계수와 동공 변화 — 구간 {len(edges) - 1}개, 조건 {len(conditions)}개. "
        "실선은 구간 평균 K(위)·Δpupil(mm, 아래), 점선은 Focal 비율(K>0)입니다. "
        "K는 recording마다 표준화되므로 값의 크기보다 추이를 읽습니다."
    )
    return _render(
        plt,
        fig,
        name="timeseries",
        caption=caption,
        dpi=dpi,
        meta={"n_bins": int(len(edges) - 1), "conditions": conditions, "baseline_ms": baseline},
    )


# --------------------------------------------------------------------------- #
def export_figures(
    result: Any,
    directory: str | Path,
    *,
    formats: Sequence[str] = FIGURE_FORMATS,
    dpi: int = DEFAULT_DPI,
    subject: str | None = None,
    condition: str | None = None,
    names: Sequence[str] = ("heatmap_bcea", "scanpath", "timeseries"),
    strict: bool = False,
) -> list[FigureArtifact]:
    """Render and write the requested figures; returns the artifacts.

    A figure whose input is missing (no fixations for that recording, no time-bin
    analysis) is skipped unless ``strict`` is set, so a partially configured run
    still produces the figures it can.  Each artifact records the paths it wrote.
    """
    builders = {
        "heatmap_bcea": lambda: heatmap_bcea_figure(result, subject=subject, condition=condition, dpi=dpi),
        "scanpath": lambda: scanpath_figure(result, subject=subject, condition=condition, dpi=dpi),
        "timeseries": lambda: timeseries_figure(result, dpi=dpi),
    }
    artifacts: list[FigureArtifact] = []
    for name in names:
        if name not in builders:
            raise ValueError(f"unknown figure: {name}")
        try:
            artifact = builders[name]()
        except (ValueError, FigureBackendError):
            if strict:
                raise
            continue
        artifact.write(directory, formats=formats)
        artifacts.append(artifact)
    return artifacts
