#!/usr/bin/env python3
"""
make_map.py — put the delineated basins on a real map.

Two products, from the .json files written by basin_pipeline.py:

  map.html          interactive Leaflet map over satellite imagery, with the
                    divide coloured by how well the terrain constrains it
  basin.kml         for Google Earth
  satellite-check.jpg  (with --png) static render over real imagery

Usage:
    python make_map.py --png --out ../map.html ../basins/*/basin.json

The divide is NOT drawn as a single line. Segments crossing low-relief ground
are dashed orange, because there the 30 m data does not determine where the
line runs. Drawing them like the well-constrained segments would misrepresent
the precision of the result.

The static PNG is the check that matters: if the boundary does not follow the
drainage divides visible in the imagery, or the outlet does not sit on the
shoreline, the result is wrong and you see it immediately.
"""

from __future__ import annotations

import json
import os
import sys

# Divide colours by confidence class. Readable over satellite imagery, and the
# weak class is visually distinct (dashed, alert colour) so it cannot be
# mistaken for the rest.
CONF_STYLE = {
    2:  dict(color="#00E5A0", weight=3.0, dash=None,   nome="High — local relief >= 20 m"),
    1:  dict(color="#FFD24A", weight=3.0, dash=None,   nome="Moderate — 8 to 20 m"),
    0:  dict(color="#FF5C39", weight=3.2, dash="6,6",  nome="Low — under 8 m"),
    -1: dict(color="#4FC3F7", weight=2.2, dash="2,7",  nome="Shoreline"),
}

FILL = ["#00E5A0", "#FF9F1C", "#B388FF", "#4FC3F7"]


def segments_by_confidence(profile):
    """Split the divide profile into contiguous runs of equal confidence."""
    segs, cur, cls = [], [], None
    for _, _, lat, lon, c in profile:
        if cls is None:
            cls = c
        if c != cls:
            if len(cur) > 1:
                segs.append((cls, cur))
            cur = [cur[-1]] if cur else []
            cls = c
        cur.append([lat, lon])
    if len(cur) > 1:
        segs.append((cls, cur))
    return segs


