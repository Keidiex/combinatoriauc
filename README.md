# Calculador de Horarios UC

[![Abrir en Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://combinatoriauc.streamlit.app/)

Aplicación web para armar y filtrar combinaciones de horarios sin topes de módulos ni evaluaciones utilizando la oferta académica de Buscacursos UC.

**[Ir directo al Combinador de Horarios UC](https://combinatoriauc.streamlit.app/)**

---

## Que se puede hacer????
* **Búsqueda por sigla o nombre:** Agrega los ramos que quieres tomar en el semestre actual.
* **Detección automática de topes:** Descarta combinaciones con cruces de horario en cátedras, ayudantías, laboratorios o pruebas.
* **Filtros personalizados:** Permite darle prioridad a profesores que quieras, o si quieres tirar una ayudantia por ir a catedra, puedes hacerlo aqui y lo calcula por ti.

## 📂 Estructura del proyecto
* `app.py`: Interfaz principal desarrollada en Streamlit.
* `solver/`: Motor de combinatoria, validación de topes y visualización de horarios.
* `scraper/`: Scripts para descargar y procesar la oferta académica desde Buscacursos UC.
* `data/`: Archivos JSON procesados por semestre (ej. `2026-2.json`).
* `abrir.bat`: Acceso rápido para ejecutar la app de forma local en Windows.
