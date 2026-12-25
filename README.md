# GAZERA

**Intelligent Eye-Tracking Data Analytics** · *From Gaze Data to Visual Intelligence.*
Import · Analyze · Visualize · Interpret

Clean-room, vendor-neutral, **MIT-licensed** research software by
**FEI · HEL Lab, Gyeongsang National University**.

- Web workbench (browser only, no install): <https://sunbear5020.github.io/gazera/>
- Workbench source in this repository: [`web/`](web/) — the same files the live site serves
- Python engine: this repository / this folder (`deploy/gazera/`)
- Version: **0.5.0 (GAZERA Core)**

> GAZERA is an independent open-source project developed by FEI · HEL Lab
> (Gyeongsang National University) under the MIT License. It is not affiliated
> with, endorsed by, or sponsored by Tobii AB. All product names and trademarks
> belong to their respective owners.

---

## 한국어

### 무엇인가

GAZERA는 **시선추적 장비에서 내보낸 표준 구분자 텍스트(CSV/TSV)를 읽어** 데이터
품질을 점검하고, 응시(Fixation)·도약(Saccade)·관심영역(AOI) 지표를 산출하고,
조건 간 통계 비교와 Excel·JSON·Markdown 보고서까지 만들어 주는 연구용
소프트웨어입니다. v0.2.0은 **AOI 전이행렬·시선 엔트로피**(Krejtz et al.,
2014)와 **지표 정의·근거·경계(Methodology & Boundaries)**를 더했고, v0.3.0은
**시계열 역학(Ambient vs Focal K-계수, 시간창 분석)**과 **공간 분산·스캔패스
(BCEA · NNI · 스캔패스 문자열 유사도)**를 더했고, v0.4.0은 논문에 바로
넣는 **출판용 그림(SVG·600 dpi PNG)**과 **평균차·효과크기 95% 신뢰구간**,
**Holm 다중비교 보정(`p_adj`)**을 더했습니다. **v0.5.0**은 **장면 요소 분할과
시선–요소 매칭**(규칙 기반 색채·위치 휴리스틱, 외부 마스크 연동), **PDF 벡터
그림·다국어(ko/en) 그림 캡션**, **웹 워크벤치 KR/EN 토글**을 더했습니다.
측정·장비 제어 프로그램이 아니라, **이미 측정된 자료를 연구 목적에 맞게 다시
분석하는 엔진**입니다.

### v0.5.0에서 달라진 것

| 항목 | 내용 |
| --- | --- |
| 장면 요소 분할 | `gazera_core/scene.py` — 자극 이미지 픽셀을 **vegetation · sky · water · built · earth · unclassified** 6개 클래스로 분류하는 **규칙 기반 색채·위치 휴리스틱**(ExG = 2G−R−B 등). 딥러닝 시맨틱 분할이 아님을 코드·문서·출처 레지스트리에 명시 |
| 외부 마스크 | PNG(회색조 클래스 인덱스/클래스 색상) 또는 JSON `{"classes": [...], "mask": [[...]]}`을 `--scene-mask`로 받아 자체 마스크(SAM·SegFormer 등)로 매칭하는 개방형 파이프라인 |
| 시선–요소 매칭 | 응시 중심점·유효 원시 샘플을 클래스 마스크에 매칭 — `area_pct` · `dwell_ms` · `dwell_pct` · `fixation_count` · `mean_fixation_ms` · `pupil_mm` · `mean_k` · `attention_index = dwell_pct / area_pct` · `samples/sample_pct` |
| 데모 장면 2종 | `urban_forest`(도시숲) · `urban_street`(도심 가로)를 코드로 결정론적 생성 — 이미지 파일 없어도 파이프라인·그림·웹 재현 |
| 출판용 그림 확장 | `--plot-format svg,png,pdf` **PDF 벡터 출력**, `--plot-lang ko|en` **다국어 그림 캡션·축·제목**, 신규 `scene_gaze` 그림(마스크 오버레이 + 응시 점/크기 + area_pct vs dwell_pct 막대) |
| 출처·스키마 | `provenance.py`에 `scene_segmentation_rule` · `external_scene_mask` · `gaze_scene_match` · `attention_index` · `figure_pdf_export` · `scene_gaze_figure` 등록(총 50지표·26참고문헌), `SCHEMA_VERSION`·`__version__`·pyproject·README·NOTICE **0.5.0** |
| Excel/JSON/Markdown | Excel `SceneElements` · `SceneByRecording` 신규 시트, JSON `schema_version 0.5.0` + `scene` 블록, Markdown 8장 **장면 요소 · 시선 매칭** |
| CLI | `--scene urban_forest|urban_street|<이미지>` · `--scene-mask FILE` · `--plot-lang ko|en` · `--plot-format svg,png,pdf` |
| API | `/api/health` features에 `scene_segmentation`·`external_scene_mask`·`gaze_scene_match`·`attention_index`·`figure_pdf_export`·`plot_lang`·`scene_gaze_figure`, `GET /api/scene`·`GET /api/scene/demo.png`, `/api/analyze`·`/api/export`의 `scene`·`scene_mask` 파일 업로드 |
| 웹 워크벤치 v0.5 | **상단 KR \| EN 토글**(localStorage `gazera.lang`, 기본 KR)과 **장면 요소 & 시선 매칭 패널**(데모 장면/업로드 이미지 → JS 동일 규칙 분할 → 원본/마스크/시선 오버레이 캔버스, 요소별 표·막대 차트, SVG/PNG 내려받기) |
| 설계 경계 | 분할은 휴리스틱이고 `attention_index`는 면적 대비 체류 비율(>1 집중 · <1 비집중)의 탐색 지표입니다. 마스크 품질에 전부 의존하며 생태적·의미적 장면 분류의 증거가 아닙니다 |

