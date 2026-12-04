"""Render a high-resolution 2.5D illustrated relief map of Eurasia.

Projection ("Bimodal S-Curve Cylindrical Focus"):
  - Strictly cylindrical in latitude (X depends only on longitude,
    Y = -Y_base(lat) + S(lon) -> dX/dlat == 0), so North is EXACTLY straight up
    everywhere.
  - Smooth longitude scaling matches Thailand and Sweden true relative area
    (~1.16x) with ~1:1 conformal shapes in Scandinavia and mainland SE Asia,
    and a gentle east taper for natural Japan proportions.
  - Smooth flat-plateau S-shift aligns Nordics horizontally with mainland
    Southeast Asia, dropping the empty Africa (bottom-left) and Arctic Siberia
    (top-right) corners while keeping ~0 shear in the Nordics and SE Asia.
  - Framed with clean margins around the 10 core countries (Portugal, Ireland,
    Norway, Sweden, Finland, Thailand, Cambodia, Laos, Singapore, Japan;
    distant minor island groups excluded), with Iceland strictly outside the
    frame.

Visual layers (bottom to top):
  1. Two-tone illustrated ocean (turquoise continental shelf + deep marine sea).
  2. Coastal surf bands + 3D board-cutout drop shadow under landmasses.
  3. True 2.5D sculpted terrain from NASA SRTM+RAMP2 (21600x10800):
     cel-shaded climate biomes (snowy Iceland/Nordics/Tibet/Alps/Hokkaido,
     boreal taiga, emerald meadows, Mediterranean olive, golden deserts,
     tropical jungle) + Imhof/toon northwest sun lighting + ray-marched cast
     shadows + exact back-to-front 2.5D vertical mountain extrusion with
     shaded cliff walls.
  4. Glaciers + uniform crisp country borders (no special highlight for hull
     countries).
  5. Illustrated cerulean lakes and cased major rivers.
  6. Sleek cased highways (E4, E18, trunks + dashed ferries) and classic
     alternating-sleeper railways (Natural Earth + modern OSM trunk corridors
     including Laos-China, China HSR, Etihad Rail, Shinkansen).
"""

from __future__ import annotations

import argparse
import io
import json
import math
import sys
import zipfile
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

import cairo
import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None

# Countries whose core territories constrain the bounding hull
HULL_ISO3 = {
    "PRT",  # Portugal
    "IRL",  # Ireland
    "NOR",  # Norway
    "SWE",  # Sweden
    "FIN",  # Finland
    "THA",  # Thailand
    "KHM",  # Cambodia
    "LAO",  # Laos
    "SGP",  # Singapore
    "JPN",  # Japan
}

# Core geographic bounds per hull country to exclude distant minor island groups
# (Azores, Madeira, Svalbard, Jan Mayen, distant Pacific islets, etc.).
CORE_BOUNDS = {
    "PRT": (-10.0, -6.0, 36.5, 42.5),
    "IRL": (-11.0, -5.0, 51.0, 55.6),
    "NOR": (4.0, 32.0, 57.5, 71.5),
    "SWE": (10.5, 24.5, 55.0, 69.5),
    "FIN": (19.0, 32.0, 59.5, 70.5),
    "THA": (97.0, 106.0, 5.5, 20.6),
    "KHM": (102.0, 108.0, 10.0, 15.0),
    "LAO": (100.0, 108.0, 13.8, 22.6),
    "SGP": (103.5, 104.2, 1.1, 1.5),
    "JPN": (128.0, 142.0, 30.0, 42.0),
}

EXTRA_ARID_NAMES = {
    "ARABIAN PENINSULA",
    "TARIM BASIN",
    "Qaidam Basin",
    "Junggar Basin",
    "BALUCHISTAN",
    "TURAN LOWLAND",
    "Ustyurt Plateau",
}

COLD_REGION_NAMES = {
    "LAPLAND",
    "TAYMYR PENINSULA",
    "YAMAL PENINSULA",
    "KOLA PENINSULA",
    "GYDA PENINSULA",
    "NORTH SIBERIAN LOWLAND",
    "Bol\u2019shezemel\u2019skaya Tundra",
    "ICELAND",
    "NOVAYA ZEMLYA",
    "SVALBARD",
    "PUTORANA PLATEAU",
}


# ---------------------------------------------------------------------------
# Bimodal S-Curve Cylindrical Focus Projection (strictly North = Up everywhere)
#   Strong focus on Sweden/Europe and Thailand/SE Asia; smooth flat-plateau
#   S-shift aligns Europe horizontally with SE/East Asia (~0 shear in both)
#   while cropping away the empty Sahara/Africa and Arctic Siberia corners.
# ---------------------------------------------------------------------------
def _sx_density(lon: float) -> float:
    # Smoothly scales per-degree width from ~0.70 around 16E (62N, 52 km/deg)
    # to ~1.52 around 102E (14N, 108 km/deg), giving true relative area (THA/SWE
    # ~1.16x) AND ~1:1 conformal shapes in Scandinavia and mainland SE Asia,
    # with a gentle east taper toward Japan (36N, 90 km/deg).
    t = 0.5 * (1.0 + math.tanh((lon - 64.0) / 28.0))
    t_east = 0.5 * (1.0 + math.tanh((lon - 125.0) / 18.0))
    return 0.70 + 0.84 * t - 0.30 * t_east


def _sy_density(lat: float) -> float:
    clamped = max(-82.0, min(82.0, lat))
    return (
        1.10 / math.cos(math.radians(0.62 * clamped))
        + 0.36 * math.exp(-((clamped - 14.0) / 14.0) ** 2)
    )


def _y_shift_scalar(lon: float) -> float:
    return -10.5 * math.tanh((lon - 58.0) / 34.0)


def _y_shift_array(lon: np.ndarray) -> np.ndarray:
    return (-10.5 * np.tanh((lon - 58.0) / 34.0)).astype(np.float64)


_LON_STEP = 0.1
_LON_MIN = -180.0
_LON_GRID = np.linspace(-180.0, 180.0, 3601, dtype=np.float64)
_SX_VALS = np.array([_sx_density(float(v)) for v in _LON_GRID], dtype=np.float64)
_X_CUM = np.zeros_like(_LON_GRID)
_X_CUM[1:] = np.cumsum(0.5 * (_SX_VALS[:-1] + _SX_VALS[1:]) * _LON_STEP)

_LAT_STEP = 0.1
_LAT_MIN = -82.0
_LAT_GRID = np.linspace(-82.0, 82.0, 1641, dtype=np.float64)
_SY_VALS = np.array([_sy_density(float(v)) for v in _LAT_GRID], dtype=np.float64)
_Y_CUM = np.zeros_like(_LAT_GRID)
_Y_CUM[1:] = np.cumsum(0.5 * (_SY_VALS[:-1] + _SY_VALS[1:]) * _LAT_STEP)


def project_raw(lon_deg: float, lat_deg: float) -> Tuple[float, float]:
    """Forward S-Curve Bimodal Cylindrical projection (north strictly up -> negative y)."""
    clamped_lon = max(-180.0, min(180.0, lon_deg))
    fi = (clamped_lon - _LON_MIN) / _LON_STEP
    i = min(len(_X_CUM) - 2, max(0, int(fi)))
    tx = fi - i
    rx = float(_X_CUM[i] * (1.0 - tx) + _X_CUM[i + 1] * tx)

    fj = (max(-82.0, min(82.0, lat_deg)) - _LAT_MIN) / _LAT_STEP
    j = min(len(_Y_CUM) - 2, max(0, int(fj)))
    ty = fj - j
    ry = -float(_Y_CUM[j] * (1.0 - ty) + _Y_CUM[j + 1] * ty) + _y_shift_scalar(clamped_lon)
    return rx, ry


