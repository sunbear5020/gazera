"""Scene-element segmentation and gaze–element matching (rule-based, clean-room).

What this module does
---------------------
A gaze coordinate alone says *where* someone looked, not *at what*.  This module
classifies every pixel of a stimulus image into a small, interpretable set of
scene elements and then reports, for each element, how much of the screen it
covers and how much of the viewing time landed on it.

Classes (fixed order)
---------------------
``vegetation`` · ``sky`` · ``water`` · ``built`` · ``earth`` · ``unclassified``

How the classes are assigned — and what this is *not*
-----------------------------------------------------
The default classifier (:data:`RULE_METHOD`, ``rule_color_v1``) is a **rule-based
colour and position heuristic** written from scratch on NumPy/Pillow (MIT/BSD):

* ``vegetation``  — excess-green index ``ExG = 2G − R − B`` (Woebbecke et al.,
  1995) at or above 20 with green ≥ 45 and G ≥ B.
* ``sky``         — upper 45% of the frame, blue-dominant (B − R ≥ 10, B ≥ G)
  and bright (R+G+B ≥ 330).
* ``water``       — lower 55%, blue-dominant (B − R ≥ 12, B ≥ G − 5), mid
  brightness.
* ``built``       — achromatic (max − min ≤ 30) and mid-to-bright: grey walls,
  concrete, asphalt, white markings.
* ``earth``       — warm (R − B ≥ 20, R ≥ G − 5) and not dark: soil, wood, brick,
  warm façades.
* ``unclassified``— everything else (deep shadow, unusual colours, masks left
  unmapped).

It is **not** a deep-learning semantic segmentation model.  It does not know a
tree from a hedge or a window from a wall, and it fails under coloured lighting,
heavy filtering or unusual palettes.  Treat it as a transparent first pass for
exploratory scene–gaze matching, not as a published scene label.

Open pipeline
-------------
Researchers who already have their own masks (SAM, SegFormer, Mask2Former, hand
painting, …) can supply an **external mask** — a PNG (greyscale index or the
class colour palette) or a JSON 2-D array of class names/indices — with
:func:`load_external_mask`; :func:`scene_gaze_matching` then matches gaze to that
mask instead of the rule, and the provenance records the method as
``external_mask``.  The rest of the pipeline (tables, figures, reports) is
unchanged.

Matching
--------
Fixation centroids (I-VT segments) and raw valid samples are mapped to the mask
by ``ix = floor(x / screen_w · mask_w)``, clipped to the mask; points outside the
screen fall into ``unclassified``.  Per class we report:

``area_pct``          share of the mask pixels, %
``dwell_ms`` / ``dwell_pct``  sum of fixation duration on the class and its share
                      of all fixation time, %
``fixation_count``    fixations whose centroid fell on the class
``mean_fixation_ms``  dwell_ms / fixation_count
``pupil_mm``          mean pupil diameter of valid samples on the class
``mean_k``            mean coefficient K (Krejtz et al., 2016) of those fixations
``attention_index``   ``dwell_pct / area_pct`` — >1 more gaze than its area,
                      <1 less.  An exploratory ratio, not a preference measure.
``samples`` / ``sample_pct``  raw valid samples on the class and their share, %

Boundaries
----------
* The mask is a *heuristic* (or an external mask you supplied); the match inherits
  its errors.
* ``area_pct`` is computed at the mask resolution actually used.
* ``attention_index`` depends on the mask boundaries: a large class dilutes the
  index, a tiny class inflates it.  Compare classes of similar size or read it
  together with ``dwell_pct``.
* Demo scenes are 100% synthetic drawings (no photograph, no participant data).

License: MIT · Copyright (c) 2026 FEI · HEL Lab, Gyeongsang National University
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from . import provenance

__all__ = [
    "CLASSES",
    "CLASS_COLORS",
    "CLASS_LABELS",
    "DEMO_SCENES",
    "RULE_METHOD",
    "SceneAnalysis",
    "classify_scene",
    "demo_scene",
    "external_mask_from_image",
    "external_mask_from_json",
    "gaze_scene_matching",
    "load_external_mask",
    "load_scene_image",
    "scene_area",
    "scene_mask_for",
]

#: Class order shared by the Python engine, the web workbench and mask files.
CLASSES: tuple[str, ...] = ("vegetation", "sky", "water", "built", "earth", "unclassified")

CLASS_INDEX: dict[str, int] = {name: i for i, name in enumerate(CLASSES)}

CLASS_LABELS: dict[str, tuple[str, str]] = {
    "vegetation": ("식생", "Vegetation"),
    "sky": ("하늘", "Sky"),
    "water": ("수면", "Water"),
    "built": ("인공 구조", "Built"),
    "earth": ("토양·목재", "Earth / wood"),
    "unclassified": ("미분류", "Unclassified"),
}

#: Colours used for mask overlays, legends and colour-coded mask PNGs.
CLASS_COLORS: dict[str, str] = {
    "vegetation": "#5C8A4A",
    "sky": "#8ECAE6",
    "water": "#3E7CB1",
    "built": "#9A958C",
    "earth": "#B07A4F",
    "unclassified": "#D9D5CA",
}

CLASS_RGB: dict[str, tuple[int, int, int]] = {
    name: tuple(int(hexv[i : i + 2], 16) for i in (1, 3, 5))  # type: ignore[misc]
    for name, hexv in CLASS_COLORS.items()
}

#: Method identifier written to every result for the built-in rule classifier.
RULE_METHOD = "rule_color_v1"

DEMO_SCENES: dict[str, dict[str, str]] = {
    "urban_forest": {
        "label_ko": "도시숲",
        "label_en": "Urban forest",
        "description_ko": "합성 도시숲 장면 — 하늘·수관(식생)·흙길·목재 벤치·연못",
        "description_en": "Synthetic urban-forest scene — sky, canopy, gravel path, wooden bench, pond",
    },
    "urban_street": {
        "label_ko": "도심 가로",
        "label_en": "Urban street",
        "description_ko": "합성 도심가로 장면 — 하늘·건물·가로수·보도·차도·횡단보도",
        "description_en": "Synthetic urban-street scene — sky, buildings, street trees, pavement, road, crossing",
    },
}

#: Thresholds of the rule classifier (documented so the JS copy stays identical).
RULE_THRESHOLDS: dict[str, float] = {
    "vegetation_exg_min": 20.0,
    "vegetation_g_min": 45.0,
    "sky_top_frac": 0.45,
    "sky_b_minus_r": 10.0,
    "sky_bright_min": 330.0,
    "water_b_minus_r": 12.0,
    "water_g_tolerance": 5.0,
    "water_bright_min": 150.0,
    "water_bright_max": 690.0,
    "built_sat_max": 30.0,
    "built_bright_min": 165.0,
    "built_bright_max": 720.0,
    "earth_r_minus_b": 20.0,
    "earth_bright_min": 150.0,
}

#: Fixed boundary sentence carried into tables, reports and notices.
SCENE_BOUNDARY_KO = (
    "장면 요소 분할은 딥러닝 시맨틱 분할이 아니라 색채·위치 규칙(ExG 등)에 기반한 "
    "휴리스틱입니다. 경계는 마스크 품질에 그대로 의존하며, 외부 마스크(SAM·SegFormer 등)를 "
    "넣어 대체할 수 있습니다. attention_index는 면적 대비 체류 비율(>1 집중, <1 비집중)로 "
    "탐색적으로만 읽습니다."
)
SCENE_BOUNDARY_EN = (
    "Scene elements are assigned by a colour/position rule heuristic (e.g. ExG), not by "
    "deep-learning semantic segmentation. Every number inherits the mask quality; supply an "
    "external mask (SAM, SegFormer, …) to replace it. attention_index is the dwell share "
    "divided by the area share (>1 over-attended, <1 under-attended) and is exploratory."
)


# --------------------------------------------------------------------------- #
# rule classifier
# --------------------------------------------------------------------------- #
def classify_scene(rgb: np.ndarray, *, method: str = RULE_METHOD) -> np.ndarray:
    """Classify an ``(H, W, 3)`` RGB uint8 image into :data:`CLASSES` indices.

    Vectorised integer arithmetic; the same rule is mirrored in ``web/app.js``
    (``v5ClassifyScene``) and tested against this function in ``tests/web_smoke.py``.
    """
    if method != RULE_METHOD:
        raise ValueError(f"unknown scene segmentation method: {method} (use {RULE_METHOD} or an external mask)")
    arr = np.asarray(rgb)
    if arr.ndim != 3 or arr.shape[2] < 3:
        raise ValueError("scene image must have shape (height, width, 3)")
    arr = arr[:, :, :3].astype(np.int32)
    height, width = arr.shape[0], arr.shape[1]
    t = RULE_THRESHOLDS

    r = arr[:, :, 0]
    g = arr[:, :, 1]
    b = arr[:, :, 2]
    total = r + g + b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = mx - mn
    exg = 2 * g - r - b
    # row index fraction (0 at the top); integer compare: y * 100 < 45 * H
    y = np.arange(height, dtype=np.int64)[:, None]
    top = (y * 100) < int(round(t["sky_top_frac"] * 100)) * height

    out = np.full((height, width), CLASS_INDEX["unclassified"], dtype=np.uint8)

    def paint(mask: np.ndarray, name: str) -> None:
        out[mask] = CLASS_INDEX[name]

    # rules are applied from last priority to first so higher-priority classes win
    earth = (r - b >= t["earth_r_minus_b"]) & (r >= g - 5) & (total >= t["earth_bright_min"])
    paint(earth, "earth")

    built = (sat <= t["built_sat_max"]) & (total >= t["built_bright_min"]) & (total <= t["built_bright_max"])
    paint(built, "built")

    water = (
        (~top)
        & (b - r >= t["water_b_minus_r"])
        & (b >= g - t["water_g_tolerance"])
        & (total >= t["water_bright_min"])
        & (total <= t["water_bright_max"])
    )
    paint(water, "water")

    sky = top & (b - r >= t["sky_b_minus_r"]) & (b >= g) & (total >= t["sky_bright_min"])
    paint(sky, "sky")

    vegetation = (exg >= t["vegetation_exg_min"]) & (g >= t["vegetation_g_min"]) & (g >= b)
    paint(vegetation, "vegetation")
    return out


def scene_area(mask: np.ndarray) -> dict[str, Any]:
    """Pixel count and percentage per class for a class-index mask."""
    arr = np.asarray(mask)
    if arr.ndim != 2:
        raise ValueError("mask must be 2-D (height, width)")
    total = int(arr.size) or 1
    rows = []
    for name in CLASSES:
        idx = CLASS_INDEX[name]
        count = int((arr == idx).sum())
        rows.append(
            {
                "class": name,
                "label_ko": CLASS_LABELS[name][0],
                "label_en": CLASS_LABELS[name][1],
                "area_px": count,
                "area_pct": round(100.0 * count / total, 6),
            }
        )
    return {
        "width": int(arr.shape[1]),
        "height": int(arr.shape[0]),
        "total_px": total,
        "classes": rows,
    }


def _rgb_to_mask_array(rgb: np.ndarray) -> np.ndarray:
    return classify_scene(rgb, method=RULE_METHOD)


# --------------------------------------------------------------------------- #
# synthetic demo scenes (100% generated; no photograph, no participant data)
# --------------------------------------------------------------------------- #
def _shade(rgb: np.ndarray, xx: np.ndarray, yy: np.ndarray) -> np.ndarray:
    """Small deterministic tile shading so scenes are not flat colour fields."""
    delta = (((xx // 16) + (yy // 16)) % 5 - 2) * 3
    return np.clip(rgb + delta[:, :, None], 0, 255)


def demo_scene(name: str = "urban_forest", *, width: int = 1920, height: int = 1080) -> np.ndarray:
    """Deterministically draw a synthetic demo stimulus scene (``(H, W, 3)`` uint8).

    Two names are supported: ``urban_forest`` (도시숲) and ``urban_street``
    (도심 가로).  The scenes are generated with simple geometry so the whole
    pipeline — including the web workbench — reproduces without an image file.
    """
    key = str(name)
    if key not in DEMO_SCENES:
        raise ValueError(f"unknown demo scene: {name!r} (available: {', '.join(DEMO_SCENES)})")
    width = int(width)
    height = int(height)
    if width < 8 or height < 8:
        raise ValueError("demo scene must be at least 8×8 px")
    yy, xx = np.mgrid[0:height, 0:width]
    u = xx / float(width)
    v = yy / float(height)
    img = np.zeros((height, width, 3), dtype=np.float64)

    def put(mask: np.ndarray, rgb: Sequence[int]) -> None:
        img[mask, 0] = rgb[0]
        img[mask, 1] = rgb[1]
        img[mask, 2] = rgb[2]

    if key == "urban_forest":
        # sky gradient above the horizon, meadow green below
        sky = v < 0.5
        img[sky, 0] = 150 + 45 * v[sky]
        img[sky, 1] = 195 + 25 * v[sky]
        img[sky, 2] = 230 + 10 * v[sky]
        put(~sky, (72, 112, 58))
        # distant tree line
        hill = (v >= 0.36) & (v < 0.52) & (np.abs(u - 0.5) < 0.62)
        put(hill, (58, 100, 52))
        # canopy ellipses (vegetation)
        canopies = [
            (0.12, 0.50, 0.13, 0.22, (52, 118, 46)),
            (0.30, 0.46, 0.15, 0.24, (65, 130, 55)),
            (0.50, 0.50, 0.16, 0.25, (48, 112, 44)),
            (0.70, 0.46, 0.14, 0.23, (62, 126, 50)),
            (0.87, 0.52, 0.12, 0.20, (55, 120, 48)),
        ]
        for cx, cy, rx, ry, rgb in canopies:
            mask = ((u - cx) / rx) ** 2 + ((v - cy) / ry) ** 2 <= 1.0
            put(mask, rgb)
        # trunks (earth / wood)
        for cx in (0.12, 0.30, 0.50, 0.70, 0.87):
            trunk = (np.abs(u - cx) <= 0.012) & (v >= 0.56) & (v <= 0.86)
            put(trunk, (108, 76, 50))
        # gravel path
        path = (v >= 0.84) & (v <= 0.92) & (np.abs(u - 0.5) < 0.46)
        put(path, (176, 146, 112))
        # wooden bench
        bench = (u >= 0.14) & (u <= 0.26) & (v >= 0.775) & (v <= 0.80)
        put(bench, (152, 118, 82))
        bench_legs = (u >= 0.15) & (u <= 0.252) & (v >= 0.80) & (v <= 0.84) & ((np.abs(u - 0.16) < 0.006) | (np.abs(u - 0.24) < 0.006))
        put(bench_legs, (120, 92, 66))
        # pond (water candidate)
        pond = ((u - 0.74) / 0.16) ** 2 + ((v - 0.935) / 0.055) ** 2 <= 1.0
        put(pond, (56, 116, 158))
        # stone pavilion (built, grey)
        stone = (u >= 0.56) & (u <= 0.62) & (v >= 0.70) & (v <= 0.84)
        put(stone, (150, 148, 142))
    else:  # urban_street
        sky = v < 0.40
        img[sky, 0] = 168 + 40 * v[sky] / 0.4
        img[sky, 1] = 203 + 25 * v[sky] / 0.4
        img[sky, 2] = 234 + 8 * v[sky] / 0.4
        put(~sky, (88, 88, 90))
        # building blocks (grey, achromatic)
        buildings = [
            (0.02, 0.20, 0.42, 0.74, (132, 132, 130)),
            (0.22, 0.40, 0.34, 0.74, (168, 168, 164)),
            (0.42, 0.58, 0.30, 0.74, (146, 146, 144)),
            (0.78, 0.98, 0.38, 0.74, (158, 156, 152)),
        ]
        for x0, x1, y0, y1, rgb in buildings:
            put((u >= x0) & (u <= x1) & (v >= y0) & (v <= y1), rgb)
            # windows (dark grey -> built)
            win = (
                (u >= x0 + 0.02)
                & (u <= x1 - 0.02)
                & (v >= y0 + 0.04)
                & (v <= y1 - 0.04)
                & (((xx - int(x0 * width)) // 26) % 2 == 0)
                & (((yy - int(y0 * height)) // 30) % 2 == 0)
            )
            put(win, (74, 76, 78))
        # street trees
        for cx, cy, r, rgb in ((0.30, 0.55, 0.085, (56, 122, 48)), (0.62, 0.52, 0.10, (64, 130, 54)), (0.90, 0.56, 0.075, (50, 116, 46))):
            mask = ((u - cx) / r) ** 2 + ((v - cy) / (r * 1.5)) ** 2 <= 1.0
            put(mask, rgb)
        for cx in (0.30, 0.62, 0.90):
            put((np.abs(u - cx) <= 0.008) & (v >= 0.60) & (v <= 0.72), (104, 76, 52))
        # pavement (warm brick -> earth)
        put((v >= 0.665) & (v < 0.74), (170, 122, 96))
        # road (dark achromatic -> built)
        put((v >= 0.74) & (v <= 0.99), (68, 68, 70))
        # crossing stripes (white -> built)
        stripes = (v >= 0.76) & (v <= 0.96) & (u >= 0.38) & (u <= 0.62) & (((xx - int(0.38 * width)) // 34) % 2 == 0)
        put(stripes, (228, 228, 224))
        # puddle (water candidate)
        puddle = ((u - 0.16) / 0.09) ** 2 + ((v - 0.86) / 0.04) ** 2 <= 1.0
        put(puddle, (58, 118, 160))

    return _shade(np.clip(img, 0, 255), xx, yy).astype(np.uint8)


def load_scene_image(path: str | Path) -> np.ndarray:
    """Read a PNG/JPEG stimulus image as an ``(H, W, 3)`` uint8 array (Pillow)."""
    from PIL import Image

    with Image.open(Path(path)) as im:
        rgb = im.convert("RGB")
        return np.asarray(rgb, dtype=np.uint8)


# --------------------------------------------------------------------------- #
# external masks (SAM / SegFormer / hand-painted …)
# --------------------------------------------------------------------------- #
def _coerce_class(value: Any, class_names: Sequence[str]) -> int:
    if isinstance(value, str):
        key = value.strip().lower()
        if key in class_names:
            return class_names.index(key)
        if key in CLASS_INDEX:
            return CLASS_INDEX[key]
        raise ValueError(f"unknown class name in mask: {value!r}")
    try:
        idx = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"mask entry must be a class name or integer index, got {value!r}") from exc
    return idx if 0 <= idx < len(CLASSES) else CLASS_INDEX["unclassified"]


def external_mask_from_json(payload: Any) -> np.ndarray:
    """Build a class-index mask from a JSON object.

    Accepted shapes::

        {"classes": ["vegetation", "sky", ...], "mask": [[0, 0, 1, ...], ...]}
        {"mask": [[...], ...]}                       # integer indices, default class order
        {"labels": [[...], ...]}                     # same as mask

    Entries may be class names from :data:`CLASSES` or integer indices.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("external mask JSON must be an object with a 'mask' (or 'labels') 2-D array")
    rows = payload.get("mask", payload.get("labels"))
    if rows is None:
        raise ValueError("external mask JSON needs a 'mask' or 'labels' 2-D array")
    classes = payload.get("classes") or list(CLASSES)
    class_names = [str(c) for c in classes]
    table = [[_coerce_class(v, class_names) for v in row] for row in rows]
    if not table or not table[0]:
        raise ValueError("external mask JSON contains an empty array")
    width = len(table[0])
    if any(len(row) != width for row in table):
        raise ValueError("every row of the external mask must have the same length")
    return np.asarray(table, dtype=np.uint8)


