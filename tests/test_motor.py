"""Tests del motor. Ejecutar desde la carpeta del proyecto:

    py -m unittest discover -s tests -v
"""

import json
import sys
import time
import unittest
from itertools import product
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "solver"))

from motor import DA_IGUAL, PREFERIDO, Config, resolver  # noqa: E402
from mostrar import formatear  # noqa: E402


def sec(nrc, sigla, bloques, disp=10, prof="Perez Ana", seccion=1):
    """Sección de prueba. bloques = [("CLAS", [("J", 5), ("J", 6)]), ...]"""
    return {
        "semestre": "t", "nrc": nrc, "sigla": sigla, "seccion": seccion, "nombre": sigla,
        "profesor": prof, "vacantes": {"total": 50, "disponibles": disp},
        "bloques": [
            {"tipo": t, "modulos": [list(m) for m in mods], "sala": "", "raw": ""}
            for t, mods in bloques
        ],
    }


class TestNiveles(unittest.TestCase):
    def test_clas_con_clas_es_prohibido(self):
        datos = [sec("1", "AAA1", [("CLAS", [("J", 5)])]), sec("2", "BBB1", [("CLAS", [("J", 5)])])]
        res = resolver(datos, Config(ramos=["AAA1", "BBB1"]))
        self.assertEqual(res.total_validas, 0)
        texto = " ".join(res.diagnostico)
        self.assertIn("AAA1", texto)
        self.assertIn("BBB1", texto)

    def test_ayudantia_da_igual_se_tolera(self):
        datos = [
            sec("1", "AAA1", [("CLAS", [("J", 5)])]),
            sec("2", "BBB1", [("CLAS", [("M", 1)]), ("AYU", [("J", 5)])]),
        ]
        res = resolver(datos, Config(ramos=["AAA1", "BBB1"]))
        self.assertEqual(res.total_validas, 1)
        combo = res.combos[0]
        self.assertEqual(len(combo.topes), 1)
        self.assertEqual(combo.topes[0].nivel, DA_IGUAL)
        self.assertAlmostEqual(combo.puntaje, -0.5)

    def test_bloque_preferido_penaliza_por_modulo(self):
        datos = [
            sec("1", "AAA1", [("CLAS", [("J", 5), ("J", 6)])]),
            sec("2", "BBB1", [("CLAS", [("M", 1)]), ("TAL", [("J", 5), ("J", 6)])]),
        ]
        res = resolver(datos, Config(ramos=["AAA1", "BBB1"]))
        self.assertEqual(res.total_validas, 1)
        self.assertEqual(res.combos[0].topes[0].nivel, PREFERIDO)
        self.assertAlmostEqual(res.combos[0].puntaje, -20.0)  # 2 módulos x 10

    def test_nivel_por_ramo_pisa_el_del_tipo(self):
        datos = [
            sec("1", "AAA1", [("CLAS", [("J", 5)])]),
            sec("2", "BBB1", [("CLAS", [("M", 1)]), ("AYU", [("J", 5)])]),
        ]
        cfg = Config(ramos=["AAA1", "BBB1"], prioridad_ramo_bloque={"BBB1": {"AYU": "obligatorio"}})
        self.assertEqual(resolver(datos, cfg).total_validas, 0)

    def test_nivel_invalido_da_error_claro(self):
        cfg = Config(ramos=["AAA1"], prioridad_bloques={"AYU": "importante"})
        with self.assertRaises(ValueError) as ctx:
            resolver([sec("1", "AAA1", [("CLAS", [("J", 5)])])], cfg)
        self.assertIn("importante", str(ctx.exception))

    def test_clave_desconocida_en_config(self):
        with self.assertRaises(ValueError):
            Config.desde_dict({"ramos": ["AAA1"], "profesores_preferido": ["x"]})


