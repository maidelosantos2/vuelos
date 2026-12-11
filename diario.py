#!/usr/bin/env python3
"""Corrida diaria: buscador.py → pagina.py → aviso.py."""
import os
import subprocess
import sys

CARPETA = os.path.dirname(os.path.abspath(__file__))


def correr(script, *extra):
    print(f"\n=== {script} ===", flush=True)
    return subprocess.run([sys.executable, os.path.join(CARPETA, script), *extra],
                          cwd=CARPETA).returncode


def main():
    extra = sys.argv[1:]  # p. ej. --sin-api (solo para buscador)
    if correr("buscador.py", *extra) != 0:
        sys.exit("buscador.py falló; no se genera la página ni se envía aviso.")
    rc = correr("pagina.py")
    if "--sin-api" in extra or os.environ.get("AVISAR", "true").lower() == "false":
        print("\n(no se envía aviso en esta corrida)")
        sys.exit(rc)
    rc = correr("aviso.py") or rc
    sys.exit(rc)


if __name__ == "__main__":
    main()
