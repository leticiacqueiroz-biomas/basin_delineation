# Method, validation and failure modes

## The pipeline

1. **Elevation.** Copernicus GLO-30 (1 arc-second DSM), read windowed from the
   AWS Open Data mirror and cached locally.
2. **Imposed hydrography** *(optional)*. Known channel lines burned into the
   surface as a corridor at least 3 cells wide, at uniform depth measured
   against the original surface.
3. **Depression filling.** Priority-flood with an epsilon gradient, seeded from
   the ocean mask and the grid edge. Removes sinks and, at the same time, gives
   every cell on a flat a defined downslope neighbour.
4. **Flow routing.** D8 steepest descent, distances weighted for the
   anisotropic geographic cell — a 1″ cell is ~29.97 m E–W by ~30.71 m N–S at
   14° S, and the ratio changes with latitude. Ignoring this biases every
   length and slope.
5. **Accumulation** in descending-elevation topological order. Priority-flood
   guarantees every flow path descends strictly, so an argsort of the filled
   surface *is* a valid topological order — one visit per cell, no recursion.
6. **Outlet.** Snapped to the highest-accumulation non-ocean cell within a
   search radius. Optionally unioned across an estuary (see below).
7. **Basin.** Upstream contributing area, holes filled, largest connected
   component kept. The divide is the 0.5 contour of that mask, and the same
   polygon feeds every downstream product, so they cannot disagree.
8. **Metrics**, summits (prominence-filtered local maxima on the divide),
   hypsometry, and the divide profile with per-point local-relief confidence.
9. **Robustness.** Stream-burn IoU and second-DEM (SRTM) IoU.

## Calibrated parameters

Two constants were fitted to reproduce a prior independent survey of the
Piracanga, and they must stay fixed across basins or the results stop being
comparable.

| Parameter | Value | Why it matters |
|---|---|---|
| `relief_radius_m` | 90 | Drives the confidence classification. At 90 m, 26.7% of the Piracanga divide is low-confidence; at 300 m, 1.8%. Same terrain, same algorithm. |
| `channel_cells` | 280 (≈0.26 km²) | Sets drainage density. The same basin scores 2.28 or 0.49 km/km² depending on the threshold. |

Neither is a fact about the world. Both are conventions. Quote them.

## Validation against the Piracanga

| | this pipeline | prior survey | Δ |
|---|---:|---:|---:|
| Basin area | 39.49 km² | 39.88 km² | −1.0% |
| Divide + shore length | 56.31 km | 56.38 km | −0.1% |
| Longest flow path | 15.29 km | 15.36 km | −0.5% |
| Total relief | 146.74 m | 146.74 m | 0.0% |
| Highest point on divide | 144.52 m | 144.52 m | 0.0% |
| Drainage density | 1.384 km/km² | 1.391 km/km² | −0.5% |
| Divide on low relief | 26.7% | 26.2% | +0.5 pp |
| SRTM cross-check area | 34.19 km² | 34.2 km² | 0.0% |
| SRTM IoU | 0.771 | 0.769 | +0.3% |
| Stream-burn IoU | 1.0000 | 0.9999 | 0.0% |

Headwater coordinate reproduces to within one cell. The residual on area is
grid alignment.

## Independent checks per basin

| | Tijuípe | Piracanga | Sargi |
|---|---:|---:|---:|
| Mapped OSM river inside the basin | 98.2% | — | 85.2% |
| Outlet to OSM coastline | 511 m | 231 m | 153 m |
| Overlap with the other basins | 0.000% | 0.000% | 0.000% |
| Truncated by the bounding box | no | no | no |

The Tijuípe's derived longest flow path (28.34 km) agrees with the mapped river
length (30.2 km) — two independent measurements, one from terrain and one from
the cadastre.

## Where field knowledge was used

Two basins needed a call the 30 m data could not make. Both are recorded as
premises in the outputs, never as derived results.

