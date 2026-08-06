#!/usr/bin/env python3
"""
basin_pipeline.py — reproducible drainage-basin delineation from public 30 m DEMs.

This is a parameterised generalisation of the Rio Piracanga survey. Point it at
any outlet (coastal or inland) and it reproduces the same pipeline and the same
deliverable set: basin polygon, divide with per-point confidence, summits,
hypsometry, metrics, robustness tests, XLSX, GeoJSON, PNG renderings.

METHOD (identical to the Piracanga report)
  1. Read Copernicus GLO-30 tiles (1 arc-second DSM) from the AWS Open Data
     mirror, windowed to the area of interest. Optional SRTM 1-arcsec for a
     second-model robustness run.
  2. Optionally burn OSM waterways into the surface (robustness test only).
  3. Priority-flood depression filling with an epsilon gradient, seeded from
     the ocean mask and the grid edge. Removes sinks AND gives every cell on a
     flat a defined downslope neighbour.
  4. D8 steepest descent on the filled surface, distances weighted for the
     anisotropic geographic cell (a 1" cell is ~30.0 m E-W by ~30.8 m N-S at
     14 deg S; the ratio changes with latitude).
  5. Flow accumulation in descending-elevation topological order — each cell
     visited exactly once, no recursion.
  6. Outlet: either the coordinates you give, or the highest-accumulation cell
     within a search radius of a reference point / OSM river mouth.
  7. Basin = upstream contributing area of the outlet, holes filled, largest
     connected component retained. The divide is the 0.5 contour of that mask.
  8. Metrics, summits (prominence-filtered local maxima on the divide),
     hypsometric curve, divide profile with local-relief confidence.
  9. Robustness: stream-burn IoU and second-DEM IoU.

BRAZIL EXTRAS
  - SIRGAS 2000 / UTM zone auto-detected from the centroid (EPSG:319xx).
  - Optional cross-check against ANA/SNIRH official ottobacia layers if you
    supply a local shapefile/GeoPackage (--ana-basins).
  - Warns about DSM canopy bias under Atlantic Forest / cabruca, and about
    coastal-plain low-relief divides, both of which dominated the Piracanga
    uncertainty budget.

USAGE
  # southern Bahia coastal river, outlet known
  python basin_pipeline.py --name "Rio Piracanga" \
      --outlet -14.21847 -38.99069 --bbox -39.12 -14.30 -38.96 -14.16 \
      --coastal --out ./piracanga

  # snap the outlet to the biggest channel near a rough guess
  python basin_pipeline.py --name "Rio Serigi" \
      --outlet-near -14.31 -38.99 --snap-km 2.7 \
      --bbox -39.15 -14.42 -38.95 -14.24 --coastal --out ./serigi

  # inland gauge station, no coast
  python basin_pipeline.py --name "Rio Almada em Castelo Novo" \
      --outlet -14.6580 -39.3050 --bbox -39.75 -14.85 -39.15 -14.45 \
      --out ./almada

  # full robustness suite (slower: downloads SRTM + OSM)
  python basin_pipeline.py ... --robustness

DEPENDENCIES
  pip install numpy scipy rasterio shapely pyproj openpyxl matplotlib requests

LICENCE / ATTRIBUTION of the data you will be using
  Copernicus GLO-30: (c) DLR e.V. 2010-2014 / Airbus DS GmbH 2019, provided
    under COPERNICUS by the European Union and ESA.
  NASA SRTM: public domain (NASA/USGS).
  OpenStreetMap: (c) OpenStreetMap contributors, ODbL.
Reproduce these lines in anything you publish.
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import os
import sys
import warnings
from dataclasses import dataclass, field, asdict

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

# --------------------------------------------------------------------------
# Configuration constants — the tunable parts of the method.
# --------------------------------------------------------------------------

COP30_S3 = ("https://copernicus-dem-30m.s3.amazonaws.com/"
            "Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM/"
            "Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM.tif")

# NASA SRTM 1-arcsec via the OpenTopography / AWS mirrors. The USGS endpoint
# needs an Earthdata login, so we default to the S3 mirror that does not.
SRTM_S3 = ("https://s3.amazonaws.com/elevation-tiles-prod/skadi/"
           "{ns}{lat:02d}/{ns}{lat:02d}{ew}{lon:03d}.hgt.gz")

# Overpass returns 406 to requests that do not identify themselves, and the
# main instance rate-limits hard. Mirrors are tried in order.
OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.osm.ch/api/interpreter",
]
USER_AGENT = "basin_pipeline/1.0 (drainage basin delineation; contact: you@example.org)"

DEFAULTS = dict(
    sea_level_m=0.5,        # cells at/below this are ocean when --coastal
    snap_km=2.7,            # outlet search radius (Piracanga used 2.7 km)
    snap_exact_m=250.0,     # snap radius when you pass --outlet directly
    srtm_snap_min_m=2000.0, # minimum snap radius for the second-DEM run
    prominence_m=12.0,      # summit prominence threshold
    summit_min_sep_km=0.8,  # minimum spacing between reported summits
    relief_radius_m=90.0,   # window for local relief -> divide confidence.
                            # CALIBRATED: 90 m reproduces the Piracanga report's
                            # 26.2% low-confidence figure (this run: 26.7%). The
                            # result is very sensitive to it — 300 m gives 1.8%.
                            # Keep it fixed across basins or your numbers are
                            # not comparable.
    conf_low_m=8.0,         # < this local relief = low confidence
    conf_high_m=20.0,       # >= this = high confidence
    channel_cells=280,      # flow-accumulation threshold defining a channel.
                            # CALIBRATED to reproduce Piracanga's 1.391 km/km2
                            # (this run: 1.384). 280 cells = 0.26 km2 of
                            # contributing area. Drainage density is meaningless
                            # without this number quoted alongside it.
    burn_depth_m=12.0,      # stream burning depth for the robustness run
    burn_snap_m=500.0,      # raio para re-ancorar a foz no teste de queima
    simplify_m=60.0,        # divide simplification tolerance for the light layer
    epsilon=1e-4,           # priority-flood epsilon gradient (metres)
)

D8_OFFSETS = [(-1, -1), (-1, 0), (-1, 1),
              (0, -1),           (0, 1),
              (1, -1),  (1, 0),  (1, 1)]


# --------------------------------------------------------------------------
# Geodesy helpers
# --------------------------------------------------------------------------

def cell_size_m(lat_deg: float, res_deg: float) -> tuple[float, float]:
    """Ground size of one DEM cell at a given latitude. Returns (dx, dy) metres.

    A 1 arc-second cell is not square: N-S is essentially constant (~30.8 m)
    while E-W shrinks as cos(lat). At 14 deg S that is 29.97 x 30.71 m, exactly
    the figures quoted in the Piracanga method note. Ignoring this biases every
    length and slope you compute.
    """
    m_per_deg_lat = (111132.92
                     - 559.82 * math.cos(2 * math.radians(lat_deg))
                     + 1.175 * math.cos(4 * math.radians(lat_deg)))
    m_per_deg_lon = (111412.84 * math.cos(math.radians(lat_deg))
                     - 93.5 * math.cos(3 * math.radians(lat_deg)))
    return res_deg * m_per_deg_lon, res_deg * m_per_deg_lat


def sirgas_utm_epsg(lon: float, lat: float) -> int:
    """SIRGAS 2000 / UTM EPSG code. Brazil south zones are 3198x, north 3197x.

    Zone 24S (southern Bahia) -> EPSG:31984, which is what the Piracanga
    report used. For anywhere outside Brazil this falls back to WGS84 UTM.
    """
    zone = int((lon + 180) // 6) + 1
    if -74 <= lon <= -34 and -34 <= lat <= 6:          # Brazil-ish
        if lat < 0 and 17 <= zone <= 25:
            return 31960 + zone                        # 31977..31985 (S)
        if lat >= 0 and 18 <= zone <= 22:
            return 31950 + zone                        # 31968..31972 (N)
    return (32700 if lat < 0 else 32600) + zone        # WGS84 UTM fallback


# --------------------------------------------------------------------------
# DEM acquisition
# --------------------------------------------------------------------------

def _tile_names(bbox):
    w, s, e, n = bbox
    for lat in range(math.floor(s), math.floor(n) + 1):
        for lon in range(math.floor(w), math.floor(e) + 1):
            yield lat, lon


def fetch_cop30(bbox, cache_dir):
    """Mosaic Copernicus GLO-30 over bbox=(w,s,e,n). Returns (dem, transform, crs).

    Reads windowed via GDAL's /vsicurl so only the needed bytes move. Tiles are
    1x1 degree COGs named by the SW corner of the tile.
    """
    import rasterio
    from rasterio.merge import merge
    from rasterio.windows import from_bounds

    os.makedirs(cache_dir, exist_ok=True)
    key = "cop30_" + "_".join(f"{v:.5f}" for v in bbox)
    npy = os.path.join(cache_dir, key + ".npy")
    trj = os.path.join(cache_dir, key + ".json")
    if os.path.exists(npy) and os.path.exists(trj):
        from rasterio.transform import Affine
        from rasterio.crs import CRS
        meta = json.load(open(trj))
        print("      (cached)")
        return np.load(npy), Affine(*meta["transform"]), CRS.from_epsg(4326)

    srcs = []
    for lat, lon in _tile_names(bbox):
        url = COP30_S3.format(ns="S" if lat < 0 else "N", lat=abs(lat),
                              ew="W" if lon < 0 else "E", lon=abs(lon))
        try:
            srcs.append(rasterio.open("/vsicurl/" + url))
        except Exception as exc:                                   # ocean tiles
            print(f"  . tile {lat},{lon} unavailable ({exc.__class__.__name__})"
                  " — assumed all-ocean", file=sys.stderr)
    if not srcs:
        raise RuntimeError("No Copernicus tiles cover that bbox.")
    arr, transform = merge(srcs, bounds=bbox)
    crs = srcs[0].crs
    for s in srcs:
        s.close()
    dem = arr[0].astype(np.float32)
    dem[dem < -400] = np.nan
    np.save(npy, dem)
    json.dump({"transform": [transform.a, transform.b, transform.c,
                             transform.d, transform.e, transform.f]},
              open(trj, "w"))
    return dem, transform, crs


def fetch_srtm(bbox, cache_dir):
    """SRTM 1-arcsec mosaic CROPPED TO BBOX — the independent-DEM check.

    Tiles are whole degrees, so the raw mosaic is much larger than the area of
    interest. It must be cropped to exactly the same window as the Copernicus
    grid before any IoU is computed, otherwise you are comparing a basin
    against a mostly-empty canvas and the number is meaningless.
    """
    import gzip
    import requests
    from rasterio.transform import from_origin

    os.makedirs(cache_dir, exist_ok=True)
    w, s, e, n = bbox
    res = 1 / 3600
    rows = []
    for lat in range(math.floor(n), math.floor(s) - 1, -1):
        cols = []
        for lon in range(math.floor(w), math.floor(e) + 1):
            key = f"{'S' if lat < 0 else 'N'}{abs(lat):02d}{'W' if lon < 0 else 'E'}{abs(lon):03d}"
            path = os.path.join(cache_dir, key + ".npy")
            if os.path.exists(path):
                tile = np.load(path)
            else:
                url = SRTM_S3.format(ns="S" if lat < 0 else "N", lat=abs(lat),
                                     ew="W" if lon < 0 else "E", lon=abs(lon))
                try:
                    raw = gzip.decompress(requests.get(url, timeout=180).content)
                    tile = np.frombuffer(raw, ">i2").reshape(3601, 3601).astype(np.float32)
                    tile[tile <= -32000] = np.nan
                except Exception as exc:
                    print(f"  . SRTM {key} unavailable ({exc.__class__.__name__})"
                          " — assumed all-ocean", file=sys.stderr)
                    tile = np.zeros((3601, 3601), np.float32)
                np.save(path, tile)
            cols.append(tile[:-1, :-1])          # drop the 1-cell tile overlap
        rows.append(np.hstack(cols))
    full = np.vstack(rows)

    lat_top = math.floor(n) + 1
    lon_left = math.floor(w)
    # crop to bbox
    r0 = int(round((lat_top - n) / res))
    r1 = int(round((lat_top - s) / res))
    c0 = int(round((w - lon_left) / res))
    c1 = int(round((e - lon_left) / res))
    r0, c0 = max(r0, 0), max(c0, 0)
    r1, c1 = min(r1, full.shape[0]), min(c1, full.shape[1])
    sub = full[r0:r1, c0:c1]
    tr = from_origin(lon_left + c0 * res, lat_top - r0 * res, res, res)
    return sub, tr


def fetch_osm_waterways(bbox, name_filter=None, cache_dir=None):
    """Waterway centrelines from Overpass. Used to anchor the outlet and,
    optionally, to stream-burn for the robustness run.

    Cached on disk: the public Overpass instances routinely 504 or rate-limit,
    and a burn test that silently ran on zero lines would report a perfect
    IoU — the most dangerous possible failure, since it looks like a pass.
    """
    import requests
    w, s, e, n = bbox

    cpath = None
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        cpath = os.path.join(cache_dir,
                             "osm_" + "_".join(f"{v:.5f}" for v in bbox) + ".json")
        if os.path.exists(cpath):
            lines = json.load(open(cpath, encoding="utf-8"))
            if lines:
                print(f"  . OSM waterways from cache ({len(lines)} ways)")
                return lines

    q = f"""[out:json][timeout:120];
    (way["waterway"~"river|stream"]({s},{w},{n},{e}););
    out geom;"""
    last = None
    els = None
    for url in OVERPASS_MIRRORS:
        try:
            r = requests.post(url, data={"data": q}, timeout=180,
                              headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            els = r.json().get("elements", [])
            break
        except Exception as exc:
            last = exc
            print(f"  . overpass mirror {url} failed ({exc})", file=sys.stderr)
    if els is None:
        raise RuntimeError(f"all Overpass mirrors failed: {last}")
    lines = []
    for el in els:
        if "geometry" not in el:
            continue
        nm = el.get("tags", {}).get("name", "")
        if name_filter and name_filter.lower() not in nm.lower():
            continue
        lines.append([(p["lon"], p["lat"]) for p in el["geometry"]])
    if cpath and lines:
        json.dump(lines, open(cpath, "w", encoding="utf-8"))
    return lines


# --------------------------------------------------------------------------
# Core hydrology
# --------------------------------------------------------------------------

def priority_flood_fill(dem, nodata_mask, seed_mask, epsilon):
    """Barnes et al. (2014) priority-flood + epsilon.

    Seeds are the ocean cells and the grid edge — water may only leave the
    domain there. The epsilon increment guarantees a monotone downslope path
    across filled flats, which is what makes D8 well-defined on a coastal
    plain. Without it you get parallel-flow artefacts and a divide that is an
    artefact of scan order rather than of terrain.
    """
    ny, nx = dem.shape
    filled = np.where(nodata_mask, np.inf, dem).astype(np.float64)
    closed = np.zeros((ny, nx), bool)
    pq = []
    ys, xs = np.nonzero(seed_mask & ~nodata_mask)
    for y, x in zip(ys, xs):
        heapq.heappush(pq, (float(dem[y, x]), int(y), int(x)))
        closed[y, x] = True
    while pq:
        z, y, x = heapq.heappop(pq)
        filled[y, x] = z
        for dy, dx in D8_OFFSETS:
            ny_, nx_ = y + dy, x + dx
            if 0 <= ny_ < ny and 0 <= nx_ < nx and not closed[ny_, nx_] \
                    and not nodata_mask[ny_, nx_]:
                closed[ny_, nx_] = True
                zz = max(float(dem[ny_, nx_]), z + epsilon)
                heapq.heappush(pq, (zz, ny_, nx_))
    filled[nodata_mask] = np.nan
    return filled.astype(np.float32)


def d8_flow_dirs(filled, dx, dy):
    """Steepest-descent direction index per cell (0..7), -1 where undefined.

    Slope is drop divided by TRUE ground distance, so the anisotropic cell is
    respected. This matters most on gentle terrain, which is exactly where
    the divide is least certain.
    """
    ny, nx = filled.shape
    dist = np.array([math.hypot(dx, dy), dy, math.hypot(dx, dy),
                     dx, dx,
                     math.hypot(dx, dy), dy, math.hypot(dx, dy)], np.float32)
    best = np.full((ny, nx), -1, np.int8)
    best_slope = np.zeros((ny, nx), np.float32)
    z = filled
    for k, (oy, ox) in enumerate(D8_OFFSETS):
        nb = np.full((ny, nx), np.nan, np.float32)
        ys = slice(max(0, -oy), ny - max(0, oy))
        xs = slice(max(0, -ox), nx - max(0, ox))
        ys2 = slice(max(0, oy), ny - max(0, -oy))
        xs2 = slice(max(0, ox), nx - max(0, -ox))
        nb[ys, xs] = z[ys2, xs2]
        slope = (z - nb) / dist[k]
        better = np.nan_to_num(slope, nan=-1) > best_slope
        best_slope = np.where(better, np.nan_to_num(slope, nan=-1), best_slope)
        best = np.where(better, k, best).astype(np.int8)
    best[np.isnan(z)] = -1
    return best


def flow_accumulation(filled, dirs):
    """Accumulation by descending-elevation topological order: each cell once.

    Sorting by elevation is legal because priority-flood guarantees every flow
    path is strictly descending, so an argsort of the filled surface IS a valid
    topological order of the flow graph. This is O(n log n) with no recursion,
    which is what lets a 40 km2 basin run in seconds and a 4000 km2 one run at
    all.
    """
    ny, nx = filled.shape
    acc = np.ones((ny, nx), np.float64)
    acc[np.isnan(filled)] = 0
    flat = np.where(np.isnan(filled), -np.inf, filled).ravel()
    order = np.argsort(flat)[::-1]
    d = dirs.ravel()
    a = acc.ravel()
    for idx in order:
        k = d[idx]
        if k < 0:
            continue
        oy, ox = D8_OFFSETS[k]
        y, x = divmod(int(idx), nx)
        ny_, nx_ = y + oy, x + ox
        if 0 <= ny_ < ny and 0 <= nx_ < nx:
            a[ny_ * nx + nx_] += a[idx]
    return a.reshape(ny, nx)


def upstream_basin(dirs, outlet_yx):
    """Everything that drains to the outlet, by reverse traversal of D8."""
    ny, nx = dirs.shape
    mask = np.zeros((ny, nx), bool)
    stack = [outlet_yx]
    mask[outlet_yx] = True
    # precompute the receiver index of every cell
    while stack:
        y, x = stack.pop()
        for k, (oy, ox) in enumerate(D8_OFFSETS):
            uy, ux = y - oy, x - ox
            if 0 <= uy < ny and 0 <= ux < nx and not mask[uy, ux] and dirs[uy, ux] == k:
                mask[uy, ux] = True
                stack.append((uy, ux))
    return mask


def clean_mask(mask):
    """Fill interior holes, keep the largest connected component."""
    from scipy import ndimage
    lab, n = ndimage.label(mask)
    if n > 1:
        sizes = ndimage.sum(mask, lab, range(1, n + 1))
        mask = lab == (int(np.argmax(sizes)) + 1)
    return ndimage.binary_fill_holes(mask)


# --------------------------------------------------------------------------
# Divide, summits, metrics
# --------------------------------------------------------------------------

def divide_polygon(mask, transform):
    """0.5 contour of the basin mask -> lon/lat ring, in traversal order."""
    from skimage import measure  # optional; falls back below if absent
    cs = measure.find_contours(mask.astype(float), 0.5)
    ring = max(cs, key=len)
    lon, lat = rc_to_lonlat(ring[:, 0], ring[:, 1], transform)
    return np.column_stack([lon, lat])


def divide_polygon_fallback(mask, transform):
    """Marching squares without scikit-image: trace the boundary cells.

    Coarser than find_contours (cell-centre resolution rather than sub-cell),
    but it keeps the script runnable with only numpy/scipy installed.
    """
    from scipy import ndimage
    edge = mask & ~ndimage.binary_erosion(mask)
    ys, xs = np.nonzero(edge)
    pts = list(zip(ys.tolist(), xs.tolist()))
    if not pts:
        raise RuntimeError("empty basin")
    remaining = set(pts)
    start = pts[0]
    ordered = [start]
    remaining.discard(start)
    cur = start
    while remaining:
        cy, cx = cur
        nxt = min(remaining, key=lambda p: (p[0] - cy) ** 2 + (p[1] - cx) ** 2)
        if (nxt[0] - cy) ** 2 + (nxt[1] - cx) ** 2 > 8:   # jumped: ring closed
            break
        ordered.append(nxt)
        remaining.discard(nxt)
        cur = nxt
    arr = np.array(ordered, float)
    lon, lat = rc_to_lonlat(arr[:, 0], arr[:, 1], transform)
    return np.column_stack([lon, lat])


def rc_to_lonlat(rows, cols, transform):
    lon = transform.c + (np.asarray(cols) + 0.5) * transform.a
    lat = transform.f + (np.asarray(rows) + 0.5) * transform.e
    return lon, lat


def lonlat_to_rc(lon, lat, transform):
    col = int((lon - transform.c) / transform.a)
    row = int((lat - transform.f) / transform.e)
    return row, col


def local_relief(dem, radius_cells):
    from scipy import ndimage
    z = np.nan_to_num(dem, nan=0.0)
    size = int(2 * radius_cells + 1)
    return (ndimage.maximum_filter(z, size=size)
            - ndimage.minimum_filter(z, size=size))


def classify_confidence(relief, low, high):
    """0 = low, 1 = moderate, 2 = high. The honesty layer.

    Where local relief is small, no 30 m model can say where the divide runs:
    the algorithm has to put the line somewhere and it does, but the terrain
    is not the thing deciding. In the Piracanga basin 26% of the divide fell
    in this category, essentially all of it in the coastal plain. Report this
    number; a boundary quoted without it is overclaiming.
    """
    c = np.full(relief.shape, 1, np.int8)
    c[relief < low] = 0
    c[relief >= high] = 2
    return c


def find_summits(divide_lonlat, elevs, prominence, min_sep_km, along_km):
    """Local maxima along the divide with >= `prominence` of drop on both sides."""
    n = len(elevs)
    cand = []
    for i in range(n):
        e = elevs[i]
        drop_l = drop_r = 0.0
        for j in range(i - 1, max(-1, i - 400), -1):
            if elevs[j] > e:
                break
            drop_l = max(drop_l, e - elevs[j])
        for j in range(i + 1, min(n, i + 400)):
            if elevs[j] > e:
                break
            drop_r = max(drop_r, e - elevs[j])
        if min(drop_l, drop_r) >= prominence:
            cand.append(i)
    cand.sort(key=lambda i: -elevs[i])
    kept = []
    for i in cand:
        if all(abs(along_km[i] - along_km[j]) >= min_sep_km for j in kept):
            kept.append(i)
    kept.sort(key=lambda i: -elevs[i])
    return kept


def hypsometric_curve(dem, mask, n=60):
    z = dem[mask]
    z = z[~np.isnan(z)]
    if z.size == 0:
        return []
    levels = np.linspace(z.min(), z.max(), n)
    return [[float((z >= lv).sum() / z.size), float(lv)] for lv in levels]


def longest_flow_path(dirs, mask, dx, dy, outlet_yx):
    """Longest descending path in the basin: (length_km, headwater_cell).

    Walks the flow tree UPSTREAM from the outlet in breadth-first order,
    accumulating true D8 step distance. Because the D8 field is a tree rooted
    at the outlet, every cell is reached exactly once and its distance is
    final when first assigned — one pass, exact, no iteration to convergence.

    Returns the cell at maximum distance, which is the HEADWATER. (An earlier
    version returned the argmax of a downstream-accumulating length field,
    which is the outlet itself — the length was right but the coordinate was
    the wrong end of the path.)
    """
    from collections import deque
    ny, nx = dirs.shape
    step = np.array([math.hypot(dx, dy), dy, math.hypot(dx, dy),
                     dx, dx, math.hypot(dx, dy), dy, math.hypot(dx, dy)])
    dist = np.full((ny, nx), -1.0)
    oy, ox = outlet_yx
    dist[oy, ox] = 0.0
    dq = deque([(oy, ox)])
    best_d, best_yx = 0.0, (oy, ox)
    while dq:
        y, x = dq.popleft()
        for k, (dy_, dx_) in enumerate(D8_OFFSETS):
            uy, ux = y - dy_, x - dx_
            if (0 <= uy < ny and 0 <= ux < nx and mask[uy, ux]
                    and dist[uy, ux] < 0 and dirs[uy, ux] == k):
                dist[uy, ux] = dist[y, x] + step[k]
                if dist[uy, ux] > best_d:
                    best_d, best_yx = dist[uy, ux], (uy, ux)
                dq.append((uy, ux))
    return best_d / 1000.0, best_yx


def iou(a, b):
    inter = np.logical_and(a, b).sum()
    union = np.logical_or(a, b).sum()
    return float(inter / union) if union else 0.0


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------

@dataclass
class Result:
    name: str
    metrics: dict = field(default_factory=dict)
    divide: list = field(default_factory=list)
    summits: list = field(default_factory=list)
    profile: list = field(default_factory=list)
    hypso: list = field(default_factory=list)
    outlet: dict = field(default_factory=dict)
    method: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def run(args):
    import rasterio  # noqa: F401  (import here so --help works without it)

    cfg = dict(DEFAULTS)
    for k in cfg:
        v = getattr(args, k, None)
        if v is not None:
            cfg[k] = v

    bbox = tuple(args.bbox)
    print(f"[1/9] Copernicus GLO-30 over {bbox}")
    dem, transform, crs = fetch_cop30(bbox, args.cache)
    res_deg = abs(transform.a)
    lat_mid = transform.f + transform.e * dem.shape[0] / 2
    dx, dy = cell_size_m(lat_mid, res_deg)
    cell_area = dx * dy
    print(f"      grid {dem.shape}, cell {dx:.2f} x {dy:.2f} m, "
          f"area {cell_area:.1f} m2")

    # Imposed hydrography: when you know where the river runs and the DEM does
    # not, field knowledge wins. This is NOT derived from the data — it is your
    # premise, and it is recorded as such in the report.
    # The ocean mask must come from the ORIGINAL surface. Computed after the
    # burn, the trench cells — lowered to negative values — would count as sea,
    # the whole channel would be swallowed by the mask, and the outlet search
    # would find nothing.
    dem_original = dem.copy()

    imposed = None
    if getattr(args, "burn_lines", None):
        lines = _load_lines(args.burn_lines)
        cells = set()
        for line in lines:
            for k in range(len(line) - 1):
                cells |= _segment_cells(dem.shape, line[k], line[k + 1], transform)
        # A trench with holes does not carry flow: D8 finds the gap, leaves the
        # ditch, and the imposition has no effect — yet the program runs to
        # completion and returns a plausible, wrong basin. Check it.
        gaps = _trench_gaps(cells)
        if gaps:
            raise RuntimeError(
                f"the imposed trench has {gaps} isolated cell(s) — it is "
                f"discontinuous. Densify the line in {args.burn_lines}.")
        corridor = burn_corridor(dem, cells, args.burn_lines_depth,
                                 args.burn_width_cells)
        n = int(corridor.sum())
        imposed = dict(file=os.path.basename(args.burn_lines),
                       n_lines=len(lines), n_cells=n,
                       width_cells=args.burn_width_cells,
                       depth_m=args.burn_lines_depth)
        print(f"      imposed hydrography: {len(lines)} line(s), corridor of "
              f"{n} cells lowered {args.burn_lines_depth:.0f} m")

    nodata = np.isnan(dem)
    if args.coastal:
        ocean = (~nodata) & (dem_original <= cfg["sea_level_m"])
        from scipy import ndimage
        lab, n = ndimage.label(ocean)
        if n:
            edge_labels = set(lab[0, :]) | set(lab[-1, :]) | set(lab[:, 0]) | set(lab[:, -1])
            edge_labels.discard(0)
            ocean = np.isin(lab, list(edge_labels)) if edge_labels else ocean
    else:
        ocean = np.zeros_like(dem, bool)

    seed = ocean.copy()
    seed[0, :] = seed[-1, :] = seed[:, 0] = seed[:, -1] = True
    seed &= ~nodata

    print("[2/9] priority-flood depression filling")
    filled = priority_flood_fill(dem, nodata, seed, cfg["epsilon"])

    print("[3/9] D8 flow directions")
    dirs = d8_flow_dirs(filled, dx, dy)

    print("[4/9] flow accumulation")
    acc = flow_accumulation(filled, dirs)

    print("[5/9] outlet")
    # ALWAYS snap, even for an "exact" outlet. A coordinate copied from a map
    # or a previous run will land a cell or two off the channel on YOUR grid,
    # and an unsnapped outlet on a hillslope returns a basin of 1 cell. The
    # only difference between --outlet and --outlet-near is the search radius.
    if args.outlet:
        glat, glon = args.outlet
        snap_m = cfg["snap_exact_m"]
    else:
        glat, glon = args.outlet_near
        snap_m = cfg["snap_km"] * 1000.0
    gy, gx = lonlat_to_rc(glon, glat, transform)
    rad = max(1, int(snap_m / min(dx, dy)))
    y0, y1 = max(0, gy - rad), min(dem.shape[0], gy + rad + 1)
    x0, x1 = max(0, gx - rad), min(dem.shape[1], gx + rad + 1)
    win = acc[y0:y1, x0:x1].copy()
    if args.coastal:
        # Exclude ocean cells only. Do NOT restrict to cells touching the sea:
        # in a drowned estuary the true channel outlet sits a few hundred metres
        # inland of the shoreline ring, and requiring adjacency snaps you onto a
        # 1-cell coastal gully. Excluding ocean is enough — the sea accumulates
        # everything and would otherwise always win.
        win = np.where(ocean[y0:y1, x0:x1], -1, win)
    yy, xx = np.unravel_index(int(np.argmax(win)), win.shape)
    oy, ox = y0 + yy, x0 + xx
    olon, olat = rc_to_lonlat([oy], [ox], transform)
    moved_m = math.hypot((olat[0] - glat) * dy / res_deg,
                         (olon[0] - glon) * dx / res_deg)
    print(f"      outlet at {olat[0]:.5f}, {olon[0]:.5f} "
          f"(accumulation {acc[oy, ox]:,.0f} cells, snapped {moved_m:.0f} m)")
    if acc[oy, ox] < 50:
        print("      ! WARNING: outlet has almost no upstream area. Your "
              "coordinate is probably not on the channel — widen --snap-exact-m "
              "or use --outlet-near.", file=sys.stderr)

    print("[6/9] upstream contributing area")
    # Shared estuary. In a shallow estuary two rivers that meet in brackish
    # water enter the ocean mask through neighbouring cells, and the model
    # treats them as separate basins — even when they genuinely join a few
    # tens of metres apart. If you know they join, union them. Every mouth
    # added is printed, so the sum can be audited rather than taken on faith.
    tributary_mouths = []
    if args.estuary_radius_m > 0:
        # Searching for cells adjacent to the sea is NOT enough. In a shallow
        # estuary the tributary ends in a 0 m sink behind the sand bar without
        # ever touching the ocean mask — the Rio Tijuipinho does exactly this,
        # dying 92 m from the Tijuipe mouth while never neighbouring the sea.
        # The right criterion is to sweep ALL cells in the radius in descending
        # accumulation order and keep those not already in the basin: each
        # distinct channel enters once, and cells of the same channel, whose
        # basins are subsets, drop out by themselves.
        rad = max(1, int(args.estuary_radius_m / min(dx, dy)))
        y0, y1 = max(0, oy - rad), min(dem.shape[0], oy + rad + 1)
        x0, x1 = max(0, ox - rad), min(dem.shape[1], ox + rad + 1)
        cand = []
        for yy, xx in np.argwhere(acc[y0:y1, x0:x1] >= args.estuary_min_cells):
            yy, xx = yy + y0, xx + x0
            if ocean[yy, xx]:
                continue
            cand.append((float(acc[yy, xx]), yy, xx))
        cand.sort(reverse=True)
        mask = np.zeros(dem.shape, bool)
        for accv, yy, xx in cand:
            if mask[yy, xx]:
                continue
            sub = upstream_basin(dirs, (yy, xx))
            mask |= sub
            lo_, la_ = rc_to_lonlat([yy], [xx], transform)
            tributary_mouths.append(dict(lat=float(la_[0]), lon=float(lo_[0]),
                                         cells=int(accv),
                                         area_km2=float(sub.sum() * cell_area / 1e6)))
        for t in tributary_mouths:
            print(f"      foz somada: {t['lat']:.5f},{t['lon']:.5f} "
                  f"{t['area_km2']:6.2f} km2")
        if len(tributary_mouths) < 2:
            print("      ! only one discharge in radius — the union changed nothing",
                  file=sys.stderr)
        mask = clean_mask(mask)
    else:
        mask = clean_mask(upstream_basin(dirs, (oy, ox)))
    area_km2 = mask.sum() * cell_area / 1e6
    print(f"      {mask.sum():,} cells = {area_km2:.2f} km2")

    # THE failure mode that produces a confident wrong answer: a bbox too small
    # for the basin. The pipeline happily returns a truncated catchment with a
    # divide that is really just the edge of your download, and nothing else in
    # the run looks wrong. Always check.
    touches_edge = bool(mask[0, :].any() or mask[-1, :].any()
                        or mask[:, 0].any() or mask[:, -1].any())
    if touches_edge:
        print("      !! BASIN TOUCHES THE BBOX EDGE — it is truncated. Widen "
              "--bbox and rerun. Every number below is wrong.", file=sys.stderr)

    print("[7/9] divide, profile, summits")
    try:
        ring = divide_polygon(mask, transform)
    except Exception:
        ring = divide_polygon_fallback(mask, transform)

    relief = local_relief(dem_original, max(1, int(cfg["relief_radius_m"] / min(dx, dy))))
    conf_grid = classify_confidence(relief, cfg["conf_low_m"], cfg["conf_high_m"])

    prof, along, elevs, confs = [], [], [], []
    cum = 0.0
    prev = None
    for lon, lat in ring:
        r, c = lonlat_to_rc(lon, lat, transform)
        r = min(max(r, 0), dem.shape[0] - 1)
        c = min(max(c, 0), dem.shape[1] - 1)
        z = float(np.nan_to_num(dem_original[r, c]))
        cf = int(conf_grid[r, c])
        if args.coastal and ocean[r, c]:
            cf = -1                                    # shoreline, not a divide
        if prev is not None:
            ddx = (lon - prev[0]) * dx / res_deg
            ddy = (lat - prev[1]) * dy / res_deg
            cum += math.hypot(ddx, ddy) / 1000.0
        prev = (lon, lat)
        prof.append([round(cum, 4), round(z, 1), round(lat, 5), round(lon, 5), cf])
        along.append(cum)
        elevs.append(z)
        confs.append(cf)

    epsg = sirgas_utm_epsg(float(np.mean(ring[:, 0])), float(np.mean(ring[:, 1])))
    to_utm = None
    try:
        from pyproj import Transformer
        to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    except Exception:
        pass

    summit_idx = find_summits(ring, elevs, cfg["prominence_m"],
                              cfg["summit_min_sep_km"], along)
    summits = []
    for rank, i in enumerate(summit_idx, 1):
        lon, lat = float(ring[i, 0]), float(ring[i, 1])
        e, nn = (to_utm.transform(lon, lat) if to_utm else (float("nan"),) * 2)
        summits.append(dict(rank=rank, lat=round(lat, 6), lon=round(lon, 6),
                            elev=round(elevs[i], 1), e=round(e, 1),
                            n=round(nn, 1), d=round(along[i], 2)))

    print("[8/9] metrics")
    lfp_km, head_yx = longest_flow_path(dirs, mask, dx, dy, (oy, ox))
    hlon, hlat = rc_to_lonlat([head_yx[0]], [head_yx[1]], transform)
    channels = (acc >= cfg["channel_cells"]) & mask
    drain_density = channels.sum() * ((dx + dy) / 2) / 1000.0 / max(area_km2, 1e-9)
    zin = dem_original[mask]
    zin = zin[~np.isnan(zin)]
    divide_z = np.array(elevs)
    low_pct = 100.0 * sum(1 for c in confs if c == 0) / max(len(confs), 1)

    metrics = dict(
        name=args.name,
        area_km2=area_km2,
        perimeter_km=float(along[-1]),
        outlet_lat=float(olat[0]), outlet_lon=float(olon[0]),
        elev_min=float(zin.min()), elev_max=float(zin.max()),
        elev_mean=float(zin.mean()), elev_median=float(np.median(zin)),
        relief_m=float(zin.max() - zin.min()),
        divide_elev_min=float(divide_z.min()),
        divide_elev_max=float(divide_z.max()),
        divide_elev_mean=float(divide_z.mean()),
        longest_flow_path_km=lfp_km,
        headwater_lat=float(hlat[0]), headwater_lon=float(hlon[0]),
        drainage_density_km_per_km2=float(drain_density),
        n_divide_vertices=len(ring),
        divide_pct_low_confidence=low_pct,
        cell_dx_m=dx, cell_dy_m=dy, cell_area_m2=cell_area,
        epsg_utm=epsg,
        bbox=dict(lon_min=bbox[0], lat_min=bbox[1], lon_max=bbox[2], lat_max=bbox[3]),
    )

    metrics["basin_touches_bbox_edge"] = touches_edge
    if tributary_mouths:
        metrics["estuary_mouths"] = tributary_mouths
    if imposed:
        metrics["imposed_hydrography"] = imposed

    notes = []
    if len(tributary_mouths) > 1:
        notes.append(
            f"UNIONED ESTUARY: this basin sums {len(tributary_mouths)} coastal "
            f"discharges within {args.estuary_radius_m:.0f} m of each other "
            "(" + "; ".join(f"{t['area_km2']:.2f} km2" for t in tributary_mouths)
            + "). The elevation model treats them as separate basins because "
            "they enter the sea through neighbouring cells; the union asserts "
            "that they join in the estuary — a field premise, not a result "
            "derived from the data.")
    if imposed:
        notes.append(
            f"IMPOSED HYDROGRAPHY: the channel course was forced from "
            f"{imposed['file']} ({imposed['n_lines']} line(s), "
            f"{imposed['n_cells']} cells lowered {imposed['depth_m']:.0f} m) "
            "before routing. The outlet position and the lower course are "
            "therefore the PREMISE of whoever supplied the line — not a result "
            "derived from the elevation model. The divide on well-defined "
            "relief is still data-derived and is unaffected by this.")
    if touches_edge:
        notes.append(
            "TRUNCATED: the basin reaches the edge of the downloaded area, so "
            "part of its catchment was never loaded. The area, perimeter and "
            "flow-path figures are lower bounds and the divide is partly just "
            "your bbox. Widen --bbox and rerun before using anything here.")
    if low_pct > 15:
        notes.append(
            f"{low_pct:.1f}% of the divide runs through ground with under "
            f"{cfg['conf_low_m']:.0f} m of local relief. There the line is where the "
            "algorithm had to put it, not where the terrain puts it. Do not use "
            "those segments for anything cadastral.")
    notes.append(
        "Copernicus GLO-30 is a SURFACE model. Under closed Atlantic Forest or "
        "cabruca shade-cacao canopy it measures near the top of the crown, so "
        "absolute elevations run high by roughly the canopy height. Divide "
        "POSITIONS are far less affected, because the bias is broadly uniform.")
    notes.append(
        f"Drainage density ({drain_density:.3f} km/km2) is a function of the "
        f"channel threshold, here {cfg['channel_cells']} cells "
        f"= {cfg['channel_cells'] * cell_area / 1e6:.2f} km2 of contributing "
        "area. Quote the threshold or the number means nothing, and never "
        "compare basins computed with different thresholds.")
    notes.append(
        "Nothing here is checked against a ground survey or an official ANA "
        "ottobacia delineation. Treat it as a candidate boundary. To cross-check, "
        "download the ANA/SNIRH ottobacias Otto level 5-7 for your region and "
        "compute the IoU against the polygon in the .geojson written here.")

    if args.robustness:
        print("[9/9] robustness runs")
        if imposed:
            # The stream-burn test measures sensitivity to imposing OSM
            # hydrography. If you have ALREADY imposed hydrography, it tests
            # what you yourself fixed — the number would look good and mean
            # nothing. Better not to report it.
            print("      stream-burn test: not applicable (imposed hydrography)")
            notes.append(
                "The stream-burn test does not apply to this run: hydrography "
                "was imposed by the user, so the test would measure the "
                "sensitivity of the result to its own premise.")
        else:
            try:
                burn_mask = _rerun_with_burn(dem_original, nodata, seed, transform,
                                             bbox, cfg, dx, dy, (oy, ox), args.cache,
                                             ocean if args.coastal else None)
                metrics["iou_vs_streamburn"] = iou(mask, burn_mask)
                print(f"      stream-burn IoU {metrics['iou_vs_streamburn']:.4f}")
            except Exception as exc:
                notes.append(f"Stream-burn test failed: {exc}")
        try:
            srtm_mask = _rerun_with_srtm(bbox, cfg, args, transform, mask.shape,
                                         imposed_lines=lines if imposed else None)
            metrics["iou_vs_srtm"] = iou(mask, srtm_mask)
            print(f"      SRTM IoU {metrics['iou_vs_srtm']:.4f}")
        except Exception as exc:
            notes.append(f"SRTM cross-check failed: {exc}")
        if args.ana_basins:
            try:
                ana = ana_crosscheck(ring, args.ana_basins)
                metrics["iou_vs_ana"] = ana["iou"]
                print(f"      ANA ottobacia IoU {ana['iou']:.4f}")
                if ana["iou"] < 0.7:
                    notes_pending_ana = (
                        f"Agreement with the official ANA polygon is only "
                        f"{ana['iou']:.2f}. Before treating that as a real "
                        "disagreement, check you matched the right ottobacia — "
                        "a mismatched level or a neighbouring basin looks "
                        "identical to a genuine error in this number.")
                    metrics["_ana_note"] = notes_pending_ana
            except Exception as exc:
                print(f"      ANA cross-check failed: {exc}", file=sys.stderr)
    else:
        print("[9/9] robustness skipped (--robustness to enable)")
        notes.append(
            "Robustness tests were NOT run. Without them you have no uncertainty "
            "figure at all. The Piracanga survey found ±15% on area between two "
            "DEMs; assume at least that until you measure it.")

    res = Result(name=args.name, metrics=metrics,
                 divide=[[round(float(a), 6), round(float(b), 6)] for a, b in ring],
                 summits=summits, profile=prof,
                 hypso=hypsometric_curve(dem_original, mask),
                 outlet=dict(lat=float(olat[0]), lon=float(olon[0])),
                 method=_method_notes(cfg, dx, dy, cell_area, bbox),
                 warnings=notes)

    _write_outputs(res, args.out, dem_original, mask, transform, args)
    return res


def ocean_adjacent(ocean):
    from scipy import ndimage
    return ndimage.binary_dilation(ocean) & ~ocean


def _rerun_with_burn(dem, nodata, seed, transform, bbox, cfg, dx, dy, outlet_yx,
                     cache_dir=None, ocean=None):
    lines = fetch_osm_waterways(bbox, cache_dir=cache_dir)
    burned = dem.copy()
    n_burned = 0
    for line in lines:
        for lon, lat in line:
            r, c = lonlat_to_rc(lon, lat, transform)
            if 0 <= r < dem.shape[0] and 0 <= c < dem.shape[1]:
                burned[r, c] -= cfg["burn_depth_m"]
                n_burned += 1
    # A burn run over zero cells returns IoU 1.0000 and looks like a clean pass.
    # Refuse to report it.
    if n_burned < 20:
        raise RuntimeError(
            f"only {n_burned} cells burned ({len(lines)} OSM ways in the bbox) — "
            "too few for the test to mean anything. Either Overpass failed or "
            "this area has no mapped waterways.")
    print(f"      burned {n_burned} cells from {len(lines)} OSM ways")
    f2 = priority_flood_fill(burned, nodata, seed, cfg["epsilon"])
    d2 = d8_flow_dirs(f2, dx, dy)
    a2 = flow_accumulation(f2, d2)

    # RE-SNAP the outlet. Burning the drainage can shift the channel by one
    # cell; if the outlet stays pinned to the old cell it falls off the channel,
    # the upstream area becomes zero and the test returns IoU 0.0000 — which
    # looks like a collapse of the delineation and is only a one-cell
    # misalignment. The test must compare basin to basin, not cell to cell,
    # exactly as the SRTM test does.
    oy, ox = outlet_yx
    rad = max(1, int(cfg["burn_snap_m"] / min(dx, dy)))
    y0, y1 = max(0, oy - rad), min(a2.shape[0], oy + rad + 1)
    x0, x1 = max(0, ox - rad), min(a2.shape[1], ox + rad + 1)
    win = a2[y0:y1, x0:x1].copy()
    if ocean is not None:
        win = np.where(ocean[y0:y1, x0:x1], -1, win)
    yy, xx = np.unravel_index(int(np.argmax(win)), win.shape)
    return clean_mask(upstream_basin(d2, (y0 + yy, x0 + xx)))


def _rerun_with_srtm(bbox, cfg, args, ref_transform, ref_shape,
                     imposed_lines=None):
    """Identical pipeline on an independent DEM. Every step must mirror the
    main path — same ocean logic, same outlet-snapping rule — or the IoU
    measures your inconsistency rather than the disagreement between datasets.
    """
    from scipy import ndimage
    srtm, tr = fetch_srtm(bbox, args.cache)
    srtm = srtm.copy()
    srtm[srtm < -200] = np.nan          # SRTM voids and bathymetry artefacts
    srtm_original = srtm.copy()
    # The same imposed hydrography must be applied here, re-rasterised onto the
    # SRTM grid. Without it the IoU compares a basin with the imposed channel
    # against one without — measuring the difference in premise, not in data,
    # and landing near zero in a case where the two models actually agree.
    if imposed_lines:
        cells = set()
        for line in imposed_lines:
            for k in range(len(line) - 1):
                cells |= _segment_cells(srtm.shape, line[k], line[k + 1], tr)
        burn_corridor(srtm, cells, cfg["burn_depth_m"], 1)
    nodata = np.isnan(srtm)
    lat_mid = tr.f + tr.e * srtm.shape[0] / 2
    dx, dy = cell_size_m(lat_mid, abs(tr.a))

    if args.coastal:
        ocean = (~nodata) & (srtm_original <= cfg["sea_level_m"])
        lab, n = ndimage.label(ocean)
        if n:
            edge = set(lab[0, :]) | set(lab[-1, :]) | set(lab[:, 0]) | set(lab[:, -1])
            edge.discard(0)
            if edge:
                ocean = np.isin(lab, list(edge))
    else:
        ocean = np.zeros_like(srtm, bool)

    seed = ocean.copy()
    seed[0, :] = seed[-1, :] = seed[:, 0] = seed[:, -1] = True
    seed &= ~nodata
    f = priority_flood_fill(srtm, nodata, seed, cfg["epsilon"])
    d = d8_flow_dirs(f, dx, dy)
    a = flow_accumulation(f, d)

    lat, lon = (args.outlet or args.outlet_near)
    snap_m = cfg["snap_exact_m"] if args.outlet else cfg["snap_km"] * 1000.0
    # The two DEMs genuinely disagree about where the coast is — for Piracanga
    # SRTM puts the mouth ~1.5 km south of Copernicus — so the second-DEM run
    # gets a wider search. Constraining it to the first DEM's outlet would hide
    # exactly the disagreement the test exists to measure.
    snap_m = max(snap_m, cfg["srtm_snap_min_m"])
    gy, gx = lonlat_to_rc(lon, lat, tr)
    rad = max(1, int(snap_m / min(dx, dy)))
    y0, y1 = max(0, gy - rad), min(srtm.shape[0], gy + rad + 1)
    x0, x1 = max(0, gx - rad), min(srtm.shape[1], gx + rad + 1)
    win = a[y0:y1, x0:x1].copy()
    if args.coastal:
        win = np.where(ocean[y0:y1, x0:x1], -1, win)
    yy, xx = np.unravel_index(int(np.argmax(win)), win.shape)
    m = clean_mask(upstream_basin(d, (y0 + yy, x0 + xx)))
    olon, olat = rc_to_lonlat([y0 + yy], [x0 + xx], tr)
    print(f"      SRTM outlet {olat[0]:.5f}, {olon[0]:.5f}; "
          f"basin {m.sum() * dx * dy / 1e6:.2f} km2")
    zy = ref_shape[0] / m.shape[0]
    zx = ref_shape[1] / m.shape[1]
    return ndimage.zoom(m.astype(np.uint8), (zy, zx), order=0).astype(bool)


def _load_lines(path):
    """LineStrings de um GeoJSON (aceita Feature, FeatureCollection ou geometria)."""
    gj = json.load(open(path, encoding="utf-8"))
    feats = (gj["features"] if gj.get("type") == "FeatureCollection"
             else [gj] if gj.get("type") == "Feature"
             else [{"geometry": gj}])
    out = []
    for f in feats:
        g = f["geometry"]
        if g["type"] == "LineString":
            out.append(g["coordinates"])
        elif g["type"] == "MultiLineString":
            out.extend(g["coordinates"])
    if not out:
        raise RuntimeError(f"{path} contains no LineString")
    return out


def _segment_cells(shape, p, q, transform, oversample=8.0):
    """Cells crossed by segment p->q (collects only, changes nothing)."""
    dlon, dlat = q[0] - p[0], q[1] - p[1]
    npix = max(abs(dlon / transform.a), abs(dlat / transform.e))
    steps = max(2, int(npix * oversample) + 1)
    seen = set()
    for i in range(steps + 1):
        t = i / steps
        r, c = lonlat_to_rc(p[0] + dlon * t, p[1] + dlat * t, transform)
        if 0 <= r < shape[0] and 0 <= c < shape[1]:
            seen.add((r, c))
    return seen


def burn_corridor(dem, cells, depth, width_cells=1):
    """Lower a CORRIDOR at least 3 cells wide, at uniform depth.

    Two decisions that look like detail and are not:

    1. Width. A one-cell trench becomes a diagonal staircase, and D8 descends
       into it or not depending on how the line rounds to the grid — the same
       river drawn 2 px over yields a 14 km2 basin or a 0.6 km2 one. Dilating
       to 3 cells makes the channel independent of rasterisation luck. A real
       river is wider than a 30 m pixel anyway.
    2. Uniform depth, measured against the ORIGINAL surface. Lowering
       cumulatively would drop the same cell 2 or 3 times depending on the
       line geometry, and D8 would follow the artefacts of that uneven bed
       instead of the channel.
    """
    from scipy import ndimage
    m = np.zeros(dem.shape, bool)
    for r, c in cells:
        m[r, c] = True
    if width_cells > 0:
        m = ndimage.binary_dilation(m, iterations=int(width_cells))
    dem[m] = np.minimum(dem[m], dem[m] - depth)
    return m


def _trench_gaps(cells):
    """Number of trench cells with no 8-connected neighbour in the trench."""
    s = set(cells)
    lone = 0
    for (r, c) in s:
        if not any((r + dr, c + dc) in s
                   for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                   if (dr, dc) != (0, 0)):
            lone += 1
    return lone


def ana_crosscheck(ring_lonlat, ana_path):
    """IoU against an official Brazilian basin polygon (ANA/SNIRH ottobacias).

    ANA publishes the ottocodificado base (Otto levels 1-7) as shapefiles at
    metadados.snirh.gov.br / dadosabertos.ana.gov.br. Download the level that
    matches your basin's size, clip it to your area, save as GeoJSON, and pass
    it here. An IoU above ~0.85 against the right ottobacia is the strongest
    cheap evidence your delineation is right; a low one usually means you
    picked the wrong ottobacia, not that the DEM is wrong — check visually
    before concluding anything.

    ANA's own product is itself DEM-derived (from SRTM/Topodata), so agreement
    is corroboration, not ground truth. Neither is a survey.
    """
    from shapely.geometry import Polygon, shape
    from shapely.ops import unary_union

    mine = Polygon(ring_lonlat)
    if not mine.is_valid:
        mine = mine.buffer(0)
    with open(ana_path, encoding="utf-8") as f:
        gj = json.load(f)
    feats = gj["features"] if gj.get("type") == "FeatureCollection" else [gj]
    geoms = [shape(f["geometry"]) for f in feats]
    best = None
    for g in geoms:
        g = g if g.is_valid else g.buffer(0)
        inter = mine.intersection(g).area
        union = mine.union(g).area
        score = inter / union if union else 0.0
        if best is None or score > best[0]:
            best = (score, g)
    if best is None:
        return None
    score, g = best
    return dict(iou=score,
                ana_area_km2=None,   # areas in degrees; report IoU only
                overlap_frac_of_mine=mine.intersection(g).area / mine.area)


def _method_notes(cfg, dx, dy, cell_area, bbox):
    return [
        ["Elevation data",
         f"Copernicus GLO-30 digital surface model at 1 arc-second, tiles "
         f"covering {bbox}, read directly from the AWS Open Data mirror. Cell "
         f"size at this latitude is {dx:.2f} m east-west by {dy:.2f} m "
         f"north-south; cell area {cell_area:.1f} m2."],
        ["Depression filling",
         f"Priority-flood with an epsilon gradient of {cfg['epsilon']} m, seeded "
         "from the ocean mask and the grid edge. This removes sinks and, at the "
         "same time, gives every cell on a flat a defined downslope neighbour."],
        ["Flow routing",
         "D8 steepest descent on the filled surface, with distances weighted for "
         "the anisotropic cell. Flow accumulation computed in descending-elevation "
         "topological order, so each cell is visited once."],
        ["Basin",
         "The upstream contributing area of the outlet, holes filled, largest "
         "connected component retained. The divide is the 0.5 contour of that "
         "mask, and the same polygon is used for every downstream product, so "
         "they cannot disagree."],
        ["Divide confidence",
         f"Local relief in a {cfg['relief_radius_m']:.0f} m window, classified as "
         f"low (<{cfg['conf_low_m']:.0f} m), moderate, or high "
         f"(>={cfg['conf_high_m']:.0f} m)."],
        ["Summits",
         f"Local maxima along the divide with at least {cfg['prominence_m']:.0f} m "
         f"of topographic prominence, separated by at least "
         f"{cfg['summit_min_sep_km']:.1f} km."],
    ]


# --------------------------------------------------------------------------
# Outputs
# --------------------------------------------------------------------------

def _write_outputs(res: Result, outdir: str, dem, mask, transform, args):
    os.makedirs(outdir, exist_ok=True)
    slug = res.name.lower().replace(" ", "_").replace("/", "_")

    with open(os.path.join(outdir, f"{slug}.json"), "w", encoding="utf-8") as f:
        json.dump(asdict(res), f, ensure_ascii=False, indent=1)

    geo = dict(type="FeatureCollection", features=[
        dict(type="Feature",
             properties={k: v for k, v in res.metrics.items()
                         if isinstance(v, (int, float, str))},
             geometry=dict(type="Polygon", coordinates=[res.divide + [res.divide[0]]])),
        dict(type="Feature", properties=dict(kind="outlet"),
             geometry=dict(type="Point",
                           coordinates=[res.outlet["lon"], res.outlet["lat"]])),
    ] + [
        dict(type="Feature", properties=dict(kind="summit", **s),
             geometry=dict(type="Point", coordinates=[s["lon"], s["lat"]]))
        for s in res.summits
    ])
    with open(os.path.join(outdir, f"{slug}.geojson"), "w", encoding="utf-8") as f:
        json.dump(geo, f)

    try:
        _write_xlsx(res, os.path.join(outdir, f"{slug}.xlsx"))
    except Exception as exc:
        print(f"  ! xlsx skipped: {exc}", file=sys.stderr)

    try:
        _write_pngs(res, dem, mask, transform, outdir, slug)
    except Exception as exc:
        print(f"  ! png skipped: {exc}", file=sys.stderr)

    if not getattr(args, "no_report", False):
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import basin_report
            cfg = dict(DEFAULTS)
            basin_report.build(
                asdict(res), outdir,
                cut_png=os.path.join(outdir, f"{slug}_cut.png"),
                ctx_png=os.path.join(outdir, f"{slug}_context.png"),
                location=getattr(args, "location", None),
                conf_low=cfg["conf_low_m"], conf_high=cfg["conf_high_m"],
                prominence=cfg["prominence_m"])
        except Exception as exc:
            print(f"  ! html report skipped: {exc}", file=sys.stderr)

    print(f"\nWrote {slug}.json / .geojson / .xlsx / .png + index.html to {outdir}")
    if res.warnings:
        print("\nRead these before using the boundary:")
        for w in res.warnings:
            print("  - " + w)


def _write_xlsx(res: Result, path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "summary"
    ws.append(["metric", "value"])
    for k, v in res.metrics.items():
        # Any non-scalar value must become text. A bare list here makes
        # openpyxl raise, and the pipeline loses the whole spreadsheet because
        # of one new metric.
        ws.append([k, v if isinstance(v, (int, float, str, bool, type(None)))
                   else json.dumps(v, ensure_ascii=False)])

    ws = wb.create_sheet("divide")
    ws.append(["lon", "lat"])
    for lon, lat in res.divide:
        ws.append([lon, lat])

    ws = wb.create_sheet("profile")
    ws.append(["along_km", "elev_m", "lat", "lon", "confidence"])
    for row in res.profile:
        ws.append(row)

    ws = wb.create_sheet("summits")
    ws.append(["rank", "elev_m", "lat", "lon", "utm_e", "utm_n", "along_km"])
    for s in res.summits:
        ws.append([s["rank"], s["elev"], s["lat"], s["lon"], s["e"], s["n"], s["d"]])

    ws = wb.create_sheet("hypsometry")
    ws.append(["fraction_above", "elev_m"])
    for row in res.hypso:
        ws.append(row)

    ws = wb.create_sheet("method")
    ws.append(["step", "note"])
    for k, v in res.method:
        ws.append([k, v])
    ws.append([])
    ws.append(["CAVEAT", ""])
    for w in res.warnings:
        ws.append(["", w])
    wb.save(path)


def _write_pngs(res, dem, mask, transform, outdir, slug):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    cmap = LinearSegmentedColormap.from_list(
        "basin", ["#1E5A4A", "#4E8C5E", "#9BA85C", "#C9A15A", "#8A5A33"])
    z = np.where(mask, dem, np.nan)
    ext = [transform.c, transform.c + transform.a * dem.shape[1],
           transform.f + transform.e * dem.shape[0], transform.f]

    fig, ax = plt.subplots(figsize=(10, 10), dpi=170)
    ax.imshow(z, cmap=cmap, extent=ext, origin="upper")
    d = np.array(res.divide)
    ax.plot(d[:, 0], d[:, 1], color="#F2EAD8", lw=1.1)
    ax.plot(res.outlet["lon"], res.outlet["lat"], "o", ms=8,
            mfc="#F2C14E", mec="#22110a", mew=1.6)
    for s in res.summits:
        ax.plot(s["lon"], s["lat"], "^", ms=7, mfc="#D9482B", mec="#F7F2E6", mew=1.2)
    ax.set_axis_off()
    fig.patch.set_alpha(0)
    fig.savefig(os.path.join(outdir, f"{slug}_cut.png"),
                transparent=True, bbox_inches="tight", pad_inches=0)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 10), dpi=140)
    ax.imshow(dem, cmap="Greys_r", extent=ext, origin="upper")
    ax.imshow(z, cmap=cmap, extent=ext, origin="upper")
    ax.plot(d[:, 0], d[:, 1], color="#F2EAD8", lw=1.1)
    ax.set_axis_off()
    fig.savefig(os.path.join(outdir, f"{slug}_context.png"),
                bbox_inches="tight", pad_inches=0)
    plt.close(fig)


# --------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", required=True, help='e.g. "Rio Piracanga"')
    p.add_argument("--bbox", nargs=4, type=float, required=True,
                   metavar=("W", "S", "E", "N"),
                   help="area of interest, decimal degrees. Make it comfortably "
                        "bigger than the basin you expect, or you will clip the "
                        "headwaters and never notice.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--outlet", nargs=2, type=float, metavar=("LAT", "LON"),
                   help="exact outlet coordinates")
    g.add_argument("--outlet-near", nargs=2, type=float, metavar=("LAT", "LON"),
                   help="approximate outlet; snaps to the highest-accumulation "
                        "cell within --snap-km")
    p.add_argument("--coastal", action="store_true",
                   help="basin drains to the sea; enables the ocean mask")
    p.add_argument("--robustness", action="store_true",
                   help="also run the stream-burn and SRTM cross-checks")
    p.add_argument("--ana-basins", default=None, metavar="GEOJSON",
                   help="GeoJSON of official ANA/SNIRH ottobacias for the area; "
                        "computes IoU against the best-matching polygon "
                        "(requires --robustness)")
    p.add_argument("--no-report", action="store_true",
                   help="skip the standalone HTML report")
    p.add_argument("--location", default=None,
                   help='shown in the report header, e.g. "Urucuca & Itacare, Bahia"')
    p.add_argument("--burn-lines", default=None, metavar="GEOJSON",
                   help="GeoJSON of LineStrings tracing the REAL watercourse, "
                        "to be imposed on the DEM before routing. Use when you "
                        "know where the river runs and the 30 m model cannot "
                        "see it — typical on a coastal plain. Recorded in the "
                        "report as a premise, not as a derived result.")
    p.add_argument("--burn-lines-depth", type=float, default=15.0,
                   metavar="M", help="trench depth (default 15 m)")
    p.add_argument("--estuary-radius-m", type=float, default=0.0, metavar="M",
                   help="union the basins of every coastal discharge within this "
                        "radius of the outlet. Use when two rivers join in the "
                        "estuary and the DEM separates them because they enter "
                        "the sea through neighbouring cells. 0 = off.")
    p.add_argument("--estuary-min-cells", type=float, default=1000, metavar="N",
                   help="minimum accumulation for a discharge to join the union "
                        "(default 1000 cells, about 0.9 km2), so every roadside "
                        "ditch is not aggregated")
    p.add_argument("--burn-width-cells", type=int, default=1, metavar="N",
                   help="corridor dilation in cells (default 1 = 3-cell "
                        "channel). Zero leaves a 1-cell trench and the result "
                        "starts depending on how the line rounds to the grid.")
    p.add_argument("--out", default="./out")
    p.add_argument("--cache", default="./dem_cache")
    for k, v in DEFAULTS.items():
        p.add_argument(f"--{k.replace('_', '-')}", type=type(v), default=None,
                       dest=k, help=f"default {v}")
    args = p.parse_args()
    run(args)


if __name__ == "__main__":
    main()
