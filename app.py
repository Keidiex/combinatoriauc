"""Interfaz web (Streamlit). Ejecutar desde la carpeta del proyecto:

    py -m streamlit run app.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import streamlit as st

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ / "solver"))

from motor import DA_IGUAL, NOMBRE_NIVEL, PREFERIDO, Config, resolver  # noqa: E402
from vista import colores_ramos, grilla_html, leyenda_html, texto_bloque, texto_fecha_datos  # noqa: E402

DATA = RAIZ / "data"
ETIQUETA_A_NIVEL = {"Obligatorio": "obligatorio", "Preferido": "preferido", "Me da lo mismo": "da_igual"}
ETIQUETAS = list(ETIQUETA_A_NIVEL)
NIVEL_DEFECTO = {"CLAS": "Obligatorio", "AYU": "Me da lo mismo"}  # el resto arranca en "Preferido"
ORDEN_TIPOS = ["CLAS", "AYU", "LAB", "TAL"]
NOMBRE_TIPO = {
    "CLAS": "Cátedra", "AYU": "Ayudantía", "LAB": "Laboratorio", "TAL": "Taller",
    "TER": "Terreno", "PRA": "Práctica", "TES": "Tesis",
}
POCOS_CUPOS = 5

st.set_page_config(page_title="Horarios UC", page_icon="📅", layout="wide")


# ----------------------------------------------------------------------------- datos

def semestres_disponibles() -> list:
    return sorted((p.stem for p in DATA.glob("*.json") if not p.name.endswith(".meta.json")), reverse=True)


def leer_meta(semestre: str):
    try:
        return json.loads((DATA / f"{semestre}.meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@st.cache_data(show_spinner=False)
def cargar(semestre: str, version: float) -> list:
    return json.loads((DATA / f"{semestre}.json").read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False, max_entries=64)
def calcular(semestre: str, version: float, cfg_json: str):
    return resolver(cargar(semestre, version), Config.desde_dict(json.loads(cfg_json)))


def config_inicial(disponibles: set) -> list:
    """Ramos preseleccionados: los de config.json (si existen en los datos)."""
    try:
        previos = json.loads((RAIZ / "config.json").read_text(encoding="utf-8")).get("ramos", [])
    except (OSError, ValueError):
        return []
    return [r for r in previos if r in disponibles]


def profesores_de(seccion: dict) -> list:
    return [p.strip() for p in seccion["profesor"].split(",") if p.strip()]


def ordenar_tipos(tipos) -> list:
    return sorted(tipos, key=lambda t: (ORDEN_TIPOS.index(t) if t in ORDEN_TIPOS else 99, t))


def etiqueta_tipo(t: str) -> str:
    return f"{NOMBRE_TIPO.get(t, t)} ({t})"


# ----------------------------------------------------------------------------- página

semestres = semestres_disponibles()
if not semestres:
    st.error("No encontré archivos en la carpeta `data/`. Corre primero `scraper/construir_json.py`.")
    st.stop()

st.title("📅 Horarios UC")
st.caption(
    "Elige tus ramos y qué tan importante es cada tipo de bloque. "
    "La herramienta busca las combinaciones de secciones que no se topan."
)

with st.sidebar:
    st.header("Tus ramos")
    semestre = st.selectbox("Semestre", semestres)
    ruta = DATA / f"{semestre}.json"
    version = ruta.stat().st_mtime  # si cambias el JSON, se recalcula solo
    datos = cargar(semestre, version)

    nombre_de: dict = {}
    for s in datos:
        nombre_de.setdefault(s["sigla"], s.get("nombre", ""))
    ramos = st.multiselect(
        "Ramos",
        options=sorted(nombre_de),
        default=config_inicial(set(nombre_de)),
        format_func=lambda r: f"{r} · {nombre_de[r]}",
        placeholder="Busca por sigla o nombre",
    )

    if not ramos:
        st.info("Elige al menos un ramo.")
        st.stop()

    secciones_de = {r: [s for s in datos if s["sigla"] == r] for r in ramos}
    tipos_por_ramo = {
        r: ordenar_tipos({b["tipo"] for s in secs for b in s["bloques"]}) for r, secs in secciones_de.items()
    }
    tipos = ordenar_tipos({t for ts in tipos_por_ramo.values() for t in ts})

    st.header("Qué tan importante es cada bloque")
    st.caption(
        "**Obligatorio**: no puede toparse con otro obligatorio.  \n"
        "**Preferido**: puede toparse, pero se evita.  \n"
        "**Me da lo mismo**: puede toparse sin problema."
    )
    general = {
        t: st.selectbox(etiqueta_tipo(t), ETIQUETAS, index=ETIQUETAS.index(NIVEL_DEFECTO.get(t, "Preferido")),
                        key=f"nivel_{t}")
        for t in tipos
    }

    por_ramo: dict = {}
    with st.expander("Excepciones por ramo"):
        st.caption("Para cambiar un tipo de bloque solo en un ramo (ej. la ayudantía de un ramo que sí importa).")
        for r in ramos:
            for t in tipos_por_ramo[r]:
                eleccion = st.selectbox(
                    f"{r} · {etiqueta_tipo(t)}", ["(igual que el general)"] + ETIQUETAS, key=f"exc_{r}_{t}"
                )
                if eleccion in ETIQUETA_A_NIVEL:
                    por_ramo.setdefault(r, {})[t] = ETIQUETA_A_NIVEL[eleccion]

    preferidos: list = []
    evitados: list = []
    with st.expander("Profesores"):
        st.caption("Solo aparecen ramos donde hay más de un profesor para elegir.")
        hay = False
        for r in ramos:
            nombres = sorted({p for s in secciones_de[r] for p in profesores_de(s)})
            por_seccion = [set(profesores_de(s)) for s in secciones_de[r]]
            comunes = set.intersection(*por_seccion) if por_seccion else set()
            variables = [n for n in nombres if n not in comunes]  # los que están en todas no discriminan
            if len(variables) < 2:
                continue
            hay = True
            st.markdown(f"**{r}**")
            preferidos += st.multiselect("Prefiero a", variables, key=f"pref_{r}")
            evitados += st.multiselect("Prefiero evitar a", variables, key=f"evit_{r}")
        if not hay:
            st.write("Nada que elegir con los ramos actuales.")

    st.header("Filtros")
    min_vacantes = st.number_input(
        "Cupos mínimos por sección", min_value=0, max_value=200, value=1, step=1,
        help="Descarta las secciones con menos cupos disponibles que esto. Con 0 no se descarta nada.",
    )
    top = st.slider("Cuántas opciones mostrar", 1, 20, 5)
    with st.expander("Avanzado"):
        tiempo_max = st.slider(
            "Tiempo máximo de búsqueda (s)", 2, 60, 10,
            help="Con muchos ramos y secciones hay demasiadas combinaciones. Pasado este tiempo se muestra lo mejor encontrado.",
        )

# ----------------------------------------------------------------------------- cálculo

conflicto = sorted(set(preferidos) & set(evitados))
if conflicto:
    st.warning(f"Pusiste a {', '.join(conflicto)} como preferido y como evitado a la vez; se anulan entre sí.")

cfg_dict = {
    "ramos": ramos,
    "prioridad_bloques": {t: ETIQUETA_A_NIVEL[v] for t, v in general.items()},
    "prioridad_ramo_bloque": por_ramo,
    "profesores_preferidos": preferidos,
    "profesores_evitados": evitados,
    "min_vacantes": int(min_vacantes),
    "top": int(top),
    "tiempo_max": float(tiempo_max),
}

try:
    with st.spinner("Buscando combinaciones..."):
        res = calcular(semestre, version, json.dumps(cfg_dict, sort_keys=True))
except ValueError as e:
    st.error(str(e))
    st.stop()

colores = colores_ramos(res.ramos)

# ----------------------------------------------------------------------------- resultados

c1, c2, c3 = st.columns(3)
c1.metric(
    "Combinaciones válidas",
    ("≥ " if not res.completo else "") + f"{res.total_validas:,}".replace(",", "."),
    help=None if res.completo else "Hay demasiadas combinaciones para contarlas todas: este es un mínimo.",
)
c2.metric("Ramos", len(res.ramos))
c3.metric("Secciones con cupos", sum(len(v) for v in res.candidatas.values()))

for aviso in res.advertencias:
    st.warning(aviso)

if res.descartadas:
    with st.expander(f"{len(res.descartadas)} sección(es) descartadas por cupos"):
        for s, motivo in res.descartadas:
            st.write(f"**{s.sigla}** sección {s.seccion} (NRC {s.nrc}): {motivo}")

if res.total_validas == 0:
    st.error("No hay ninguna combinación que cumpla tus reglas.")
    for mensaje in res.diagnostico:
        st.markdown(f"- {mensaje}")
    st.stop()

with st.expander("Secciones que sirven (aparecen en al menos una combinación válida)"):
    for r in res.ramos:
        viables = res.viables[r]
        lista = ", ".join(str(s.seccion) for s in viables)
        st.markdown(f"**{r}**: {len(viables)} de {len(res.candidatas[r])} → secciones {lista}")

st.markdown(leyenda_html(res.ramos, colores), unsafe_allow_html=True)

pestanas = st.tabs([f"Opción {i}" for i in range(1, len(res.combos) + 1)])
for i, (pestana, combo) in enumerate(zip(pestanas, res.combos), start=1):
    with pestana:
        d = combo.desglose
        st.caption(
            f"Puntaje {combo.puntaje:.1f} · ventanas: {d['ventanas']} · "
            f"topes penalizados: {d['topes_preferido']} módulo(s) · "
            f"topes tolerados: {d['topes_da_igual']} módulo(s)"
        )
        st.markdown("**NRC para inscribir** (botón de copiar a la derecha)")
        st.code("  ".join(s.nrc for s in combo.secciones), language=None)

        filas = []
        for s in combo.secciones:
            pocos = s.disponibles is not None and s.disponibles <= POCOS_CUPOS
            filas.append(
                {
                    "Ramo": s.sigla,
                    "Sec.": s.seccion,
                    "NRC": s.nrc,
                    "Profesores": ", ".join(s.profesores),
                    "Cupos": f"{s.disponibles}/{s.total}" + ("  ⚠ pocos" if pocos else ""),
                    "Horario": "   ·   ".join(texto_bloque(b) for b in s.bloques),
                }
            )
        st.dataframe(filas, hide_index=True, width="stretch")

        topes = [t for t in combo.topes if t.nivel in (PREFERIDO, DA_IGUAL)]
        if topes:
            with st.expander(f"{len(topes)} tope(s) en esta opción", expanded=any(t.nivel == PREFERIDO for t in topes)):
                for t in topes:
                    modulos = ", ".join(f"{dia}{m}" for dia, m in t.celdas)
                    icono = "🟠" if t.nivel == PREFERIDO else "⚪"
                    st.markdown(
                        f"{icono} **{t.tipo_a} {t.sigla_a}** ({NOMBRE_NIVEL[t.nivel_a]}) con "
                        f"**{t.tipo_b} {t.sigla_b}** ({NOMBRE_NIVEL[t.nivel_b]}): {modulos}"
                        + (f" — penaliza {t.costo:g} pts" if t.nivel == PREFERIDO else " — tolerado")
                    )
        else:
            st.success("Sin topes en esta opción.")

        st.html(grilla_html(combo.secciones, colores))

fecha_datos = texto_fecha_datos(leer_meta(semestre))
st.caption(
    (f"{fecha_datos}. " if fecha_datos else "Los cupos son los de la última descarga de buscacursos. ")
    + "Los cupos cambian en vivo durante la toma de ramos: confírmalos antes de inscribir."
)
