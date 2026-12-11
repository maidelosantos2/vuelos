#!/usr/bin/env python3
"""Genera docs/index.html (página estática) a partir de datos/."""
import argparse
import csv
import html
import json
import os
from datetime import date, datetime, timedelta, timezone

from aviso import EUROPA
from buscador import CARPETA, cargar_json, google_url, skyscanner_url

try:
    from zoneinfo import ZoneInfo
    TZ_MVD = ZoneInfo("America/Montevideo")
except Exception:
    TZ_MVD = timezone(timedelta(hours=-3))

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def fecha_corta(iso):
    try:
        y, m, d = iso.split("-")
        return f"{int(d)} {MESES[int(m) - 1]} {y}"
    except Exception:
        return iso or ""


def hora_montevideo(iso):
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return "—"
    if dt.tzinfo is None:
        dt = dt.astimezone()  # hora local de esta Mac
    dt = dt.astimezone(TZ_MVD)
    return f"{dt.day} {MESES[dt.month - 1]} {dt.year}, {dt:%H:%M} (hora de Montevideo)"


def escalas_txt(e):
    try:
        e = int(e)
    except (TypeError, ValueError):
        return ""
    return "Directo" if e == 0 else f"{e} escala{'s' if e > 1 else ''}"


def esc(x):
    return html.escape(str(x if x is not None else ""))


def botones(gf, sk, clase="btn"):
    out = []
    if gf:
        out.append(f'<a class="{clase}" href="{esc(gf)}" target="_blank" rel="noopener">Google Flights</a>')
    if sk:
        out.append(f'<a class="{clase} alt" href="{esc(sk)}" target="_blank" rel="noopener">Skyscanner</a>')
    return "".join(out)


def tarjeta(o, moneda, cache, origen, anterior=False):
    if o.get("promedio"):
        ref = f"Promedio últimos ~60 días: {o['promedio']:.0f} {moneda}"
    elif o.get("rango_tipico"):
        ref = f"Rango típico {o['rango_tipico'][0]}–{o['rango_tipico'][1]} {moneda}"
    else:
        ref = f"Habitual {o['habitual']:.0f} {moneda}"
    nueva = '<span class="badge">Nueva</span>' if o.get("nueva") and not anterior else ""
    ba = bool(o.get("desde_buenos_aires")) or "-" in str(o.get("clave", ""))
    origen = o.get("origen") or origen
    chip = '<div class="chip-ba">Sale desde Buenos Aires</div>' if ba else ""
    cruce = (f'<div class="cruce">+ cruce Montevideo–Buenos Aires ≈ {o["costo_cruce"]} {moneda} '
             f'→ <b>≈ {o["total_desde_mvd"]} {moneda} en total</b></div>'
             if ba and o.get("total_desde_mvd") else "")
    clave = o.get("clave", o["codigo"])
    extra = f'<div class="muted">Detectada el {fecha_corta(o.get("detectada"))}</div>' if anterior else ""
    gf = o.get("link_google") or google_url(clave, o["ida"], o["vuelta"], o.get("link"), cache)
    sk = o.get("link_skyscanner") or skyscanner_url(o["codigo"], o["ida"], o["vuelta"], origen)
    boton = f'<div class="btns">{botones(gf, sk)}</div>'
    return f'''<article class="card{' old' if anterior else ''}{' ba' if ba else ''}">
  {chip}<div class="top"><div><h3>{esc(o["ciudad"])} {nueva}</h3><div class="muted">{esc(o["pais"])} · {esc(o["codigo"])}</div></div>
  <div class="off">-{o["descuento_pct"]:.0f}%</div></div>
  <div class="price">{o["precio"]} <small>{moneda}</small></div>
  <div class="muted">{esc(ref)} · ida y vuelta</div>{cruce}
  <ul><li>{fecha_corta(o["ida"])} → {fecha_corta(o["vuelta"])}</li>
  <li>{escalas_txt(o["escalas"])} · {esc(o["aerolinea"])}</li></ul>
  {extra}{boton}
</article>'''