def inverse_raw_grid(
    rx_1d: np.ndarray, ry_1d: np.ndarray
) -> Tuple[np.ndarray, np.ndarray]:
    """Exact vectorized inverse projection returning 2D (lon, lat) arrays of shape (mh, mw)."""
    lon_1d = np.interp(rx_1d, _X_CUM, _LON_GRID)
    shift_1d = _y_shift_array(lon_1d)
    y_base_2d = -(ry_1d[:, None] - shift_1d[None, :])
    lat_2d = np.interp(y_base_2d, _Y_CUM, _LAT_GRID).astype(np.float32)
    lon_2d = np.broadcast_to(lon_1d.astype(np.float32)[None, :], lat_2d.shape)
    return lon_2d, lat_2d


class Viewport:
    """Maps raw projected coordinates to pixel coordinates with clean asymmetric margins."""

    def __init__(
        self,
        bx0: float,
        bx1: float,
        by0: float,
        by1: float,
        width: int,
        height: int,
        equirectangular: bool = False,
    ) -> None:
        self.width = width
        self.height = height
        self.equirectangular = equirectangular
        scale = min(width / (bx1 - bx0), height / (by1 - by0))
        vis_w = width / scale
        vis_h = height / scale
        cx = 0.5 * (bx0 + bx1)
        cy = 0.5 * (by0 + by1)
        self.scale = scale
        self.x0 = cx - 0.5 * vis_w
        self.y0 = cy - 0.5 * vis_h
        self.x1 = self.x0 + vis_w
        self.y1 = self.y0 + vis_h

    def raw(self, lon_deg: float, lat_deg: float) -> Tuple[float, float]:
        if self.equirectangular:
            return (
                max(-180.0, min(180.0, lon_deg)),
                -max(-90.0, min(90.0, lat_deg)),
            )
        return project_raw(lon_deg, lat_deg)

    def project_raw(self, rx: float, ry: float) -> Tuple[float, float]:
        return (rx - self.x0) * self.scale, (ry - self.y0) * self.scale

    def project(self, lon_deg: float, lat_deg: float) -> Tuple[float, float]:
        rx, ry = self.raw(lon_deg, lat_deg)
        return self.project_raw(rx, ry)

    def raw_in_view(self, rx: float, ry: float, pad: float = 0.08) -> bool:
        if self.equirectangular:
            return True
        dx = (self.x1 - self.x0) * pad
        dy = (self.y1 - self.y0) * pad
        return (self.x0 - dx <= rx <= self.x1 + dx) and (self.y0 - dy <= ry <= self.y1 + dy)

    def in_view(self, lon_deg: float, lat_deg: float, pad: float = 0.08) -> bool:
        if self.equirectangular:
            return True
        return self.raw_in_view(*project_raw(lon_deg, lat_deg), pad=pad)

    def inverse_grid(self, mw: int, mh: int) -> Tuple[np.ndarray, np.ndarray]:
        if self.equirectangular:
            lon_1d = (-180.0 + (np.arange(mw, dtype=np.float32) + 0.5) * (360.0 / mw))
            lat_1d = (90.0 - (np.arange(mh, dtype=np.float32) + 0.5) * (180.0 / mh))
            return (
                np.broadcast_to(lon_1d[None, :], (mh, mw)),
                np.broadcast_to(lat_1d[:, None], (mh, mw)),
            )
        rx_1d = self.x0 + (np.arange(mw, dtype=np.float64) + 0.5) * (self.x1 - self.x0) / mw
        ry_1d = self.y0 + (np.arange(mh, dtype=np.float64) + 0.5) * (self.y1 - self.y0) / mh
        return inverse_raw_grid(rx_1d, ry_1d)


def ring_in_core(iso: str, ring: List[List[float]]) -> bool:
    bounds = CORE_BOUNDS.get(iso)
    if bounds is None or not ring:
        return True
    min_lon, max_lon, min_lat, max_lat = bounds
    cx = sum(pt[0] for pt in ring) / len(ring)
    cy = sum(pt[1] for pt in ring) / len(ring)
    return min_lon <= cx <= max_lon and min_lat <= cy <= max_lat


def iter_rings(geom: dict) -> Iterable[List[List[float]]]:
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "Polygon":
        for ring in coords:
            yield ring
    elif gtype == "MultiPolygon":
        for poly in coords:
            for ring in poly:
                yield ring


def iter_lines(geom: dict) -> Iterable[List[List[float]]]:
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "LineString":
        yield coords
    elif gtype == "MultiLineString":
        for line in coords:
            yield line


def trace_ring(cr: cairo.Context, ring: List[List[float]], vp: Viewport, scale_xy: float = 1.0) -> None:
    if len(ring) < 3:
        return
    prev_lat = ring[0][1]
    prev_px, prev_py = vp.project(ring[0][0], prev_lat)
    prev_px *= scale_xy
    prev_py *= scale_xy
    cr.move_to(prev_px, prev_py)
    jump_limit = vp.width * scale_xy * 0.45
    jumped = False
    for pt in ring[1:]:
        lat = pt[1]
        px, py = vp.project(pt[0], lat)
        px *= scale_xy
        py *= scale_xy
        is_south_pole_edge = vp.equirectangular and prev_lat <= -88.5 and lat <= -88.5
        if abs(px - prev_px) > jump_limit and not is_south_pole_edge:
            cr.move_to(px, py)
            jumped = True
        else:
            cr.line_to(px, py)
        prev_px, prev_py = px, py
        prev_lat = lat
    if not jumped:
        cr.close_path()


def trace_line(cr: cairo.Context, line: List[List[float]], vp: Viewport) -> None:
    if len(line) < 2:
        return
    prev_px, prev_py = vp.project(line[0][0], line[0][1])
    cr.move_to(prev_px, prev_py)
    jump_limit = vp.width * 0.35
    for pt in line[1:]:
        px, py = vp.project(pt[0], pt[1])
        if abs(px - prev_px) > jump_limit:
            cr.move_to(px, py)
        else:
            cr.line_to(px, py)
        prev_px, prev_py = px, py


def rasterize_mask(
    rings: Sequence[List[List[float]]],
    vp: Viewport,
    mw: int,
    mh: int,
) -> np.ndarray:
    """Rasterize projected polygons into a float32 mask in [0, 1] of shape (mh, mw)."""
    surf = cairo.ImageSurface(cairo.FORMAT_A8, mw, mh)
    ctx = cairo.Context(surf)
    ctx.set_antialias(cairo.ANTIALIAS_GRAY)
    sx = mw / float(vp.width)
    for ring in rings:
        trace_ring(ctx, ring, vp, scale_xy=sx)
    ctx.set_source_rgba(1.0, 1.0, 1.0, 1.0)
    ctx.fill()
    surf.flush()
    stride = surf.get_stride()
    buf = np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((mh, stride))
    return buf[:, :mw].astype(np.float32) / 255.0


