"""v0.5 tests: scene-element segmentation, gaze matching, PDF/ko-en figures, CLI/API.

All expected numbers here are hand computations on small synthetic inputs or
consistency checks between two paths that must agree.  All data is synthetic.
"""

from __future__ import annotations

import io
import json
import math

import numpy as np
import pandas as pd
import pytest

import gazera_core as gz
from gazera_core import scene as sc


def fresh_data():
    text = gz.generate_dataset(gz.SyntheticConfig(n_subjects=4, duration_s=6.0, seed=7))
    return gz.load_gaze_bytes(text.encode("utf-8"), filename="demo.tsv")


# --------------------------------------------------------------------------- #
# rule classifier + demo scenes
# --------------------------------------------------------------------------- #
def test_demo_scenes_are_deterministic_and_cover_classes():
    for name in ("urban_forest", "urban_street"):
        first = sc.demo_scene(name, width=320, height=180)
        second = sc.demo_scene(name, width=320, height=180)
        assert np.array_equal(first, second)
        mask = sc.classify_scene(first)
        area = sc.scene_area(mask)
        pct = {row["class"]: row["area_pct"] for row in area["classes"]}
        assert pytest.approx(sum(pct.values()), abs=1e-6) == 100.0
        for cls in ("vegetation", "sky", "water", "built", "earth"):
            assert pct[cls] > 0.5, f"{name}: {cls} missing"
    with pytest.raises(ValueError):
        sc.demo_scene("no_such_scene")
    with pytest.raises(ValueError):
        sc.classify_scene(np.zeros((4, 4, 3), dtype=np.uint8), method="dl_model")


def test_rule_classifier_paints_each_class():
    # rows top→bottom: sky, vegetation, built, earth, ..., water, unclassified
    colors = [
        (150, 195, 230),  # 0 sky (top)
        (52, 118, 46),  # 1 vegetation
        (150, 148, 142),  # 2 built (achromatic grey)
        (176, 146, 112),  # 3 earth (warm)
        (72, 112, 58),  # 4 vegetation
        (68, 68, 70),  # 5 built (dark grey)
        (58, 118, 160),  # 6 water (lower half)
        (104, 76, 52),  # 7 earth (wood)
        (56, 116, 158),  # 8 water
        (200, 30, 200),  # 9 unclassified (magenta)
    ]
    img = np.zeros((10, 4, 3), dtype=np.uint8)
    for y, c in enumerate(colors):
        img[y, :, :] = c
    mask = sc.classify_scene(img)
    expected = [1, 0, 3, 4, 0, 3, 2, 4, 2, 5]
    assert list(mask[:, 0]) == expected
    assert (mask == np.array(expected)[:, None]).all()


def test_sky_rule_only_applies_to_top_and_water_only_to_bottom():
    # light blue at the bottom -> water (not sky) because B-R=80, B>=G, bright
    bottom_blue = np.zeros((4, 2, 3), dtype=np.uint8)
    bottom_blue[:, :, :] = (150, 195, 230)
    mask = sc.classify_scene(bottom_blue)
    # top two rows (2/4 = 50% > 45% top) are sky; lower rows blue→water
    assert mask[0, 0] == sc.CLASS_INDEX["sky"]
    assert mask[3, 0] == sc.CLASS_INDEX["water"]


# --------------------------------------------------------------------------- #
# external masks
# --------------------------------------------------------------------------- #
def test_external_mask_json_accepts_names_and_indices():
    payload = {
        "classes": list(sc.CLASSES),
        "mask": [
            ["vegetation", "sky", "water"],
            [3, 4, 5],
        ],
    }
    mask = sc.external_mask_from_json(payload)
    assert mask.tolist() == [[0, 1, 2], [3, 4, 5]]
    # without classes → fixed order; unknown names raise
    mask2 = sc.external_mask_from_json({"mask": [[0, 1, 99]]})
    assert mask2.tolist() == [[0, 1, 5]]
    with pytest.raises(ValueError):
        sc.external_mask_from_json({"mask": [["banana"]]})
    with pytest.raises(ValueError):
        sc.external_mask_from_json({"classes": list(sc.CLASSES)})