### v0.4.0에서 달라진 것

| 항목 | 내용 |
| --- | --- |
| 출판용 그림 | `gazera_core/figures.py` — **히트맵 + BCEA 68%/95% 타원**, **스캔패스(번호·도약 경로·AOI 상자)**, **시간창별 K·Δpupil 추이**를 **SVG + 600 dpi PNG**로 저장 (`--plots-dir`) |
| 신뢰구간 | 평균차는 Welch–Satterthwaite t 95% 구간(순위 검정은 백분위 부트스트랩), Cohen's d는 Hedges & Olkin 95% 구간 + 고정 시드 부트스트랩(B=2000, seed=5020) |
| 다중비교 | Holm–Bonferroni 보정 p를 `p_adj`로 고정하고 `family_size`(검정군 크기)·`reject_holm`을 표에 함께 기록 |
| Excel/JSON/Markdown | 통계 시트에 `p_adj`·CI 열, JSON `schema_version 0.4.0`(CI·family_size), Markdown 9장에 그림 목록 |
| CLI | `--plots-dir DIR --plot-format svg,png --plot-dpi 600 --plot-subject --plot-condition` |
| 웹 워크벤치 | 비교표에 **Δ [95% CI] · d [95% CI] · p · p_adj**, 차트·히트맵·스캔패스 패널에 **SVG / PNG 내려받기** 버튼, v0.4 표기 |
| 출처 | `holm_bonferroni_p_adj`·`mean_diff_ci`·`effect_size_ci`·`bootstrap_ci`·`heatmap_bcea_figure`·`scanpath_figure`·`figure_export` 7지표 + Holm 1979 · Efron 1979 · Cumming & Finch 2001 · Hedges & Olkin 1985 |

### v0.3.0에서 달라진 것

| 항목 | 내용 |
| --- | --- |
| K-계수 | `K_i = z(d_i) − z(a_i+1)` — recording 내 표준점수 차이로 Ambient(K<0)/Focal(K>0) 구분, Focal 비율과 시간창별 추이 |
| 시간창 분석 | 0–2 s·2–5 s·5–10 s 또는 균등 N구간별 응시 지속시간·도약 진폭·K·기준선 보정 동공 변화(`Δpupil_mm`)·AOI 체류 비율 |
| BCEA | 시선 분산 타원 면적 68%(1σ)·95%(2σ), `px²`·`deg²` — Steinman 1965 · Timberlake et al. 2005 |
| NNI | 최근접 이웃 비율(Clark–Evans)과 테두리 보정값, 군집/무작위/균등 판정 |
| 스캔패스 유사도 | AOI 방문 문자열의 정규화 편집거리(축약·비축약), 조건 내 피험자 간 일치도 |
| 내보내기 | Excel `TimeBins`·`TimeBins by recording`·`Coefficient K`·`SpatialScanpath`·`BCEA by recording`·`NNI by recording`·`Scanpath similarity` 시트, JSON `schema_version 0.3.0`, Markdown 보고서 6·7장 |
| 보고서 | Markdown 분석 보고서(`export_markdown`), JSON `schema_version 0.3.0`, Excel `Methodology` 시트 |
| 재현성 출처 | `gazera_core/provenance.py` — 모든 지표·통계의 수식·단위·참고문헌(DOI)·경계(`measured`/`derived`/`exploratory`) |
| 웹 워크벤치 | v0.3 UI — 시계열 역학·공간/스캔패스 패널, 지표 정의·참고문헌 현행화 |

### v0.2.0에서 달라진 것

