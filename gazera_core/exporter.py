"""Export analysis results as Excel (multi-sheet), CSV, JSON and Markdown.

Excel is the format most researchers hand to co-authors; JSON is what the local
API and the web workbench speak; Markdown is the same result in a form that
survives a chat message, a pull request or a preprint appendix.  All are produced
from the same tidy tables so the numbers always agree, and every one of them
carries the provenance block that says what each number is and where it stops.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from . import provenance

__all__ = [
    "export_excel",
    "export_csv",
    "export_json",
    "export_markdown",
    "markdown_report",
    "methodology_frame",
    "to_jsonable",
    "safe_sheet_name",
]


def to_jsonable(value: Any) -> Any:
    """Recursively convert numpy/pandas objects into JSON-safe Python values."""
    if isinstance(value, pd.DataFrame):
        return [to_jsonable(rec) for rec in value.replace({np.nan: None}).to_dict(orient="records")]
    if isinstance(value, pd.Series):
        return to_jsonable(value.to_dict())
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    return value


def methodology_frame() -> pd.DataFrame:
    """The provenance records as a flat DataFrame for the Excel sheet."""
    return pd.DataFrame(provenance.records_for_table())


def _md_cell(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return "—"
        return f"{value:.{digits}f}"
    text = str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _pct(value: Any, digits: int = 1) -> str:
    if value is None or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))):
        return "—"
    return f"{float(value) * 100:.{digits}f}%"


def _md_table(df: pd.DataFrame, columns: Sequence[str] | None = None, digits: int = 2) -> str:
    if df is None or df.empty:
        return "_(해당 없음)_"
    cols = [c for c in (columns or list(df.columns)) if c in df.columns]
    if not cols:
        return "_(해당 없음)_"
    lines = ["| " + " | ".join(str(c) for c in cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for record in df[cols].itertuples(index=False):
        lines.append("| " + " | ".join(_md_cell(v, digits) for v in record) + " |")
    return "\n".join(lines)


def markdown_report(
    result: Any,
    *,
    title: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    version: str = provenance.SCHEMA_VERSION,
    figures: Sequence[Any] | None = None,
) -> str:
    """Render an AnalysisResult as a self-contained Korean Markdown report.

    ``result`` is duck-typed (an ``AnalysisResult`` or any object with the same
    attributes), so this module does not import the pipeline and stays free of
    circular imports.
    """
    summary = result.summary() if callable(getattr(result, "summary", None)) else {}
    quality = result.quality.to_dict()
    config = result.config.to_dict() if hasattr(result.config, "to_dict") else dict(result.config)
    source = (getattr(result.data, "meta", {}) or {}).get("filename") or "(이름 없음)"
    generated = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    lines: list[str] = []
    lines.append(f"# {title or 'GAZERA 분석 보고서'} — {source}")
    lines.append("")
    lines.append(f"**FEI · HEL Lab, 경상국립대학교** · v{version} (schema_version {version})  ")
    lines.append(f"생성: {generated} · MIT License · 100% 로컬 처리")
    lines.append("")
    lines.append(
        "> 연구용 분석 보고서입니다. 실측(measured) · 파생(derived) · 탐색(exploratory) 지표를 구분해 "
        "표시하며, 어떤 값도 임상 진단이 아닙니다. GAZERA는 Tobii AB와 제휴·후원·보증 관계가 없는 독립 프로젝트입니다."
    )
    lines.append("")

    # 1. data and settings -------------------------------------------------
    lines.append("## 1. 데이터와 설정")
    lines.append("")
    lines.append("| 항목 | 값 |")
    lines.append("| --- | --- |")
    rows = [
        ("원본 파일", source),
        ("행 수", f"{summary.get('rows', 0):,}"),
        ("recording 수", summary.get("recordings")),
        ("참가자", ", ".join(summary.get("subjects") or []) or "—"),
        ("조건", ", ".join(summary.get("conditions") or []) or "—"),
        ("I-VT 임계값", f"{config.get('ivt', {}).get('velocity_threshold_deg_s')} °/s"),
        ("최소 응시시간", f"{config.get('ivt', {}).get('min_fixation_ms')} ms"),
        ("px/deg", summary.get("px_per_deg")),
        ("AOI", ", ".join(a.get("name", "") for a in (config.get("aois") or [])) or "기본 3분할"),
    ]
    if summary.get("rgb_filter"):
        rgb = summary["rgb_filter"]
        rows.append(("RGB 제외", f"{rgb.get('excluded_samples'):,} 샘플 ({rgb.get('excluded_ratio', 0) * 100:.2f}%) · 허용 오차 {rgb.get('tolerance')}"))
    if summary.get("scene"):
        sc = summary["scene"]
        rows.append(
            (
                "장면 · 분할",
                f"{sc.get('name')} ({sc.get('width')}×{sc.get('height')}) · {sc.get('method')}",
            )
        )
    for key, value in rows:
        lines.append(f"| {key} | {_md_cell(value)} |")
    if metadata:
        lines.append("")
        for key, value in metadata.items():
            lines.append(f"- **{key}**: {value}")
    lines.append("")

    # 2. quality -----------------------------------------------------------
    lines.append("## 2. 데이터 품질")
    lines.append("")
    lines.append("| 지표 | 값 | 경계 |")
    lines.append("| --- | --- | --- |")
    quality_rows = [
        ("총 행수", f"{quality.get('rows', 0):,}", "measured"),
        ("recording", quality.get("recordings"), "measured"),
        ("유효 시선 비율", f"{quality.get('valid_ratio', 0) * 100:.2f}%", "derived"),
        ("결측 좌표 비율", f"{quality.get('missing_gaze_ratio', 0) * 100:.2f}%", "derived"),
        ("추정 샘플링", f"{quality.get('sample_rate_hz')} Hz", "derived"),
        ("화면 밖 좌표", f"{quality.get('out_of_screen_ratio', 0) * 100:.2f}%", "derived"),
        ("시간 역전 · 중복 타임스탬프", f"{quality.get('non_monotonic_timestamps', 0)} · {quality.get('duplicate_timestamps', 0)}", "measured"),
    ]
    for key, value, kind in quality_rows:
        lines.append(f"| {key} | {_md_cell(value)} | {kind} |")
    lines.append("")
    if summary.get("warnings"):
        lines.append("**경고**")
        lines.append("")
        for warning in summary["warnings"]:
            lines.append(f"- {warning}")
        lines.append("")

    # 3. fixation / saccade ------------------------------------------------
    lines.append("## 3. 응시·도약 요약 (pooled)")
    lines.append("")
    lines.append("| 지표 | 값 | 단위 | 경계 |")
    lines.append("| --- | --- | --- | --- |")
    fix = summary.get("fixation", {})
    sac = summary.get("saccade", {})
    summary_rows = [
        ("응시 횟수", fix.get("fixation_count"), "count", "derived"),
        ("응시 총시간", fix.get("fixation_total_ms"), "ms", "derived"),
        ("평균 응시시간", fix.get("fixation_mean_ms"), "ms", "derived"),
        ("중앙 응시시간", fix.get("fixation_median_ms"), "ms", "derived"),
        ("초당 응시", fix.get("fixation_rate_per_s"), "1/s", "derived"),
        ("도약 횟수", sac.get("saccade_count"), "count", "derived"),
        ("도약 평균 진폭", sac.get("saccade_amplitude_mean_deg"), "degree", "derived"),
        ("도약 평균 피크속도", sac.get("saccade_peak_velocity_mean_deg_s"), "degree/s", "derived"),
    ]
    for key, value, unit, kind in summary_rows:
        lines.append(f"| {key} | {_md_cell(value)} | {unit} | {kind} |")
    lines.append("")

    # 4. AOI ---------------------------------------------------------------
    lines.append("## 4. AOI 지표 (조건 평균)")
    lines.append("")
    aoi_table = getattr(result, "aoi_table", None)
    if aoi_table is not None and not aoi_table.empty:
        grouped = (
            aoi_table.groupby(["condition", "aoi"], dropna=False, sort=True)[
                ["dwell_ms", "dwell_ratio", "visits", "ttff_ms"]
            ]
            .mean()
            .reset_index()
        )
        grouped["dwell_ratio"] = grouped["dwell_ratio"] * 100
        grouped = grouped.rename(
            columns={
                "condition": "조건",
                "aoi": "AOI",
                "dwell_ms": "체류(ms)",
                "dwell_ratio": "체류 비율(%)",
                "visits": "방문",
                "ttff_ms": "TTFF(ms)",
            }
        )
        lines.append(_md_table(grouped, digits=2))
        lines.append("")
        lines.append("체류시간은 응시 중심이 AOI 안에 든 시간의 합, 비율은 recording 전체 응시시간 대비입니다. TTFF는 recording 시작 기준입니다.")
    else:
        lines.append("_(AOI 지표 없음)_")
    lines.append("")

    # 5. transitions and entropy ------------------------------------------
    lines.append("## 5. AOI 전이와 시선 엔트로피")
    lines.append("")
    transitions = getattr(result, "transitions", None)
    if transitions is not None and getattr(transitions, "aois", None):
        names = list(transitions.aois)
        pooled = transitions.pooled
        lines.append(
            f"- AOI 안 응시 **{pooled.get('n_fixations', 0):,}** · 전이 **{pooled.get('n_transitions', 0):,}** · 방문 AOI **{pooled.get('visited_aois', 0)}/{len(names)}**"
        )
        lines.append(
            f"- 정지 엔트로피 **{_md_cell(pooled.get('stationary_entropy_bits'))} bits** · 전이 엔트로피 **{_md_cell(pooled.get('transition_entropy_bits'))} bits** "
            f"(정규화 {_md_cell(pooled.get('stationary_entropy_normalized'))} · {_md_cell(pooled.get('transition_entropy_normalized'))})"
        )
        lines.append("")
        matrix = transitions.probabilities.copy()
        matrix.index = [f"{name} →" for name in names]
        matrix.index.name = "from \\ to"
        lines.append(_md_table(matrix.reset_index(), digits=3))
        lines.append("")
        lines.append("행(from)에서 열(to)로의 전이확률입니다. 자기 전이와 AOI 밖 응시는 세지 않습니다.")
        lines.append("")
        by_cond = getattr(transitions, "by_condition", None)
        if by_cond is not None and not by_cond.empty:
            summary_rows = (
                by_cond.groupby("condition", dropna=False, sort=True)[
                    ["n_transitions", "stationary_entropy_bits", "transition_entropy_bits", "transition_entropy_normalized"]
                ]
                .first()
                .reset_index()
                .rename(
                    columns={
                        "condition": "조건",
                        "n_transitions": "전이 수",
                        "stationary_entropy_bits": "정지 엔트로피(bits)",
                        "transition_entropy_bits": "전이 엔트로피(bits)",
                        "transition_entropy_normalized": "전이 정규화",
                    }
                )
            )
            lines.append(_md_table(summary_rows, digits=3))
        lines.append("")
        lines.append(
            "전이는 연속한 두 응시가 서로 다른 AOI에 있을 때만 셉니다. 기록 사이의 경계는 전이로 세지 않으며, "
            "AOI 구성이 다른 분석과 엔트로피를 직접 비교하지 않습니다(Krejtz et al., 2014)."
        )
    else:
        lines.append("_(AOI 전이 없음)_")
    lines.append("")

    # 6. time series ---------------------------------------------------------
    lines.append("## 6. 시계열 역학 (K-계수 · 시간창)")
    lines.append("")
    timeseries = getattr(result, "timeseries", None)
    if timeseries is not None:
        k = timeseries.k
        lines.append(
            f"- 고정–도약 쌍 **{k.get('n_pairs', 0):,}** (K 정의 **{k.get('n_defined', 0):,}**) · "
            f"Focal 비율 **{_pct(k.get('focal_ratio'))}** · Ambient 비율 **{_pct(k.get('ambient_ratio'))}** · 판정 **{k.get('label')}**"
        )
        lines.append(
            "- 시간창: "
            + " · ".join(
                f"{_md_cell(float(a) / 1000, 1)}–{_md_cell(float(b) / 1000, 1)} s"
                for a, b in zip(timeseries.edges, list(timeseries.edges)[1:])
            )
        )
        lines.append("")
        if timeseries.bins is not None and not timeseries.bins.empty:
            table = timeseries.bins.copy()
            table["window_s"] = [
                f"{float(a) / 1000:.1f}–{float(b) / 1000:.1f}" for a, b in zip(table["bin_start_ms"], table["bin_end_ms"])
            ]
            for col in [c for c in table.columns if c.startswith("aoi_") and c.endswith("_dwell_ratio")]:
                table[col] = table[col] * 100
            rename = {
                "condition": "조건",
                "window_s": "구간(s)",
                "n_recordings": "recording",
                "fixation_count": "응시 수",
                "fixation_mean_ms": "응시(ms)",
                "saccade_amplitude_mean_deg": "도약 진폭(°)",
                "k_mean": "K 평균",
                "focal_ratio": "Focal 비율",
                "pupil_delta_mm": "Δpupil(mm)",
            }
            table = table.rename(columns=rename)
            for col in [c for c in table.columns if c.startswith("aoi_")]:
                table = table.rename(columns={col: col.replace("aoi_", "").replace("_dwell_ratio", " 체류(%)")})
            wanted = [
                c
                for c in [
                    "조건",
                    "구간(s)",
                    "recording",
                    "응시 수",
                    "응시(ms)",
                    "도약 진폭(°)",
                    "K 평균",
                    "Focal 비율",
                    "Δpupil(mm)",
                ]
                + [c for c in table.columns if c.endswith("체류(%)")]
                if c in table.columns
            ]
            lines.append(_md_table(table, wanted, digits=2))
            lines.append("")
        if timeseries.trend:
            trend = pd.DataFrame(timeseries.trend)
            trend = trend.rename(
                columns={
                    "condition": "조건",
                    "first_bin_focal_ratio": "첫 구간 Focal",
                    "last_bin_focal_ratio": "마지막 구간 Focal",
                    "delta": "변화",
                    "slope_per_s": "기울기(/s)",
                }
            )
            lines.append(_md_table(trend, digits=3))
            lines.append("")
        lines.append(
            "K = z(응시 지속시간) − z(직후 도약 진폭), z는 recording 내 표준점수입니다(Krejtz et al., 2016). "
            "K > 0은 Focal, K < 0은 Ambient로 읽습니다. 한 recording 전체의 평균 K는 z-score 합이 0이라 "
            "구조적으로 0에 가까우므로, Focal 비율과 시간창별 추이를 신호로 읽으세요. Δpupil은 기준선 "
            "(첫 500 ms 또는 첫 구간) 평균 대비 구간 평균 동공 지름 변화입니다."
        )
    else:
        lines.append("_(시계열 분석 없음)_")
    lines.append("")

    # 7. spatial and scanpath ----------------------------------------------
    lines.append("## 7. 공간 분산 · 스캔패스 (BCEA · NNI · 유사도)")
    lines.append("")
    spatial = getattr(result, "spatial", None)
    if spatial is not None:
        if spatial.bcea_by_condition is not None and not spatial.bcea_by_condition.empty:
            lines.append("**BCEA — 시선 분산 타원 면적**")
            lines.append("")
            bcea = spatial.bcea_by_condition.rename(
                columns={
                    "condition": "조건",
                    "n_recordings": "recording",
                    "bcea_68_px2": "BCEA 68% (px²)",
                    "bcea_95_px2": "BCEA 95% (px²)",
                    "bcea_68_deg2": "BCEA 68% (deg²)",
                    "bcea_95_deg2": "BCEA 95% (deg²)",
                }
            )
            lines.append(_md_table(bcea, digits=2))
            lines.append("")
        if spatial.nni_by_condition is not None and not spatial.nni_by_condition.empty:
            lines.append("**NNI — 최근접 이웃 비율**")
            lines.append("")
            nni = spatial.nni_by_condition.rename(
                columns={
                    "condition": "조건",
                    "n_recordings": "recording",
                    "nni": "NNI",
                    "nni_edge_corrected": "NNI(보정)",
                    "mean_nn_px": "관측 이웃(px)",
                    "expected_nn_px": "기대 이웃(px)",
                }
            )
            lines.append(_md_table(nni, digits=3))
            lines.append("")
        if spatial.similarity is not None and not spatial.similarity.empty:
            lines.append("**스캔패스 문자열 유사도 — 조건 내 recording 쌍 평균**")
            lines.append("")
            sim = spatial.similarity.rename(
                columns={
                    "condition": "조건",
                    "n_recordings": "recording",
                    "n_pairs": "쌍",
                    "mean_similarity_collapsed": "유사도(축약)",
                    "sd_similarity_collapsed": "SD",
                    "mean_similarity_uncollapsed": "유사도(비축약)",
                }
            )
            lines.append(_md_table(sim, digits=3))
            lines.append("")
        lines.append(
            "BCEA = 2πkσxσy√(1−ρ²), k = −ln(1−P), P = 0.68 · 0.95 (Steinman, 1965; Timberlake et al., 2005). "
            "NNI는 화면 전체를 기준 영역으로 한 Clark–Evans 비율이며 1보다 작으면 군집이고, 테두리 보정값을 "
            "함께 보고합니다(Clark & Evans, 1954; Di Nocera et al., 2007). 스캔패스 유사도는 AOI 방문 문자열의 "
            "정규화 편집거리(1 − d / max len)이며, 응시가 적으면 우연 일치가 커져 탐색적으로만 읽습니다(Cristino et al., 2010)."
        )
    else:
        lines.append("_(공간 분석 없음)_")
    lines.append("")

    # 8. scene elements -----------------------------------------------------
    lines.append("## 8. 장면 요소 · 시선 매칭")
    lines.append("")
    scene = getattr(result, "scene", None)
    if scene is not None:
        lines.append(
            f"- 장면 **{scene.name}** ({scene.width}×{scene.height}) · 분할 방법 **{scene.method}** · 출처 `{scene.source}`"
        )
        lines.append("")
        elem = scene.elements.rename(
            columns={
                "class": "요소",
                "label_ko": "이름",
                "area_px": "면적(px)",
                "area_pct": "면적(%)",
                "fixation_count": "응시 수",
                "dwell_ms": "체류(ms)",
                "dwell_pct": "체류(%)",
                "mean_fixation_ms": "평균 응시(ms)",
                "pupil_mm": "동공(mm)",
                "mean_k": "평균 K",
                "attention_index": "집중 지수",
                "samples": "샘플",
                "sample_pct": "샘플(%)",
            }
        )
        wanted = [
            c
            for c in [
                "요소",
                "이름",
                "면적(%)",
                "응시 수",
                "체류(ms)",
                "체류(%)",
                "평균 응시(ms)",
                "동공(mm)",
                "평균 K",
                "집중 지수",
                "샘플",
                "샘플(%)",
            ]
            if c in elem.columns
        ]
        lines.append(_md_table(elem, wanted, digits=2))
        lines.append("")
        if scene.by_condition is not None and not scene.by_condition.empty:
            lines.append("**조건별 장면 요소 (recording 평균)**")
            lines.append("")
            cond = scene.by_condition.rename(
                columns={
                    "condition": "조건",
                    "class": "요소",
                    "n_recordings": "recording",
                    "area_pct": "면적(%)",
                    "fixation_count": "응시 수",
                    "dwell_pct": "체류(%)",
                    "mean_fixation_ms": "평균 응시(ms)",
                    "mean_k": "평균 K",
                    "attention_index": "집중 지수",
                }
            )
            lines.append(
                _md_table(
                    cond,
                    [
                        c
                        for c in [
                            "조건",
                            "요소",
                            "recording",
                            "면적(%)",
                            "응시 수",
                            "체류(%)",
                            "평균 응시(ms)",
                            "평균 K",
                            "집중 지수",
                        ]
                        if c in cond.columns
                    ],
                    digits=2,
                )
            )
            lines.append("")
        lines.append(
            "장면 요소는 색채·위치 규칙(ExG 과잉녹색 지수 등) 또는 외부 마스크로 배정되며 딥러닝 "
            "시맨틱 분할이 아닙니다. `area_pct`는 마스크 면적 비율, `dwell_pct`는 전체 응시시간 대비 "
            "체류 비율(%), `attention_index = dwell_pct / area_pct`(>1 집중 · <1 비집중)입니다. "
            "모든 값은 마스크 품질에 의존하는 탐색 지표입니다. 외부 마스크(SAM·SegFormer 등)를 "
            "`--scene-mask`로 넣으면 같은 파이프라인이 그 마스크로 매칭합니다."
        )
    else:
        lines.append("_(장면 분석 없음 — `--scene urban_forest|urban_street|<이미지 경로>`로 실행)_")
    lines.append("")

    # 9. comparisons -------------------------------------------------------
    lines.append("## 9. 조건 간 비교")
    lines.append("")
    comparisons = getattr(result, "comparisons", None)
    if comparisons is not None and not comparisons.empty:
        columns = [
            c
            for c in (
                "metric",
                "test",
                "n_a",
                "n_b",
                "mean_a",
                "mean_b",
                "mean_diff",
                "statistic",
                "p",
                "p_adjusted",
                "effect_size",
                "effect_size_name",
                "significant_adjusted",
            )
            if c in comparisons
        ]
        lines.append(_md_table(comparisons, columns, digits=3))
        lines.append("")
        lines.append(
            "정규성(Shapiro–Wilk) 판정에 따라 Welch t / Mann–Whitney, 대응 설계에는 paired t / Wilcoxon을 씁니다. "
            "`p_adjusted`는 지표 전체에 대한 Holm–Bonferroni 보정값입니다. 효과크기는 보정 대상이 아니며, "
            "작은 표본의 p는 탐색적으로만 읽습니다."
        )
    else:
        lines.append("_(비교 가능한 조건이 없습니다)_")
    lines.append("")

    # 10. figures ----------------------------------------------------------
    if figures:
        lines.append("## 10. 그림 (출판용)")
        lines.append("")
        lines.append("| 그림 | 파일 | 캡션 |")
        lines.append("| --- | --- | --- |")
        for figure in figures:
            name = getattr(figure, "name", str(figure))
            paths = getattr(figure, "paths", {}) or {}
            files = ", ".join(f"`{Path(p).name}`" for p in paths.values()) or "—"
            caption = getattr(figure, "caption", "")
            lines.append(f"| {_md_cell(name)} | {files} | {_md_cell(caption)} |")
        lines.append("")
        lines.append(
            "SVG는 글자가 텍스트로 남아 출판사 편집이 가능하고, PNG는 기본 600 dpi, PDF는 벡터 "
            "그림(히트맵·장면 레이어는 래스터로 삽입)입니다. 히트맵의 색 스케일은 recording "
            "상대값이므로 그림 사이의 밝기를 직접 비교하지 않습니다."
        )
        lines.append("")

    # 11. methodology ------------------------------------------------------
    lines.append("## 11. 지표 정의 · 근거 · 경계")
    lines.append("")
    lines.append("| 구분 | 지표 | 단위 | 수식 | 참고문헌 | 경계 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for rec in provenance.definitions():
        lines.append(
            "| "
            + " | ".join(
                [
                    f"{rec['kind']}",
                    _md_cell(rec["label"]),
                    _md_cell(rec["unit"]),
                    _md_cell(rec["formula"]),
                    _md_cell(provenance.format_reference(rec["reference"])),
                    _md_cell(rec["boundary"]),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("**경계 정의**")
    lines.append("")
    for key, item in provenance.BOUNDARIES.items():
        lines.append(f"- **{item['label']}** — {item['text']}")
    lines.append("")

    # 12. notices ----------------------------------------------------------
    lines.append("## 12. 고지와 인용")
    lines.append("")
    lines.append("- 데이터: 데모·테스트 자료는 100% 합성이며 실제 피험자 정보가 없습니다. 사용자가 불러온 파일은 로컬에서만 처리됩니다.")
    lines.append("- 라이선스: MIT License · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University.")
    lines.append("- GAZERA는 Tobii AB와 제휴·후원·보증 관계가 없는 독립 오픈소스 프로젝트입니다. 모든 제품명·상표는 각 소유자에게 있습니다.")
    lines.append("")
    lines.append(
        f"> FEI · HEL Lab (2026). GAZERA: Intelligent Eye-Tracking Data Analytics (Version {version}) [Computer software]. "
        "Gyeongsang National University. MIT License."
    )
    lines.append("")
    return "\n".join(lines)


def export_markdown(
    path: str | Path,
    result: Any,
    *,
    title: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    version: str = provenance.SCHEMA_VERSION,
    figures: Sequence[Any] | None = None,
) -> Path:
    """Write the Markdown analysis report and return its path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        markdown_report(result, title=title, metadata=metadata, version=version, figures=figures),
        encoding="utf-8",
    )
    return path


