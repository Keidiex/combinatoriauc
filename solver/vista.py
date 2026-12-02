"""Grilla semanal en HTML para la interfaz. Sin dependencias: devuelve un string.

- Un color por ramo (la leyenda dice cuál es cuál).
- Los bloques 'me da lo mismo' llevan borde punteado.
- Una celda con más de un bloque es un tope y se marca en rojo con una advertencia.
- Los estilos van inline y los colores de texto son explícitos, así se lee igual en tema claro u oscuro.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from motor import DA_IGUAL, DIAS, HORA_MODULO

NOMBRE_DIA = {"L": "Lun", "M": "Mar", "W": "Mié", "J": "Jue", "V": "Vie", "S": "Sáb"}

# (fondo, borde). Sin rojos: el rojo queda reservado para los topes.
PALETA = [
    ("#cfe3fa", "#3b82c4"),
    ("#fde0bd", "#d98324"),
    ("#d3efcf", "#43a047"),
    ("#ecd5f3", "#9c4fb0"),
    ("#fbf0b2", "#b99a00"),
    ("#c8eeec", "#1f9a92"),
    ("#e6dccf", "#8d6e63"),
    ("#d8dbf4", "#5c6bc0"),
]
ROJO = "#d32f2f"
TEXTO = "#1b1b1b"
LINEA = "rgba(128,128,128,0.35)"


def texto_bloque(bloque) -> str:
    """'CLAS J:5,6', o 'CLAS sin horario' si buscacursos no le asignó día ni módulo."""
    return f"{bloque.tipo} {bloque.raw if bloque.celdas else 'sin horario'}"


def texto_fecha_datos(meta) -> str | None:
    """Frase con la fecha de descarga de los datos, a partir del <semestre>.meta.json (o None)."""
    if not meta or not meta.get("datos_mas_antiguos"):
        return None

    def f(iso: str) -> str:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")

    antiguo, reciente = meta["datos_mas_antiguos"], meta.get("datos_mas_recientes") or meta["datos_mas_antiguos"]
    if antiguo[:10] != reciente[:10]:
        return f"Datos de buscacursos descargados entre el {f(antiguo)} y el {f(reciente)}"
    return f"Datos de buscacursos descargados el {f(antiguo)}"


def colores_ramos(ramos) -> dict:
    """sigla -> (fondo, borde), estable según el orden en que se eligieron los ramos."""
    return {r: PALETA[i % len(PALETA)] for i, r in enumerate(ramos)}


# En pantallas angostas (celular): letra más chica, sin hora ni sala, columna de módulos angosta.
# Los estilos inline de abajo ya dejan una vista correcta; esto solo la compacta.
ESTILO_MOVIL = (
    "<style>"
    "@media (max-width:640px){"
    ".gh-hora,.gh-sala{display:none}"
    ".gh-mod{width:24px!important}"
    ".gh-b{font-size:9px!important;padding:1px 2px!important;border-left-width:3px!important;"
    "overflow-wrap:anywhere}"
    ".gh-tope{font-size:8px!important}"
    "}"
    "</style>"
)


def _bloque_html(sigla: str, bloque, colores: dict) -> str:
    fondo, borde = colores.get(sigla, ("#eeeeee", "#888888"))
    estilo_borde = "dashed" if bloque.nivel == DA_IGUAL else "solid"
    sala = (
        f"<div class='gh-sala' style='font-size:10px;opacity:.75'>{escape(bloque.sala)}</div>"
        if bloque.sala
        else ""
    )
    return (
        f"<div class='gh-b' style='background:{fondo};color:{TEXTO};border:1.5px {estilo_borde} {borde};"
        f"border-left:5px solid {borde};border-radius:4px;padding:2px 5px;margin:1px 0;"
        f"font-size:12px;line-height:1.25;text-align:left'>"
        f"<b>{escape(sigla)}</b> {escape(bloque.tipo)}{sala}</div>"
    )


def grilla_html(secciones, colores: dict) -> str:
    ocupadas: dict = {}
    for s in secciones:
        for b in s.bloques:
            for celda in b.celdas:
                ocupadas.setdefault(celda, []).append((s.sigla, b))

    usa_sabado = any(d == "S" for d, _ in ocupadas)
    dias = [d for d in DIAS if d != "S" or usa_sabado]
    modulos = sorted(set(HORA_MODULO) | {m for _, m in ocupadas})

    celda_base = f"border:1px solid {LINEA};padding:3px;vertical-align:top;"
    filas = [
        "<tr><th class='gh-mod' style='width:76px'></th>"
        + "".join(
            f"<th style='{celda_base}text-align:center;font-size:13px'>{NOMBRE_DIA[d]}</th>" for d in dias
        )
        + "</tr>"
    ]

    for m in modulos:
        if m == 5:
            filas.append(
                f"<tr><td style='{celda_base}font-size:11px;opacity:.7;text-align:right'>"
                f"<span class='gh-hora'>13:30</span></td>"
                f"<td colspan='{len(dias)}' style='{celda_base}text-align:center;font-size:11px;"
                f"letter-spacing:6px;opacity:.6'>A L M U E R Z O</td></tr>"
            )
        hora = HORA_MODULO.get(m, "")
        tds = [
            f"<td style='{celda_base}font-size:11px;opacity:.75;text-align:right;white-space:nowrap'>"
            f"<b>{m}</b><span class='gh-hora'> {hora}</span></td>"
        ]
        for d in dias:
            items = ocupadas.get((d, m), [])
            if not items:
                tds.append(f"<td style='{celda_base}height:46px'></td>")
                continue
            contenido = "".join(_bloque_html(sigla, b, colores) for sigla, b in items)
            if len(items) > 1:
                contenido += (
                    f"<div class='gh-tope' style='color:{ROJO};font-size:11px;font-weight:700;text-align:center'>"
                    f"&#9888; TOPE</div>"
                )
                tds.append(
                    f"<td style='border:2.5px solid {ROJO};padding:3px;vertical-align:top;"
                    f"height:46px'>{contenido}</td>"
                )
            else:
                tds.append(f"<td style='{celda_base}height:46px'>{contenido}</td>")
        filas.append("<tr>" + "".join(tds) + "</tr>")

    return (
        ESTILO_MOVIL
        + "<table style='width:100%;table-layout:fixed;border-collapse:collapse;"
        "font-family:system-ui,sans-serif'>" + "".join(filas) + "</table>"
    )


def leyenda_html(ramos, colores: dict) -> str:
    chips = "".join(
        f"<span style='display:inline-block;background:{colores[r][0]};color:{TEXTO};"
        f"border-left:5px solid {colores[r][1]};border-radius:4px;padding:1px 8px;margin:2px 6px 2px 0;"
        f"font-size:12px'><b>{escape(r)}</b></span>"
        for r in ramos
    )
    extra = (
        "<span style='font-size:12px;opacity:.85;margin-left:6px'>"
        "Borde punteado = bloque “me da lo mismo” &nbsp;·&nbsp; "
        f"<span style='color:{ROJO};font-weight:700'>borde rojo = tope</span></span>"
    )
    return f"<div style='margin:4px 0 8px 0'>{chips}{extra}</div>"