| 항목 | 내용 |
| --- | --- |
| AOI 전이행렬 | 응시열에서 AOI 간 전이 횟수·확률 행렬 (자기 전이·AOI 밖 응시 제외) |
| 시선 엔트로피 | 정지 엔트로피 `H_s = −Σπ_i log2 π_i`, 전이 엔트로피 `H_t = Σπ_i·(−Σ_j p_ij log2 p_ij)` — bits 및 `log2(AOI 수)` 정규화 |
| 보고서 | Markdown 분석 보고서(`export_markdown`), JSON `schema_version 0.2.0`, Excel `Methodology` 시트 |
| 재현성 출처 | `gazera_core/provenance.py` — 모든 지표·통계의 수식·단위·참고문헌(DOI)·경계(`measured`/`derived`/`exploratory`) |
| 웹 워크벤치 | v0.2 UI, Markdown/JSON 다운로드, 지표 정의 패널, AOI 전이 요약·엔트로피 표 |

### 클린룸 · 라이선스 원칙 (최우선)

| 원칙 | 내용 |
| --- | --- |
| 라이선스 | MIT · `Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University` |
| 벤더 중립 | CSV/TSV만 읽습니다. SDK·DLL·전용 바이너리 포맷을 쓰지 않습니다. |
| 금지 항목 | 벤더 SDK/바이너리, 공식 샘플 파일 재배포, 로고·스크린샷·UI 카피, 비공개 포맷 역공학 코드 — **일체 없음** |
| 알고리즘 | I-VT(속도 임계값) 분류는 공개 문헌(Salvucci & Goldberg, 2000)을 근거로 자체 구현 |
| 데이터 | 데모·테스트 데이터는 100 % 자체 생성 합성 데이터. 실제 피험자 자료 없음 |
| 상표 | 제품명·상표는 각 소유자에게 있으며, GAZERA는 Tobii AB와 제휴·후원·보증 관계가 없습니다 |

컬럼명(`Recording timestamp`, `Gaze point X`, `Eye movement type` 등)은 **자동
매핑을 위한 패턴**으로만 사용합니다. 어떤 이름 구조든 수동 매핑으로 바꿀 수
있습니다.

### 설치

```bash
cd deploy/gazera
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3분 안에 실행

```bash
# 1) 합성 데모 데이터 생성 (도시숲 vs 도심 가로)
python -m gazera_core demo --out demo.tsv

# 2) 분석 → Excel(.xlsx 다중 시트) · JSON · CSV · Markdown
python -m gazera_core analyze demo.tsv --out results

# 2-1) 출판용 그림(SVG + 600 dpi PNG + PDF): 히트맵+BCEA · 스캔패스 · 시간창 추이
python -m gazera_core analyze demo.tsv --out results --plots-dir figures --plot-format svg,png,pdf

# 2-2) 장면 요소 분할 · 시선 매칭 (데모 장면 또는 이미지/외부 마스크)
python -m gazera_core analyze demo.tsv --out results --scene urban_forest --plots-dir figures --plot-lang en
python -m gazera_core analyze demo.tsv --out results --scene my_stimulus.png --scene-mask my_mask.png

# 3) 로컬 API
uvicorn api.server:app --reload --port 8000
#    http://127.0.0.1:8000/docs 에서 /api/analyze, /api/export 확인
```

웹 워크벤치는 설치 없이 <https://sunbear5020.github.io/gazera/> 에서 바로
쓸 수 있으며, 파일은 브라우저 안에서만 처리됩니다(외부 전송 없음).

### 웹 워크벤치 (이 저장소의 `web/`)

- **라이브**: <https://sunbear5020.github.io/gazera/>
- **이 저장소 안의 원본**: `web/index.html` · `web/styles.css` · `web/app.js`
  (라이브 사이트와 같은 파일입니다. 파이썬 엔진과 워크벤치를 한 저장소에서 함께 받습니다.)

로컬에서 띄우기 (파이썬만 있으면 됩니다):

```bash
cd web
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000 접속
```

`file://`로 `web/index.html`을 바로 열어도 대부분 동작하지만, 브라우저 정책상
로컬 서버로 여는 편이 안전합니다. 이 저장소의 `web/`을 GitHub Pages로 바로
공개하려면 Settings → Pages → Source를 `Deploy from a branch`, 브랜치 `main`,
폴더 `/web`으로 지정하면 됩니다.

### 파이프라인

```
CSV/TSV ──▶ loader ──▶ cleaner ──▶ ivt ──▶ metrics ──▶ stats ──▶ exporter
           인코딩·구분자   품질검사     I-VT     Fix/Sac/AOI   조건 비교   xlsx/json/md/csv
           헤더·컬럼 매핑   결측·유효율   분류      전이·엔트로피  검정        + provenance
```