def box_blur(arr: np.ndarray, radius: int, passes: int = 2) -> np.ndarray:
    """Fast separable box blur."""
    if radius <= 0:
        return arr
    out = arr.astype(np.float32, copy=True)
    k = 2 * radius + 1
    for _ in range(passes):
        pad_x = np.pad(out, ((0, 0), (radius, radius)), mode="edge")
        cs = np.cumsum(pad_x, axis=1, dtype=np.float32)
        cs = np.pad(cs, ((0, 0), (1, 0)), mode="constant")
        out = (cs[:, k:] - cs[:, :-k]) / float(k)
        pad_y = np.pad(out, ((radius, radius), (0, 0)), mode="edge")
        cs = np.cumsum(pad_y, axis=0, dtype=np.float32)
        cs = np.pad(cs, ((1, 0), (0, 0)), mode="constant")
        out = (cs[k:, :] - cs[:-k, :]) / float(k)
    return out


def smooth_noise(h: int, w: int, grid_h: int, grid_w: int, seed: int) -> np.ndarray:
    """Smooth bilinear value noise in [0, 1] of shape (h, w)."""
    rng = np.random.default_rng(seed)
    coarse = rng.random((grid_h + 1, grid_w + 1), dtype=np.float32)
    ys = np.linspace(0.0, grid_h, h, endpoint=False, dtype=np.float32)
    xs = np.linspace(0.0, grid_w, w, endpoint=False, dtype=np.float32)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    fy = ys - y0
    fx = xs - x0
    fy = fy * fy * (3.0 - 2.0 * fy)
    fx = fx * fx * (3.0 - 2.0 * fx)
    c00 = coarse[y0[:, None], x0[None, :]]
    c10 = coarse[y0[:, None], x0[None, :] + 1]
    c01 = coarse[y0[:, None] + 1, x0[None, :]]
    c11 = coarse[y0[:, None] + 1, x0[None, :] + 1]
    top = c00 * (1.0 - fx[None, :]) + c10 * fx[None, :]
    bot = c01 * (1.0 - fx[None, :]) + c11 * fx[None, :]
    return top * (1.0 - fy[:, None]) + bot * fy[:, None]


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def cel_band(x: np.ndarray, threshold: float, sharpness: float = 0.045) -> np.ndarray:
    return smoothstep(threshold - sharpness, threshold + sharpness, x)


def sample_srtm_dem(
    dem_path: Path, lon_2d: np.ndarray, lat_2d: np.ndarray
) -> np.ndarray:
    """Bilinearly sample equirectangular NASA SRTM+RAMP2 heightmap on 2D (lon_2d, lat_2d)."""
    with Image.open(dem_path) as im:
        dw, dh = im.size
        lon_min = float(lon_2d.min()) - 1.0
        lon_max = float(lon_2d.max()) + 1.0
        lat_min = float(lat_2d.min()) - 1.0
        lat_max = float(lat_2d.max()) + 1.0
        wraps = (lon_max - lon_min) > 300.0
        cx0 = 0 if wraps else max(0, int(math.floor((lon_min + 180.0) / 360.0 * dw)))
        cx1 = dw if wraps else min(dw, int(math.ceil((lon_max + 180.0) / 360.0 * dw)) + 2)
        cy0 = max(0, int(math.floor((90.0 - lat_max) / 180.0 * dh)))
        cy1 = min(dh, int(math.ceil((90.0 - lat_min) / 180.0 * dh)) + 2)
        crop = np.asarray(im.crop((cx0, cy0, cx1, cy1)).convert("L"), dtype=np.float32)

    cw = crop.shape[1]
    fx = (lon_2d + 180.0) / 360.0 * dw - cx0
    if wraps:
        fx = np.mod(fx, cw)
    else:
        fx = np.clip(fx, 0.0, cw - 1.001)
    fy = np.clip((90.0 - lat_2d) / 180.0 * dh - cy0, 0.0, crop.shape[0] - 1.001)

    x0 = np.floor(fx).astype(np.int32)
    x1 = (x0 + 1) % cw if wraps else (x0 + 1)
    y0 = np.floor(fy).astype(np.int32)
    dx = fx - x0
    dy = fy - y0

    v00 = crop[y0, x0]
    v10 = crop[y0, x1]
    v01 = crop[y0 + 1, x0]
    v11 = crop[y0 + 1, x1]
    val = (v00 * (1.0 - dx) + v10 * dx) * (1.0 - dy) + (v01 * (1.0 - dx) + v11 * dx) * dy
    return np.clip((val - 12.5) / 242.5, 0.0, 1.0)


def sample_landcover_rgb(
    lc_path: Path, lon_2d: np.ndarray, lat_2d: np.ndarray
) -> np.ndarray:
    """Bilinearly sample equirectangular Natural Earth II land-cover RGB (from .tif or .zip)."""
    if lc_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(lc_path, "r") as zf:
            tif_name = next(n for n in zf.namelist() if n.lower().endswith(".tif"))
            raw_bytes = zf.read(tif_name)
        im_ctx = Image.open(io.BytesIO(raw_bytes))
    else:
        im_ctx = Image.open(lc_path)

    with im_ctx as im:
        dw, dh = im.size
        lon_min = float(lon_2d.min()) - 1.0
        lon_max = float(lon_2d.max()) + 1.0
        lat_min = float(lat_2d.min()) - 1.0
        lat_max = float(lat_2d.max()) + 1.0
        wraps = (lon_max - lon_min) > 300.0
        cx0 = 0 if wraps else max(0, int(math.floor((lon_min + 180.0) / 360.0 * dw)))
        cx1 = dw if wraps else min(dw, int(math.ceil((lon_max + 180.0) / 360.0 * dw)) + 2)
        cy0 = max(0, int(math.floor((90.0 - lat_max) / 180.0 * dh)))
        cy1 = min(dh, int(math.ceil((90.0 - lat_min) / 180.0 * dh)) + 2)
        crop = np.asarray(im.crop((cx0, cy0, cx1, cy1)).convert("RGB"), dtype=np.float32) / 255.0

    cw = crop.shape[1]
    fx = (lon_2d + 180.0) / 360.0 * dw - cx0
    if wraps:
        fx = np.mod(fx, cw)
    else:
        fx = np.clip(fx, 0.0, cw - 1.001)
    fy = np.clip((90.0 - lat_2d) / 180.0 * dh - cy0, 0.0, crop.shape[0] - 1.001)

    x0 = np.floor(fx).astype(np.int32)
    x1 = (x0 + 1) % cw if wraps else (x0 + 1)
    y0 = np.floor(fy).astype(np.int32)
    dx = (fx - x0)[..., None]
    dy = (fy - y0)[..., None]

    v00 = crop[y0, x0]
    v10 = crop[y0, x1]
    v01 = crop[y0 + 1, x0]
    v11 = crop[y0 + 1, x1]
    return (v00 * (1.0 - dx) + v10 * dx) * (1.0 - dy) + (v01 * (1.0 - dx) + v11 * dx) * dy


