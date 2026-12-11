#!/usr/bin/env python3
"""Buscador diario de ofertas de vuelos desde Montevideo (SerpApi / Google Travel).

Solo usa la biblioteca estándar de Python 3.
"""
import argparse
import csv
import json
import os
import ssl
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

CARPETA = os.path.dirname(os.path.abspath(__file__))
API_URL = "https://serpapi.com/search"
CAMPOS = ["fecha_consulta", "codigo", "ciudad", "pais", "precio", "ida",
          "vuelta", "escalas", "aerolinea", "link"]
ARCHIVOS_SIN_API = {"Europa": "europa.json", "Cualquier destino": "cualquier-destino.json"}
DIAS_CACHE_GOOGLE = 7
DIAS_CACHE_HISTORIAL = 30


def contexto_ssl():
    """Contexto HTTPS; si Python no trae certificados (instalador de python.org
    en macOS), usa los del sistema."""
    ctx = ssl.create_default_context()
    rutas = ssl.get_default_verify_paths()
    if not (rutas.cafile or (rutas.openssl_cafile and os.path.exists(rutas.openssl_cafile))):
        for cand in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
            if os.path.exists(cand):
                ctx.load_verify_locations(cafile=cand)
                break
    return ctx


def leer_clave():
    clave = os.environ.get("SERPAPI_KEY", "").strip()
    if clave:
        return clave
    ruta = os.path.join(CARPETA, "serpapi.txt")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            clave = f.read().strip()
    if not clave:
        sys.exit("Falta la clave de SerpApi (variable SERPAPI_KEY o archivo serpapi.txt).")
    return clave


class Api:
    def __init__(self, clave):
        self.clave = clave
        self.llamadas = 0
        self.ctx = contexto_ssl()

    def buscar(self, params):
        params = dict(params, api_key=self.clave)
        url = API_URL + "?" + urllib.parse.urlencode(params)
        self.llamadas += 1
        try:
            with urllib.request.urlopen(url, timeout=90, context=self.ctx) as r:
                datos = json.load(r)
        except urllib.error.HTTPError as e:
            try:
                datos = json.load(e)
            except Exception:
                datos = {"error": f"HTTP {e.code}"}
        except Exception as e:  # red, timeout, etc. (sin mostrar la URL con la clave)
            motivo = getattr(e, "reason", e)
            datos = {"error": f"{type(e).__name__}: {type(motivo).__name__}"}
        return datos


def cargar_json(ruta, defecto):
    if os.path.exists(ruta):
        try:
            with open(ruta, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            pass
    return defecto


def guardar_json(ruta, datos):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta)


def clave_de(cfg, origen, codigo):
    """Identificador de la ruta: el código del aeropuerto para salidas desde el
    origen principal, y "ORIGEN-CODIGO" para otros orígenes (p. ej. Buenos Aires)."""
    return codigo if origen == cfg["origen"] else f"{origen.split(',')[0]}-{codigo}"


def prefijo_origen(cfg, origen):
    return "" if origen == cfg["origen"] else origen.split(",")[0] + "-"


def toca_hoy(cfg, b, historial, hoy):
    """Las búsquedas con "cada_dias" (p. ej. Buenos Aires) solo se hacen si pasaron
    al menos esos días desde la última vez que hay datos de ese origen."""
    cada = int(b.get("cada_dias", 1) or 1)
    if cada <= 1:
        return True
    pref = prefijo_origen(cfg, b.get("origen", cfg["origen"]))
    fechas = [f["fecha_consulta"] for f in historial if f.get("codigo", "").startswith(pref)] if pref else []
    if not fechas:
        return True
    try:
        return (hoy - date.fromisoformat(max(fechas))).days >= cada
    except ValueError:
        return True