def build_kml(res, path):
    m = res["metrics"]
    name = res["name"]
    ring = res["divide"]
    coords = " ".join(f"{lon},{lat},0" for lon, lat in ring)
    if ring:
        coords += f" {ring[0][0]},{ring[0][1]},0"

    summits = "".join(
        f"""<Placemark><name>#{s['rank']} — {s['elev']:.0f} m</name>
      <styleUrl>#cume</styleUrl>
      <description><![CDATA[Prominence >= 12 m<br>UTM 24S {s['e']:.0f} E {s['n']:.0f} N<br>
      {s['d']:.2f} km along the divide]]></description>
      <Point><coordinates>{s['lon']},{s['lat']},0</coordinates></Point></Placemark>"""
        for s in res["summits"])

    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
  <name>{name} — drainage basin</name>
  <description><![CDATA[Area {m['area_km2']:.2f} km2. Candidate delineation,
    derived from Copernicus GLO-30 by priority-flood + D8.
    NOT field-verified. {m['divide_pct_low_confidence']:.1f}% of the divide runs
    over low-relief ground, where the line is the algorithm's and not the
    terrain's.]]></description>
  <Style id="bacia">
    <LineStyle><color>ffa0e500</color><width>3</width></LineStyle>
    <PolyStyle><color>3da0e500</color></PolyStyle>
  </Style>
  <Style id="cume">
    <IconStyle><color>ff2b48d9</color><scale>0.9</scale>
      <Icon><href>http://maps.google.com/mapfiles/kml/shapes/triangle.png</href></Icon>
    </IconStyle>
  </Style>
  <Style id="foz">
    <IconStyle><color>ff4ec1f2</color><scale>1.1</scale>
      <Icon><href>http://maps.google.com/mapfiles/kml/shapes/water.png</href></Icon>
    </IconStyle>
  </Style>
  <Placemark><name>{name} basin</name><styleUrl>#bacia</styleUrl>
    <Polygon><tessellate>1</tessellate><outerBoundaryIs><LinearRing>
      <coordinates>{coords}</coordinates>
    </LinearRing></outerBoundaryIs></Polygon>
  </Placemark>
  <Placemark><name>Outlet</name><styleUrl>#foz</styleUrl>
    <Point><coordinates>{m['outlet_lon']},{m['outlet_lat']},0</coordinates></Point>
  </Placemark>
  <Placemark><name>Headwater of longest flow path</name>
    <description>{m['longest_flow_path_km']:.2f} km to the outlet</description>
    <Point><coordinates>{m['headwater_lon']},{m['headwater_lat']},0</coordinates></Point>
  </Placemark>
  <Folder><name>Divide summits ({len(res['summits'])})</name>{summits}</Folder>
</Document></kml>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(kml)
    return path


HTML = """<!doctype html>
<html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Drainage basins — map</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.css"/>
<style>
  html,body{margin:0;height:100%;font:14px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif}
  #map{position:absolute;inset:0}
  .panel{position:absolute;z-index:1000;top:12px;left:56px;background:rgba(14,22,20,.88);
    color:#E9EFEA;padding:14px 16px;border-radius:6px;max-width:330px;
    box-shadow:0 8px 28px rgba(0,0,0,.45);backdrop-filter:blur(6px)}
  .panel h1{margin:0 0 4px;font:600 16px/1.2 "Iowan Old Style",Palatino,Georgia,serif}
  .panel p{margin:6px 0;font-size:12.5px;color:#A9B7B0}
  .panel .warn{color:#FFC49B}
  .key{display:flex;align-items:center;gap:8px;margin:4px 0;font-size:12px}
  .key i{width:26px;height:0;border-top:3px solid;flex:none}
  .stat{display:flex;justify-content:space-between;font-size:12.5px;
    border-top:1px solid #2A3A35;padding:3px 0}
  .stat b{font-variant-numeric:tabular-nums;font-weight:600}
  .mono{font-family:Consolas,"SF Mono",ui-monospace,monospace}
  .rep{display:inline-block;margin-top:9px;padding:6px 11px;border-radius:4px;
    background:#145145;color:#E9EFEA;text-decoration:none;font-size:12.5px;
    border:1px solid #2E7D6B}
  .rep:hover{background:#2E7D6B}
  .leaflet-tooltip{font-size:12.5px}
  details summary{cursor:pointer;font-size:12px;color:#7FC4AE;margin-top:8px}
  .leaflet-popup-content{font-size:13px}
  @media(max-width:640px){.panel{left:8px;right:8px;top:auto;bottom:8px;max-width:none}}
</style>
<div id="map"></div>
<div class="panel" id="panel"></div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.js"></script>
<script>
const BASINS = __BASINS__;

const map = L.map('map', {zoomControl:true});
L.control.scale({imperial:false}).addTo(map);

const sat = L.tileLayer(
  'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
  {maxZoom:19, attribution:'Imagery &copy; Esri, Maxar, Earthstar Geographics'});
const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  {maxZoom:19, attribution:'&copy; OpenStreetMap'});
const topo = L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
  {maxZoom:17, attribution:'&copy; OpenTopoMap (CC-BY-SA)'});
const labels = L.tileLayer(
  'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
  {maxZoom:19});
sat.addTo(map); labels.addTo(map);

const CONF = __CONF__;
const overlays = {};
const all = [];

function openReport(b){
  if (!b.report) return;
  // window.open can be blocked on file:// depending on the browser; if it
  // fails, navigate in place rather than silently doing nothing.
  const w = window.open(b.report, '_blank');
  if (!w) location.href = b.report;
}

BASINS.forEach((b, i) => {
  const g = L.layerGroup();

  // translucent fill: shows the basin without hiding the imagery
  const poly = L.polygon(b.ring, {color:b.fill, weight:0, fillColor:b.fill,
                                  fillOpacity:.13}).addTo(g);
  poly.on('click', ()=>openReport(b));
  poly.on('mouseover', ()=>poly.setStyle({fillOpacity:.26}));
  poly.on('mouseout',  ()=>poly.setStyle({fillOpacity:.13}));
  poly.bindTooltip(
    `<b>${b.name}</b><br>${b.m.area_km2.toFixed(2)} km²` +
    (b.report ? '<br><span style="opacity:.75">click to open the report</span>' : ''),
    {sticky:true});
  if (b.report) poly.getElement && poly.on('add', ()=>{
    const el = poly.getElement(); if (el) el.style.cursor = 'pointer';
  });

  // divide drawn per run, coloured by confidence.
  // Clicking also opens the report: the line sits above the fill, and if it
  // swallowed the click, much of the basin would stop being clickable.
  b.segs.forEach(([cls, pts]) => {
    const s = CONF[cls];
    const pl = L.polyline(pts, {color:s.color, weight:s.weight, opacity:.95,
                     dashArray:s.dash || null}).addTo(g);
    pl.bindTooltip(`<b>${b.name}</b> — divide<br>Confidence: ${s.nome}`, {sticky:true});
    pl.on('click', ()=>openReport(b));
  });

  L.circleMarker([b.outlet[0], b.outlet[1]], {radius:7, color:'#111', weight:2,
      fillColor:'#F2C14E', fillOpacity:1}).addTo(g)
    .bindPopup(`<b>Outlet — ${b.name}</b><br class="mono">${b.outlet[0].toFixed(5)}, ${b.outlet[1].toFixed(5)}`);

  if (b.head) L.circleMarker(b.head, {radius:5, color:'#111', weight:2,
      fillColor:'#7FC4AE', fillOpacity:1}).addTo(g)
    .bindPopup(`<b>Headwater</b><br>${b.lfp.toFixed(2)} km to the outlet`);

  b.summits.forEach(s => {
    L.circleMarker([s.lat, s.lon], {radius:4.5, color:'#F7F2E6', weight:1.4,
        fillColor:'#D9482B', fillOpacity:1}).addTo(g)
      .bindPopup(`<b>Summit #${s.rank}</b><br>${s.elev.toFixed(0)} m<br>`+
                 `UTM 24S ${s.e.toFixed(0)} E ${s.n.toFixed(0)} N`);
  });

  g.addTo(map);
  overlays[b.name] = g;
  all.push(L.polygon(b.ring));
});

L.control.layers({'Satellite':sat, 'OpenStreetMap':osm, 'Topographic':topo},
  Object.assign({'Places & boundaries':labels}, overlays), {collapsed:false}).addTo(map);

map.fitBounds(L.featureGroup(all).getBounds().pad(0.08));

// painel
const p = document.getElementById('panel');
p.innerHTML = BASINS.map(b => `
  <h1>${b.name}</h1>
  <div class="stat"><span>Area</span><b>${b.m.area_km2.toFixed(2)} km²</b></div>
  <div class="stat"><span>Perimeter</span><b>${b.m.perimeter_km.toFixed(1)} km</b></div>
  <div class="stat"><span>Longest flow path</span><b>${b.m.longest_flow_path_km.toFixed(2)} km</b></div>
  <div class="stat"><span>Total relief</span><b>${b.m.relief_m.toFixed(0)} m</b></div>
  <div class="stat"><span>Divide on low relief</span><b>${b.m.divide_pct_low_confidence.toFixed(1)}%</b></div>
  ${b.report ? `<a class="rep" href="${b.report}" target="_blank" rel="noopener">Open full survey &rarr;</a>` : ''}
`).join('<hr style="border:0;border-top:1px solid #2A3A35;margin:12px 0">')
+ `<details open><summary>Divide confidence</summary>` +
  [2,1,0,-1].map(c=>`<div class="key"><i style="border-color:${CONF[c].color};${CONF[c].dash?'border-top-style:dashed':''}"></i>${CONF[c].nome}</div>`).join('') +
  `<p class="warn">The dashed orange runs are where the 30 m model does not
   determine the line. It is there because the algorithm had to put it
   somewhere, not because the terrain says so.</p>
   <p>Candidate delineation from Copernicus GLO-30. Not field-verified, nor
   checked against the official ANA basin layer.</p></details>`;
</script>
</html>
"""


def build_map(results, path, sources=None):
    basins = []
    outdir = os.path.dirname(os.path.abspath(path))
    for i, res in enumerate(results):
        m = res["metrics"]
        # Path RELATIVE to the map, so the whole folder can be moved, zipped
        # or emailed without breaking the links.
        report = ""
        if sources:
            base = os.path.dirname(os.path.abspath(sources[i]))
            for fname in ("report.html", "index.html"):
                cand = os.path.join(base, fname)
                if os.path.exists(cand):
                    report = os.path.relpath(cand, outdir).replace(os.sep, "/")
                    break
            if not report:
                print(f"  ! no report found for {res['name']} in {base}")
        basins.append(dict(
            name=res["name"],
            m={k: m[k] for k in ("area_km2", "perimeter_km", "longest_flow_path_km",
                                 "relief_m", "divide_pct_low_confidence")},
            ring=[[lat, lon] for lon, lat in res["divide"]],
            segs=segments_by_confidence(res["profile"]),
            outlet=[res["outlet"]["lat"], res["outlet"]["lon"]],
            head=[m["headwater_lat"], m["headwater_lon"]],
            lfp=m["longest_flow_path_km"],
            summits=res["summits"],
            fill=FILL[i % len(FILL)],
            report=report,
        ))
    conf = {str(k): dict(color=v["color"], weight=v["weight"],
                         dash=v["dash"], nome=v["nome"])
            for k, v in CONF_STYLE.items()}
    html = (HTML.replace("__BASINS__", json.dumps(basins, ensure_ascii=False))
                .replace("__CONF__", json.dumps(conf, ensure_ascii=False)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


def build_satellite_png(res, path, zoom=14, pad=0.012, max_width=1600):
    """Render the divide over real satellite imagery as a static PNG.

    This is the CHECK: if the boundary does not follow the drainage divides
    visible in the image, or the outlet does not land on the coastline, the
    result is wrong and it shows immediately. Worth more than any metric.
    """
    import io
    import math
    import requests
    from PIL import Image, ImageDraw

    def deg2num(lat, lon, z):
        n = 2 ** z
        x = (lon + 180) / 360 * n
        y = (1 - math.log(math.tan(math.radians(lat))
                          + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
        return x, y

    ring, m = res["divide"], res["metrics"]
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    w, e = min(lons) - pad, max(lons) + pad
    s, n = min(lats) - pad, max(lats) + pad
    x0, y0 = deg2num(n, w, zoom)
    x1, y1 = deg2num(s, e, zoom)
    tx0, ty0, tx1, ty1 = int(x0), int(y0), int(x1), int(y1)
    canvas = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256),
                       (20, 20, 20))
    sess = requests.Session()
    sess.headers["User-Agent"] = "basin_pipeline/1.0"
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            url = ("https://server.arcgisonline.com/ArcGIS/rest/services/"
                   f"World_Imagery/MapServer/tile/{zoom}/{ty}/{tx}")
            try:
                r = sess.get(url, timeout=40)
                if r.status_code == 200:
                    canvas.paste(Image.open(io.BytesIO(r.content)).convert("RGB"),
                                 ((tx - tx0) * 256, (ty - ty0) * 256))
            except Exception:
                pass

    def px(lon, lat):
        x, y = deg2num(lat, lon, zoom)
        return ((x - tx0) * 256, (y - ty0) * 256)

    d = ImageDraw.Draw(canvas, "RGBA")
    d.polygon([px(lo, la) for lo, la in ring], fill=(0, 229, 160, 40))
    rgb = {2: (0, 229, 160, 255), 1: (255, 210, 74, 255),
           0: (255, 92, 57, 255), -1: (79, 195, 247, 255)}
    prof = res["profile"]
    for i in range(len(prof) - 1):
        a, b = prof[i], prof[i + 1]
        d.line([px(a[3], a[2]), px(b[3], b[2])], fill=rgb[a[4]], width=3)
    ox, oy = px(m["outlet_lon"], m["outlet_lat"])
    d.ellipse([ox - 8, oy - 8, ox + 8, oy + 8], fill=(242, 193, 78, 255),
              outline=(0, 0, 0, 255), width=2)
    for sm in res["summits"]:
        sx, sy = px(sm["lon"], sm["lat"])
        d.polygon([(sx, sy - 7), (sx + 6, sy + 4), (sx - 6, sy + 4)],
                  fill=(217, 72, 43, 255), outline=(255, 255, 255, 255))
    l, t = px(w, n)
    r2, b2 = px(e, s)
    out = canvas.crop((int(l), int(t), int(r2), int(b2)))

    # Cap the width and write JPEG. This is photographic satellite imagery: as
    # PNG the Tijuipe check weighed 5.6 MB, as JPEG at 1600 px it is 0.8 MB with
    # no loss that matters for a visual check. Repositories get cloned.
    if out.width > max_width:
        h2 = round(out.height * max_width / out.width)
        out = out.resize((max_width, h2), Image.LANCZOS)
    if path.lower().endswith((".jpg", ".jpeg")):
        out.convert("RGB").save(path, quality=88, optimize=True)
    else:
        out.save(path, optimize=True)
    return path


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    argv = sys.argv[1:]
    args = [a for i, a in enumerate(argv)
            if not a.startswith("-") and not (i > 0 and argv[i - 1] == "--out")]
    want_png = "--png" in sys.argv
    results = []
    for src in args:
        res = json.load(open(src, encoding="utf-8"))
        results.append(res)
        base = os.path.dirname(os.path.abspath(src))
        stem = os.path.basename(src).replace(".json", "")
        print("KML  ->", build_kml(res, os.path.join(base, stem + ".kml")))
        if want_png:
            try:
                print("PNG  ->", build_satellite_png(
                    res, os.path.join(base, "satellite-check.jpg")))
            except Exception as exc:
                print("  ! satellite PNG failed:", exc)
    out = next((sys.argv[i + 1] for i, v in enumerate(sys.argv)
                if v == "--out" and i + 1 < len(sys.argv)),
               os.path.join(os.getcwd(), "map.html"))
    out = os.path.abspath(out)
    build_map(results, out, sources=args)
    print("MAP  ->", out)


if __name__ == "__main__":
    main()
