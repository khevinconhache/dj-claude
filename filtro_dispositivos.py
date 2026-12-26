"""Separa del historial las reproducciones que no son tuyas, cuando otras personas usaron tu cuenta.

1. Dispositivos ajenos (exclusión completa): los que en config.json aparecen en «ajenos», por el nombre exacto que
   Spotify anota en `platform`.
2. Bots o servidores (exclusión completa): «bots».
3. Dispositivos compartidos, como un televisor (decisión por sesión): «compartidos». Cada sesión (reproducciones
   separadas por menos de 30 min) se asigna a quien tenga más artistas «firma» en ella; los empates quedan como tuyos.

Los artistas «firma» salen solo de dispositivos seguros de cada quien: un artista es firma de una persona si tiene al
menos 3 reproducciones allí y su peso relativo es más de 4 veces el que tiene en los dispositivos de la otra.
"""
import collections
import datetime as dt

from configuracion import CONF

AJENOS = CONF.get("ajenos", {})               # plataforma exacta -> nombre para mostrar
BOT = CONF.get("bots", {})
COMPARTIDOS = CONF.get("compartidos", {})     # trozo del nombre de la plataforma -> nombre para mostrar
PROPIOS = CONF.get("propios", [])             # trozos del nombre de tus dispositivos


def es_propio(p):
    return any(x in p for x in PROPIOS)


def es_compartido(r):
    return any(x in (r["platform"] or "") for x in COMPARTIDOS)


def nombre_compartido(p):
    return next(n for x, n in COMPARTIDOS.items() if x in p)


def clasificar(rows):
    """rows: registros de música ordenados por ts. Devuelve (set de índices a excluir, auditoría)."""
    K, B = collections.Counter(), collections.Counter()
    for r in rows:
        if r["ms_played"] < 30000 or r["ts"] < CONF.get("filtro_desde", "2014"):
            continue
        a = r["master_metadata_album_artist_name"]
        if es_propio(r["platform"] or ""):
            K[a] += 1
        elif r["platform"] in AJENOS:
            B[a] += 1
    tK, tB = sum(K.values()) or 1, sum(B.values()) or 1

    def firma(a):
        k, b = K[a] / tK, B[a] / tB
        if B[a] >= 3 and b > 4 * k:
            return -1
        if K[a] >= 3 and k > 4 * b:
            return 1
        return 0

    excl = set()
    aud = collections.defaultdict(lambda: dict(registros=0, repr=0, ms=0, desde="9", hasta="0",
                                               artistas=collections.Counter(), criterio=""))

    def anotar(i, r, nombre, criterio):
        excl.add(i)
        x = aud[nombre]
        x["registros"] += 1
        x["ms"] += r["ms_played"]
        x["desde"] = min(x["desde"], r["ts"][:10])
        x["hasta"] = max(x["hasta"], r["ts"][:10])
        x["criterio"] = criterio
        if r["ms_played"] >= 30000:
            x["repr"] += 1
            x["artistas"][r["master_metadata_album_artist_name"]] += 1

    sesiones = collections.defaultdict(list)
    ultimo = {}
    for i, r in enumerate(rows):
        p = r["platform"] or ""
        if p in AJENOS:
            anotar(i, r, AJENOS[p], "dispositivo de otra persona")
        elif p in BOT:
            anotar(i, r, BOT[p], "bot o servidor")
        elif es_compartido(r):
            t = dt.datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%SZ")
            prev = ultimo.get(p)
            sid = prev[1] if prev and (t - prev[0]).total_seconds() < 1800 else (p, i)
            ultimo[p] = (t, sid)
            sesiones[sid].append(i)
    conservadas = collections.Counter()
    for sid, idx in sesiones.items():
        s = sum(firma(rows[i]["master_metadata_album_artist_name"]) for i in idx if rows[i]["ms_played"] >= 30000)
        nombre = nombre_compartido(sid[0])
        if s < 0:
            for i in idx:
                anotar(i, rows[i], nombre + ": sesiones de otra persona", "sesión con mayoría de artistas de otra persona")
        else:
            conservadas[nombre] += len(idx)
    return excl, aud, conservadas
