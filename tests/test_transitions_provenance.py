"""Provenance, AOI transition and gaze-entropy tests (all synthetic)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

import gazera_core as gz
from gazera_core import provenance


# --------------------------------------------------------------- provenance


def test_every_definition_has_a_boundary_and_reference():
    kinds = set(provenance.BOUNDARIES)
    records = provenance.definitions()
    assert len(records) >= 20
    for rec in records:
        assert rec["kind"] in kinds, rec["key"]
        assert rec["label"] and rec["unit"] and rec["boundary"], rec["key"]
        assert rec["formula"], rec["key"]
        if rec["reference"]:
            assert rec["reference"] in provenance.REFERENCES, rec["key"]
            assert provenance.format_reference(rec["reference"])


def test_methodology_bundle_is_serialisable():
    bundle = provenance.methodology_bundle()
    assert bundle["schema_version"] == provenance.SCHEMA_VERSION
    assert set(bundle["boundaries"]) == {"measured", "derived", "exploratory"}
    text = json.dumps(bundle, ensure_ascii=False)
    assert "Krejtz" in text and "10.1145/2578153.2578176" in text
    assert "10.1145/2896452" in text  # coefficient K, Krejtz et al. 2016
    assert len(bundle["definitions"]) == len(provenance.METHODOLOGY)


def test_v03_metric_records_are_registered():
    expected = {
        "coefficient_k": "timeseries",
        "focal_ratio": "timeseries",
        "time_bin": "timeseries",
        "pupil_delta_mm": "timeseries",
        "bcea": "spatial",
        "nni": "spatial",
        "scanpath_similarity": "spatial",
        "inter_subject_consistency": "spatial",
    }
    for key, group in expected.items():
        record = provenance.definition(key)
        assert record is not None, key
        assert record["group"] == group
        assert record["group_label"] == provenance.GROUPS[group]
        assert record["boundary"] and record["formula"]
        assert record["reference"] in provenance.REFERENCES
    assert provenance.definition("scanpath_similarity")["kind"] == "exploratory"
    assert provenance.definition("coefficient_k")["kind"] == "derived"


def test_new_references_are_citable():
    for key in ("krejtz2016", "steinman1965", "timberlake2005", "clark1954", "dinocera2007", "cristino2010"):
        assert key in provenance.REFERENCES, key
        text = provenance.format_reference(key)
        assert text and "doi:" in text


def test_records_for_table_shape():
    frame = pd.DataFrame(provenance.records_for_table())
    for column in ("id", "group", "metric", "unit", "boundary", "formula", "boundary_text", "reference"):
        assert column in frame
    assert (frame["boundary"].isin({"measured", "derived", "exploratory"})).all()


# --------------------------------------------------------------- transitions


def test_transition_matrix_counts_only_between_aois():
    labels = ["A", "B", "A", "A", "B", None, "A"]
    matrix = gz.transition_matrix(labels, ["A", "B"])
    assert matrix.loc["A", "B"] == 2
    assert matrix.loc["B", "A"] == 1
    assert matrix.loc["A", "A"] == 0
    assert matrix.to_numpy().sum() == 3


def test_entropy_of_a_two_aoi_alternation():
    stats = gz.gaze_entropy(["A", "B", "A", "B"], ["A", "B"])
    assert stats["n_transitions"] == 3
    assert stats["n_fixations"] == 4
    # perfect alternation: every row has a single certain destination
    assert stats["transition_entropy_bits"] == pytest.approx(0.0, abs=1e-9)
    # half of the fixations in each AOI
    assert stats["stationary_entropy_bits"] == pytest.approx(1.0, abs=1e-9)
    assert stats["stationary_entropy_normalized"] == pytest.approx(1.0, abs=1e-9)


def test_entropy_of_one_aoi_is_zero_and_safe():
    stats = gz.gaze_entropy(["A", "A", "A"], ["A"])
    assert stats["n_transitions"] == 0
    assert stats["stationary_entropy_bits"] == 0.0
    assert stats["transition_entropy_bits"] == 0.0
    assert stats["stationary_entropy_normalized"] == 0.0


def test_stationary_entropy_is_bounded_by_log2_k():
    labels = ["A", "B", "C", "A", "C", "B", "B"]
    stats = gz.gaze_entropy(labels, ["A", "B", "C"])
    assert 0 <= stats["stationary_entropy_bits"] <= np.log2(3) + 1e-9
    assert 0 <= stats["transition_entropy_bits"] <= np.log2(3) + 1e-9


def test_fixation_sequence_assigns_aoi_by_centroid():
    segments = pd.DataFrame(
        [
            {"subject": "P1", "trial": "T1", "condition": "A", "type": "fixation", "start_ms": 0, "end_ms": 100, "duration_ms": 100, "center_x": 100, "center_y": 100},
            {"subject": "P1", "trial": "T1", "condition": "A", "type": "saccade", "start_ms": 100, "end_ms": 120, "duration_ms": 20, "center_x": 500, "center_y": 500},
            {"subject": "P1", "trial": "T1", "condition": "A", "type": "fixation", "start_ms": 120, "end_ms": 320, "duration_ms": 200, "center_x": 900, "center_y": 900},
        ]
    )
    aois = [gz.AOI("left", 0.0, 0.0, 0.5, 1.0), gz.AOI("right", 0.5, 0.0, 0.5, 1.0)]
    sequence = gz.fixation_aoi_sequence(segments, aois, screen=(1000, 1000))
    assert list(sequence["aoi"]) == ["left", "right"]
    assert list(sequence["order"]) == [0, 1]


# ------------------------------------------------------------------ pipeline


def test_pipeline_reports_transitions_and_entropy(demo_data):
    result = gz.analyze(demo_data)
    assert result.transitions is not None
    assert result.transitions.aois == ["상단", "중앙", "하단"]
    assert result.transitions.counts.to_numpy().sum() == result.transitions.pooled["n_transitions"]
    for column in ("aoi_stationary_entropy_bits", "aoi_transition_entropy_bits", "aoi_transition_count"):
        assert column in result.subject_table
    assert (result.subject_table["aoi_stationary_entropy_bits"] >= 0).all()
    payload = result.transitions.to_dict()
    assert len(payload["counts"]) == 3 and len(payload["counts"][0]) == 3
    assert payload["by_recording"]


def test_json_bundle_has_schema_version_and_methodology(demo_data):
    payload = gz.analyze(demo_data).to_dict()
    assert payload["schema"] == "gazera.result.v1"
    assert payload["schema_version"] == gz.provenance.SCHEMA_VERSION
    assert payload["methodology"]["schema_version"] == gz.provenance.SCHEMA_VERSION
    assert payload["transitions"]["pooled"]["n_transitions"] > 0
    assert payload["timeseries"]["k"]["n_pairs"] > 0
    assert payload["timeseries"]["bins"]
    assert payload["spatial"]["bcea"]["by_condition"]
    assert payload["spatial"]["nni"]["by_condition"]
    text = json.dumps(payload, ensure_ascii=False)

    def _reject(constant):
        raise AssertionError(f"non-finite JSON constant in payload: {constant}")

    json.loads(text, parse_constant=_reject)


def test_excel_has_methodology_and_transition_sheets(tmp_path, demo_data):
    from openpyxl import load_workbook

    result = gz.analyze(demo_data)
    path = gz.export_excel(tmp_path / "out.xlsx", result.sheets(), metadata={"Source": "synthetic"})
    workbook = load_workbook(path)
    assert "Methodology" in workbook.sheetnames
    assert "AOI transitions" in workbook.sheetnames
    assert "AOI entropy" in workbook.sheetnames
    assert "TimeBins" in workbook.sheetnames
    assert "SpatialScanpath" in workbook.sheetnames
    assert workbook["Methodology"].max_row > 10


def test_markdown_report_and_export(tmp_path, demo_data):
    result = gz.analyze(demo_data)
    text = gz.markdown_report(result)
    assert text.startswith("# GAZERA 분석 보고서")
    assert f"schema_version {gz.provenance.SCHEMA_VERSION}" in text
    assert "## 5. AOI 전이와 시선 엔트로피" in text
    assert "## 6. 시계열 역학" in text
    assert "## 7. 공간 분산 · 스캔패스" in text
    assert "## 11. 지표 정의 · 근거 · 경계" in text
    assert "Krejtz et al., 2016" in text
    assert "Steinman" in text and "Clark" in text and "Cristino" in text
    assert "measured" in text and "exploratory" in text
    assert "Krejtz" in text
    path = gz.export_markdown(tmp_path / "report.md", result)
    assert path.exists() and path.read_text(encoding="utf-8").startswith("# GAZERA")


def test_cli_writes_markdown_by_default(tmp_path, capsys):
    demo = tmp_path / "demo.tsv"
    gz.cli.main(["demo", "--out", str(demo), "--subjects", "2", "--duration", "2"])
    out = tmp_path / "results"
    gz.cli.main(["analyze", str(demo), "--out", str(out)])
    capsys.readouterr()
    assert (out / "demo_gazera.md").exists()
    assert "AOI 전이" in (out / "demo_gazera.md").read_text(encoding="utf-8")
    out2 = tmp_path / "results2"
    gz.cli.main(["analyze", str(demo), "--out", str(out2), "--no-markdown"])
    assert not (out2 / "demo_gazera.md").exists()


def test_api_export_markdown(demo_text):
    fastapi = pytest.importorskip("fastapi")  # noqa: F841
    from fastapi.testclient import TestClient

    from api.server import app

    client = TestClient(app)
    files = {"file": ("demo.tsv", demo_text.encode("utf-8"), "text/tab-separated-values")}
    response = client.post("/api/export?fmt=md", files=files)
    assert response.status_code == 200
    assert "text/markdown" in response.headers["content-type"]
    assert "GAZERA 분석 보고서" in response.text
