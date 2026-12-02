"""Parsea todos los HTML de una carpeta y arma un único JSON por semestre.

Uso:
    py scraper/construir_json.py 2026-2
    py scraper/construir_json.py 2026-2 --resumen MAT1620 IIC2233

Lee html/<semestre>/*.html y escribe data/<semestre>.json. Acepta los dos tipos de archivo que
deja descargar.py:
  - <SIGLA>.html     solo se toman las secciones de esa sigla
  - unidad_<id>.html se toma todo lo que traiga (la oferta completa de esa unidad)
Si un NRC aparece en más de un archivo, gana el archivo más reciente.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from parser import parsear_archivo

UMBRAL_COMPACTO = 500  # sobre esta cantidad de secciones se guarda sin sangría (archivo mucho más liviano)


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).isoformat(timespec="minutes")


def _cargar_unidades() -> dict:
    try:
        return json.loads((Path(__file__).resolve().parent / "unidades.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


UNIDADES = _cargar_unidades()


def _nombre_archivo(stem: str) -> str:
    """'unidad_6' -> 'unidad_6 (Matemáticas)'; las siglas quedan igual."""
    if stem.startswith("unidad_"):
        nombre = UNIDADES.get(stem[len("unidad_"):])
        if nombre:
            return f"{stem} {nombre}" if nombre.startswith("(") else f"{stem} ({nombre})"
    return stem


def construir(semestre: str, carpeta_html: Path, carpeta_salida: Path, log=print) -> dict:
    carpeta = Path(carpeta_html) / semestre
    archivos = sorted(carpeta.glob("*.html"), key=lambda p: (p.stat().st_mtime, p.name))
    if not archivos:
        raise FileNotFoundError(f"No hay HTML en {carpeta}. Corre primero descargar.py")

    por_nrc: dict = {}
    vacios: list = []
    avisos: dict = {}        # texto -> None (diccionario para no repetir el mismo aviso de dos archivos)
    sin_horario: dict = {}   # "SIGLA NRC n" -> None: secciones con algún bloque sin horario asignado
    for archivo in archivos:
        res = parsear_archivo(archivo, semestre)
        es_unidad = archivo.stem.startswith("unidad_")
        if es_unidad:
            propias = res.secciones
        else:
            propias = [s for s in res.secciones if s["sigla"].upper() == archivo.stem.upper()]

        if not propias:
            motivo = (
                "sin resultados (¿unidad sin oferta este semestre o página de error?)"
                if es_unidad
                else "sin resultados (¿sigla mal escrita o sin oferta este semestre?)"
            )
            log(f"[vacío] {_nombre_archivo(archivo.stem)}: {motivo}")
            vacios.append(archivo.stem)
        else:
            ramos = len({s["sigla"] for s in propias})
            log(f"[ok] {_nombre_archivo(archivo.stem)}: {len(propias)} secciones, {ramos} ramos")
        avisos.update(dict.fromkeys(res.advertencias))
        sin_horario.update(dict.fromkeys(res.bloques_sin_horario))
        momento = archivo.stat().st_mtime
        for s in propias:
            por_nrc[s["nrc"]] = (s, momento)  # el archivo más reciente pisa al anterior

    secciones = sorted((v[0] for v in por_nrc.values()), key=lambda s: (s["sigla"], s["seccion"] or 0, s["nrc"]))
    destino = Path(carpeta_salida) / f"{semestre}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)

    # Cuándo se consultó buscacursos (según la fecha de cada HTML descargado). La app lo muestra
    # porque los cupos cambian en vivo y el usuario debe saber qué tan viejos son.
    momentos = [v[1] for v in por_nrc.values()]
    meta = {
        "semestre": semestre,
        "secciones": len(secciones),
        "ramos": len({s["sigla"] for s in secciones}),
        "datos_mas_antiguos": _iso(min(momentos)) if momentos else None,
        "datos_mas_recientes": _iso(max(momentos)) if momentos else None,
    }
    (Path(carpeta_salida) / f"{semestre}.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    compacto = len(secciones) > UMBRAL_COMPACTO
    destino.write_text(
        json.dumps(
            secciones, ensure_ascii=False,
            indent=None if compacto else 2,
            separators=(",", ":") if compacto else None,
        ),
        encoding="utf-8",
    )
    return {
        "secciones": secciones, "vacios": vacios, "avisos": list(avisos),
        "sin_horario": list(sin_horario),
        "destino": destino, "compacto": compacto, "meta": meta,
    }


def agrupar_avisos(avisos) -> list:
    """Agrupa avisos iguales salvo por la sección: [(cantidad, mensaje, ejemplo)], los más comunes primero.

    'TEO515 NRC 24420: horario no entendido 'X' (CLAS)' -> mensaje "horario no entendido 'X' (CLAS)".
    """
    cuenta: Counter = Counter()
    ejemplo: dict = {}
    for aviso in avisos:
        contexto, separador, mensaje = aviso.partition(": ")
        if not separador:
            contexto, mensaje = "", aviso
        cuenta[mensaje] += 1
        ejemplo.setdefault(mensaje, contexto)
    return [(n, m, ejemplo[m]) for m, n in cuenta.most_common()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("semestre", help="ej: 2026-2")
    ap.add_argument("--html", default="html", help="carpeta base de HTML (default: html)")
    ap.add_argument("--salida", default="data", help="carpeta de salida (default: data)")
    ap.add_argument("--resumen", nargs="*", metavar="SIGLA",
                    help="al final, muestra cuántas secciones quedaron de estas siglas (para comprobar la descarga)")
    args = ap.parse_args()

    try:
        r = construir(args.semestre, Path(args.html), Path(args.salida))
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1

    secciones = r["secciones"]
    siglas = {s["sigla"] for s in secciones}

    print("\n" + "=" * 70)
    print(
        f"{len(secciones)} secciones de {len(siglas)} ramos -> {r['destino']} "
        f"({r['destino'].stat().st_size / 1024:.0f} KB{', compacto' if r['compacto'] else ''})"
    )
    if r["vacios"]:
        print(f"\nArchivos sin resultados ({len(r['vacios'])}): " + ", ".join(_nombre_archivo(v) for v in r["vacios"]))
    if r["sin_horario"]:
        print(
            f"\n{len(r['sin_horario'])} secciones tienen algún bloque sin horario asignado en buscacursos "
            "(horario vacío). Se guardan igual y nunca generan topes: no es un error."
        )
    if r["avisos"]:
        grupos = agrupar_avisos(r["avisos"])
        print(f"\nAVISOS ({len(r['avisos'])} en total, {len(grupos)} tipos distintos), los más comunes primero:")
        for n, mensaje, ejemplo in grupos[:15]:
            print(f"  {n:>5} x {mensaje}" + (f"   (ej. {ejemplo})" if ejemplo else ""))
        if len(grupos) > 15:
            print(f"  ... y {len(grupos) - 15} tipos más")
    else:
        print("\nSin avisos.")
    if args.resumen:
        cuenta = Counter(s["sigla"] for s in secciones)
        for sigla in (x.upper() for x in args.resumen):
            print(f"  {sigla}: {cuenta.get(sigla, 0)} secciones")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
