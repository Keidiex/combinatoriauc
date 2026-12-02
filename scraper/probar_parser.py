"""Uso: python probar_parser.py archivo.html salida.json"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from parser import parsear_archivo

if len(sys.argv) != 3:
    sys.exit("uso: python probar_parser.py archivo.html salida.json")

res = parsear_archivo(sys.argv[1])

for s in res.secciones:
    bloques = " | ".join(f"{b['tipo']} {b['raw']}" for b in s["bloques"])
    print(f"{s['sigla']} sec {s['seccion']} NRC {s['nrc']:>6}  {s['profesor']:<26} {bloques}")

for a in res.advertencias:
    print("ADVERTENCIA:", a)

Path(sys.argv[2]).write_text(
    json.dumps(res.secciones, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(f"\n{len(res.secciones)} secciones -> {sys.argv[2]}")
