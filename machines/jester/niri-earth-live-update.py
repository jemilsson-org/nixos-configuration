"""Pure-data global weather & space-weather engine for Niri's live 3D Earth backdrop.

Instead of downloading multi-megabyte satellite images, fetches compact numerical
forecast grids (~70 KB JSON every 6h from Open-Meteo + ~5 KB NOAA SWPC Kp JSON),
caches the 72-hour forecast corpus locally, and renders a tiny 180x90 RGBA data
texture (~15 KB) for GPU procedural cloud synthesis:

  R = low/mid cloud fraction (0..1)
  G = high cirrus fraction   (0..1)
  B = zonal wind u           (-40..+40 m/s -> 0..1)
  A = meridional wind v      (-40..+40 m/s -> 0..1)

Offline walk-forward:
  - 0..72h offline: smoothly interpolates cached hourly numerical forecast frames.
  - >72h offline (or cold-start offline): steps forward via semi-Lagrangian wind
    advection on the sphere + gentle relaxation toward a built-in seasonal
    climatology corpus (ITCZ, mid-latitude storm tracks, dry subtropics, Rossby
    waves) so clouds keep evolving realistically indefinitely without internet.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

DEFAULT_WEATHER_API = "https://api.open-meteo.com/v1/forecast"
DEFAULT_KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
DEFAULT_KP_FORECAST_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
DEFAULT_ISS_TLE_URL = "https://api.wheretheiss.at/v1/satellites/25544/tles"
USER_AGENT = "niri-earth-live-update/2.0 (NixOS)"

# Coarse global numerical grid: 12 latitudes (-75..+75) x 24 longitudes (-172.5..+172.5) = 288 pts
GRID_NLAT = 12
GRID_NLON = 24
GRID_LATS = np.linspace(75.0, -75.0, GRID_NLAT, dtype=np.float64)
GRID_LONS = np.linspace(-172.5, 172.5, GRID_NLON, dtype=np.float64)
OUT_W = 180
OUT_H = 90
EARTH_RADIUS_M = 6_371_000.0
MAX_WIND_MS = 40.0


def atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.tmp.{os.getpid()}")
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def fetch_url(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw


def day_of_year_utc(unix_secs: float) -> float:
    tm = time.gmtime(unix_secs)
    frac = (tm.tm_hour * 3600 + tm.tm_min * 60 + tm.tm_sec) / 86_400.0
    return float(tm.tm_yday - 1) + frac


def climatology_fields(
    unix_secs: float,
    lats: np.ndarray = GRID_LATS,
    lons: np.ndarray = GRID_LONS,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Physical seasonal climatology + propagating synoptic Rossby-wave eddies.

    Returns (low_mid, high, wind_u, wind_v, snow_cov) of shape (len(lats), len(lons)).
    """
    doy = day_of_year_utc(unix_secs)
    lat2d = lats[:, None]
    lon2d = lons[None, :]
    lat_r = np.deg2rad(lat2d)
    lon_r = np.deg2rad(lon2d)

    # ITCZ shifts +/- 8 deg with the seasons (lagging solstice by ~1 month)
    season_sin = math.sin(2.0 * math.pi * (doy - 105.0) / 365.25)
    itcz_lat = 8.0 * season_sin

    # Cloud belts: tropical ITCZ + mid-latitude storm tracks - subtropical desert highs
    itcz = 0.56 * np.exp(-((lat2d - itcz_lat) / 11.5) ** 2)
    storm_n = 0.54 * np.exp(-((lat2d - (54.0 - 4.0 * season_sin)) / 13.0) ** 2)
    storm_s = 0.62 * np.exp(-((lat2d + (54.0 + 3.0 * season_sin)) / 12.5) ** 2)

    # Dry subtropical belts (strongest over Sahara/Arabia & interior Australia)
    subtrop_n = np.exp(-((lat2d - (24.0 + 4.0 * season_sin)) / 9.5) ** 2)
    subtrop_s = np.exp(-((lat2d + (24.0 - 3.0 * season_sin)) / 9.5) ** 2)
    sahara_arabia = np.exp(-((lat2d - 23.0) / 10.0) ** 2) * np.exp(-((lon2d - 24.0) / 34.0) ** 2)

    # Propagating synoptic Rossby waves (eastward mid-latitude cyclones, westward tropical waves)
    t_days = unix_secs / 86_400.0
    wave_mid = (
        0.18 * np.sin(4.0 * lon_r - 2.0 * math.pi * t_days / 4.2 + 0.8 * lat_r)
        + 0.14 * np.cos(6.0 * lon_r - 2.0 * math.pi * t_days / 2.7 - 1.3 * lat_r)
        + 0.10 * np.sin(3.0 * lon_r - 2.0 * math.pi * t_days / 6.5 + 1.9 * lat_r)
    )
    wave_trop = 0.16 * np.sin(5.0 * lon_r + 2.0 * math.pi * t_days / 5.5 + 0.4 * lat_r)

    mid_mask = np.clip((np.abs(lat2d) - 25.0) / 18.0, 0.0, 1.0)
    trop_mask = 1.0 - mid_mask
    eddy = wave_mid * mid_mask + wave_trop * trop_mask

    low_mid = np.clip(
        0.12 + itcz + storm_n + storm_s - 0.28 * (subtrop_n + subtrop_s) - 0.34 * sahara_arabia + eddy,
        0.02,
        0.92,
    )
    high = np.clip(
        0.08 + 0.72 * itcz + 0.42 * (storm_n + storm_s) - 0.22 * sahara_arabia + 0.7 * eddy,
        0.02,
        0.88,
    )

    # Prevailing global wind belts (m/s): trade easterlies, jet-stream westerlies, polar easterlies
    wind_u = (
        -11.0 * np.exp(-((lat2d - itcz_lat) / 18.0) ** 2)
        + 21.0 * np.exp(-((np.abs(lat2d) - 46.0) / 14.0) ** 2)
        - 6.0 * np.exp(-((np.abs(lat2d) - 74.0) / 10.0) ** 2)
        + 5.0 * np.cos(4.0 * lon_r - 2.0 * math.pi * t_days / 4.2) * mid_mask
    )
    wind_v = (
        7.5 * np.sin(5.0 * lon_r - 2.0 * math.pi * t_days / 3.4) * mid_mask
        - 3.5 * np.sin((lat2d - itcz_lat) * math.pi / 36.0) * trop_mask
    )

    # Seasonal surface snow climatology (offline relaxation target)
    north_winter = math.cos(2.0 * math.pi * (doy - 15.0) / 365.25)
    local_winter = np.where(lat2d >= 0.0, north_winter, -north_winter)
    winter_adv = np.clip((local_winter + 0.25) / 1.07, 0.0, 1.0)
    winter_adv = winter_adv * winter_adv * (3.0 - 2.0 * winter_adv)
    eurasia_int = np.clip((lon2d - 14.0) / 48.0, 0.0, 1.0) * (1.0 - np.clip((lon2d - 125.0) / 23.0, 0.0, 1.0))
    na_int = np.clip((lon2d + 125.0) / 30.0, 0.0, 1.0) * (1.0 - np.clip((lon2d + 68.0) / 16.0, 0.0, 1.0))
    continental = np.maximum(eurasia_int, na_int) * np.clip((lat2d - 32.0) / 20.0, 0.0, 1.0)
    snow_thresh = 79.0 * (1.0 - winter_adv) + (54.0 - 8.5 * continental) * winter_adv
    snow_cov = np.clip((np.abs(lat2d) - (snow_thresh - 4.0)) / 8.0, 0.0, 1.0)
    snow_cov = np.maximum(snow_cov, np.clip((-lat2d - 62.0) / 6.0, 0.0, 1.0))

    # Seasonal 2m air temperature climatology (deg C) for sea ice & foliage offline fallback
    temp_mean = 28.0 - 46.0 * np.power(np.abs(lat2d) / 90.0, 1.45)
    temp_amp = (4.0 + 18.0 * np.clip(np.abs(lat2d) / 65.0, 0.0, 1.0) + 10.0 * continental)
    temp_c = np.clip(temp_mean - temp_amp * local_winter, -45.0, 45.0)

    return (
        low_mid.astype(np.float32),
        high.astype(np.float32),
        wind_u.astype(np.float32),
        wind_v.astype(np.float32),
        snow_cov.astype(np.float32),
        temp_c.astype(np.float32),
    )