def test_external_mask_png_greyscale_and_palette_roundtrip(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image

    rgb = sc.demo_scene("urban_forest", width=80, height=45)
    mask = sc.classify_scene(rgb)

    # grey-scale index PNG
    gray_path = tmp_path / "mask_gray.png"
    Image.fromarray(mask, mode="L").save(gray_path)
    loaded = sc.load_external_mask(gray_path)
    assert np.array_equal(loaded, mask)

    # RGB class-colour PNG (round-trips through nearest class colour)
    palette = np.asarray([sc.CLASS_RGB[name] for name in sc.CLASSES], dtype=np.uint8)
    pal_mask = sc.classify_scene(rgb)
    rgb_path = tmp_path / "mask_rgb.png"
    Image.fromarray(palette[pal_mask], mode="RGB").save(rgb_path)
    loaded_rgb = sc.load_external_mask(rgb_path)
    assert np.array_equal(loaded_rgb, pal_mask)

    # nearest-neighbour resize to a different size
    small = sc.load_external_mask(gray_path, width=160, height=90)
    assert small.shape == (90, 160)
    assert small[0, 0] == mask[0, 0]
    assert set(np.unique(small)) <= set(range(len(sc.CLASSES)))


# --------------------------------------------------------------------------- #
# gaze–scene matching (hand computed)
# --------------------------------------------------------------------------- #
def _segments_for_hand_test():
    rows = [
        # x=50 → col 0 (vegetation), x=150 → col 1 (sky), x=250 → col 2 (water), x=350 → col 3 (built)
        {"type": "fixation", "start_ms": 0.0, "duration_ms": 100.0, "center_x": 50.0, "center_y": 50.0},
        {"type": "fixation", "start_ms": 500.0, "duration_ms": 300.0, "center_x": 50.0, "center_y": 50.0},
        {"type": "fixation", "start_ms": 1000.0, "duration_ms": 400.0, "center_x": 150.0, "center_y": 50.0},
        {"type": "fixation", "start_ms": 1500.0, "duration_ms": 200.0, "center_x": 500.0, "center_y": 50.0},
    ]
    return pd.DataFrame(rows)


def test_gaze_scene_matching_hand_computed():
    mask = np.array([[0, 1, 2, 3]], dtype=np.uint8)  # 4 columns → each 25% area
    segs = _segments_for_hand_test()
    k_table = pd.DataFrame(
        {"fixation_start_ms": [0.0, 500.0, 1000.0, 1500.0], "k": [0.5, -0.5, 1.0, float("nan")]}
    )
    frame = pd.DataFrame(
        {
            "gaze_x": [40.0, 150.0, 40.0, 900.0],
            "gaze_y": [50.0, 50.0, 50.0, 50.0],
            "valid": [True, True, False, True],
            "pupil": [3.0, 4.0, 9.0, 2.0],
        }
    )
    res = sc.gaze_scene_matching(
        segs, mask=mask, frame=frame, screen=(400.0, 100.0), name="hand", source="test", k_table=k_table
    )
    el = res.elements.set_index("class")
    assert el.loc["vegetation", "area_pct"] == pytest.approx(25.0)
    assert el.loc["vegetation", "fixation_count"] == 2
    assert el.loc["vegetation", "dwell_ms"] == pytest.approx(400.0)
    assert el.loc["vegetation", "dwell_pct"] == pytest.approx(40.0)
    assert el.loc["vegetation", "mean_fixation_ms"] == pytest.approx(200.0)
    assert el.loc["vegetation", "attention_index"] == pytest.approx(1.6)
    assert el.loc["vegetation", "mean_k"] == pytest.approx(0.0)
    assert el.loc["vegetation", "pupil_mm"] == pytest.approx(3.0)
    assert el.loc["vegetation", "samples"] == 1
    assert el.loc["vegetation", "sample_pct"] == pytest.approx(100.0 / 3.0)
    assert el.loc["sky", "dwell_pct"] == pytest.approx(40.0)
    assert el.loc["sky", "mean_k"] == pytest.approx(1.0)
    assert el.loc["sky", "pupil_mm"] == pytest.approx(4.0)
    assert el.loc["water", "fixation_count"] == 0
    assert math.isnan(el.loc["water", "mean_fixation_ms"])
    assert el.loc["water", "attention_index"] == pytest.approx(0.0)
    # fixation outside the screen → unclassified; area 0 → attention_index NaN
    assert el.loc["unclassified", "fixation_count"] == 1
    assert el.loc["unclassified", "dwell_pct"] == pytest.approx(20.0)
    assert math.isnan(el.loc["unclassified", "attention_index"])
    assert el.loc["unclassified", "samples"] == 1

    # pooled denominator: 100+300+400+200 = 1000 ms
    assert el["dwell_pct"].sum() == pytest.approx(100.0)

    # by recording: one implicit recording (no group columns), 6 class rows
    assert len(res.by_recording) == 6
    rec = res.by_recording.set_index("class")
    assert rec.loc["vegetation", "dwell_pct"] == pytest.approx(40.0)
    assert rec.loc["sky", "attention_index"] == pytest.approx(1.6)

    payload = res.to_dict()
    assert payload["method"] == sc.RULE_METHOD
    assert payload["classes"] == list(sc.CLASSES)
    assert len(payload["elements"]) == 6
    assert "attention_index" in payload["elements"][0]
    assert payload["boundary_ko"] == sc.SCENE_BOUNDARY_KO
    assert set(res.sheets()) == {"SceneElements", "SceneByRecording"}


def test_scene_area_and_bad_inputs(tmp_path):
    mask = np.array([[0, 0], [1, 5]], dtype=np.uint8)
    area = sc.scene_area(mask)
    pct = {row["class"]: row["area_pct"] for row in area["classes"]}
    assert pct["vegetation"] == pytest.approx(50.0)
    assert pct["sky"] == pytest.approx(25.0)
    assert pct["unclassified"] == pytest.approx(25.0)
    assert pct["water"] == 0.0
    with pytest.raises(ValueError):
        sc.classify_scene(np.zeros((4, 4), dtype=np.uint8))
    with pytest.raises(FileNotFoundError):
        sc.scene_mask_for("missing_scene.png")
    bad = tmp_path / "mask.xyz"
    bad.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        sc.load_external_mask(bad)


# --------------------------------------------------------------------------- #
# pipeline integration
# --------------------------------------------------------------------------- #
def test_pipeline_with_demo_scene_sheets_json_markdown():
    data = fresh_data()
    res = gz.analyze(data, gz.AnalysisConfig(scene="urban_forest"))
    assert res.scene is not None
    assert res.scene.method == "rule_color_v1"
    assert res.scene.source == "demo:urban_forest"
    sheets = res.sheets()
    assert "SceneElements" in sheets and "SceneByRecording" in sheets
    assert len(sheets["SceneElements"]) == 6
    summary = res.summary()
    assert summary["scene"]["top_element"]["class"] in sc.CLASSES
    assert any("rule-based colour/position heuristic" in w for w in res.warnings)

    payload = res.to_dict()
    assert payload["schema_version"] == "0.5.0"
    assert payload["scene"]["method"] == "rule_color_v1"
    assert len(payload["scene"]["elements"]) == 6
    assert payload["scene"]["by_condition"]
    assert payload["scene"]["rule_thresholds"]["vegetation_exg_min"] == 20.0
    # pooled dwell percentages add up to 100
    total = sum(row["dwell_pct"] for row in payload["scene"]["elements"])
    assert pytest.approx(total, abs=1e-6) == 100.0

    md = gz.markdown_report(res)
    assert "## 8. 장면 요소 · 시선 매칭" in md
    assert "attention_index" in md
    assert "## 9. 조건 간 비교" in md
    assert "## 11. 지표 정의 · 근거 · 경계" in md


def test_pipeline_with_external_mask_json_file(tmp_path):
    mask_file = tmp_path / "mask.json"
    # every pixel vegetation → area 100% → attention_index = dwell_pct / 100
    mask_file.write_text(
        json.dumps({"classes": list(sc.CLASSES), "mask": [[0] * 64 for _ in range(36)]}), encoding="utf-8"
    )
    data = fresh_data()
    res = gz.analyze(data, gz.AnalysisConfig(scene="urban_street", scene_mask=mask_file))
    assert res.scene is not None
    assert res.scene.method == "external_mask"
    el = res.scene.elements.set_index("class")
    assert el.loc["vegetation", "area_pct"] == pytest.approx(100.0)
    assert el.loc["vegetation", "dwell_pct"] == pytest.approx(100.0)
    assert el.loc["vegetation", "attention_index"] == pytest.approx(1.0)
    assert el.loc["sky", "area_pct"] == 0.0
    assert math.isnan(el.loc["sky", "attention_index"])

    with pytest.raises(ValueError):
        gz.analyze(fresh_data(), gz.AnalysisConfig(scene_mask=mask_file))


def test_external_mask_png_file_in_pipeline(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image

    mask = np.zeros((36, 64), dtype=np.uint8)
    mask[:, 32:] = 1  # right half sky
    path = tmp_path / "mask.png"
    Image.fromarray(mask, mode="L").save(path)
    res = gz.analyze(fresh_data(), gz.AnalysisConfig(scene="urban_forest", scene_mask=path))
    el = res.scene.elements.set_index("class")
    assert el.loc["vegetation", "area_pct"] == pytest.approx(50.0)
    assert el.loc["sky", "area_pct"] == pytest.approx(50.0)


# --------------------------------------------------------------------------- #
# figures: PDF, ko/en, scene_gaze
# --------------------------------------------------------------------------- #
def test_figures_pdf_english_and_scene_figure(tmp_path):
    pytest.importorskip("matplotlib")
    res = gz.analyze(fresh_data(), gz.AnalysisConfig(scene="urban_forest"))
    out = tmp_path / "figs"
    artifacts = gz.export_figures(res, out, formats=("svg", "png", "pdf"), dpi=110, lang="en")
    names = [a.name for a in artifacts]
    assert names == ["heatmap_bcea", "scanpath", "timeseries", "scene_gaze"]
    for artifact in artifacts:
        assert {"svg", "png", "pdf"} <= set(artifact.paths)
        assert artifact.paths["svg"].exists()
        assert artifact.paths["png"].exists()
        assert artifact.paths["pdf"].exists()
        assert artifact.paths["pdf"].read_bytes()[:5] == b"%PDF-"
        assert artifact.meta["lang"] == "en"
    scene = artifacts[3]
    assert "scene" in scene.meta and scene.meta["segmentation"] == "rule_color_v1"
    assert "Scene elements and gaze matching" in scene.caption
    assert "attention_index" in scene.caption
    svg_text = scene.paths["svg"].read_text(encoding="utf-8")
    assert "<svg" in svg_text and "<text" in svg_text
    assert "Scene elements and gaze" in svg_text
    # English axis label in the time-series figure
    ts_svg = artifacts[2].paths["svg"].read_text(encoding="utf-8")
    assert "mean coefficient K" in ts_svg
    assert "time from recording start (s)" in ts_svg


def test_scene_figure_korean_caption_and_missing_scene(tmp_path):
    pytest.importorskip("matplotlib")
    res = gz.analyze(fresh_data(), gz.AnalysisConfig(scene="urban_street"))
    artifacts = gz.export_figures(res, tmp_path / "ko", names=("scene_gaze",), formats=("svg", "pdf"), dpi=100)
    assert len(artifacts) == 1
    assert "장면 요소와 시선 매칭" in artifacts[0].caption
    assert artifacts[0].meta["lang"] == "ko"
    # scene figure cannot be built without a scene
    res_none = gz.analyze(fresh_data())
    with pytest.raises(ValueError):
        gz.scene_gaze_figure(res_none)
    # no scene → scene_gaze skipped unless strict; default names give 3 artifacts
    arts = gz.export_figures(res_none, tmp_path / "plain", names=None, formats=("svg",), dpi=80)
    assert [a.name for a in arts] == ["heatmap_bcea", "scanpath", "timeseries"]
    with pytest.raises(ValueError):
        gz.export_figures(res_none, tmp_path / "strict", names=("scene_gaze",), strict=True, formats=("svg",))
    with pytest.raises(ValueError):
        gz.export_figures(res, tmp_path / "b", names=("heatmap_bcea",), lang="fr")


def test_figures_are_reproducible_with_pdf(tmp_path):
    pytest.importorskip("matplotlib")
    res = gz.analyze(fresh_data())
    first = gz.export_figures(res, tmp_path / "a", names=("scanpath",), formats=("svg", "png", "pdf"), dpi=90)[0]
    second = gz.export_figures(res, tmp_path / "b", names=("scanpath",), formats=("svg", "png", "pdf"), dpi=90)[0]
    assert first.svg == second.svg
    assert first.png == second.png
    assert first.pdf == second.pdf


def test_cli_scene_flags_and_pdf_export(tmp_path, capsys):
    pytest.importorskip("matplotlib")
    demo = tmp_path / "demo.tsv"
    gz.cli.main(["demo", "--out", str(demo), "--subjects", "2", "--duration", "3"])
    out = tmp_path / "results"
    figures = tmp_path / "figures"
    code = gz.cli.main(
        [
            "analyze",
            str(demo),
            "--out",
            str(out),
            "--plots-dir",
            str(figures),
            "--plot-format",
            "svg,png,pdf",
            "--plot-lang",
            "en",
            "--plot-dpi",
            "100",
            "--scene",
            "urban_forest",
        ]
    )
    printed = capsys.readouterr().out
    assert code == 0
    assert "Scene: 도시숲" in printed
    assert "attention_index" in printed
    for fig in ("heatmap_bcea", "scanpath", "timeseries", "scene_gaze"):
        for ext in ("svg", "png", "pdf"):
            assert (figures / f"gazera_{fig}.{ext}").exists(), f"{fig}.{ext}"
    assert (figures / "gazera_scene_gaze.pdf").read_bytes()[:5] == b"%PDF-"
    report = (out / "demo_gazera.md").read_text(encoding="utf-8")
    assert "## 8. 장면 요소 · 시선 매칭" in report
    assert "gazera_scene_gaze.pdf" in report
    payload = json.loads((out / "demo_gazera.json").read_text(encoding="utf-8"))
    assert payload["schema_version"] == "0.5.0"
    assert payload["scene"]["method"] == "rule_color_v1"

    # external mask via CLI
    mask_json = tmp_path / "mask.json"
    mask_json.write_text(json.dumps({"mask": [[1] * 8 for _ in range(8)]}), encoding="utf-8")
    gz.cli.main(
        ["analyze", str(demo), "--out", str(out), "--scene", "urban_street", "--scene-mask", str(mask_json), "--no-markdown"]
    )
    payload2 = json.loads((out / "demo_gazera.json").read_text(encoding="utf-8"))
    assert payload2["scene"]["method"] == "external_mask"
    assert payload2["scene"]["elements"][1]["area_pct"] == pytest.approx(100.0)

    # unsupported format is rejected with the pdf hint
    with pytest.raises(SystemExit):
        gz.cli.main(["analyze", str(demo), "--out", str(out), "--plots-dir", str(figures), "--plot-format", "gif"])


# --------------------------------------------------------------------------- #
# provenance + version
# --------------------------------------------------------------------------- #
def test_provenance_and_version_v05():
    assert gz.__version__ == "0.5.0"
    assert gz.provenance.SCHEMA_VERSION == "0.5.0"
    for key in (
        "scene_segmentation_rule",
        "external_scene_mask",
        "gaze_scene_match",
        "attention_index",
        "figure_pdf_export",
        "scene_gaze_figure",
    ):
        rec = gz.provenance.definition(key)
        assert rec is not None, key
        assert rec["boundary"]
    assert gz.provenance.definition("scene_segmentation_rule")["kind"] == "exploratory"
    assert gz.provenance.definition("attention_index")["kind"] == "exploratory"
    assert gz.provenance.definition("figure_pdf_export")["kind"] == "derived"
    assert gz.provenance.GROUPS["scene"]
    for ref in ("woebbecke1995", "meyer2008", "kirillov2023", "xie2021", "reinecke2008"):
        assert gz.provenance.REFERENCES[ref]["citation"]
    assert len(gz.provenance.METHODOLOGY) == 50
    assert len(gz.provenance.REFERENCES) == 26
    bundle = gz.provenance.methodology_bundle()
    assert bundle["schema_version"] == "0.5.0"
    # every scene/figures record is exposed to the Excel Methodology sheet
    ids = {row["id"] for row in gz.provenance.records_for_table()}
    assert {"gaze_scene_match", "attention_index", "scene_gaze_figure"} <= ids


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
def test_api_scene_endpoints(demo_text):
    pytest.importorskip("fastapi")
    pytest.importorskip("PIL")
    from fastapi.testclient import TestClient

    from api.server import app

    client = TestClient(app)
    health = client.get("/api/health").json()
    assert health["version"] == "0.5.0"
    for name in (
        "scene_segmentation",
        "external_scene_mask",
        "gaze_scene_match",
        "attention_index",
        "figure_pdf_export",
        "plot_lang",
        "scene_gaze_figure",
    ):
        assert name in health["features"]

    info = client.get("/api/scene?name=urban_forest").json()
    assert info["method"] == "rule_color_v1"
    assert info["classes"] == list(sc.CLASSES)
    assert "mask" in info["external_mask"]["json"]
    pct_sum = sum(row["area_pct"] for row in info["demo"]["classes"])
    assert pytest.approx(pct_sum, abs=1e-6) == 100.0
    assert client.get("/api/scene?name=nope").status_code == 404

    png = client.get("/api/scene/demo.png?name=urban_street&width=160&height=90")
    assert png.status_code == 200
    assert png.content[:8] == b"\x89PNG\r\n\x1a\n"

    files = {"file": ("demo.tsv", demo_text.encode("utf-8"), "text/tab-separated-values")}
    resp = client.post("/api/analyze", files=files, data={"config": json.dumps({"scene": "urban_forest"})})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["schema_version"] == "0.5.0"
    assert body["scene"]["method"] == "rule_color_v1"
    assert len(body["scene"]["elements"]) == 6

    # uploaded scene image
    rgb = sc.demo_scene("urban_street", width=96, height=54)
    buf = io.BytesIO()
    from PIL import Image

    Image.fromarray(rgb, mode="RGB").save(buf, format="PNG")
    files2 = {
        "file": ("demo.tsv", demo_text.encode("utf-8"), "text/tab-separated-values"),
        "scene": ("my_scene.png", buf.getvalue(), "image/png"),
    }
    resp2 = client.post("/api/analyze", files=files2)
    assert resp2.status_code == 200, resp2.text
    assert resp2.json()["scene"]["name"] == "my_scene.png"

    # uploaded external mask JSON
    mask_bytes = json.dumps({"classes": list(sc.CLASSES), "mask": [[1] * 16 for _ in range(9)]}).encode("utf-8")
    files3 = {
        "file": ("demo.tsv", demo_text.encode("utf-8"), "text/tab-separated-values"),
        "scene_mask": ("my_mask.json", mask_bytes, "application/json"),
    }
    resp3 = client.post(
        "/api/analyze",
        files=files3,
        data={"config": json.dumps({"scene": "urban_forest"})},
    )
    assert resp3.status_code == 200, resp3.text
    scene3 = resp3.json()["scene"]
    assert scene3["method"] == "external_mask"
    assert scene3["elements"][1]["area_pct"] == pytest.approx(100.0)