| 모듈 | 역할 |
| --- | --- |
| `gazera_core/loader.py` | 인코딩(UTF-8/CP949/EUC-KR/UTF-16) · 구분자(`, \t ; \|`) · 머리말 자동 감지, 벤더 중립 컬럼 자동 매핑 + 수동 매핑 |
| `gazera_core/cleaner.py` | 행수·유효 시선 비율·추정 Hz·결측률·타임스탬프 단조성·화면 밖 좌표 품질 보고, 짧은 결측 보간 |
| `gazera_core/ivt.py` | 원시 좌표만 있을 때 I-VT로 Fixation/Saccade 자체 분류 (화면 기하 기반 px/deg 추정) |
| `gazera_core/metrics.py` | 응시 횟수·총/평균/중앙 시간, 도약 빈도·진폭·속도, AOI 체류시간·방문횟수·TTFF, AOI 전이행렬·정지/전이 엔트로피 |
| `gazera_core/timeseries.py` | K-계수(Ambient/Focal), 시간창(Time-Bin)별 응시·도약·K·Δpupil·AOI 체류 추이, Focal 비율 트렌드 |
| `gazera_core/scanpath.py` | BCEA(68%/95%, px²/deg²), NNI(Clark–Evans, 테두리 보정), 스캔패스 문자열 편집 유사도·피험자 간 일치도 |
| `gazera_core/stats.py` | 기술통계, 정규성(Shapiro-Wilk) 후 t-test/Mann-Whitney/Wilcoxon/ANOVA/Kruskal-Wallis, 효과크기, 평균차·효과크기 95% CI(해석적·부트스트랩), Holm 보정(`p_adj`) |
| `gazera_core/figures.py` | 출판용 그림 — 히트맵+BCEA, 스캔패스, 시간창 추이, 장면–시선 매칭을 SVG·600 dpi PNG·PDF로, ko/en 캡션 (matplotlib 선택 의존성) |
| `gazera_core/scene.py` | 장면 요소 분할(규칙 기반 색채·위치 휴리스틱 `rule_color_v1`) · 외부 마스크(PNG/JSON) · 데모 장면 · 시선–요소 매칭 · attention_index |
| `gazera_core/provenance.py` | 지표·통계의 수식·단위·참고문헌(DOI)·경계(`measured`/`derived`/`exploratory`) |
| `gazera_core/exporter.py` | Excel 다중 시트(+`Methodology`, `p_adj`·CI 열, `SceneElements`·`SceneByRecording`), CSV(UTF-8 BOM), JSON(`schema_version 0.5.0`, `scene` 블록), Markdown 보고서(그림 목록·장면 매칭) |
| `gazera_core/synthetic.py` | 100 % 합성 시선 데이터 생성기 (도시숲 vs 도심 가로, 정답 라벨 포함) |
| `gazera_core/stimulus.py` | 자극 이미지(정지)·동영상의 RGB 제외 필터 — 좌표별 픽셀 색을 읽어 특정 색 위의 시선을 제외 |
| `gazera_core/pipeline.py` | 위 전 과정을 하나로 묶는 `analyze()` / `analyze_file()` |
| `api/server.py` | `/api/health` · `/api/sample` · `/api/analyze` · `/api/export` · `/api/scene` · `/api/scene/demo.png` |
| `web/` | 설치 없이 쓰는 브라우저 워크벤치 (라이브 사이트와 같은 파일) |

### 컬럼 자동 매핑

자동 인식되는 표준 필드(대소문자·공백 무시):

- **시각**: `Recording timestamp`, `Timestamp`, `Device timestamp`, …
- **시선 좌표**: `Gaze point X/Y`, `Gaze point X (ADCS px)`, `Gaze x/y`, …
- **동공**: `Pupil diameter left/right`, `Pupil left/right`, `Pupil diameter`, …
- **유효성**: `Validity left/right`, `Validity`, `Gaze validity`
- **이벤트**: `Eye movement type`, `Event type`, `Gaze event duration`
- **응시점**: `Fixation point X/Y`
- **피험자/조건**: `Participant name`, `Recording name`, `Presented stimulus name`, `Condition`
- **AOI**: `AOI hit [영역이름]` (여러 개 자동 인식)

수동 매핑:

```python
import gazera_core as gz

data = gz.load_gaze(
    "my_export.tsv",
    mapping={"gaze_x": "X좌표", "gaze_y": "Y좌표", "timestamp": "시간(ms)",
             "subject": "피험자ID", "condition": "자극"},
)
result = gz.analyze(data)          # AnalysisConfig() 로 임계값·AOI 조정
result.sheets()                     # DataFrame 묶음
result.to_dict()                    # JSON 직렬화 가능한 보고서
```

### 분석 파라미터

