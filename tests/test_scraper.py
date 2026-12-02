"""Tests del descargador y del armado de JSON (sin red). Ejecutar desde la carpeta del proyecto:

    py -m unittest discover -s tests -v
"""

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scraper"))

from construir_json import agrupar_avisos, construir  # noqa: E402
from descargar import UNIDADES, construir_url, resolver_unidad, trabajos  # noqa: E402
from parser import parsear_html  # noqa: E402

FIXTURE = RAIZ / "tests" / "fixtures" / "IIC2233.html"


def params(url):
    return {k: v[0] for k, v in parse_qs(urlparse(url).query, keep_blank_values=True).items()}


class TestUrls(unittest.TestCase):
    def test_url_por_sigla_es_identica_a_la_que_genera_buscacursos(self):
        # La URL con que se guardó la página real de IIC2233 viene dentro del propio HTML.
        html = FIXTURE.read_text(encoding="utf-8", errors="replace")
        real = re.search(r"saved from url=\(\d+\)(\S+)", html).group(1).split("#")[0]
        self.assertEqual(construir_url("2026-2", "IIC2233"), real)

    def test_unidad_usa_el_campo_escuela_curso_y_no_escuela_estudiante(self):
        p = params(construir_url("2026-2", unidad="6"))
        self.assertEqual(p["cxml_unidad_academica"], "6")   # "Escuela Curso"
        self.assertEqual(p["cxml_escuela"], "TODOS")        # "Escuela Estudiante": no se toca
        self.assertEqual(p["cxml_sigla"], "")

    def test_ids_de_unidades_coinciden_con_los_encabezados_de_resultados(self):
        # En los datos reales: IIC -> Ingeniería, MAT -> Matemáticas, QIM -> Química.
        self.assertEqual(UNIDADES["4"], "Ingeniería")
        self.assertEqual(UNIDADES["6"], "Matemáticas")
        self.assertEqual(UNIDADES["10"], "Química")
        self.assertEqual(len(UNIDADES), 53)


class TestResolverUnidad(unittest.TestCase):
    def test_nombre_sin_tildes_ni_mayusculas(self):
        self.assertEqual(resolver_unidad("matematicas"), "6")
        self.assertEqual(resolver_unidad("  Matemáticas "), "6")
        self.assertEqual(resolver_unidad("INGENIERÍA"), "4")

    def test_numero(self):
        self.assertEqual(resolver_unidad("4"), "4")

    def test_inexistente_sugiere(self):
        with self.assertRaises(ValueError) as ctx:
            resolver_unidad("computacion")
        self.assertIn("Ing Matemática y Computacional", str(ctx.exception))

    def test_ambiguo_no_adivina(self):
        # "ing" calza como parte de varias unidades: no debe elegir una a ciegas, solo sugerir.
        self.assertEqual(resolver_unidad("quimica"), "10")   # exacta: sí resuelve
        with self.assertRaises(ValueError) as ctx:
            resolver_unidad("ing")
        mensaje = str(ctx.exception)
        self.assertIn("Ingeniería (4)", mensaje)
        self.assertIn("Ingeniería Biológica y Médica (18)", mensaje)

    def test_trabajos(self):
        lista = trabajos("2026-2", ["mat1620"], ["6"])
        self.assertEqual([t[0] for t in lista], ["MAT1620.html", "unidad_6.html"])


class TestParserHorarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = FIXTURE.read_text(encoding="utf-8", errors="replace")

    def test_horario_vacio_es_sin_horario_y_no_es_un_error(self):
        # En buscacursos real, hay bloques con el horario vacío (":"). Antes salían como 2279 advertencias.
        res = parsear_html(self.html.replace("M:4", ":", 1))
        self.assertEqual(res.advertencias, [])
        self.assertEqual(res.bloques_sin_horario, ["IIC2233 NRC 12431"])
        sec1 = next(s for s in res.secciones if s["nrc"] == "12431")
        ayu = next(b for b in sec1["bloques"] if b["tipo"] == "AYU")
        self.assertEqual(ayu["modulos"], [])
        self.assertEqual(ayu["raw"], ":")
        self.assertEqual(len(sec1["bloques"]), 2)   # el bloque se conserva

    def test_formato_desconocido_sigue_avisando(self):
        res = parsear_html(self.html.replace("J:5,6", "XYZ", 1))
        self.assertEqual(res.bloques_sin_horario, [])
        self.assertEqual(res.advertencias, ["IIC2233 NRC 12431: horario no entendido 'XYZ' (CLAS)"])

    def test_agrupar_avisos_cuenta_y_da_un_ejemplo(self):
        avisos = [
            "AAA1 NRC 1: horario no entendido 'XYZ' (CLAS)",
            "BBB2 NRC 2: horario no entendido 'XYZ' (CLAS)",
            "CCC3 NRC 3: tipo de bloque desconocido 'ZZZ'",
            "fila con 5 columnas, se esperaban 18",
        ]
        grupos = agrupar_avisos(avisos)
        self.assertEqual(grupos[0], (2, "horario no entendido 'XYZ' (CLAS)", "AAA1 NRC 1"))
        self.assertEqual(len(grupos), 3)
        self.assertIn((1, "fila con 5 columnas, se esperaban 18", ""), grupos)


