"""Command line interface: ``gazera analyze …`` / ``gazera demo …``.

Examples
--------
    python -m gazera_core demo --out demo.tsv
    python -m gazera_core analyze demo.tsv --out results
    python -m gazera_core analyze export.tsv --gaze-x "Gaze point X" --gaze-y "Gaze point Y"
    python -m gazera_core analyze demo.tsv --out results --plots-dir figures
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

from .exporter import export_csv, export_excel, export_json, export_markdown
from .figures import DEFAULT_DPI, FIGURE_FORMATS, SUPPORTED_LANGS, FigureBackendError, export_figures
from .pipeline import AnalysisConfig, analyze_file
from .stimulus import parse_colors
from .synthetic import SyntheticConfig, write_dataset
from .ivt import IVTConfig
from . import __version__


def _fmt_num(value: Any, spec: str) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
        return format(float(value), spec)
    return "—"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gazera",
        description="GAZERA Core — clean-room eye-tracking data analytics (MIT).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="write a 100%% synthetic demo dataset")
    demo.add_argument("--out", type=Path, default=Path("gazera_demo.tsv"))
    demo.add_argument("--subjects", type=int, default=10)
    demo.add_argument("--duration", type=float, default=10.0)
    demo.add_argument("--seed", type=int, default=20260520)
    demo.add_argument("--no-eye-movement-type", action="store_true")

    analyze = sub.add_parser("analyze", help="analyze a CSV/TSV gaze export")
    analyze.add_argument("file", type=Path)
    analyze.add_argument("--out", type=Path, default=Path("gazera_results"))
    analyze.add_argument("--threshold", type=float, default=30.0, help="I-VT velocity threshold in deg/s")
    analyze.add_argument("--min-fixation", type=float, default=60.0, help="minimum fixation duration (ms)")
    analyze.add_argument("--delimiter", default=None, help="force a delimiter (default: auto-detect)")
    analyze.add_argument("--screen", nargs=2, type=float, metavar=("W", "H"), default=None)
    analyze.add_argument("--gaze-x", default=None, help="explicit column for gaze x")
    analyze.add_argument("--gaze-y", default=None, help="explicit column for gaze y")
    analyze.add_argument("--timestamp", default=None, help="explicit column for the timestamp")
    analyze.add_argument("--subject", default=None)
    analyze.add_argument("--condition", default=None)
    analyze.add_argument("--decimal-comma", action="store_true")
    analyze.add_argument(
        "--stimulus",
        type=Path,
        default=None,
        help="stimulus image (png/jpg) or video (mp4/webm/mov) used for the RGB exclusion filter",
    )
    analyze.add_argument(
        "--exclude-rgb",
        action="append",
        default=None,
        metavar="R,G,B",
        help="colour to exclude, e.g. --exclude-rgb 0,0,0 or --exclude-rgb '#ffffff' (repeatable)",
    )
    analyze.add_argument("--rgb-tolerance", type=float, default=15.0, help="Euclidean RGB tolerance 0-80 (default 15)")
    analyze.add_argument(
        "--stimulus-offset",
        type=float,
        default=0.0,
        metavar="MS",
        help="offset added to the gaze timestamp before reading the stimulus frame",
    )
    analyze.add_argument(
        "--rgb-frame-bucket",
        type=float,
        default=200.0,
        metavar="MS",
        help="video frame sampling interval in ms (default 200)",
    )
    analyze.add_argument(
        "--time-bins",
        type=int,
        default=5,
        metavar="N",
        help="equal time bins over the longest recording when --bin-edges is not given (default 5)",
    )
    analyze.add_argument(
        "--bin-edges",
        type=float,
        nargs="+",
        default=None,
        metavar="MS",
        help="explicit time-bin edges in ms from the recording start, e.g. 0 2000 5000 10000",
    )
    analyze.add_argument(
        "--pupil-baseline",
        type=float,
        default=500.0,
        metavar="MS",
        help="pupil baseline window in ms (default 500; 0 uses the first time bin)",
    )
    analyze.add_argument(
        "--plots-dir",
        type=Path,
        default=None,
        help="write publication figures (heatmap+BCEA, scanpath, time-bin trends) to this directory",
    )
    analyze.add_argument(
        "--plot-format",
        default="svg,png",
        help="comma-separated figure formats: svg, png, pdf (default svg,png)",
    )
    analyze.add_argument(
        "--plot-lang",
        default="ko",
        choices=list(SUPPORTED_LANGS),
        help="figure language for titles, labels, legends and captions: ko or en (default ko)",
    )
    analyze.add_argument(
        "--scene",
        default=None,
        metavar="NAME_OR_IMAGE",
        help="scene for element segmentation and gaze matching: urban_forest | urban_street | path to a PNG/JPEG stimulus",
    )
    analyze.add_argument(
        "--scene-mask",
        type=Path,
        default=None,
        help="external segmentation mask (PNG greyscale/palette or JSON {'classes', 'mask'}) replacing the rule classifier",
    )
    analyze.add_argument(
        "--plot-dpi",
        type=int,
        default=DEFAULT_DPI,
        help=f"PNG resolution for figures (default {DEFAULT_DPI})",
    )
    analyze.add_argument("--plot-subject", default=None, help="recording used for the heatmap/scanpath figures")
    analyze.add_argument("--plot-condition", default=None, help="condition used for the heatmap/scanpath figures")
    analyze.add_argument(
        "--figures-strict",
        action="store_true",
        help="fail instead of skipping a figure whose input is missing",
    )
    analyze.add_argument("--json", action="store_true", help="also print the JSON report to stdout")
    analyze.add_argument(
        "--no-markdown",
        action="store_true",
        help="skip the Markdown report (written next to the JSON by default)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "demo":
        path = write_dataset(
            args.out,
            SyntheticConfig(
                n_subjects=args.subjects,
                duration_s=args.duration,
                seed=args.seed,
                include_eye_movement_type=not args.no_eye_movement_type,
            ),
        )
        print(f"Wrote synthetic demo data: {path}")
        return 0

    if args.command == "analyze":
        mapping = {}
        if args.gaze_x:
            mapping["gaze_x"] = args.gaze_x
        if args.gaze_y:
            mapping["gaze_y"] = args.gaze_y
        if args.timestamp:
            mapping["timestamp"] = args.timestamp
        if args.subject:
            mapping["subject"] = args.subject
        if args.condition:
            mapping["condition"] = args.condition

        config = AnalysisConfig(
            ivt=IVTConfig(velocity_threshold_deg_s=args.threshold, min_fixation_ms=args.min_fixation),
            screen=tuple(args.screen) if args.screen else None,
            decimal_comma=args.decimal_comma,
            stimulus=args.stimulus,
            exclude_rgb=parse_colors(args.exclude_rgb) if args.exclude_rgb else None,
            rgb_tolerance=args.rgb_tolerance,
            stimulus_offset_ms=args.stimulus_offset,
            rgb_frame_bucket_ms=args.rgb_frame_bucket,
            time_bins=args.time_bins,
            bin_edges_ms=args.bin_edges,
            pupil_baseline_ms=args.pupil_baseline or None,
            scene=args.scene,
            scene_mask=args.scene_mask,
        )
        result = analyze_file(
            args.file,
            mapping=mapping or None,
            config=config,
            delimiter=args.delimiter,
        )

        out = args.out
        out.mkdir(parents=True, exist_ok=True)
        workbook = export_excel(
            out / f"{args.file.stem}_gazera.xlsx",
            result.sheets(),
            metadata={
                "Source": str(args.file),
                "Version": __version__,
                "License": "MIT · FEI · HEL Lab, Gyeongsang National University",
            },
        )
        export_json(out / f"{args.file.stem}_gazera.json", result.to_dict())
        export_csv(out, result.sheets(), prefix=args.file.stem)

        artifacts = []
        if args.plots_dir is not None:
            formats = [fmt.strip().lower().lstrip(".") for fmt in str(args.plot_format).split(",") if fmt.strip()]
            bad = [fmt for fmt in formats if fmt not in FIGURE_FORMATS]
            if bad:
                parser.error(f"unsupported --plot-format: {', '.join(bad)} (use svg, png, pdf)")
            try:
                artifacts = export_figures(
                    result,
                    args.plots_dir,
                    formats=formats,
                    dpi=args.plot_dpi,
                    subject=args.plot_subject,
                    condition=args.plot_condition,
                    strict=args.figures_strict,
                    lang=args.plot_lang,
                )
            except FigureBackendError as exc:
                print(f"  ! figures skipped: {exc}")
                artifacts = []

        markdown_path = None
        if not args.no_markdown:
            markdown_path = export_markdown(
                out / f"{args.file.stem}_gazera.md",
                result,
                metadata={
                    "Source": str(args.file),
                    "Version": __version__,
                    "Boundaries": "measured = exported value · derived = deterministic formula · exploratory = assumption-dependent",
                },
                figures=artifacts,
            )

        summary = result.summary()
        print(f"Rows: {summary['rows']:,} · recordings: {summary['recordings']} · subjects: {len(summary['subjects'])}")
        print(
            "Fixations: {count} (mean {mean:.0f} ms) · Saccades: {s_count} (mean amplitude {amp:.2f}°)".format(
                count=summary["fixation"]["fixation_count"],
                mean=summary["fixation"]["fixation_mean_ms"],
                s_count=summary["saccade"]["saccade_count"],
                amp=summary["saccade"]["saccade_amplitude_mean_deg"],
            )
        )
        for warning in summary["warnings"]:
            print(f"  ! {warning}")
        if result.rgb_filter is not None:
            rgb = result.rgb_filter
            print(
                f"RGB filter: {rgb.kind} · {rgb.excluded_samples:,} of {rgb.samples_total:,} samples "
                f"excluded ({rgb.excluded_ratio:.1%}) · tolerance {rgb.tolerance:.0f}"
            )
        if result.transitions is not None:
            pooled = result.transitions.pooled
            print(
                f"AOI transitions: {pooled['n_transitions']:,} · stationary entropy "
                f"{pooled['stationary_entropy_bits']:.3f} bits · transition entropy "
                f"{pooled['transition_entropy_bits']:.3f} bits"
            )
        if result.timeseries is not None:
            k = result.timeseries.k
            focal = k.get("focal_ratio")
            ambient = k.get("ambient_ratio")
            focal_text = f"{focal:.1%}" if isinstance(focal, float) and math.isfinite(focal) else "—"
            ambient_text = f"{ambient:.1%}" if isinstance(ambient, float) and math.isfinite(ambient) else "—"
            print(
                f"Coefficient K: {k.get('label')} · focal {focal_text} · ambient {ambient_text} "
                f"({k.get('n_pairs', 0)} pairs, {k.get('n_defined', 0)} with K)"
            )
            print(
                "Time bins (ms): " + " · ".join(f"{edge:g}" for edge in result.timeseries.edges)
            )
        if result.spatial is not None:
            bcea = result.spatial.bcea_by_condition
            nni = result.spatial.nni_by_condition
            if not bcea.empty:
                row = bcea.iloc[0]
                label = row.get("condition", "all")
                print(
                    f"BCEA ({label}) 68%: {_fmt_num(row.get('bcea_68_px2'), ',.0f')} px² · "
                    f"95%: {_fmt_num(row.get('bcea_95_px2'), ',.0f')} px²"
                )
            if not nni.empty:
                row = nni.iloc[0]
                print(
                    f"NNI: {_fmt_num(row.get('nni'), '.3f')} "
                    f"(edge-corrected {_fmt_num(row.get('nni_edge_corrected'), '.3f')})"
                )
            sim = result.spatial.similarity
            if not sim.empty:
                row = sim.iloc[0]
                print(
                    f"Scanpath similarity: "
                    f"{_fmt_num(row.get('mean_similarity_collapsed'), '.3f')} "
                    f"(collapsed, {int(row.get('n_pairs', 0))} pairs)"
                )
        if result.scene is not None:
            scene = result.scene
            top = scene.top_element()
            print(
                f"Scene: {scene.name} · {scene.width}×{scene.height} · {scene.method} · "
                f"fixations {int(scene.elements['fixation_count'].sum()):,}"
            )
            for _, row in scene.elements.sort_values("attention_index", ascending=False).iterrows():
                if row["area_pct"] <= 0:
                    continue
                attn = row["attention_index"]
                attn_text = f"{attn:.2f}" if attn == attn else "—"
                print(
                    f"  {row['class']:<12} area {row['area_pct']:5.1f}% · dwell {row['dwell_pct']:5.1f}% · "
                    f"attention_index {attn_text} · fixations {int(row['fixation_count'])}"
                )
            if top is not None:
                print(f"  top attention_index: {top['class']} ({top['attention_index']:.2f})")
        comparisons = result.comparisons
        if comparisons is not None and not comparisons.empty and "p_adj" in comparisons:
            family = comparisons["family_size"].iloc[0] if "family_size" in comparisons else "—"
            rejected = int(comparisons["reject_holm"].sum()) if "reject_holm" in comparisons else 0
            print(f"Family-wise test: {len(comparisons)} metrics · family size {family} · Holm rejections {rejected}")
            first = comparisons.iloc[0]
            if first.get("mean_diff_ci_low") == first.get("mean_diff_ci_low"):
                print(
                    f"  e.g. {first['metric']}: Δ {_fmt_num(first.get('mean_diff'), '.3f')} "
                    f"[{_fmt_num(first.get('mean_diff_ci_low'), '.3f')}, {_fmt_num(first.get('mean_diff_ci_high'), '.3f')}] "
                    f"· p {_fmt_num(first.get('p'), '.4f')} · p_adj {_fmt_num(first.get('p_adj'), '.4f')}"
                )
        print(f"Excel: {workbook}")
        if markdown_path is not None:
            print(f"Markdown: {markdown_path}")
        if artifacts:
            for artifact in artifacts:
                files = " · ".join(str(path) for path in artifact.paths.values())
                print(f"Figure {artifact.name} ({artifact.meta.get('dpi')} dpi): {files}")
        if args.json:
            print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, default=str))
        return 0

    parser.print_help()  # pragma: no cover
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
