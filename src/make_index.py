#!/usr/bin/env python3
"""
make_index.py — build the repository landing page (index.html).

GitHub Pages serves index.html at the site root. Without one, publishing this
repository shows a bare file listing. This builds a proper entry point: the
comparison table, a card per basin linking to its full survey, and a link to
the interactive map.

The numbers come from basins/*/basin.json, so the page cannot drift out of
step with the data the way a hand-written table would.

Usage:
    python src/make_index.py basins/*/basin.json
    python src/make_index.py --out index.html basins/*/basin.json
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from basin_report import CSS  # reuse the surveys' visual language

EXTRA = """
.cards{display:grid;gap:18px;grid-template-columns:1fr}
@media(min-width:760px){.cards{grid-template-columns:repeat(3,1fr)}}
.card{display:block;text-decoration:none;color:inherit;background:var(--surface);
  border:1px solid var(--rule);border-radius:4px;overflow:hidden;
  box-shadow:var(--shadow);transition:border-color .15s,transform .15s}
.card:hover{border-color:var(--accent-2);transform:translateY(-2px)}
.card img{display:block;width:100%;height:190px;object-fit:cover;background:var(--sunk)}
.card .body{padding:16px 18px}
.card h3{margin:0 0 8px}
.card .row{display:flex;justify-content:space-between;font-size:.83rem;
  color:var(--text-2);border-top:1px solid var(--rule);padding:4px 0}
.card .row b{font-variant-numeric:tabular-nums;font-weight:600;color:var(--text)}
.card .go{margin-top:12px;font-family:var(--font-mono);font-size:.68rem;
  letter-spacing:.12em;text-transform:uppercase;color:var(--accent-2)}
.big{display:inline-block;margin:4px 10px 0 0;padding:11px 20px;border-radius:4px;
  background:var(--accent);color:var(--surface);text-decoration:none;
  font-family:var(--font-mono);font-size:.74rem;letter-spacing:.11em;
  text-transform:uppercase}
