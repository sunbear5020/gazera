"""GAZERA Core — clean-room, vendor-neutral eye-tracking analytics.

MIT License · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University.
GAZERA is independent and is not affiliated with, endorsed by, or sponsored by
Tobii AB.  All product names and trademarks belong to their respective owners.

The package reads ordinary delimited text (CSV/TSV) exported by any
eye-tracking software.  No vendor SDK, DLL or binary format is used.
"""

from __future__ import annotations

from . import provenance
from .cleaner import CleaningAction, QualityReport, clean_gaze, quality_report, sample_rate_hz
from .figures import (
    FigureArtifact,
    FigureBackendError,
    bcea_ellipse,
    export_figures,
    figure_backend_available,
    heatmap_bcea_figure,
    scanpath_figure,
    timeseries_figure,
)
from .exporter import (
    export_csv,
    export_excel,
    export_json,
    export_markdown,
    markdown_report,
    methodology_frame,
    to_jsonable,
)
from .ivt import IVTConfig, IVTResult, classify_ivt, compare_with_export_events, estimate_px_per_deg
from .loader import (
    CANONICAL_FIELDS,
    GazeData,
    detect_mapping,
    find_aoi_columns,
    load_gaze,
    load_gaze_bytes,
)
from .metrics import (
    AOI,
    DEFAULT_DVS,
    TransitionAnalysis,
    aoi_metrics,
    aoi_transition_analysis,
    condition_summary,
    default_aois,
    fixation_aoi_sequence,
    fixation_summary,
    gaze_entropy,
    normalise_aois,
    saccade_summary,
    subject_metrics,
    transition_matrix,
)
from .pipeline import AnalysisConfig, AnalysisResult, analyze, analyze_file
from .scanpath import (
    BCEA_LEVELS,
    SpatialScanpath,
    bcea,
    bcea_table,
    inter_subject_similarity,
    levenshtein,
    nearest_neighbor_index,
    nni_table,
    scanpath_similarity,
    spatial_scanpath_analysis,
)
from .stats import (
    DEFAULT_BOOTSTRAP_REPS,
    DEFAULT_BOOTSTRAP_SEED,
    analyze_comparisons,
    bootstrap_ci,
    cohens_d_confidence_interval,
    compare_many_groups,
    compare_paired,
    compare_two_groups,
    describe_groups,
    holm_correction,
    normality_table,
)
from .stimulus import (
    RGBFilterConfig,
    RGBFilterReport,
    Stimulus,
    apply_rgb_exclusion,
    open_stimulus,
    parse_color,
    parse_colors,
)
from .synthetic import CONDITIONS, SyntheticConfig, generate_dataset, generate_rows, write_dataset
from .timeseries import (
    DEFAULT_BIN_EDGES,
    TimeBinAnalysis,
    ambient_focal_trend,
    coefficient_k_summary,
    coefficient_k_table,
    time_bin_analysis,
)

__version__ = "0.4.0"
__license__ = "MIT"

from . import cli  # noqa: E402  (CLI entry: python -m gazera_core)

__all__ = [
    "AOI",
    "DEFAULT_BOOTSTRAP_REPS",
    "DEFAULT_BOOTSTRAP_SEED",
    "FigureArtifact",
    "FigureBackendError",
    "bcea_ellipse",
    "bootstrap_ci",
    "cohens_d_confidence_interval",
    "export_figures",
    "figure_backend_available",
    "heatmap_bcea_figure",
    "scanpath_figure",
    "timeseries_figure",
    "AnalysisConfig",
    "AnalysisResult",
    "BCEA_LEVELS",
    "CANONICAL_FIELDS",
    "CONDITIONS",
    "CleaningAction",
    "DEFAULT_BIN_EDGES",
    "DEFAULT_DVS",
    "GazeData",
    "IVTConfig",
    "IVTResult",
    "QualityReport",
    "RGBFilterConfig",
    "RGBFilterReport",
    "SpatialScanpath",
    "Stimulus",
    "SyntheticConfig",
    "TimeBinAnalysis",
    "TransitionAnalysis",
    "ambient_focal_trend",
    "analyze",
    "analyze_comparisons",
    "analyze_file",
    "aoi_metrics",
    "aoi_transition_analysis",
    "apply_rgb_exclusion",
    "bcea",
    "bcea_table",
    "classify_ivt",
    "clean_gaze",
    "coefficient_k_summary",
    "coefficient_k_table",
    "compare_many_groups",
    "compare_paired",
    "compare_two_groups",
    "compare_with_export_events",
    "condition_summary",
    "default_aois",
    "describe_groups",
    "detect_mapping",
    "estimate_px_per_deg",
    "export_csv",
    "export_excel",
    "export_json",
    "export_markdown",
    "find_aoi_columns",
    "fixation_aoi_sequence",
    "gaze_entropy",
    "fixation_summary",
    "generate_dataset",
    "generate_rows",
    "holm_correction",
    "inter_subject_similarity",
    "levenshtein",
    "load_gaze",
    "load_gaze_bytes",
    "markdown_report",
    "methodology_frame",
    "nearest_neighbor_index",
    "normalise_aois",
    "nni_table",
    "provenance",
    "normality_table",
    "open_stimulus",
    "parse_color",
    "parse_colors",
    "quality_report",
    "saccade_summary",
    "sample_rate_hz",
    "scanpath_similarity",
    "spatial_scanpath_analysis",
    "subject_metrics",
    "time_bin_analysis",
    "to_jsonable",
    "transition_matrix",
    "write_dataset",
    "__version__",
]