def external_mask_from_image(path: str | Path, *, width: int | None = None, height: int | None = None) -> np.ndarray:
    """Build a class-index mask from a PNG image.

    * Greyscale / palette image: pixel value = class index (0–5, fixed class order).
    * RGB image: each pixel is mapped to the nearest class colour in
      :data:`CLASS_COLORS`, so a mask painted or exported in the overlay colours
      round-trips.

    If ``width``/``height`` are given and differ from the image, the mask is
    resized with nearest-neighbour sampling so it lines up with the scene.
    """
    from PIL import Image

    with Image.open(Path(path)) as im:
        if im.mode in ("L", "P", "I", "I;16", "1"):
            gray = np.asarray(im.convert("L"), dtype=np.uint8)
            mask = np.where(gray < len(CLASSES), gray, CLASS_INDEX["unclassified"]).astype(np.uint8)
        else:
            rgb = np.asarray(im.convert("RGB"), dtype=np.int32)
            palette = np.asarray([CLASS_RGB[name] for name in CLASSES], dtype=np.int32)
            flat = rgb.reshape(-1, 3)
            dist = ((flat[:, None, :] - palette[None, :, :]) ** 2).sum(axis=2)
            mask = dist.argmin(axis=1).astype(np.uint8).reshape(rgb.shape[0], rgb.shape[1])
        if width is not None and height is not None and (mask.shape[1] != width or mask.shape[0] != height):
            mask_im = Image.fromarray(mask, mode="L").resize((int(width), int(height)), Image.NEAREST)
            mask = np.asarray(mask_im, dtype=np.uint8)
        return mask


