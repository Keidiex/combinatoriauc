"""Parser del HTML de resultados de buscacursos.uc.cl.

Convierte la tabla de resultados en una lista de secciones (dicts) lista para
guardar como JSON. No hace requests: recibe el HTML ya descargado, así se puede
probar offline y el scraping queda separado del parseo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup

# Columnas de la fila de resultados (posición de cada <td> directo del <tr>)
COL_NRC = 0
COL_SIGLA = 1
COL_RETIRO = 2
COL_INGLES = 3
COL_SECCION = 4
COL_APROB_ESPECIAL = 5
COL_AREA_FG = 6
COL_FORMATO = 7
COL_CATEGORIA = 8
COL_NOMBRE = 9
COL_PROFESOR = 10
COL_CAMPUS = 11
COL_CREDITOS = 12
COL_VAC_TOTAL = 13
COL_VAC_DISPONIBLES = 14
COL_HORARIO = 16

DIAS_VALIDOS = set("LMWJVS")
TIPOS_BLOQUE = {"CLAS", "AYU", "LAB", "TER", "TAL", "PRA", "TES", "LIB", "SUP"}

# "M:4"  "J:5,6"  "L-W-V:3"  "L,W:2,3"
_RE_HORARIO = re.compile(r"^\s*([LMWJVS](?:\s*[-,]\s*[LMWJVS])*)\s*:\s*(\d+(?:\s*,\s*\d+)*)\s*$")


@dataclass
class Parseo:
    secciones: list[dict] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    # Contextos ("SIGLA NRC n") de bloques sin horario asignado. Se guardan igual en los datos,
    # pero no son un error: buscacursos los muestra con el horario vacío (":").
    bloques_sin_horario: list[str] = field(default_factory=list)


def es_sin_horario(texto: str) -> bool:
    """El horario viene vacío (solo ':'): el bloque existe pero no tiene día ni módulo asignado."""
    return texto.strip() in ("", ":")


def _texto(td) -> str:
    return re.sub(r"\s+", " ", td.get_text(" ", strip=True)).strip()


def _entero(texto: str) -> int | None:
    m = re.search(r"\d+", texto)
    return int(m.group()) if m else None


def parsear_modulos(texto: str) -> list[list]:
    """'J:5,6' -> [['J', 5], ['J', 6]]. Devuelve [] si el formato no se entiende."""
    m = _RE_HORARIO.match(texto)
    if not m:
        return []
    dias = re.findall(r"[LMWJVS]", m.group(1))
    modulos = [int(x) for x in re.findall(r"\d+", m.group(2))]
    return [[d, mod] for d in dias for mod in modulos]


def _parsear_bloques(td_horario, contexto: str, adv: list[str], sin_horario: list[str]) -> list[dict]:
    bloques = []
    for fila in td_horario.find_all("tr"):
        celdas = [_texto(c) for c in fila.find_all("td")]
        if len(celdas) < 2:
            continue
        horario_txt, tipo = celdas[0], celdas[1]
        sala = celdas[2] if len(celdas) > 2 else ""
        modulos = parsear_modulos(horario_txt)
        if not modulos:
            if es_sin_horario(horario_txt):
                sin_horario.append(contexto)
            else:
                adv.append(f"{contexto}: horario no entendido '{horario_txt}' ({tipo})")
        if tipo not in TIPOS_BLOQUE:
            adv.append(f"{contexto}: tipo de bloque desconocido '{tipo}'")
        bloques.append({"tipo": tipo, "modulos": modulos, "sala": sala, "raw": horario_txt})
    return bloques


def parsear_html(html: str, semestre: str | None = None) -> Parseo:
    soup = BeautifulSoup(html, "lxml")

    if semestre is None:
        sel = soup.find("select", attrs={"name": "cxml_semestre"})
        opt = sel.find("option", selected=True) if sel else None
        semestre = opt["value"] if opt else None

    resultado = Parseo()
    escuela_actual = None

    for fila in soup.find_all("tr"):
        clases = fila.get("class") or []

        # Fila de encabezado de escuela ("Ingeniería", etc.): una sola celda ancha
        celdas = fila.find_all("td", recursive=False)
        if len(celdas) == 1 and celdas[0].get("colspan"):
            escuela_actual = _texto(celdas[0])
            continue

        if "resultadosRowPar" not in clases and "resultadosRowImpar" not in clases:
            continue
        if len(celdas) <= COL_HORARIO:
            resultado.advertencias.append(f"fila con {len(celdas)} columnas, se esperaban 18")
            continue

        nrc = _texto(celdas[COL_NRC])
        sigla = _texto(celdas[COL_SIGLA])
        ctx = f"{sigla} NRC {nrc}"

        resultado.secciones.append(
            {
                "semestre": semestre,
                "nrc": nrc,
                "sigla": sigla,
                "seccion": _entero(_texto(celdas[COL_SECCION])),
                "nombre": _texto(celdas[COL_NOMBRE]),
                "profesor": _texto(celdas[COL_PROFESOR]),
                "campus": _texto(celdas[COL_CAMPUS]),
                "escuela": escuela_actual,
                "creditos": _entero(_texto(celdas[COL_CREDITOS])),
                "formato": _texto(celdas[COL_FORMATO]),
                "permite_retiro": _texto(celdas[COL_RETIRO]).upper() == "SI",
                "en_ingles": _texto(celdas[COL_INGLES]).upper() == "SI",
                "requiere_aprob_especial": _texto(celdas[COL_APROB_ESPECIAL]).upper() == "SI",
                "vacantes": {
                    "total": _entero(_texto(celdas[COL_VAC_TOTAL])),
                    "disponibles": _entero(_texto(celdas[COL_VAC_DISPONIBLES])),
                },
                "bloques": _parsear_bloques(
                    celdas[COL_HORARIO], ctx, resultado.advertencias, resultado.bloques_sin_horario
                ),
            }
        )

    return resultado


def parsear_archivo(ruta: str | Path, semestre: str | None = None) -> Parseo:
    html = Path(ruta).read_text(encoding="utf-8", errors="replace")
    return parsear_html(html, semestre)