def build_25d_terrain_surface(
    vp: Viewport,
    mw: int,
    mh: int,
    land_mask: np.ndarray,
    desert_mask: np.ndarray,
    cold_mask: np.ndarray,
    glacier_mask: np.ndarray,
    dem_path: Optional[Path],
    landcover_path: Optional[Path] = None,
) -> cairo.ImageSurface:
    """Build real satellite land-cover illustrated canvas + true 2.5D extruded relief."""
    _ = desert_mask  # Real land-cover raster drives deserts, steppes, forests & jungles directly
    lon, lat = vp.inverse_grid(mw, mh)
    abs_lat = np.abs(lat)

    n1 = smooth_noise(mh, mw, 13, 22, seed=101)
    n2 = smooth_noise(mh, mw, 28, 48, seed=202)
    n3 = smooth_noise(mh, mw, 64, 110, seed=303)
    fbm = 0.55 * n1 + 0.30 * n2 + 0.15 * n3
    wobble = (fbm - 0.5) * 4.5

    if dem_path is not None and dem_path.is_file():
        elev_raw = sample_srtm_dem(dem_path, lon, lat) * land_mask
        elev = box_blur(elev_raw, radius=1, passes=1) * (land_mask > 0.25)
    else:
        elev = np.zeros((mh, mw), dtype=np.float32)

    h_relief = np.power(np.clip(elev, 0.0, 1.0), 0.78)

    blur_r = max(6, mw // 160)
    cold_soft = box_blur(cold_mask, radius=blur_r, passes=2)
    glac_soft = box_blur(glacier_mask, radius=2, passes=1)

    if landcover_path is not None and landcover_path.is_file():
        lc = sample_landcover_rgb(landcover_path, lon, lat)
        # Smoothly denoise tiny raster speckles while keeping crisp real forest/valley/desert shapes
        lc_smooth = np.stack([box_blur(lc[..., c], radius=1, passes=1) for c in range(3)], axis=-1)

        # Stylize pastel Natural Earth II into a rich, vibrant illustrated gouache palette:
        # 1) Deepen midtones & boost chroma so real forests, valleys, Mediterranean scrub,
        #    steppes, and deserts read with vivid storybook warmth (zero latitude stripes!).
        r, g, b = lc_smooth[..., 0], lc_smooth[..., 1], lc_smooth[..., 2]
        lum = 0.299 * r + 0.587 * g + 0.114 * b

        # Darken green forests & valleys more richly while keeping golden deserts bright & warm
        green_excess = np.clip(g - np.maximum(r, b), 0.0, 1.0)
        warm_excess = np.clip(r - b, 0.0, 1.0)

        # Target illustrated luminance curve
        lum_rich = np.power(np.clip(lum, 0.05, 1.0), 1.75)
        lum_rich = np.clip(lum_rich - green_excess * 0.42 + warm_excess * 0.10, 0.14, 0.94)

        # Boost chromatic saturation 2.65x around luminance for vivid illustrated land cover
        sat_boost = 2.65
        dr = (r - lum) * sat_boost
        dg = (g - lum) * sat_boost
        db = (b - lum) * sat_boost

        rgb = np.stack([
            np.clip(lum_rich + dr * 1.05, 0.0, 1.0),
            np.clip(lum_rich + dg * 1.12, 0.0, 1.0),
            np.clip(lum_rich + db * 0.96, 0.0, 1.0),
        ], axis=-1)

        # Gentle illustrated cel-gouache quantization blend (preserves 100% real land cover)
        levels = 9.0
        poster = np.round(rgb * levels) / levels
        rgb = 0.72 * rgb + 0.28 * poster

        # Detect real tundra / cold alpine barren ground from NE2 (high luminance, very low chroma)
        chroma = np.max(lc_smooth, axis=-1) - np.min(lc_smooth, axis=-1)
        real_tundra_barren = (
            smoothstep(0.73, 0.81, lum)
            * (1.0 - smoothstep(0.035, 0.085, chroma))
            * smoothstep(42.0, 56.0, abs_lat)
        )
    else:
        rgb = np.broadcast_to(np.array([0.45, 0.67, 0.37], dtype=np.float32), (mh, mw, 3)).copy()
        real_tundra_barren = np.zeros((mh, mw), dtype=np.float32)

    # Snow & alpine frost: real glaciers + real SRTM high-elevation snowline + real northern
    # tundra/Nordic/Hokkaido/Antarctic snow (shaped by elevation & NE2 tundra, not harsh bars)
    alt_snow_thresh = 0.13 + 0.43 * (1.0 - smoothstep(26.0, 62.0, abs_lat))
    alt_snow = smoothstep(alt_snow_thresh - 0.08, alt_snow_thresh + 0.10, elev)

    alt_rock_thresh = alt_snow_thresh - 0.13
    alt_rock = smoothstep(alt_rock_thresh - 0.06, alt_rock_thresh + 0.08, elev)

    continental = smoothstep(18.0, 70.0, lon)
    arctic_snow_lat = 64.0 - 5.2 * continental
    # Elevation lowers the Nordic/Arctic snowline naturally (fjells & plateaus snowy, warm coasts green)
    arctic_snow = smoothstep(
        arctic_snow_lat - 2.4,
        arctic_snow_lat + 2.4,
        lat + elev * 14.0 + wobble * 0.75,
    )
    antarctic_snow = smoothstep(-61.0, -66.5, lat + wobble * 0.5)
    hokkaido_snow = (
        smoothstep(42.0, 43.6, lat + elev * 6.0 + wobble * 0.4)
        * (1.0 - smoothstep(45.8, 48.0, lat + wobble * 0.4))
        * smoothstep(139.0, 141.5, lon + wobble * 0.5)
        * (1.0 - smoothstep(146.0, 148.0, lon))
        * 0.72
    )

    snow_field = np.clip(
        np.maximum.reduce([
            glac_soft * 1.25,
            alt_snow,
            real_tundra_barren * 0.92,
            arctic_snow * 0.88,
            antarctic_snow * 1.15,
            cold_soft * 0.82,
            hokkaido_snow,
        ])
        + (n2 - 0.5) * 0.08,
        0.0,
        1.0,
    )

    c_rock = np.array([0.56, 0.53, 0.57], dtype=np.float32)
    c_frost = np.array([0.78, 0.88, 0.93], dtype=np.float32)
    c_snow = np.array([0.92, 0.96, 0.98], dtype=np.float32)
    c_snow_hi = np.array([0.97, 0.99, 1.00], dtype=np.float32)

    w_rk = np.clip(alt_rock * 0.75, 0.0, 1.0)[..., None]
    rgb = rgb * (1.0 - w_rk) + c_rock * w_rk

    w_fr = cel_band(snow_field, 0.42, 0.05)[..., None]
    w_sn = cel_band(snow_field, 0.58, 0.05)[..., None]
    w_hi = cel_band(snow_field, 0.82, 0.05)[..., None]
    rgb = rgb * (1.0 - w_fr) + c_frost * w_fr
    rgb = rgb * (1.0 - w_sn) + c_snow * w_sn
    rgb = rgb * (1.0 - w_hi) + c_snow_hi * w_hi

    # 2.5D Relief Shader: Imhof/toon northwest sun lighting + ray-marched cast shadows
    gy, gx = np.gradient(h_relief)
    z_exag = 13.5 * (mw / 2880.0)
    nx = -gx * z_exag
    ny = -gy * z_exag
    nz = np.ones_like(nx)
    nlen = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    nx /= nlen
    ny /= nlen
    nz /= nlen

    lx, ly, lz = -0.60, -0.58, 0.55
    ndotl = np.clip(nx * lx + ny * ly + nz * lz, 0.0, 1.0)
    toon_lit = 0.65 * ndotl + 0.35 * (
        0.25 + 0.35 * smoothstep(0.32, 0.42, ndotl) + 0.40 * smoothstep(0.62, 0.72, ndotl)
    )
    slope_mag = np.clip(np.sqrt(gx * gx + gy * gy) * z_exag * 1.1, 0.0, 1.0)

    shadow = np.zeros((mh, mw), dtype=np.float32)
    sun_slope = 0.036 * (2880.0 / mw)
    for step in range(1, 22):
        shifted = np.zeros_like(h_relief)
        shifted[step:, step:] = h_relief[:-step, :-step]
        occl = shifted - step * sun_slope - h_relief
        shadow = np.maximum(shadow, np.clip(occl * 7.0, 0.0, 1.0))
    shadow = box_blur(shadow, radius=1, passes=1) * 0.58

    sun_tint = np.array([1.08, 1.04, 0.94], dtype=np.float32)
    sh_tint = np.array([0.46, 0.52, 0.70], dtype=np.float32)
    relief_mix = np.clip(np.maximum(slope_mag * 1.15, shadow), 0.0, 1.0)
    lit_factor = np.clip(toon_lit * (1.0 - shadow * 0.72), 0.0, 1.0)[..., None]
    shaded_rgb = rgb * (sh_tint * (1.0 - lit_factor) + sun_tint * lit_factor)
    rgb = rgb * (1.0 - relief_mix[..., None]) + shaded_rgb * relief_mix[..., None]

    ridge_hi = np.clip((ndotl - 0.78) * 3.8, 0.0, 1.0) * smoothstep(0.18, 0.45, h_relief) * 0.28
    rgb = np.clip(rgb + ridge_hi[..., None], 0.0, 1.0)
    rgb = np.clip(rgb + ((n3 - 0.5) * 0.025)[..., None], 0.0, 1.0)

    # Exact back-to-front 2.5D vertical mountain extrusion (disabled in equirectangular
    # globe mode so surface geography aligns 1:1 with spherical coordinates & water mask)
    out_rgb = rgb.copy()
    out_alpha = land_mask.copy()

    if not vp.equirectangular:
        max_lift = max(8, int(round(20.0 * (mw / 2880.0))))
        lift = np.round(np.clip(h_relief * max_lift, 0.0, max_lift)).astype(np.int32)
        lift[land_mask < 0.45] = 0

        cliff_rgb = np.clip(
            rgb * np.array([0.62, 0.64, 0.74], dtype=np.float32)
            + np.array([0.05, 0.06, 0.10], dtype=np.float32),
            0.0,
            1.0,
        )

        for s in range(1, max_lift + 1):
            src_lift = lift[s:, :]
            hit = src_lift >= s
            if not np.any(hit):
                continue
            is_crest = src_lift == s
            src_col = np.where(is_crest[..., None], rgb[s:, :], cliff_rgb[s:, :])
            dst_slice = out_rgb[:-s, :]
            dst_a = out_alpha[:-s, :]
            dst_slice[hit] = src_col[hit]
            dst_a[hit] = np.maximum(dst_a[hit], land_mask[s:, :][hit])

    a_clamped = np.clip(out_alpha, 0.0, 1.0)
    premul = np.clip(out_rgb * a_clamped[..., None], 0.0, 1.0)
    bgra = np.empty((mh, mw, 4), dtype=np.uint8)
    bgra[..., 0] = (premul[..., 2] * 255.0).astype(np.uint8)
    bgra[..., 1] = (premul[..., 1] * 255.0).astype(np.uint8)
    bgra[..., 2] = (premul[..., 0] * 255.0).astype(np.uint8)
    bgra[..., 3] = (a_clamped * 255.0).astype(np.uint8)

    return cairo.ImageSurface.create_for_data(
        bytearray(bgra.tobytes()),
        cairo.FORMAT_ARGB32,
        mw,
        mh,
        mw * 4,
    )


def render_night_map(
    vp: Viewport,
    nw: int,
    nh: int,
    land_mask: np.ndarray,
    lake_rings: Sequence[List[List[float]]],
    trunk_hwys: Sequence[List[List[float]]],
    major_rails: Sequence[List[List[float]]],
    urban_areas_path: Optional[Path],
    populated_places_path: Optional[Path],
    out_path: Path,
) -> None:
    """Render RGBA night-lights + water-mask texture for the live 3D globe shader.

    RGB: warm illustrated golden-amber city lights & illuminated corridors.
    A:   water/ocean mask (255 = ocean/lakes for solar specular glint, 0 = land).
    """
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, nw, nh)
    cr = cairo.Context(surf)
    cr.set_antialias(cairo.ANTIALIAS_BEST)
    cr.set_source_rgba(0.0, 0.0, 0.0, 1.0)
    cr.paint()

    sx = nw / float(vp.width)
    nscale = nw / 2048.0

    # 1. Soft illuminated highway & railway corridors linking cities
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    if trunk_hwys:
        for line in trunk_hwys:
            if len(line) < 2:
                continue
            prev_px, prev_py = vp.project(line[0][0], line[0][1])
            prev_px *= sx
            prev_py *= sx
            cr.move_to(prev_px, prev_py)
            jlim = nw * 0.35
            for pt in line[1:]:
                px, py = vp.project(pt[0], pt[1])
                px *= sx
                py *= sx
                if abs(px - prev_px) > jlim:
                    cr.move_to(px, py)
                else:
                    cr.line_to(px, py)
                prev_px, prev_py = px, py
        cr.set_source_rgba(0.95, 0.56, 0.16, 0.16)
        cr.set_line_width(1.15 * nscale)
        cr.stroke()

    if major_rails:
        for line in major_rails:
            if len(line) < 2:
                continue
            prev_px, prev_py = vp.project(line[0][0], line[0][1])
            prev_px *= sx
            prev_py *= sx
            cr.move_to(prev_px, prev_py)
            jlim = nw * 0.35
            for pt in line[1:]:
                px, py = vp.project(pt[0], pt[1])
                px *= sx
                py *= sx
                if abs(px - prev_px) > jlim:
                    cr.move_to(px, py)
                else:
                    cr.line_to(px, py)
                prev_px, prev_py = px, py
        cr.set_source_rgba(0.96, 0.62, 0.22, 0.14)
        cr.set_line_width(0.95 * nscale)
        cr.stroke()

    # 2. Real metropolitan & urban area footprints (Natural Earth 1:10m)
    if urban_areas_path is not None and urban_areas_path.is_file():
        ua_data = json.loads(urban_areas_path.read_text(encoding="utf-8"))
        for feat in ua_data.get("features") or []:
            for ring in iter_rings(feat.get("geometry") or {}):
                trace_ring(cr, ring, vp, scale_xy=sx)
        cr.set_source_rgba(1.0, 0.70, 0.24, 0.52)
        cr.fill()

    # 3. Populated places scaled by log10(population) with warm golden-white cores
    if populated_places_path is not None and populated_places_path.is_file():
        pp_data = json.loads(populated_places_path.read_text(encoding="utf-8"))
        cr.set_operator(cairo.OPERATOR_ADD)
        for feat in pp_data.get("features") or []:
            geom = feat.get("geometry") or {}
            if geom.get("type") != "Point":
                continue
            coords = geom.get("coordinates") or []
            if len(coords) < 2:
                continue
            props = feat.get("properties") or {}
            pop = float(props.get("pop_max") or props.get("POP_MAX") or 10000.0)
            t = max(0.0, min(1.0, (math.log10(max(pop, 4000.0)) - 3.6) / 3.9))
            rad = (0.9 + 4.4 * (t ** 1.15)) * nscale
            strength = 0.28 + 0.72 * t
            px, py = vp.project(coords[0], coords[1])
            px *= sx
            py *= sx
            pat = cairo.RadialGradient(px, py, 0.0, px, py, rad)
            pat.add_color_stop_rgba(0.0, 1.0, 0.94, 0.70, strength)
            pat.add_color_stop_rgba(0.35, 1.0, 0.68, 0.24, strength * 0.65)
            pat.add_color_stop_rgba(1.0, 0.95, 0.45, 0.08, 0.0)
            cr.set_source(pat)
            cr.arc(px, py, rad, 0.0, 2.0 * math.pi)
            cr.fill()
        cr.set_operator(cairo.OPERATOR_OVER)

    surf.flush()
    stride = surf.get_stride()
    raw = np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((nh, stride // 4, 4))[:, :nw, :]
    crisp = np.stack(
        [raw[..., 2], raw[..., 1], raw[..., 0]], axis=-1
    ).astype(np.float32) / 255.0

    # Multi-radius bloom with gentle photographic tone-map so dense metro areas stay crisp
    r_mid = max(2, int(round(2.5 * nscale)))
    r_wide = max(4, int(round(6.5 * nscale)))
    bloom_mid = np.stack([box_blur(crisp[..., c], radius=r_mid, passes=2) for c in range(3)], axis=-1)
    bloom_wide = np.stack([box_blur(crisp[..., c], radius=r_wide, passes=2) for c in range(3)], axis=-1)

    raw_glow = crisp * 0.68 + bloom_mid * 0.60 + bloom_wide * 0.30
    glow = np.clip(raw_glow / (1.0 + 0.55 * raw_glow), 0.0, 1.0)
    # Keep glow concentrated on land with soft harbor spill near coastal cities
    land_halo = np.clip(box_blur(land_mask, radius=max(2, int(round(3.0 * nscale))), passes=1) * 1.4, 0.0, 1.0)
    glow *= land_halo[..., None]

    # Alpha = crisp water mask (ocean + lakes) for live solar specular glint
    lake_mask = rasterize_mask(lake_rings, vp, nw, nh) if lake_rings else np.zeros((nh, nw), dtype=np.float32)
    water_mask = np.clip((1.0 - land_mask) + lake_mask, 0.0, 1.0)

    rgba = np.empty((nh, nw, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(glow[..., 0] * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba[..., 1] = np.clip(glow[..., 1] * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba[..., 2] = np.clip(glow[..., 2] * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba[..., 3] = np.clip(water_mask * 255.0, 0.0, 255.0).astype(np.uint8)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(out_path, format="PNG", optimize=False)


def render_map(
    countries_path: Path,
    out_path: Path,
    width: int,
    height: Optional[int],
    railroads_path: Optional[Path] = None,
    extra_railroads_path: Optional[Path] = None,
    roads_path: Optional[Path] = None,
    rivers_path: Optional[Path] = None,
    lakes_path: Optional[Path] = None,
    geog_polys_path: Optional[Path] = None,
    glaciers_path: Optional[Path] = None,
    bathymetry_path: Optional[Path] = None,
    dem_path: Optional[Path] = None,
    landcover_path: Optional[Path] = None,
    urban_areas_path: Optional[Path] = None,
    populated_places_path: Optional[Path] = None,
    night_output_path: Optional[Path] = None,
    equirectangular: bool = False,
    margin_x: float = 0.060,
    margin_y: float = 0.075,
) -> None:
    data = json.loads(countries_path.read_text(encoding="utf-8"))
    features = data.get("features") or []

    all_rings: List[List[List[float]]] = []
    if equirectangular:
        for feat in features:
            geom = feat.get("geometry") or {}
            for ring in iter_rings(geom):
                all_rings.append(ring)
        if height is None or height <= 0:
            height = max(1, width // 2)
        vp = Viewport(-180.0, 180.0, -90.0, 90.0, width, height, equirectangular=True)
        visible_rings = all_rings
    else:
        # 1. Exact Bimodal S-Curve Cylindrical bounding hull of the 10 core countries
        found = set()
        min_x = float("inf")
        max_x = float("-inf")
        min_y = float("inf")
        max_y = float("-inf")

        hull_rings: List[List[List[float]]] = []
        iceland_rings: List[List[List[float]]] = []

        for feat in features:
            props = feat.get("properties") or {}
            iso = props.get("ADM0_A3") or props.get("ISO_A3") or ""
            geom = feat.get("geometry") or {}
            is_hull = iso in HULL_ISO3
            if is_hull:
                found.add(iso)
            for ring in iter_rings(geom):
                all_rings.append(ring)
                if iso == "ISL":
                    iceland_rings.append(ring)
                if is_hull and ring_in_core(iso, ring):
                    for pt in ring:
                        rx, ry = project_raw(pt[0], pt[1])
                        if rx < min_x:
                            min_x = rx
                        if rx > max_x:
                            max_x = rx
                        if ry < min_y:
                            min_y = ry
                        if ry > max_y:
                            max_y = ry
                    hull_rings.append(ring)

        missing = HULL_ISO3 - found
        if missing:
            raise ValueError(f"Missing target countries in GeoJSON: {sorted(missing)}")

        # Add clean margins on all sides while keeping the left edge strictly east of Iceland
        span_x = max_x - min_x
        span_y = max_y - min_y
        bx0 = min_x - span_x * margin_x
        iceland_east_x = max(
            (project_raw(pt[0], pt[1])[0] for r in iceland_rings for pt in r),
            default=float("-inf"),
        )
        # Keep well east of Iceland's easternmost cape so neither land nor surf glow enters frame
        min_allowed_x0 = project_raw(-12.3, 65.0)[0]
        if iceland_east_x > float("-inf"):
            bx0 = max(bx0, iceland_east_x + 1.35, min_allowed_x0)
        # Cap the right edge just east of Sapporo (141.35E) and Honshu (141.99E)
        # so eastern Hokkaido, Kurils, Guam, and Marianas stay out of frame.
        max_allowed_x1 = project_raw(142.4, 43.0)[0]
        bx1 = min(max_x + span_x * margin_x, max_allowed_x1)
        by0 = min_y - span_y * margin_y
        by1 = max_y + span_y * margin_y

        if height is None or height <= 0:
            height = max(1, int(round(width * (by1 - by0) / (bx1 - bx0))))

        vp = Viewport(bx0, bx1, by0, by1, width, height)

        eps = 1e-3
        for ring in hull_rings:
            for pt in ring:
                px, py = vp.project(pt[0], pt[1])
                if not (-eps <= px <= width + eps and -eps <= py <= height + eps):
                    raise ValueError(f"Target country point outside canvas: ({px}, {py}) from {pt}")

        # Guarantee Sapporo (141.35E, 43.06N) stays cleanly inside frame
        sap_x, sap_y = vp.project(141.35, 43.06)
        if not (0.0 <= sap_x <= width and 0.0 <= sap_y <= height):
            raise ValueError(f"Sapporo outside canvas: ({sap_x}, {sap_y})")

        # Guarantee zero pixels of Iceland appear in frame
        for ring in iceland_rings:
            for pt in ring:
                px, py = vp.project(pt[0], pt[1])
                if px > -12.0 * (width / 1920.0) and 0.0 <= py <= height:
                    raise ValueError(f"Iceland point leaked into frame: ({px}, {py}) from {pt}")

        visible_rings = [
            ring for ring in all_rings
            if any(vp.in_view(pt[0], pt[1]) for pt in ring)
        ]

    desert_rings: List[List[List[float]]] = []
    cold_rings: List[List[List[float]]] = []
    if geog_polys_path is not None and geog_polys_path.is_file():
        gp_data = json.loads(geog_polys_path.read_text(encoding="utf-8"))
        for feat in gp_data.get("features") or []:
            props = feat.get("properties") or {}
            cls = props.get("FEATURECLA") or props.get("featurecla") or ""
            name = props.get("NAME") or props.get("name") or ""
            rings_in_view = [
                r for r in iter_rings(feat.get("geometry") or {})
                if any(vp.raw_in_view(*project_raw(pt[0], pt[1]), pad=0.08) for pt in r[::max(1, len(r) // 10)])
            ]
            if not rings_in_view:
                continue
            if cls == "Desert" or name in EXTRA_ARID_NAMES:
                desert_rings.extend(rings_in_view)
            if cls == "Tundra" or name in COLD_REGION_NAMES:
                cold_rings.extend(rings_in_view)

    glacier_rings: List[List[List[float]]] = []
    if glaciers_path is not None and glaciers_path.is_file():
        gl_data = json.loads(glaciers_path.read_text(encoding="utf-8"))
        for feat in gl_data.get("features") or []:
            for r in iter_rings(feat.get("geometry") or {}):
                if any(vp.raw_in_view(*project_raw(pt[0], pt[1]), pad=0.05) for pt in r[::max(1, len(r) // 8)]):
                    glacier_rings.append(r)

    lake_rings: List[List[List[float]]] = []
    if lakes_path is not None and lakes_path.is_file():
        lk_data = json.loads(lakes_path.read_text(encoding="utf-8"))
        for feat in lk_data.get("features") or []:
            for r in iter_rings(feat.get("geometry") or {}):
                if any(vp.raw_in_view(*project_raw(pt[0], pt[1]), pad=0.05) for pt in r):
                    lake_rings.append(r)

    mw = max(720, width // 2)
    mh = max(420, height // 2)
    land_mask = rasterize_mask(visible_rings, vp, mw, mh)
    desert_mask = rasterize_mask(desert_rings, vp, mw, mh) if desert_rings else np.zeros((mh, mw), dtype=np.float32)
    cold_mask = rasterize_mask(cold_rings, vp, mw, mh) if cold_rings else np.zeros((mh, mw), dtype=np.float32)
    glacier_mask = rasterize_mask(glacier_rings, vp, mw, mh) if glacier_rings else np.zeros((mh, mw), dtype=np.float32)

    terrain_surf = build_25d_terrain_surface(
        vp, mw, mh, land_mask, desert_mask, cold_mask, glacier_mask, dem_path, landcover_path
    )

    scale = (width / 1920.0) * (0.62 if equirectangular else 1.0)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    cr = cairo.Context(surface)
    cr.set_antialias(cairo.ANTIALIAS_BEST)

    # 2. Illustrated Ocean: turquoise continental shelf + deep marine blue
    shallow_grad = cairo.LinearGradient(0.0, 0.0, 0.0, float(height))
    shallow_grad.add_color_stop_rgb(0.0, 0.21, 0.51, 0.64)
    shallow_grad.add_color_stop_rgb(0.55, 0.19, 0.48, 0.61)
    shallow_grad.add_color_stop_rgb(1.0, 0.17, 0.45, 0.58)
    cr.set_source(shallow_grad)
    cr.paint()

    if bathymetry_path is not None and bathymetry_path.is_file():
        bt_data = json.loads(bathymetry_path.read_text(encoding="utf-8"))
        bathy_rings = []
        for feat in bt_data.get("features") or []:
            for r in iter_rings(feat.get("geometry") or {}):
                if len(r) < 4:
                    continue
                if any(abs(a[0] - b[0]) > 90.0 for a, b in zip(r, r[1:])):
                    continue
                if any(vp.raw_in_view(*project_raw(pt[0], pt[1]), pad=0.06) for pt in r[::max(1, len(r) // 10)]):
                    bathy_rings.append(r)
        for r in bathy_rings:
            trace_ring(cr, r, vp)
        deep_grad = cairo.LinearGradient(0.0, 0.0, 0.0, float(height))
        deep_grad.add_color_stop_rgb(0.0, 0.11, 0.29, 0.43)
        deep_grad.add_color_stop_rgb(0.55, 0.10, 0.26, 0.39)
        deep_grad.add_color_stop_rgb(1.0, 0.08, 0.22, 0.35)
        cr.set_source(deep_grad)
        cr.fill()

    # 3. Coastal surf bands + 3D board-cutout drop shadow
    for surf_w, surf_a in ((12.0, 0.12), (5.5, 0.22), (2.2, 0.34)):
        for ring in visible_rings:
            trace_ring(cr, ring, vp)
        cr.set_source_rgba(0.60, 0.90, 0.95, surf_a)
        cr.set_line_width(surf_w * scale)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

    cr.save()
    cr.translate(2.8 * scale, 3.4 * scale)
    for ring in visible_rings:
        trace_ring(cr, ring, vp)
    cr.set_source_rgba(0.05, 0.13, 0.21, 0.50)
    cr.fill()
    cr.restore()

    # 4. Composite true 2.5D sculpted terrain
    pat = cairo.SurfacePattern(terrain_surf)
    pat.set_filter(cairo.FILTER_BILINEAR)
    pat.set_matrix(cairo.Matrix(xx=mw / float(width), yy=mh / float(height)))
    cr.set_source(pat)
    cr.paint()

    if glacier_rings:
        cr.save()
        for ring in visible_rings:
            trace_ring(cr, ring, vp)
        cr.clip()
        for r in glacier_rings:
            trace_ring(cr, r, vp)
        cr.set_source_rgba(0.96, 0.99, 1.0, 0.88)
        cr.fill_preserve()
        cr.set_source_rgba(0.55, 0.76, 0.89, 0.62)
        cr.set_line_width(0.85 * scale)
        cr.stroke()
        cr.restore()

    # 5. Crisp uniform country borders + bold cartoon ink coastline
    for ring in visible_rings:
        trace_ring(cr, ring, vp)
    cr.set_source_rgba(0.11, 0.18, 0.25, 0.62)
    cr.set_line_width(1.10 * scale)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.stroke()

    # 6. Major lakes (illustrated cerulean with crisp ink shoreline)
    if lake_rings:
        for ring in lake_rings:
            trace_ring(cr, ring, vp)
        cr.set_source_rgb(0.22, 0.56, 0.75)
        cr.fill_preserve()
        cr.set_source_rgba(0.10, 0.23, 0.34, 0.80)
        cr.set_line_width(0.85 * scale)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

    # 7. Major rivers (Natural Earth 1:50m): cased cerulean ribbons
    if rivers_path is not None and rivers_path.is_file():
        rv_data = json.loads(rivers_path.read_text(encoding="utf-8"))
        major_rivers: List[List[List[float]]] = []
        minor_rivers: List[List[List[float]]] = []
        for feat in rv_data.get("features") or []:
            props = feat.get("properties") or {}
            if props.get("featurecla") == "Lake Centerline":
                continue
            rank = props.get("scalerank")
            is_major = (rank is not None and rank <= 3)
            for line in iter_lines(feat.get("geometry") or {}):
                if not line:
                    continue
                step = max(1, len(line) // 10)
                if not any(vp.raw_in_view(*project_raw(p[0], p[1]), pad=0.05) for p in line[::step]):
                    continue
                if is_major:
                    major_rivers.append(line)
                else:
                    minor_rivers.append(line)

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)

        for line in minor_rivers:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.11, 0.32, 0.49, 0.45)
        cr.set_line_width(1.30 * scale)
        cr.stroke()
        for line in minor_rivers:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.32, 0.72, 0.91, 0.80)
        cr.set_line_width(0.72 * scale)
        cr.stroke()

        for line in major_rivers:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.10, 0.27, 0.44, 0.68)
        cr.set_line_width(2.20 * scale)
        cr.stroke()
        for line in major_rivers:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.36, 0.78, 0.96, 0.94)
        cr.set_line_width(1.28 * scale)
        cr.stroke()

    # 8. Major highways & sea ferries (sleek cased ivory roads)
    trunk_hwys: List[List[List[float]]] = []
    if roads_path is not None and roads_path.is_file():
        rd_data = json.loads(roads_path.read_text(encoding="utf-8"))
        other_hwys: List[List[List[float]]] = []
        ferries: List[List[List[float]]] = []

        for feat in rd_data.get("features") or []:
            props = feat.get("properties") or {}
            rtype = props.get("type") or ""
            if rtype not in ("Major Highway", "Beltway", "Ferry Route"):
                continue
            rank = props.get("scalerank")
            is_trunk = (rank is not None and rank <= 5)
            for line in iter_lines(feat.get("geometry") or {}):
                if not line:
                    continue
                step = max(1, len(line) // 10)
                if not any(vp.raw_in_view(*project_raw(p[0], p[1]), pad=0.05) for p in line[::step]):
                    continue
                if rtype == "Ferry Route":
                    ferries.append(line)
                elif is_trunk:
                    trunk_hwys.append(line)
                else:
                    other_hwys.append(line)

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)

        if ferries:
            cr.set_dash([3.0 * scale, 4.4 * scale])
            for line in ferries:
                trace_line(cr, line, vp)
            cr.set_source_rgba(0.84, 0.94, 0.98, 0.36)
            cr.set_line_width(0.65 * scale)
            cr.stroke()
            cr.set_dash([])

        for line in other_hwys:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.18, 0.22, 0.26, 0.24)
        cr.set_line_width(0.75 * scale)
        cr.stroke()
        for line in other_hwys:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.95, 0.92, 0.80, 0.42)
        cr.set_line_width(0.38 * scale)
        cr.stroke()

        for line in trunk_hwys:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.15, 0.19, 0.24, 0.68)
        cr.set_line_width(1.45 * scale)
        cr.stroke()
        for line in trunk_hwys:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.98, 0.95, 0.82, 0.88)
        cr.set_line_width(0.75 * scale)
        cr.stroke()

    # 9. Global railways (Natural Earth + modern OSM trunk corridors)
    minor_lines: List[List[List[float]]] = []
    major_lines: List[List[List[float]]] = []
    if railroads_path is not None and railroads_path.is_file():
        rr_data = json.loads(railroads_path.read_text(encoding="utf-8"))
        for feat in rr_data.get("features") or []:
            props = feat.get("properties") or {}
            rank = props.get("scalerank")
            is_major = (rank is not None and rank <= 6)
            for line in iter_lines(feat.get("geometry") or {}):
                if not line:
                    continue
                step = max(1, len(line) // 12)
                if not any(vp.raw_in_view(*project_raw(p[0], p[1]), pad=0.05) for p in line[::step]):
                    continue
                if is_major:
                    major_lines.append(line)
                else:
                    minor_lines.append(line)

    if extra_railroads_path is not None and extra_railroads_path.is_file():
        ex_data = json.loads(extra_railroads_path.read_text(encoding="utf-8"))
        for feat in ex_data.get("features") or []:
            for line in iter_lines(feat.get("geometry") or {}):
                if len(line) < 4:
                    continue
                step = max(1, len(line) // 16)
                if not any(vp.raw_in_view(*project_raw(p[0], p[1]), pad=0.05) for p in line[::step]):
                    continue
                major_lines.append(line)

    if minor_lines or major_lines:
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)

        for line in minor_lines:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.20, 0.14, 0.12, 0.30)
        cr.set_line_width(0.62 * scale)
        cr.stroke()
        for line in minor_lines:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.86, 0.42, 0.24, 0.38)
        cr.set_line_width(0.30 * scale)
        cr.stroke()

        for line in major_lines:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.15, 0.11, 0.10, 0.86)
        cr.set_line_width(1.75 * scale)
        cr.stroke()

        for line in major_lines:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.86, 0.33, 0.20, 0.94)
        cr.set_line_width(0.92 * scale)
        cr.stroke()

        cr.set_dash([2.2 * scale, 2.6 * scale])
        for line in major_lines:
            trace_line(cr, line, vp)
        cr.set_source_rgba(0.99, 0.88, 0.60, 0.92)
        cr.set_line_width(0.78 * scale)
        cr.stroke()
        cr.set_dash([])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    surface.write_to_png(str(out_path))

    if night_output_path is not None:
        render_night_map(
            vp,
            mw,
            mh,
            land_mask,
            lake_rings,
            trunk_hwys,
            major_lines,
            urban_areas_path,
            populated_places_path,
            night_output_path,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("geojson", type=Path, help="Path to ne_50m_admin_0_countries.geojson")
    parser.add_argument("output", type=Path, help="Output PNG path")
    parser.add_argument("--railroads", type=Path, default=None, help="Optional ne_10m_railroads.geojson")
    parser.add_argument("--extra-railroads", type=Path, default=None, help="Optional OSM-derived trunk railways GeoJSON")
    parser.add_argument("--roads", type=Path, default=None, help="Optional ne_10m_roads.geojson")
    parser.add_argument("--rivers", type=Path, default=None, help="Optional ne_50m_rivers_lake_centerlines.geojson")
    parser.add_argument("--lakes", type=Path, default=None, help="Optional ne_50m_lakes.geojson")
    parser.add_argument("--geog-polys", type=Path, default=None, help="Optional ne_50m_geography_regions_polys.geojson")
    parser.add_argument("--glaciers", type=Path, default=None, help="Optional ne_50m_glaciated_areas.geojson")
    parser.add_argument("--bathymetry", type=Path, default=None, help="Optional ne_10m_bathymetry_K_200.geojson")
    parser.add_argument("--dem", type=Path, default=None, help="Optional equirectangular global elevation heightmap (NASA SRTM)")
    parser.add_argument("--landcover", type=Path, default=None, help="Optional equirectangular Natural Earth II land-cover raster (.tif or .zip)")
    parser.add_argument("--urban-areas", type=Path, default=None, help="Optional ne_10m_urban_areas.geojson for night city lights")
    parser.add_argument("--populated-places", type=Path, default=None, help="Optional ne_10m_populated_places_simple.geojson for night city lights")
    parser.add_argument("--night-output", type=Path, default=None, help="Optional RGBA night-lights + water-mask PNG output path")
    parser.add_argument("--equirectangular", action="store_true", help="Render full-world [-180..180]x[-90..90] equirectangular texture for live 3D globe")
    parser.add_argument("--width", type=int, default=5760, help="Output width in px (default: 5760)")
    parser.add_argument("--height", type=int, default=0, help="Output height in px (0 = exact padded hull aspect ratio)")
    args = parser.parse_args()
    render_map(
        args.geojson,
        args.output,
        args.width,
        args.height,
        railroads_path=args.railroads,
        extra_railroads_path=args.extra_railroads,
        roads_path=args.roads,
        rivers_path=args.rivers,
        lakes_path=args.lakes,
        geog_polys_path=args.geog_polys,
        glaciers_path=args.glaciers,
        bathymetry_path=args.bathymetry,
        dem_path=args.dem,
        landcover_path=args.landcover,
        urban_areas_path=args.urban_areas,
        populated_places_path=args.populated_places,
        night_output_path=args.night_output,
        equirectangular=args.equirectangular,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