class TestFiltrosYPreferencias(unittest.TestCase):
    def test_secciones_sin_cupos_se_descartan_y_se_informan(self):
        datos = [
            sec("1", "AAA1", [("CLAS", [("L", 1)])], disp=0, seccion=1),
            sec("2", "AAA1", [("CLAS", [("L", 2)])], disp=5, seccion=2),
        ]
        res = resolver(datos, Config(ramos=["AAA1"]))
        self.assertEqual(res.total_validas, 1)
        self.assertEqual([s.nrc for s, _ in res.descartadas], ["1"])
        self.assertEqual(res.combos[0].secciones[0].nrc, "2")

    def test_ramo_sin_cupos_en_ninguna_seccion(self):
        datos = [sec("1", "AAA1", [("CLAS", [("L", 1)])], disp=0)]
        res = resolver(datos, Config(ramos=["AAA1"]))
        self.assertEqual(res.total_validas, 0)
        self.assertIn("AAA1", res.diagnostico[0])

    def test_profesor_preferido_ignora_tildes_y_mayusculas(self):
        datos = [
            sec("1", "AAA1", [("CLAS", [("L", 1)])], prof="Pérez Ana", seccion=1),
            sec("2", "AAA1", [("CLAS", [("L", 1)])], prof="Soto Luis", seccion=2),
        ]
        res = resolver(datos, Config(ramos=["AAA1"], profesores_preferidos=["SOTO"]))
        self.assertEqual(res.combos[0].secciones[0].nrc, "2")
        res = resolver(datos, Config(ramos=["AAA1"], profesores_evitados=["perez"]))
        self.assertEqual(res.combos[0].secciones[0].nrc, "2")

    def test_co_profesores_se_separan_por_coma(self):
        datos = [sec("1", "AAA1", [("CLAS", [("L", 1)])], prof="Barrios Francisco , Vidal Daniel")]
        res = resolver(datos, Config(ramos=["AAA1"], profesores_preferidos=["vidal daniel"]))
        self.assertEqual(res.combos[0].secciones[0].profesores, ("Barrios Francisco", "Vidal Daniel"))
        self.assertAlmostEqual(res.combos[0].puntaje, 5.0)

    def test_ventanas_ordenan_el_ranking(self):
        datos = [
            sec("1", "AAA1", [("CLAS", [("L", 1)])], seccion=1),
            sec("2", "AAA1", [("CLAS", [("L", 5)])], seccion=2),
            sec("3", "BBB1", [("CLAS", [("L", 2)])]),
        ]
        res = resolver(datos, Config(ramos=["AAA1", "BBB1"]))
        self.assertEqual(res.total_validas, 2)
        self.assertEqual(res.combos[0].secciones[0].nrc, "1")  # L1 + L2 seguidos
        self.assertAlmostEqual(res.combos[0].puntaje, 0.0)
        self.assertAlmostEqual(res.combos[1].puntaje, -2.0)    # L2 y L5: módulos 3 y 4 vacíos

    def test_top_limita_y_ordena(self):
        datos = [sec(str(i), "AAA1", [("CLAS", [("L", i)])], seccion=i) for i in range(1, 8)]
        res = resolver(datos, Config(ramos=["AAA1"], top=3))
        self.assertEqual(res.total_validas, 7)
        self.assertEqual(len(res.combos), 3)
        puntajes = [c.puntaje for c in res.combos]
        self.assertEqual(puntajes, sorted(puntajes, reverse=True))

    def test_ramo_inexistente(self):
        with self.assertRaises(ValueError):
            resolver([sec("1", "AAA1", [("CLAS", [("L", 1)])])], Config(ramos=["AAA1", "ZZZ9"]))