def bilinear_periodic(field: np.ndarray, lon_idx: np.ndarray, lat_idx: np.ndarray) -> np.ndarray:
    """Bilinear sample on a (nlat, nlon) grid with periodic longitude and clamped latitude."""
    nlat, nlon = field.shape
    x = np.mod(lon_idx, float(nlon))
    y = np.clip(lat_idx, 0.0, float(nlat - 1))
    x0 = np.floor(x).astype(np.int32) % nlon
    x1 = (x0 + 1) % nlon
    y0 = np.floor(y).astype(np.int32)
    y1 = np.minimum(y0 + 1, nlat - 1)
    fx = (x - np.floor(x)).astype(np.float32)
    fy = (y - y0).astype(np.float32)
    return (
        (field[y0, x0] * (1.0 - fx) + field[y0, x1] * fx) * (1.0 - fy)
        + (field[y1, x0] * (1.0 - fx) + field[y1, x1] * fx) * fy
    )


def walk_forward_offline(
    low_mid: np.ndarray,
    high: np.ndarray,
    wind_u: np.ndarray,
    wind_v: np.ndarray,
    snow_cov: np.ndarray,
    temp_c: np.ndarray,
    start_unix: float,
    target_unix: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Semi-Lagrangian spherical advection + seasonal climatology relaxation for offline continuity."""
    dt_total = max(0.0, target_unix - start_unix)
    if dt_total <= 60.0:
        return low_mid, high, wind_u, wind_v, snow_cov, temp_c

    # Cap multi-week jumps to 16 x 3h = 48h of synoptic evolution from climatology blend
    step_sec = 3.0 * 3600.0
    n_steps = min(16, max(1, int(round(dt_total / step_sec))))
    t_start_eff = target_unix - n_steps * step_sec

    nlat, nlon = low_mid.shape
    dlon_deg = 360.0 / nlon
    dlat_deg = (GRID_LATS[0] - GRID_LATS[-1]) / max(nlat - 1, 1)
    cos_lat = np.maximum(np.cos(np.deg2rad(GRID_LATS[:, None])), 0.22)
    base_x = np.broadcast_to(np.arange(nlon, dtype=np.float64)[None, :], (nlat, nlon))
    base_y = np.broadcast_to(np.arange(nlat, dtype=np.float64)[:, None], (nlat, nlon))

    lm = low_mid.astype(np.float32, copy=True)
    hi = high.astype(np.float32, copy=True)
    wu = wind_u.astype(np.float32, copy=True)
    wv = wind_v.astype(np.float32, copy=True)
    sn = snow_cov.astype(np.float32, copy=True)
    tc = temp_c.astype(np.float32, copy=True)

    # If offline for more than 48h, initialize partially toward current seasonal climatology first
    if dt_total > n_steps * step_sec:
        c_lm, c_hi, c_wu, c_wv, c_sn, c_tc = climatology_fields(t_start_eff)
        decay = min(0.75, (dt_total - n_steps * step_sec) / (5.0 * 86_400.0))
        lm = lm * (1.0 - decay) + c_lm * decay
        hi = hi * (1.0 - decay) + c_hi * decay
        wu = wu * (1.0 - decay) + c_wu * decay
        wv = wv * (1.0 - decay) + c_wv * decay
        sn = sn * (1.0 - decay) + c_sn * decay
        tc = tc * (1.0 - decay) + c_tc * decay

    relax = 0.09
    for step in range(1, n_steps + 1):
        t_cur = t_start_eff + step * step_sec
        # Backward departure point along real wind vector on the sphere
        dx_deg = np.rad2deg((wu * step_sec) / (EARTH_RADIUS_M * cos_lat))
        dy_deg = np.rad2deg((wv * step_sec) / EARTH_RADIUS_M)
        src_x = base_x - dx_deg / dlon_deg
        src_y = base_y + dy_deg / dlat_deg  # row 0 is +75N, row -1 is -75S

        lm = bilinear_periodic(lm, src_x, src_y)
        hi = bilinear_periodic(hi, src_x, src_y)
        c_lm, c_hi, c_wu, c_wv, c_sn, c_tc = climatology_fields(t_cur)
        lm = np.clip(lm * (1.0 - relax) + c_lm * relax, 0.0, 1.0)
        hi = np.clip(hi * (1.0 - relax) + c_hi * relax, 0.0, 1.0)
        wu = wu * (1.0 - relax * 1.5) + c_wu * (relax * 1.5)
        wv = wv * (1.0 - relax * 1.5) + c_wv * (relax * 1.5)
        # Surface snow & air temperature stay anchored and relax slowly toward seasonal curve
        sn = np.clip(sn * (1.0 - 0.04) + c_sn * 0.04, 0.0, 1.0)
        tc = np.clip(tc * (1.0 - 0.05) + c_tc * 0.05, -45.0, 45.0)

    return lm, hi, wu, wv, sn, tc


def fetch_open_meteo_corpus(weather_api: str, timeout: float) -> Dict[str, np.ndarray]:
    """Fetch 72-hour numerical cloud + wind + snow_depth + temperature_2m forecast for the global 12x24 grid."""
    coords: List[Tuple[int, int, float, float]] = []
    for r, lat in enumerate(GRID_LATS):
        for c, lon in enumerate(GRID_LONS):
            coords.append((r, c, float(lat), float(lon)))

    batch_size = 96
    times_ref: Optional[np.ndarray] = None
    low_mid_all: Optional[np.ndarray] = None
    high_all: Optional[np.ndarray] = None
    wind_u_all: Optional[np.ndarray] = None
    wind_v_all: Optional[np.ndarray] = None
    snow_all: Optional[np.ndarray] = None
    temp_all: Optional[np.ndarray] = None

    for start in range(0, len(coords), batch_size):
        chunk = coords[start : start + batch_size]
        qs = urllib.parse.urlencode(
            {
                "latitude": ",".join(f"{pt[2]:.2f}" for pt in chunk),
                "longitude": ",".join(f"{pt[3]:.2f}" for pt in chunk),
                "hourly": "cloud_cover_low,cloud_cover_mid,cloud_cover_high,wind_speed_100m,wind_direction_100m,snow_depth,temperature_2m",
                "wind_speed_unit": "ms",
                "forecast_days": "3",
                "timeformat": "unixtime",
            }
        )
        raw = fetch_url(f"{weather_api}?{qs}", timeout=timeout)
        payload = json.loads(raw.decode("utf-8"))
        if isinstance(payload, dict):
            payload = [payload]
        if len(payload) != len(chunk):
            raise ValueError(f"Open-Meteo batch size mismatch: {len(payload)} != {len(chunk)}")

        for (r, c, _, _), item in zip(chunk, payload):
            hourly = item["hourly"]
            t_arr = np.asarray(hourly["time"], dtype=np.float64)
            if times_ref is None:
                times_ref = t_arr
                nt = len(t_arr)
                low_mid_all = np.zeros((nt, GRID_NLAT, GRID_NLON), dtype=np.float32)
                high_all = np.zeros((nt, GRID_NLAT, GRID_NLON), dtype=np.float32)
                wind_u_all = np.zeros((nt, GRID_NLAT, GRID_NLON), dtype=np.float32)
                wind_v_all = np.zeros((nt, GRID_NLAT, GRID_NLON), dtype=np.float32)
                snow_all = np.zeros((nt, GRID_NLAT, GRID_NLON), dtype=np.float32)
                temp_all = np.zeros((nt, GRID_NLAT, GRID_NLON), dtype=np.float32)

            nt = len(times_ref)
            cl = np.nan_to_num(np.asarray(hourly["cloud_cover_low"][:nt], dtype=np.float32), nan=0.0) / 100.0
            cm = np.nan_to_num(np.asarray(hourly["cloud_cover_mid"][:nt], dtype=np.float32), nan=0.0) / 100.0
            ch = np.nan_to_num(np.asarray(hourly["cloud_cover_high"][:nt], dtype=np.float32), nan=0.0) / 100.0
            ws = np.nan_to_num(np.asarray(hourly["wind_speed_100m"][:nt], dtype=np.float32), nan=0.0)
            wd = np.deg2rad(np.nan_to_num(np.asarray(hourly["wind_direction_100m"][:nt], dtype=np.float32), nan=0.0))
            sd_raw = hourly.get("snow_depth") or [0.0] * nt
            sd = np.maximum(np.nan_to_num(np.asarray(sd_raw[:nt], dtype=np.float32), nan=0.0), 0.0)
            t2_raw = hourly.get("temperature_2m") or [12.0] * nt
            t2 = np.nan_to_num(np.asarray(t2_raw[:nt], dtype=np.float32), nan=12.0)

            assert low_mid_all is not None and high_all is not None
            assert wind_u_all is not None and wind_v_all is not None
            assert snow_all is not None and temp_all is not None
            low_mid_all[:, r, c] = np.clip(1.0 - (1.0 - cl) * (1.0 - cm), 0.0, 1.0)
            high_all[:, r, c] = np.clip(ch, 0.0, 1.0)
            wind_u_all[:, r, c] = np.clip(-ws * np.sin(wd), -MAX_WIND_MS, MAX_WIND_MS)
            wind_v_all[:, r, c] = np.clip(-ws * np.cos(wd), -MAX_WIND_MS, MAX_WIND_MS)
            snow_all[:, r, c] = np.clip(np.log1p(sd * 18.0) / math.log1p(0.35 * 18.0), 0.0, 1.0)
            temp_all[:, r, c] = np.clip(t2, -45.0, 45.0)

    assert times_ref is not None and low_mid_all is not None and snow_all is not None and temp_all is not None
    return {
        "times": times_ref,
        "low_mid": low_mid_all,
        "high": high_all,
        "wind_u": wind_u_all,
        "wind_v": wind_v_all,
        "snow": snow_all,
        "temp_c": temp_all,
        "fetched_at": np.array([time.time()], dtype=np.float64),
    }


def evaluate_weather_at(
    corpus: Optional[Dict[str, np.ndarray]],
    now_unix: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Interpolate forecast corpus at `now_unix`, or walk forward offline if stale/missing."""
    if corpus is None or len(corpus["times"]) == 0:
        return climatology_fields(now_unix)

    times = corpus["times"]
    has_snow = "snow" in corpus and corpus["snow"].shape == corpus["low_mid"].shape
    has_temp = "temp_c" in corpus and corpus["temp_c"].shape == corpus["low_mid"].shape
    if now_unix <= float(times[0]):
        clim = climatology_fields(now_unix)
        sn0 = corpus["snow"][0] if has_snow else clim[4]
        tc0 = corpus["temp_c"][0] if has_temp else clim[5]
        return (
            corpus["low_mid"][0],
            corpus["high"][0],
            corpus["wind_u"][0],
            corpus["wind_v"][0],
            sn0,
            tc0,
        )
    if now_unix <= float(times[-1]):
        idx = int(np.searchsorted(times, now_unix, side="right")) - 1
        idx = max(0, min(len(times) - 2, idx))
        t0, t1 = float(times[idx]), float(times[idx + 1])
        frac = float((now_unix - t0) / max(t1 - t0, 1.0))
        clim = climatology_fields(now_unix)
        sn = (
            corpus["snow"][idx] * (1.0 - frac) + corpus["snow"][idx + 1] * frac
            if has_snow
            else clim[4]
        )
        tc = (
            corpus["temp_c"][idx] * (1.0 - frac) + corpus["temp_c"][idx + 1] * frac
            if has_temp
            else clim[5]
        )
        return (
            corpus["low_mid"][idx] * (1.0 - frac) + corpus["low_mid"][idx + 1] * frac,
            corpus["high"][idx] * (1.0 - frac) + corpus["high"][idx + 1] * frac,
            corpus["wind_u"][idx] * (1.0 - frac) + corpus["wind_u"][idx + 1] * frac,
            corpus["wind_v"][idx] * (1.0 - frac) + corpus["wind_v"][idx + 1] * frac,
            sn,
            tc,
        )

    clim_last = climatology_fields(float(times[-1]))
    sn_last = corpus["snow"][-1] if has_snow else clim_last[4]
    tc_last = corpus["temp_c"][-1] if has_temp else clim_last[5]
    return walk_forward_offline(
        corpus["low_mid"][-1],
        corpus["high"][-1],
        corpus["wind_u"][-1],
        corpus["wind_v"][-1],
        sn_last,
        tc_last,
        float(times[-1]),
        now_unix,
    )


def encode_weather_rgba_png(
    low_mid: np.ndarray,
    high: np.ndarray,
    wind_u: np.ndarray,
    wind_v: np.ndarray,
    snow_cov: np.ndarray,
    temp_c: np.ndarray,
    out_w: int = OUT_W,
    out_h: int = OUT_H,
) -> bytes:
    """Upsample (12, 24) spherical grid into 180x180 RGBA atlas (top=clouds+wind, bottom=snow+temp)."""
    out_lons = np.linspace(-180.0 + 180.0 / out_w, 180.0 - 180.0 / out_w, out_w, dtype=np.float64)
    out_lats = np.linspace(90.0 - 90.0 / out_h, -90.0 + 90.0 / out_h, out_h, dtype=np.float64)

    lon_idx = ((out_lons - GRID_LONS[0]) / (360.0 / GRID_NLON))[None, :]
    lat_idx = ((GRID_LATS[0] - out_lats) / ((GRID_LATS[0] - GRID_LATS[-1]) / (GRID_NLAT - 1)))[:, None]
    lon_grid = np.broadcast_to(lon_idx, (out_h, out_w))
    lat_grid = np.broadcast_to(lat_idx, (out_h, out_w))

    r = np.clip(bilinear_periodic(low_mid, lon_grid, lat_grid), 0.0, 1.0)
    g = np.clip(bilinear_periodic(high, lon_grid, lat_grid), 0.0, 1.0)
    b = np.clip(bilinear_periodic(wind_u, lon_grid, lat_grid) / (2.0 * MAX_WIND_MS) + 0.5, 0.0, 1.0)
    a = np.clip(bilinear_periodic(wind_v, lon_grid, lat_grid) / (2.0 * MAX_WIND_MS) + 0.5, 0.0, 1.0)
    sn = np.clip(bilinear_periodic(snow_cov, lon_grid, lat_grid), 0.0, 1.0)
    tc = np.clip((bilinear_periodic(temp_c, lon_grid, lat_grid) + 45.0) / 90.0, 0.0, 1.0)

    # Smoothly blend toward zonal mean near both poles (|lat| > 72 deg) to eliminate radial pole spokes
    pole_w = np.clip((np.abs(out_lats) - 72.0) / 14.0, 0.0, 1.0).astype(np.float32)
    pole_w = (pole_w * pole_w * (3.0 - 2.0 * pole_w))[:, None]
    r = r * (1.0 - pole_w) + np.mean(r, axis=1, keepdims=True) * pole_w
    g = g * (1.0 - pole_w) + np.mean(g, axis=1, keepdims=True) * pole_w
    b = b * (1.0 - pole_w) + 0.5 * pole_w
    a = a * (1.0 - pole_w) + 0.5 * pole_w
    sn = sn * (1.0 - pole_w) + np.mean(sn, axis=1, keepdims=True) * pole_w
    tc = tc * (1.0 - pole_w) + np.mean(tc, axis=1, keepdims=True) * pole_w

    rgba = np.empty((out_h * 2, out_w, 4), dtype=np.uint8)
    # Top half (rows 0..out_h): clouds + wind vectors
    rgba[:out_h, :, 0] = np.round(r * 255.0).astype(np.uint8)
    rgba[:out_h, :, 1] = np.round(g * 255.0).astype(np.uint8)
    rgba[:out_h, :, 2] = np.round(b * 255.0).astype(np.uint8)
    rgba[:out_h, :, 3] = np.round(a * 255.0).astype(np.uint8)
    # Bottom half (rows out_h..2*out_h): R = live snow cover, G = 255 (valid), B = temperature_2m (-45..+45 C)
    rgba[out_h:, :, 0] = np.round(sn * 255.0).astype(np.uint8)
    rgba[out_h:, :, 1] = 255
    rgba[out_h:, :, 2] = np.round(tc * 255.0).astype(np.uint8)
    rgba[out_h:, :, 3] = 255

    buf = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def parse_kp_payload(payload: bytes) -> float:
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("empty Kp payload")
    for row in reversed(data):
        if isinstance(row, dict) and "Kp" in row:
            return max(0.0, min(9.0, float(row["Kp"])))
        if isinstance(row, list) and len(row) >= 2:
            try:
                return max(0.0, min(9.0, float(row[1])))
            except (TypeError, ValueError):
                continue
    raise ValueError("no numeric Kp value found")


def update_weather(
    cache_dir: Path,
    weather_api: str,
    now_unix: float,
    refresh_hours: float,
    force_fetch: bool,
    offline: bool,
    timeout: float,
) -> None:
    corpus_path = cache_dir / "weather-corpus.npz"
    corpus: Optional[Dict[str, np.ndarray]] = None
    if corpus_path.is_file():
        try:
            with np.load(corpus_path) as data:
                corpus = {k: data[k] for k in data.files}
        except OSError:
            corpus = None

    stale = True
    if corpus is not None and "fetched_at" in corpus and len(corpus["fetched_at"]) > 0:
        age_hours = (now_unix - float(corpus["fetched_at"][0])) / 3600.0
        stale = age_hours >= refresh_hours

    if not offline and (force_fetch or stale):
        try:
            corpus = fetch_open_meteo_corpus(weather_api, timeout=timeout)
            buf = io.BytesIO()
            np.savez_compressed(buf, **corpus)
            atomic_write_bytes(corpus_path, buf.getvalue())
        except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
            print(f"niri-earth-live-update: weather fetch skipped, walking forward offline ({exc})", file=sys.stderr)

    lm, hi, wu, wv, sn, tc = evaluate_weather_at(corpus, now_unix)
    png_bytes = encode_weather_rgba_png(lm, hi, wu, wv, sn, tc)
    atomic_write_bytes(cache_dir / "earth-weather.png", png_bytes)


def update_kp(cache_dir: Path, kp_url: str, now_unix: float, offline: bool, timeout: float) -> None:
    kp_path = cache_dir / "aurora-kp"
    kp_state_path = cache_dir / "space-weather.json"
    kp_val: Optional[float] = None

    if not offline:
        try:
            raw = fetch_url(kp_url, timeout=timeout)
            kp_val = parse_kp_payload(raw)
            atomic_write_bytes(
                kp_state_path,
                json.dumps({"kp": kp_val, "fetched_at": now_unix}).encode("utf-8"),
            )
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"niri-earth-live-update: Kp fetch skipped, relaxing offline ({exc})", file=sys.stderr)

    if kp_val is None:
        if kp_state_path.is_file():
            try:
                st = json.loads(kp_state_path.read_text(encoding="utf-8"))
                age_h = max(0.0, (now_unix - float(st.get("fetched_at", now_unix))) / 3600.0)
                # Exponentially relax toward quiet solar baseline (Kp = 2.2) when offline
                kp_val = 2.2 + (float(st.get("kp", 2.2)) - 2.2) * math.exp(-age_h / 24.0)
            except (OSError, ValueError):
                kp_val = 2.2
        else:
            kp_val = 2.2

    atomic_write_bytes(kp_path, f"{kp_val:.2f}\n".encode("utf-8"))