:root[data-theme="dark"] .big{color:#0E1614}
.big.ghost{background:transparent;color:var(--text-2);border:1px solid var(--rule)}
.big:hover{background:var(--accent-2);color:var(--surface)}
td.hi{font-weight:600}
"""

SHELL = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Watershed delineation — southern Bahia</title>
<meta name="description" content="Reproducible drainage-basin delineation from
public 30 m elevation data for three Atlantic Forest catchments in southern
Bahia, with the uncertainty reported rather than hidden.">
<style>{css}{extra}</style>

<header>
  <div class="wrap">
    <div class="titlegrid">
      <div>
        <div class="eyebrow">Drainage basin delineation &middot; Candidate output</div>
        <h1>Watershed delineation<br>southern Bahia</h1>
        <p class="lede" style="margin-top:14px">
          Three Atlantic Forest catchments on the southern Bahia coast, delineated
          from public 30&nbsp;m elevation data &mdash; each cut along its drainage
          divide, and each divide annotated with how well the terrain actually
          constrains it.</p>
        <p style="margin-top:18px">
          <a class="big" href="map.html">Open the interactive map</a>
          <a class="big ghost" href="README.md">README</a>
          <a class="big ghost" href="docs/METHOD.md">Method</a>
        </p>
      </div>
      <dl class="metablock">
        <dt>Location</dt><dd>Itacar&eacute;, Uru&ccedil;uca &amp; Serra Grande, Bahia, Brazil</dd>
        <dt>Elevation</dt><dd>Copernicus GLO-30 (30&nbsp;m surface model)</dd>
        <dt>Cross-check</dt><dd>NASA SRTM 1&nbsp;arc-second</dd>
        <dt>Datum</dt><dd>WGS84 / SIRGAS 2000 &middot; UTM 24S</dd>
        <dt>Basins</dt><dd class="mono">{n} &middot; {total} km&sup2; total</dd>
      </dl>
    </div>
    <div class="sheetrule" id="sheetrule"></div>
    <div class="status">
      <div class="tag">&#9679; Candidate &mdash; not field verified</div>
      <p>Everything here is derived from public 30&nbsp;m elevation data. None of
      these boundaries has been checked against a ground survey or against the
      official ANA basin layer. Robustness tests are reported for each basin, and
      the share of each divide that the terrain does <em>not</em> constrain is
      stated rather than glossed over. Read that column before using a boundary
      for anything that matters.</p>
    </div>
  </div>
</header>

<section>
  <div class="wrap">
    <div class="sechead"><h2>The basins</h2>
      <p>Click any basin for its full survey: divide profile, hypsometry,
      summits, method and provenance.</p></div>
    <div class="cards">{cards}</div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sechead"><h2>Side by side</h2>
      <p>Same method, same parameters, so the three are comparable with each
      other. The local-relief window (90&nbsp;m) and the channel threshold
      (280&nbsp;cells &asymp; 0.26&nbsp;km&sup2;) are calibrated constants &mdash;
      change them and this table stops meaning anything.</p></div>
    <div class="tablewrap">
      <table>
        <caption>Drainage density depends on the channel threshold; the
        low-relief share depends on the relief window. Both are quoted above.</caption>
        <thead><tr><th>Measure</th>{headers}</tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sechead"><h2>How far to trust it</h2></div>
    <dl class="notes">
      <div class="note"><dt>The divide is not one line</dt>
        <dd>Where local relief is under 8&nbsp;m, no 30&nbsp;m model can say where
        the boundary runs &mdash; the algorithm has to put it somewhere, and it
        does. Those runs are dashed orange on the map. In the Piracanga that is
        26.7% of the perimeter; in the Tijuipe, 2.0%.</dd></div>
      <div class="note"><dt>Robustness is measured</dt>
        <dd>Every basin is re-delineated on a second independent elevation model
        (SRTM) and with the OpenStreetMap stream network burned in. Both
        intersection-over-union figures are reported whether or not they flatter
        the result.</dd></div>
      <div class="note"><dt>Field knowledge is labelled</dt>
        <dd>Two basins needed a call the data could not make: the Rio Sargi
        outlet, and the Rio Tijuipinho&rsquo;s confluence with the Tijuipe. Both
        are recorded as premises in the outputs, never passed off as derived.</dd></div>
      <div class="note"><dt>What would settle it</dt>
        <dd>The SEI Bahia 5&nbsp;m photogrammetric surface model, free on request.
        It would resolve the coastal-plain divides without imposing anything. No
        further processing of 30&nbsp;m data gets there &mdash; it is a resolution
        limit, not a method limit.</dd></div>
    </dl>
  </div>
</section>

<section style="border-bottom:none">
  <div class="wrap">
    <div class="sechead"><h2>Files</h2>
      <p>Each basin folder carries the same set.</p></div>
    <div class="files">{files}</div>
  </div>
</section>

<footer><div class="wrap">
  Derived from Copernicus GLO-30 (&copy; DLR e.V. 2010&ndash;2014 / Airbus DS GmbH
  2019, provided under COPERNICUS by the European Union and ESA), NASA SRTM, and
  OpenStreetMap data (&copy; OpenStreetMap contributors, ODbL).
  Code MIT; derived data CC&nbsp;BY&nbsp;4.0 &mdash; see
  <a href="DATA_SOURCES.md" style="color:var(--accent-2)">DATA_SOURCES.md</a>.
</div></footer>

<script>
const RAMP = ["#1E5A4A","#337054","#4E8C5E","#6F9A5D","#9BA85C","#B9A85D",
              "#C9A15A","#B8834A","#8A5A33"];
document.getElementById('sheetrule').innerHTML =
  RAMP.map(c=>`<i style="background:${{c}}"></i>`).join('');
</script>
</html>
"""

FILE_CARDS = [
    ("HTML", "report.html", "The full survey: divide profile, hypsometry, "
                            "summits, method. Self-contained."),
    ("GEOJSON", "basin.geojson", "Polygon, outlet and summits — for QGIS."),
    ("KML", "basin.kml", "For Google Earth."),
    ("XLSX", "basin.xlsx", "Summary, divide, profile, summits, hypsometry, method."),
    ("JPG", "satellite-check.jpg", "The divide over real imagery — the check "
                                   "that matters."),
    ("PNG", "relief-cut.png", "Hypsometric render, transparent outside the divide."),
]

ROWS = [
    ("Area", "area_km2", "{:.2f} km²"),
    ("Perimeter (divide + shore)", "perimeter_km", "{:.1f} km"),
    ("Longest flow path", "longest_flow_path_km", "{:.2f} km"),
    ("Total relief", "relief_m", "{:.1f} m"),
    ("Highest point on divide", "divide_elev_max", "{:.1f} m"),
    ("Drainage density", "drainage_density_km_per_km2", "{:.3f} km/km²"),
    ("Divide on low relief", "divide_pct_low_confidence", "{:.1f}%"),
    ("Divide summits", "n_summits", "{:.0f}"),
    ("IoU vs SRTM", "iou_vs_srtm", "{:.3f}"),
    ("IoU vs stream burning", "iou_vs_streamburn", "{:.4f}"),
]


def build(sources, out):
    outdir = os.path.dirname(os.path.abspath(out))
    basins = []
    for src in sources:
        res = json.load(open(src, encoding="utf-8"))
        d = os.path.dirname(os.path.abspath(src))
        rel = os.path.relpath(d, outdir).replace(os.sep, "/")
        m = dict(res["metrics"])
        m["n_summits"] = len(res["summits"])
        report = next((f"{rel}/{f}" for f in ("report.html", "index.html")
                       if os.path.exists(os.path.join(d, f))), "")
        if not report:
            print(f"  ! no report for {res['name']} in {d}", file=sys.stderr)
        thumb = next((f"{rel}/{f}" for f in ("satellite-check.jpg",
                                             "satellite-check.png",
                                             "relief-cut.png")
                      if os.path.exists(os.path.join(d, f))), "")
        basins.append(dict(name=res["name"], m=m, report=report, thumb=thumb))
    basins.sort(key=lambda b: -b["m"]["area_km2"])

    cards = "".join(
        f'''<a class="card" href="{b['report']}">
      <img src="{b['thumb']}" alt="{b['name']} basin outline over satellite imagery">
      <div class="body">
        <h3>{b['name']}</h3>
        <div class="row"><span>Area</span><b>{b['m']['area_km2']:.2f} km²</b></div>
        <div class="row"><span>Total relief</span><b>{b['m']['relief_m']:.0f} m</b></div>
        <div class="row"><span>Divide on low relief</span><b>{b['m']['divide_pct_low_confidence']:.1f}%</b></div>
        <div class="go">Open the survey &rarr;</div>
      </div></a>''' for b in basins)

    headers = "".join(f"<th>{b['name']}</th>" for b in basins)
    rows = ""
    for label, key, fmt in ROWS:
        cells = ""
        for b in basins:
            v = b["m"].get(key)
            cells += ("<td class=\"n\">—</td>" if v is None
                      else f'<td class="n hi">{fmt.format(v)}</td>')
        rows += f"<tr><td>{label}</td>{cells}</tr>"

    files = "".join(
        f'<div class="file"><span class="ext">{e}</span>'
        f'<div><b>{n}</b><span>{d}</span></div></div>'
        for e, n, d in FILE_CARDS)

    total = sum(b["m"]["area_km2"] for b in basins)
    html = (SHELL.replace("{css}", CSS).replace("{extra}", EXTRA)
            .replace("{cards}", cards).replace("{headers}", headers)
            .replace("{rows}", rows).replace("{files}", files)
            .replace("{n}", str(len(basins)))
            .replace("{total}", f"{total:.1f}"))
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    return out


def main():
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        sys.exit(1)
    out = next((argv[i + 1] for i, v in enumerate(argv)
                if v == "--out" and i + 1 < len(argv)), "index.html")
    srcs = [a for i, a in enumerate(argv)
            if not a.startswith("-") and not (i > 0 and argv[i - 1] == "--out")]
    print("INDEX ->", build(srcs, os.path.abspath(out)))


if __name__ == "__main__":
    main()