| 파라미터 | 기본값 | 설명 |
| --- | --- | --- |
| `velocity_threshold_deg_s` | 30 | 이 값보다 느리면 응시, 빠르면 도약 |
| `min_fixation_ms` | 60 | 이보다 짧은 응시는 주변에 흡수 |
| `min_saccade_ms` | 20 | 이보다 짧은 도약은 주변에 흡수 |
| `max_sample_gap_ms` | 75 | 이보다 긴 공백은 별개 구간으로 분리 |
| `smoothing_samples` | 1 | 속도 계산 전 이동평균 창 |
| `viewing_distance_mm` / `screen_width_mm` | 650 / 530 | px→deg 환산 (또는 `px_per_deg` 직접 지정) |

AOI는 정규화(0–1) 사각형 또는 픽셀 사각형으로 지정합니다. 기본값은 화면을
가로로 3등분한 `상단 · 중앙 · 하단`입니다.

```python
from gazera_core import AOI, AnalysisConfig, IVTConfig, analyze

cfg = AnalysisConfig(
    ivt=IVTConfig(velocity_threshold_deg_s=35, min_fixation_ms=80),
    aois=[AOI("수관", 0.0, 0.0, 1.0, 0.4), AOI("숲길", 0.2, 0.6, 0.6, 0.4)],
)
result = analyze(data, cfg)
```

### 자극 RGB 제외 (정지 이미지 · 동영상)

자극의 **검은 배경·흰 여백·워터마크 판**처럼 분석에서 빼고 싶은 색을 지정하면,
그 색 위에 머문 시선 샘플을 응시·도약·AOI·조건 비교·히트맵에서 제외합니다.
좌표 `(x, y)`의 자극 픽셀 색을 읽어 `sqrt((r-R)²+(g-G)²+(b-B)²) ≤ tolerance` 이면
제외하고, 제외 건수와 비율을 보고서에 남깁니다. 행은 지우지 않고
`rgb_excluded` 플래그와 `valid=False`만 세웁니다.

```bash
# 정지 이미지 자극 · 검정 배경 제외
python -m gazera_core analyze demo.tsv --out results \
  --stimulus poster.png --exclude-rgb 0,0,0 --rgb-tolerance 15

# 동영상 자극(MP4/WebM/MOV) · 검정과 흰색 모두 제외, 100 ms 단위 프레임 샘플링
python -m gazera_core analyze demo.tsv --out results \
  --stimulus forest.mp4 --exclude-rgb "#000000" --exclude-rgb "#FFFFFF" \
  --rgb-tolerance 20 --rgb-frame-bucket 100 --stimulus-offset 250
```

```python
from gazera_core import AnalysisConfig, analyze

cfg = AnalysisConfig(
    stimulus="forest.mp4",        # .png .jpg … 또는 .mp4 .mov .webm .avi
    exclude_rgb=[(0, 0, 0), "#FFFFFF"],
    rgb_tolerance=15,             # 유클리드 RGB 거리 0–80
    stimulus_offset_ms=0.0,       # 시선 시각을 자극 시간축에 맞추는 오프셋
    rgb_frame_bucket_ms=200.0,    # 동영상 프레임 샘플링 간격
)
result = analyze(data, cfg)
print(result.rgb_filter.to_dict())   # 제외 건수·비율·색상별 집계·프레임 수
```

- **동영상 디코딩**: OpenCV(`opencv-python-headless`)가 있으면 그걸 쓰고, 없으면
  `ffmpeg`/`ffprobe` 실행 파일로 대체합니다.
- **시선 시각 → 자극 프레임**: `frame_ms = floor((time_ms + offset) / bucket) * bucket`.
  버킷 하나당 프레임을 한 번만 디코딩해 긴 영상에서도 멈추지 않습니다.
- **자극이 없거나 색을 지정하지 않으면** 필터는 아무 일도 하지 않고, 보고서의
  `rgb_filter`는 `null`입니다.
- 웹 워크벤치에서는 같은 옵션을 UI로 제공하며, 업로드한 자극 위를 클릭해
  **스포이드**로 색을 바로 뽑고, 동영상은 타임라인으로 프레임을 옮겨 확인합니다.
  자극은 브라우저 밖으로 전송되지 않습니다.

### 결과물

- `results/<파일명>_gazera.xlsx` — README, Summary, Quality, Quality by recording,
  Participants, Conditions, Statistics, AOI, AOI transitions, AOI transition pooled,
  AOI entropy, **TimeBins**, **TimeBins by recording**, **Coefficient K**,
  **SpatialScanpath**, **BCEA by recording**, **NNI by recording**,
  **Scanpath similarity**, Fixation by condition, Saccade by condition, **Methodology**
  (+ 자극 RGB 제외를 쓰면 `RGB filter` 시트)
- `results/<파일명>_gazera.json` — 전체 보고서 (웹/API와 동일 스키마 `gazera.result.v1` +
  `schema_version: "0.5.0"` + `methodology` 블록 + `scene` 블록)
