"""Busca las mejores combinaciones de horario según config.json.

Uso:
    py solver/buscar.py                  (usa ./config.json)
    py solver/buscar.py otra_config.json
    py solver/buscar.py --top 20
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from motor import Config, resolver
from mostrar import formatear


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # consola de Windows

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", nargs="?", default="config.json")
    ap.add_argument("--top", type=int, help="cuántas opciones mostrar (pisa lo de config.json)")
    args = ap.parse_args()

    ruta = Path(args.config).resolve()
    try:
        crudo = json.loads(ruta.read_text(encoding="utf-8"))
        semestre = crudo.pop("semestre")
        if args.top:
            crudo["top"] = args.top
        cfg = Config.desde_dict(crudo)
        datos = json.loads((ruta.parent / "data" / f"{semestre}.json").read_text(encoding="utf-8"))
        resultado = resolver(datos, cfg)
    except KeyError as e:
        print(f"Error: falta la clave {e} en {ruta.name}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    print(formatear(resultado, cfg, semestre))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