class TestBloquesSinHorario(unittest.TestCase):
    def test_un_solo_aviso_por_ramo_y_nunca_topa(self):
        datos = [
            sec("1", "AAA1", [("CLAS", [("L", 1)]), ("AYU", [])], seccion=1),
            sec("2", "AAA1", [("CLAS", [("L", 2)])], seccion=2),
            sec("3", "AAA1", [("CLAS", []), ("AYU", [])], seccion=3),
            sec("4", "BBB1", [("CLAS", [("L", 1)])]),
        ]
        res = resolver(datos, Config(ramos=["AAA1", "BBB1"]))
        avisos = [a for a in res.advertencias if a.startswith("AAA1")]
        self.assertEqual(len(avisos), 1)                 # no uno por bloque
        self.assertIn("2 de 3 secciones", avisos[0])
        self.assertIn("NRC 1, 3", avisos[0])
        # sec 1 topa con BBB1 (L1 con L1) y queda fuera; la 2 (L2) y la 3 (sin horario) sirven.
        self.assertEqual(sorted(s.nrc for s in res.viables["AAA1"]), ["2", "3"])
        self.assertEqual(res.total_validas, 2)

    def test_ramo_entero_sin_horario(self):
        datos = [sec("1", "TES1", [("CLAS", [])]), sec("2", "BBB1", [("CLAS", [("L", 1)])])]
        res = resolver(datos, Config(ramos=["TES1", "BBB1"]))
        self.assertEqual(res.total_validas, 1)
        self.assertTrue(any(a.startswith("TES1: buscacursos no le asigna horario") for a in res.advertencias))


class TestBusquedaAproximada(unittest.TestCase):
    def test_con_millones_de_combinaciones_cambia_a_aproximada_y_avisa(self):
        # 8 ramos x 30 secciones sin topes entre sí: 30^8 combinaciones, imposible recorrerlas todas.
        datos = []
        for r in range(8):
            for i in range(30):
                datos.append(
                    sec(f"{r}-{i}", f"R{r}", [("CLAS", [("LMWJV"[r % 5], r + 1)])], seccion=i + 1)
                )
        cfg = Config(ramos=[f"R{r}" for r in range(8)], top=3)
        t0 = time.monotonic()
        res = resolver(datos, cfg)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertFalse(res.completo)
        self.assertTrue(any("aproximada" in a for a in res.advertencias))
        self.assertEqual(len(res.combos), 3)
        self.assertEqual(len({tuple(s.nrc for s in c.secciones) for c in res.combos}), 3)  # sin repetidas
        self.assertGreaterEqual(res.total_validas, 3)
        for r in res.ramos:  # sin conflictos, todas las secciones sirven
            self.assertEqual(len(res.viables[r]), 30)

    def test_aproximada_respeta_las_reglas_duras(self):
        # Hay que sortear topes obligatorios: ninguna opción mostrada puede tener CLAS con CLAS topadas.
        import random
        rnd = random.Random(5)
        datos = []
        for r in range(8):
            for i in range(25):
                datos.append(sec(f"{r}-{i}", f"R{r}", [("CLAS", [(rnd.choice("LMWJV"), rnd.randint(1, 4))])], seccion=i + 1))
        res = resolver(datos, Config(ramos=[f"R{r}" for r in range(8)], top=5))
        self.assertFalse(res.completo)
        self.assertTrue(res.combos)
        for combo in res.combos:
            celdas = [c for s in combo.secciones for b in s.bloques for c in b.celdas]
            self.assertEqual(len(celdas), len(set(celdas)))

    def test_aproximada_marca_secciones_que_no_sirven(self):
        # R0 sec 99 topa (CLAS obligatoria) con la única sección de R1: nunca puede formar parte de una combinación.
        datos = []
        for r in range(8):
            for i in range(30):
                datos.append(sec(f"{r}-{i}", f"R{r}", [("CLAS", [("LMWJV"[r % 5], r + 1)])], seccion=i + 1))
        datos.append(sec("malo", "R0", [("CLAS", [("LMWJV"[1 % 5], 1 + 1)])], seccion=99))  # misma celda que todo R1
        res = resolver(datos, Config(ramos=[f"R{r}" for r in range(8)], top=3))
        self.assertFalse(res.completo)
        self.assertNotIn("malo", [s.nrc for s in res.viables["R0"]])
        self.assertEqual(len(res.viables["R0"]), 30)

    def test_resultado_completo_no_se_marca_incompleto(self):
        datos = [sec("1", "AAA1", [("CLAS", [("L", 1)])])]
        self.assertTrue(resolver(datos, Config(ramos=["AAA1"])).completo)


