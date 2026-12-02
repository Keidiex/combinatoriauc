"""Motor de combinaciones de horario.

Modelo
------
- Cada ramo tiene varias secciones y hay que elegir exactamente UNA por ramo.
- Cada bloque de una sección (CLAS, AYU, LAB, TAL...) tiene un nivel:
  obligatorio / preferido / da_igual ("me da lo mismo").
- Cuando dos bloques de ramos distintos se topan, manda el nivel MÁS BAJO de los dos:
    * algún bloque es 'da_igual'      -> tope tolerado (casi no cuesta nada, solo desempata)
    * el más bajo es 'preferido'      -> tope permitido, pero penalizado por cada módulo
    * los dos son 'obligatorio'       -> combinación prohibida
- Puntaje: más alto es mejor. Se descuentan topes y ventanas, y se suman/restan
  las preferencias de profesor.

Este módulo no lee archivos ni imprime nada: recibe la lista de secciones (el JSON que
genera el scraper) y una Config, y devuelve un Resultado.
"""

from __future__ import annotations

import heapq
import time
import unicodedata
from dataclasses import dataclass, field
from itertools import combinations, count

OBLIGATORIO, PREFERIDO, DA_IGUAL = 2, 1, 0

_NIVELES = {
    "obligatorio": OBLIGATORIO,
    "preferido": PREFERIDO,
    "da_igual": DA_IGUAL,
    "me_da_lo_mismo": DA_IGUAL,
}
NOMBRE_NIVEL = {OBLIGATORIO: "obligatorio", PREFERIDO: "preferido", DA_IGUAL: "me da lo mismo"}

# Nivel por defecto de cada tipo de bloque. Cualquier otro tipo (TAL, LAB, TER...) es 'preferido'.
PRIORIDAD_BLOQUE_DEFECTO = {"CLAS": "obligatorio", "AYU": "da_igual"}
NIVEL_OTROS_BLOQUES = PREFERIDO

PESOS_DEFECTO = {
    "tope_preferido": 10.0,    # por cada módulo topado donde el bloque más débil es 'preferido'
    "tope_da_igual": 0.5,      # por cada módulo topado donde alguno es 'da_igual' (solo desempata)
    "ventana": 1.0,            # por cada módulo vacío entre dos bloques del mismo día
    "profesor_preferido": 5.0,
    "profesor_evitado": 8.0,
}

DIAS = "LMWJVS"
HORA_MODULO = {
    1: "08:20", 2: "09:40", 3: "11:00", 4: "12:20",
    5: "14:50", 6: "16:10", 7: "17:30", 8: "18:50", 9: "20:10",
}  # entre el módulo 4 y el 5 está el almuerzo (13:30)