- `figures/gazera_*.svg` · `figures/gazera_*.png` · `figures/gazera_*.pdf` — `--plots-dir`을 주면 히트맵+BCEA, 스캔패스,
  시간창 추이(그리고 `--scene`이 있으면 `scene_gaze`)를 SVG(벡터 글자)·PNG(기본 600 dpi)·PDF로 저장. `--plot-lang en`으로 영문 캡션·축
- `results/<파일명>_gazera.md` — **Markdown 분석 보고서** (데이터·설정, 품질, 응시·도약,
  AOI, 전이·엔트로피, 시계열, 공간, 조건 비교(CI·p_adj), 그림 목록, 지표 정의·근거·경계, 고지).
  `--no-markdown`으로 생략.
- `results/*.csv` — 시트별 CSV

### AOI 전이와 시선 엔트로피

응시(고정) 구간의 중심이 들어간 AOI를 시간순으로 이어 붙여 전이를 셉니다.
연속한 두 응시가 **서로 다른 AOI**에 있을 때만 전이로 세고(A→A 제외), AOI 밖
응시는 사슬을 끊습니다. 기록(recording) 경계는 전이로 세지 않습니다.

```python
from gazera_core import aoi_transition_analysis, analyze, default_aois

result = analyze(data)
print(result.transitions.pooled)
# {'n_fixations': 345, 'n_transitions': 198, 'stationary_entropy_bits': 1.56, ...}
print(result.transitions.probabilities)   # 행=from, 열=to
print(result.transitions.by_condition)    # 조건별 전이·엔트로피 요약
```

- **정지 엔트로피** `H_s = −Σ π_i log2 π_i` — AOI별 응시 비중의 분포 엔트로피
- **전이 엔트로피** `H_t = Σ π_i · (−Σ_j p_ij log2 p_ij)` — 전이행렬을 정지분포로 가중한 평균
- 단위는 bits이며 `log2(정의된 AOI 수)`로 나눈 정규화 값도 함께 보고합니다.
- 근거: Krejtz, Szmidt, Duchowski & Krejtz (2014), ETRA '14, doi:10.1145/2578153.2578176.
- 경계: AOI 구성(개수·크기)이 다르면 엔트로피를 직접 비교하지 않습니다. 전이가
  5회 미만인 조건의 값은 탐색적으로만 읽습니다.

### 시계열 역학과 스캔패스 (v0.3.0)

**K-계수 — Ambient vs Focal.** 각 응시의 지속시간 `d_i`와 직후 도약의 진폭
`a_{i+1}`을 recording 안에서 표준화해 `K_i = z(d_i) − z(a_{i+1)}`을 냅니다.
`K > 0`은 긴 응시 뒤 짧은 도약(Focal), `K < 0`은 짧은 응시 뒤 긴 도약(Ambient)입니다.

```python
from gazera_core import analyze, time_bin_analysis

result = analyze(data)
print(result.timeseries.k["focal_ratio"], result.timeseries.k["label"])
print(result.timeseries.bins)    # 조건 × 시간창별 응시·도약·K·Δpupil·AOI 체류
print(result.timeseries.trend)   # 첫 구간 → 마지막 구간 Focal 비율 변화
```

- 기본 시간창은 가장 긴 recording을 5등분하며, `AnalysisConfig(bin_edges_ms=[0, 2000, 5000, 10000])`
  처럼 절대 구간을 지정할 수 있습니다. CLI는 `--bin-edges 0 2000 5000 10000`.
- 동공 변화는 구간 평균에서 기준선(기본 첫 500 ms) 평균을 뺀 `Δpupil_mm`입니다.
- **경계**: 한 recording 전체의 평균 K는 z-score 두 벌의 합이 각각 0이라 구조적으로
  0에 가까워집니다. 따라서 평균 K가 아니라 **Focal 비율과 시간창별 추이**를 신호로
  읽습니다. 고정–도약 쌍이 3개 미만이거나 분산이 0이면 `NaN`입니다.

**BCEA · NNI · 스캔패스 유사도.**

```python
from gazera_core import bcea, nearest_neighbor_index, scanpath_similarity

print(result.spatial.bcea_by_condition)    # 조건별 68%/95% 타원 면적(px², deg²)
print(result.spatial.nni_by_condition)     # 조건별 최근접 이웃 비율(보정값 병기)
print(result.spatial.similarity)           # 조건 내 피험자 간 스캔패스 일치도
```

- `BCEA = 2πkσxσy√(1−ρ²)`, `k = −ln(1−P)`, `P = 0.68 · 0.95` (Steinman, 1965; Timberlake et al., 2005).
- `NNI = d̄_obs / d̄_exp`, `d̄_exp = 0.5√(A/n)` — 1보다 작으면 군집, 1보다 크면 균등
  (Clark & Evans, 1954; Di Nocera et al., 2007). 화면 전체를 기준 영역으로 하므로
  기준 영역이 다르면 값을 직접 비교하지 않습니다.
