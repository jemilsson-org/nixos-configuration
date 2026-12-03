"""Render a high-resolution 2.5D game-board cartoon vector-art map of Eurasia.

Projection ("Bimodal Cylindrical Focus"):
  - Strictly cylindrical (X depends only on longitude, Y only on latitude), so
    North is EXACTLY straight up everywhere (Sweden, Thailand, Portugal, Japan).
  - Smooth bimodal horizontal focus gives generous scale to Europe and
    Southeast/East Asia (Thailand, Laos, Singapore, Philippines, Japan) while
    gently compressing the sparse Central Asian interior -- equalizing visual
    rail-network density while keeping shapes natural (~0.97 aspect ratio in
    Thailand, ~1.34 in Europe, ~1.04 in Japan).
  - Framed with zero margins to the exact hull of the 9 core countries
    (Portugal, Ireland, Norway, Sweden, UAE, Thailand, Philippines, Singapore,
    Japan; distant minor island groups excluded).

Visual layers (bottom to top):
  1. Illustrated two-tone ocean (turquoise shelf + deep marine sea), concave
     cartoon wave ripples, Arctic sea-ice floes, and 3 miniature ocean ships.
  2. Coastal surf bands + 3D board-cutout drop shadow under landmasses.
  3. True 2.5D sculpted terrain from NASA SRTM+RAMP2 (21600x10800):
     cel-shaded climate biomes (snowy Arctic/Nordics/Tibet/Alps/Fuji, boreal
     taiga, emerald meadows, Mediterranean olive, golden deserts, tropical
     jungle) + Imhof/toon normal lighting + ray-marched cast shadows + exact
     back-to-front 2.5D vertical mountain extrusion with shaded cliff walls.
  4. Uniform crisp country borders (no special highlight for hull countries),
     glaciers, cartoon sand dunes, and clustered biome tree groves (snowy
     pines, broadleaf woodlands, outlined tropical palms).
  5. Illustrated cerulean lakes and cased major rivers.
  6. Sleek cased highways (E4, E18, trunks + dashed ferries) and classic
     alternating-sleeper railways (Natural Earth + modern OSM trunk corridors).
  7. Hand-crafted game-board miniature landmarks for famous places across
     Eurasia (Eiffel Tower, Big Ben, Belém Tower, Stave Church, Gamla Stan
     spire, Colosseum, Parthenon, Alpine Castle, St. Basil's, Hagia Sophia,
     Pyramids, Burj Khalifa, Samarkand Dome, Taj Mahal, Potala Palace, Great
     Wall, Temple of Heaven, Bangkok Golden Wat, Angkor Wat, Marina Bay Sands,
     Mayon Volcano, Seoul Gate, Mt. Fuji + Red Torii).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import cairo
import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None

# Countries whose core territories constrain the exact zero-margin bounding hull
HULL_ISO3 = {
    "PRT",  # Portugal
    "IRL",  # Ireland
    "NOR",  # Norway
    "SWE",  # Sweden
    "ARE",  # United Arab Emirates
    "THA",  # Thailand
    "PHL",  # Philippines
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
    "ARE": (51.0, 57.0, 22.0, 26.5),
    "THA": (97.0, 106.0, 5.5, 20.6),
    "PHL": (116.5, 127.0, 4.5, 21.5),
    "SGP": (103.5, 104.2, 1.1, 1.5),
    "JPN": (128.0, 146.5, 30.0, 46.0),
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
#   - X depends only on lon, Y = -Y_base(lat) + y_shift(lon) -> dX/dlat == 0,
#     so North is strictly vertical up at every single point (Sweden, Thailand, etc.).
#   - Smooth flat-plateau S-shift aligns Europe (left) horizontally with SE/East
#     Asia (right), cropping away the huge empty Sahara/Africa (bottom-left) and
#     Arctic Siberia (top-right) corners while keeping ~0 shear in Europe & SE Asia.
# ---------------------------------------------------------------------------
def _sx_density(lon: float) -> float:
    return (
        0.92
        + 0.40 * math.exp(-((lon - 10.0) / 22.0) ** 2)   # Europe focus
        + 0.56 * math.exp(-((lon - 108.0) / 26.0) ** 2)  # SE / East Asia focus
        - 0.24 * math.exp(-((lon - 64.0) / 18.0) ** 2)   # Gentle Central Asia compression
    )


def _sy_density(lat: float) -> float:
    clamped = max(-82.0, min(82.0, lat))
    return (
        1.0 / math.cos(math.radians(0.84 * clamped))
        + 0.36 * math.exp(-((clamped - 14.0) / 14.0) ** 2)  # Tropical SE Asia boost
    )


def _y_shift_scalar(lon: float) -> float:
    # Flat across Europe (lon < 25) and SE/East Asia (lon > 95); smooth diagonal lift across middle
    return -14.8 * math.tanh((lon - 56.0) / 26.0)


def _y_shift_array(lon: np.ndarray) -> np.ndarray:
    return (-14.8 * np.tanh((lon - 56.0) / 26.0)).astype(np.float64)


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
    """Maps raw projected coordinates to pixel coordinates."""

    def __init__(
        self,
        min_x: float,
        max_x: float,
        min_y: float,
        max_y: float,
        width: int,
        height: int,
        margin_frac: float = 0.0,
    ) -> None:
        self.width = width
        self.height = height
        span_x = max_x - min_x
        span_y = max_y - min_y
        pad_x = span_x * margin_frac
        pad_y = span_y * margin_frac
        bx0, bx1 = min_x - pad_x, max_x + pad_x
        by0, by1 = min_y - pad_y, max_y + pad_y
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

    def project_raw(self, rx: float, ry: float) -> Tuple[float, float]:
        return (rx - self.x0) * self.scale, (ry - self.y0) * self.scale

    def project(self, lon_deg: float, lat_deg: float) -> Tuple[float, float]:
        rx, ry = project_raw(lon_deg, lat_deg)
        return self.project_raw(rx, ry)

    def raw_in_view(self, rx: float, ry: float, pad: float = 0.08) -> bool:
        dx = (self.x1 - self.x0) * pad
        dy = (self.y1 - self.y0) * pad
        return (self.x0 - dx <= rx <= self.x1 + dx) and (self.y0 - dy <= ry <= self.y1 + dy)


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
    prev_px, prev_py = vp.project(ring[0][0], ring[0][1])
    prev_px *= scale_xy
    prev_py *= scale_xy
    cr.move_to(prev_px, prev_py)
    jump_limit = vp.width * scale_xy * 0.45
    jumped = False
    for pt in ring[1:]:
        px, py = vp.project(pt[0], pt[1])
        px *= scale_xy
        py *= scale_xy
        if abs(px - prev_px) > jump_limit:
            cr.move_to(px, py)
            jumped = True
        else:
            cr.line_to(px, py)
        prev_px, prev_py = px, py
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
        cx0 = max(0, int(math.floor((lon_min + 180.0) / 360.0 * dw)))
        cx1 = min(dw, int(math.ceil((lon_max + 180.0) / 360.0 * dw)) + 2)
        cy0 = max(0, int(math.floor((90.0 - lat_max) / 180.0 * dh)))
        cy1 = min(dh, int(math.ceil((90.0 - lat_min) / 180.0 * dh)) + 2)
        crop = np.asarray(im.crop((cx0, cy0, cx1, cy1)).convert("L"), dtype=np.float32)

    fx = np.clip((lon_2d + 180.0) / 360.0 * dw - cx0, 0.0, crop.shape[1] - 1.001)
    fy = np.clip((90.0 - lat_2d) / 180.0 * dh - cy0, 0.0, crop.shape[0] - 1.001)

    x0 = np.floor(fx).astype(np.int32)
    y0 = np.floor(fy).astype(np.int32)
    dx = fx - x0
    dy = fy - y0

    v00 = crop[y0, x0]
    v10 = crop[y0, x0 + 1]
    v01 = crop[y0 + 1, x0]
    v11 = crop[y0 + 1, x0 + 1]
    val = (v00 * (1.0 - dx) + v10 * dx) * (1.0 - dy) + (v01 * (1.0 - dx) + v11 * dx) * dy
    return np.clip((val - 12.5) / 242.5, 0.0, 1.0)


def build_25d_terrain_surface(
    vp: Viewport,
    mw: int,
    mh: int,
    land_mask: np.ndarray,
    desert_mask: np.ndarray,
    cold_mask: np.ndarray,
    glacier_mask: np.ndarray,
    dem_path: Optional[Path],
) -> Tuple[cairo.ImageSurface, Dict[str, np.ndarray]]:
    """Build cel-shaded biome canvas + true 2.5D extruded relief with cast shadows."""
    rx_1d = vp.x0 + (np.arange(mw, dtype=np.float64) + 0.5) * (vp.x1 - vp.x0) / mw
    ry_1d = vp.y0 + (np.arange(mh, dtype=np.float64) + 0.5) * (vp.y1 - vp.y0) / mh
    lon, lat = inverse_raw_grid(rx_1d, ry_1d)

    # Multi-octave organic wobble for hand-painted cel biome contours
    n1 = smooth_noise(mh, mw, 13, 22, seed=101)
    n2 = smooth_noise(mh, mw, 28, 48, seed=202)
    n3 = smooth_noise(mh, mw, 64, 110, seed=303)
    fbm = 0.55 * n1 + 0.30 * n2 + 0.15 * n3
    wobble = (fbm - 0.5) * 6.0

    # Sample real NASA SRTM elevation heightmap (0..1)
    if dem_path is not None and dem_path.is_file():
        elev_raw = sample_srtm_dem(dem_path, lon, lat) * land_mask
        # Light denoise so plains are clean while Alpine/Himalayan/Norwegian ridges stay crisp
        elev = box_blur(elev_raw, radius=1, passes=1) * (land_mask > 0.25)
    else:
        elev = np.zeros((mh, mw), dtype=np.float32)

    # Nonlinear relief shaping: brings out Alps, Norway Fjells, Caucasus, Fuji, Thai hills & Himalayas
    h_relief = np.power(np.clip(elev, 0.0, 1.0), 0.78)

    blur_r = max(6, mw // 160)
    desert_soft = box_blur(desert_mask, radius=blur_r, passes=2)
    cold_soft = box_blur(cold_mask, radius=blur_r, passes=2)
    glac_soft = box_blur(glacier_mask, radius=2, passes=1)

    # Climate potentials
    sahara_arabia = (
        smoothstep(13.5, 19.5, lat + wobble * 0.55)
        * (1.0 - smoothstep(31.5, 36.5, lat + wobble * 0.55))
        * (1.0 - smoothstep(55.5, 65.5, lon + wobble))
    )
    central_asia_arid = (
        smoothstep(35.0, 41.0, lat + wobble * 0.5)
        * (1.0 - smoothstep(46.0, 51.0, lat + wobble * 0.5))
        * smoothstep(51.0, 58.0, lon + wobble)
        * (1.0 - smoothstep(106.0, 114.0, lon + wobble))
    )
    arid_field = np.clip(
        np.maximum(desert_soft * 1.15, np.maximum(sahara_arabia * 0.90, central_asia_arid * 0.72))
        + (n2 - 0.5) * 0.14,
        0.0,
        1.0,
    )

    monsoon_east = smoothstep(70.0, 82.0, lon + wobble * 0.8)
    tropical_field = np.clip(
        (1.0 - smoothstep(19.5, 27.5, lat + wobble * 0.6))
        * (0.35 + 0.65 * monsoon_east)
        * (1.0 - arid_field * 0.95)
        + (n2 - 0.5) * 0.10,
        0.0,
        1.0,
    )

    med_field = np.clip(
        smoothstep(34.5, 38.0, lat + wobble * 0.45)
        * (1.0 - smoothstep(42.5, 46.0, lat + wobble * 0.45))
        * (1.0 - smoothstep(31.0, 42.0, lon + wobble))
        * (1.0 - arid_field * 0.75)
        + (n2 - 0.5) * 0.10,
        0.0,
        1.0,
    )

    continental = smoothstep(18.0, 70.0, lon)
    taiga_south = 55.0 - 4.8 * continental
    taiga_north = 64.5 - 5.2 * continental
    taiga_field = np.clip(
        smoothstep(taiga_south - 3.0, taiga_south + 2.5, lat + wobble * 0.7)
        * (1.0 - smoothstep(taiga_north - 1.5, taiga_north + 3.0, lat + wobble * 0.7))
        + (n2 - 0.5) * 0.10,
        0.0,
        1.0,
    )

    # Snow cover: real SRTM altitude snowline + Nordic/Arctic winter snow + glaciers
    scandi_mtn_snow = (
        smoothstep(58.8, 61.5, lat + wobble * 0.4)
        * smoothstep(4.0, 6.8, lon)
        * (1.0 - smoothstep(16.5, 21.5, lon))
        * 0.82
    )
    hokkaido_snow = (
        smoothstep(41.8, 43.5, lat + wobble * 0.4)
        * (1.0 - smoothstep(45.8, 48.2, lat + wobble * 0.4))
        * smoothstep(138.8, 141.5, lon + wobble * 0.5)
        * (1.0 - smoothstep(146.0, 148.0, lon))
        * 0.78
    )
    arctic_snow_lat = 63.0 - 5.6 * continental
    arctic_snow = smoothstep(arctic_snow_lat - 2.0, arctic_snow_lat + 2.0, lat + wobble * 0.75)

    # Altitude-driven real snowcap threshold: lower in Scandinavia/Alps, higher in Himalayas/Fuji
    alt_snow_thresh = 0.14 + 0.42 * (1.0 - smoothstep(26.0, 62.0, lat))
    alt_snow = smoothstep(alt_snow_thresh - 0.08, alt_snow_thresh + 0.10, elev)

    # Exposed alpine rocky ridges just below snowline
    alt_rock_thresh = alt_snow_thresh - 0.14
    alt_rock = smoothstep(alt_rock_thresh - 0.06, alt_rock_thresh + 0.08, elev)

    snow_field = np.clip(
        np.maximum.reduce([
            arctic_snow,
            cold_soft * 0.92,
            glac_soft * 1.20,
            scandi_mtn_snow,
            hokkaido_snow,
            alt_snow,
        ])
        + (n2 - 0.5) * 0.10,
        0.0,
        1.0,
    )

    # Rich game-board gouache palette (warm sunlit storybook colors)
    c_meadow = np.array([0.45, 0.67, 0.37], dtype=np.float32)
    c_meadow_hi = np.array([0.54, 0.73, 0.42], dtype=np.float32)
    c_med = np.array([0.71, 0.73, 0.42], dtype=np.float32)
    c_taiga = np.array([0.27, 0.50, 0.36], dtype=np.float32)
    c_taiga_dk = np.array([0.21, 0.43, 0.33], dtype=np.float32)
    c_jungle = np.array([0.21, 0.59, 0.34], dtype=np.float32)
    c_jungle_dp = np.array([0.16, 0.50, 0.29], dtype=np.float32)
    c_steppe = np.array([0.80, 0.72, 0.45], dtype=np.float32)
    c_desert = np.array([0.90, 0.74, 0.46], dtype=np.float32)
    c_desert_dp = np.array([0.83, 0.63, 0.37], dtype=np.float32)
    c_rock = np.array([0.56, 0.53, 0.57], dtype=np.float32)
    c_frost = np.array([0.78, 0.88, 0.93], dtype=np.float32)
    c_snow = np.array([0.92, 0.96, 0.98], dtype=np.float32)
    c_snow_hi = np.array([0.97, 0.99, 1.00], dtype=np.float32)

    patch = cel_band(n2, 0.52, 0.06)[..., None]
    rgb = c_meadow * (1.0 - patch) + c_meadow_hi * patch

    w = cel_band(med_field, 0.45, 0.05)[..., None]
    rgb = rgb * (1.0 - w) + c_med * w

    w1 = cel_band(tropical_field, 0.42, 0.05)[..., None]
    w2 = cel_band(tropical_field, 0.72, 0.05)[..., None]
    rgb = rgb * (1.0 - w1) + c_jungle * w1
    rgb = rgb * (1.0 - w2) + c_jungle_dp * w2

    w1 = cel_band(taiga_field, 0.40, 0.05)[..., None]
    w2 = cel_band(taiga_field, 0.72, 0.05)[..., None]
    rgb = rgb * (1.0 - w1) + c_taiga * w1
    rgb = rgb * (1.0 - w2) + c_taiga_dk * w2

    w_st = cel_band(arid_field, 0.30, 0.045)[..., None]
    w_ds = cel_band(arid_field, 0.50, 0.045)[..., None]
    w_dp = cel_band(arid_field, 0.76, 0.05)[..., None]
    rgb = rgb * (1.0 - w_st) + c_steppe * w_st
    rgb = rgb * (1.0 - w_ds) + c_desert * w_ds
    rgb = rgb * (1.0 - w_dp) + c_desert_dp * w_dp

    # Real alpine rock slopes below high snowcaps
    w_rk = np.clip(alt_rock * 0.82, 0.0, 1.0)[..., None]
    rgb = rgb * (1.0 - w_rk) + c_rock * w_rk

    # Stepped frost -> snow -> sunlit glacier snow
    w_fr = cel_band(snow_field, 0.36, 0.04)[..., None]
    w_sn = cel_band(snow_field, 0.54, 0.04)[..., None]
    w_hi = cel_band(snow_field, 0.80, 0.045)[..., None]
    rgb = rgb * (1.0 - w_fr) + c_frost * w_fr
    rgb = rgb * (1.0 - w_sn) + c_snow * w_sn
    rgb = rgb * (1.0 - w_hi) + c_snow_hi * w_hi

    # --- 2.5D Relief Shader: Imhof/Toon Normal Lighting + Ray-Marched Cast Shadows ---
    gy, gx = np.gradient(h_relief)
    z_exag = 13.5 * (mw / 2880.0)
    nx = -gx * z_exag
    ny = -gy * z_exag
    nz = np.ones_like(nx)
    nlen = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    nx /= nlen
    ny /= nlen
    nz /= nlen

    # Warm golden northwest sun (azimuth 315 deg, altitude 34 deg)
    lx, ly, lz = -0.60, -0.58, 0.55
    ndotl = np.clip(nx * lx + ny * ly + nz * lz, 0.0, 1.0)
    # Blend smooth relief with cel-toon ramp so mountains feel sculpted & painterly
    toon_lit = 0.65 * ndotl + 0.35 * (
        0.25 + 0.35 * smoothstep(0.32, 0.42, ndotl) + 0.40 * smoothstep(0.62, 0.72, ndotl)
    )
    slope_mag = np.clip(np.sqrt(gx * gx + gy * gy) * z_exag * 1.1, 0.0, 1.0)

    # Vectorized ray-marched cast shadows toward southeast (+dx, +dy)
    shadow = np.zeros((mh, mw), dtype=np.float32)
    sun_slope = 0.036 * (2880.0 / mw)
    for step in range(1, 22):
        # Sample terrain upwind toward northwest (-step, -step)
        shifted = np.zeros_like(h_relief)
        shifted[step:, step:] = h_relief[:-step, :-step]
        occl = shifted - step * sun_slope - h_relief
        shadow = np.maximum(shadow, np.clip(occl * 7.0, 0.0, 1.0))
    shadow = box_blur(shadow, radius=1, passes=1) * 0.58

    # Apply Imhof color lighting: warm sunlit cream on NW slopes, cool slate-indigo in SE shadows
    sun_tint = np.array([1.08, 1.04, 0.94], dtype=np.float32)
    sh_tint = np.array([0.46, 0.52, 0.70], dtype=np.float32)
    # Only modulate where slope or cast shadow is present so flat plains keep pure gouache color
    relief_mix = np.clip(np.maximum(slope_mag * 1.15, shadow), 0.0, 1.0)
    lit_factor = np.clip(toon_lit * (1.0 - shadow * 0.72), 0.0, 1.0)[..., None]
    shaded_rgb = rgb * (sh_tint * (1.0 - lit_factor) + sun_tint * lit_factor)
    rgb = rgb * (1.0 - relief_mix[..., None]) + shaded_rgb * relief_mix[..., None]

    # Crisp subtle sunlit ridge-crest highlights on steep high peaks
    ridge_hi = np.clip((ndotl - 0.78) * 3.8, 0.0, 1.0) * smoothstep(0.18, 0.45, h_relief) * 0.28
    rgb = np.clip(rgb + ridge_hi[..., None], 0.0, 1.0)

    # Subtle paper grain
    rgb = np.clip(rgb + ((n3 - 0.5) * 0.025)[..., None], 0.0, 1.0)

    # --- Exact Back-to-Front 2.5D Vertical Mountain Extrusion ---
    # Lifts terrain pixels upward by lift(x, y) in [0..max_lift], showing shaded cliff walls underneath!
    max_lift = max(8, int(round(20.0 * (mw / 2880.0))))
    lift = np.round(np.clip(h_relief * max_lift, 0.0, max_lift)).astype(np.int32)
    lift[land_mask < 0.45] = 0

    # Shaded cliff-wall color for vertical extruded faces
    cliff_rgb = np.clip(
        rgb * np.array([0.62, 0.64, 0.74], dtype=np.float32)
        + np.array([0.05, 0.06, 0.10], dtype=np.float32),
        0.0,
        1.0,
    )

    out_rgb = np.zeros((mh, mw, 3), dtype=np.float32)
    out_alpha = np.zeros((mh, mw), dtype=np.float32)

    # Base layer (s = 0): flat terrain with clean anti-aliased coastline alpha
    out_rgb[:] = rgb
    out_alpha[:] = land_mask

    # Extrude upward back-to-front (s = 1 .. max_lift -> strictly north to south painter's order!)
    for s in range(1, max_lift + 1):
        src_lift = lift[s:, :]
        hit = src_lift >= s
        if not np.any(hit):
            continue
        is_crest = src_lift == s
        # Blend crest surface vs shaded cliff wall
        src_col = np.where(is_crest[..., None], rgb[s:, :], cliff_rgb[s:, :])
        dst_slice = out_rgb[:-s, :]
        dst_a = out_alpha[:-s, :]
        dst_slice[hit] = src_col[hit]
        dst_a[hit] = np.maximum(dst_a[hit], land_mask[s:, :][hit])

    # Convert premultiplied RGBA -> Cairo FORMAT_ARGB32 (BGRA little-endian)
    a_clamped = np.clip(out_alpha, 0.0, 1.0)
    premul = np.clip(out_rgb * a_clamped[..., None], 0.0, 1.0)
    bgra = np.empty((mh, mw, 4), dtype=np.uint8)
    bgra[..., 0] = (premul[..., 2] * 255.0).astype(np.uint8)
    bgra[..., 1] = (premul[..., 1] * 255.0).astype(np.uint8)
    bgra[..., 2] = (premul[..., 0] * 255.0).astype(np.uint8)
    bgra[..., 3] = (a_clamped * 255.0).astype(np.uint8)

    surf = cairo.ImageSurface.create_for_data(
        bytearray(bgra.tobytes()),
        cairo.FORMAT_ARGB32,
        mw,
        mh,
        mw * 4,
    )

    fields = {
        "snow": snow_field,
        "arid": arid_field,
        "tropical": tropical_field,
        "taiga": taiga_field,
        "elev": elev,
        "slope": slope_mag,
        "lat": lat,
        "lon": lon,
    }
    return surf, fields


# ---------------------------------------------------------------------------
# Ocean, Terrain & Game-Board Landmark Miniature Art
# ---------------------------------------------------------------------------
def draw_cartoon_wave(cr: cairo.Context, cx: float, cy: float, s: float) -> None:
    cr.move_to(cx - 2.1 * s, cy - 0.15 * s)
    cr.curve_to(cx - 1.5 * s, cy + 0.55 * s, cx - 0.6 * s, cy + 0.55 * s, cx, cy - 0.25 * s)
    cr.curve_to(cx + 0.6 * s, cy + 0.55 * s, cx + 1.5 * s, cy + 0.55 * s, cx + 2.1 * s, cy - 0.15 * s)


def draw_ice_floe(cr: cairo.Context, cx: float, cy: float, r: float, rng: random.Random) -> None:
    pts = []
    for i in range(6):
        ang = (2.0 * math.pi * i) / 6.0 + rng.uniform(-0.22, 0.22)
        rad = r * rng.uniform(0.65, 1.15)
        pts.append((cx + math.cos(ang) * rad * 1.45, cy + math.sin(ang) * rad * 0.72))
    cr.move_to(pts[0][0], pts[0][1] + r * 0.30)
    for px, py in pts[1:]:
        cr.line_to(px, py + r * 0.30)
    cr.close_path()
    cr.set_source_rgba(0.48, 0.78, 0.89, 0.72)
    cr.fill()
    cr.move_to(pts[0][0], pts[0][1])
    for px, py in pts[1:]:
        cr.line_to(px, py)
    cr.close_path()
    cr.set_source_rgba(0.93, 0.97, 1.0, 0.92)
    cr.fill_preserve()
    cr.set_source_rgba(0.16, 0.32, 0.45, 0.58)
    cr.set_line_width(max(0.8, r * 0.13))
    cr.stroke()


def draw_cartoon_dune_cluster(cr: cairo.Context, cx: float, cy: float, s: float) -> None:
    for ox, oy, sc in ((-0.75 * s, -0.40 * s, 0.74), (0.20 * s, 0.12 * s, 1.0)):
        x, y, u = cx + ox, cy + oy, s * sc
        cr.move_to(x - 2.0 * u, y + 0.45 * u)
        cr.curve_to(x - 0.95 * u, y - 0.72 * u, x - 0.25 * u, y - 0.65 * u, x + 0.22 * u, y - 0.48 * u)
        cr.curve_to(x + 0.04 * u, y - 0.04 * u, x + 0.30 * u, y + 0.30 * u, x + 0.55 * u, y + 0.52 * u)
        cr.close_path()
        cr.set_source_rgba(0.97, 0.87, 0.58, 0.84)
        cr.fill()
        cr.move_to(x + 0.22 * u, y - 0.48 * u)
        cr.curve_to(x + 0.88 * u, y - 0.14 * u, x + 1.42 * u, y + 0.26 * u, x + 2.0 * u, y + 0.45 * u)
        cr.line_to(x + 0.55 * u, y + 0.52 * u)
        cr.curve_to(x + 0.30 * u, y + 0.30 * u, x + 0.04 * u, y - 0.04 * u, x + 0.22 * u, y - 0.48 * u)
        cr.close_path()
        cr.set_source_rgba(0.75, 0.49, 0.25, 0.70)
        cr.fill()
        cr.move_to(x - 1.95 * u, y + 0.42 * u)
        cr.curve_to(x - 0.90 * u, y - 0.68 * u, x - 0.20 * u, y - 0.62 * u, x + 0.22 * u, y - 0.48 * u)
        cr.curve_to(x + 0.85 * u, y - 0.14 * u, x + 1.40 * u, y + 0.26 * u, x + 1.95 * u, y + 0.42 * u)
        cr.set_source_rgba(0.42, 0.25, 0.12, 0.56)
        cr.set_line_width(max(0.8, u * 0.12))
        cr.stroke()


def draw_cartoon_pine(cr: cairo.Context, cx: float, cy: float, s: float, snowy: bool) -> None:
    cr.save()
    cr.translate(cx + 0.10 * s, cy + 0.22 * s)
    cr.scale(0.72 * s, 0.20 * s)
    cr.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
    cr.restore()
    cr.set_source_rgba(0.08, 0.17, 0.22, 0.24)
    cr.fill()

    cr.set_source_rgba(0.36, 0.23, 0.15, 0.95)
    cr.rectangle(cx - 0.14 * s, cy - 0.12 * s, 0.28 * s, 0.38 * s)
    cr.fill()

    def trace_spruce() -> None:
        cr.move_to(cx, cy - 1.62 * s)
        cr.line_to(cx - 0.68 * s, cy - 0.68 * s)
        cr.line_to(cx - 0.36 * s, cy - 0.68 * s)
        cr.line_to(cx - 0.88 * s, cy - 0.04 * s)
        cr.line_to(cx + 0.88 * s, cy - 0.04 * s)
        cr.line_to(cx + 0.36 * s, cy - 0.68 * s)
        cr.line_to(cx + 0.68 * s, cy - 0.68 * s)
        cr.close_path()

    trace_spruce()
    cr.set_source_rgba(0.16, 0.44, 0.30, 0.96)
    cr.fill_preserve()
    cr.save()
    cr.clip()
    cr.rectangle(cx, cy - 1.72 * s, 1.05 * s, 1.82 * s)
    cr.set_source_rgba(0.07, 0.20, 0.15, 0.38)
    cr.fill()
    if snowy:
        cr.move_to(cx, cy - 1.68 * s)
        cr.line_to(cx - 0.62 * s, cy - 0.84 * s)
        cr.curve_to(cx - 0.25 * s, cy - 0.66 * s, cx + 0.25 * s, cy - 0.66 * s, cx + 0.62 * s, cy - 0.84 * s)
        cr.close_path()
        cr.set_source_rgba(0.96, 0.99, 1.0, 0.98)
        cr.fill()
    cr.restore()
    trace_spruce()
    cr.set_source_rgba(0.10, 0.18, 0.22, 0.78)
    cr.set_line_width(max(0.8, s * 0.13))
    cr.stroke()


def draw_cartoon_pine_grove(cr: cairo.Context, cx: float, cy: float, s: float, snowy: bool) -> None:
    draw_cartoon_pine(cr, cx - 0.72 * s, cy - 0.20 * s, s * 0.78, snowy)
    draw_cartoon_pine(cr, cx + 0.68 * s, cy - 0.10 * s, s * 0.82, snowy)
    draw_cartoon_pine(cr, cx, cy + 0.16 * s, s * 1.0, snowy)


def draw_cartoon_broadleaf(cr: cairo.Context, cx: float, cy: float, s: float, warm: bool = False) -> None:
    cr.save()
    cr.translate(cx + 0.12 * s, cy + 0.20 * s)
    cr.scale(0.65 * s, 0.20 * s)
    cr.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
    cr.restore()
    cr.set_source_rgba(0.09, 0.18, 0.12, 0.28)
    cr.fill()
    cr.set_source_rgba(0.38, 0.24, 0.15, 0.95)
    cr.rectangle(cx - 0.13 * s, cy - 0.24 * s, 0.26 * s, 0.45 * s)
    cr.fill()
    r = 0.66 * s
    cr.arc(cx, cy - 0.74 * s, r, 0.0, 2.0 * math.pi)
    cr.set_source_rgba(*(0.55, 0.69, 0.29, 0.96) if warm else (0.33, 0.62, 0.29, 0.96))
    cr.fill_preserve()
    cr.save()
    cr.clip()
    cr.arc(cx - 0.22 * s, cy - 0.96 * s, r * 0.68, 0.0, 2.0 * math.pi)
    cr.set_source_rgba(0.74, 0.88, 0.44, 0.48)
    cr.fill()
    cr.arc(cx + 0.34 * s, cy - 0.46 * s, r * 0.82, 0.0, 2.0 * math.pi)
    cr.set_source_rgba(0.11, 0.28, 0.14, 0.34)
    cr.fill()
    cr.restore()
    cr.arc(cx, cy - 0.74 * s, r, 0.0, 2.0 * math.pi)
    cr.set_source_rgba(0.10, 0.19, 0.14, 0.78)
    cr.set_line_width(max(0.8, s * 0.13))
    cr.stroke()


def draw_cartoon_woodland(cr: cairo.Context, cx: float, cy: float, s: float, warm: bool = False) -> None:
    draw_cartoon_broadleaf(cr, cx - 0.58 * s, cy - 0.15 * s, s * 0.82, warm=warm)
    draw_cartoon_broadleaf(cr, cx + 0.36 * s, cy + 0.12 * s, s * 0.95, warm=warm)


def draw_cartoon_palm(cr: cairo.Context, cx: float, cy: float, s: float, lean: float = 1.0) -> None:
    top_x = cx + 0.36 * s * lean
    top_y = cy - 1.22 * s
    cr.save()
    cr.translate(cx + 0.12 * s, cy + 0.22 * s)
    cr.scale(0.62 * s, 0.18 * s)
    cr.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
    cr.restore()
    cr.set_source_rgba(0.06, 0.18, 0.10, 0.30)
    cr.fill()
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    for lw, rgba in ((max(1.8, s * 0.34), (0.14, 0.10, 0.07, 0.82)), (max(1.1, s * 0.20), (0.64, 0.45, 0.24, 0.96))):
        cr.move_to(cx, cy + 0.20 * s)
        cr.curve_to(cx + 0.05 * s * lean, cy - 0.40 * s, cx + 0.20 * s * lean, cy - 0.88 * s, top_x, top_y)
        cr.set_source_rgba(*rgba)
        cr.set_line_width(lw)
        cr.stroke()
    for ang in (-2.65, -2.05, -1.25, -0.45, 0.18):
        ex = top_x + math.cos(ang) * 0.95 * s
        ey = top_y + math.sin(ang) * 0.65 * s + 0.25 * s
        mx = top_x + math.cos(ang) * 0.48 * s
        my = top_y + math.sin(ang) * 0.56 * s - 0.18 * s
        cr.move_to(top_x, top_y)
        cr.curve_to(mx, my, ex, ey - 0.14 * s, ex, ey)
        cr.set_source_rgba(0.08, 0.22, 0.12, 0.88)
        cr.set_line_width(max(1.8, s * 0.34))
        cr.stroke()
        cr.move_to(top_x, top_y)
        cr.curve_to(mx, my, ex, ey - 0.14 * s, ex, ey)
        cr.set_source_rgba(0.46, 0.80, 0.35, 0.96)
        cr.set_line_width(max(1.0, s * 0.18))
        cr.stroke()
    cr.set_source_rgba(0.42, 0.25, 0.12, 0.95)
    cr.arc(top_x - 0.10 * s, top_y + 0.10 * s, max(0.8, 0.12 * s), 0.0, 2.0 * math.pi)
    cr.arc(top_x + 0.10 * s, top_y + 0.10 * s, max(0.8, 0.12 * s), 0.0, 2.0 * math.pi)
    cr.fill()


# --- Tabletop Game-Board Miniature Landmark Pieces ---
INK = (0.10, 0.14, 0.20, 0.95)


def _piece_base(cr: cairo.Context, cx: float, cy: float, rx: float, ry: float) -> None:
    """Draw a subtle tabletop board-game piece shadow + warm base medallion."""
    cr.save()
    cr.translate(cx + rx * 0.12, cy + ry * 0.28)
    cr.scale(rx * 1.12, ry * 1.12)
    cr.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
    cr.restore()
    cr.set_source_rgba(0.05, 0.10, 0.16, 0.42)
    cr.fill()

    cr.save()
    cr.translate(cx, cy)
    cr.scale(rx, ry)
    cr.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
    cr.restore()
    cr.set_source_rgba(0.95, 0.91, 0.78, 0.78)
    cr.fill_preserve()
    cr.set_source_rgba(*INK)
    cr.set_line_width(max(1.0, rx * 0.08))
    cr.stroke()


def _fill_ink(cr: cairo.Context, fill_rgba: Tuple[float, float, float, float], lw: float) -> None:
    cr.set_source_rgba(*fill_rgba)
    cr.fill_preserve()
    cr.set_source_rgba(*INK)
    cr.set_line_width(lw)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.stroke()


def draw_landmark_eiffel(cr: cairo.Context, x: float, y: float, s: float) -> None:
    _piece_base(cr, x, y, 0.58 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    # Iconic curved A-frame legs + spire
    cr.move_to(x - 0.44 * s, y)
    cr.curve_to(x - 0.22 * s, y - 0.55 * s, x - 0.10 * s, y - 1.15 * s, x - 0.04 * s, y - 1.75 * s)
    cr.line_to(x + 0.04 * s, y - 1.75 * s)
    cr.curve_to(x + 0.10 * s, y - 1.15 * s, x + 0.22 * s, y - 0.55 * s, x + 0.44 * s, y)
    cr.line_to(x + 0.22 * s, y)
    cr.curve_to(x + 0.12 * s, y - 0.34 * s, x - 0.12 * s, y - 0.34 * s, x - 0.22 * s, y)
    cr.close_path()
    _fill_ink(cr, (0.58, 0.45, 0.36, 0.98), lw)
    # Two horizontal observation decks + antenna
    for dy, hw in ((0.46, 0.30), (0.95, 0.18)):
        cr.rectangle(x - hw * s, y - dy * s, 2 * hw * s, 0.09 * s)
        _fill_ink(cr, (0.76, 0.62, 0.48, 0.98), lw * 0.8)
    cr.move_to(x, y - 1.75 * s)
    cr.line_to(x, y - 1.98 * s)
    cr.set_source_rgba(*INK)
    cr.set_line_width(lw * 1.1)
    cr.stroke()


def draw_landmark_bigben(cr: cairo.Context, x: float, y: float, s: float) -> None:
    _piece_base(cr, x, y, 0.48 * s, 0.20 * s)
    lw = max(1.0, 0.065 * s)
    # Golden sandstone tower shaft
    cr.rectangle(x - 0.24 * s, y - 1.15 * s, 0.48 * s, 1.15 * s)
    _fill_ink(cr, (0.85, 0.72, 0.45, 0.98), lw)
    # Clock belfry box
    cr.rectangle(x - 0.28 * s, y - 1.52 * s, 0.56 * s, 0.42 * s)
    _fill_ink(cr, (0.92, 0.80, 0.52, 0.98), lw)
    # Slate-blue pointed spire
    cr.move_to(x - 0.26 * s, y - 1.52 * s)
    cr.line_to(x, y - 2.02 * s)
    cr.line_to(x + 0.26 * s, y - 1.52 * s)
    cr.close_path()
    _fill_ink(cr, (0.28, 0.44, 0.54, 0.98), lw)
    # Crisp white clock face + hands
    cr.arc(x, y - 1.31 * s, 0.15 * s, 0.0, 2.0 * math.pi)
    _fill_ink(cr, (0.99, 0.98, 0.93, 1.0), lw * 0.75)
    cr.move_to(x, y - 1.31 * s)
    cr.line_to(x, y - 1.42 * s)
    cr.move_to(x, y - 1.31 * s)
    cr.line_to(x + 0.09 * s, y - 1.28 * s)
    cr.set_source_rgba(*INK)
    cr.set_line_width(lw * 0.8)
    cr.stroke()


def draw_landmark_belem(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Belém Tower (Lisbon, Portugal): cream limestone fortress with Moorish turret cupolas."""
    _piece_base(cr, x, y, 0.62 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    # Lower bastion
    cr.rectangle(x - 0.48 * s, y - 0.48 * s, 0.96 * s, 0.48 * s)
    _fill_ink(cr, (0.93, 0.88, 0.74, 0.98), lw)
    # Upper square keep
    cr.rectangle(x - 0.28 * s, y - 1.22 * s, 0.56 * s, 0.78 * s)
    _fill_ink(cr, (0.96, 0.91, 0.79, 0.98), lw)
    # Little domed bartizan turrets on corners + warm terracotta roof accents
    for tx, ty in ((-0.46, -0.48), (0.46, -0.48), (-0.28, -1.22), (0.28, -1.22)):
        cr.arc(x + tx * s, y + ty * s, 0.11 * s, math.pi, 0.0)
        cr.close_path()
        _fill_ink(cr, (0.82, 0.44, 0.28, 0.98), lw * 0.75)
    # Arched window
    cr.arc(x, y - 0.86 * s, 0.10 * s, math.pi, 0.0)
    cr.line_to(x + 0.10 * s, y - 0.68 * s)
    cr.line_to(x - 0.10 * s, y - 0.68 * s)
    cr.close_path()
    cr.set_source_rgba(0.24, 0.30, 0.38, 0.90)
    cr.fill()


def draw_landmark_celtic_tower(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Irish round tower on lush emerald cliff (Ireland)."""
    _piece_base(cr, x, y, 0.54 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    # Emerald cliff mound
    cr.arc(x, y, 0.46 * s, math.pi, 0.0)
    cr.close_path()
    _fill_ink(cr, (0.25, 0.62, 0.30, 0.98), lw)
    # Tapered stone round tower
    cr.move_to(x - 0.20 * s, y - 0.34 * s)
    cr.line_to(x - 0.15 * s, y - 1.38 * s)
    cr.line_to(x + 0.15 * s, y - 1.38 * s)
    cr.line_to(x + 0.20 * s, y - 0.34 * s)
    cr.close_path()
    _fill_ink(cr, (0.76, 0.75, 0.69, 0.98), lw)
    # Conical stone cap
    cr.move_to(x - 0.18 * s, y - 1.38 * s)
    cr.line_to(x, y - 1.76 * s)
    cr.line_to(x + 0.18 * s, y - 1.38 * s)
    cr.close_path()
    _fill_ink(cr, (0.52, 0.54, 0.56, 0.98), lw)


def draw_landmark_stave_church(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Borgund-style multi-tiered dark-timber Norwegian stave church with dragon gables."""
    _piece_base(cr, x, y, 0.64 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    # Three steep stacked timber tiers with snowy eaves
    tiers = [
        (0.54, 0.0, 0.52),
        (0.40, 0.45, 0.98),
        (0.26, 0.90, 1.44),
        (0.14, 1.36, 1.82),
    ]
    for hw, y0, y1 in tiers:
        cr.move_to(x - hw * s, y - y0 * s)
        cr.line_to(x - hw * 0.72 * s, y - (y0 + 0.22) * s)
        cr.line_to(x, y - y1 * s)
        cr.line_to(x + hw * 0.72 * s, y - (y0 + 0.22) * s)
        cr.line_to(x + hw * s, y - y0 * s)
        cr.close_path()
        _fill_ink(cr, (0.34, 0.22, 0.16, 0.98), lw)
    # Red-gold dragon ridge finials
    cr.move_to(x - 0.14 * s, y - 1.74 * s)
    cr.line_to(x, y - 1.98 * s)
    cr.line_to(x + 0.14 * s, y - 1.74 * s)
    cr.set_source_rgba(0.88, 0.30, 0.20, 0.98)
    cr.set_line_width(lw * 1.1)
    cr.stroke()


def draw_landmark_stockholm(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Stockholm Gamla Stan colorful stepped-gable houses + Riddarholmen golden spire."""
    _piece_base(cr, x, y, 0.72 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    # Tall brick-red church tower & filigree spire behind
    cr.rectangle(x - 0.16 * s, y - 1.15 * s, 0.32 * s, 1.15 * s)
    _fill_ink(cr, (0.72, 0.29, 0.22, 0.98), lw)
    cr.move_to(x - 0.16 * s, y - 1.15 * s)
    cr.line_to(x, y - 1.92 * s)
    cr.line_to(x + 0.16 * s, y - 1.15 * s)
    cr.close_path()
    _fill_ink(cr, (0.24, 0.32, 0.38, 0.98), lw)
    # Three charming Nordic colored gabled townhouses in front (ochre, terracotta, Falu red)
    houses = [
        (-0.44, 0.30, 0.56, (0.93, 0.74, 0.32, 0.98)),
        (-0.14, 0.30, 0.66, (0.84, 0.34, 0.24, 0.98)),
        (0.16, 0.30, 0.54, (0.88, 0.56, 0.28, 0.98)),
    ]
    for hx, hw, hh, col in houses:
        cr.move_to(x + hx * s, y)
        cr.line_to(x + hx * s, y - hh * s)
        cr.line_to(x + (hx + hw * 0.5) * s, y - (hh + 0.24) * s)
        cr.line_to(x + (hx + hw) * s, y - hh * s)
        cr.line_to(x + (hx + hw) * s, y)
        cr.close_path()
        _fill_ink(cr, col, lw * 0.9)


def draw_landmark_colosseum(cr: cairo.Context, x: float, y: float, s: float) -> None:
    _piece_base(cr, x, y, 0.72 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    # Iconic broken curved Roman outer wall
    cr.move_to(x - 0.62 * s, y)
    cr.line_to(x - 0.62 * s, y - 0.85 * s)
    cr.curve_to(x - 0.25 * s, y - 0.96 * s, x + 0.08 * s, y - 0.92 * s, x + 0.18 * s, y - 0.84 * s)
    cr.line_to(x + 0.26 * s, y - 0.58 * s)
    cr.line_to(x + 0.62 * s, y - 0.58 * s)
    cr.line_to(x + 0.62 * s, y)
    cr.close_path()
    _fill_ink(cr, (0.90, 0.79, 0.57, 0.98), lw)
    # Two rows of crisp dark arches
    cr.set_source_rgba(0.22, 0.19, 0.17, 0.88)
    for row_y, max_x in ((-0.26, 0.48), (-0.56, 0.12)):
        for ax in (-0.44, -0.22, 0.0, 0.22, 0.44):
            if ax > max_x:
                continue
            cr.arc(x + ax * s, y + row_y * s, 0.065 * s, math.pi, 0.0)
            cr.line_to(x + (ax + 0.065) * s, y + (row_y + 0.16) * s)
            cr.line_to(x + (ax - 0.065) * s, y + (row_y + 0.16) * s)
            cr.close_path()
            cr.fill()


def draw_landmark_parthenon(cr: cairo.Context, x: float, y: float, s: float) -> None:
    _piece_base(cr, x, y, 0.72 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    # Stepped marble stylobate
    cr.rectangle(x - 0.62 * s, y - 0.16 * s, 1.24 * s, 0.16 * s)
    _fill_ink(cr, (0.92, 0.90, 0.84, 0.98), lw)
    # 5 Doric columns
    for cx_o in (-0.48, -0.24, 0.0, 0.24, 0.48):
        cr.rectangle(x + (cx_o - 0.06) * s, y - 0.74 * s, 0.12 * s, 0.58 * s)
        _fill_ink(cr, (0.97, 0.95, 0.90, 0.98), lw * 0.85)
    # Triangular marble pediment
    cr.move_to(x - 0.64 * s, y - 0.74 * s)
    cr.line_to(x, y - 1.14 * s)
    cr.line_to(x + 0.64 * s, y - 0.74 * s)
    cr.close_path()
    _fill_ink(cr, (0.95, 0.92, 0.84, 0.98), lw)


def draw_landmark_castle(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Fairy-tale Alpine castle (Neuschwanstein-style white walls + cobalt blue turrets)."""
    _piece_base(cr, x, y, 0.64 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    cr.rectangle(x - 0.48 * s, y - 0.72 * s, 0.96 * s, 0.72 * s)
    _fill_ink(cr, (0.95, 0.94, 0.92, 0.98), lw)
    for tx, th, tw in ((-0.40, 1.15, 0.22), (0.04, 1.38, 0.26), (0.42, 1.05, 0.20)):
        cr.rectangle(x + (tx - tw * 0.5) * s, y - th * s, tw * s, th * s)
        _fill_ink(cr, (0.96, 0.96, 0.94, 0.98), lw * 0.9)
        cr.move_to(x + (tx - tw * 0.65) * s, y - th * s)
        cr.line_to(x + tx * s, y - (th + 0.44) * s)
        cr.line_to(x + (tx + tw * 0.65) * s, y - th * s)
        cr.close_path()
        _fill_ink(cr, (0.20, 0.42, 0.74, 0.98), lw * 0.9)


def draw_landmark_stbasils(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """St. Basil's Cathedral (Moscow): colorful onion domes."""
    _piece_base(cr, x, y, 0.68 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    cr.rectangle(x - 0.50 * s, y - 0.58 * s, 1.00 * s, 0.58 * s)
    _fill_ink(cr, (0.86, 0.36, 0.27, 0.98), lw)
    domes = [
        (-0.38, 0.96, 0.18, (0.22, 0.64, 0.54, 0.98)),
        (0.38, 0.96, 0.18, (0.24, 0.52, 0.78, 0.98)),
        (0.0, 1.38, 0.24, (0.95, 0.76, 0.22, 0.98)),
    ]
    for dx, dy, r, col in domes:
        cr.rectangle(x + (dx - r * 0.65) * s, y - dy * s, r * 1.3 * s, (dy - 0.45) * s)
        _fill_ink(cr, (0.95, 0.91, 0.84, 0.98), lw * 0.85)
        # Onion bulb + pointed top
        cr.move_to(x + dx * s, y - (dy + r * 2.0) * s)
        cr.curve_to(
            x + (dx + r * 1.4) * s, y - (dy + r * 0.9) * s,
            x + (dx + r * 1.1) * s, y - dy * s,
            x + dx * s, y - dy * s,
        )
        cr.curve_to(
            x + (dx - r * 1.1) * s, y - dy * s,
            x + (dx - r * 1.4) * s, y - (dy + r * 0.9) * s,
            x + dx * s, y - (dy + r * 2.0) * s,
        )
        cr.close_path()
        _fill_ink(cr, col, lw * 0.9)


def draw_landmark_hagiasophia(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Hagia Sophia (Istanbul): terracotta dome + slender white minarets."""
    _piece_base(cr, x, y, 0.72 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    # 4 slender minarets
    for mx in (-0.58, -0.40, 0.40, 0.58):
        cr.rectangle(x + (mx - 0.045) * s, y - 1.38 * s, 0.09 * s, 1.38 * s)
        _fill_ink(cr, (0.96, 0.93, 0.85, 0.98), lw * 0.75)
        cr.move_to(x + (mx - 0.055) * s, y - 1.38 * s)
        cr.line_to(x + mx * s, y - 1.62 * s)
        cr.line_to(x + (mx + 0.055) * s, y - 1.38 * s)
        cr.close_path()
        _fill_ink(cr, (0.28, 0.36, 0.44, 0.98), lw * 0.7)
    # Main ochre-rose basilica + great dome
    cr.rectangle(x - 0.42 * s, y - 0.68 * s, 0.84 * s, 0.68 * s)
    _fill_ink(cr, (0.88, 0.62, 0.48, 0.98), lw)
    cr.arc(x, y - 0.68 * s, 0.36 * s, math.pi, 0.0)
    cr.close_path()
    _fill_ink(cr, (0.78, 0.40, 0.30, 0.98), lw)


def draw_landmark_pyramids(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Great Pyramids of Giza (Egypt): sunlit/shaded golden trio."""
    _piece_base(cr, x, y, 0.82 * s, 0.26 * s)
    lw = max(1.0, 0.065 * s)
    for px, py, pw, ph in ((-0.38, -0.04, 0.64, 0.86), (0.34, -0.02, 0.56, 0.76), (0.02, 0.08, 0.76, 1.06)):
        cx, cy = x + px * s, y + py * s
        # Lit left face
        cr.move_to(cx, cy - ph * s)
        cr.line_to(cx - pw * 0.56 * s, cy)
        cr.line_to(cx + pw * 0.10 * s, cy + 0.06 * s)
        cr.close_path()
        _fill_ink(cr, (0.96, 0.82, 0.46, 0.99), lw * 0.9)
        # Shaded right face
        cr.move_to(cx, cy - ph * s)
        cr.line_to(cx + pw * 0.10 * s, cy + 0.06 * s)
        cr.line_to(cx + pw * 0.54 * s, cy - 0.04 * s)
        cr.close_path()
        _fill_ink(cr, (0.76, 0.56, 0.26, 0.99), lw * 0.9)


def draw_landmark_dubai(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Burj Khalifa + Burj Al Arab sail (Dubai, UAE)."""
    _piece_base(cr, x, y, 0.64 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    # Burj Khalifa sleek tiered glass needle
    tiers = [(0.24, 0.55), (0.18, 1.05), (0.12, 1.52), (0.06, 1.92)]
    for hw, hh in tiers:
        cr.rectangle(x - (0.14 + hw * 0.5) * s, y - hh * s, hw * s, hh * s)
        _fill_ink(cr, (0.72, 0.88, 0.95, 0.99), lw * 0.85)
    cr.move_to(x - 0.14 * s, y - 1.92 * s)
    cr.line_to(x - 0.14 * s, y - 2.24 * s)
    cr.set_source_rgba(*INK)
    cr.set_line_width(lw)
    cr.stroke()
    # Burj Al Arab curved white sail beside it
    cr.move_to(x + 0.16 * s, y)
    cr.line_to(x + 0.16 * s, y - 0.98 * s)
    cr.curve_to(x + 0.56 * s, y - 0.72 * s, x + 0.54 * s, y - 0.24 * s, x + 0.20 * s, y)
    cr.close_path()
    _fill_ink(cr, (0.98, 0.99, 1.0, 0.99), lw * 0.9)


def draw_landmark_samarkand(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Registan turquoise tiled dome & portal arch (Samarkand, Uzbekistan)."""
    _piece_base(cr, x, y, 0.66 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    cr.rectangle(x - 0.52 * s, y - 0.78 * s, 1.04 * s, 0.78 * s)
    _fill_ink(cr, (0.86, 0.73, 0.52, 0.98), lw)
    # Iconic gleaming turquoise ribbed dome
    cr.arc(x, y - 0.82 * s, 0.34 * s, math.pi, 0.0)
    cr.close_path()
    _fill_ink(cr, (0.16, 0.72, 0.76, 0.99), lw)
    # Deep cobalt arched iwan portal
    cr.arc(x, y - 0.36 * s, 0.20 * s, math.pi, 0.0)
    cr.line_to(x + 0.20 * s, y)
    cr.line_to(x - 0.20 * s, y)
    cr.close_path()
    _fill_ink(cr, (0.14, 0.34, 0.58, 0.98), lw * 0.85)


def draw_landmark_tajmahal(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Taj Mahal (Agra, India): ivory marble onion dome + 4 slender corner minarets."""
    _piece_base(cr, x, y, 0.78 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    # Marble plinth
    cr.rectangle(x - 0.66 * s, y - 0.14 * s, 1.32 * s, 0.14 * s)
    _fill_ink(cr, (0.97, 0.96, 0.93, 0.99), lw * 0.85)
    # 4 slender minarets
    for mx in (-0.58, -0.44, 0.44, 0.58):
        cr.rectangle(x + (mx - 0.04) * s, y - 0.98 * s, 0.08 * s, 0.84 * s)
        _fill_ink(cr, (0.98, 0.97, 0.95, 0.99), lw * 0.7)
    # Main white marble facade
    cr.rectangle(x - 0.38 * s, y - 0.74 * s, 0.76 * s, 0.60 * s)
    _fill_ink(cr, (0.99, 0.98, 0.95, 0.99), lw)
    # Central onion dome
    cr.move_to(x, y - 1.48 * s)
    cr.curve_to(x + 0.34 * s, y - 1.18 * s, x + 0.30 * s, y - 0.74 * s, x, y - 0.74 * s)
    cr.curve_to(x - 0.30 * s, y - 0.74 * s, x - 0.34 * s, y - 1.18 * s, x, y - 1.48 * s)
    cr.close_path()
    _fill_ink(cr, (1.0, 0.99, 0.97, 1.0), lw)
    # Central dark iwan arch
    cr.arc(x, y - 0.36 * s, 0.14 * s, math.pi, 0.0)
    cr.line_to(x + 0.14 * s, y - 0.14 * s)
    cr.line_to(x - 0.14 * s, y - 0.14 * s)
    cr.close_path()
    cr.set_source_rgba(0.28, 0.34, 0.42, 0.85)
    cr.fill()


def draw_landmark_potala(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Potala Palace (Lhasa, Tibet): tiered white walls + crimson Red Palace crown."""
    _piece_base(cr, x, y, 0.74 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    # Wide battered white base fortress
    cr.move_to(x - 0.62 * s, y)
    cr.line_to(x - 0.50 * s, y - 0.62 * s)
    cr.line_to(x + 0.50 * s, y - 0.62 * s)
    cr.line_to(x + 0.62 * s, y)
    cr.close_path()
    _fill_ink(cr, (0.96, 0.95, 0.92, 0.98), lw)
    # Upper Crimson Red Palace + gold roof trim
    cr.move_to(x - 0.34 * s, y - 0.62 * s)
    cr.line_to(x - 0.28 * s, y - 1.12 * s)
    cr.line_to(x + 0.28 * s, y - 1.12 * s)
    cr.line_to(x + 0.34 * s, y - 0.62 * s)
    cr.close_path()
    _fill_ink(cr, (0.68, 0.20, 0.20, 0.98), lw)
    cr.rectangle(x - 0.30 * s, y - 1.22 * s, 0.60 * s, 0.11 * s)
    _fill_ink(cr, (0.96, 0.78, 0.24, 0.98), lw * 0.8)


def draw_landmark_greatwall(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Great Wall of China snaking across hills with stone watchtowers."""
    lw = max(1.0, 0.065 * s)
    # Winding wall ribbon
    cr.move_to(x - 1.05 * s, y + 0.16 * s)
    cr.curve_to(x - 0.45 * s, y - 0.38 * s, x + 0.25 * s, y + 0.24 * s, x + 1.05 * s, y - 0.22 * s)
    cr.line_to(x + 1.05 * s, y + 0.04 * s)
    cr.curve_to(x + 0.25 * s, y + 0.50 * s, x - 0.45 * s, y - 0.12 * s, x - 1.05 * s, y + 0.40 * s)
    cr.close_path()
    _fill_ink(cr, (0.82, 0.78, 0.68, 0.98), lw)
    # Two crenellated stone watchtowers
    for tx, ty in ((-0.46, -0.14), (0.58, -0.16)):
        cr.rectangle(x + (tx - 0.16) * s, y + (ty - 0.34) * s, 0.32 * s, 0.44 * s)
        _fill_ink(cr, (0.74, 0.70, 0.60, 0.98), lw * 0.9)
        cr.rectangle(x + (tx - 0.20) * s, y + (ty - 0.42) * s, 0.40 * s, 0.10 * s)
        _fill_ink(cr, (0.86, 0.82, 0.72, 0.98), lw * 0.8)


def draw_landmark_temple_heaven(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Temple of Heaven (Beijing): triple-tiered royal cobalt blue circular roofs."""
    _piece_base(cr, x, y, 0.66 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    cr.rectangle(x - 0.34 * s, y - 0.45 * s, 0.68 * s, 0.45 * s)
    _fill_ink(cr, (0.82, 0.26, 0.22, 0.98), lw)
    for rw, ry0, ry1 in ((0.60, 0.42, 0.74), (0.46, 0.74, 1.04), (0.32, 1.04, 1.38)):
        cr.move_to(x - rw * s, y - ry0 * s)
        cr.curve_to(x - rw * 0.4 * s, y - ry0 * s, x - rw * 0.2 * s, y - ry1 * s, x, y - ry1 * s)
        cr.curve_to(x + rw * 0.2 * s, y - ry1 * s, x + rw * 0.4 * s, y - ry0 * s, x + rw * s, y - ry0 * s)
        cr.close_path()
        _fill_ink(cr, (0.14, 0.38, 0.76, 0.99), lw * 0.9)
    # Golden finial knob
    cr.arc(x, y - 1.44 * s, 0.07 * s, 0.0, 2.0 * math.pi)
    _fill_ink(cr, (0.98, 0.82, 0.24, 1.0), lw * 0.7)


def draw_landmark_bangkok_wat(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Grand Palace / Golden Chedi & Thai swept temple roof (Bangkok, Thailand)."""
    _piece_base(cr, x, y, 0.74 * s, 0.25 * s)
    lw = max(1.0, 0.065 * s)
    # White wall base
    cr.rectangle(x - 0.54 * s, y - 0.44 * s, 1.08 * s, 0.44 * s)
    _fill_ink(cr, (0.98, 0.96, 0.91, 0.99), lw)
    # Sweeping crimson-and-gold Thai gable roof on left
    cr.move_to(x - 0.64 * s, y - 0.42 * s)
    cr.curve_to(x - 0.45 * s, y - 0.56 * s, x - 0.34 * s, y - 0.85 * s, x - 0.24 * s, y - 1.06 * s)
    cr.curve_to(x - 0.14 * s, y - 0.85 * s, x - 0.03 * s, y - 0.56 * s, x + 0.14 * s, y - 0.42 * s)
    cr.close_path()
    _fill_ink(cr, (0.84, 0.24, 0.18, 0.99), lw * 0.9)
    # Gleaming golden bell-shaped Chedi spire on right
    cr.move_to(x + 0.02 * s, y - 0.42 * s)
    cr.curve_to(x + 0.08 * s, y - 0.88 * s, x + 0.22 * s, y - 1.24 * s, x + 0.28 * s, y - 1.82 * s)
    cr.curve_to(x + 0.34 * s, y - 1.24 * s, x + 0.48 * s, y - 0.88 * s, x + 0.54 * s, y - 0.42 * s)
    cr.close_path()
    _fill_ink(cr, (0.98, 0.79, 0.20, 1.0), lw)


def draw_landmark_angkor(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Angkor Wat (Cambodia): iconic sandstone lotus-bud towers."""
    _piece_base(cr, x, y, 0.74 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    cr.rectangle(x - 0.58 * s, y - 0.36 * s, 1.16 * s, 0.36 * s)
    _fill_ink(cr, (0.68, 0.60, 0.48, 0.98), lw)
    for tx, th, tw in ((-0.44, 0.86, 0.22), (0.44, 0.86, 0.22), (0.0, 1.24, 0.30)):
        cr.move_to(x + (tx - tw * 0.5) * s, y - 0.34 * s)
        cr.curve_to(
            x + (tx - tw * 0.42) * s, y - (th * 0.75) * s,
            x + (tx - tw * 0.16) * s, y - th * s,
            x + tx * s, y - (th + 0.14) * s,
        )
        cr.curve_to(
            x + (tx + tw * 0.16) * s, y - th * s,
            x + (tx + tw * 0.42) * s, y - (th * 0.75) * s,
            x + (tx + tw * 0.5) * s, y - 0.34 * s,
        )
        cr.close_path()
        _fill_ink(cr, (0.78, 0.69, 0.54, 0.98), lw * 0.9)


def draw_landmark_singapore(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Marina Bay Sands (Singapore): 3 sleek towers topped by the SkyPark boat."""
    _piece_base(cr, x, y, 0.68 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    for tx in (-0.34, 0.0, 0.34):
        cr.rectangle(x + (tx - 0.09) * s, y - 1.12 * s, 0.18 * s, 1.12 * s)
        _fill_ink(cr, (0.76, 0.89, 0.95, 0.99), lw * 0.85)
    # Iconic cantilevered SkyPark ship deck on top
    cr.move_to(x - 0.62 * s, y - 1.24 * s)
    cr.curve_to(x - 0.18 * s, y - 1.12 * s, x + 0.28 * s, y - 1.12 * s, x + 0.68 * s, y - 1.28 * s)
    cr.line_to(x + 0.54 * s, y - 1.06 * s)
    cr.line_to(x - 0.52 * s, y - 1.06 * s)
    cr.close_path()
    _fill_ink(cr, (0.96, 0.96, 0.94, 1.0), lw)


def draw_landmark_mayon(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Mayon Volcano (Philippines): symmetrical emerald cone + playful cartoon smoke puff."""
    _piece_base(cr, x, y, 0.72 * s, 0.24 * s)
    lw = max(1.0, 0.065 * s)
    # Cartoon smoke cloud puff drifting from crater
    for cx_o, cy_o, r in ((0.06, -1.24, 0.15), (0.24, -1.36, 0.18), (0.44, -1.44, 0.14)):
        cr.arc(x + cx_o * s, y + cy_o * s, r * s, 0.0, 2.0 * math.pi)
        cr.set_source_rgba(0.95, 0.97, 0.99, 0.88)
        cr.fill()
    # Symmetrical graceful volcano cone
    cr.move_to(x - 0.64 * s, y)
    cr.curve_to(x - 0.28 * s, y - 0.36 * s, x - 0.12 * s, y - 0.82 * s, x - 0.08 * s, y - 1.10 * s)
    cr.line_to(x + 0.08 * s, y - 1.10 * s)
    cr.curve_to(x + 0.12 * s, y - 0.82 * s, x + 0.28 * s, y - 0.36 * s, x + 0.64 * s, y)
    cr.close_path()
    _fill_ink(cr, (0.26, 0.58, 0.36, 0.99), lw)
    # Warm volcanic rim glow
    cr.move_to(x - 0.11 * s, y - 1.04 * s)
    cr.line_to(x - 0.08 * s, y - 1.10 * s)
    cr.line_to(x + 0.08 * s, y - 1.10 * s)
    cr.line_to(x + 0.11 * s, y - 1.04 * s)
    cr.close_path()
    cr.set_source_rgba(0.95, 0.44, 0.22, 0.95)
    cr.fill()


def draw_landmark_seoul(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Gyeongbokgung traditional Korean palace gate (Seoul)."""
    _piece_base(cr, x, y, 0.66 * s, 0.22 * s)
    lw = max(1.0, 0.065 * s)
    cr.rectangle(x - 0.50 * s, y - 0.46 * s, 1.00 * s, 0.46 * s)
    _fill_ink(cr, (0.88, 0.85, 0.78, 0.98), lw)
    # 3 arched portals
    cr.set_source_rgba(0.22, 0.24, 0.28, 0.90)
    for ax in (-0.28, 0.0, 0.28):
        cr.arc(x + ax * s, y - 0.18 * s, 0.08 * s, math.pi, 0.0)
        cr.line_to(x + (ax + 0.08) * s, y)
        cr.line_to(x + (ax - 0.08) * s, y)
        cr.close_path()
        cr.fill()
    # Upturned slate-teal double Korean roof
    for rw, ry0, ry1 in ((0.64, 0.46, 0.82), (0.48, 0.78, 1.12)):
        cr.move_to(x - rw * s, y - (ry0 + 0.06) * s)
        cr.curve_to(x - rw * 0.5 * s, y - ry0 * s, x - rw * 0.25 * s, y - ry1 * s, x, y - ry1 * s)
        cr.curve_to(x + rw * 0.25 * s, y - ry1 * s, x + rw * 0.5 * s, y - ry0 * s, x + rw * s, y - (ry0 + 0.06) * s)
        cr.close_path()
        _fill_ink(cr, (0.28, 0.36, 0.42, 0.99), lw * 0.9)


def draw_landmark_fuji_torii(cr: cairo.Context, x: float, y: float, s: float) -> None:
    """Mt. Fuji + iconic vermilion Torii gate (Japan)."""
    _piece_base(cr, x, y, 0.82 * s, 0.26 * s)
    lw = max(1.0, 0.065 * s)
    # Symmetrical indigo-blue Mt. Fuji cone behind
    cr.move_to(x - 0.76 * s, y - 0.04 * s)
    cr.curve_to(x - 0.34 * s, y - 0.36 * s, x - 0.18 * s, y - 0.86 * s, x - 0.12 * s, y - 1.18 * s)
    cr.line_to(x + 0.12 * s, y - 1.18 * s)
    cr.curve_to(x + 0.18 * s, y - 0.86 * s, x + 0.34 * s, y - 0.36 * s, x + 0.76 * s, y - 0.04 * s)
    cr.close_path()
    _fill_ink(cr, (0.34, 0.46, 0.66, 0.98), lw)
    # Crisp snowcap on Mt. Fuji
    cr.move_to(x - 0.12 * s, y - 1.18 * s)
    cr.line_to(x + 0.12 * s, y - 1.18 * s)
    cr.line_to(x + 0.30 * s, y - 0.74 * s)
    cr.line_to(x + 0.12 * s, y - 0.84 * s)
    cr.line_to(x, y - 0.70 * s)
    cr.line_to(x - 0.14 * s, y - 0.84 * s)
    cr.line_to(x - 0.30 * s, y - 0.74 * s)
    cr.close_path()
    _fill_ink(cr, (0.98, 0.99, 1.0, 1.0), lw * 0.8)
    # Bright vermilion red Torii gate standing in foreground
    for px in (-0.28, 0.28):
        cr.rectangle(x + (px - 0.05) * s, y - 0.68 * s, 0.10 * s, 0.72 * s)
        _fill_ink(cr, (0.90, 0.22, 0.16, 1.0), lw * 0.8)
    cr.rectangle(x - 0.36 * s, y - 0.52 * s, 0.72 * s, 0.08 * s)
    _fill_ink(cr, (0.90, 0.22, 0.16, 1.0), lw * 0.75)
    # Upturned top kasagi crossbar
    cr.move_to(x - 0.46 * s, y - 0.74 * s)
    cr.curve_to(x - 0.16 * s, y - 0.64 * s, x + 0.16 * s, y - 0.64 * s, x + 0.46 * s, y - 0.74 * s)
    cr.line_to(x + 0.42 * s, y - 0.60 * s)
    cr.line_to(x - 0.42 * s, y - 0.60 * s)
    cr.close_path()
    _fill_ink(cr, (0.90, 0.22, 0.16, 1.0), lw * 0.85)


def draw_ocean_ship(cr: cairo.Context, x: float, y: float, s: float, style: str) -> None:
    """Draw a charming tabletop game-board miniature sailing ship in open ocean."""
    lw = max(0.9, 0.06 * s)
    # Little foam wake
    cr.move_to(x - 0.75 * s, y + 0.14 * s)
    cr.curve_to(x - 0.30 * s, y + 0.26 * s, x + 0.30 * s, y + 0.26 * s, x + 0.75 * s, y + 0.14 * s)
    cr.set_source_rgba(0.84, 0.96, 1.0, 0.65)
    cr.set_line_width(lw * 1.4)
    cr.stroke()

    if style == "viking":
        # Curved dragon-prow wooden hull + red-and-white striped square sail
        cr.move_to(x - 0.56 * s, y - 0.16 * s)
        cr.curve_to(x - 0.42 * s, y + 0.16 * s, x + 0.42 * s, y + 0.16 * s, x + 0.56 * s, y - 0.16 * s)
        cr.curve_to(x + 0.36 * s, y + 0.04 * s, x - 0.36 * s, y + 0.04 * s, x - 0.56 * s, y - 0.16 * s)
        cr.close_path()
        _fill_ink(cr, (0.56, 0.34, 0.18, 0.98), lw)
        # Billowing striped sail
        cr.move_to(x - 0.28 * s, y - 0.78 * s)
        cr.line_to(x + 0.28 * s, y - 0.78 * s)
        cr.curve_to(x + 0.38 * s, y - 0.50 * s, x + 0.38 * s, y - 0.32 * s, x + 0.26 * s, y - 0.14 * s)
        cr.line_to(x - 0.26 * s, y - 0.14 * s)
        cr.curve_to(x - 0.16 * s, y - 0.32 * s, x - 0.16 * s, y - 0.50 * s, x - 0.28 * s, y - 0.78 * s)
        cr.close_path()
        _fill_ink(cr, (0.98, 0.96, 0.92, 0.98), lw)
        cr.rectangle(x - 0.08 * s, y - 0.76 * s, 0.18 * s, 0.60 * s)
        cr.set_source_rgba(0.84, 0.22, 0.18, 0.92)
        cr.fill()
    elif style == "junk":
        # Traditional East/SE Asian junk boat with battened terracotta-ochre sail
        cr.move_to(x - 0.54 * s, y - 0.10 * s)
        cr.line_to(x - 0.38 * s, y + 0.14 * s)
        cr.line_to(x + 0.38 * s, y + 0.14 * s)
        cr.line_to(x + 0.56 * s, y - 0.16 * s)
        cr.close_path()
        _fill_ink(cr, (0.48, 0.28, 0.15, 0.98), lw)
        cr.move_to(x - 0.24 * s, y - 0.12 * s)
        cr.line_to(x - 0.12 * s, y - 0.88 * s)
        cr.line_to(x + 0.32 * s, y - 0.72 * s)
        cr.curve_to(x + 0.38 * s, y - 0.44 * s, x + 0.34 * s, y - 0.24 * s, x + 0.24 * s, y - 0.12 * s)
        cr.close_path()
        _fill_ink(cr, (0.86, 0.42, 0.22, 0.98), lw)
    else:
        # Classic Portuguese caravel with cream lateen sails
        cr.move_to(x - 0.52 * s, y - 0.12 * s)
        cr.line_to(x - 0.34 * s, y + 0.14 * s)
        cr.line_to(x + 0.36 * s, y + 0.14 * s)
        cr.line_to(x + 0.52 * s, y - 0.16 * s)
        cr.close_path()
        _fill_ink(cr, (0.58, 0.36, 0.20, 0.98), lw)
        cr.move_to(x - 0.04 * s, y - 0.88 * s)
        cr.curve_to(x + 0.36 * s, y - 0.64 * s, x + 0.38 * s, y - 0.32 * s, x + 0.22 * s, y - 0.12 * s)
        cr.line_to(x - 0.22 * s, y - 0.12 * s)
        cr.close_path()
        _fill_ink(cr, (0.98, 0.95, 0.86, 0.98), lw)


# Famous places across Eurasia rendered as game-board miniatures (lon, lat, scale_mult, draw_fn)
LANDMARKS = [
    (-8.40, 38.90, 0.96, draw_landmark_belem),          # Belém Tower, Lisbon
    (-8.00, 53.15, 0.95, draw_landmark_celtic_tower),   # Celtic Round Tower, Ireland
    (-0.12, 51.50, 1.00, draw_landmark_bigben),         # Big Ben, London
    (2.29, 48.86, 1.05, draw_landmark_eiffel),          # Eiffel Tower, Paris
    (10.75, 47.56, 0.98, draw_landmark_castle),         # Alpine Castle, Bavaria/Alps
    (12.49, 41.89, 1.00, draw_landmark_colosseum),      # Colosseum, Rome
    (23.73, 37.97, 0.98, draw_landmark_parthenon),      # Parthenon, Athens
    (6.95, 61.15, 1.05, draw_landmark_stave_church),    # Stave Church, Norway
    (18.07, 59.33, 1.05, draw_landmark_stockholm),      # Gamla Stan & Spire, Stockholm
    (37.62, 55.75, 1.08, draw_landmark_stbasils),       # St. Basil's, Moscow
    (28.98, 41.01, 1.05, draw_landmark_hagiasophia),    # Hagia Sophia, Istanbul
    (31.13, 29.98, 1.12, draw_landmark_pyramids),       # Great Pyramids, Giza
    (55.27, 25.20, 1.10, draw_landmark_dubai),          # Burj Khalifa & Burj Al Arab, UAE
    (66.98, 39.65, 1.02, draw_landmark_samarkand),      # Registan, Samarkand
    (78.04, 27.17, 1.12, draw_landmark_tajmahal),       # Taj Mahal, India
    (91.12, 29.66, 1.05, draw_landmark_potala),         # Potala Palace, Tibet
    (112.50, 41.00, 1.25, draw_landmark_greatwall),     # Great Wall of China
    (116.40, 39.88, 1.02, draw_landmark_temple_heaven),  # Temple of Heaven, Beijing
    (100.49, 13.75, 1.18, draw_landmark_bangkok_wat),   # Grand Palace & Golden Wat, Thailand
    (104.20, 13.40, 1.02, draw_landmark_angkor),        # Angkor Wat, Cambodia
    (103.86, 2.55, 1.00, draw_landmark_singapore),      # Marina Bay Sands, Singapore
    (123.68, 13.26, 1.08, draw_landmark_mayon),         # Mayon Volcano, Philippines
    (126.98, 37.57, 1.00, draw_landmark_seoul),         # Gyeongbokgung, Seoul
    (138.73, 35.36, 1.18, draw_landmark_fuji_torii),    # Mt. Fuji & Red Torii, Japan
]

OCEAN_SHIPS = [
    (-0.5, 64.5, 1.05, "viking"),   # Viking longship in Norwegian Sea
    (-8.8, 45.5, 0.95, "caravel"),  # Portuguese caravel in Bay of Biscay / Atlantic
    (114.5, 14.5, 1.08, "junk"),    # Traditional junk ship in South China Sea
]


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
    elev_points_path: Optional[Path] = None,
    glaciers_path: Optional[Path] = None,
    bathymetry_path: Optional[Path] = None,
    dem_path: Optional[Path] = None,
) -> None:
    _ = elev_points_path  # Retained in CLI for backward compatibility; real SRTM DEM drives 2.5D relief
    data = json.loads(countries_path.read_text(encoding="utf-8"))
    features = data.get("features") or []

    # 1. Exact Bimodal Cylindrical bounding hull of the 9 core countries (zero margins, north = up)
    found = set()
    min_x = float("inf")
    max_x = float("-inf")
    min_y = float("inf")
    max_y = float("-inf")

    hull_rings: List[List[List[float]]] = []
    all_rings: List[List[List[float]]] = []

    for feat in features:
        props = feat.get("properties") or {}
        iso = props.get("ADM0_A3") or props.get("ISO_A3") or ""
        geom = feat.get("geometry") or {}
        is_hull = iso in HULL_ISO3
        if is_hull:
            found.add(iso)
        for ring in iter_rings(geom):
            all_rings.append(ring)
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

    if height is None or height <= 0:
        height = max(1, int(round(width * (max_y - min_y) / (max_x - min_x))))

    vp = Viewport(min_x, max_x, min_y, max_y, width, height, margin_frac=0.0)

    eps = 1e-3
    for ring in hull_rings:
        for pt in ring:
            px, py = vp.project(pt[0], pt[1])
            if not (-eps <= px <= width + eps and -eps <= py <= height + eps):
                raise ValueError(f"Target country point outside canvas: ({px}, {py}) from {pt}")

    visible_rings = [
        ring for ring in all_rings
        if any(vp.raw_in_view(*project_raw(pt[0], pt[1])) for pt in ring)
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

    # Half-resolution (2880px wide) 2.5D relief + biome rendering for razor-sharp sculpted ridges
    mw = max(720, width // 2)
    mh = max(420, height // 2)
    land_mask = rasterize_mask(visible_rings, vp, mw, mh)
    lake_mask = rasterize_mask(lake_rings, vp, mw, mh) if lake_rings else np.zeros((mh, mw), dtype=np.float32)
    desert_mask = rasterize_mask(desert_rings, vp, mw, mh) if desert_rings else np.zeros((mh, mw), dtype=np.float32)
    cold_mask = rasterize_mask(cold_rings, vp, mw, mh) if cold_rings else np.zeros((mh, mw), dtype=np.float32)
    glacier_mask = rasterize_mask(glacier_rings, vp, mw, mh) if glacier_rings else np.zeros((mh, mw), dtype=np.float32)

    terrain_surf, biome_fields = build_25d_terrain_surface(
        vp, mw, mh, land_mask, desert_mask, cold_mask, glacier_mask, dem_path
    )

    scale = width / 1920.0
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    cr = cairo.Context(surface)
    cr.set_antialias(cairo.ANTIALIAS_BEST)
    rng = random.Random(42)

    # 2. Illustrated Ocean: turquoise continental shelf + deep marine blue (no tile seams)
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

    # Concave cartoon wave ripples + Arctic sea-ice floes in open ocean
    near_coast = box_blur(land_mask, radius=max(10, mw // 120), passes=1)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    wave_step = int(round(38 * scale))
    for py in range(wave_step // 2, height - wave_step // 2, wave_step):
        for px in range(wave_step // 2, width - wave_step // 2, wave_step):
            jx = px + rng.uniform(-0.35, 0.35) * wave_step
            jy = py + rng.uniform(-0.35, 0.35) * wave_step
            mx = min(mw - 1, max(0, int(jx * mw / width)))
            my = min(mh - 1, max(0, int(jy * mh / height)))
            if near_coast[my, mx] > 0.05:
                continue
            lat_v = float(biome_fields["lat"][my, mx])
            if lat_v > 69.2 and rng.random() < 0.32:
                draw_ice_floe(cr, jx, jy, rng.uniform(5.5, 11.0) * scale, rng)
            elif rng.random() < 0.24:
                draw_cartoon_wave(cr, jx, jy, rng.uniform(4.8, 7.2) * scale)
                cr.set_source_rgba(0.58, 0.85, 0.93, 0.22)
                cr.set_line_width(1.2 * scale)
                cr.stroke()

    # Miniature tabletop ocean ships in open seas
    for lon_s, lat_s, sc_s, style_s in OCEAN_SHIPS:
        rx, ry = project_raw(lon_s, lat_s)
        if vp.raw_in_view(rx, ry, pad=-0.02):
            sx_p, sy_p = vp.project_raw(rx, ry)
            draw_ocean_ship(cr, sx_p, sy_p, 20.0 * sc_s * scale, style_s)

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

    # 4. Composite true 2.5D sculpted terrain (unclipped so tall coastal peaks rise cleanly in 2.5D!)
    pat = cairo.SurfacePattern(terrain_surf)
    pat.set_filter(cairo.FILTER_BILINEAR)
    pat.set_matrix(cairo.Matrix(xx=mw / float(width), yy=mh / float(height)))
    cr.set_source(pat)
    cr.paint()

    # Glacier ice highlights clipped to land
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

    # 5. Crisp uniform country borders + bold cartoon ink coastline (no special highlight for hull countries)
    for ring in visible_rings:
        trace_ring(cr, ring, vp)
    cr.set_source_rgba(0.11, 0.18, 0.25, 0.62)
    cr.set_line_width(1.10 * scale)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.stroke()

    # 6. Clustered cartoon desert dunes & stylized biome tree groves (avoiding steep 2.5D mountain slopes & landmarks)
    cr.save()
    for ring in visible_rings:
        trace_ring(cr, ring, vp)
    cr.clip()

    cell_px = max(10.0, 18.0 * scale)
    occupied: set[Tuple[int, int]] = set()

    def mark_occupied(x: float, y: float, rad_cells: int = 1) -> None:
        gx, gy = int(x / cell_px), int(y / cell_px)
        for dx in range(-rad_cells, rad_cells + 1):
            for dy in range(-rad_cells, rad_cells + 1):
                occupied.add((gx + dx, gy + dy))

    def is_free(x: float, y: float, rad_cells: int = 0) -> bool:
        gx, gy = int(x / cell_px), int(y / cell_px)
        for dx in range(-rad_cells, rad_cells + 1):
            for dy in range(-rad_cells, rad_cells + 1):
                if (gx + dx, gy + dy) in occupied:
                    return False
        return True

    # Reserve clean clearings around every famous game-board landmark
    for lon_l, lat_l, _, _ in LANDMARKS:
        rx, ry = project_raw(lon_l, lat_l)
        if vp.raw_in_view(rx, ry, pad=0.02):
            lx_p, ly_p = vp.project_raw(rx, ry)
            mark_occupied(lx_p, ly_p, rad_cells=2)

    icon_step = int(round(26 * scale))
    inner_land = box_blur(land_mask, radius=max(3, mw // 500), passes=1)
    for py in range(icon_step // 2, height - icon_step // 2, icon_step):
        for px in range(icon_step // 2, width - icon_step // 2, icon_step):
            jx = px + rng.uniform(-0.36, 0.36) * icon_step
            jy = py + rng.uniform(-0.36, 0.36) * icon_step
            mx = min(mw - 1, max(0, int(jx * mw / width)))
            my = min(mh - 1, max(0, int(jy * mh / height)))
            if inner_land[my, mx] < 0.78 or lake_mask[my, mx] > 0.10 or glacier_mask[my, mx] > 0.3:
                continue
            # Keep crisp 2.5D mountain ridges & steep slopes unobstructed
            if float(biome_fields["elev"][my, mx]) > 0.30 or float(biome_fields["slope"][my, mx]) > 0.34:
                continue
            if not is_free(jx, jy, rad_cells=1):
                continue

            arid_v = float(biome_fields["arid"][my, mx])
            snow_v = float(biome_fields["snow"][my, mx])
            trop_v = float(biome_fields["tropical"][my, mx])
            taiga_v = float(biome_fields["taiga"][my, mx])
            lat_v = float(biome_fields["lat"][my, mx])

            if arid_v > 0.54:
                if rng.random() < 0.36:
                    mark_occupied(jx, jy, rad_cells=1)
                    draw_cartoon_dune_cluster(cr, jx, jy, rng.uniform(6.6, 9.8) * scale)
            elif snow_v > 0.52:
                if lat_v < 69.5 and rng.random() < 0.36:
                    mark_occupied(jx, jy, rad_cells=1)
                    draw_cartoon_pine_grove(cr, jx, jy, rng.uniform(6.0, 7.8) * scale, snowy=True)
            elif trop_v > 0.42:
                if rng.random() < 0.46:
                    mark_occupied(jx, jy, rad_cells=1)
                    lean = rng.choice((-1.0, 1.0))
                    s_p = rng.uniform(6.6, 8.6) * scale
                    draw_cartoon_palm(cr, jx - 0.36 * s_p, jy - 0.10 * s_p, s_p * 0.78, lean=-lean)
                    draw_cartoon_palm(cr, jx + 0.26 * s_p, jy + 0.12 * s_p, s_p, lean=lean)
            elif taiga_v > 0.36:
                if rng.random() < 0.40:
                    mark_occupied(jx, jy, rad_cells=1)
                    draw_cartoon_pine_grove(cr, jx, jy, rng.uniform(5.6, 7.4) * scale, snowy=(snow_v > 0.25))
            elif arid_v < 0.32:
                if rng.random() < 0.38:
                    mark_occupied(jx, jy, rad_cells=1)
                    draw_cartoon_woodland(cr, jx, jy, rng.uniform(5.8, 7.6) * scale, warm=(lat_v < 43.0))

    cr.restore()

    # 7. Major lakes (illustrated cerulean with crisp ink shoreline)
    if lake_rings:
        for ring in lake_rings:
            trace_ring(cr, ring, vp)
        cr.set_source_rgb(0.22, 0.56, 0.75)
        cr.fill_preserve()
        cr.set_source_rgba(0.10, 0.23, 0.34, 0.80)
        cr.set_line_width(0.85 * scale)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

    # 8. Major rivers (Natural Earth 1:50m): cased cerulean ribbons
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

    # 9. Major highways & sea ferries (sleek cased ivory roads)
    if roads_path is not None and roads_path.is_file():
        rd_data = json.loads(roads_path.read_text(encoding="utf-8"))
        trunk_hwys: List[List[List[float]]] = []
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

    # 10. Global railways (Natural Earth + modern OSM trunk corridors)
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

    # 11. Hand-crafted game-board miniature landmarks (drawn north-to-south so foreground overlaps cleanly)
    placed_landmarks = []
    for lon_l, lat_l, sc_l, fn in LANDMARKS:
        rx, ry = project_raw(lon_l, lat_l)
        if vp.raw_in_view(rx, ry, pad=0.0):
            px, py = vp.project_raw(rx, ry)
            placed_landmarks.append((py, px, sc_l, fn))
    placed_landmarks.sort(key=lambda t: t[0])
    for py, px, sc_l, fn in placed_landmarks:
        fn(cr, px, py, 24.0 * sc_l * scale)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    surface.write_to_png(str(out_path))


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
    parser.add_argument("--elev-points", type=Path, default=None, help="Optional elevation points (unused when --dem set)")
    parser.add_argument("--glaciers", type=Path, default=None, help="Optional ne_50m_glaciated_areas.geojson")
    parser.add_argument("--bathymetry", type=Path, default=None, help="Optional ne_10m_bathymetry_K_200.geojson")
    parser.add_argument("--dem", type=Path, default=None, help="Optional equirectangular global elevation heightmap (NASA SRTM)")
    parser.add_argument("--width", type=int, default=5760, help="Output width in px (default: 5760)")
    parser.add_argument("--height", type=int, default=0, help="Output height in px (0 = exact hull aspect ratio)")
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
        elev_points_path=args.elev_points,
        glaciers_path=args.glaciers,
        bathymetry_path=args.bathymetry,
        dem_path=args.dem,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
