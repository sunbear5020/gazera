"""Check that the browser workbench and gazera_core return the same numbers.

The v0.3 numeric block in ``web/app.js`` is written between the markers::

    /* ==== v0.3 math begin ==== ... */
    /* ==== v0.3 math end ====== */

and is deliberately free of DOM and application state, so this test can extract
exactly that text, run it in QuickJS (a small embeddable JavaScript engine), and
compare its output with the Python core on the same synthetic segments.

Run directly (``python3 tests/web_smoke.py``) or through pytest; it is skipped
when the ``quickjs`` module is not installed.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gazera_core as gz  # noqa: E402

APP_JS = ROOT / "web" / "app.js"
APP_HTML = ROOT / "web" / "index.html"
BEGIN = "/* ==== v0.3 math begin"
END = "/* ==== v0.3 math end"
BEGIN_V4 = "/* ==== v0.4 math begin"
END_V4 = "/* ==== v0.4 math end"
BEGIN_V5 = "/* ==== v0.5 scene math begin"
END_V5 = "/* ==== v0.5 scene math end"

AOIS = [
    {"name": "상단", "x": 0.0, "y": 0.0, "w": 1.0, "h": 0.35},
    {"name": "중앙", "x": 0.0, "y": 0.35, "w": 1.0, "h": 0.3},
    {"name": "하단", "x": 0.0, "y": 0.65, "w": 1.0, "h": 0.35},
]
SCREEN = (1920.0, 1080.0)
EDGES = [0, 1200, 2500, 4000, 6000]
PX_PER_DEG = 36.0


def v03_block() -> str:
    """The self-contained v0.3 numeric block from web/app.js."""
    text = APP_JS.read_text(encoding="utf-8")
    start = text.index(BEGIN)
    stop = text.index(END)
    stop = text.index("\n", stop) + 1
    return text[start:stop]


def v04_block() -> str:
    """The self-contained v0.4 statistics block from web/app.js."""
    text = APP_JS.read_text(encoding="utf-8")
    start = text.index(BEGIN_V4)
    stop = text.index(END_V4)
    stop = text.index("\n", stop) + 1
    return text[start:stop]


def v04_js_stats(a: list[float], b: list[float], level: float = 0.95) -> dict:
    quickjs = pytest.importorskip("quickjs")
    context = quickjs.Context()
    payload = json.dumps({"a": a, "b": b, "level": level})
    script = f"""
    const __INPUT = {payload};
    const welch = v4Welch(__INPUT.a, __INPUT.b, __INPUT.level);
    const fam = v4Family([{{ key: 'x', a: __INPUT.a, b: __INPUT.b }}], __INPUT.level);
    const holm = v4Holm([0.012, 0.04, 0.031, 0.2, 0.0009]);
    __RESULT = JSON.stringify({{ welch, family: fam, holm }});
    """
    context.eval(v04_block())
    context.eval(script)
    return json.loads(context.get("__RESULT"))


def v05_block() -> str:
    """The self-contained v0.5 scene math block from web/app.js."""
    text = APP_JS.read_text(encoding="utf-8")
    start = text.index(BEGIN_V5)
    stop = text.index(END_V5)
    stop = text.index("\n", stop) + 1
    return text[start:stop]


def python_v04_stats(a: list[float], b: list[float], level: float = 0.95) -> dict:
    rows = [{"subject": f"A{i}", "condition": "a", "dv": v} for i, v in enumerate(a)]
    rows += [{"subject": f"B{i}", "condition": "b", "dv": v} for i, v in enumerate(b)]
    frame = pd.DataFrame(rows)
    welch = gz.compare_two_groups(frame, "dv", force="parametric", level=level)
    dci = gz.cohens_d_confidence_interval(welch["effect_size"], len(a), len(b), level=level)
    return {
        "welch": welch,
        "dci": dci,
        "holm": gz.holm_correction([0.012, 0.04, 0.031, 0.2, 0.0009]),
    }


def synthetic_segments() -> list[dict]:
    """A deterministic fixation/saccade set with two conditions and two subjects."""
    rng = np.random.default_rng(20260520)
    segments: list[dict] = []
    t = 0.0
    for subject in ("S1", "S2"):
        for condition, bias in (("도시숲", 0.28), ("도심 가로", 0.72)):
            t = 0.0
            for i in range(14):
                duration = float(200 + rng.normal(0, 40))
                x = float(np.clip(1920 * (bias + rng.normal(0, 0.12)), 20, 1900))
                y = float(np.clip(1080 * (0.5 + rng.normal(0, 0.18)), 20, 1060))
                segments.append(
                    {
                        "subject": subject,
                        "trial": "T1",
                        "condition": condition,
                        "group": f"{subject}|T1|{condition}",
                        "type": "fixation",
                        "start": t,
                        "end": t + duration,
                        "duration": duration,
                        "amplitude": 0.0,
                        "cx": x,
                        "cy": y,
                    }
                )
                t += duration
                amplitude = float(abs(rng.normal(3.0, 1.0)))
                segments.append(
                    {
                        "subject": subject,
                        "trial": "T1",
                        "condition": condition,
                        "group": f"{subject}|T1|{condition}",
                        "type": "saccade",
                        "start": t,
                        "end": t + 40,
                        "duration": 40.0,
                        "amplitude": amplitude,
                        "cx": x,
                        "cy": y,
                    }
                )
                t += 40
    return segments


def python_baseline(segments: list[dict]) -> dict:
    # the web segments use short keys (start/duration/cx/cy); the core expects the
    # canonical I-VT segment columns, so map them explicitly here
    frame = pd.DataFrame(
        [
            {
                "subject": seg["subject"],
                "trial": seg["trial"],
                "condition": seg["condition"],
                "type": seg["type"],
                "start_ms": seg["start"],
                "end_ms": seg["end"],
                "duration_ms": seg["duration"],
                "amplitude_deg": seg["amplitude"],
                "center_x": seg["cx"],
                "center_y": seg["cy"],
            }
            for seg in segments
        ]
    )
    k = gz.coefficient_k_summary(frame)
    bins = gz.time_bin_analysis(
        frame, aois=AOIS, screen=SCREEN, bin_edges_ms=EDGES, baseline_ms=500.0
    )
    spatial = gz.spatial_scanpath_analysis(
        frame, AOIS, screen=SCREEN, px_per_deg=PX_PER_DEG
    )
    return {
        "k": {
            "n_pairs": k["n_pairs"],
            "n_defined": k["n_defined"],
            "mean_k": k["mean_k"],
            "focal_ratio": k["focal_ratio"],
            "ambient_ratio": k["ambient_ratio"],
            "label": k["label"],
        },
        "bins": bins.bins.to_dict(orient="records"),
        "trend": bins.trend,
        "bcea": spatial.bcea_by_condition.to_dict(orient="records"),
        "nni": spatial.nni_by_condition.to_dict(orient="records"),
        "similarity": spatial.similarity.to_dict(orient="records"),
    }


def js_result(segments: list[dict]) -> dict:
    quickjs = pytest.importorskip("quickjs")
    context = quickjs.Context()
    payload = json.dumps({"segments": segments, "aois": AOIS, "screen": list(SCREEN), "edges": EDGES, "pxPerDeg": PX_PER_DEG})
    script = f"""
    const __INPUT = {payload};
    const out = {{}};
    out.k = v3KSummary(__INPUT.segments);
    const ts = v3TimeBins(__INPUT.segments, [], __INPUT.aois, {{ w: __INPUT.screen[0], h: __INPUT.screen[1] }}, {{ binEdges: __INPUT.edges, baselineMs: 500 }});
    out.bins = ts.bins;
    out.trend = ts.trend;
    const sp = v3Spatial(__INPUT.segments, __INPUT.aois, {{ w: __INPUT.screen[0], h: __INPUT.screen[1] }}, __INPUT.pxPerDeg);
    out.bcea = sp.bcea.by_condition;
    out.nni = sp.nni.by_condition;
    out.similarity = sp.scanpath_similarity;
    __RESULT = JSON.stringify(out);
    """
    context.eval(v03_block())
    context.eval(script)
    return json.loads(context.get("__RESULT"))


def _close(a, b, tol=1e-6) -> bool:
    def missing(value) -> bool:
        if value is None:
            return True
        try:
            return math.isnan(float(value))
        except (TypeError, ValueError):
            return False

    if missing(a) or missing(b):
        return missing(a) and missing(b)
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return a == b
    return abs(fa - fb) <= tol * max(1.0, abs(fa), abs(fb))


def _index(rows: list[dict], key: str) -> dict:
    return {f"{row.get(key)}|{row.get('bin', '')}": row for row in rows}


def test_v04_block_is_present_and_parses():
    block = v04_block()
    for name in ("function v4Welch", "function v4Holm", "function v4Family", "function v4CohensDCI"):
        assert name in block
    assert "document" not in block and "window" not in block
    assert "v4TQuantile" in block


def test_web_v04_statistics_match_python_core():
    a = [248.0, 271.5, 233.2, 289.9, 262.4, 240.1, 275.8, 255.3]
    b = [186.4, 205.2, 199.7, 221.0, 178.3, 210.6, 195.9, 202.8]
    web = v04_js_stats(a, b)
    py = python_v04_stats(a, b)

    welch_js = web["welch"]
    welch_py = py["welch"]
    assert welch_js["test"] == welch_py["test"]
    assert _close(welch_js["meanDiff"], welch_py["mean_diff"], 1e-12)
    assert _close(welch_js["df"], welch_py["df"], 1e-12)
    assert _close(welch_js["t"], welch_py["statistic"], 1e-12)
    assert _close(welch_js["p"], welch_py["p"], 1e-10)
    assert _close(welch_js["ciLow"], welch_py["mean_diff_ci95"][0], 1e-10)
    assert _close(welch_js["ciHigh"], welch_py["mean_diff_ci95"][1], 1e-10)

    fam = web["family"]["rows"][0]
    assert _close(fam["d"], welch_py["effect_size"], 1e-12)
    assert _close(fam["dLow"], py["dci"]["low"], 1e-10)
    assert _close(fam["dHigh"], py["dci"]["high"], 1e-10)
    assert _close(fam["pAdj"], welch_py["p"], 1e-12)  # one test in the family

    for got, want in zip(web["holm"], py["holm"]):
        assert _close(got, want, 1e-12)


def test_web_v04_degenerate_groups_do_not_throw():
    quickjs = pytest.importorskip("quickjs")
    context = quickjs.Context()
    context.eval(v04_block())
    context.eval(
        """
        const flat = v4Welch([5, 5, 5], [5, 5, 5], 0.95);
        const tiny = v4Welch([1], [2], 0.95);
        __RESULT = JSON.stringify({ flat, tiny });
        """
    )
    result = json.loads(context.get("__RESULT"))
    assert result["flat"]["meanDiff"] == 0 and result["flat"]["p"] == 1
    assert result["tiny"]["test"] == "not run"


def test_v03_block_is_present_and_parses():
    block = v03_block()
    assert "function v3KSummary" in block
    assert "function v3TimeBins" in block
    assert "document" not in block and "window" not in block


def test_web_js_matches_python_core():
    segments = synthetic_segments()
    python = python_baseline(segments)
    web = js_result(segments)

    for key in ("n_pairs", "n_defined"):
        assert web["k"][key] == python["k"][key], key
    assert web["k"]["label"] == python["k"]["label"]
    for key in ("mean_k", "focal_ratio", "ambient_ratio"):
        assert _close(web["k"][key], python["k"][key]), key

    py_bins = _index(python["bins"], "condition")
    js_bins = _index(web["bins"], "condition")
    assert set(py_bins) == set(js_bins)
    for key, py_row in py_bins.items():
        js_row = js_bins[key]
        for field in ("fixation_count", "fixation_mean_ms", "saccade_amplitude_mean_deg", "k_mean", "focal_ratio"):
            assert _close(js_row[field], py_row[field]), f"{key} {field}: {js_row[field]} vs {py_row[field]}"
        for field in py_row:
            if field.startswith("aoi_") and field.endswith("_dwell_ratio"):
                assert _close(js_row[field], py_row[field]), f"{key} {field}"

    py_bcea = _index(python["bcea"], "condition")
    js_bcea = _index(web["bcea"], "condition")
    assert set(py_bcea) == set(js_bcea)
    for key, py_row in py_bcea.items():
        for field in ("bcea_68_px2", "bcea_95_px2", "bcea_68_deg2", "bcea_95_deg2"):
            assert _close(js_bcea[key][field], py_row[field], 1e-9), f"{key} {field}"

    py_nni = _index(python["nni"], "condition")
    js_nni = _index(web["nni"], "condition")
    assert set(py_nni) == set(js_nni)
    for key, py_row in py_nni.items():
        for field in ("nni", "nni_edge_corrected", "mean_nn_px", "expected_nn_px"):
            assert _close(js_nni[key][field], py_row[field], 1e-9), f"{key} {field}"

    py_sim = _index(python["similarity"], "condition")
    js_sim = _index(web["similarity"], "condition")
    assert set(py_sim) == set(js_sim)
    for key, py_row in py_sim.items():
        for field in ("n_pairs", "mean_similarity_collapsed", "mean_similarity_uncollapsed"):
            assert _close(js_sim[key][field], py_row[field], 1e-9), f"{key} {field}"

    py_trend = {row["condition"]: row for row in python["trend"]}
    js_trend = {row["condition"]: row for row in web["trend"]}
    assert set(py_trend) == set(js_trend)
    for key, py_row in py_trend.items():
        for field in ("first_bin_focal_ratio", "last_bin_focal_ratio", "delta", "slope_per_s"):
            assert _close(js_trend[key][field], py_row[field]), f"{key} {field}"


def test_web_helpers_match_python_helpers():
    quickjs = pytest.importorskip("quickjs")
    context = quickjs.Context()
    context.eval(v03_block())
    context.eval(
        """
        const xs = [], ys = [];
        let seed = 7;
        const rand = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
        for (let i = 0; i < 60; i++) { xs.push(900 + rand() * 200); ys.push(500 + rand() * 120); }
        __BCEA = v3Bcea(xs, ys, 0.68, 36).area_px2;
        __NNI = v3Nni(xs, ys, 1920*1080, 2*(1920+1080)).nni;
        __SIM = v3Similarity(['A','A','B','C'], ['A','B','B','C']);
        __RESULT = JSON.stringify({ bcea: __BCEA, nni: __NNI, sim: __SIM, xs, ys });
        """
    )
    result = json.loads(context.get("__RESULT"))
    assert _close(result["bcea"], gz.bcea(result["xs"], result["ys"], level=0.68, px_per_deg=36)["area_px2"], 1e-9)
    assert _close(
        result["nni"],
        gz.nearest_neighbor_index(
            result["xs"], result["ys"], area=1920 * 1080, perimeter=2 * (1920 + 1080)
        )["nni"],
        1e-9,
    )
    assert _close(result["sim"], gz.scanpath_similarity(["A", "A", "B", "C"], ["A", "B", "B", "C"]))


if __name__ == "__main__":
    segments = synthetic_segments()
    py = python_baseline(segments)
    web = js_result(segments)
    print("Python:", json.dumps(py["k"], ensure_ascii=False))
    print("Web   :", json.dumps(web["k"], ensure_ascii=False))
    test_v03_block_is_present_and_parses()
    test_web_js_matches_python_core()
    test_web_helpers_match_python_helpers()
    test_v05_block_is_present_and_parses()
    test_web_v05_scene_matches_python_core()
    test_web_v05_demo_scene_classifies()
    print("web_smoke: OK — JS and Python agree")


# --------------------------------------------------------------------------- #
# v0.5 scene segmentation + gaze matching
# --------------------------------------------------------------------------- #
def _scene_test_image() -> np.ndarray:
    """A deterministic 40×24 image that exercises every scene class."""
    from gazera_core import scene as sc

    palette = {
        "sky": (150, 195, 230),
        "vegetation": (52, 118, 46),
        "built": (150, 148, 142),
        "earth": (176, 146, 112),
        "water": (56, 116, 158),
        "unclassified": (200, 30, 200),
    }
    top_cycle = ["sky", "vegetation", "unclassified", "built"]
    bottom_cycle = ["water", "vegetation", "earth", "built", "vegetation"]
    img = np.zeros((24, 40, 3), dtype=np.int64)
    for y in range(24):
        cycle = top_cycle if y < 10 else bottom_cycle
        for x in range(40):
            name = cycle[(x + y) % len(cycle)]
            base = np.array(palette[name], dtype=np.int64)
            delta = ((x * 7 + y * 13) % 7) - 3
            img[y, x] = np.clip(base + delta, 0, 255)
    arr = img.astype(np.uint8)
    # make sure the sky/water boundary sits above/below 45% as the rule expects
    assert (sc.classify_scene(arr) == sc.CLASS_INDEX["sky"]).any()
    assert (sc.classify_scene(arr) == sc.CLASS_INDEX["water"]).any()
    return arr


def _scene_test_segments() -> list[dict]:
    """Web-style segments (short keys): 2 subjects × 2 conditions, alternating fix/sac."""
    rng = np.random.default_rng(20261225)
    segments: list[dict] = []
    for subject in ("S1", "S2"):
        for condition, bias in (("도시숲", 0.35), ("도심 가로", 0.65)):
            t = 0.0
            for i in range(10):
                duration = float(round(140 + rng.uniform(0, 260), 3))
                cx = float(np.clip(1920 * (bias + rng.normal(0, 0.16)), 10, 1910))
                cy = float(np.clip(1080 * (rng.uniform(0.05, 0.95) + (0.18 if condition == "도시숲" else -0.05)), 10, 1070))
                segments.append(
                    {
                        "group": f"{subject}|T1|{condition}",
                        "subject": subject,
                        "trial": "T1",
                        "condition": condition,
                        "type": "fixation",
                        "start": round(t, 3),
                        "end": round(t + duration, 3),
                        "duration": duration,
                        "cx": round(cx, 3),
                        "cy": round(cy, 3),
                        "amplitude": 0.0,
                    }
                )
                t += duration
                amplitude = float(round(abs(rng.normal(3.0, 1.2)) + 0.2, 3))
                segments.append(
                    {
                        "group": f"{subject}|T1|{condition}",
                        "subject": subject,
                        "trial": "T1",
                        "condition": condition,
                        "type": "saccade",
                        "start": round(t, 3),
                        "end": round(t + 40, 3),
                        "duration": 40.0,
                        "cx": round(cx, 3),
                        "cy": round(cy, 3),
                        "amplitude": amplitude,
                    }
                )
                t += 40
    return segments


def _scene_test_samples() -> list[dict]:
    rng = np.random.default_rng(5020)
    samples = []
    for i in range(240):
        valid = bool(rng.random() > 0.08)
        samples.append(
            {
                "x": float(round(rng.uniform(-20, 1940), 3)),
                "y": float(round(rng.uniform(-10, 1090), 3)),
                "valid": valid,
                "pupil": float(round(rng.uniform(2.6, 4.2), 4)) if valid else float("nan"),
            }
        )
    return samples


def test_v05_block_is_present_and_parses():
    block = v05_block()
    for name in ("function v5ClassifyScene", "function v5MatchGaze", "function v5DemoScene", "function v5AreaPct"):
        assert name in block
    assert "document" not in block and "window" not in block
    # the thresholds mirror gazera_core.scene.RULE_THRESHOLDS
    assert "vegetation_exg_min: 20" in block and "sky_top_frac: 0.45" in block
    assert "built_sat_max: 30" in block and "earth_r_minus_b: 20" in block


def test_web_v05_scene_matches_python_core():
    quickjs = pytest.importorskip("quickjs")
    from gazera_core import scene as sc

    img = _scene_test_image()
    h, w = img.shape[0], img.shape[1]
    py_mask = sc.classify_scene(img)
    py_area = {row["class"]: row["area_pct"] for row in sc.scene_area(py_mask)["classes"]}

    segments = _scene_test_segments()
    samples = _scene_test_samples()
    frame = pd.DataFrame(
        {
            "gaze_x": [s["x"] for s in samples],
            "gaze_y": [s["y"] for s in samples],
            "valid": [s["valid"] for s in samples],
            "pupil": [s["pupil"] for s in samples],
        }
    )
    seg_df = pd.DataFrame(
        [
            {
                "group": s["group"],
                "subject": s["subject"],
                "trial": s["trial"],
                "condition": s["condition"],
                "type": s["type"],
                "start_ms": s["start"],
                "end_ms": s["end"],
                "duration_ms": s["duration"],
                "amplitude_deg": s["amplitude"],
                "center_x": s["cx"],
                "center_y": s["cy"],
            }
            for s in segments
        ]
    )
    py = sc.gaze_scene_matching(seg_df, mask=py_mask, frame=frame, screen=(1920.0, 1080.0))

    context = quickjs.Context()
    payload = json.dumps(
        {
            "pixels": img.reshape(-1).tolist(),
            "w": w,
            "h": h,
            "segments": segments,
            "samples": samples,
        }
    )
    script = f"""
    const __IN = {payload};
    const mask = v5ClassifyScene(__IN.pixels, __IN.w, __IN.h);
    const area = v5AreaPct(mask, __IN.w, __IN.h);
    const m = v5MatchGaze(mask, __IN.w, __IN.h, __IN.segments, __IN.samples, 1920, 1080);
    __RESULT = JSON.stringify({{ mask: Array.from(mask), area: area.pct, elements: m.elements, byRecording: m.byRecording }});
    """
    context.eval(v03_block())
    context.eval(v05_block())
    context.eval(script)
    web = json.loads(context.get("__RESULT"))

    assert web["mask"] == py_mask.reshape(-1).tolist()
    for name, pct in py_area.items():
        assert _close(web["area"][sc.CLASS_INDEX[name]], pct, 1e-5), name

    assert len(web["elements"]) == len(py.elements) == 6
    for js_row, (_, py_row) in zip(web["elements"], py.elements.iterrows()):
        assert js_row["class"] == py_row["class"]
        for field in (
            "area_px",
            "area_pct",
            "fixation_count",
            "dwell_ms",
            "dwell_pct",
            "mean_fixation_ms",
            "pupil_mm",
            "mean_k",
            "attention_index",
            "samples",
            "sample_pct",
        ):
            assert _close(js_row[field], py_row[field], 1e-8), f"{py_row['class']} {field}: {js_row[field]} vs {py_row[field]}"

    py_rec = py.by_recording.reset_index(drop=True)
    assert len(web["byRecording"]) == len(py_rec)
    for js_row, py_row in zip(web["byRecording"], py_rec.to_dict(orient="records")):
        assert js_row["class"] == py_row["class"]
        assert js_row["condition"] == py_row["condition"]
        assert js_row["subject"] == py_row["subject"]
        for field in ("fixation_count", "dwell_ms", "dwell_pct", "mean_fixation_ms", "mean_k", "attention_index"):
            assert _close(js_row[field], py_row[field], 1e-8), f"rec {py_row.get('subject')} {py_row['class']} {field}"


def test_web_v05_demo_scene_classifies():
    quickjs = pytest.importorskip("quickjs")
    context = quickjs.Context()
    context.eval(v05_block())
    context.eval(
        """
        const out = {};
        for (const name of ['urban_forest', 'urban_street']) {
          const d = v5DemoScene(name, 160, 90);
          const m = v5ClassifyScene(d.data, 160, 90);
          out[name] = v5AreaPct(m, 160, 90).pct;
        }
        __RESULT = JSON.stringify(out);
        """
    )
    result = json.loads(context.get("__RESULT"))
    # class order: vegetation, sky, water, built, earth, unclassified
    forest = result["urban_forest"]
    street = result["urban_street"]
    assert forest[0] > 25 and forest[1] > 10 and forest[2] > 0.5 and forest[4] > 3
    assert street[3] > 25 and street[1] > 10 and street[0] > 3 and street[2] > 0.3
    for pcts in (forest, street):
        assert abs(sum(pcts) - 100.0) < 1e-6


def test_web_v05_i18n_and_panel_wiring():
    import re

    html = APP_HTML.read_text(encoding="utf-8")
    js = APP_JS.read_text(encoding="utf-8")
    assert 'class="lang-opt is-active"' in html and 'data-lang="en"' in html and 'data-lang="ko"' in html
    for elem_id in ("sceneCanvas", "sceneElementTable", "sceneChart", "sceneInput", "sceneMaskInput", "dlElementSvg", "dlElementPng", "sceneDemoForest", "sceneDemoStreet"):
        assert f'id="{elem_id}"' in html, elem_id
    assert "app.js?v=20" in html and "styles.css?v=20" in html
    assert "v0.5.0" in html
    assert "SCHEMA_VERSION = '0.5.0'" in js and "VERSION = '0.5.0'" in js
    assert "LANG_KEY = 'gazera.lang'" in js
    assert "localStorage.setItem(LANG_KEY" in js

    # dictionary: ≥ 230 static strings + 25 attributes, key labels present
    block = js[js.index("/* ==== i18n dictionary begin") : js.index("/* ==== i18n dictionary end")]
    en_json = block[block.index("const I18N_EN = ") + len("const I18N_EN = ") : block.index("const I18N_ATTR_EN")].strip().rstrip(";")
    attr_json = block[block.index("const I18N_ATTR_EN = ") + len("const I18N_ATTR_EN = ") :].strip().rstrip(";")
    en = json.loads(en_json)
    attr = json.loads(attr_json)
    assert len(en) >= 230
    assert len(attr) >= 24
    for ko, want in (
        ("워크벤치", "Workbench"),
        ("장면 요소 & 시선 매칭", "Scene elements & gaze matching"),
        ("규칙 기반 색채·위치 휴리스틱(ExG 등)이며 딥러닝 시맨틱 분할이 아닙니다. 외부 마스크(SAM·SegFormer 등)를 올리면 같은 파이프라인이 그 마스크로 매칭합니다.", None),
        ("지표 정의 · 근거 · 경계", "Metric definitions · basis · boundaries"),
    ):
        assert ko in en, ko
        if want:
            assert en[ko] == want
    assert attr["언어 선택"] == "Language"
    # dynamic panel strings use T(ko, en) and boundary texts exist in both languages
    assert "function T(ko, en)" in js and "function setLang(" in js and "function applyStaticLanguage" in js
    assert "const sceneCanvasEl = () => $('sceneCanvas')" in js
    assert "function renderScenePanel" in js and "function drawSceneCanvas" in js
    assert "V5_BOUNDARY_KO" in js and "V5_BOUNDARY_EN" in js
    assert "rule-based colour/position heuristic" in js or "Rule-based colour/position heuristic" in js or "rule_color_v1" in js
    assert re.search(r"T\(\s*'[^']*',\s*'[^']*'\)", js)