class TestConstruir(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.html = self.tmp / "html" / "2026-2"
        self.html.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def construir(self):
        mensajes = []
        r = construir("2026-2", self.tmp / "html", self.tmp / "data", log=mensajes.append)
        return r, mensajes

    def test_archivo_por_sigla_y_por_unidad_se_deduplican_por_nrc(self):
        shutil.copy(FIXTURE, self.html / "IIC2233.html")
        shutil.copy(FIXTURE, self.html / "unidad_4.html")   # la misma página, vista como "toda la unidad"
        r, _ = self.construir()
        self.assertEqual(len(r["secciones"]), 5)            # no 10
        self.assertEqual(len({s["nrc"] for s in r["secciones"]}), 5)
        guardado = json.loads(r["destino"].read_text(encoding="utf-8"))
        self.assertEqual(len(guardado), 5)

    def test_archivo_de_sigla_ignora_otras_siglas(self):
        shutil.copy(FIXTURE, self.html / "MAT1620.html")    # contenido de IIC2233 bajo otro nombre
        r, mensajes = self.construir()
        self.assertEqual(r["secciones"], [])
        self.assertEqual(r["vacios"], ["MAT1620"])
        self.assertTrue(any("vacío" in m for m in mensajes))

    def test_unidad_sin_resultados_se_avisa(self):
        (self.html / "unidad_9.html").write_text("<html><body>Sin resultados</body></html>", encoding="utf-8")
        shutil.copy(FIXTURE, self.html / "unidad_4.html")
        r, mensajes = self.construir()
        self.assertEqual(r["vacios"], ["unidad_9"])
        self.assertEqual(len(r["secciones"]), 5)
        self.assertTrue(any("unidad_9" in m and "vacío" in m for m in mensajes))

    def test_guarda_la_fecha_de_descarga_de_los_datos(self):
        import os
        a, b = self.html / "IIC2233.html", self.html / "unidad_4.html"
        shutil.copy(FIXTURE, a)
        shutil.copy(FIXTURE, b)
        os.utime(a, (1_700_000_000, 1_700_000_000))   # 14/11/2023
        os.utime(b, (1_700_100_000, 1_700_100_000))   # un poco después
        r, _ = self.construir()
        meta = json.loads((self.tmp / "data" / "2026-2.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["secciones"], 5)
        self.assertEqual(meta["ramos"], 1)
        # el HTML más reciente pisó al otro por NRC, así que todos los datos vienen de ese archivo
        self.assertEqual(meta["datos_mas_antiguos"], meta["datos_mas_recientes"])
        self.assertEqual(r["meta"], meta)

    def test_secciones_sin_horario_se_cuentan_aparte_de_los_avisos(self):
        texto = FIXTURE.read_text(encoding="utf-8", errors="replace")
        (self.html / "unidad_4.html").write_text(texto.replace("M:4", ":"), encoding="utf-8")  # secs 1 y 2
        r, mensajes = self.construir()
        self.assertEqual(sorted(r["sin_horario"]), ["IIC2233 NRC 12431", "IIC2233 NRC 15428"])
        self.assertEqual(r["avisos"], [])
        self.assertFalse(any("ADVERTENCIA" in m for m in mensajes))   # ya no se imprime una línea por aviso
        self.assertEqual(len(r["secciones"]), 5)                      # nada se pierde

    def test_sin_html_da_error_claro(self):
        with self.assertRaises(FileNotFoundError):
            self.construir()

    def test_el_archivo_mas_reciente_pisa_al_anterior(self):
        import os
        viejo, nuevo = self.html / "unidad_4.html", self.html / "IIC2233.html"
        texto = FIXTURE.read_text(encoding="utf-8", errors="replace")
        viejo.write_text(texto.replace("Middleton", "Viejo"), encoding="utf-8")
        nuevo.write_text(texto.replace("Middleton", "Nuevo"), encoding="utf-8")
        os.utime(viejo, (1_000_000, 1_000_000))
        os.utime(nuevo, (2_000_000, 2_000_000))
        r, _ = self.construir()
        profes = {s["profesor"] for s in r["secciones"]}
        self.assertTrue(any("Nuevo" in p for p in profes))
        self.assertFalse(any("Viejo" in p for p in profes))

    def test_json_grande_se_guarda_compacto(self):
        import construir_json
        original = construir_json.UMBRAL_COMPACTO
        construir_json.UMBRAL_COMPACTO = 3
        try:
            shutil.copy(FIXTURE, self.html / "IIC2233.html")
            r, _ = self.construir()
        finally:
            construir_json.UMBRAL_COMPACTO = original
        self.assertTrue(r["compacto"])
        self.assertNotIn("\n", r["destino"].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