def obtener_destinos(cfg, api, sin_api, omitir=()):
    """Devuelve dict clave -> destino (el más barato por origen y aeropuerto)."""
    mejores = {}
    for b in cfg["busquedas"]:
        origen = b.get("origen", cfg["origen"])
        if b["nombre"] in omitir:
            print(f"  '{b['nombre']}': no toca hoy (cada {b.get('cada_dias')} días)")
            continue
        if sin_api and origen != cfg["origen"]:
            continue
        if sin_api:
            archivo = ARCHIVOS_SIN_API.get(b["nombre"])
            datos = cargar_json(os.path.join(CARPETA, archivo), {}) if archivo else {}
        else:
            params = {"engine": "google_travel_explore", "departure_id": origen,
                      "currency": cfg["moneda"], "hl": cfg["idioma"]}
            if b.get("arrival_area_id"):
                params["arrival_area_id"] = b["arrival_area_id"]
            datos = api.buscar(params)
        if datos.get("error"):
            print(f"  Aviso: búsqueda '{b['nombre']}' devolvió error: {datos['error']}")
        for d in datos.get("destinations", []):
            precio = d.get("flight_price")
            codigo = (d.get("destination_airport") or {}).get("code")
            if precio is None or not codigo:
                continue
            clave = clave_de(cfg, origen, codigo)
            busquedas = mejores.get(clave, {}).get("busquedas", set()) | {b["nombre"]}
            if clave not in mejores or precio < mejores[clave]["precio"]:
                mejores[clave] = {
                    "clave": clave,
                    "origen": origen,
                    "codigo": codigo,
                    "ciudad": d.get("name", ""),
                    "pais": d.get("country", ""),
                    "precio": precio,
                    "ida": d.get("start_date", ""),
                    "vuelta": d.get("end_date", ""),
                    "escalas": d.get("number_of_stops"),
                    "aerolinea": d.get("airline", ""),
                    "link": d.get("link", ""),
                }
            mejores[clave]["busquedas"] = busquedas
    return mejores


