# Vuelos baratos desde Montevideo

`buscador.py` consulta Google Travel Explore (vía SerpApi) desde MVD hacia Europa y hacia cualquier destino, guarda los precios en un historial y marca las **ofertas**:

- **Con historial** (al menos 5 días de datos en los últimos 60): precio habitual = mediana de los precios mínimos diarios; es oferta si el precio de hoy está al menos un 30 % por debajo.
- **Sin historial suficiente**: se consulta el rango de precio típico de Google Flights para los destinos más baratos (2 de Europa y 1 de cualquier destino por corrida; cada ruta se vuelve a consultar como mucho una vez cada 7 días). Es oferta si el precio está por debajo del extremo bajo de ese rango (lo que Google llama "precio bajo"). El habitual que se muestra es el punto medio del rango.
- Solo usa Python 3 estándar (no hay que instalar nada).

## Cómo correrlo

```bash
python3 buscador.py
```

La clave de SerpApi se lee de la variable `SERPAPI_KEY` o, si no está, del archivo `serpapi.txt`.

Opciones:
- `--sin-api`: usa `europa.json` y `cualquier-destino.json` guardados en la carpeta, sin gastar consultas.
- `--datos CARPETA`: usa otra carpeta de datos (para pruebas).

Cada corrida usa 2 consultas de búsqueda y hasta 3 de Google Flights.

Cada oferta en `ofertas.json` incluye `fuente` (`historial` o `google`), `habitual` y, si viene de Google, `rango_tipico` [bajo, alto].

## Archivos generados (`datos/`)

- `historial.csv`: una fila por destino y por corrida.
- `ofertas.json`: ofertas vigentes, ordenadas por descuento. `nueva` = apareció hoy o bajó de precio.
- `referencias_google.json`: precios típicos obtenidos de Google Flights (caché).

## config.json

| Campo | Qué es |
|---|---|
| `origen` | Aeropuerto de salida (MVD) |
| `moneda`, `idioma` | Moneda de los precios e idioma de los resultados |
| `busquedas` | Lista de búsquedas; `arrival_area_id` limita la región (`/m/02j9z` = Europa), sin él = cualquier destino |
| `descuento_minimo` | Descuento mínimo sobre el habitual del historial para considerar oferta (0.30 = 30 %) |
| `minimo_observaciones` | Días de historial necesarios para confiar en la mediana |
| `dias_historial` | Ventana de historial en días |
| `verificaciones_por_busqueda` | Consultas a Google Flights por corrida, por búsqueda (los más baratos de cada una sin historial ni caché) |

## Corrida diaria, página y avisos

```bash
python3 diario.py
```

Corre en orden:
1. `buscador.py`: busca precios y detecta ofertas (registra las nuevas en `datos/ofertas_historial.json`).
2. `pagina.py`: genera `docs/index.html`, una página sin dependencias externas con las ofertas activas, los precios de hoy (tabla ordenable y filtrable, Europa / resto) y las ofertas anteriores.
3. `aviso.py`: si hay ofertas nuevas, manda un correo a `destinatario` por Gmail. Si no hay, no manda nada.

`python3 aviso.py --prueba` manda un correo de prueba con los 3 destinos más baratos de Europa de hoy.

Credenciales de Gmail: variables `GMAIL_USER` y `GMAIL_APP_PASSWORD`, o el archivo `gmail.txt` con las líneas `correo=` y `clave_app=` (una contraseña de aplicación de Google, no la contraseña normal).

Destinatario de los avisos: variable `DESTINATARIO`, o `destinatario` en `config.json`, o la línea `destinatario=` de `gmail.txt` (si no, el mismo `correo=`). Campos extra de `config.json`: `destinatario` (correo que recibe los avisos) y `url_pagina` (dirección pública de la página; si está vacío, el correo no incluye el enlace).

## Búsqueda hacia atrás (promedio de ~60 días)

```bash
python3 backfill.py --max 45
```

Para cada destino europeo de `europa.json` consulta Google Flights (1 consulta por destino) y guarda en `datos/referencias_google.json` el historial de precios de los últimos ~60 días para esas fechas: promedio, mínimo, máximo y cantidad de días. Vale 30 días.

Mientras un destino no tenga 5 días de historial propio, si tiene ese promedio se usa como precio habitual: es oferta si está al menos un 30 % (`descuento_minimo`) por debajo del promedio. Si solo hay rango típico de Google, vale la regla del rango. Con 5 días de historial propio, manda el historial propio.

La página muestra una tabla "Precio de hoy vs. promedio" y cada destino tiene enlaces a Google Flights y Skyscanner (también en los correos).

## Salidas desde Buenos Aires

La búsqueda "Europa desde Buenos Aires" (`origen: "EZE,AEP"`) se hace cada 3 días (`cada_dias` en `config.json`). Esas rutas se guardan como `EZE-CODIGO`, aparecen en naranja en la página y el mail, y muestran el total estimado sumando el vuelo Montevideo–Aeroparque del día (`aeropuerto_cruce`). Los días que no se revisa, sus ofertas anteriores se mantienen sin volver a avisar.