def precios_hoy(ruta_hist, cache, origen):
    if not os.path.exists(ruta_hist):
        return []
    with open(ruta_hist, encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    if not filas:
        return []
    ultima = max(r["fecha_consulta"] for r in filas)
    try:
        desde = (date.fromisoformat(ultima) - timedelta(days=4)).isoformat()
    except ValueError:
        desde = ultima
    # última fecha con datos de cada ruta (Buenos Aires se revisa cada pocos días)
    ultima_ruta = {}
    for r in filas:
        if r["fecha_consulta"] >= desde:
            ultima_ruta[r["codigo"]] = max(ultima_ruta.get(r["codigo"], ""), r["fecha_consulta"])
    out = []
    for r in filas:
        if r["fecha_consulta"] < desde or r["fecha_consulta"] != ultima_ruta.get(r["codigo"]):
            continue
        if "-" not in r["codigo"] and r["fecha_consulta"] != ultima:
            continue
        try:
            precio = float(r["precio"])
        except ValueError:
            continue
        clave = r["codigo"]
        ba = "-" in clave
        org, cod = (clave.split("-", 1) if ba else (origen, clave))
        out.append({"c": r["ciudad"], "p": r["pais"], "cod": cod, "k": clave, "ba": ba,
                    "precio": int(precio) if precio.is_integer() else precio,
                    "ida": r["ida"], "vuelta": r["vuelta"], "esc": escalas_txt(r["escalas"]),
                    "aer": r["aerolinea"], "eu": r["pais"] in EUROPA,
                    "gf": google_url(clave, r["ida"], r["vuelta"], r["link"], cache),
                    "sk": skyscanner_url(cod, r["ida"], r["vuelta"], org)})
    # si hubo varias corridas el mismo día, quedarse con la última fila de cada ruta
    unicos = {}
    for x in out:
        unicos[x["k"]] = x
    out = sorted(unicos.values(), key=lambda x: x["precio"])
    return out


CSS = """
:root{--bg:#f6f7f9;--card:#fff;--txt:#1c2230;--muted:#667085;--acc:#0b63ce;--ok:#0a7d4f;--line:#e4e7ec;--ba:#e8590c;--ba-bg:#fff4e6}
@media (prefers-color-scheme:dark){:root{--bg:#0f1218;--card:#181c24;--txt:#e7eaf0;--muted:#98a2b3;--acc:#5aa2ff;--ok:#3ccf8e;--line:#2a303b;--ba:#ff922b;--ba-bg:#2b1d10}}
*{box-sizing:border-box}body{margin:0;font:16px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;background:var(--bg);color:var(--txt)}
.wrap{max-width:1100px;margin:0 auto;padding:20px 16px 48px}
header h1{margin:0;font-size:1.6rem}header p{margin:4px 0 0;color:var(--muted)}
h2{margin:32px 0 12px;font-size:1.2rem}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;display:flex;flex-direction:column;gap:6px}
.card.old{opacity:.85}.card h3{margin:0;font-size:1.1rem}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.off{background:var(--ok);color:#fff;font-weight:700;border-radius:999px;padding:3px 10px;font-size:.9rem;white-space:nowrap}
.price{font-size:1.9rem;font-weight:700}.price small{font-size:.9rem;color:var(--muted);font-weight:500}
.muted{color:var(--muted);font-size:.9rem}.card ul{margin:4px 0;padding-left:18px}
.badge{background:var(--acc);color:#fff;font-size:.7rem;border-radius:6px;padding:2px 6px;vertical-align:middle;text-transform:uppercase;letter-spacing:.03em}
.btns{margin-top:auto;display:flex;gap:8px}.btn{flex:1;text-align:center;background:var(--acc);color:#fff;text-decoration:none;border-radius:10px;padding:10px 6px;font-weight:600;font-size:.92rem}
.btn.alt{background:transparent;color:var(--acc);border:1px solid var(--acc)}
.lnk{white-space:nowrap}.lnk a{margin-right:10px}.up{color:#c4320a}.down{color:var(--ok);font-weight:600}
.empty{background:var(--card);border:1px dashed var(--line);border-radius:14px;padding:24px;text-align:center;color:var(--muted)}
.tools{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:10px;align-items:center}
.tools input{flex:1;min-width:180px;padding:9px 12px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt);font:inherit}
.seg button{border:1px solid var(--line);background:var(--card);color:var(--txt);padding:8px 12px;font:inherit;cursor:pointer}
.seg button:first-child{border-radius:10px 0 0 10px}.seg button:last-child{border-radius:0 10px 10px 0}
.seg button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
.tbl{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:14px}
table{width:100%;border-collapse:collapse;font-size:.95rem}th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap}
th{cursor:pointer;user-select:none;position:sticky;top:0;background:var(--card)}th.s::after{content:" ▲"}th.s.d::after{content:" ▼"}
td.n{text-align:right;font-variant-numeric:tabular-nums}a{color:var(--acc)}
.card.ba{background:var(--ba-bg);border:2px solid var(--ba)}
.chip-ba{align-self:flex-start;background:var(--ba);color:#fff;font-weight:700;font-size:.75rem;border-radius:6px;padding:3px 8px;text-transform:uppercase;letter-spacing:.03em}
.cruce{color:var(--ba);font-size:.9rem}
tr.ba td{background:var(--ba-bg)}tr.ba td:first-child{border-left:4px solid var(--ba)}
.tag-ba{background:var(--ba);color:#fff;font-size:.7rem;border-radius:4px;padding:1px 5px;margin-left:6px;font-weight:700}
.seg button.on[data-r="ba"]{background:var(--ba);border-color:var(--ba)}
footer{margin-top:32px;color:var(--muted);font-size:.85rem}
"""

JS = r"""
const D=JSON.parse(document.getElementById('d').textContent);let key='precio',dir=1,reg='todo',q='';
const tb=document.querySelector('#t tbody');
function draw(){const f=D.filter(x=>(reg==='todo'||(reg==='ba'?x.ba:(!x.ba&&(reg==='eu')===x.eu)))&&(!q||(x.c+' '+x.p+' '+x.cod).toLowerCase().includes(q)));
f.sort((a,b)=>{const A=a[key],B=b[key];return (typeof A==='number'?A-B:String(A).localeCompare(String(B),'es'))*dir});
tb.innerHTML=f.map(x=>`<tr${x.ba?' class="ba"':''}><td>${e(x.c)}${x.ba?'<span class="tag-ba">desde Bs. As.</span>':''}</td><td>${e(x.p)}</td><td class="n">${x.precio}</td><td>${e(x.ida)}</td><td>${e(x.vuelta)}</td><td>${e(x.esc)}</td><td>${e(x.aer)}</td><td class="lnk">${x.gf?`<a href="${e(x.gf)}" target="_blank" rel="noopener">Google Flights</a>`:''}${x.sk?`<a href="${e(x.sk)}" target="_blank" rel="noopener">Skyscanner</a>`:''}</td></tr>`).join('')||'<tr><td colspan="8" class="muted">Sin resultados</td></tr>';
document.getElementById('cnt').textContent=f.length+' destinos';
document.querySelectorAll('#t th[data-k]').forEach(th=>{th.classList.toggle('s',th.dataset.k===key);th.classList.toggle('d',th.dataset.k===key&&dir<0)})}
function e(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
document.querySelectorAll('#t th[data-k]').forEach(th=>th.onclick=()=>{if(key===th.dataset.k)dir=-dir;else{key=th.dataset.k;dir=1}draw()});
document.getElementById('q').oninput=ev=>{q=ev.target.value.trim().toLowerCase();draw()};
document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>{reg=b.dataset.r;document.querySelectorAll('.seg button').forEach(x=>x.classList.toggle('on',x===b));draw()});
draw();
"""


def tabla_comparacion(cache, hoy, moneda):
    precio_hoy = {x["k"]: x for x in hoy}
    filas = []
    for clave, ent in cache.items():
        if not ent.get("promedio"):
            continue
        ba = "-" in clave
        org, cod = (clave.split("-", 1) if ba else ("MVD", clave))
        x = precio_hoy.get(clave)
        precio = x["precio"] if x else (ent.get("precio_hoy") or ent.get("precio_explore"))
        if not precio:
            continue
        dif = (precio / ent["promedio"] - 1) * 100
        gf = ent.get("google_flights_url") or (x or {}).get("gf")
        sk = skyscanner_url(cod, ent.get("ida"), ent.get("vuelta"), org)
        tag = '<span class="tag-ba">desde Bs. As.</span>' if ba else ""
        filas.append((dif, f'<tr{" class=\'ba\'" if ba else ""}><td>{esc(ent.get("ciudad") or (x or {}).get("c", cod))}{tag}</td>'
                      f'<td class="n">{precio}</td><td class="n">{ent["promedio"]:.0f}</td>'
                      f'<td class="n">{ent["minimo"]}</td><td class="n">{ent["maximo"]}</td>'
                      f'<td class="n {"down" if dif < 0 else "up"}">{dif:+.0f}%</td>'
                      f'<td class="n">{ent["n_puntos"]}</td>'
                      f'<td class="lnk">{botones(gf, sk, "")}</td></tr>'))
    if not filas:
        return ""
    filas.sort(key=lambda f: f[0])
    return (f'<h2>Precio de hoy vs. promedio de los últimos ~60 días</h2>'
            f'<p class="muted">Historial de precios de Google Flights para las mismas fechas de viaje. '
            f'Precios en {esc(moneda)}, ida y vuelta.</p>'
            f'<div class="tbl"><table><thead><tr><th>Ciudad</th><th>Hoy</th><th>Promedio</th>'
            f'<th>Mínimo</th><th>Máximo</th><th>vs. promedio</th><th>Días</th><th>Pasajes</th></tr></thead>'
            f'<tbody>{"".join(f[1] for f in filas)}</tbody></table></div>')


def main():
    ap = argparse.ArgumentParser(description="Genera docs/index.html")
    ap.add_argument("--datos", default=os.path.join(CARPETA, "datos"))
    ap.add_argument("--salida", default=os.path.join(CARPETA, "docs", "index.html"))
    args = ap.parse_args()

    cfg = cargar_json(os.path.join(CARPETA, "config.json"), {})
    moneda = cfg.get("moneda", "USD")
    ofertas_doc = cargar_json(os.path.join(args.datos, "ofertas.json"), {})
    ofertas = ofertas_doc.get("ofertas", [])
    k = lambda o: o.get("clave", o["codigo"])
    activas = {k(o) for o in ofertas}
    anteriores = [o for o in cargar_json(os.path.join(args.datos, "ofertas_historial.json"), [])
                  if not (k(o) in activas and
                          any(a["detectada"] == o.get("detectada") for a in ofertas if k(a) == k(o)))]
    anteriores.sort(key=lambda o: o.get("detectada", ""), reverse=True)
    origen_cod = cfg.get("origen", "MVD")
    cache = cargar_json(os.path.join(args.datos, "referencias_google.json"), {})
    hoy = precios_hoy(os.path.join(args.datos, "historial.csv"), cache, origen_cod)
    comparacion = tabla_comparacion(cache, hoy, moneda)

    activas_html = ('<div class="grid">' + "".join(tarjeta(o, moneda, cache, origen_cod) for o in ofertas) + "</div>"
                    if ofertas else
                    '<div class="empty"><b>Hoy no hay ofertas</b><br>Ningún destino está '
                    'claramente por debajo de su precio habitual. Se revisa todos los días.</div>')
    anteriores_html = ('<div class="grid">' + "".join(tarjeta(o, moneda, cache, origen_cod, True) for o in anteriores[:30])
                       + "</div>" if anteriores else
                       '<div class="empty">Todavía no hay ofertas anteriores.</div>')
    datos_js = json.dumps(hoy, ensure_ascii=False).replace("</", "<\\/")
    origen = esc(cfg.get("origen", "MVD"))

    pagina = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vuelos baratos desde Montevideo</title>
<style>{CSS}</style></head>
<body><div class="wrap">
<header><h1>✈️ Vuelos baratos desde Montevideo</h1>
<p>Las salidas desde Buenos Aires aparecen <b style="color:var(--ba)">en naranja</b>, con el costo aproximado de cruzar.</p>
<p>Actualizado: {esc(hora_montevideo(ofertas_doc.get("actualizado")))}</p></header>

<h2>Ofertas activas</h2>
{activas_html}

<h2>Precios de hoy</h2>
<div class="tools"><input id="q" type="search" placeholder="Buscar ciudad o país…">
<div class="seg"><button class="on" data-r="todo">Todos</button><button data-r="eu">Europa</button><button data-r="otros">Resto</button><button data-r="ba">Desde Buenos Aires</button></div>
<span id="cnt" class="muted"></span></div>
<div class="tbl"><table id="t"><thead><tr>
<th data-k="c">Ciudad</th><th data-k="p">País</th><th data-k="precio">Precio ({esc(moneda)})</th>
<th data-k="ida">Ida</th><th data-k="vuelta">Vuelta</th><th data-k="esc">Escalas</th><th data-k="aer">Aerolínea</th><th>Pasajes</th>
</tr></thead><tbody></tbody></table></div>

{comparacion}

<h2>Ofertas anteriores</h2>
{anteriores_html}

<footer>Precios ida y vuelta desde {origen}, en {esc(moneda)}, tomados de Google Flights. Pueden cambiar al reservar.
Una oferta es un precio al menos {int(cfg.get("descuento_minimo", 0.3) * 100)} % por debajo del habitual, o por debajo del rango típico de Google.</footer>
</div>
<script id="d" type="application/json">{datos_js}</script>
<script>{JS}</script>
</body></html>
"""
    os.makedirs(os.path.dirname(args.salida), exist_ok=True)
    with open(args.salida, "w", encoding="utf-8") as f:
        f.write(pagina)
    print(f"Página: {args.salida} ({len(ofertas)} ofertas activas, {len(hoy)} destinos hoy)")


if __name__ == "__main__":
    main()
