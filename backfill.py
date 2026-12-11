#!/usr/bin/env python3
"""Búsqueda hacia atrás: para los destinos europeos de europa.json consulta
Google Flights y guarda el historial de precios (~60 días) y su promedio en
datos/referencias_google.json (válido 30 días)."""
import argparse
import os
import sys
from datetime import date

from buscador import (CARPETA, DIAS_CACHE_HISTORIAL, Api, cargar_json, guardar_json,
                      leer_clave, referencia_google)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--max", type=int, default=45, help="máximo de consultas (por defecto 45)")
    ap.add_argument("--datos", default=os.path.join(CARPETA, "datos"))
    ap.add_argument("--origen-json", default=os.path.join(CARPETA, "europa.json"))
    args = ap.parse_args()

    cfg = cargar_json(os.path.join(CARPETA, "config.json"), None)
    os.makedirs(args.datos, exist_ok=True)
    hoy = date.today()
    ruta_cache = os.path.join(args.datos, "referencias_google.json")
    cache = cargar_json(ruta_cache, {})

    api = Api(leer_clave())
    origen = cargar_json(args.origen_json, None)
    if origen is None:
        # sin europa.json (p. ej. en GitHub): una consulta de exploración a Europa,
        # contada dentro del máximo
        b = next((b for b in cfg["busquedas"] if b.get("arrival_area_id")), None)
        params = {"engine": "google_travel_explore", "departure_id": cfg["origen"],
                  "currency": cfg["moneda"], "hl": cfg["idioma"]}
        if b:
            params["arrival_area_id"] = b["arrival_area_id"]
        origen = api.buscar(params)
        if origen.get("error"):
            print(f"Aviso: la exploración devolvió error: {origen['error']}")

    destinos = {}
    for d in origen.get("destinations", []):
        codigo = (d.get("destination_airport") or {}).get("code")
        if d.get("flight_price") is None or not codigo:
            continue
        if codigo not in destinos or d["flight_price"] < destinos[codigo]["precio"]:
            destinos[codigo] = {"codigo": codigo, "ciudad": d.get("name", ""),
                                "pais": d.get("country", ""), "precio": d["flight_price"],
                                "ida": d.get("start_date"), "vuelta": d.get("end_date")}
    pendientes = []
    for d in sorted(destinos.values(), key=lambda d: d["precio"]):
        ent = cache.get(d["codigo"])
        try:
            vigente = bool(ent and ent.get("promedio")) and \
                (hoy - date.fromisoformat(ent["fecha"])).days < DIAS_CACHE_HISTORIAL
        except (KeyError, ValueError):
            vigente = False
        if not vigente:
            pendientes.append(d)
    print(f"Destinos europeos con precio: {len(destinos)}; a consultar: {len(pendientes)}")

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
        if res or not (cache.get(d["codigo"]) or {}).get("habitual"):
            cache[d["codigo"]] = ent
        guardar_json(ruta_cache, cache)
        estado = (f"promedio {res['promedio']:.0f} ({res['n_puntos']} días)" if res and res.get("promedio")
                  else f"sin historial ({err or 'solo rango típico'})")
        print(f"  [{api.llamadas}] {d['codigo']} {d['ciudad']}: hoy {d['precio']}, {estado}", flush=True)
        if i == 0 and not (res and res.get("price_history")):
            print("La primera consulta no trajo price_history; me detengo.")
            sys.exit(2)
    print(f"Consultas usadas: {api.llamadas} (errores: {errores})")


if __name__ == "__main__":
    main()
