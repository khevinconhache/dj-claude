#!/usr/bin/env python3
"""Lo que DJ Claude armó en los últimos 7 días, para el bloque «Tu semana» de la vista Hoy.

Lee setlists/AAAA-MM-DD_contexto_*.json (canciones con id) y setlists/AAAA-MM-DD_dj_claude.md
(setlist y descubrimiento del día, por sus enlaces de Spotify). Escribe semana.json con solo fechas,
nombres de lista e ids: la página calcula canciones, minutos, artistas y géneros con su propio archivo.
No cuenta lo que escuchaste (el historial llega hasta el último export): cuenta lo que DJ Claude te dio.

Uso: python3 semana_dj.py [AAAA-MM-DD hasta, por omisión hoy en Costa Rica] [salida, por omisión ~/DJ-CLAUDE-CABINA/semana.json]
"""
import datetime as dt
import json
import pathlib
import re
import sys
from zoneinfo import ZoneInfo

AQUI = pathlib.Path(__file__).resolve().parent
SETLISTS = AQUI / "setlists"
hasta = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.datetime.now(ZoneInfo("America/Costa_Rica")).date()
salida = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path.home() / "DJ-CLAUDE-CABINA" / "semana.json"
ENLACE = re.compile(r"open\.spotify\.com/track/([A-Za-z0-9]{22})")

dias = []
for k in range(6, -1, -1):
    f = hasta - dt.timedelta(days=k)
    listas = []
    md = SETLISTS / f"{f.isoformat()}_dj_claude.md"
    if md.exists():
        texto = md.read_text(encoding="utf-8")
        partes = re.split(r"^## ", texto, flags=re.M)
        for p in partes:
            if p.startswith("Setlist del") or p.startswith("Descubrimiento del"):
                cuerpo = p.split("Enlaces para pegar", 1)[0]
                ids = list(dict.fromkeys(ENLACE.findall(cuerpo)))
                if ids:
                    listas.append({"nombre": "Setlist del día" if p.startswith("Setlist") else "Descubrimiento del día", "ids": ids})
    for js in sorted(SETLISTS.glob(f"{f.isoformat()}_contexto_*.json")):
        try:
            d = json.loads(js.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        ids = [c.get("id") for c in d.get("canciones", []) if isinstance(c, dict) and c.get("id")]
        if ids:
            nombre = str(d.get("titulo") or js.stem).split(" · ")[0]
            listas.append({"nombre": nombre, "ids": ids})
    dias.append({"fecha": f.isoformat(), "listas": listas})

out = {"generado": hasta.isoformat(), "dias": dias}
salida.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"{salida}: {sum(len(d['listas']) for d in dias)} listas, {sum(len(l['ids']) for d in dias for l in d['listas'])} canciones del {dias[0]['fecha']} al {dias[-1]['fecha']}")
for d in dias:
    print(" ", d["fecha"], "·", ", ".join(f"{l['nombre']} ({len(l['ids'])})" for l in d["listas"]) or "nada")
