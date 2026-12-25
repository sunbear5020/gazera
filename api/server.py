"""Local GAZERA API (FastAPI).

Run locally so research data never leaves the machine:

    uvicorn api.server:app --reload --port 8000

Endpoints
---------
GET  /api/health    service metadata and licence notice
GET  /api/sample    synthetic demo dataset (TSV) for quick tests
POST /api/analyze   multipart upload + optional mapping/config JSON -> results
POST /api/export    same input, returns xlsx / csv / json / md attachment

Publication figures (SVG + 600 dpi PNG) are written by the CLI and the Python
API (``gazera_core.figures``); the web workbench draws and downloads its own from
the same numbers.

This server is a thin wrapper around ``gazera_core``; the analysis rules live in
the package so the web workbench and the API cannot drift apart in definition.
"""

from __future__ import annotations

import io
import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gazera_core as gz  # noqa: E402
from gazera_core import AnalysisConfig, IVTConfig  # noqa: E402

APP_VERSION = gz.__version__

NOTICE = {
    "license": "MIT License · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University",
    "affiliation": (
        "GAZERA is an independent open-source project developed by FEI · HEL Lab "
        "(Gyeongsang National University) under the MIT License. It is not affiliated with, "
        "endorsed by, or sponsored by Tobii AB. All product names and trademarks belong to "
        "their respective owners."
    ),
    "privacy": "Files are processed in memory on this machine and are not uploaded anywhere else.",
}

app = FastAPI(
    title="GAZERA Core API",
    version=APP_VERSION,
    description="Clean-room, vendor-neutral eye-tracking analytics. MIT licensed.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost", "http://127.0.0.1", "http://localhost:8000", "null"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _config_from_payload(config_payload: str | None) -> AnalysisConfig:
    if not config_payload:
        return AnalysisConfig()
    try:
        raw = json.loads(config_payload)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"config must be JSON: {exc}") from exc
    ivt_raw = raw.get("ivt") or {}
    ivt_fields = {k: v for k, v in ivt_raw.items() if k in IVTConfig.__dataclass_fields__}
    ivt = IVTConfig(**ivt_fields)
    return AnalysisConfig(
        ivt=ivt,
        aois=raw.get("aois"),
        dvs=raw.get("dvs"),
        group=raw.get("group", "condition"),
        paired=raw.get("paired", "condition"),
        clean=bool(raw.get("clean", True)),
        interpolate_gap_ms=float(raw.get("interpolate_gap_ms", 40.0)),
        screen=tuple(raw["screen"]) if raw.get("screen") else None,
        decimal_comma=bool(raw.get("decimal_comma", False)),
        include_segments=bool(raw.get("include_segments", False)),
        stimulus=raw.get("stimulus_path") or raw.get("stimulus"),
        exclude_rgb=raw.get("exclude_rgb"),
        rgb_tolerance=float(raw.get("rgb_tolerance", 15.0)),
        stimulus_offset_ms=float(raw.get("stimulus_offset_ms", 0.0)),
        rgb_frame_bucket_ms=float(raw.get("rgb_frame_bucket_ms", 200.0)),
        time_bins=int(raw.get("time_bins", 5)),
        bin_edges_ms=raw.get("bin_edges_ms"),
        pupil_baseline_ms=(
            None if raw.get("pupil_baseline_ms", 500.0) is None else float(raw.get("pupil_baseline_ms", 500.0))
        ),
        scene=raw.get("scene"),
        scene_mask=raw.get("scene_mask"),
    )


