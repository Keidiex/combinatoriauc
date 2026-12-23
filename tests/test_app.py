"""Tests de la interfaz con el probador headless de Streamlit.

Requiere streamlit instalado (si no, los tests se omiten). Ejecutar desde la carpeta del proyecto:

    py -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "solver"))

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover
    AppTest = None

from vista import colores_ramos, grilla_html, texto_bloque, texto_fecha_datos  # noqa: E402
from motor import Config, resolver  # noqa: E402
import json  # noqa: E402


def sec_vacia():
    return {
        "nrc": "1", "sigla": "AAA1", "seccion": 1, "nombre": "", "profesor": "X",
        "vacantes": {"total": 1, "disponibles": 1},
        "bloques": [
            {"tipo": "CLAS", "modulos": [], "sala": "", "raw": ":"},
            {"tipo": "AYU", "modulos": [["J", 5]], "sala": "", "raw": "J:5"},
        ],
    }


def abrir():
    return AppTest.from_file(str(RAIZ / "app.py"), default_timeout=60).run()


def metrica(at, nombre):
    return next(m.value for m in at.metric if m.label == nombre)


def selectbox(at, etiqueta):
    return next(s for s in at.selectbox if s.label == etiqueta)


@unittest.skipIf(AppTest is None, "streamlit no está instalado")
class TestApp(unittest.TestCase):
    def test_arranque_con_los_ramos_de_config(self):
        at = abrir()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(metrica(at, "Combinaciones válidas"), "75")
        self.assertEqual(len(at.tabs), 5)

    def test_cupos_minimos_sin_solucion_explica_por_que(self):
        at = abrir()
        next(n for n in at.number_input if n.label == "Cupos mínimos por sección").set_value(2).run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any("ninguna combinación" in e.value for e in at.error))
        self.assertFalse(at.tabs)

    def test_ayudantias_obligatorias_dejan_menos_o_ninguna_opcion(self):
        at = abrir()
        selectbox(at, "Ayudantía (AYU)").set_value("Obligatorio").run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any("ninguna combinación" in e.value for e in at.error))

    def test_excepcion_por_ramo(self):
        at = abrir()
        # La ayudantía de IIC2343 (J5) topa con la cátedra de IIC2233: si es obligatoria, no hay solución.
        selectbox(at, "IIC2343 · Ayudantía (AYU)").set_value("Obligatorio").run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any("ninguna combinación" in e.value for e in at.error))

    def test_profesor_preferido_cambia_la_primera_opcion(self):
        at = abrir()
        pref = next(m for m in at.multiselect if m.key == "pref_IIC2233")
        pref.set_value(["Concha Daniela"]).run()
        self.assertEqual(len(at.exception), 0)
        primera = at.tabs[0]
        self.assertTrue(any("Concha Daniela" in str(d.value.to_dict()) for d in primera.dataframe))

    def test_preferido_y_evitado_a_la_vez_avisa(self):
        at = abrir()
        next(m for m in at.multiselect if m.key == "pref_IIC2233").set_value(["Concha Daniela"])
        next(m for m in at.multiselect if m.key == "evit_IIC2233").set_value(["Concha Daniela"]).run()
        self.assertTrue(any("se anulan" in w.value for w in at.warning))

    def test_sin_ramos_no_falla(self):
        at = abrir()
        at.multiselect[0].set_value([]).run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any("al menos un ramo" in i.value for i in at.sidebar.info))


@unittest.skipIf(AppTest is None, "streamlit no está instalado")
class TestFechaDeDatos(unittest.TestCase):
    def test_muestra_la_fecha_y_el_meta_no_aparece_como_semestre(self):
        ruta = RAIZ / "data" / "2026-2.meta.json"
        existia = ruta.exists()
        previo = ruta.read_text(encoding="utf-8") if existia else None
        ruta.write_text(
            json.dumps({"datos_mas_antiguos": "2026-12-01T16:50", "datos_mas_recientes": "2026-12-01T17:10"}),
            encoding="utf-8",
        )
        try:
            at = abrir()
            self.assertEqual(len(at.exception), 0)
            self.assertNotIn("2026-2.meta", selectbox(at, "Semestre").options)
            self.assertTrue(any("descargados el 01/12/2026 16:50" in c.value for c in at.caption))
        finally:
            if existia:
                ruta.write_text(previo, encoding="utf-8")
            else:
                ruta.unlink()


class TestVista(unittest.TestCase):
    def test_texto_de_bloque_sin_horario(self):
        datos = [sec_vacia()]
        res = resolver(datos, Config(ramos=["AAA1"]))
        bloques = res.combos[0].secciones[0].bloques
        self.assertEqual(texto_bloque(bloques[0]), "CLAS sin horario")
        self.assertEqual(texto_bloque(bloques[1]), "AYU J:5")

    def test_texto_fecha_de_datos(self):
        self.assertIsNone(texto_fecha_datos(None))
        self.assertIsNone(texto_fecha_datos({}))
        un_dia = {"datos_mas_antiguos": "2026-12-01T16:50", "datos_mas_recientes": "2026-12-01T17:10"}
        self.assertEqual(texto_fecha_datos(un_dia), "Datos de buscacursos descargados el 01/12/2026 16:50")
        varios = {"datos_mas_antiguos": "2026-11-20T10:00", "datos_mas_recientes": "2026-12-01T17:10"}
        self.assertIn("entre el 20/11/2026 10:00 y el 01/12/2026 17:10", texto_fecha_datos(varios))

    @classmethod
    def setUpClass(cls):
        datos = json.loads((RAIZ / "tests" / "fixtures" / "2026-2.json").read_text(encoding="utf-8"))
        cls.ramos = ["MAT1620", "QIM100E", "IIC2343", "IIC2233", "IIC2026"]
        cls.res = resolver(datos, Config(ramos=cls.ramos, top=1))

    def test_marca_el_tope_tolerado_y_usa_un_color_por_ramo(self):
        colores = colores_ramos(self.ramos)
        self.assertEqual(len({c[0] for c in colores.values()}), 5)
        html = grilla_html(self.res.combos[0].secciones, colores)
        self.assertEqual(html.count("TOPE"), 1)          # el J5 de IIC2343 AYU con IIC2233 CLAS
        self.assertIn("A L M U E R Z O", html)
        self.assertIn("dashed", html)                    # las ayudantías 'me da lo mismo'
        for sigla in self.ramos:
            self.assertIn(sigla, html)

    def test_escapa_html_en_las_salas(self):
        datos = [{
            "nrc": "1", "sigla": "AAA1", "seccion": 1, "nombre": "", "profesor": "X",
            "vacantes": {"total": 1, "disponibles": 1},
            "bloques": [{"tipo": "CLAS", "modulos": [["L", 1]], "sala": "<script>x</script>", "raw": ""}],
        }]
        res = resolver(datos, Config(ramos=["AAA1"]))
        html = grilla_html(res.combos[0].secciones, colores_ramos(["AAA1"]))
        self.assertNotIn("<script>", html)


if __name__ == "__main__":
    unittest.main()