def load_external_mask(
    source: str | Path | Mapping[str, Any] | np.ndarray,
    *,
    width: int | None = None,
    height: int | None = None,
) -> np.ndarray:
    """Load an external segmentation mask from a JSON object, PNG path, or array."""
    if isinstance(source, np.ndarray):
        mask = source.astype(np.uint8)
    elif isinstance(source, Mapping):
        mask = external_mask_from_json(source)
    else:
        path = Path(source)
        suffix = path.suffix.lower()
        if suffix == ".json":
            mask = external_mask_from_json(json.loads(path.read_text(encoding="utf-8")))
        elif suffix in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"):
            return external_mask_from_image(path, width=width, height=height)
        else:
            raise ValueError(f"unsupported external mask file: {path.name} (use .json or an image)")
    if mask.ndim != 2:
        raise ValueError("external mask must be a 2-D array")
    if width is not None and height is not None and (mask.shape[1] != width or mask.shape[0] != height):
        from PIL import Image

        mask_im = Image.fromarray(mask.astype(np.uint8), mode="L").resize((int(width), int(height)), Image.NEAREST)
        mask = np.asarray(mask_im, dtype=np.uint8)
    return np.where(mask < len(CLASSES), mask, CLASS_INDEX["unclassified"]).astype(np.uint8)


