# Data sources and required attribution

Nothing in `basins/` is original measurement. It is all derived from the
datasets below, and their terms travel with the derivation. **Reproduce these
notices in anything you publish from this repository.**

## Copernicus GLO-30 — the elevation model

Global 30 m Digital *Surface* Model, 1 arc-second. Read directly from the AWS
Open Data mirror, windowed to the area of interest.

> © DLR e.V. 2010–2014 / Airbus DS GmbH 2019, provided under COPERNICUS by the
> European Union and ESA.

Source: `https://copernicus-dem-30m.s3.amazonaws.com/`
Terms: https://spacedata.copernicus.eu/documents/20123/121286/CSCDA_ESA_Mission-specific+Annex.pdf

**It is a surface model, not a terrain model.** Under closed Atlantic Forest and
cabruca shade-cacao canopy it measures near the top of the crown layer, so
absolute elevations run high by roughly the canopy height. Divide *positions*
are far less affected, because the bias is broadly uniform. Do not quote a
summit elevation in these basins as a ground elevation.

## NASA SRTM 1 arc-second — the independent cross-check

Used only for the second-DEM robustness test, never for the published geometry.

> NASA Shuttle Radar Topography Mission (SRTM), NASA/USGS. Public domain.

Source: `https://s3.amazonaws.com/elevation-tiles-prod/skadi/`

## OpenStreetMap — watercourses and coastline

Used to anchor outlets, to validate the delineation against mapped rivers, and
for the stream-burning robustness test.

> © OpenStreetMap contributors, available under the Open Database Licence (ODbL).

Source: https://www.openstreetmap.org/copyright
Queried via Overpass API.

**ODbL is share-alike.** If you publish a database derived from OSM data, that
derived database must be offered under ODbL. The basin polygons here are
derived primarily from Copernicus, with OSM used for anchoring and validation.

## Esri World Imagery — basemap in `map.html` and the satellite checks

Displayed only; no imagery is redistributed in this repository except as the
rendered `satellite-check.png` figures.

> Imagery © Esri, Maxar, Earthstar Geographics, and the GIS User Community.

Terms: https://www.esri.com/en-us/legal/terms/full-master-agreement

## OpenTopoMap — optional basemap layer

> © OpenTopoMap contributors, CC-BY-SA. Map data © OpenStreetMap contributors.

## Not used here, but the obvious next steps

**SEI Bahia 5 m photogrammetric surface model** — free on request from the
Superintendência de Estudos Econômicos e Sociais da Bahia. This is what would
actually resolve the coastal-plain divides and the channel positions.

**ANA / SNIRH ottobacias** — the official Brazilian basin delineation
(*base hidrográfica ottocodificada*), from `dadosabertos.ana.gov.br`. Pass a
clipped GeoJSON to `--ana-basins` for an IoU cross-check. Note that ANA's layer
is itself DEM-derived, from SRTM/Topodata: agreement is corroboration between
two remote-sensing products, not verification against the ground.

## Derived outputs in this repository

Everything under `basins/` — polygons, divides, summits, metrics, reports — is
released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/),
subject to the upstream terms above.

Suggested citation:

> Queiroz, L. (2026). *Watershed delineation, southern Bahia.* Derived from
> Copernicus GLO-30, NASA SRTM and OpenStreetMap.

**Every delineation here is a candidate.** None has been checked against a
ground survey or against the official ANA layer. Cite them as indicative, not
as authoritative boundaries.
