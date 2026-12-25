"""Provenance: what each number is, how it is computed, and where it stops.

Every metric, QC figure and statistic GAZERA reports carries a record here:
the formula, the unit, whether it is **measured**, **derived** or
**exploratory**, the reference it follows, and the boundary beyond which it must
not be read.  The Excel workbook gets a ``Methodology`` sheet, the JSON bundle a
``methodology`` block and the Markdown report a definitions table from the same
records, so a reader can audit a figure without opening the source.

Boundaries
----------
``measured``
    Passed through from the export unchanged (timestamps, gaze coordinates,
    validity flags, participant/condition names).  GAZERA did not create it.
``derived``
    A deterministic arithmetic combination of measured values under a stated
    formula and parameters.  Reproducible from the same input, but not itself
    measured: I-VT segments, AOI dwell, transition counts, entropy, test
    statistics.
``exploratory``
    A value whose interpretation depends on distributional assumptions, chosen
    parameters or a small sample.  It may order recordings; it does not settle a
    hypothesis on its own.  Inferential p-values and per-condition entropy on a
    handful of fixations are read this way.

License: MIT · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

#: Version of the result bundle this provenance block describes.
SCHEMA_VERSION = "0.5.0"

BOUNDARIES: Dict[str, Dict[str, str]] = {
    "measured": {
        "label": "실측 (measured)",
        "text": "장비가 기록해 내보낸 값 그대로입니다. GAZERA는 값을 만들지 않습니다.",
    },
    "derived": {
        "label": "파생 (derived)",
        "text": "실측값에 명시된 수식과 파라미터를 적용해 결정론적으로 계산한 값입니다. 같은 입력이면 같은 값이 나오지만, 그 자체가 측정값은 아닙니다.",
    },
    "exploratory": {
        "label": "탐색 (exploratory)",
        "text": "분포 가정·선택한 파라미터·표본 크기에 해석이 좌우되는 값입니다. 경향을 정렬할 수는 있지만, 그것만으로 가설을 확정하지 않습니다.",
    },
}

#: Reference anchors, with the identifier used by the metric records.
REFERENCES: Dict[str, Dict[str, Optional[str]]] = {
    "salvucci2000": {
        "citation": "Salvucci, D. D., & Goldberg, J. H. (2000). Identifying fixations and saccades in eye-tracking protocols. Proceedings of ETRA '00, 71–78.",
        "doi": "10.1145/355017.355028",
    },
    "krejtz2014": {
        "citation": "Krejtz, K., Szmidt, T., Duchowski, A. T., & Krejtz, I. (2014). Entropy-based statistical analysis of eye movement transitions. Proceedings of ETRA '14, 159–166.",
        "doi": "10.1145/2578153.2578176",
    },
    "krejtz2016": {
        "citation": "Krejtz, K., Duchowski, A. T., Krejtz, I., Szarkowska, A., & Kopacz, A. (2016). Discerning ambient/focal attention with coefficient K. ACM Transactions on Applied Perception, 13(3), Article 11, 1–20.",
        "doi": "10.1145/2896452",
    },
    "steinman1965": {
        "citation": "Steinman, R. M. (1965). Effect of target size, luminance, and color on monocular fixation. Journal of the Optical Society of America, 55(9), 1158–1165.",
        "doi": "10.1364/JOSA.55.001158",
    },
    "timberlake2005": {
        "citation": "Timberlake, G. T., Sharma, M. K., Grose, S. A., Gobert, D. V., Gauch, J. M., & Maino, J. H. (2005). Retinal location of the preferred retinal locus relative to the fovea in scanning laser ophthalmoscope images. Optometry and Vision Science, 82(3), 177–185.",
        "doi": "10.1097/01.opx.0000156311.49058.c8",
    },
    "clark1954": {
        "citation": "Clark, P. J., & Evans, F. C. (1954). Distance to nearest neighbor as a measure of spatial relationships in populations. Ecology, 35(4), 445–453.",
        "doi": "10.2307/1931034",
    },
    "dinocera2007": {
        "citation": "Di Nocera, F., Camilli, M., & Terenzi, M. (2007). A random glance at the flight deck: Pilots' scanning strategies and the real-time assessment of mental workload. Journal of Cognitive Engineering and Decision Making, 1(3), 271–285.",
        "doi": "10.1518/155534307X255627",
    },
    "cristino2010": {
        "citation": "Cristino, F., Mathôt, S., Theeuwes, J., & Gilchrist, I. D. (2010). ScanMatch: A novel method for comparing fixation sequences. Behavior Research Methods, 42(3), 692–700.",
        "doi": "10.3758/BRM.42.3.692",
    },
    "duchowski2017": {
        "citation": "Duchowski, A. T. (2017). Eye Tracking Methodology: Theory and Practice (3rd ed.). Springer.",
        "doi": "10.1007/978-3-319-57883-5",
    },
    "holmqvist2011": {
        "citation": "Holmqvist, K., Nyström, M., Andersson, R., Dewhurst, R., Jarodzka, H., & van de Weijer, J. (2011). Eye Tracking: A Comprehensive Guide to Methods and Measures. Oxford University Press.",
        "doi": None,
    },
    "shapiro1965": {
        "citation": "Shapiro, S. S., & Wilk, M. B. (1965). An analysis of variance test for normality (complete samples). Biometrika, 52(3–4), 591–611.",
        "doi": "10.1093/biomet/52.3-4.591",
    },
    "welch1947": {
        "citation": "Welch, B. L. (1947). The generalization of Student's problem when several different population variances are involved. Biometrika, 34(1–2), 28–35.",
        "doi": "10.1093/biomet/34.1-2.28",
    },
    "student1908": {
        "citation": "Student (1908). The probable error of a mean. Biometrika, 6(1), 1–25.",
        "doi": "10.1093/biomet/6.1.1",
    },
    "mann1947": {
        "citation": "Mann, H. B., & Whitney, D. R. (1947). On a test of whether one of two random variables is stochastically larger than the other. Annals of Mathematical Statistics, 18(1), 50–60.",
        "doi": "10.1214/aoms/1177730491",
    },
    "wilcoxon1945": {
        "citation": "Wilcoxon, F. (1945). Individual comparisons by ranking methods. Biometrics Bulletin, 1(6), 80–83.",
        "doi": "10.2307/3001968",
    },
    "cohen1988": {
        "citation": "Cohen, J. (1988). Statistical Power Analysis for the Behavioral Sciences (2nd ed.). Lawrence Erlbaum Associates.",
        "doi": None,
    },
    "cureton1956": {
        "citation": "Cureton, E. E. (1956). Rank-biserial correlation. Psychometrika, 21(3), 287–290.",
        "doi": "10.1007/BF02289138",
    },
    "holm1979": {
        "citation": "Holm, S. (1979). A simple sequentially rejective multiple test procedure. Scandinavian Journal of Statistics, 6(2), 65–70.",
        "doi": "10.2307/4615733",
    },
    "efron1979": {
        "citation": "Efron, B. (1979). Bootstrap methods: Another look at the jackknife. Annals of Statistics, 7(1), 1–26.",
        "doi": "10.1214/aos/1176344552",
    },
    "cumming2001": {
        "citation": "Cumming, G., & Finch, S. (2001). A primer on the understanding, use, and calculation of confidence intervals that are based on central and noncentral distributions. Educational and Psychological Measurement, 61(4), 532–574.",
        "doi": "10.1177/0013164401614002",
    },
    "hedges1985": {
        "citation": "Hedges, L. V., & Olkin, I. (1985). Statistical Methods for Meta-Analysis. Academic Press.",
        "doi": None,
    },
    "woebbecke1995": {
        "citation": "Woebbecke, D. M., Meyer, G. E., Von Bargen, K., & Mortensen, D. A. (1995). Color indices for weed identification under various soil, residue, and lighting conditions. Transactions of the ASAE, 38(1), 259–269.",
        "doi": "10.13031/2013.27838",
    },
    "meyer2008": {
        "citation": "Meyer, G. E., & Neto, J. C. (2008). Verification of color vegetation indices for automated crop imaging applications. Computers and Electronics in Agriculture, 63(2), 282–293.",
        "doi": "10.1016/j.compag.2008.03.009",
    },
    "kirillov2023": {
        "citation": "Kirillov, A., Mintun, E., Ravi, N., Mao, H., Rolland, C., Gustafson, L., Xiao, T., Whitehead, S., Berg, A. C., Lo, W.-Y., Dollár, P., & Girshick, R. (2023). Segment Anything. arXiv:2304.02643.",
        "doi": "10.48550/arXiv.2304.02643",
    },
    "xie2021": {
        "citation": "Xie, E., Wang, W., Yu, Z., Anandkumar, A., Alvarez, J. M., & Luo, P. (2021). SegFormer: Simple and efficient design for semantic segmentation with transformers. Advances in Neural Information Processing Systems, 34. arXiv:2105.15203.",
        "doi": "10.48550/arXiv.2105.15203",
    },
    "reinecke2008": {
        "citation": "Reinecke, K., Yeh, T., Miratrix, L., Mardiko, R., Zhao, Y., Liu, J., & Gajos, K. Z. (2013). Predicting users' first impressions of website aesthetics with a quantification of perceived visual complexity and colorfulness. Proceedings of CHI '13, 2049–2058.",
        "doi": "10.1145/2470654.2481281",
    },
}

GROUPS: Dict[str, str] = {
    "quality": "데이터 품질",
    "ivt": "응시·도약 (I-VT)",
    "aoi": "관심영역 (AOI)",
    "transition": "AOI 전이·시선 엔트로피",
    "timeseries": "시계열 역학 (K·시간창)",
    "spatial": "공간 분산·스캔패스",
    "scene": "장면 요소 · 시선 매칭",
    "statistics": "통계 검정",
    "figures": "출판용 그림",
}


def _record(
    key: str,
    label: str,
    group: str,
    unit: str,
    boundary: str,
    *,
    kind: str = "derived",
    formula: Optional[str] = None,
    reference: Optional[str] = None,
    note: Optional[str] = None,
) -> tuple[str, Dict[str, Any]]:
    return key, {
        "key": key,
        "label": label,
        "group": group,
        "group_label": GROUPS[group],
        "unit": unit,
        "kind": kind,
        "formula": formula,
        "reference": reference,
        "boundary": boundary,
        "note": note,
    }


METHODOLOGY: Dict[str, Dict[str, Any]] = dict(
    [
        # ------------------------------------------------------------ quality
        _record(
            "valid_ratio",
            "유효 시선 비율",
            "quality",
            "0–1",
            "유효성 열의 약속(0=유효 / 0–4 척도)을 자동 판별합니다. 유효성 열이 없으면 모든 행을 유효로 간주하므로 이 값은 1이 되며, 그것이 데이터가 깨끗하다는 뜻은 아닙니다.",
            formula="n(valid = True) / n(samples)",
            note="QC",
        ),
        _record(
            "missing_ratio",
            "결측 좌표 비율",
            "quality",
            "0–1",
            "좌표가 비어 있는 행의 비율입니다. 결측이 곧 제외된 시선은 아니며, 짧은 공백은 보간되고 긴 공백은 구간을 나눕니다.",
            formula="n(gaze_x 또는 gaze_y 결측) / n(samples)",
            note="QC",
        ),
        _record(
            "sample_rate_hz",
            "추정 샘플링 주기",
            "quality",
            "Hz",
            "파일의 타임스탬프 간격 중앙값에서 추정한 값이며 장비 사양값이 아닙니다. 행이 불규칙하거나 병합된 파일이면 실제 주기와 다를 수 있습니다.",
            formula="1000 / median(Δt), Δt = t[i] − t[i−1] (ms)",
            note="QC",
        ),
        _record(
            "rgb_excluded_ratio",
            "RGB 제외 비율",
            "quality",
            "0–1",
            "자극 픽셀 색을 읽어 제외한 비율입니다. 프레임 샘플링 간격과 색 허용 오차에 따라 달라지므로 두 파라미터를 보고서에 함께 적습니다. 동영상은 버킷당 한 프레임만 읽습니다.",
            formula="n(sample이 제외색 위) / n(samples)",
            note="정지 이미지·동영상 자극",
        ),
        # ---------------------------------------------------------------- ivt
        _record(
            "fixation_count",
            "응시 횟수",
            "ivt",
            "count",
            "I-VT 임계값(기본 30 °/s)과 최소 응시시간(기본 60 ms)에 따라 달라집니다. 설정이 다른 연구의 횟수와 직접 비교하지 않습니다.",
            formula="fixation으로 분류된 구간 수",
            reference="salvucci2000",
        ),
        _record(
            "fixation_duration_ms",
            "응시 시간",
            "ivt",
            "ms",
            "구간의 첫 샘플과 끝 샘플 시각의 차이입니다. 샘플 하나짜리 구간은 0 ms로 남으며, 실제 응시 지속시간은 그보다 약간 깁니다.",
            formula="end_ms − start_ms (first/last sample of the segment)",
            reference="salvucci2000",
        ),
        _record(
            "fixation_rate_per_s",
            "초당 응시 빈도",
            "ivt",
            "1/s",
            "분석에 포함된 구간 길이 합으로 나눈 값입니다. 시선이 없는 공백이 많으면 값이 올라갑니다.",
            formula="fixation_count / Σ(segment duration, s)",
            reference="salvucci2000",
        ),
        _record(
            "saccade_amplitude_deg",
            "도약 진폭",
            "ivt",
            "degree",
            "화면 폭(mm)·시청거리(mm)·해상도로 추정한 px/deg를 사용합니다. 실제 시선–화면 거리가 설정과 다르면 각도도 비례해 달라집니다.",
            formula="‖centroid(first 3 samples) − centroid(last 3 samples)‖ / px_per_deg",
            reference="salvucci2000",
        ),
        _record(
            "saccade_velocity_deg_s",
            "도약 속도",
            "ivt",
            "degree/s",
            "샘플 간 이동거리를 Δt로 나눈 값입니다. 샘플링 주기가 낮으면 짧은 도약의 최고 속도를 과소평가합니다.",
            formula="mean / max(‖Δp‖ / Δt) / px_per_deg",
            reference="salvucci2000",
        ),
        _record(
            "px_per_deg",
            "화소–시각도 환산",
            "ivt",
            "px/degree",
            "기본값 1920 px · 530 mm · 650 mm는 가정치입니다. 알려진 화면 크기와 시청거리를 설정에 넣어야 각도 지표를 신뢰할 수 있습니다.",
            formula="screen_width_px / (2·atan(screen_width_mm / 2 / viewing_distance_mm) · 180/π)",
            reference="duchowski2017",
        ),
        _record(
            "ivt_agreement",
            "내보내기 이벤트 일치율",
            "ivt",
            "0–1",
            "파일의 Eye movement type과 GAZERA 자체 분류가 같은 샘플의 비율입니다. 어느 쪽이 옳다는 뜻이 아니며, 불일치는 임계값·최소시간 설정 차이를 보여 줍니다.",
            formula="일치 샘플 / 비교 가능한 샘플",
            reference="salvucci2000",
        ),
        # ---------------------------------------------------------------- aoi
        _record(
            "aoi_dwell_ms",
            "AOI 체류시간",
            "aoi",
            "ms",
            "응시 구간의 중심점이 AOI 사각형에 들어간 시간의 합입니다. AOI가 겹치면 한 응시가 둘 이상 영역에 계수되어 합이 100%를 넘을 수 있습니다.",
            formula="Σ fixation.duration_ms where centroid ∈ AOI",
            reference="holmqvist2011",
        ),
        _record(
            "aoi_dwell_ratio",
            "AOI 체류 비율",
            "aoi",
            "0–1",
            "recording의 전체 응시시간 대비 비율이며, 자극 노출시간 대비가 아닙니다. AOI 밖 응시가 많으면 모든 비율이 작아집니다.",
            formula="AOI dwell_ms / Σ fixation.duration_ms (recording)",
            reference="holmqvist2011",
        ),
        _record(
            "aoi_visits",
            "AOI 방문 횟수",
            "aoi",
            "count",
            "중심점이 AOI에 들어간 응시의 수입니다. 샘플 기반 계산에서는 최소 방문시간(기본 40 ms)을 넘는 연속 구간만 한 번으로 셉니다.",
            formula="count(fixations whose centroid ∈ AOI)",
            reference="holmqvist2011",
        ),
        _record(
            "ttff_ms",
            "최초 응시까지 시간 (TTFF)",
            "aoi",
            "ms",
            "recording의 첫 샘플 시각 기준입니다. 자극 제시 시점이 recording 시작과 다르면 stimulus offset으로 맞춰야 합니다.",
            formula="min(fixation.start_ms ∈ AOI) − recording start_ms",
            reference="holmqvist2011",
        ),
        # --------------------------------------------------------- transition
        _record(
            "aoi_transition_count",
            "AOI 전이 횟수",
            "transition",
            "count",
            "연속한 두 응시가 서로 다른 AOI에 있을 때만 셉니다. AOI 밖 응시는 전이를 끊으며, 자기 전이(A→A)는 세지 않습니다.",
            formula="count(consecutive fixations i, i+1 with AOI[i] ≠ AOI[i+1], both inside AOIs)",
            reference="krejtz2014",
        ),
        _record(
            "transition_probability",
            "AOI 전이확률",
            "transition",
            "0–1",
            "행(from AOI)의 전이 수로 나눈 값입니다. 전이가 5회 미만인 행은 0이나 1로 과장되므로 탐색적으로만 읽습니다.",
            formula="P(i→j) = n(i→j) / Σ_j n(i→j)",
            reference="krejtz2014",
        ),
        _record(
            "stationary_entropy_bits",
            "정지 시선 엔트로피",
            "transition",
            "bits",
            "AOI 구성(개수·크기)에 의존합니다. AOI 집합이 다른 분석과 값을 직접 비교하지 않습니다. 방문한 AOI가 하나뿐이면 0입니다.",
            formula="H_s = −Σ π_i log2 π_i, π_i = AOI i 응시 수 / AOI 안 응시 수",
            reference="krejtz2014",
        ),
        _record(
            "transition_entropy_bits",
            "전이 시선 엔트로피",
            "transition",
            "bits",
            "전이 수가 적으면 과소평가됩니다. 정규화 값은 정의된 AOI 수 k로 나눈 참고치이며(k ≤ 1이면 0), 서로 다른 AOI 설계의 비교에는 이 값을 씁니다.",
            formula="H_t = Σ π_i · (−Σ_j p_ij log2 p_ij)",
            reference="krejtz2014",
        ),
        # ------------------------------------------------------------ timeseries
        _record(
            "coefficient_k",
            "K-계수 (Ambient/Focal)",
            "timeseries",
            "SD units",
            "K > 0은 Focal(긴 응시 뒤 짧은 도약), K < 0은 Ambient(짧은 응시 뒤 긴 도약)으로 읽는 해석 지표입니다. z-score는 recording 안에서 계산하므로 참가자 간 절대 응시시간 차이는 사라지지만, I-VT 임계값·최소 응시시간이 다르면 K도 달라집니다. 고정–도약 쌍이 3개 미만이거나 분산이 0이면 NaN입니다. 한 recording 전체에서 평균 K는 z-score의 합이 0이므로 구조적으로 0에 가까워, 평균보다 Focal 비율과 시간창별 추이로 읽습니다.",
            formula="K_i = z(d_i) − z(a_i+1), z는 recording 내 z-score(표본 SD)",
            reference="krejtz2016",
            note="Krejtz et al., 2016",
        ),
        _record(
            "focal_ratio",
            "Focal 비율",
            "timeseries",
            "0–1",
            "K가 정의된 쌍 중 K > 0의 비율입니다. 쌍이 적으면 0이나 1로 튀므로 탐색적으로만 읽고, K 평균과 함께 봅니다.",
            formula="n(K > 0) / n(K 정의됨)",
            reference="krejtz2016",
            note="Krejtz et al., 2016",
        ),
        _record(
            "time_bin",
            "시간창 지표 (Time-Bin)",
            "timeseries",
            "ms · degree · mm",
            "recording 시작 기준으로 나눈 구간별 값입니다. 구간이 짧으면 응시·도약 수가 적어 평균이 불안정하고, 마지막 구간은 기록 길이에 따라 비어 있을 수 있습니다. 고정 지속시간·도약 진폭·K는 구간에서 시작한 구간으로 배정합니다.",
            formula="bin = [edge_k, edge_k+1) · fixation_mean_ms · saccade_amplitude_deg · K mean · AOI dwell ratio",
            reference="krejtz2016",
            note="0–2 s · 2–5 s · 5–10 s 또는 균등 N구간",
        ),
        _record(
            "pupil_delta_mm",
            "기준선 보정 동공 변화 (Δpupil)",
            "timeseries",
            "mm",
            "구간 평균 동공 지름에서 기준선(기본 첫 500 ms, 없으면 첫 구간) 평균을 뺀 값입니다. 조도·거리·깜빡임의 영향을 통제하지 않으므로 인지 부하의 증거가 아니라 추이로만 읽습니다. 동공 열이 없으면 NaN입니다.",
            formula="Δpupil = mean(pupil in bin) − mean(pupil in baseline)",
            reference="holmqvist2011",
            note="동공 지름(mm) · 유효 샘플만",
        ),
        # --------------------------------------------------------------- spatial
        _record(
            "bcea",
            "시선 분산 타원 면적 (BCEA)",
            "spatial",
            "px² · deg²",
            "고정 중심점의 분산이 정규분포라고 가정한 타원 면적입니다. 응시 수가 적거나 한 점에 몰리면 과소·과대평가되고, 68%(1σ)와 95%(2σ) 중 어느 수준인지 항상 함께 읽어야 합니다. deg²는 px/deg 추정치에 비례해 달라집니다.",
            formula="BCEA = 2πkσ_xσ_y√(1−ρ²), k = −ln(1−P), P = 0.68 · 0.95",
            reference="steinman1965",
            note="Timberlake et al., 2005 병기",
        ),
        _record(
            "nni",
            "최근접 이웃 비율 (NNI)",
            "spatial",
            "ratio",
            "고정 점 분포가 군집인지(R < 1), 무작위인지(≈1), 균등한지(> 1)를 화면 전체를 기준 영역으로 계산합니다. 기준 영역을 바꾸면 값이 달라지고, 테두리에 가까운 응시가 많으면 군집 쪽으로 치우치므로 Donnelly 보정값을 함께 봅니다.",
            formula="R = d̄_obs / d̄_exp, d̄_exp = 0.5√(A/n)",
            reference="clark1954",
            note="Di Nocera et al., 2007 응용 · 테두리 보정 병기",
        ),
        _record(
            "scanpath_similarity",
            "스캔패스 문자열 유사도",
            "spatial",
            "0–1",
            "AOI 방문 문자열 두 개의 정규화 편집거리입니다. 응시가 적으면 짧은 문자열이 우연히 일치해 값이 높아지므로 탐색적으로만 읽습니다. 연속 동일 AOI를 축약하면 방문 순서를, 축약하지 않으면 머문 시간 비중까지 반영합니다.",
            kind="exploratory",
            formula="similarity = 1 − Levenshtein(a, b) / max(|a|, |b|)",
            reference="cristino2010",
            note="Cristino et al., 2010 / ScanMatch 계열",
        ),
        _record(
            "inter_subject_consistency",
            "피험자 간 스캔패스 일치도",
            "spatial",
            "0–1",
            "같은 조건 recording 사이의 모든 쌍 유사도 평균입니다. 쌍 수가 적으면(recording 2–3개) 평균 하나가 전체를 대표하므로, 값보다 쌍 수와 함께 읽습니다.",
            kind="exploratory",
            formula="mean over pairs (i<j) of scanpath_similarity(seq_i, seq_j)",
            reference="cristino2010",
            note="조건 내 비교",
        ),
        # --------------------------------------------------------------- scene
        _record(
            "scene_segmentation_rule",
            "장면 요소 분할 (규칙 기반)",
            "scene",
            "class map",
            "딥러닝 시맨틱 분할이 아니라 색채·위치 규칙(ExG 과잉녹색 지수, 상단 45%·청색·명도, 무채색 포화도, 난색 R−B)으로 픽셀을 6개 클래스(vegetation·sky·water·built·earth·unclassified)에 배정하는 휴리스틱입니다. 색조명·필터·특이 팔레트에서 오분류되며, 나무와 관목이나 창문과 벽을 구별하지 못합니다. 탐색적 1차 분할로만 읽고, 자체 마스크가 있으면 외부 마스크로 대체하세요.",
            kind="exploratory",
            formula="ExG = 2G − R − B ≥ 20 & G ≥ 45 & G ≥ B → vegetation · 상단 45% & B−R ≥ 10 & B ≥ G & R+G+B ≥ 330 → sky · 하단 & B−R ≥ 12 & B ≥ G−5 → water · max−min ≤ 30 & 165 ≤ R+G+B ≤ 720 → built · R−B ≥ 20 & R ≥ G−5 → earth · 그 외 unclassified",
            reference="woebbecke1995",
            note="ExG · Meyer & Neto 2008 병기",
        ),
        _record(
            "external_scene_mask",
            "외부 장면 마스크",
            "scene",
            "class map",
            "연구자가 직접 만든(SAM·SegFormer·수작업 등) 분할 마스크를 그대로 받습니다. GAZERA는 마스크의 품질을 검증하지 않으며, 클래스 순서(vegetation·sky·water·built·earth·unclassified)는 마스크 파일의 약속을 따릅니다. 다른 해상도의 마스크는 최근접 이웃으로 장면 크기에 맞춥니다.",
            kind="derived",
            formula="PNG(회색조 = 클래스 인덱스 또는 클래스 색상 최근접) · JSON {'classes': [...], 'mask': [[...]]}",
            reference="kirillov2023",
            note="SegFormer(xie2021) 등 외부 마스크 연동",
        ),
        _record(
            "gaze_scene_match",
            "시선–장면 요소 매칭",
            "scene",
            "ms · % · count",
            "응시 구간의 중심점과 유효 원시 샘플을 마스크 클래스에 매핑해 요소별 면적 비율(area_pct), 체류 시간·비율(dwell_pct), 응시 횟수, 평균 응시 지속시간, 평균 동공(mm), 평균 K-계수, 원시 샘플 비율(sample_pct)을 냅니다. 마스크 품질과 분류 규칙의 오류를 그대로 물려받으며, 화면 밖 좌표는 unclassified로, unclassified도 체류 비율의 분모에 포함됩니다. K-계수는 recording 내 표준점수라 짝이 3개 미만이면 NaN입니다.",
            kind="derived",
            formula="ix = floor(x / screen_w · mask_w), iy = floor(y / screen_h · mask_h) → class · dwell_pct = 100 · dwell_ms / Σ fixation.duration_ms",
            reference="holmqvist2011",
            note="fixation 중심점 · 유효 원시 샘플",
        ),
        _record(
            "attention_index",
            "주의 집중 지수 (attention_index)",
            "scene",
            "ratio",
            "면적 비율 대비 체류 비율, 즉 dwell_pct / area_pct입니다. 1보다 크면 면적보다 시선이 더 몰렸고(<1 비집중), 1이면 면적에 비례했습니다. 마스크 경계와 크기에 의존하므로 작은 클래스는 값이 크게 튀고 큰 클래스는 희석됩니다. 선호·주의의 확정적 증거가 아니라 탐색 지표이며, 항상 dwell_pct·면적과 함께 읽습니다.",
            kind="exploratory",
            formula="attention_index = dwell_pct / area_pct  (>1 집중 · <1 비집중)",
            reference="reinecke2008",
            note="면적 대비 체류 비율",
        ),
        # --------------------------------------------------------- statistics
        _record(
            "shapiro_wilk",
            "정규성 검정 (Shapiro–Wilk)",
            "statistics",
            "W, p",
            "n ≥ 3에서만 계산합니다. n < 8이면 검정력이 낮아 정규로 판정하지 않는 보수적 규칙을 씁니다. 따라서 작은 표본은 자동으로 순위 검정으로 갑니다.",
            formula="scipy.stats.shapiro(values)",
            reference="shapiro1965",
        ),
        _record(
            "welch_t",
            "Welch 독립표본 t-test",
            "statistics",
            "t, df, p",
            "서로 다른 참가자의 두 조건에 씁니다. 같은 참가자의 반복 측정이면 대응표본 t 또는 Wilcoxon을 쓰세요. 등분산을 가정하지 않습니다.",
            formula="t = (x̄a − x̄b) / √(s²a/na + s²b/nb)",
            reference="welch1947",
        ),
        _record(
            "paired_t",
            "대응표본 t-test",
            "statistics",
            "t, df = n−1",
            "같은 참가자가 두 조건에 모두 있어 짝이 완성될 때만 계산합니다. 짝이 3개 미만이면 실행하지 않습니다.",
            formula="t = mean(d) / (SD(d)/√n), d = a − b",
            reference="student1908",
        ),
        _record(
            "mann_whitney",
            "Mann–Whitney U",
            "statistics",
            "U, p",
            "독립표본의 순위 검정입니다. 정규성 가정이 서지 않을 때 쓰지만, 분포 모양이 다르면 '중앙값 차이'로 곧바로 읽지 마세요.",
            formula="two-sided U with tie correction",
            reference="mann1947",
        ),
        _record(
            "wilcoxon",
            "Wilcoxon 부호순위 검정",
            "statistics",
            "W, p",
            "대응표본의 순위 검정입니다. 차이가 모두 0이면 p = 1로 보고하며, 0 차이는 순위에서 제외합니다.",
            formula="two-sided signed-rank W (zero differences dropped)",
            reference="wilcoxon1945",
        ),
        _record(
            "cohens_d",
            "효과크기 (Cohen's d)",
            "statistics",
            "SD units",
            "0.2 / 0.5 / 0.8은 관례적 해석일 뿐 분야·설계에 따라 다릅니다. 표본이 작으면 d 자체가 크게 흔들립니다.",
            formula="d = (x̄a − x̄b) / s_pooled, s_pooled = √(((na−1)s²a + (nb−1)s²b)/(na+nb−2))",
            reference="cohen1988",
        ),
        _record(
            "cohens_dz",
            "대응 효과크기 (Cohen's dz)",
            "statistics",
            "SD units",
            "대응 차이의 표준편차로 나눈 값입니다. 독립표본 d와 같은 축으로 비교하지 않습니다.",
            formula="d_z = mean(a − b) / SD(a − b)",
            reference="cohen1988",
        ),
        _record(
            "rank_biserial",
            "순위-이분 상관 (rank-biserial r)",
            "statistics",
            "−1…1",
            "Mann–Whitney U에서 유도한 효과크기입니다. 부호는 방향, 크기는 순위 분포의 분리 정도를 나타냅니다.",
            formula="r = 2U/(na·nb) − 1",
            reference="cureton1956",
        ),
        _record(
            "holm_bonferroni",
            "Holm–Bonferroni 보정",
            "statistics",
            "adjusted p",
            "여러 지표를 동시에 검정할 때 1종 오류를 줄이는 보정입니다. 보정 후 p를 '진짜 p'로 읽지 말고, 사전에 정한 α와 비교하세요.",
            formula="p_adj(i) = min(1, max_{j≤i} (m−j+1)·p_(j)), p_(1) ≤ … ≤ p_(m)",
            reference="holm1979",
        ),
        _record(
            "holm_bonferroni_p_adj",
            "Holm 보정 p (p_adj)와 검정군 크기",
            "statistics",
            "p",
            "비교표 한 장에 들어 있는 모든 지표가 하나의 검정군입니다. `family_size`가 그 개수(m)이며, m에는 p가 계산된 행만 셉니다. 지표를 나중에 추가하거나 빼면 m이 바뀌어 같은 p도 다른 p_adj가 되므로, 보고서에는 m을 함께 적어야 비교가 성립합니다.",
            formula="m = Σ(p가 계산된 지표), p_adj(i) = min(1, max_{j≤i}(m−j+1)·p_(j)), reject = p_adj < α",
            reference="holm1979",
            note="다중 AOI·다중 지표 비교",
        ),
        _record(
            "mean_diff_ci",
            "평균 차이의 95% 신뢰구간",
            "statistics",
            "지표 단위",
            "두 조건 평균 차의 구간입니다. 모수 검정은 Welch–Satterthwaite 자유도의 t 구간, 순위 검정은 백분위 부트스트랩 구간을 쓰며 어느 방법인지 `mean_diff_ci_method`에 적습니다. 구간이 0을 포함하면 '차이가 없다'가 아니라 '이 표본으로는 방향을 정할 수 없다'로 읽습니다.",
            kind="exploratory",
            formula="Δ ± t(0.975, df_W)·SE, SE = √(s²a/na + s²b/nb) · 또는 percentile bootstrap",
            reference="cumming2001",
            note="student1908 · efron1979 병기",
        ),
        _record(
            "effect_size_ci",
            "효과크기의 95% 신뢰구간",
            "statistics",
            "SD units · r",
            "효과크기 자체도 표본에 따라 흔들리므로 구간을 함께 보고합니다. Cohen's d는 Hedges & Olkin(1985) 대표본 표준오차로, rank-biserial r과 대응 dz는 백분위 부트스트랩(B=2000, seed=5020)으로 구간을 냅니다. 순위 효과크기는 모든 쌍이 같은 방향으로 움직이면 ±1에 붙어 구간이 0 폭이 될 수 있습니다.",
            kind="exploratory",
            formula="SE(d) = √((na+nb)/(na·nb) + d²/(2(na+nb))), CI = d ± z·SE · 또는 percentile bootstrap",
            reference="hedges1985",
            note="cohen1988 · efron1979 병기",
        ),
        _record(
            "bootstrap_ci",
            "백분위 부트스트랩 구간",
            "statistics",
            "statistic unit",
            "표본을 복원추출해 통계량 분포를 근사하는 구간입니다. 시드는 고정(기본 5020)이라 같은 파일이면 같은 구간이 나오고, 시드와 반복 수가 결과에 함께 적힙니다. 백분위 방식은 편향 보정(BCa)을 하지 않으므로 작은 표본에서 꼬리를 과소평가합니다.",
            kind="exploratory",
            formula="B회 복원추출 → 통계량 백분위 [α/2, 1−α/2]",
            reference="efron1979",
            note="B=2000 · seed 고정",
        ),
        _record(
            "p_value",
            "p-value와 유의수준",
            "statistics",
            "p",
            "p는 귀무가설 아래에서 관측만큼 극단적인 값이 나올 확률입니다. 효과의 크기·재현성을 말하지 않습니다. 표본이 작은 비교의 p는 탐색적으로만 읽습니다.",
            kind="exploratory",
            formula="α = 0.05 (사전 지정), Holm 보정 병행",
            reference="cohen1988",
        ),
        # ------------------------------------------------------------ figures
        _record(
            "heatmap_bcea_figure",
            "히트맵 + BCEA 그림",
            "figures",
            "SVG · PNG",
            "유효 시선 표본을 가우시안 커널로 매끄럽게 만든 밀도 그림 위에 68%·95% BCEA 타원을 겹칩니다. 색 스케일은 그 recording 자체의 최댓값에 상대적이므로 두 그림을 밝기로 직접 비교하지 말고 패턴을 비교합니다. SVG 안의 히트 레이어는 래스터로 삽입되고, 타원·AOI 상자·축·글자는 벡터로 남습니다.",
            formula="2D histogram(σ=5 bin) → 상대 색 스케일 + 타원(공분산 고유값)",
            reference="steinman1965",
            note="600 dpi PNG · SVG vector text",
        ),
        _record(
            "scanpath_figure",
            "스캔패스 그림",
            "figures",
            "SVG · PNG",
            "한 recording의 응시 열을 번호와 크기로, 도약을 선으로, AOI 경계를 상자로 그린 그림입니다. 응시 수가 많으면 앞의 일부만 번호를 붙입니다. I-VT 임계값이 그림의 순서 자체를 바꾸므로 캡션에 설정을 함께 적어야 합니다.",
            kind="exploratory",
            formula="fixation centers + saccade polyline + AOI rectangles",
            reference="salvucci2000",
            note="번호는 최대 15개",
        ),
        _record(
            "figure_export",
            "그림 내보내기",
            "figures",
            "file",
            "matplotlib(Agg)로 그려 SVG·PNG·PDF를 냅니다. PNG 기본값은 600 dpi이고, SVG는 글자를 텍스트로 남겨 출판사 편집이 가능합니다. 그림에 찍히는 수치는 표·JSON과 같은 계산에서 나오므로 서로 어긋나지 않습니다.",
            formula="fig.savefig(svg, metadata Date=None) · fig.savefig(png, dpi=600) · fig.savefig(pdf)",
            note="matplotlib는 선택 의존성 · --plot-format svg,png,pdf",
        ),
        _record(
            "figure_pdf_export",
            "PDF 벡터 그림 내보내기",
            "figures",
            "file",
            "matplotlib의 PDF 백엔드로 벡터 PDF를 만듭니다. 글자·축·타원·AOI 상자는 벡터로 남고, 히트맵·장면 레이어처럼 픽셀 데이터인 층은 래스터 이미지로 PDF 안에 들어갑니다. PDF 메타데이터의 생성 시각은 지워 재현 가능하게 합니다.",
            kind="derived",
            formula="fig.savefig(pdf, metadata={'CreationDate': None, 'Creator': None})",
            note="--plot-format svg,png,pdf",
        ),
        _record(
            "scene_gaze_figure",
            "장면–시선 매칭 그림",
            "figures",
            "SVG · PNG · PDF",
            "장면 분할 마스크(원본 이미지가 있으면 반투명 합성) 위에 응시 점을 크기(지속시간)와 함께 그리고, 요소별 area_pct와 dwell_pct를 나란히 비교하는 막대를 그립니다. 규칙 기반 마스크(또는 외부 마스크)의 오류와 장면–시선 매칭의 경계를 그대로 물려받습니다.",
            kind="exploratory",
            formula="mask overlay + fixation markers(size ∝ duration) + bars(area_pct vs dwell_pct)",
            reference="woebbecke1995",
            note="--plot-lang ko|en · SVG/PNG/PDF",
        ),
    ]
)


def definition(key: str) -> Optional[Dict[str, Any]]:
    """One metric record (a copy), or ``None``."""
    record = METHODOLOGY.get(key)
    return dict(record) if record else None


def definitions(groups: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """All metric records in declaration order, optionally for some groups."""
    wanted = set(groups) if groups else None
    return [dict(rec) for rec in METHODOLOGY.values() if not wanted or rec["group"] in wanted]


def format_reference(key: Optional[str]) -> Optional[str]:
    """'Citation. doi:…' for a reference key."""
    if not key:
        return None
    ref = REFERENCES.get(key)
    if not ref:
        return None
    text = ref["citation"]
    if ref.get("doi"):
        text = f"{text} doi:{ref['doi']}"
    return text


def records_for_table() -> List[Dict[str, Any]]:
    """Flat rows for the Excel ``Methodology`` sheet and the Markdown table."""
    rows: List[Dict[str, Any]] = []
    for rec in definitions():
        rows.append(
            {
                "id": rec["key"],
                "group": rec["group"],
                "group_label": rec["group_label"],
                "metric": rec["label"],
                "unit": rec["unit"],
                "boundary": rec["kind"],
                "formula": rec["formula"],
                "notes": rec["note"],
                "boundary_text": rec["boundary"],
                "reference": format_reference(rec["reference"]),
            }
        )
    return rows


def methodology_bundle(version: str = SCHEMA_VERSION) -> Dict[str, Any]:
    """The JSON ``methodology`` block: boundaries, references, definitions."""
    return {
        "schema_version": version,
        "license": "MIT License · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University",
        "affiliation": (
            "GAZERA is an independent open-source project. It is not affiliated with, "
            "endorsed by, or sponsored by Tobii AB."
        ),
        "boundaries": BOUNDARIES,
        "groups": GROUPS,
        "references": REFERENCES,
        "definitions": definitions(),
    }


__all__ = [
    "BOUNDARIES",
    "GROUPS",
    "METHODOLOGY",
    "REFERENCES",
    "SCHEMA_VERSION",
    "definition",
    "definitions",
    "format_reference",
    "methodology_bundle",
    "records_for_table",
]