# --------------------------------------------------------------------------- #
# scene resolution helper
# --------------------------------------------------------------------------- #
def scene_mask_for(
    scene: str | Path | np.ndarray,
    *,
    mask: str | Path | Mapping[str, Any] | np.ndarray | None = None,
    width: int = 1920,
    height: int = 1080,
) -> tuple[np.ndarray, np.ndarray | None, str, str]:
    """Resolve a scene specification into ``(mask, rgb_or_None, source, method)``.

    * ``scene`` — a demo name (``urban_forest`` / ``urban_street``), an image path
      (PNG/JPEG), or an RGB array.
    * ``mask`` — optional external mask (PNG/JSON/array).  When given it replaces
      the rule classifier and the method is recorded as ``external_mask``.
    """
    rgb: np.ndarray | None = None
    if isinstance(scene, np.ndarray):
        rgb = np.asarray(scene, dtype=np.uint8)
        source = "array"
    else:
        text = str(scene)
        if text in DEMO_SCENES:
            rgb = demo_scene(text, width=width, height=height)
            source = f"demo:{text}"
        else:
            path = Path(scene)
            if not path.exists():
                raise FileNotFoundError(
                    f"scene not found: {scene!r} (demo scenes: {', '.join(DEMO_SCENES)}; or pass an image path)"
                )
            rgb = load_scene_image(path)
            source = f"image:{path.name}"
    h, w = int(rgb.shape[0]), int(rgb.shape[1])
    if mask is not None:
        ext = load_external_mask(mask, width=w, height=h)
        return ext, rgb, f"{source}+mask", "external_mask"
    return classify_scene(rgb, method=RULE_METHOD), rgb, source, RULE_METHOD


