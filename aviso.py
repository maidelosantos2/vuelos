#!/usr/bin/env python3
"""Envía por Gmail un aviso cuando hay ofertas nuevas en datos/ofertas.json.

Credenciales: variables GMAIL_USER / GMAIL_APP_PASSWORD, o si no gmail.txt
(líneas correo=... y clave_app=...). Nunca se muestran.
"""
import argparse
import csv
import html
import os
import smtplib
import sys
from datetime import date
from email.message import EmailMessage

from buscador import CARPETA, cargar_json, contexto_ssl, google_url, skyscanner_url

EUROPA = {
    "Albania", "Alemania", "Andorra", "Austria", "Bélgica", "Bielorrusia",
    "Bosnia y Herzegovina", "Bulgaria", "Chipre", "Croacia", "Dinamarca",
    "Eslovaquia", "Eslovenia", "España", "Estonia", "Finlandia", "Francia",
    "Grecia", "Hungría", "Irlanda", "Islandia", "Italia", "Kosovo", "Letonia",
    "Lituania", "Luxemburgo", "Macedonia del Norte", "Malta", "Moldavia",
    "Mónaco", "Montenegro", "Noruega", "Países Bajos", "Polonia", "Portugal",
    "Reino Unido", "República Checa", "Chequia", "Rumania", "Rumanía",
    "Serbia", "Suecia", "Suiza", "Ucrania",
}


def leer_gmail_txt():
    ruta = os.path.join(CARPETA, "gmail.txt")
    datos = {}
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                if "=" in linea:
                    k, v = linea.split("=", 1)
                    datos[k.strip()] = v.strip()
    return datos


def destinatario(cfg):
    """DESTINATARIO (entorno) > config.json > gmail.txt (destinatario= o correo=)."""
    d = os.environ.get("DESTINATARIO", "").strip() or (cfg.get("destinatario") or "").strip()
    if not d:
        datos = leer_gmail_txt()
        d = datos.get("destinatario", "") or datos.get("correo", "")
    return d


def credenciales():
    usuario = os.environ.get("GMAIL_USER", "").strip()
    clave = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
    if not (usuario and clave):
        datos = leer_gmail_txt()
        usuario = usuario or datos.get("correo", "")
        clave = clave or datos.get("clave_app", "")
    return usuario, clave.replace(" ", "")


def enviar(destino, asunto, texto, cuerpo_html):
    """Devuelve None si se envió, o el motivo del error."""
    usuario, clave = credenciales()
    if not (usuario and clave):
        return "faltan credenciales (gmail.txt: correo= y clave_app=)"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = usuario, destino, asunto
    msg.set_content(texto)
    msg.add_alternative(cuerpo_html, subtype="html")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=contexto_ssl(), timeout=60) as s:
            s.login(usuario, clave)
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        return "Gmail rechazó el correo o la clave de aplicación"
    except Exception as e:
        return f"{type(e).__name__}"
    return None


def armar(titulo, items, url):
    """items: lista de (linea_principal, detalle, [(nombre, url), ...]) o con un
    4.º elemento opcional: etiqueta de otro origen (se muestra en naranja)."""
    texto = [titulo, ""]
    filas = []
    for item in items:
        principal, detalle, links = item[:3]
        etiqueta = item[3] if len(item) > 3 else ""
        links = [(n, u) for n, u in links if u]
        texto += ([f"• [{etiqueta.upper()}] {principal}"] if etiqueta else [f"• {principal}"]) + \
            [f"  {detalle}"] + [f"  {n}: {u}" for n, u in links] + [""]
        boton = " · ".join(f'<a href="{html.escape(u)}" style="color:#0b63ce">{n}</a>'
                           for n, u in links)
        if etiqueta:
            estilo = ("padding:10px 12px;border-bottom:1px solid #eee;background:#fff4e6;"
                      "border-left:4px solid #e8590c")
            chip = (f'<span style="background:#e8590c;color:#fff;font-size:12px;border-radius:4px;'
                    f'padding:2px 6px">{html.escape(etiqueta)}</span><br>')
        else:
            estilo, chip = "padding:10px 0;border-bottom:1px solid #eee", ""
        filas.append(f'<tr><td style="{estilo}">{chip}'
                     f'<b>{html.escape(principal)}</b><br>'
                     f'<span style="color:#555">{html.escape(detalle)}</span><br>{boton}</td></tr>')
    pie_txt = f"Ver todas las ofertas: {url}" if url else ""
    pie_html = (f'<p><a href="{html.escape(url)}" style="color:#0b63ce">Ver todas las ofertas</a></p>'
                if url else "")
    texto.append(pie_txt)
    cuerpo = (f'<div style="font-family:-apple-system,Helvetica,Arial,sans-serif;max-width:560px">'
              f'<h2 style="margin:0 0 8px">{html.escape(titulo)}</h2>'
              f'<table style="width:100%;border-collapse:collapse">{"".join(filas)}</table>'
              f'{pie_html}</div>')
    return "\n".join(texto).strip() + "\n", cuerpo


