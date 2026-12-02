"""Descarga el HTML de resultados de buscacursos.

Dos modos, que se pueden combinar:

  Por sigla:    py scraper/descargar.py 2026-2 MAT1620 IIC2233
  Por unidad:   py scraper/descargar.py 2026-2 --unidad Matemáticas --unidad 4
                py scraper/descargar.py 2026-2 --todas-las-unidades

"Unidad" es el filtro "Escuela Curso" del formulario (campo cxml_unidad_academica). No hay que
confundirlo con "Escuela Estudiante" (cxml_escuela), que es del formulario de reserva de vacantes.
Puedes pasar el nombre (sin importar tildes ni mayúsculas) o el número (ver unidades.json).

Buenas prácticas (importante si algún día se conversa con la universidad):
  - Cada consulta se guarda en html/<semestre>/ y NO se repite si el archivo ya existe
    (usa --refrescar para forzarlo).
  - Pausa entre consultas y un User-Agent que dice quién eres y qué haces.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://buscacursos.uc.cl/"
USER_AGENT = "horarios-uc-prototipo (proyecto estudiantil, pocas consultas, con cache)"
PAUSA_SEGUNDOS = 3.0
UNIDADES = json.loads((Path(__file__).resolve().parent / "unidades.json").read_text(encoding="utf-8"))


def _norm(texto: str) -> str:
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.lower().split())


def resolver_unidad(texto: str) -> str:
    """'Matemáticas' / 'matematicas' / '6' -> '6'. Lanza ValueError con sugerencias si no existe."""
    texto = texto.strip()
    if texto in UNIDADES:
        return texto
    clave = _norm(texto)
    exactas = [i for i, n in UNIDADES.items() if _norm(n) == clave]
    if len(exactas) == 1:
        return exactas[0]
    parecidas = [f"{n} ({i})" for i, n in UNIDADES.items() if clave and clave in _norm(n)]
    pista = f" ¿Quisiste decir: {', '.join(parecidas)}?" if parecidas else " Mira unidades.json."
    raise ValueError(f"No encontré la unidad '{texto}'.{pista}")


def construir_url(semestre: str, sigla: str = "", unidad: str = "TODOS") -> str:
    # Mismos parámetros que genera el formulario de buscacursos.
    params = {
        "cxml_semestre": semestre,
        "cxml_sigla": sigla,
        "cxml_nrc": "",
        "cxml_nombre": "",
        "cxml_categoria": "TODOS",
        "cxml_area_fg": "TODOS",
        "cxml_formato_cur": "TODOS",
        "cxml_profesor": "",
        "cxml_campus": "TODOS",
        "cxml_unidad_academica": unidad,
        "cxml_horario_tipo_busqueda": "si_tenga",
        "cxml_horario_tipo_busqueda_actividad": "TODOS",
        "cxml_periodo": "TODOS",
        "cxml_escuela": "TODOS",
        "cxml_nivel": "TODOS",
    }
    return BASE + "?" + urllib.parse.urlencode(params)


def descargar(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8", errors="replace")


def trabajos(semestre: str, siglas, unidades) -> list:
    """Lista de (nombre de archivo, url, descripción) en el orden en que se van a pedir."""
    lista = []
    for sigla in (s.strip().upper() for s in siglas):
        lista.append((f"{sigla}.html", construir_url(semestre, sigla=sigla), sigla))
    for u in unidades:
        lista.append((f"unidad_{u}.html", construir_url(semestre, unidad=u), f"unidad {u} ({UNIDADES[u]})"))
    return lista


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("semestre", help="ej: 2026-2")
    ap.add_argument("siglas", nargs="*", help="ej: MAT1620 IIC2233")
    ap.add_argument("--unidad", action="append", default=[], metavar="NOMBRE_O_NUMERO",
                    help="descarga toda la oferta de una unidad (se puede repetir)")
    ap.add_argument("--todas-las-unidades", action="store_true",
                    help=f"descarga las {len(UNIDADES)} unidades (unos {int(len(UNIDADES) * PAUSA_SEGUNDOS / 60) + 1} minutos)")
    ap.add_argument("--salida", default="html", help="carpeta base (default: html)")
    ap.add_argument("--refrescar", action="store_true", help="volver a descargar aunque exista en cache")
    args = ap.parse_args()

    try:
        unidades = list(UNIDADES) if args.todas_las_unidades else [resolver_unidad(u) for u in args.unidad]
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    unidades = list(dict.fromkeys(unidades))  # sin repetidas, en orden
    if not args.siglas and not unidades:
        ap.error("indica al menos una sigla, --unidad o --todas-las-unidades")

    carpeta = Path(args.salida) / args.semestre
    carpeta.mkdir(parents=True, exist_ok=True)

    lista = trabajos(args.semestre, args.siglas, unidades)
    hubo_descarga = False
    errores = 0
    for i, (archivo, url, descripcion) in enumerate(lista, start=1):
        destino = carpeta / archivo
        etiqueta = f"[{i}/{len(lista)}] {descripcion}"
        if destino.exists() and not args.refrescar:
            print(f"{etiqueta}: ya existe, no se vuelve a pedir")
            continue

        if hubo_descarga:
            time.sleep(PAUSA_SEGUNDOS)
        try:
            html = descargar(url)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"{etiqueta}: ERROR {e}", file=sys.stderr)
            errores += 1
            continue
        hubo_descarga = True

        destino.write_text(html, encoding="utf-8")
        print(f"{etiqueta}: {len(html) / 1024:.0f} KB -> {destino}")

    if errores:
        print(f"\n{errores} consulta(s) fallaron. Vuelve a correr el mismo comando: lo ya descargado no se repite.")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