# --------------------------------------------------------------------------- #
# result container
# --------------------------------------------------------------------------- #
@dataclass
class SceneAnalysis:
    """Scene segmentation and gaze–element matching for one analysis run."""

    name: str
    source: str
    method: str
    width: int
    height: int
    mask: np.ndarray
    elements: pd.DataFrame
    by_condition: pd.DataFrame
    by_recording: pd.DataFrame
    image: np.ndarray | None = None
    notes: list[str] = field(default_factory=list)

    # -- convenience -------------------------------------------------------
    def class_palette(self) -> np.ndarray:
        """``(H, W, 3)`` uint8 colour image of the class mask."""
        palette = np.asarray([CLASS_RGB[name] for name in CLASSES], dtype=np.uint8)
        return palette[np.clip(self.mask, 0, len(CLASSES) - 1)]

    def top_element(self) -> dict[str, Any] | None:
        """The class with the highest attention_index among classes that have area."""
        if self.elements is None or self.elements.empty:
            return None
        rows = self.elements[(self.elements["area_pct"] > 0) & self.elements["attention_index"].notna()]
        if rows.empty:
            return None
        return rows.sort_values("attention_index", ascending=False).iloc[0].to_dict()

    def summary(self) -> dict[str, Any]:
        top = self.top_element()
        return {
            "name": self.name,
            "source": self.source,
            "method": self.method,
            "width": int(self.width),
            "height": int(self.height),
            "top_element": (
                {
                    "class": top["class"],
                    "area_pct": _num(top["area_pct"]),
                    "dwell_pct": _num(top["dwell_pct"]),
                    "attention_index": _num(top["attention_index"]),
                }
                if top is not None
                else None
            ),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "source": self.source,
            "method": self.method,
            "width": int(self.width),
            "height": int(self.height),
            "classes": list(CLASSES),
            "class_labels": {name: {"ko": CLASS_LABELS[name][0], "en": CLASS_LABELS[name][1]} for name in CLASSES},
            "class_colors": dict(CLASS_COLORS),
            "rule_thresholds": dict(RULE_THRESHOLDS) if self.method == RULE_METHOD else None,
            "elements": _records(self.elements),
            "by_condition": _records(self.by_condition),
            "by_recording": _records(self.by_recording),
            "notes": list(self.notes),
            "boundary_ko": SCENE_BOUNDARY_KO,
            "boundary_en": SCENE_BOUNDARY_EN,
        }

    def sheets(self) -> dict[str, pd.DataFrame]:
        return {
            "SceneElements": self.elements.copy(),
            "SceneByRecording": self.by_recording.copy(),
        }


