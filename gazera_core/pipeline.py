"""End-to-end GAZERA Core analysis pipeline.

``analyze()`` is the single entry point used by the CLI, the local API and the
tests: load -> quality -> I-VT -> metrics -> statistics -> exportable tables.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from . import provenance
from .cleaner import QualityReport, clean_gaze, quality_report
from .ivt import IVTConfig, IVTResult, classify_ivt
from .loader import GazeData, load_gaze
from .metrics import (
    AOI,
    DEFAULT_DVS,
    TransitionAnalysis,
    aoi_metrics,
    aoi_transition_analysis,
    condition_summary,
    default_aois,
    fixation_summary,
    saccade_summary,
    subject_metrics,
)
from .stats import analyze_comparisons
from .stimulus import RGBFilterReport, apply_rgb_exclusion, parse_colors
from .scanpath import SpatialScanpath, spatial_scanpath_analysis
from .timeseries import TimeBinAnalysis, time_bin_analysis
from .scene import DEMO_SCENES, SceneAnalysis, gaze_scene_matching, scene_mask_for

__all__ = ["AnalysisConfig", "AnalysisResult", "analyze", "analyze_file"]


@dataclass
class AnalysisConfig:
    """Everything a researcher may want to change about a run."""

    ivt: IVTConfig = field(default_factory=IVTConfig)
    aois: Sequence[AOI | Mapping[str, Any]] | None = None
    dvs: Sequence[str] | None = None
    group: str = "condition"
    paired: str | None = "condition"
    clean: bool = True
    interpolate_gap_ms: float = 40.0
    screen: tuple[float, float] | None = None
    decimal_comma: bool = False
    zero_is_invalid: bool | None = None
    include_segments: bool = False
    #: Path to a still image or video used as the stimulus (optional).
    stimulus: str | Path | None = None
    #: Colours of the stimulus whose gaze should be dropped ("#000000", (0, 0, 0), ...).
    exclude_rgb: Sequence[Any] | None = None
    rgb_tolerance: float = 15.0
    stimulus_offset_ms: float = 0.0
    rgb_frame_bucket_ms: float = 200.0
    #: Number of equal time bins when ``bin_edges_ms`` is not given.
    time_bins: int = 5
    #: Explicit time-bin edges in ms from the recording start (e.g. [0, 2000, 5000, 10000]).
    bin_edges_ms: Sequence[float] | None = None
    #: Pupil baseline window in ms; ``None`` uses the first time bin.
    pupil_baseline_ms: float | None = 500.0
    #: Scene specification: a demo name (urban_forest / urban_street) or an image path.
    scene: str | Path | None = None
    #: Optional external segmentation mask (PNG/JSON) replacing the built-in rule classifier.
    scene_mask: str | Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ivt": self.ivt.to_dict(),
            "aois": [a.as_dict() if isinstance(a, AOI) else dict(a) for a in self.aois] if self.aois else None,
            "dvs": list(self.dvs) if self.dvs else None,
            "group": self.group,
            "paired": self.paired,
            "clean": self.clean,
            "interpolate_gap_ms": self.interpolate_gap_ms,
            "screen": list(self.screen) if self.screen else None,
            "stimulus": str(self.stimulus) if self.stimulus else None,
            "exclude_rgb": [list(c) for c in parse_colors(self.exclude_rgb)] if self.exclude_rgb else None,
            "rgb_tolerance": self.rgb_tolerance,
            "stimulus_offset_ms": self.stimulus_offset_ms,
            "rgb_frame_bucket_ms": self.rgb_frame_bucket_ms,
            "time_bins": self.time_bins,
            "bin_edges_ms": list(self.bin_edges_ms) if self.bin_edges_ms else None,
            "pupil_baseline_ms": self.pupil_baseline_ms,
            "scene": str(self.scene) if self.scene else None,
            "scene_mask": str(self.scene_mask) if self.scene_mask else None,
        }


@dataclass
class AnalysisResult:
    data: GazeData
    config: AnalysisConfig
    quality: QualityReport
    ivt: IVTResult
    subject_table: pd.DataFrame
    aoi_table: pd.DataFrame
    condition_table: pd.DataFrame
    comparisons: pd.DataFrame
    fixation_by_condition: pd.DataFrame
    saccade_by_condition: pd.DataFrame
    cleaning_actions: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rgb_filter: RGBFilterReport | None = None
    transitions: TransitionAnalysis | None = None
    timeseries: TimeBinAnalysis | None = None
    spatial: SpatialScanpath | None = None
    scene: SceneAnalysis | None = None

    # -- convenience -------------------------------------------------------
    @property
    def pooled_fixation(self) -> dict[str, Any]:
        return fixation_summary(self.ivt.segments)

    @property
    def pooled_saccade(self) -> dict[str, Any]:
        return saccade_summary(self.ivt.segments)

    def summary(self) -> dict[str, Any]:
        return {
            "rows": int(len(self.data.frame)),
            "recordings": int(len(self.subject_table)),
            "subjects": self.data.subjects(),
            "conditions": self.data.conditions(),
            "px_per_deg": round(self.ivt.px_per_deg, 3),
            "fixation": {k: _round(v) for k, v in self.pooled_fixation.items()},
            "saccade": {k: _round(v) for k, v in self.pooled_saccade.items()},
            "quality": self.quality.to_dict(),
            "warnings": self.warnings,
            "mapping": self.data.mapping,
            **(
                {
                    "transitions": {
                        key: (round(value, 6) if isinstance(value, float) else value)
                        for key, value in self.transitions.pooled.items()
                        if key not in {"counts", "fixations", "pi"}
                    }
                }
                if self.transitions is not None
                else {}
            ),
            **(
                {
                    "timeseries": {
                        "mean_k": _round(self.timeseries.k.get("mean_k")),
                        "focal_ratio": _round(self.timeseries.k.get("focal_ratio")),
                        "ambient_ratio": _round(self.timeseries.k.get("ambient_ratio")),
                        "label": self.timeseries.k.get("label"),
                        "bin_edges_ms": [round(float(e), 1) for e in self.timeseries.edges],
                    }
                }
                if self.timeseries is not None
                else {}
            ),
            **(
                {
                    "spatial": {
                        "bcea": _records(self.spatial.bcea_by_condition),
                        "nni": _records(self.spatial.nni_by_condition),
                        "scanpath_similarity": _records(self.spatial.similarity),
                    }
                }
                if self.spatial is not None
                else {}
            ),
            **(
                {
                    "rgb_filter": {
                        "excluded_samples": self.rgb_filter.excluded_samples,
                        "excluded_ratio": round(self.rgb_filter.excluded_ratio, 6),
                        "exclude_rgb": self.rgb_filter.colors,
                        "tolerance": self.rgb_filter.tolerance,
                    }
                }
                if self.rgb_filter is not None
                else {}
            ),
            **({"scene": self.scene.summary()} if self.scene is not None else {}),
        }

    def to_dict(self, *, include_segments: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema": "gazera.result.v1",
            "schema_version": provenance.SCHEMA_VERSION,
            "summary": self.summary(),
            "config": self.config.to_dict(),
            "methodology": provenance.methodology_bundle(),
            "quality": self.quality.to_dict(),
            "ivt": {
                "px_per_deg": round(self.ivt.px_per_deg, 3),
                "config": self.ivt.config,
                "agreement_with_export": self.ivt.agreement,
                "fixation": _round_dict(self.pooled_fixation),
                "saccade": _round_dict(self.pooled_saccade),
            },
            "subjects": _records(self.subject_table),
            "aoi": _records(self.aoi_table),
            "conditions": _records(self.condition_table),
            "fixation_by_condition": _records(self.fixation_by_condition),
            "saccade_by_condition": _records(self.saccade_by_condition),
            "comparisons": _records(self.comparisons),
            "transitions": self.transitions.to_dict() if self.transitions is not None else None,
            "timeseries": self.timeseries.to_dict() if self.timeseries is not None else None,
            "spatial": self.spatial.to_dict() if self.spatial is not None else None,
            "cleaning_actions": self.cleaning_actions,
            "rgb_filter": self.rgb_filter.to_dict() if self.rgb_filter is not None else None,
            "scene": self.scene.to_dict() if self.scene is not None else None,
            "notices": {
                "license": "MIT License · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University",
                "affiliation": (
                    "GAZERA is an independent open-source project. It is not affiliated with, "
                    "endorsed by, or sponsored by Tobii AB."
                ),
            },
        }
        if include_segments or self.config.include_segments:
            payload["segments"] = _records(self.ivt.segments)
        return payload

    def sheets(self) -> dict[str, pd.DataFrame]:
        quality_row = pd.DataFrame(
            [{"metric": k, "value": v} for k, v in self.quality.to_dict().items() if not isinstance(v, (dict, list))]
        )
        pooled = pd.DataFrame(
            [
                {"measure": k, "value": _round(v)} for k, v in self.pooled_fixation.items()
            ]
            + [{"measure": k, "value": _round(v)} for k, v in self.pooled_saccade.items()]
        )
        return {
            "Summary": pooled,
            "Quality": quality_row,
            "Quality by recording": pd.DataFrame(self.quality.per_recording),
            "Participants": self.subject_table,
            "Conditions": self.condition_table,
            "Statistics": self.comparisons,
            "AOI": self.aoi_table,
            "Fixation by condition": self.fixation_by_condition,
            "Saccade by condition": self.saccade_by_condition,
            **({"RGB filter": _rgb_sheet(self.rgb_filter)} if self.rgb_filter is not None else {}),
            **(self._transition_sheets() if self.transitions is not None else {}),
            **(self._timeseries_sheets() if self.timeseries is not None else {}),
            **(self._spatial_sheets() if self.spatial is not None else {}),
            **(self.scene.sheets() if self.scene is not None else {}),
            "Methodology": pd.DataFrame(provenance.records_for_table()),
        }

    def _timeseries_sheets(self) -> dict[str, pd.DataFrame]:
        assert self.timeseries is not None
        return {
            "TimeBins": self.timeseries.bins,
            "TimeBins by recording": self.timeseries.per_recording,
            "Coefficient K": pd.DataFrame(self.timeseries.k.get("by_recording") or []),
        }

    def _spatial_sheets(self) -> dict[str, pd.DataFrame]:
        assert self.spatial is not None
        return {
            "SpatialScanpath": self.spatial.bcea_by_condition,
            "BCEA by recording": self.spatial.bcea_by_recording,
            "NNI by recording": self.spatial.nni_by_recording,
            "Scanpath similarity": self.spatial.similarity,
        }

    def _transition_sheets(self) -> dict[str, pd.DataFrame]:
        assert self.transitions is not None
        pooled = self.transitions.probabilities.copy()
        pooled.index.name = "aoi_from"
        pooled = pooled.reset_index()
        return {
            "AOI transitions": self.transitions.by_condition,
            "AOI transition pooled": pooled,
            "AOI entropy": self.transitions.by_recording,
        }


def _rgb_sheet(report: RGBFilterReport) -> pd.DataFrame:
    rows = [
        {"metric": "stimulus", "value": report.stimulus},
        {"metric": "kind", "value": report.kind},
        {"metric": "resolution", "value": "×".join(str(v) for v in (report.resolution or ()))},
        {"metric": "tolerance", "value": report.tolerance},
        {"metric": "offset_ms", "value": report.offset_ms},
        {"metric": "frame_bucket_ms", "value": report.frame_bucket_ms},
        {"metric": "samples_total", "value": report.samples_total},
        {"metric": "samples_sampled", "value": report.samples_sampled},
        {"metric": "excluded_samples", "value": report.excluded_samples},
        {"metric": "excluded_ratio", "value": round(report.excluded_ratio, 6)},
        {"metric": "frames_read", "value": report.frames_read},
    ]
    for item in report.excluded_by_color:
        r, g, b = item["rgb"]
        rows.append({"metric": f"excluded #{r:02X}{g:02X}{b:02X}", "value": item["samples"]})
    return pd.DataFrame(rows)


def _round(value: Any, digits: int = 4) -> Any:
    if isinstance(value, (float, np.floating)):
        return None if np.isnan(value) else round(float(value), digits)
    if isinstance(value, (np.integer,)):
        return int(value)
    return value


def _round_dict(values: Mapping[str, Any]) -> dict[str, Any]:
    return {k: _round(v) for k, v in values.items()}


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    clean = df.replace({np.nan: None})
    return clean.to_dict(orient="records")


def _per_condition_segments(segments: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows_fix, rows_sac = [], []
    if segments is None or segments.empty:
        return pd.DataFrame(), pd.DataFrame()
    groups = segments.groupby("condition", dropna=False, sort=True) if "condition" in segments else [("all", segments)]
    for name, sub in groups:
        rows_fix.append({"condition": None if pd.isna(name) else str(name), **fixation_summary(sub)})
        rows_sac.append({"condition": None if pd.isna(name) else str(name), **saccade_summary(sub)})
    return pd.DataFrame(rows_fix), pd.DataFrame(rows_sac)


def analyze(data: GazeData, config: AnalysisConfig | None = None) -> AnalysisResult:
    """Run the full core analysis on already-loaded data."""
    config = config or AnalysisConfig()
    frame = data.frame
    actions: list[dict[str, Any]] = []

    width, height = config.screen or frame.attrs.get("screen", (np.nan, np.nan))
    if (width is None or np.isnan(width)) and "media_width" in frame and frame["media_width"].notna().any():
        width = float(frame["media_width"].dropna().median())
    if (height is None or np.isnan(height)) and "media_height" in frame and frame["media_height"].notna().any():
        height = float(frame["media_height"].dropna().median())
    frame.attrs["screen"] = (width, height)

    if config.clean:
        frame, cleaning = clean_gaze(
            frame,
            interpolate_gap_ms=config.interpolate_gap_ms,
            screen=(width, height) if width and height else None,
        )
        actions = [a.to_dict() for a in cleaning]

    quality = quality_report(frame, screen=(width, height) if width and height else None)

    rgb_filter: RGBFilterReport | None = None
    if config.stimulus and config.exclude_rgb:
        frame, rgb_filter = apply_rgb_exclusion(
            frame,
            config.stimulus,
            config.exclude_rgb,
            tolerance=config.rgb_tolerance,
            offset_ms=config.stimulus_offset_ms,
            bucket_ms=config.rgb_frame_bucket_ms,
            screen=(width, height) if width and height else None,
        )
        frame.attrs["screen"] = (width, height)

    ivt = classify_ivt(frame, config.ivt)

    aois = list(config.aois) if config.aois else default_aois(3)
    aoi_tab = aoi_metrics(frame, aois, segments=ivt.segments, screen=(width, height))
    subjects = subject_metrics(frame, ivt.segments, aois, screen=(width, height))
    conditions = condition_summary(subjects, config.dvs)
    dvs = list(config.dvs) if config.dvs else list(DEFAULT_DVS)
    dvs += [c for c in subjects.columns if c.startswith("aoi_") and c.endswith("_dwell_ratio") and c not in dvs]
    comparisons = analyze_comparisons(subjects, dvs, group=config.group, paired=config.paired)
    fix_cond, sac_cond = _per_condition_segments(ivt.segments)
    transitions = aoi_transition_analysis(ivt.segments, aois, screen=(width, height))
    timeseries = time_bin_analysis(
        ivt.segments,
        frame=frame,
        aois=aois,
        screen=(width, height) if width and height else None,
        bin_edges_ms=config.bin_edges_ms,
        n_bins=config.time_bins,
        baseline_ms=config.pupil_baseline_ms,
    )
    spatial = spatial_scanpath_analysis(
        ivt.segments,
        aois,
        screen=(float(width), float(height)),
        px_per_deg=ivt.px_per_deg,
    )

    scene: SceneAnalysis | None = None
    if config.scene_mask is not None and config.scene is None:
        raise ValueError("--scene is required when an external --scene-mask is given")
    if config.scene is not None:
        sw = float(width) if width and not np.isnan(width) else 1920.0
        sh = float(height) if height and not np.isnan(height) else 1080.0
        mask, scene_rgb, scene_source, scene_method = scene_mask_for(
            config.scene,
            mask=config.scene_mask,
            width=int(round(sw)),
            height=int(round(sh)),
        )
        scene_text = str(config.scene)
        if scene_text in DEMO_SCENES:
            scene_name = DEMO_SCENES[scene_text]["label_ko"]
        else:
            scene_name = Path(scene_text).name
        scene = gaze_scene_matching(
            ivt.segments,
            mask=mask,
            frame=frame,
            screen=(sw, sh),
            name=scene_name,
            source=scene_source,
            method=scene_method,
            image=scene_rgb,
        )

    warnings = list(quality.warnings)
    if scene is not None and scene.method == "rule_color_v1":
        warnings.append(
            "Scene elements were assigned by a rule-based colour/position heuristic "
            "(not semantic segmentation); treat scene–gaze matches as exploratory."
        )
    if rgb_filter is not None:
        warnings.extend(rgb_filter.warnings)
        if rgb_filter.excluded_samples:
            warnings.append(
                f"RGB exclusion removed {rgb_filter.excluded_samples:,} of "
                f"{rgb_filter.samples_total:,} samples ({rgb_filter.excluded_ratio:.1%}) "
                f"that fell on the excluded stimulus colours."
            )
    if config.ivt.px_per_deg is None and (not width or np.isnan(width)):
        warnings.append("Screen width unknown: default 1920 px / 530 mm / 650 mm assumed for the deg/s conversion.")
    if comparisons is not None and not comparisons.empty and "p" in comparisons:
        low = comparisons[(comparisons["n_a"] + comparisons["n_b"] < 6)] if {"n_a", "n_b"} <= set(comparisons) else None
        if low is not None and not low.empty:
            warnings.append("Some comparisons rest on fewer than 6 recordings per condition; treat p-values as exploratory.")

    # hand back the frame that was actually analysed (cleaned + RGB-flagged)
    data.frame = frame

    return AnalysisResult(
        data=data,
        config=config,        quality=quality,
        ivt=ivt,
        subject_table=subjects,
        aoi_table=aoi_tab,
        condition_table=conditions,
        comparisons=comparisons,
        fixation_by_condition=fix_cond,
        saccade_by_condition=sac_cond,
        cleaning_actions=actions,
        warnings=warnings,
        rgb_filter=rgb_filter,
        transitions=transitions,
        timeseries=timeseries,
        spatial=spatial,
        scene=scene,
    )


def analyze_file(
    path: str | Path,
    *,
    mapping: Mapping[str, str] | None = None,
    config: AnalysisConfig | None = None,
    delimiter: str | None = None,
) -> AnalysisResult:
    """Load a CSV/TSV gaze export and run the core analysis."""
    config = config or AnalysisConfig()
    data = load_gaze(
        path,
        mapping=mapping,
        delimiter=delimiter,
        decimal_comma=config.decimal_comma,
        zero_is_invalid=config.zero_is_invalid,
        screen=config.screen,
    )
    return analyze(data, config)