class TestDatosReales(unittest.TestCase):
    """Usa tests/fixtures/2026-2.json (tus 5 ramos descargados de buscacursos)."""

    RAMOS = ["MAT1620", "QIM100E", "IIC2343", "IIC2233", "IIC2026"]

    @classmethod
    def setUpClass(cls):
        ruta = RAIZ / "tests" / "fixtures" / "2026-2.json"
        cls.datos = json.loads(ruta.read_text(encoding="utf-8"))

    def test_combinaciones_derivadas_a_mano(self):
        # Con CLAS obligatorio y cupos >= 1: QIM100E solo puede ser la sec 3 (las 1 y 2 topan
        # con IIC2026, la 5 y 6 con IIC2233, la 4 no tiene cupos) y eso fuerza IIC2343 sec 1.
        # De MAT1620 sirven 15 de 20 secciones, y IIC2233 tiene sus 5. 15 x 5 = 75.
        res = resolver(self.datos, Config(ramos=self.RAMOS))
        self.assertEqual(res.total_validas, 75)
        self.assertEqual([s.nrc for s in res.viables["QIM100E"]], ["34391"])
        self.assertEqual([s.nrc for s in res.viables["IIC2343"]], ["12462"])
        self.assertEqual(len(res.viables["MAT1620"]), 15)

    def test_coincide_con_fuerza_bruta_independiente(self):
        # Fuerza bruta aparte: con la config por defecto, lo único prohibido es CLAS con CLAS.
        for min_vac in (0, 1, 10):
            res = resolver(self.datos, Config(ramos=self.RAMOS, min_vacantes=min_vac))
            por_ramo = {
                r: [
                    s for s in self.datos
                    if s["sigla"] == r and s["vacantes"]["disponibles"] >= min_vac
                ]
                for r in self.RAMOS
            }

            def celdas_clas(s):
                return {
                    (d, m) for b in s["bloques"] if b["tipo"] == "CLAS" for d, m in b["modulos"]
                }

            validas = 0
            for combo in product(*por_ramo.values()):
                celdas = [celdas_clas(s) for s in combo]
                if all(
                    not (celdas[i] & celdas[j])
                    for i in range(len(celdas)) for j in range(i + 1, len(celdas))
                ):
                    validas += 1
            self.assertEqual(res.total_validas, validas, f"min_vacantes={min_vac}")

    def test_sin_cupos_minimos_se_pierde_la_solucion(self):
        # Exigir 2+ cupos deja a QIM100E sin la sec 3 (tiene 1): no hay solución y se explica.
        res = resolver(self.datos, Config(ramos=self.RAMOS, min_vacantes=2))
        self.assertEqual(res.total_validas, 0)
        self.assertTrue(res.diagnostico)

    def test_ranking_y_salida_de_texto(self):
        res = resolver(self.datos, Config(ramos=self.RAMOS, top=5))
        puntajes = [c.puntaje for c in res.combos]
        self.assertEqual(puntajes, sorted(puntajes, reverse=True))
        for combo in res.combos:
            self.assertEqual([s.sigla for s in combo.secciones], self.RAMOS)
        texto = formatear(res, Config(ramos=self.RAMOS), "2026-2")
        self.assertIn("NRC para inscribir", texto)
        self.assertIn("ALMUERZO", texto)

    def test_ayudantia_de_2343_con_catedra_de_2233_se_tolera_siempre(self):
        res = resolver(self.datos, Config(ramos=self.RAMOS))
        for combo in res.combos:
            tolerados = [
                t for t in combo.topes
                if t.nivel == DA_IGUAL and {t.tipo_a, t.tipo_b} == {"AYU", "CLAS"}
                and {t.sigla_a, t.sigla_b} == {"IIC2343", "IIC2233"}
            ]
            self.assertEqual(len(tolerados), 1)


if __name__ == "__main__":
    unittest.main()