- 스캔패스 유사도는 AOI 방문 문자열의 `1 − Levenshtein/max(len)`이며, 축약(연속
  동일 AOI 제거)은 방문 순서를, 비축약은 체류 비중까지 반영합니다 (Cristino et al., 2010).
  응시가 적으면 짧은 문자열이 우연히 일치하므로 탐색적으로만 읽습니다.

### 테스트

```bash
python -m pytest            # 134 tests
python -m pytest -k ivt -v
```

테스트는 모두 합성 데이터로 돌며, 알려진 정답(생성기가 만든 응시 개수)과
비교해 I-VT 분류를 검증합니다.

### CI (GitHub Actions)

같은 테스트를 세 파이썬 버전(3.10·3.11·3.12)에서 돌리는 워크플로를
`.github/ci-workflow.yml.template`로 두었습니다. 이 환경의 GitHub 연결 권한이
`.github/workflows/` 경로 쓰기를 허용하지 않아, 템플릿으로 보관합니다.
GitHub 웹에서 이 파일을 `.github/workflows/ci.yml`로 옮기면(내용 그대로)
Actions가 다음 푸시부터 자동으로 돕니다. 로컬에서는 `python -m pytest`가 같은
검사입니다.

### 3단계 로드맵

| 단계 | 이름 | 내용 | 상태 |
| --- | --- | --- | --- |
| 1차 | **GAZERA Core** | 파일 자동 인식, 품질검사, Fixation·Saccade·AOI, 기술통계, Excel 출력 | 완료 (0.1.0) |
| 2차 | **GAZERA Visual** | Heatmap·Scanpath·응시순서·**AOI 전이행렬·시선 엔트로피**·피험자/집단 비교 | 완료 (0.2.0) · PNG/PDF 출력은 다음 단계 |
| 2.5차 | **GAZERA Dynamics** | **Ambient/Focal K-계수·시간창 분석**, **BCEA·NNI·스캔패스 유사도** | 완료 (0.3.0) |
| 2.75차 | **GAZERA Figures & Inference** | **출판용 SVG/PNG 그림**, **평균차·효과크기 95% CI**, **Holm `p_adj`** | 완료 (0.4.0) |
| 2.9차 | **GAZERA Scene (AI Scene 규칙 기반)** | **장면 요소 분할·시선 매칭**, **attention_index**, **외부 마스크(SAM/SegFormer) 연동**, **PDF·다국어 그림**, 웹 KR/EN | **이 버전 (0.5.0)** |
| 3차 | **GAZERA AI** | 환경영상 자동 분할, 시선–환경요소 매칭, 시선패턴 군집, HRV 등 생리자료 통합 | 진행 중 — v0.5는 규칙 기반 1차 구현 |

> 웹 워크벤치는 1차 기능에 더해 Heatmap/Scanpath **미리보기**를 브라우저
> Canvas로 제공하고, 그 화면을 그대로 **SVG / 2배 PNG**로 내려받습니다.
> Python 엔진은 논문용 **SVG + 600 dpi PNG**를 `--plots-dir`로 씁니다.

---

## English

### What it is

GAZERA reads **ordinary CSV/TSV exports from any eye-tracking device**,
inspects data quality, derives fixation / saccade / AOI metrics with its own
velocity-threshold implementation, compares conditions statistically, and writes
a multi-sheet Excel report. It is an **analysis engine for data you already
recorded**, not a recording or device-control application.

### Clean-room and licence principles

- **MIT License** — `Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University`.
- Only delimited text is read; no SDK, DLL, installer or proprietary binary format.
- No vendor sample files, logos, screenshots, fonts or UI copies are redistributed.
- No reverse-engineered format code. The I-VT classifier follows the published
  literature (Salvucci & Goldberg, 2000), not any vendor implementation.
- All demo and test data is 100 % synthetic and generated in-repo.
- Third-party libraries are used as dependencies only; see `NOTICE.md`.

### Install and run

```bash
pip install -r requirements.txt
python -m gazera_core demo --out demo.tsv
python -m gazera_core analyze demo.tsv --out results
uvicorn api.server:app --port 8000      # http://127.0.0.1:8000/docs
python -m pytest
```

Or open the browser workbench: <https://sunbear5020.github.io/gazera/> — the
file never leaves the browser.

### Browser workbench (`web/`)

The workbench is part of this repository, not only of the website: `web/index.html`,
`web/styles.css`, `web/app.js` are exactly what <https://sunbear5020.github.io/gazera/>
serves. Run it locally:

```bash
cd web
python3 -m http.server 8000        # → http://localhost:8000
```

To publish this copy as well, set Settings → Pages → Source to branch `main`,
folder `/web`.

### Stimulus RGB exclusion (still image and video)