def _num(value: Any) -> Any:
    if isinstance(value, (float, np.floating)):
        return None if not math.isfinite(float(value)) else round(float(value), 6)
    if isinstance(value, (np.integer,)):
        return int(value)
    return value


def _records(df: pd.DataFrame | None) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    clean = df.replace({np.nan: None})
    return clean.to_dict(orient="records")


# --------------------------------------------------------------------------- #
# gaze–element matching
# --------------------------------------------------------------------------- #
_GROUP_COLUMNS: tuple[str, ...] = ("subject", "trial", "condition")


def _index_of(x: float, y: float, mask_w: int, mask_h: int, screen_w: float, screen_h: float) -> int:
    """Class index at a gaze coordinate, or ``unclassified`` outside the screen."""
    if not (math.isfinite(x) and math.isfinite(y)) or screen_w <= 0 or screen_h <= 0:
        return CLASS_INDEX["unclassified"]
    fx = x / screen_w * mask_w
    fy = y / screen_h * mask_h
    if fx < 0 or fy < 0 or fx >= mask_w or fy >= mask_h:
        return CLASS_INDEX["unclassified"]
    return int(fx), int(fy)


def gaze_scene_matching(
    segments: pd.DataFrame,
    *,
    mask: np.ndarray,
    frame: pd.DataFrame | None = None,
    screen: tuple[float, float] | None = None,
    name: str = "scene",
    source: str = "mask",
    method: str = RULE_METHOD,
    image: np.ndarray | None = None,
    k_table: pd.DataFrame | None = None,
    notes: Sequence[str] | None = None,
) -> SceneAnalysis:
    """Match fixations and raw samples to scene classes and summarise per element."""
    mask = np.asarray(mask)
    if mask.ndim != 2:
        raise ValueError("mask must be 2-D")
    mask_h, mask_w = int(mask.shape[0]), int(mask.shape[1])
    if screen is None:
        screen = (float(mask_w), float(mask_h))
    screen_w, screen_h = float(screen[0]), float(screen[1])
    if not (math.isfinite(screen_w) and math.isfinite(screen_h)) or screen_w <= 0 or screen_h <= 0:
        screen_w, screen_h = float(mask_w), float(mask_h)

    area_counts = np.array([int((mask == i).sum()) for i in range(len(CLASSES))], dtype=np.int64)
    total_px = int(mask.size) or 1
    area_pct = 100.0 * area_counts / total_px

    # ---- fixations -------------------------------------------------------
    fix = pd.DataFrame(columns=["subject", "trial", "condition", "center_x", "center_y", "duration_ms", "start_ms", "k"])
    if segments is not None and not segments.empty and "type" in segments:
        fix = segments[segments["type"] == "fixation"].copy()
    group_cols = [c for c in _GROUP_COLUMNS if c in fix and fix[c].notna().any()]

    # coefficient K per fixation (from the same pair table the timeseries uses)
    if k_table is None and not fix.empty:
        from .timeseries import coefficient_k_table

        k_table = coefficient_k_table(segments)
    k_lookup: dict[tuple[Any, ...], float] = {}
    if k_table is not None and not k_table.empty and "fixation_start_ms" in k_table:
        k_cols = [c for c in group_cols if c in k_table]
        for _, row in k_table.iterrows():
            key = tuple(_norm_group(row.get(c)) for c in k_cols) + (round(float(row["fixation_start_ms"]), 6),)
            k_lookup[key] = float(row["k"]) if pd.notna(row.get("k")) else math.nan

    fix_classes: list[int] = []
    fix_k: list[float] = []
    if not fix.empty:
        for _, row in fix.iterrows():
            pos = _index_of(
                float(row.get("center_x", float("nan"))),
                float(row.get("center_y", float("nan"))),
                mask_w,
                mask_h,
                screen_w,
                screen_h,
            )
            if isinstance(pos, tuple):
                cls = int(mask[pos[1], pos[0]])
            else:
                cls = int(pos)
            fix_classes.append(cls)
            key = tuple(_norm_group(row.get(c)) for c in group_cols) + (round(float(row.get("start_ms", float("nan"))), 6),)
            fix_k.append(k_lookup.get(key, math.nan))
        fix = fix.reset_index(drop=True)
        fix["_class"] = fix_classes
        fix["_k"] = fix_k
        fix["_duration"] = pd.to_numeric(fix["duration_ms"], errors="coerce").fillna(0.0)

    # ---- raw samples (valid) --------------------------------------------
    sample_cls = np.array([], dtype=np.int64)
    sample_pupil = np.array([], dtype=float)
    if frame is not None and not frame.empty and {"gaze_x", "gaze_y"} <= set(frame.columns):
        valid = frame["valid"].fillna(False).astype(bool).to_numpy() if "valid" in frame else np.ones(len(frame), bool)
        xs = pd.to_numeric(frame["gaze_x"], errors="coerce").to_numpy(float)[valid]
        ys = pd.to_numeric(frame["gaze_y"], errors="coerce").to_numpy(float)[valid]
        pupils = (
            pd.to_numeric(frame["pupil"], errors="coerce").to_numpy(float)[valid]
            if "pupil" in frame.columns
            else np.full(len(xs), np.nan)
        )
        inside = np.isfinite(xs) & np.isfinite(ys)
        xs, ys, pupils = xs[inside], ys[inside], pupils[inside]
        if len(xs):
            fx = xs / screen_w * mask_w
            fy = ys / screen_h * mask_h
            ok = (fx >= 0) & (fy >= 0) & (fx < mask_w) & (fy < mask_h)
            ix = np.where(ok, fx.astype(np.int64), 0)
            iy = np.where(ok, fy.astype(np.int64), 0)
            cls = np.where(ok, mask[iy, ix], CLASS_INDEX["unclassified"]).astype(np.int64)
            sample_cls = cls
            sample_pupil = pupils
    valid_samples = len(sample_cls)

    # ---- pooled elements -------------------------------------------------
    total_dwell = float(fix["_duration"].sum()) if not fix.empty else 0.0
    rows: list[dict[str, Any]] = []
    for idx, name_c in enumerate(CLASSES):
        in_cls = fix[fix["_class"] == idx] if not fix.empty else fix
        dwell = float(in_cls["_duration"].sum()) if len(in_cls) else 0.0
        count = int(len(in_cls))
        k_vals = pd.to_numeric(in_cls["_k"], errors="coerce").to_numpy(float) if count else np.array([])
        k_vals = k_vals[np.isfinite(k_vals)]
        s_mask = sample_cls == idx
        s_count = int(s_mask.sum())
        pupils = sample_pupil[s_mask]
        pupils = pupils[np.isfinite(pupils)]
        dwell_pct = (100.0 * dwell / total_dwell) if total_dwell > 0 else 0.0
        att = (dwell_pct / float(area_pct[idx])) if area_pct[idx] > 0 else math.nan
        rows.append(
            {
                "class": name_c,
                "label_ko": CLASS_LABELS[name_c][0],
                "label_en": CLASS_LABELS[name_c][1],
                "area_px": int(area_counts[idx]),
                "area_pct": float(area_pct[idx]),
                "fixation_count": count,
                "dwell_ms": dwell,
                "dwell_pct": dwell_pct,
                "mean_fixation_ms": (dwell / count) if count else math.nan,
                "pupil_mm": float(np.mean(pupils)) if len(pupils) else math.nan,
                "mean_k": float(np.mean(k_vals)) if len(k_vals) else math.nan,
                "attention_index": att,
                "samples": s_count,
                "sample_pct": (100.0 * s_count / valid_samples) if valid_samples else 0.0,
            }
        )
    elements = pd.DataFrame(rows)

    # ---- by recording ----------------------------------------------------
    rec_rows: list[dict[str, Any]] = []
    if not fix.empty:
        group_key_cols = group_cols if group_cols else []
        grouped = fix.groupby(group_key_cols, dropna=False, sort=False) if group_key_cols else [((), fix)]
        for key, sub in grouped:
            if not isinstance(key, tuple):
                key = (key,)
            meta = {col: _norm_group(v) for col, v in zip(group_cols, key)}
            rec_total = float(sub["_duration"].sum())
            for idx, name_c in enumerate(CLASSES):
                in_cls = sub[sub["_class"] == idx]
                dwell = float(in_cls["_duration"].sum()) if len(in_cls) else 0.0
                count = int(len(in_cls))
                dwell_pct = (100.0 * dwell / rec_total) if rec_total > 0 else 0.0
                k_vals = pd.to_numeric(in_cls["_k"], errors="coerce").to_numpy(float) if count else np.array([])
                k_vals = k_vals[np.isfinite(k_vals)]
                rec_rows.append(
                    {
                        **{c: meta.get(c) for c in ("subject", "trial", "condition")},
                        "class": name_c,
                        "area_pct": float(area_pct[idx]),
                        "fixation_count": count,
                        "dwell_ms": dwell,
                        "dwell_pct": dwell_pct,
                        "mean_fixation_ms": (dwell / count) if count else math.nan,
                        "mean_k": float(np.mean(k_vals)) if len(k_vals) else math.nan,
                        "attention_index": (dwell_pct / float(area_pct[idx])) if area_pct[idx] > 0 else math.nan,
                    }
                )
    by_recording = pd.DataFrame(
        rec_rows,
        columns=[
            "subject",
            "trial",
            "condition",
            "class",
            "area_pct",
            "fixation_count",
            "dwell_ms",
            "dwell_pct",
            "mean_fixation_ms",
            "mean_k",
            "attention_index",
        ],
    )

    # ---- by condition ----------------------------------------------------
    cond_rows: list[dict[str, Any]] = []
    if not by_recording.empty and "condition" in by_recording and by_recording["condition"].notna().any():
        for cond, sub in by_recording.groupby("condition", dropna=False, sort=True):
            for idx, name_c in enumerate(CLASSES):
                cls_rows = sub[sub["class"] == name_c]
                cond_rows.append(
                    {
                        "condition": None if pd.isna(cond) else str(cond),
                        "class": name_c,
                        "n_recordings": int(len(cls_rows)),
                        "area_pct": float(area_pct[idx]),
                        "fixation_count": float(cls_rows["fixation_count"].mean()) if len(cls_rows) else math.nan,
                        "dwell_pct": float(cls_rows["dwell_pct"].mean()) if len(cls_rows) else math.nan,
                        "mean_fixation_ms": float(cls_rows["mean_fixation_ms"].mean()) if len(cls_rows) else math.nan,
                        "mean_k": float(cls_rows["mean_k"].mean()) if len(cls_rows) else math.nan,
                        "attention_index": float(cls_rows["attention_index"].mean()) if len(cls_rows) else math.nan,
                    }
                )
    by_condition = pd.DataFrame(
        cond_rows,
        columns=[
            "condition",
            "class",
            "n_recordings",
            "area_pct",
            "fixation_count",
            "dwell_pct",
            "mean_fixation_ms",
            "mean_k",
            "attention_index",
        ],
    )

    notes_out = list(notes or [])
    notes_out.append(SCENE_BOUNDARY_KO if method == RULE_METHOD else SCENE_BOUNDARY_EN)
    return SceneAnalysis(
        name=name,
        source=source,
        method=method,
        width=mask_w,
        height=mask_h,
        mask=mask,
        elements=elements,
        by_condition=by_condition,
        by_recording=by_recording,
        image=image,
        notes=notes_out,
    )


def _norm_group(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)