**Rio Sargi — the outlet.** The model discharged the river 1.6 km north of the
real mouth. The lower course runs at 3.5–5.4 m and the coastal strip it must
cross reads 2.6–9.5 m: the barrier deciding between the two mouths is the same
order of magnitude as canopy height and DSM noise. The choice was being made by
noise, not by terrain. The real course was imposed
(`inputs/rio-sargi-imposed-channel.geojson`, `--burn-lines`). The interior
divide barely moved — IoU 0.936 between the two versions, gaining 0.90 km² of
coastal strip and losing 0.01 km².

**Rio Tijuípe — the Tijuipinho.** The Rio Tijuipinho ends in a 0.00 m sink 92 m
from the Tijuípe mouth without ever touching the ocean mask, so the model
treated it as a separate basin. Unioning the two estuary discharges
(`--estuary-radius-m 300`) took the basin from 74.29 to 105.43 km². The
confirmation is in the robustness tests, not the area: stream-burn IoU went from
0.705 to **1.0000** and SRTM IoU from 0.625 to **0.886**. The instability was
the model hesitating over exactly the piece that was missing.

## Failure modes worth knowing

**A bounding box too small for the basin.** The single failure that produces a
confident wrong answer. The run looks normal and part of the divide is really
just the edge of your download. The pipeline now detects and refuses to be quiet
about it, but start generous — DEM tiles are cached, so a second wider attempt
is nearly free.

**`--coastal` on an inland basin.** With no sea in the box, the sea-level
threshold marks inland flats as ocean and the routing is wrong.

**A one-cell burn trench.** Burning a line one cell wide produces a diagonal
staircase, and D8 descends into it or not depending on how the line rounds to
the grid — the same river drawn 2 px over gave a 14 km² basin or a 0.6 km² one.
The corridor is dilated to 3 cells for this reason.

**Ocean mask computed after burning.** Trench cells lowered below sea level get
classified as sea, the channel is swallowed by the mask, and the outlet search
finds nothing. The mask must come from the original surface.

**A robustness test pinned to a fixed outlet cell.** Burning can shift the
channel one cell; if the outlet stays pinned it falls off the channel, upstream
area goes to zero and the test reports IoU 0.0000 — which reads as a collapse
and is a one-cell misalignment. Both robustness runs re-snap.

**A burn test that ran on zero lines.** If Overpass fails, an unguarded burn
test perturbs nothing and reports a perfect IoU 1.0000 — the most dangerous
possible failure, because it looks like a pass. The run now refuses to report
below 20 burned cells, and OSM responses are cached.

## Reproducing each basin

```bash
# Rio Piracanga — the validation reference
python src/basin_pipeline.py --name "Rio Piracanga" \
  --outlet -14.21847 -38.99069 --bbox -39.12 -14.32 -38.96 -14.15 \
  --coastal --robustness --out basins/rio-piracanga

# Rio Sargi — outlet from field knowledge, channel imposed
python src/basin_pipeline.py --name "Rio Sargi" \
  --outlet-near -14.51404 -39.03577 --snap-km 0.6 \
  --bbox -39.18 -14.62 -38.99 -14.44 --coastal --robustness \
  --burn-lines inputs/rio-sargi-imposed-channel.geojson \
  --out basins/rio-sargi

# Rio Tijuípe — estuary union with the Rio Tijuipinho
python src/basin_pipeline.py --name "Rio Tijuipe" \
  --outlet-near -14.4220 -39.0188 --snap-km 1.5 --estuary-radius-m 300 \
  --bbox -39.35 -14.58 -38.97 -14.32 --coastal --robustness \
  --out basins/rio-tijuipe

# map, KML and satellite checks for all three
python src/make_map.py --png --out map.html basins/*/basin.json
```

## Scaling up

Cost is roughly linear in cells. The Piracanga is 43k cells and runs in about
80 s; ~4,000 km² is a couple of hours and several GB. Above that, switch to
WhiteboxTools or TauDEM, which implement the same algorithms compiled. The
method does not change — only the implementation.