def europeos_mas_baratos(ruta_hist, n=3):
    if not os.path.exists(ruta_hist):
        return []
    with open(ruta_hist, encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    if not filas:
        return []
    ultima = max(r["fecha_consulta"] for r in filas)
    hoy = [r for r in filas if r["fecha_consulta"] == ultima and r["pais"] in EUROPA]
    hoy.sort(key=lambda r: float(r["precio"]))
    return hoy[:n]


def main():
    ap = argparse.ArgumentParser(description="Avisa por correo las ofertas nuevas.")
    ap.add_argument("--prueba", action="store_true", help="enviar un correo de prueba")
    ap.add_argument("--datos", default=os.path.join(CARPETA, "datos"))
    args = ap.parse_args()

    cfg = cargar_json(os.path.join(CARPETA, "config.json"), {})
    destino = destinatario(cfg)
    if not destino:
        sys.exit("Falta el destinatario (DESTINATARIO, config.json o gmail.txt)")
    url = cfg.get("url_pagina", "")
    moneda = cfg.get("moneda", "USD")

    if args.prueba:
        cache = cargar_json(os.path.join(args.datos, "referencias_google.json"), {})
        items = [(f"{r['ciudad']}, {r['pais']}: {r['precio']} {moneda}",
                  f"{r['ida']} → {r['vuelta']} · {r['aerolinea']}",
                  [("Google Flights", google_url(r["codigo"], r["ida"], r["vuelta"], r["link"], cache)),
                   ("Skyscanner", skyscanner_url(r["codigo"], r["ida"], r["vuelta"], cfg.get("origen", "MVD")))])
                 for r in europeos_mas_baratos(os.path.join(args.datos, "historial.csv"))]
        titulo = "✈️ Los avisos de vuelos baratos ya están configurados"
        texto, cuerpo = armar(titulo + ". Hoy, los 3 destinos más baratos de Europa:", items, url)
        err = enviar(destino, titulo, texto, cuerpo)
    else:
        ofertas = cargar_json(os.path.join(args.datos, "ofertas.json"), {}).get("ofertas", [])
        nuevas = [o for o in ofertas if o.get("nueva")]
        if not nuevas:
            print("Aviso: no hay ofertas nuevas, no se envía correo.")
            return
        items = []
        nuevas.sort(key=lambda o: bool(o.get("desde_buenos_aires")))
        for o in nuevas:
            escalas = "directo" if o["escalas"] == 0 else f"{o['escalas']} escala(s)"
            ba = bool(o.get("desde_buenos_aires"))
            detalle = f"{o['ida']} → {o['vuelta']} · {escalas} · {o['aerolinea']}"
            if ba and o.get("total_desde_mvd"):
                detalle += (f" · + cruce Montevideo–Buenos Aires ≈ {o['costo_cruce']} {moneda}"
                            f" = ≈ {o['total_desde_mvd']} {moneda} en total")
            items.append((f"{o['ciudad']}, {o['pais']}: {o['precio']} {moneda} "
                          f"(-{o['descuento_pct']}%)",
                          detalle,
                          [("Google Flights", o.get("link_google") or o.get("link")),
                           ("Skyscanner", o.get("link_skyscanner") or
                            skyscanner_url(o["codigo"], o["ida"], o["vuelta"], cfg.get("origen", "MVD")))],
                          "Sale desde Buenos Aires" if ba else ""))
        n = len(nuevas)
        n_ba = sum(1 for o in nuevas if o.get("desde_buenos_aires"))
        origen_txt = ("desde Montevideo" if n_ba == 0 else
                      "desde Buenos Aires" if n_ba == n else "desde Montevideo y Buenos Aires")
        titulo = (f"✈️ {n} vuelo{'s' if n > 1 else ''} nuevo{'s' if n > 1 else ''} "
                  f"en oferta {origen_txt}")
        texto, cuerpo = armar(titulo, items, url)
        err = enviar(destino, titulo, texto, cuerpo)

    print(f"Aviso: error al enviar ({err})" if err else f"Aviso: correo enviado a {destino}")
    if err:
        sys.exit(1)


if __name__ == "__main__":
    main()
