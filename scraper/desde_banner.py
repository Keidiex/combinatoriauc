"""Convierte el CSV de Banner (descargar_banner.js) al JSON que usa la app.

Uso:
    py scraper/desde_banner.py horario_2027-1.csv 2027-1

Las interrogaciones y exámenes se omiten: el CSV no trae sus fechas y, tratados
como bloques semanales, generarían topes falsos.
La escuela y los nombres con tildes se toman de semestres anteriores, si existen.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

INICIO_MODULO = {
    1: "0820", 2: "0940", 3: "1100", 4: "1220",
    5: "1450", 6: "1610", 7: "1730", 8: "1850", 9: "2010",
}
TIPOS = {
    "Cátedra": "CLAS", "Ayudantía": "AYU", "Laboratorio": "LAB", "Taller": "TAL",
    "Terreno": "TER", "Práctica": "PRA", "Tesis, proyecto o seminario": "TES",
    "Supervisada": "SUP", "Libre": "LIB",
}
EVALUACIONES = ("Interrogación", "Examen")

RE_BLOQUE = re.compile(
    r"^(?:(?P<dias>[LMWJVS](?:-[LMWJVS])*) )?(?:(?P<ini>\d{4})-(?P<fin>\d{4}) )?(?P<resto>.+)$"
)


def normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sin_tildes if not unicodedata.combining(c)).lower().strip()


def bloque(texto: str) -> dict | None:
    """'L-W 0940-1100 Cátedra 35 A-1' -> bloque de la app. None si es una evaluación."""
    m = RE_BLOQUE.match(texto)
    if not m:
        raise ValueError(f"bloque no entendido: {texto!r}")
    resto = m["resto"]
    if resto.startswith(EVALUACIONES):
        return None
    nombre = next((n for n in TIPOS if resto == n or resto.startswith(n + " ")), None)
    if not nombre:
        raise ValueError(f"tipo de bloque desconocido: {texto!r}")
    sala = resto[len(nombre):].strip()
    sala = "SIN SALA" if sala == "NNS SIN SALA" else sala

    modulos, raw = [], ":"
    if m["dias"] and m["ini"]:
        dias = m["dias"].split("-")
        numeros = [n for n, hora in INICIO_MODULO.items() if m["ini"] <= hora < m["fin"]]
        if not numeros:
            raise ValueError(f"hora fuera de los módulos: {texto!r}")
        modulos = [[d, n] for d in dias for n in numeros]
        raw = f"{'-'.join(dias)}:{','.join(map(str, numeros))}"
    return {"tipo": TIPOS[nombre], "modulos": modulos, "sala": sala, "raw": raw}


def profesores(texto: str) -> str:
    """'Middleton|Moreno, Jaime Andrés; ...' -> 'Middleton Jaime, ...'."""
    nombres = []
    for persona in filter(None, (p.strip() for p in texto.split(";"))):
        apellidos, _, pila = persona.partition(",")
        nombres.append(" ".join([apellidos.split("|")[0].strip(), *pila.split()[:1]]))
    return ", ".join(nombres)


def anteriores(semestre: str) -> dict:
    info = {}
    for ruta in sorted(DATA.glob("*.json")):
        if ruta.name.endswith(".meta.json") or ruta.stem >= semestre:
            continue
        for s in json.loads(ruta.read_text(encoding="utf-8")):
            info[s["sigla"]] = (s.get("nombre", ""), s.get("escuela"))
    return info


def convertir(ruta_csv: Path, semestre: str) -> list:
    previos = anteriores(semestre)
    secciones = []
    with open(ruta_csv, encoding="utf-8-sig", newline="") as f:
        for fila in csv.DictReader(f):
            nombre, escuela = fila["Nombre"], None
            if fila["Sigla"] in previos:
                viejo, escuela = previos[fila["Sigla"]]
                # Banner corta los nombres y les quita las tildes
                if normalizar(viejo).startswith(normalizar(nombre)):
                    nombre = viejo
            bloques = []
            for texto in filter(None, fila["Horario"].split(" | ")):
                b = bloque(texto)
                if b and b not in bloques:
                    bloques.append(b)
            secciones.append({
                "semestre": semestre,
                "nrc": fila["NRC"],
                "sigla": fila["Sigla"],
                "seccion": int(fila["Seccion"]),
                "nombre": nombre,
                "profesor": profesores(fila["Profesor"]),
                "campus": fila["Campus"],
                "escuela": escuela,
                "creditos": int(fila["Creditos"]),
                "vacantes": {"total": int(fila["Vacantes"]), "disponibles": int(fila["Disponibles"])},
                "bloques": bloques,
            })
    return sorted(secciones, key=lambda s: (s["sigla"], s["seccion"], s["nrc"]))


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    origen, semestre = Path(sys.argv[1]), sys.argv[2]
    secciones = convertir(origen, semestre)
    (DATA / f"{semestre}.json").write_text(
        json.dumps(secciones, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    momento = datetime.fromtimestamp(origen.stat().st_mtime).isoformat(timespec="minutes")
    meta = {
        "semestre": semestre,
        "secciones": len(secciones),
        "ramos": len({s["sigla"] for s in secciones}),
        "datos_mas_antiguos": momento,
        "datos_mas_recientes": momento,
    }
    (DATA / f"{semestre}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"{meta['secciones']} secciones de {meta['ramos']} ramos -> data/{semestre}.json")


if __name__ == "__main__":
    main()