async def _run(
    file: UploadFile,
    mapping: str | None,
    config: str | None,
    stimulus: UploadFile | None = None,
    scene: UploadFile | None = None,
    scene_mask: UploadFile | None = None,
):
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Empty file")
    mapping_dict: dict[str, str] | None = None
    if mapping:
        try:
            mapping_dict = json.loads(mapping)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"mapping must be JSON: {exc}") from exc
    cfg = _config_from_payload(config)
    try:
        data = gz.load_gaze_bytes(payload, mapping=mapping_dict, filename=file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    has_scene_file = scene is not None and bool(scene.filename)
    has_mask_file = scene_mask is not None and bool(scene_mask.filename)
    has_stimulus = stimulus is not None and bool(stimulus.filename)
    if not (has_stimulus or has_scene_file or has_mask_file):
        return gz.analyze(data, cfg)

    # uploaded stimulus / scene / mask files are written to a temporary directory
    # only for this request and removed again before the response is returned
    with tempfile.TemporaryDirectory() as tmp:
        if has_stimulus:
            blob = await stimulus.read()
            if not blob:
                raise HTTPException(status_code=400, detail="Empty stimulus file")
            suffix = Path(stimulus.filename).suffix.lower() or ".png"
            path = Path(tmp) / f"stimulus{suffix}"
            path.write_bytes(blob)
            cfg.stimulus = path
        if has_scene_file:
            blob = await scene.read()
            if not blob:
                raise HTTPException(status_code=400, detail="Empty scene file")
            suffix = Path(scene.filename).suffix.lower() or ".png"
            path = Path(tmp) / f"scene{suffix}"
            path.write_bytes(blob)
            cfg.scene = path
        if has_mask_file:
            blob = await scene_mask.read()
            if not blob:
                raise HTTPException(status_code=400, detail="Empty scene mask file")
            suffix = Path(scene_mask.filename).suffix.lower() or ".png"
            path = Path(tmp) / f"scene_mask{suffix}"
            path.write_bytes(blob)
            cfg.scene_mask = path
        if cfg.scene is None and cfg.scene_mask is not None:
            raise HTTPException(status_code=400, detail="provide scene (demo name or uploaded scene image) when scene_mask is given")
        try:
            result = gz.analyze(data, cfg)
        except (ValueError, FileNotFoundError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if result.rgb_filter is not None and has_stimulus:
            result.rgb_filter.stimulus = stimulus.filename
        if result.scene is not None and has_scene_file:
            result.scene.name = scene.filename
        if result.scene is not None and has_mask_file:
            scene_label = scene.filename if has_scene_file else str(cfg.scene)
            result.scene.source = f"upload:{scene_label}+mask:{scene_mask.filename}"
        return result


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "name": "GAZERA Core",
        "version": APP_VERSION,
        "license": "MIT",
        "features": [
            "ivt",
            "aoi",
            "aoi_transitions",
            "gaze_entropy",
            "coefficient_k",
            "time_bins",
            "pupil_baseline",
            "bcea",
            "nni",
            "scanpath_similarity",
            "statistics",
            "holm_p_adj",
            "effect_size_ci",
            "bootstrap_ci",
            "figure_export",
            "figure_pdf_export",
            "plot_lang",
            "scene_segmentation",
            "external_scene_mask",
            "gaze_scene_match",
            "attention_index",
            "scene_gaze_figure",
            "rgb_exclusion",
            "markdown_report",
        ],
        "notices": NOTICE,
    }


@app.get("/api/sample")
def sample(subjects: int = Query(6, ge=1, le=40), duration: float = Query(6.0, gt=0, le=120)) -> Response:
    text = gz.generate_dataset(gz.SyntheticConfig(n_subjects=subjects, duration_s=duration))
    return Response(
        content=text.encode("utf-8"),
        media_type="text/tab-separated-values; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="gazera_synthetic_demo.tsv"'},
    )


@app.post("/api/analyze")
async def analyze(
    file: UploadFile = File(..., description="CSV/TSV gaze export"),
    mapping: str | None = Form(None, description="JSON object: canonical field -> column"),
    config: str | None = Form(None, description="JSON object with ivt/aois/dvs/rgb/scene settings"),
    stimulus: UploadFile | None = File(
        None, description="optional stimulus image or video for the RGB exclusion filter"
    ),
    scene: UploadFile | None = File(
        None, description="optional stimulus image (PNG/JPEG) for scene segmentation; or pass config.scene='urban_forest'"
    ),
    scene_mask: UploadFile | None = File(
        None, description="optional external segmentation mask (PNG greyscale/colour palette or JSON)"
    ),
) -> JSONResponse:
    result = await _run(file, mapping, config, stimulus, scene, scene_mask)
    return JSONResponse(result.to_dict())


@app.post("/api/export")
async def export(
    file: UploadFile = File(...),
    fmt: str = Query("xlsx", pattern="^(xlsx|csv|json|md)$"),
    mapping: str | None = Form(None),
    config: str | None = Form(None),
    stimulus: UploadFile | None = File(None, description="optional stimulus image or video"),
    scene: UploadFile | None = File(None, description="optional scene image"),
    scene_mask: UploadFile | None = File(None, description="optional external scene mask"),
) -> Response:
    result = await _run(file, mapping, config, stimulus, scene, scene_mask)
    stem = Path(file.filename or "gazera").stem
    if fmt == "json":
        body = json.dumps(result.to_dict(), ensure_ascii=False, indent=2, default=str)
        return Response(
            body.encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}_gazera.json"'},
        )
    if fmt == "md":
        body = gz.markdown_report(result, metadata={"Source file": file.filename, "GAZERA version": APP_VERSION})
        return Response(
            body.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}_gazera.md"'},
        )
    if fmt == "csv":
        buffer = io.StringIO()
        result.subject_table.to_csv(buffer, index=False)
        return Response(
            ("\ufeff" + buffer.getvalue()).encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}_participants.csv"'},
        )
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / f"{stem}_gazera.xlsx"
        gz.export_excel(
            target,
            result.sheets(),
            metadata={
                "GAZERA version": APP_VERSION,
                "Source file": file.filename,
                "License": NOTICE["license"],
                "Notice": NOTICE["affiliation"],
            },
        )
        body = target.read_bytes()
    return Response(
        body,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{stem}_gazera.xlsx"'},
    )