def parse_iss_tle_payload(payload: bytes) -> str:
    text = payload.decode("utf-8").strip()
    if text.startswith("{"):
        data = json.loads(text)
        l1 = str(data.get("line1", "")).strip()
        l2 = str(data.get("line2", "")).strip()
        hdr = str(data.get("header", "ISS (ZARYA)")).strip() or "ISS (ZARYA)"
        if l1.startswith("1 ") and l2.startswith("2 "):
            return f"{hdr}\n{l1}\n{l2}\n"
        raise ValueError("JSON payload missing valid TLE line1/line2")
    l1 = ""
    l2 = ""
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("1 ") and len(s) >= 68:
            l1 = s
        elif s.startswith("2 ") and len(s) >= 63:
            l2 = s
    if l1 and l2:
        return f"ISS (ZARYA)\n{l1}\n{l2}\n"
    raise ValueError("no valid NORAD TLE lines found")


def update_iss_tle(
    cache_dir: Path,
    iss_tle_url: str,
    now_unix: float,
    refresh_hours: float,
    force_fetch: bool,
    offline: bool,
    timeout: float,
) -> None:
    tle_path = cache_dir / "iss.tle"
    meta_path = cache_dir / "iss-tle-meta.json"
    stale = True
    if tle_path.is_file() and meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            age_h = (now_unix - float(meta.get("fetched_at", 0.0))) / 3600.0
            stale = age_h >= refresh_hours
        except (OSError, ValueError):
            stale = True

    if not offline and (force_fetch or stale):
        try:
            raw = fetch_url(iss_tle_url, timeout=timeout)
            tle_txt = parse_iss_tle_payload(raw)
            atomic_write_bytes(tle_path, tle_txt.encode("utf-8"))
            atomic_write_bytes(
                meta_path,
                json.dumps({"fetched_at": now_unix}).encode("utf-8"),
            )
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"niri-earth-live-update: ISS TLE fetch skipped, keeping cached TLE ({exc})", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path.home() / ".cache" / "niri",
        help="Target cache directory (default: ~/.cache/niri)",
    )
    parser.add_argument("--weather-api", default=DEFAULT_WEATHER_API)
    parser.add_argument("--kp-url", default=DEFAULT_KP_URL)
    parser.add_argument("--iss-tle-url", default=DEFAULT_ISS_TLE_URL)
    parser.add_argument("--refresh-hours", type=float, default=6.0)
    parser.add_argument("--force-fetch", action="store_true")
    parser.add_argument("--offline", action="store_true", help="Skip network fetches and walk forward locally")
    parser.add_argument("--now", type=float, default=None, help="Override Unix timestamp (for deterministic tests)")
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()

    now_unix = args.now if args.now is not None else time.time()
    update_weather(
        args.cache_dir,
        args.weather_api,
        now_unix,
        args.refresh_hours,
        args.force_fetch,
        args.offline,
        args.timeout,
    )
    update_kp(args.cache_dir, args.kp_url, now_unix, args.offline, min(args.timeout, 15.0))
    update_iss_tle(
        args.cache_dir,
        args.iss_tle_url,
        now_unix,
        args.refresh_hours,
        args.force_fetch,
        args.offline,
        min(args.timeout, 15.0),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