def safe_sheet_name(name: str) -> str:
    """Excel sheet names: <= 31 chars, no []:*?/\\ characters."""
    for ch in "[]:*?/\\":
        name = name.replace(ch, "-")
    return name.strip()[:31] or "Sheet"


def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise a table for Excel: truncate headers, flatten list cells.

    Interval cells (``[low, high]``) are lists; Excel cannot hold a list, and the
    same numbers are already in the flattened ``*_low``/``*_high`` columns, so the
    list is written as text rather than dropped.
    """
    out = df.copy()
    out.columns = [str(c)[:120] for c in out.columns]
    for column in out.columns:
        if out[column].map(lambda v: isinstance(v, (list, tuple))).any():
            out[column] = out[column].map(
                lambda v: ", ".join("" if x is None or (isinstance(x, float) and math.isnan(x)) else str(x) for x in v)
                if isinstance(v, (list, tuple))
                else v
            )
    return out


def export_excel(
    path: str | Path,
    sheets: Mapping[str, pd.DataFrame],
    *,
    metadata: Mapping[str, Any] | None = None,
) -> Path:
    """Write a multi-sheet workbook with a light GAZERA header style."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)

    header_fill = PatternFill("solid", fgColor="141413")
    header_font = Font(color="FAF9F5", bold=True, size=10)
    accent = Font(color="D97757", bold=True, size=11)

    if metadata:
        ws = wb.create_sheet("README")
        ws["A1"] = "GAZERA — analysis export"
        ws["A1"].font = Font(bold=True, size=14, color="141413")
        ws["A2"] = "Clean-room MIT research software · FEI · HEL Lab, Gyeongsang National University"
        ws["A2"].font = Font(size=9, italic=True, color="6B6A66")
        ws["A3"] = "Not affiliated with, endorsed by, or sponsored by Tobii AB."
        ws["A3"].font = Font(size=9, italic=True, color="6B6A66")
        row = 5
        for key, value in metadata.items():
            ws.cell(row=row, column=1, value=str(key)).font = accent
            cell = ws.cell(row=row, column=2, value=to_jsonable(value) if not isinstance(value, (dict, list)) else json.dumps(to_jsonable(value), ensure_ascii=False))
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            row += 1
        ws.column_dimensions["A"].width = 26
        ws.column_dimensions["B"].width = 90

    for name, df in sheets.items():
        if df is None:
            continue
        frame = _prepare(df)
        ws = wb.create_sheet(safe_sheet_name(name))
        ws.append(list(frame.columns))
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(vertical="center")
        for record in frame.itertuples(index=False):
            ws.append([None if (isinstance(v, float) and math.isnan(v)) else v for v in record])
        ws.freeze_panes = "A2"
        for idx, col in enumerate(frame.columns, start=1):
            width = max(10, min(42, max(len(str(col)) + 2, *(len(str(v)) for v in frame[col].head(200).tolist())) if len(frame) else len(str(col)) + 2))
            if any(isinstance(v, float) for v in frame[col].head(50)):
                width = max(width, 12)
            ws.column_dimensions[get_column_letter(idx)].width = width

    wb.save(path)
    return path


def export_csv(
    directory: str | Path,
    sheets: Mapping[str, pd.DataFrame],
    *,
    prefix: str = "gazera",
) -> dict[str, Path]:
    """Write one UTF-8 (BOM) CSV per table so Excel opens them correctly."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for name, df in sheets.items():
        if df is None:
            continue
        filename = f"{prefix}_{safe_sheet_name(name).replace(' ', '_').lower()}.csv"
        target = directory / filename
        df.to_csv(target, index=False, encoding="utf-8-sig")
        written[name] = target
    return written


def export_json(path: str | Path, payload: Mapping[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")
    return path
