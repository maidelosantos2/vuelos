#!/usr/bin/env python3
"""Búsqueda hacia atrás: para los destinos europeos (o todos, con --todos) consulta
Google Flights y guarda el historial de precios (~60 días) y su promedio en
datos/referencias_google.json (válido 30 días)."""
import argparse
import os
import sys
from datetime import date

from buscador import (CARPETA, DIAS_CACHE_HISTORIAL, Api, cargar_json, guardar_json,
                      leer_clave, referencia_google, clave_de)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--max", type=int, default=45, help="máximo de consultas (por defecto 45)")
    ap.add_argument("--datos", default=os.path.join(CARPETA, "datos"))
    ap.add_argument("--todos", action="store_true",
                    help="todos los destinos (Europa primero), no solo Europa")
    ap.add_argument("--solo", default="",
                    help="consultar solo estas rutas (claves separadas por coma, p. ej. LIS,EZE-MAD)")
    ap.add_argument("--origen-json", default=os.path.join(CARPETA, "europa.json"))
    args = ap.parse_args()

    cfg = cargar_json(os.path.join(CARPETA, "config.json"), None)
    os.makedirs(args.datos, exist_ok=True)
    hoy = date.today()
    ruta_cache = os.path.join(args.datos, "referencias_google.json")
    cache = cargar_json(ruta_cache, {})

    api = Api(leer_clave())
    resultados = []  # (es_europa, origen, respuesta)
    origen = None if args.todos else cargar_json(args.origen_json, None)
    if origen is not None:
        resultados.append((True, cfg["origen"], origen))
    else:
        # sin europa.json (p. ej. en GitHub) o con --todos: una consulta de
        # exploración por búsqueda, contadas dentro del máximo
        busquedas = cfg["busquedas"] if args.todos else \
            [b for b in cfg["busquedas"] if b.get("arrival_area_id")][:1]
        for b in busquedas:
            org = b.get("origen", cfg["origen"])
            params = {"engine": "google_travel_explore", "departure_id": org,
                      "currency": cfg["moneda"], "hl": cfg["idioma"]}
            if b.get("arrival_area_id"):
                params["arrival_area_id"] = b["arrival_area_id"]
            r = api.buscar(params)
            if r.get("error"):
                print(f"Aviso: la exploración '{b.get('nombre')}' devolvió error: {r['error']}")
            resultados.append((bool(b.get("arrival_area_id")), org, r))

    destinos = {}
    for es_europa, org, r in resultados:
        for d in r.get("destinations", []):
            codigo = (d.get("destination_airport") or {}).get("code")
            if d.get("flight_price") is None or not codigo:
                continue
            clave = clave_de(cfg, org, codigo)
            previo = destinos.get(clave)
            if previo is None or d["flight_price"] < previo["precio"]:
                destinos[clave] = {"clave": clave, "origen": org, "codigo": codigo, "ciudad": d.get("name", ""),
                                    "pais": d.get("country", ""), "precio": d["flight_price"],
                                    "ida": d.get("start_date"), "vuelta": d.get("end_date"),
                                    "europa": es_europa or bool(previo and previo["europa"])}
            elif es_europa:
                previo["europa"] = True
    pendientes = []
    for d in sorted(destinos.values(), key=lambda d: (not d["europa"], d["precio"])):
        ent = cache.get(d["clave"])
        try:
            vigente = bool(ent and ent.get("promedio")) and \
                (hoy - date.fromisoformat(ent["fecha"])).days < DIAS_CACHE_HISTORIAL
        except (KeyError, ValueError):
            vigente = False
        solo = {x.strip() for x in args.solo.split(",") if x.strip()}
        if not vigente and (not solo or d["clave"] in solo):
            pendientes.append(d)
    print(f"Destinos con precio: {len(destinos)} (Europa: {sum(d['europa'] for d in destinos.values())}); a consultar: {len(pendientes)}")

    errores = 0
    for i, d in enumerate(pendientes):
        if api.llamadas >= args.max:
            print(f"Se alcanzó el máximo de {args.max} consultas.")
            break
        res, err = referencia_google(cfg, api, d)
        ent = {"fecha": hoy.isoformat(), "fecha_consulta": hoy.isoformat(),
               "ida": d["ida"], "vuelta": d["vuelta"], "ciudad": d["ciudad"],
               "pais": d["pais"], "precio_explore": d["precio"]}
        if res:
            ent.update(res)
            ent["typical_price_range"] = res.get("rango")
        else:
            ent.update({"habitual": None, "error": err})
            errores += 1
        # no pisar una referencia buena con un error
        if res or not (cache.get(d["clave"]) or {}).get("habitual"):
            cache[d["clave"]] = ent
        guardar_json(ruta_cache, cache)
        estado = (f"promedio {res['promedio']:.0f} ({res['n_puntos']} días)" if res and res.get("promedio")
                  else f"sin historial ({err or 'solo rango típico'})")
        print(f"  [{api.llamadas}] {d['clave']} {d['ciudad']}: hoy {d['precio']}, {estado}", flush=True)
        if i == 0 and api.llamadas <= 4 and not (res and res.get("price_history")):
            print("La primera consulta no trajo price_history; me detengo.")
            sys.exit(2)
    print(f"Consultas usadas: {api.llamadas} (errores: {errores})")


if __name__ == "__main__":
    main()