def leer_historial(ruta):
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def agregar_historial(ruta, destinos, hoy):
    nuevo = not os.path.exists(ruta)
    with open(ruta, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if nuevo:
            w.writeheader()
        for d in destinos.values():
            fila = {k: d[k] for k in CAMPOS[1:]}
            fila["codigo"] = d["clave"]
            w.writerow({"fecha_consulta": hoy.isoformat(), **fila})


def habituales_por_historial(filas, hoy, dias, minimo):
    """codigo -> mediana de los mínimos diarios (días previos a hoy)."""
    desde = hoy - timedelta(days=dias)
    minimos = {}  # codigo -> {fecha: min}
    for f in filas:
        try:
            fecha = date.fromisoformat(f["fecha_consulta"])
            precio = float(f["precio"])
        except (KeyError, ValueError, TypeError):
            continue
        if not (desde <= fecha < hoy):
            continue
        dias_cod = minimos.setdefault(f["codigo"], {})
        if fecha not in dias_cod or precio < dias_cod[fecha]:
            dias_cod[fecha] = precio
    return {c: statistics.median(v.values()) for c, v in minimos.items() if len(v) >= minimo}


def referencia_google(cfg, api, d):
    params = {"engine": "google_flights", "departure_id": d.get("origen", cfg["origen"]),
              "arrival_id": d["codigo"], "outbound_date": d["ida"],
              "return_date": d["vuelta"], "currency": cfg["moneda"],
              "hl": cfg["idioma"], "type": "1"}
    datos = api.buscar(params)
    if datos.get("error"):
        return None, datos["error"]
    return analizar_insights(datos, d.get("precio"))


def analizar_insights(datos, precio_explore=None):
    """Extrae rango típico e historial de precios (~60 días) de una respuesta
    de google_flights. Devuelve (entrada, error)."""
    pi = datos.get("price_insights") or {}
    rango = pi.get("typical_price_range")
    if not (isinstance(rango, list) and len(rango) == 2 and all(isinstance(x, (int, float)) for x in rango)):
        rango = None
    hist = [p for p in (pi.get("price_history") or [])
            if isinstance(p, list) and len(p) == 2 and isinstance(p[1], (int, float))]
    if not rango and not hist:
        return None, "sin price_insights"
    ent = {"rango": rango, "habitual": (rango[0] + rango[1]) / 2 if rango else None,
           "precio_hoy": pi.get("lowest_price") or precio_explore,
           "google_flights_url": (datos.get("search_metadata") or {}).get("google_flights_url")}
    if hist:
        precios = [p[1] for p in hist]
        ent.update({
            "fuente": "google_historial",
            "price_history": hist,
            "promedio": round(statistics.mean(precios), 2),
            "minimo": min(precios), "maximo": max(precios), "n_puntos": len(precios),
            "desde": datetime.fromtimestamp(hist[0][0]).date().isoformat(),
            "hasta": datetime.fromtimestamp(hist[-1][0]).date().isoformat(),
        })
        ent["habitual"] = ent["promedio"]
    return ent, None


def skyscanner_url(codigo, ida, vuelta, origen="MVD"):
    try:
        i = date.fromisoformat(ida).strftime("%y%m%d")
        v = date.fromisoformat(vuelta).strftime("%y%m%d")
    except (TypeError, ValueError):
        return ""
    return (f"https://www.skyscanner.com.uy/transporte/vuelos/{origen.lower()}/{codigo.lower()}/"
            f"{i}/{v}/?adultsv2=1&cabinclass=economy&rtn=1")


def google_url(codigo, ida, vuelta, link_explore, cache):
    """URL de Google Flights para esa ruta y fechas si la tenemos; si no, la de Explore."""
    ent = (cache or {}).get(codigo) or {}
    if ent.get("google_flights_url") and ent.get("ida") == ida and ent.get("vuelta") == vuelta:
        return ent["google_flights_url"]
    return link_explore or ""


def es_oferta(precio, ref, descuento_minimo):
    """ref: {"habitual", "fuente", "rango"}. Para referencias de Google, es oferta
    si el precio está por debajo del extremo bajo del rango típico (criterio de
    "precio bajo" de Google). Para historial, si está descuento_minimo por debajo."""
    if ref["fuente"] == "google_historial":
        return ref["habitual"] > 0 and precio <= ref["habitual"] * (1 - descuento_minimo)
    if ref["fuente"] == "google":
        rango = ref.get("rango")
        return bool(rango) and precio < rango[0]
    return ref["habitual"] > 0 and precio <= ref["habitual"] * (1 - descuento_minimo)


def main():
    ap = argparse.ArgumentParser(description="Busca vuelos baratos destacados.")
    ap.add_argument("--sin-api", action="store_true",
                    help="usar europa.json y cualquier-destino.json en lugar de la API")
    ap.add_argument("--datos", default=os.path.join(CARPETA, "datos"),
                    help="carpeta de datos (por defecto ./datos)")
    args = ap.parse_args()

    cfg = cargar_json(os.path.join(CARPETA, "config.json"), None)
    if not cfg:
        sys.exit("No se pudo leer config.json")
    os.makedirs(args.datos, exist_ok=True)
    hoy = date.today()
    api = None if args.sin_api else Api(leer_clave())

    ruta_hist = os.path.join(args.datos, "historial.csv")
    historial = leer_historial(ruta_hist)
    omitidas = [b for b in cfg["busquedas"] if not toca_hoy(cfg, b, historial, hoy)]
    destinos = obtener_destinos(cfg, api, args.sin_api, {b["nombre"] for b in omitidas})
    # prefijos de origen que hoy no se revisaron: sus ofertas previas se mantienen
    prefijos_omitidos = {prefijo_origen(cfg, b.get("origen", cfg["origen"])) for b in omitidas} - {""}
    agregar_historial(ruta_hist, destinos, hoy)

    habituales = habituales_por_historial(historial, hoy, cfg["dias_historial"],
                                          cfg["minimo_observaciones"])
    referencia = {c: {"habitual": v, "fuente": "historial", "rango": None}
                  for c, v in habituales.items()}

    # Referencias de Google Flights para destinos sin historial suficiente
    ruta_cache = os.path.join(args.datos, "referencias_google.json")
    cache = cargar_json(ruta_cache, {})
    verificadas = []

    def ref_google(ent):
        if ent.get("promedio"):
            return {"habitual": ent["promedio"], "fuente": "google_historial",
                    "rango": ent.get("rango"), "promedio": ent["promedio"]}
        return {"habitual": ent["habitual"], "fuente": "google", "rango": ent.get("rango")}

    # 1) aplicar referencias vigentes de la caché
    sin_ref = []
    for c, d in destinos.items():
        if c in referencia:
            continue
        ent = cache.get(c)
        try:
            dias_cache = DIAS_CACHE_HISTORIAL if (ent or {}).get("promedio") else DIAS_CACHE_GOOGLE
            vigente = bool(ent) and (hoy - date.fromisoformat(ent["fecha"])).days < dias_cache
        except (KeyError, ValueError):
            vigente = False
        if vigente:
            if ent.get("habitual") is not None:
                referencia[c] = ref_google(ent)
        else:
            sin_ref.append(d)
    sin_ref.sort(key=lambda d: d["precio"])

    # 2) consultar Google Flights: los más baratos de cada búsqueda
    if not args.sin_api:
        cupos = cfg.get("verificaciones_por_busqueda", {})
        hechos = set()
        for b in cfg["busquedas"]:
            n = cupos.get(b["nombre"], 0)
            for d in sin_ref:
                if n <= 0:
                    break
                c = d["clave"]
                if c in hechos or b["nombre"] not in d["busquedas"]:
                    continue
                n -= 1
                hechos.add(c)
                res, err = referencia_google(cfg, api, d)
                ent = {"fecha": hoy.isoformat(), "fecha_consulta": hoy.isoformat(),
                       "ida": d["ida"], "vuelta": d["vuelta"]}
                if res:
                    ent.update(res)
                    referencia[c] = ref_google(ent)
                else:
                    ent.update({"habitual": None, "error": err})
                cache[c] = ent
                verificadas.append((d, ent))
    if not args.sin_api:
        guardar_json(ruta_cache, cache)

    # Ofertas
    ruta_ofertas = os.path.join(args.datos, "ofertas.json")
    previas = {o.get("clave", o["codigo"]): o for o in cargar_json(ruta_ofertas, {}).get("ofertas", [])}
    cruce = destinos.get(cfg.get("aeropuerto_cruce", "AEP"))
    costo_cruce = cruce["precio"] if cruce else None
    ofertas = []
    for c, d in destinos.items():
        if c not in referencia:
            continue
        ref = referencia[c]
        if not es_oferta(d["precio"], ref, cfg["descuento_minimo"]):
            continue
        habitual = ref["habitual"]
        prev = previas.get(c)
        otro_origen = d["origen"] != cfg["origen"]
        ofertas.append({
            "clave": c, "codigo": d["codigo"], "ciudad": d["ciudad"], "pais": d["pais"],
            "origen": d["origen"].split(",")[0], "desde_buenos_aires": otro_origen,
            "costo_cruce": costo_cruce if otro_origen else None,
            "total_desde_mvd": (d["precio"] + costo_cruce) if (otro_origen and costo_cruce) else None,
            "precio": d["precio"], "habitual": round(habitual, 2), "fuente": ref["fuente"],
            "rango_tipico": ref["rango"], "promedio": ref.get("promedio"),
            "descuento_pct": round((1 - d["precio"] / habitual) * 100, 1),
            "ida": d["ida"], "vuelta": d["vuelta"], "escalas": d["escalas"],
            "aerolinea": d["aerolinea"], "link": d["link"],
            "link_google": google_url(c, d["ida"], d["vuelta"], d["link"], cache),
            "link_skyscanner": skyscanner_url(d["codigo"], d["ida"], d["vuelta"],
                                              d["origen"].split(",")[0]),
            "detectada": prev["detectada"] if prev else hoy.isoformat(),
            "nueva": prev is None or d["precio"] < prev["precio"],
        })
    for c, o in previas.items():
        if any(c.startswith(p) for p in prefijos_omitidos) and c not in destinos:
            ofertas.append({**o, "nueva": False})
    ofertas.sort(key=lambda o: o["descuento_pct"], reverse=True)
    guardar_json(ruta_ofertas, {"actualizado": datetime.now().isoformat(timespec="seconds"),
                                "ofertas": ofertas})

    # Registro de ofertas detectadas por primera vez
    primeras = [o for o in ofertas if o["clave"] not in previas]
    if primeras:
        ruta_reg = os.path.join(args.datos, "ofertas_historial.json")
        registro = cargar_json(ruta_reg, [])
        registro.extend({k: v for k, v in o.items() if k != "nueva"} for o in primeras)
        guardar_json(ruta_reg, registro)

    # Resumen
    print(f"Destinos vistos: {len(destinos)}")
    print(f"Llamadas a la API: {api.llamadas if api else 0}")
    print(f"Con precio habitual: {len(referencia)} "
          f"({sum(1 for v in referencia.values() if v['fuente'] == 'historial')} por historial, "
          f"{sum(1 for v in referencia.values() if v['fuente'].startswith('google'))} por Google)")
    for d, ent in verificadas:
        if ent.get("habitual") is not None:
            print(f"  Google {d['clave']} ({d['ciudad']}): rango típico {ent['rango']}, "
                  f"promedio {ent.get('promedio')} -> habitual {ent['habitual']:.0f}, hoy {d['precio']}")
        else:
            print(f"  Google {d['clave']} ({d['ciudad']}): sin referencia ({ent.get('error')})")
    print(f"Ofertas encontradas: {len(ofertas)} (nuevas: {sum(o['nueva'] for o in ofertas)})")
    for o in ofertas:
        print(f"  {'[NUEVA] ' if o['nueva'] else ''}{o['ciudad']} ({o['codigo']}): "
              f"{o['precio']} {cfg['moneda']} vs {o['habitual']:.0f} habitual "
              f"(-{o['descuento_pct']}%) {o['ida']}→{o['vuelta']}")

if __name__ == "__main__":
    main()