@app.get("/api/scene")
def scene_info(name: str | None = Query(None, description="demo scene name: urban_forest | urban_street")) -> dict[str, Any]:
    """Describe the scene segmentation rule; optionally the area split of a demo scene."""
    body: dict[str, Any] = {
        "method": gz.RULE_METHOD,
        "classes": list(gz.CLASSES),
        "class_labels": {n: {"ko": gz.CLASS_LABELS[n][0], "en": gz.CLASS_LABELS[n][1]} for n in gz.CLASSES},
        "class_colors": dict(gz.CLASS_COLORS),
        "thresholds": gz.scene.RULE_THRESHOLDS,
        "demo_scenes": gz.DEMO_SCENES,
        "external_mask": {
            "png": "greyscale/palette pixel = class index (0 vegetation, 1 sky, 2 water, 3 built, 4 earth, 5 unclassified) or RGB nearest class colour",
            "json": "{'classes': [...], 'mask': [[class name or index, ...], ...]}",
            "form_field": "scene_mask (POST /api/analyze, /api/export)",
        },
        "boundary": gz.scene.SCENE_BOUNDARY_KO,
    }
    if name:
        if name not in gz.DEMO_SCENES:
            raise HTTPException(status_code=404, detail=f"unknown demo scene: {name}")
        mask = gz.classify_scene(gz.demo_scene(name, width=480, height=270))
        body["demo"] = {"name": name, **gz.scene_area(mask)}
    return body


@app.get("/api/scene/demo.png")
def scene_demo_png(
    name: str = Query("urban_forest"),
    width: int = Query(960, ge=64, le=3840),
    height: int = Query(540, ge=64, le=2160),
) -> Response:
    """Synthetic demo scene as PNG."""
    if name not in gz.DEMO_SCENES:
        raise HTTPException(status_code=404, detail=f"unknown demo scene: {name}")
    rgb = gz.demo_scene(name, width=width, height=height)
    from PIL import Image

    buffer = io.BytesIO()
    Image.fromarray(rgb, mode="RGB").save(buffer, format="PNG")
    return Response(
        content=buffer.getvalue(),
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="gazera_scene_{name}.png"'},
    )


@app.get("/")
def root() -> dict[str, Any]:
    return {
        "name": "GAZERA Core API",
        "version": APP_VERSION,
        "endpoints": ["/api/health", "/api/sample", "/api/analyze", "/api/export", "/api/scene", "/api/scene/demo.png"],
        "rgb_exclusion": {
            "form_field": "stimulus",
            "config": ["exclude_rgb", "rgb_tolerance", "stimulus_offset_ms", "rgb_frame_bucket_ms"],
            "stimuli": ".png .jpg .jpeg .bmp .gif .webp | .mp4 .mov .avi .webm .mkv",
        },
        "timeseries": {
            "result_keys": ["timeseries", "timeseries.k", "timeseries.bins", "timeseries.trend"],
            "config": ["time_bins", "bin_edges_ms", "pupil_baseline_ms"],
        },
        "spatial": {"result_keys": ["spatial.bcea", "spatial.nni", "spatial.scanpath_similarity"]},
        "statistics": {
            "columns": [
                "p",
                "p_adj",
                "family_size",
                "reject_holm",
                "mean_diff_ci_low",
                "mean_diff_ci_high",
                "effect_size_ci_low",
                "effect_size_ci_high",
                "mean_diff_ci_method",
                "effect_size_ci_method",
            ],
            "bootstrap": {"reps": 2000, "seed": 5020, "method": "percentile"},
        },
        "figures": {
            "module": "gazera_core.figures",
            "names": ["heatmap_bcea", "scanpath", "timeseries", "scene_gaze"],
            "formats": ["svg", "png", "pdf"],
            "default_dpi": 600,
            "langs": list(gz.SUPPORTED_LANGS),
        },
        "scene": {
            "config": ["scene", "scene_mask"],
            "demo_scenes": list(gz.DEMO_SCENES),
            "method": gz.RULE_METHOD,
            "result_keys": ["scene", "scene.elements", "scene.by_condition", "scene.by_recording"],
            "info": "/api/scene",
        },
        "notices": NOTICE,
    }
