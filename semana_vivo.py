#!/usr/bin/env python3
"""Tu semana en vivo (17-12-2026): anota lo que suena en tu cuenta con el permiso «escuchado recientemente» de Spotify y calcula los
últimos 7 días. Spotify devuelve las últimas 50 reproducciones; anotando cada 10 minutos no se pierde ninguna (paginado con after y
sin duplicados por la hora exacta de reproducción). Registro: escuchas_vivo.jsonl, que solo crece.
Términos de Spotify: estos datos no alimentan modelos de IA, así que no entran al motor de DJ Claude ni se le pasan a Claude;
solo los calcula y muestra este programa.
Uso: python3 semana_vivo.py            anota y muestra cuántas lleva (sin títulos)
"""
import collections, datetime as dt, json, os, sys
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import spotify_api as sp  # noqa: E402

LOG = os.path.join(AQUI, "escuchas_vivo.jsonl")
CR = ZoneInfo("America/Costa_Rica")


def _leer():
    if not os.path.exists(LOG): return []
    return [json.loads(l) for l in open(LOG, encoding="utf-8") if l.strip()]


def registrar():
    filas = _leer(); vistos = {f["played_at"] for f in filas}
    ultimo = max((dt.datetime.fromisoformat(f["played_at"].replace("Z", "+00:00")) for f in filas), default=None)
    ruta = "/me/player/recently-played?limit=50" + (f"&after={int(ultimo.timestamp() * 1000)}" if ultimo else "")
    nuevas, r = [], sp.api("GET", ruta)
    for it in r.get("items", []):
        t, pa = it.get("track") or {}, it.get("played_at")
        if not pa or pa in vistos or not t.get("id"): continue
        vistos.add(pa)
        nuevas.append({"played_at": pa, "id": t["id"], "titulo": t.get("name"), "artistas": [a.get("name") for a in t.get("artists", [])],
                       "ms": t.get("duration_ms") or 0, "contexto": (it.get("context") or {}).get("uri")})
    if nuevas:
        with open(LOG, "a", encoding="utf-8") as f:
            for n in sorted(nuevas, key=lambda x: x["played_at"]): f.write(json.dumps(n, ensure_ascii=False) + "\n")
    return len(nuevas)


def resumen(dias=7):
    ahora = dt.datetime.now(CR); desde = (ahora - dt.timedelta(days=dias - 1)).date()
    filas = [dict(f, _t=dt.datetime.fromisoformat(f["played_at"].replace("Z", "+00:00")).astimezone(CR)) for f in _leer()]
    sem = [f for f in filas if f["_t"].date() >= desde]
    por_dia = collections.OrderedDict(((desde + dt.timedelta(days=k)).isoformat(), 0) for k in range(dias))
    for f in sem: por_dia[f["_t"].date().isoformat()] += 1
    art = collections.Counter(a for f in sem for a in f["artistas"][:1])
    can = collections.Counter((f["titulo"], (f["artistas"] or [""])[0]) for f in sem)
    horas = collections.Counter(f["_t"].hour for f in sem)
    primero = min((f["_t"] for f in filas), default=None)
    return {"desde_registro": primero.isoformat(timespec="minutes") if primero else None, "dias": dias,
            "canciones": len(sem), "minutos": round(sum(f["ms"] for f in sem) / 60000), "distintas": len({f["id"] for f in sem}),
            "por_dia": [{"fecha": k, "n": v} for k, v in por_dia.items()],
            "artistas": [{"nombre": a, "n": n} for a, n in art.most_common(5)],
            "canciones_top": [{"titulo": t, "artista": a, "n": n} for (t, a), n in can.most_common(5)],
            "hora_pico": horas.most_common(1)[0][0] if horas else None,
            "actualizado": ahora.isoformat(timespec="minutes")}


if __name__ == "__main__":
    n = registrar(); r = resumen()
    print(json.dumps({"nuevas": n, "canciones_7_dias": r["canciones"], "minutos": r["minutos"], "desde_registro": r["desde_registro"]}, ensure_ascii=False))