def _norm(texto) -> str:
    """Minúsculas, sin tildes y sin espacios repetidos (para comparar nombres)."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", str(texto)) if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.lower().split())


def _nivel(valor, donde: str) -> int:
    clave = _norm(valor).replace(" ", "_").replace("-", "_")
    if clave not in _NIVELES:
        raise ValueError(
            f"Nivel '{valor}' no válido en {donde}. Usa: obligatorio, preferido o da_igual"
        )
    return _NIVELES[clave]


# ----------------------------------------------------------------------------- datos

@dataclass
class Config:
    ramos: list
    prioridad_bloques: dict = field(default_factory=dict)       # {"AYU": "da_igual", ...}
    prioridad_ramo_bloque: dict = field(default_factory=dict)   # {"IIC2233": {"AYU": "preferido"}}
    profesores_preferidos: list = field(default_factory=list)
    profesores_evitados: list = field(default_factory=list)
    min_vacantes: int = 1
    top: int = 10
    pesos: dict = field(default_factory=dict)
    tiempo_max: float = 20.0   # segundos; si se acaba, se muestra lo mejor encontrado hasta ahí

    @classmethod
    def desde_dict(cls, datos: dict) -> "Config":
        validas = set(cls.__dataclass_fields__)
        raras = sorted(set(datos) - validas)
        if raras:
            raise ValueError(
                f"Claves desconocidas en la configuración: {', '.join(raras)}. "
                f"Las válidas son: {', '.join(sorted(validas))}"
            )
        if not datos.get("ramos"):
            raise ValueError("Falta la lista 'ramos' en la configuración")
        return cls(**datos)


@dataclass(frozen=True)
class Bloque:
    tipo: str
    celdas: frozenset      # {("J", 5), ("J", 6)}
    sala: str
    raw: str               # texto original, ej. "J:5,6"
    nivel: int


@dataclass(frozen=True)
class Seccion:
    nrc: str
    sigla: str
    seccion: int
    nombre: str
    profesores: tuple
    disponibles: int | None
    total: int | None
    bloques: tuple
    ajuste_profesores: float


@dataclass(frozen=True)
class Tope:
    sigla_a: str
    tipo_a: str
    nivel_a: int
    sigla_b: str
    tipo_b: str
    nivel_b: int
    celdas: tuple          # módulos en que se topan, ej. (("J", 5),)
    nivel: int             # nivel efectivo = el más bajo de los dos
    costo: float


@dataclass
class Combo:
    secciones: tuple       # una por ramo, en el orden de config.ramos
    puntaje: float
    desglose: dict
    topes: tuple
    min_disponibles: int


@dataclass
class Resultado:
    ramos: list
    combos: list
    total_validas: int
    candidatas: dict       # ramo -> secciones que pasaron el filtro de cupos
    viables: dict          # ramo -> secciones que aparecen en alguna combinación válida
    descartadas: list      # [(Seccion, motivo)]
    diagnostico: list      # explicaciones cuando no hay solución
    advertencias: list
    completo: bool = True  # False si la búsqueda se cortó por 'tiempo_max'


# ----------------------------------------------------------------------------- construcción

def _pesos(cfg: Config) -> dict:
    desconocidos = sorted(set(cfg.pesos) - set(PESOS_DEFECTO))
    if desconocidos:
        raise ValueError(
            f"Pesos desconocidos: {', '.join(desconocidos)}. "
            f"Los válidos son: {', '.join(PESOS_DEFECTO)}"
        )
    return {**PESOS_DEFECTO, **{k: float(v) for k, v in cfg.pesos.items()}}


def _funcion_nivel(cfg: Config):
    base = {t.upper(): v for t, v in PRIORIDAD_BLOQUE_DEFECTO.items()}
    base.update({t.upper(): v for t, v in cfg.prioridad_bloques.items()})
    base = {t: _nivel(v, f"prioridad_bloques.{t}") for t, v in base.items()}

    excepciones = {}
    for sigla, tipos in cfg.prioridad_ramo_bloque.items():
        for tipo, v in tipos.items():
            excepciones[(sigla.upper(), tipo.upper())] = _nivel(
                v, f"prioridad_ramo_bloque.{sigla}.{tipo}"
            )

    def nivel(sigla: str, tipo: str) -> int:
        if (sigla, tipo) in excepciones:
            return excepciones[(sigla, tipo)]
        return base.get(tipo, NIVEL_OTROS_BLOQUES)

    return nivel


def _ajuste_profesores(profesores, preferidos, evitados, pesos) -> float:
    total = 0.0
    for p in profesores:
        pn = _norm(p)
        if any(x in pn for x in preferidos):
            total += pesos["profesor_preferido"]
        if any(x in pn for x in evitados):
            total -= pesos["profesor_evitado"]
    return total


def _crear_seccion(d: dict, nivel_fn, preferidos, evitados, pesos) -> Seccion:
    sigla = d["sigla"].strip().upper()
    bloques = tuple(
        Bloque(
            tipo=b["tipo"],
            celdas=frozenset((dia, int(mod)) for dia, mod in b["modulos"]),
            sala=b.get("sala", ""),
            raw=b.get("raw", ""),
            nivel=nivel_fn(sigla, b["tipo"].upper()),
        )
        for b in d["bloques"]
    )
    profesores = tuple(p.strip() for p in d["profesor"].split(",") if p.strip())
    vac = d.get("vacantes") or {}
    return Seccion(
        nrc=str(d["nrc"]),
        sigla=sigla,
        seccion=d["seccion"],
        nombre=d.get("nombre", ""),
        profesores=profesores,
        disponibles=vac.get("disponibles"),
        total=vac.get("total"),
        bloques=bloques,
        ajuste_profesores=_ajuste_profesores(profesores, preferidos, evitados, pesos),
    )


# ----------------------------------------------------------------------------- topes y puntaje

def _evaluar_par(a: Seccion, b: Seccion, pesos: dict):
    """Compara dos secciones de ramos distintos. Devuelve (prohibido, costo, topes)."""
    prohibido = False
    costo = 0.0
    topes = []
    for ba in a.bloques:
        if not ba.celdas:
            continue
        for bb in b.bloques:
            comunes = ba.celdas & bb.celdas
            if not comunes:
                continue
            nivel = min(ba.nivel, bb.nivel)
            if nivel == OBLIGATORIO:
                prohibido = True
                peso = 0.0
            elif nivel == PREFERIDO:
                peso = pesos["tope_preferido"]
            else:
                peso = pesos["tope_da_igual"]
            costo_tope = peso * len(comunes)
            costo += costo_tope
            topes.append(
                Tope(
                    sigla_a=a.sigla, tipo_a=ba.tipo, nivel_a=ba.nivel,
                    sigla_b=b.sigla, tipo_b=bb.tipo, nivel_b=bb.nivel,
                    celdas=tuple(sorted(comunes, key=lambda c: (DIAS.index(c[0]), c[1]))),
                    nivel=nivel,
                    costo=costo_tope,
                )
            )
    return prohibido, costo, tuple(topes)


def _ventanas(secciones) -> int:
    """Módulos vacíos entre el primer y el último bloque de cada día.

    Solo cuentan los bloques a los que sí vas a asistir (obligatorio o preferido);
    los 'me da lo mismo' no te obligan a quedarte en la universidad.
    """
    por_dia: dict = {}
    for s in secciones:
        for b in s.bloques:
            if b.nivel < PREFERIDO:
                continue
            for dia, mod in b.celdas:
                por_dia.setdefault(dia, set()).add(mod)
    return sum((max(m) - min(m) + 1) - len(m) for m in por_dia.values())


# ----------------------------------------------------------------------------- búsqueda

class _Cortado(Exception):
    """La búsqueda exhaustiva se pasó del presupuesto de pasos o de tiempo."""


class _Encontrada(Exception):
    """Se halló una combinación válida y no hace falta seguir (chequeo de viabilidad)."""


# Si la búsqueda exacta pasa de estos pasos, se cambia a la aproximada (unas décimas de segundo).
PASOS_EXACTO = 300_000
ANCHO_BEAM = 300          # combinaciones parciales que se conservan en cada paso de la aproximada
PASOS_VIABLE = 20_000     # presupuesto para decidir si UNA sección participa en alguna combinación
TIEMPO_VIABLES = 3.0      # segundos para revisar todas las secciones


def _recorrer(orden, candidatas, par, al_hoja, limite=None, max_pasos=None) -> bool:
    """Backtracking: una sección por ramo, podando en cuanto aparece un tope prohibido.

    'limite' es un instante de time.monotonic() y 'max_pasos' un tope de pasos. Devuelve True si
    recorrió todo y False si se cortó (lo ya encontrado sigue siendo válido, pero incompleto).
    """
    elegidas: list = []
    pasos = 0

    def rec(k: int, costo: float):
        nonlocal pasos
        if k == len(orden):
            al_hoja(elegidas, costo)
            return
        for s in candidatas[orden[k]]:
            pasos += 1
            if max_pasos is not None and pasos > max_pasos:
                raise _Cortado
            if limite is not None and pasos % 2000 == 0 and time.monotonic() > limite:
                raise _Cortado
            extra = 0.0
            ok = True
            for previa in elegidas:
                prohibido, c, _ = par(previa, s)
                if prohibido:
                    ok = False
                    break
                extra += c
            if ok:
                elegidas.append(s)
                rec(k + 1, costo + extra)
                elegidas.pop()

    try:
        rec(0, 0.0)
    except _Cortado:
        return False
    return True


def _beam(orden, candidatas, par, pesos, ancho):
    """Búsqueda aproximada: arma las combinaciones ramo por ramo y en cada paso se queda solo con
    las 'ancho' mejores parciales (según topes, ventanas y profesores de lo ya elegido).

    Devuelve [(secciones, costo_topes)]. No garantiza el óptimo ni encuentra todas las válidas,
    pero entrega muy buenas opciones en milisegundos aunque el espacio sea de millones.
    """
    estados = [((), 0.0)]
    for sigla in orden:
        nuevos = []
        for elegidas, costo in estados:
            for s in candidatas[sigla]:
                extra = 0.0
                ok = True
                for previa in elegidas:
                    prohibido, c, _ = par(previa, s)
                    if prohibido:
                        ok = False
                        break
                    extra += c
                if not ok:
                    continue
                nueva = elegidas + (s,)
                puntaje = (
                    -(costo + extra)
                    - pesos["ventana"] * _ventanas(nueva)
                    + sum(x.ajuste_profesores for x in nueva)
                )
                nuevos.append((puntaje, costo + extra, nueva))
        if not nuevos:
            return []
        estados = [(n, c) for _, c, n in heapq.nlargest(ancho, nuevos, key=lambda t: t[0])]
    return estados


def _es_viable(fija, siglas, candidatas, par, max_pasos):
    """¿Existe alguna combinación válida que use la sección 'fija'? True / False / None (sin decidir)."""
    cand = dict(candidatas)
    cand[fija.sigla] = [fija]

    def parar(_elegidas, _costo):
        raise _Encontrada

    try:
        completo = _recorrer(sorted(siglas, key=lambda r: len(cand[r])), cand, par, parar, None, max_pasos)
    except _Encontrada:
        return True
    return False if completo else None


def _contar(siglas, candidatas, par, limite=None):
    """Cuenta combinaciones válidas. Devuelve None si no alcanzó a terminar de contar."""
    n = 0

    def hoja(_elegidas, _costo):
        nonlocal n
        n += 1

    completo = _recorrer(
        sorted(siglas, key=lambda r: len(candidatas[r])), candidatas, par, hoja, limite
    )
    return n if completo else None


def _diagnosticar(siglas, candidatas, par) -> list:
    """Explica por qué no hay ninguna combinación válida."""
    mensajes = []
    hay_par_imposible = False
    for a, b in combinations(siglas, 2):
        if all(par(sa, sb)[0] for sa in candidatas[a] for sb in candidatas[b]):
            hay_par_imposible = True
            ejemplo = par(candidatas[a][0], candidatas[b][0])[2]
            causas = sorted(
                {
                    f"{t.tipo_a} de {t.sigla_a} con {t.tipo_b} de {t.sigla_b} "
                    f"({', '.join(f'{d}{m}' for d, m in t.celdas)})"
                    for t in ejemplo
                    if t.nivel == OBLIGATORIO
                }
            )
            mensajes.append(
                f"{a} y {b}: en TODAS las combinaciones de secciones se topan "
                + "; ".join(causas)
                + "."
            )
    if not hay_par_imposible:
        mensajes.append(
            "Cada par de ramos se puede combinar por separado, pero no existe una "
            f"combinación que funcione con los {len(siglas)} ramos a la vez."
        )
    if len(siglas) > 1:
        limite = time.monotonic() + 5.0
        for r in siglas:
            resto = [x for x in siglas if x != r]
            n = _contar(resto, candidatas, par, limite)
            if n:
                mensajes.append(f"Sin {r} sí existen {n} combinaciones de los otros ramos.")
    mensajes.append(
        "Puedes bajar el nivel de algún tipo de bloque (por ejemplo CLAS -> preferido) "
        "o bajar 'min_vacantes' en config.json."
    )
    return mensajes


def resolver(datos: list, cfg: Config) -> Resultado:
    if cfg.top < 1:
        raise ValueError("'top' debe ser al menos 1")

    pesos = _pesos(cfg)
    nivel_fn = _funcion_nivel(cfg)
    preferidos = [x for x in (_norm(p) for p in cfg.profesores_preferidos) if x]
    evitados = [x for x in (_norm(p) for p in cfg.profesores_evitados) if x]

    siglas: list = []
    for r in cfg.ramos:
        r = r.strip().upper()
        if r in siglas:
            raise ValueError(f"El ramo {r} está repetido en la configuración")
        siglas.append(r)

    por_ramo: dict = {r: [] for r in siglas}
    for d in datos:
        sigla = d["sigla"].strip().upper()
        if sigla in por_ramo:
            por_ramo[sigla].append(_crear_seccion(d, nivel_fn, preferidos, evitados, pesos))

    faltan = [r for r, secs in por_ramo.items() if not secs]
    if faltan:
        raise ValueError(
            f"No encontré secciones de {', '.join(faltan)} en los datos. "
            "¿Están descargados y bien escritos?"
        )

    advertencias: list = []
    descartadas: list = []
    candidatas: dict = {}
    for r, secs in por_ramo.items():
        ok = []
        for s in secs:
            if s.disponibles is None:
                advertencias.append(f"{r} NRC {s.nrc}: no se pudo leer los cupos; se deja como candidata.")
                ok.append(s)
            elif s.disponibles < cfg.min_vacantes:
                descartadas.append(
                    (s, f"cupos disponibles: {s.disponibles} (mínimo pedido: {cfg.min_vacantes})")
                )
            else:
                ok.append(s)
        candidatas[r] = ok

        # Un solo aviso por ramo (no uno por bloque): hay ramos con decenas de secciones sin horario.
        sin_horario = [s for s in ok if any(not b.celdas for b in s.bloques)]
        if sin_horario:
            if len(sin_horario) == len(ok):
                advertencias.append(
                    f"{r}: buscacursos no le asigna horario a ninguna de sus secciones. Aparece en las "
                    "opciones, pero sin hora en la grilla y sin generar topes."
                )
            else:
                nrcs = ", ".join(s.nrc for s in sin_horario[:6]) + ("..." if len(sin_horario) > 6 else "")
                advertencias.append(
                    f"{r}: {len(sin_horario)} de {len(ok)} secciones tienen algún bloque sin horario "
                    f"asignado (NRC {nrcs}). Ese bloque no aparece en la grilla ni genera topes."
                )

    vacios = [r for r, secs in candidatas.items() if not secs]
    if vacios:
        return Resultado(
            ramos=siglas, combos=[], total_validas=0, candidatas=candidatas, viables={r: [] for r in siglas},
            descartadas=descartadas,
            diagnostico=[f"{r}: ninguna sección tiene cupos suficientes." for r in vacios],
            advertencias=advertencias,
        )

    cache: dict = {}

    def par(a: Seccion, b: Seccion):
        clave = (a.nrc, b.nrc)
        r = cache.get(clave)
        if r is None:
            r = cache[clave] = _evaluar_par(a, b, pesos)
        return r

    indice = {r: i for i, r in enumerate(siglas)}
    usadas: dict = {r: set() for r in siglas}
    mejores: list = []       # heap con las 'top' mejores combinaciones
    vistas: set = set()      # combinaciones válidas ya registradas (sin repetir al unir exacta y aproximada)
    desempate = count()

    def registrar(elegidas, costo_topes):
        secs = tuple(sorted(elegidas, key=lambda s: indice[s.sigla]))
        id_combo = tuple(s.nrc for s in secs)
        if id_combo in vistas:
            return
        vistas.add(id_combo)
        ventanas = _ventanas(secs)
        ajuste = sum(s.ajuste_profesores for s in secs)
        puntaje = -costo_topes - pesos["ventana"] * ventanas + ajuste
        for s in secs:
            usadas[s.sigla].add(s.nrc)
        min_disp = min(s.disponibles if s.disponibles is not None else 10**9 for s in secs)
        clave = (round(puntaje, 6), min_disp, -next(desempate))
        item = (clave, secs, puntaje, ventanas, ajuste)
        if len(mejores) < cfg.top:
            heapq.heappush(mejores, item)
        elif clave > mejores[0][0]:
            heapq.heapreplace(mejores, item)

    orden = sorted(siglas, key=lambda r: len(candidatas[r]))
    completo = _recorrer(
        orden, candidatas, par, registrar, time.monotonic() + cfg.tiempo_max, PASOS_EXACTO
    )
    if not completo:
        # Demasiadas combinaciones para revisarlas todas: se completa con la búsqueda aproximada.
        for secs, costo in _beam(orden, candidatas, par, pesos, ANCHO_BEAM):
            registrar(secs, costo)
        advertencias.append(
            "Hay demasiadas combinaciones posibles para revisarlas todas, así que esta búsqueda es "
            "aproximada: las opciones mostradas son muy buenas, pero no se garantiza que sean las "
            "mejores de todas, y el total de combinaciones es un mínimo. Para una búsqueda exacta, "
            "sube los cupos mínimos o quita algún ramo."
        )
    total = len(vistas)

    combos = []
    for clave, secs, puntaje, ventanas, ajuste in sorted(mejores, key=lambda it: it[0], reverse=True):
        topes = tuple(t for a, b in combinations(secs, 2) for t in par(a, b)[2])
        combos.append(
            Combo(
                secciones=secs,
                puntaje=puntaje,
                desglose={
                    "topes_preferido": sum(len(t.celdas) for t in topes if t.nivel == PREFERIDO),
                    "topes_da_igual": sum(len(t.celdas) for t in topes if t.nivel == DA_IGUAL),
                    "ventanas": ventanas,
                    "ajuste_profesores": ajuste,
                },
                topes=topes,
                min_disponibles=clave[1],
            )
        )

    if completo:
        viables = {r: [s for s in candidatas[r] if s.nrc in usadas[r]] for r in siglas}
    else:
        # Sin un recorrido completo no se sabe qué secciones participan: se decide una por una.
        # Si no alcanza a decidirse, la duda se resuelve a favor de la sección (queda como viable).
        limite_viables = time.monotonic() + TIEMPO_VIABLES
        viables = {}
        for r in siglas:
            lista = []
            for s in candidatas[r]:
                if (
                    s.nrc in usadas[r]
                    or time.monotonic() > limite_viables
                    or _es_viable(s, siglas, candidatas, par, PASOS_VIABLE) is not False
                ):
                    lista.append(s)
            viables[r] = lista

    if total == 0 and not completo:
        diagnostico = [
            "La búsqueda fue parcial y no encontró ninguna combinación válida; eso no asegura que no "
            "exista. Prueba subiendo los cupos mínimos o quitando algún ramo."
        ]
    elif total == 0:
        diagnostico = _diagnosticar(siglas, candidatas, par)
    else:
        diagnostico = []

    return Resultado(
        ramos=siglas, combos=combos, total_validas=total, candidatas=candidatas,
        viables=viables, descartadas=descartadas, diagnostico=diagnostico,
        advertencias=advertencias, completo=completo,
    )
