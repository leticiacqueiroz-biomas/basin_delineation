# Watershed delineation, southern Bahia

Reproducible drainage-basin delineation from public 30 m elevation data, with
the uncertainty reported instead of hidden.

Three Atlantic Forest catchments on the southern Bahia coast are delineated
here: **Rio Tijuípe**, **Rio Piracanga** and **Rio Sargi**. Each one gets a
polygon, a divide annotated with how well the terrain actually constrains it,
summits, hypsometry, metrics, robustness tests, and a self-contained HTML
survey.

*[Leia em português](README.pt-BR.md)*

---

## The basins

| | Tijuípe | Piracanga | Sargi |
|---|---:|---:|---:|
| Area | 105.43 km² | 39.49 km² | 14.13 km² |
| Perimeter (divide + shore) | 63.7 km | 56.3 km | 23.2 km |
| Longest flow path | 28.34 km | 15.29 km | 8.54 km |
| Total relief | 430.6 m | 146.7 m | 170.2 m |
| Drainage density | 1.321 km/km² | 1.384 km/km² | 1.248 km/km² |
| **Divide on low relief** | **2.0%** | **26.7%** | **10.9%** |
| IoU vs SRTM | 0.886 | 0.771 | 0.682 |
| IoU vs stream burning | 1.0000 | 1.0000 | n/a |

Datum WGS84 / SIRGAS 2000, UTM 24S (EPSG:31984).

All three are **candidate** delineations. None has been field-surveyed or
checked against the official ANA basin layer.

## Start here

Open **[`index.html`](index.html)** — the landing page: the comparison table, a
card per basin linking to its full survey, and the caveats up front. It is also
what GitHub Pages serves if you publish this repository (Settings → Pages →
deploy from branch, root folder).

From there, **[`map.html`](map.html)** puts the three basins over satellite
imagery with the divide coloured by confidence, each one clickable through to
its survey.

Then look at any `basins/*/satellite-check.jpg`. That is the check that matters
— if the boundary does not follow the drainage divides visible in the imagery,
or the outlet does not sit on the shoreline, the result is wrong and you see it
straight away.

## Layout

```
src/
  basin_pipeline.py   delineation: DEM -> basin, metrics, robustness, outputs
  basin_report.py     the self-contained HTML survey
  make_map.py         Leaflet map, KML, satellite-check image
  make_index.py       the landing page
basins/<river>/
  basin.geojson       polygon, outlet, summits — for QGIS
  basin.kml           for Google Earth
  basin.json          everything the report draws from
  basin.xlsx          summary, divide, profile, summits, hypsometry, method
  report.html         the full survey, self-contained
  relief-cut.png      hypsometric render, transparent outside the divide
  relief-context.png  the same basin against its surroundings
  satellite-check.jpg the divide over real imagery
  NOTAS.pt-BR.md      reading notes (Portuguese), where a basin needed a call
inputs/
  rio-sargi-imposed-channel.geojson   field-known course imposed on the DEM
index.html            landing page — start here, and the GitHub Pages entry
map.html              all three basins, interactive
docs/METHOD.md        method, validation and the failure modes
```

## Running it

```bash
pip install -r requirements.txt

python src/basin_pipeline.py --name "Rio Piracanga" \
  --outlet -14.21847 -38.99069 \
  --bbox -39.12 -14.32 -38.96 -14.15 \
  --coastal --robustness --out basins/rio-piracanga

python src/make_map.py   --png --out map.html   basins/*/basin.json
python src/make_index.py       --out index.html basins/*/basin.json
```

Both regenerate from `basins/*/basin.json`, so the tables cannot drift out of
step with the data.

`--help` documents every parameter. The exact command for each basin is at the
foot of its `NOTAS.pt-BR.md`, or in [docs/METHOD.md](docs/METHOD.md).

## What this is careful about

**The divide is not one line.** Where local relief is under 8 m, no 30 m model
can say where the boundary runs — the algorithm has to put it somewhere, and it
does. Those runs are dashed orange on the map and flagged in every output. In
the Piracanga basin that is 26.7% of the perimeter; in the Tijuípe, 2.0%. A
boundary quoted without that number is overclaiming.

**Robustness is measured, not assumed.** Every basin is re-delineated on a
second independent DEM (SRTM) and with the OSM stream network burned in. Both
IoUs are reported whether or not they flatter the result. `--robustness` is
optional in the code and should not be in your practice: without it there is no
uncertainty attached to any number, and the report says so on its face.

**Field knowledge outranks the model, and is labelled when used.** Two basins
needed a call the data could not make — the Sargi outlet, and the Tijuipinho's
confluence with the Tijuípe. Both are recorded as premises in the outputs, never
passed off as derived. See the notes in each basin folder.

**Two parameters are calibrated and must stay fixed.** The local-relief window
(90 m) and the channel threshold (280 cells ≈ 0.26 km²). The first drives the
confidence claim and is brutally sensitive — a 300 m window reports 1.8% of the
Piracanga divide as low-confidence where 90 m reports 26.7%, same terrain. The
second sets drainage density, which swings from 2.28 to 0.49 km/km² on the same
basin depending on where you draw the line. Neither is a fact about the world.
Change them and the basins stop being comparable.

## Validation

The pipeline reproduces an independent prior survey of the Rio Piracanga:

| | this pipeline | prior survey | Δ |
|---|---:|---:|---:|
| Basin area | 39.49 km² | 39.88 km² | −1.0% |
| Divide + shore length | 56.31 km | 56.38 km | −0.1% |
| Longest flow path | 15.29 km | 15.36 km | −0.5% |
| Total relief | 146.74 m | 146.74 m | 0.0% |
| SRTM cross-check area | 34.19 km² | 34.2 km² | 0.0% |
| SRTM IoU | 0.771 | 0.769 | +0.3% |
| Stream-burn IoU | 1.0000 | 0.9999 | 0.0% |

The residual on area is grid alignment: the outlet snaps 43 m from the published
coordinate because the bounding box origin differs.

## Making it authoritative

The SEI Bahia 5 m photogrammetric surface model, free on request, would resolve
the coastal-plain divides and the channel positions without imposing anything.
That is the next step for any boundary that has to be defensible rather than
indicative. No further processing of 30 m data gets there — it is a resolution
limit, not a method limit.

Cross-checking against the ANA/SNIRH *ottobacias* is also worth doing
(`--ana-basins`), remembering that ANA's own layer is DEM-derived from
SRTM/Topodata: agreement is corroboration, not ground truth.

## Licence and attribution

Code: [MIT](LICENSE). Derived data in `basins/`:
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The source elevation and vector data carry their own terms, which you must
reproduce — see **[DATA_SOURCES.md](DATA_SOURCES.md)**.
