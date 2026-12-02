"""Formato de texto para mostrar resultados en la consola (sin dependencias)."""

from __future__ import annotations

from motor import DA_IGUAL, HORA_MODULO, NOMBRE_NIVEL, PREFERIDO
from vista import texto_bloque

CODIGO_TIPO = {
    "CLAS": "C", "AYU": "A", "LAB": "L", "TAL": "T",
    "TER": "R", "PRA": "P", "TES": "S", "LIB": "B", "SUP": "U",
}
NOMBRE_TIPO = {
    "CLAS": "cátedra", "AYU": "ayudantía", "LAB": "laboratorio", "TAL": "taller",
    "TER": "terreno", "PRA": "práctica", "TES": "tesis",
}


def _celdas_txt(celdas) -> str:
    return ", ".join(f"{d}{m}" for d, m in celdas)


def grilla(secciones, ancho: int = 13) -> str:
    """Horario semanal en texto. Un '*' marca los módulos donde hay un tope."""
    ocupadas: dict = {}
    usados: set = set()
    for s in secciones:
        codigo = s.sigla[3:]
        for b in s.bloques:
            letra = CODIGO_TIPO.get(b.tipo, b.tipo[:1])
            usados.add((letra, b.tipo))
            for celda in b.celdas:
                ocupadas.setdefault(celda, []).append(codigo + letra)

    dias = list("LMWJV") + (["S"] if any(d == "S" for d, _ in ocupadas) else [])
    modulos = sorted(set(HORA_MODULO) | {m for _, m in ocupadas})
    ancho_total = ancho * len(dias) + 3 * (len(dias) - 1)

    def fila(etiqueta: str, textos: list) -> str:
        return f"{etiqueta:>5} | " + " | ".join(t.ljust(ancho) for t in textos)

    lineas = [fila("", [d.center(ancho) for d in dias])]
    lineas.append("-" * len(lineas[0]))
    for m in modulos:
        if m == 5:
            lineas.append(fila("13:30", ["ALMUERZO".center(ancho_total)]))
        textos = []
        for d in dias:
            etiquetas = ocupadas.get((d, m), [])
            if not etiquetas:
                textos.append("")
                continue
            txt = "/".join(etiquetas[:2])
            if len(etiquetas) > 2:
                txt += "+"
            if len(etiquetas) > 1:
                txt += "*"
            textos.append(txt)
        lineas.append(fila(HORA_MODULO.get(m, "--:--"), textos))

    leyenda = "  ".join(f"{letra}={tipo}" for letra, tipo in sorted(usados))
    lineas.append(f"      {leyenda}   *=tope")
    return "\n".join(lineas)


def _describir_tope(t) -> str:
    return (
        f"{t.tipo_a} {t.sigla_a} [{NOMBRE_NIVEL[t.nivel_a]}] con "
        f"{t.tipo_b} {t.sigla_b} [{NOMBRE_NIVEL[t.nivel_b]}]: {_celdas_txt(t.celdas)}"
    )


def formatear_combo(i: int, combo, alerta_cupos: int = 5) -> str:
    d = combo.desglose
    lineas = [
        f"OPCIÓN {i}   puntaje {combo.puntaje:.1f}   "
        f"(ventanas: {d['ventanas']} | topes penalizados: {d['topes_preferido']} módulo(s) "
        f"| topes tolerados: {d['topes_da_igual']} módulo(s))",
        "NRC para inscribir: " + "  ".join(s.nrc for s in combo.secciones),
        "",
    ]
    for s in combo.secciones:
        profes = ", ".join(s.profesores)
        if len(profes) > 46:
            profes = profes[:43] + "..."
        cupos = f"cupos {s.disponibles}/{s.total}"
        if s.disponibles is not None and s.disponibles <= alerta_cupos:
            cupos += "  <-- pocos cupos"
        lineas.append(f"  {s.sigla:<8} sec {s.seccion:<2} NRC {s.nrc:<6} {profes:<46} {cupos}")
        lineas.append("           " + "   ".join(texto_bloque(b) for b in s.bloques))

    penalizados = [t for t in combo.topes if t.nivel == PREFERIDO]
    tolerados = [t for t in combo.topes if t.nivel == DA_IGUAL]
    if penalizados:
        lineas.append("")
        lineas.append("  Topes penalizados (el bloque más débil es 'preferido'):")
        lineas += [f"    - {_describir_tope(t)}  (-{t.costo:g} pts)" for t in penalizados]
    if tolerados:
        lineas.append("")
        lineas.append("  Topes tolerados (uno de los dos bloques es 'me da lo mismo'):")
        lineas += [f"    - {_describir_tope(t)}" for t in tolerados]

    lineas.append("")
    lineas.append(grilla(combo.secciones))
    return "\n".join(lineas)


def formatear(res, cfg, semestre: str) -> str:
    salida = [f"Semestre {semestre} | ramos: {', '.join(res.ramos)}", ""]

    for aviso in res.advertencias:
        salida.append(f"AVISO: {aviso}")
    if res.descartadas:
        salida.append("Secciones descartadas por cupos:")
        for s, motivo in res.descartadas:
            salida.append(f"  {s.sigla} sec {s.seccion} (NRC {s.nrc}): {motivo}")
    if res.advertencias or res.descartadas:
        salida.append("")

    minimo = "" if res.completo else " (como mínimo; búsqueda aproximada)"
    salida.append(f"Combinaciones válidas: {res.total_validas}{minimo}")

    if res.total_validas == 0:
        salida.append("")
        salida.append("No hay ninguna combinación que cumpla tus reglas.")
        salida += [f"  - {m}" for m in res.diagnostico]
        return "\n".join(salida)

    salida.append("")
    salida.append("Secciones que sirven (aparecen en al menos una combinación válida):")
    for r in res.ramos:
        viables = res.viables[r]
        if len(viables) == 1:
            s = viables[0]
            salida.append(f"  {r}: solo la sección {s.seccion} (NRC {s.nrc})")
        else:
            lista = ", ".join(str(s.seccion) for s in viables)
            salida.append(f"  {r}: {len(viables)} de {len(res.candidatas[r])} -> secciones {lista}")

    for i, combo in enumerate(res.combos, start=1):
        salida.append("")
        salida.append("=" * 100)
        salida.append(formatear_combo(i, combo))
    return "\n".join(salida)
