// Descarga las secciones 2027-1 desde Banner UC a un CSV.
// Pegar en la consola (F12) estando en registration9.uc.cl, página "Buscar curso".
(async () => {
  // Deja [] para bajar todo, o pon siglas o materias: ["IIC2133", "MAT"]
  const BUSCAR = [];
  const TERMINO = "202720";
  const BASE = "/StudentRegistrationSsb/ssb";

  const token = document.querySelector('meta[name="synchronizerToken"]')?.content;
  const cabeceras = token ? { "X-Synchronizer-Token": token } : {};
  const pausa = () => new Promise((r) => setTimeout(r, 1000));

  async function pedir(ruta, opciones = {}) {
    const r = await fetch(BASE + ruta, {
      credentials: "same-origin",
      ...opciones,
      headers: { ...cabeceras, ...opciones.headers },
    });
    if (!r.ok) throw new Error(`${ruta} respondió ${r.status}`);
    return r;
  }

  const limpiar = (s) => {
    const t = document.createElement("textarea"); // decodifica &amp;, &#39;, etc.
    t.innerHTML = s ?? "";
    return t.value;
  };
  const DIAS = [["monday", "L"], ["tuesday", "M"], ["wednesday", "W"],
    ["thursday", "J"], ["friday", "V"], ["saturday", "S"], ["sunday", "D"]];
  const bloque = ({ meetingTime: m = {} }) => [
    DIAS.filter(([d]) => m[d]).map(([, l]) => l).join("-"),
    m.beginTime && `${m.beginTime}-${m.endTime}`,
    m.meetingTypeDescription || m.meetingType,
    [m.building, m.room].filter(Boolean).join(" "),
  ].filter(Boolean).join(" ");

  const secciones = new Map();
  try {
    await pedir("/term/search?mode=courseSearch", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ term: TERMINO }),
    });

    for (const texto of BUSCAR.length ? BUSCAR : [""]) {
      // Banner recuerda la búsqueda anterior: hay que limpiarla
      await pedir("/courseSearch/resetDataForm", { method: "POST" });
      await pedir("/classSearch/resetDataForm", { method: "POST" });
      let desde = 0, total = 1;
      while (desde < total) {
        const q = new URLSearchParams({ txt_term: TERMINO, pageOffset: desde, pageMaxSize: 500 });
        if (texto) q.set(texto.length > 4 ? "txt_subjectcoursecombo" : "txt_subject", texto.toUpperCase());
        const json = await (await pedir("/searchResults/searchResults?" + q)).json();
        if (!json.data?.length) break;
        total = json.totalCount;
        desde += json.data.length;
        for (const s of json.data) {
          secciones.set(s.courseReferenceNumber, {
            NRC: s.courseReferenceNumber,
            Sigla: s.subjectCourse,
            Seccion: s.sequenceNumber,
            Nombre: limpiar(s.courseTitle),
            Profesor: limpiar((s.faculty || []).map((f) => f.displayName).join("; ")),
            Campus: limpiar(s.campusDescription),
            Creditos: s.creditHours ?? s.creditHourLow,
            Vacantes: s.maximumEnrollment,
            Disponibles: s.seatsAvailable,
            Horario: limpiar((s.meetingsFaculty || []).map(bloque).join(" | ")),
          });
        }
        console.log(`${texto || "todo"}: ${desde} de ${total}`);
        await pausa();
      }
    }
  } catch (error) {
    console.error("Se detuvo:", error.message);
  }

  if (!secciones.size) {
    console.warn("No llegó ningún curso. Copia los mensajes de esta consola.");
    return;
  }
  const filas = [...secciones.values()];
  const celda = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csv = [Object.keys(filas[0]), ...filas.map(Object.values)]
    .map((f) => f.map(celda).join(",")).join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" }));
  a.download = "horario_2027-1.csv";
  a.click();
  console.log(`Listo: ${filas.length} secciones`);
})();