Point GAZERA at the stimulus and the colours that are not research content —
the black slide background, white margins, a watermark plate — and every gaze
sample that landed on one of those colours is dropped from fixation/saccade
classification, AOI metrics, condition statistics and the heatmap. A sample is
removed when `sqrt((r-R)²+(g-G)²+(b-B)²) ≤ tolerance`. Rows are never deleted:
they are flagged `rgb_excluded` and set to `valid = False`, and the report
counts them.

```bash
python -m gazera_core analyze demo.tsv --out results \
  --stimulus forest.mp4 --exclude-rgb "#000000" --exclude-rgb "#FFFFFF" \
  --rgb-tolerance 20 --rgb-frame-bucket 100
```

Images are read with Pillow; videos with OpenCV (`opencv-python-headless`) or,
when that is missing, an `ffmpeg` subprocess. The frame for a sample is chosen
by `floor((time_ms + offset_ms) / bucket_ms)`, so one decoded frame serves every
sample in the same bucket. `result.rgb_filter` reports counts, ratios,
per-colour tallies and frames read.

### API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | version, licence and non-affiliation notice |
| GET | `/api/sample?subjects=6&duration=6` | synthetic demo dataset (TSV) |
| POST | `/api/analyze` | multipart `file` + optional `mapping` / `config` JSON + optional `stimulus` file |
| POST | `/api/export?fmt=xlsx\|csv\|json` | same input, returns a file |

`config` also accepts `exclude_rgb` (`[[0,0,0],"#FFFFFF"]`), `rgb_tolerance`,
`stimulus_offset_ms`, `rgb_frame_bucket_ms` and `stimulus_path` (server-local
file); the `stimulus` form field uploads the image or video instead.

```bash
curl -F "file=@demo.tsv" http://127.0.0.1:8000/api/analyze | jq .summary
curl -F "file=@demo.tsv" -o report.xlsx http://127.0.0.1:8000/api/export
```

### Metric definitions

- **Fixation count** — number of I-VT fixation segments.
- **Fixation duration** — segment duration (last minus first sample timestamp);
  total, mean, median, min, max reported.
- **Saccade amplitude** — angular distance between the centroids of the first
  and last three samples of a saccade, in visual degrees.
- **Saccade velocity** — mean and peak deg/s inside the segment.
- **AOI dwell** — summed fixation duration whose centroid falls inside the AOI.
- **AOI dwell ratio** — dwell / total fixation duration of the recording.
- **AOI visits** — number of fixations entering the AOI.
- **TTFF** — time from recording start to the first fixation inside the AOI.
- **AOI transition** — a consecutive pair of fixations inside two *different*
  AOIs; fixations outside every AOI break the chain and self-transitions are not
  counted.
- **Stationary gaze entropy** — `H_s = −Σ π_i log2 π_i`, the entropy of the AOI
  share of fixations.
- **Transition gaze entropy** — `H_t = Σ π_i · (−Σ_j p_ij log2 p_ij)`, the AOI
  transition matrix weighted by the stationary distribution (Krejtz et al., 2014).
  Normalised by `log2(k)` over k defined AOIs.

Every definition, unit, formula, DOI and boundary (`measured` / `derived` /
`exploratory`) is also emitted as a `Methodology` Excel sheet, a `methodology`
JSON block and a section of the Markdown report (`gazera_core/provenance.py`).

Statistics: Shapiro-Wilk per group; Welch t-test or Mann-Whitney U for two
groups; paired t / Wilcoxon signed-rank for repeated measures; one-way ANOVA or
Kruskal-Wallis for >2 groups; Cohen's d / rank-biserial effect sizes; optional
Holm correction across dependent variables.

### Repository layout

```
gazera/
├── LICENSE
├── NOTICE.md
├── README.md
├── pyproject.toml
├── requirements.txt
├── web/
│   └── index.html  styles.css  app.js
├── api/
│   └── server.py
├── gazera_core/
│   ├── __init__.py  __main__.py  cli.py
│   ├── loader.py  cleaner.py  ivt.py
│   ├── metrics.py  stats.py  exporter.py
│   ├── provenance.py  synthetic.py  stimulus.py  pipeline.py
├── examples/
│   └── (generated demo data lands here in the docs example)
└── tests/
    ├── conftest.py
    ├── test_api.py  test_cleaner.py  test_ivt.py
    ├── test_loader.py  test_metrics.py  test_stats.py
    ├── test_rgb_filter.py
    └── test_synthetic_pipeline.py  test_transitions_provenance.py
```

### Citation

> FEI · HEL Lab (2026). GAZERA: Intelligent Eye-Tracking Data Analytics
> (Version 0.5.0) [Computer software]. Gyeongsang National University. MIT License.

### Contact

FEI · HEL Lab — Department of Forest Environmental Resources,
Gyeongsang National University · `bkim5020@gnu.ac.kr`
