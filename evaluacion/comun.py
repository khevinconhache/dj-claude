"""Base común de la evaluación de la Cabina de los Tomos.

Carga los eventos crudos del historial extendido uno por uno (sin agregar), aplica el filtro del
otras personas, los corta en sesiones y deja todo listo para un corte temporal. Las claves de canción usan
el mismo criterio que etapa1_agregar.py (identidad por URI y, si no, título + artista normalizados),
así que se cruzan con trabajo/etapa1.json sin pérdida.
"""
import collections, datetime as dt, glob, json, math, os, re, sys, unicodedata

DJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(DJ)
sys.path.insert(0, DJ)
import filtro_dispositivos  # noqa: E402
from configuracion import ruta  # noqa: E402
HIST = os.environ.get("HIST") or ruta("historial")

CR = dt.timezone(dt.timedelta(hours=-6))
EPOCH = dt.date(2014, 1, 1)
INTENCION = {"clickrow", "playbtn", "clickside", "uriopen", "backbtn"}


def norm(s):
    s = (s or "").lower().strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s+-\s+(\d{4}\s+)?(remaster(ed)?|remasterizado|mono|stereo|live|en vivo|single version|radio edit).*$", "", s)
    s = re.sub(r"[\"'’`´.,!¡?¿()\[\]]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


class Ev:
    __slots__ = ("fin", "ini", "dia", "mes", "key", "artista", "ms", "rs", "re", "shuffle", "skip", "offline", "plat", "uri", "sesion")


def cargar_eventos():
    """Devuelve (tus eventos en orden, uri2key, excluidos)."""
    musica = []
    for f in sorted(glob.glob(os.path.join(HIST, "Streaming_History_Audio_*.json"))):
        for r in json.load(open(f)):
            if r.get("spotify_track_uri"):
                musica.append(r)
    musica.sort(key=lambda r: r["ts"])
    excluir, _, _ = filtro_dispositivos.clasificar(musica)
    uri2key, evs = {}, []
    for i, r in enumerate(musica):
        uri = r["spotify_track_uri"]
        key = uri2key.get(uri) or (norm(r["master_metadata_track_name"]) + "\x00" + norm(r["master_metadata_album_artist_name"]))
        uri2key[uri] = key
        if i in excluir:
            continue
        e = Ev()
        fin = dt.datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        e.fin = fin.timestamp(); e.ini = e.fin - r["ms_played"] / 1000
        loc = fin.astimezone(CR)
        e.dia = (loc.date() - EPOCH).days; e.mes = (loc.year - 2014) * 12 + loc.month - 1
        e.key = key; e.artista = r["master_metadata_album_artist_name"] or ""; e.ms = r["ms_played"]
        e.rs = r.get("reason_start") or ""; e.re = r.get("reason_end") or ""
        e.shuffle = bool(r.get("shuffle")); e.skip = bool(r.get("skipped")) or (e.re == "fwdbtn" and e.ms < 30000)
        e.offline = bool(r.get("offline")); e.plat = r.get("platform") or ""; e.uri = uri
        evs.append(e)
    # sesiones: menos de 30 min entre el fin de una y el inicio de la siguiente
    s, prev = 0, None
    for e in evs:
        if prev is not None and e.ini - prev > 1800:
            s += 1
        e.sesion = s; prev = e.fin
    return evs, uri2key, excluir


def dia_de(fecha):
    return (dt.date.fromisoformat(fecha) - EPOCH).days


def cargar_base():
    """etapa1.json (canciones, tomos con fechas, rasgos) y géneros por artista."""
    d = json.load(open(os.path.join(DJ, "trabajo", "etapa1.json")))
    gen = {}
    for f in sorted(glob.glob(os.path.join(DJ, "trabajo", "generos_*.tsv"))):
        for l in open(f, encoding="utf-8").read().splitlines()[1:]:
            p = l.split("\t")
            if len(p) >= 5:
                gen[p[0]] = [t for t in p[1].split(",") if t and t != "?"]
    return d, gen


FAM = {"reggaeton": 0, "trap_latino": 0, "hiphop": 1, "trap": 1, "rap_es": 1, "rnb": 2, "soul_funk": 2, "pop": 3, "pop_latino": 3,
       "indie": 4, "alt_es": 4, "rock": 5, "rock_es": 5, "cantautor": 6, "folk": 6, "balada": 6, "tropical": 6, "regional_mx": 6,
       "brasil": 6, "clasica": 7, "jazz": 7}
FAMN = ["Urbano latino", "Hip hop y rap", "R&B y soul", "Pop", "Indie y alternativo", "Rock", "Cantautor y raíces", "Clásica y jazz", "Otros"]


def familia(tags):
    return FAM.get(tags[0], 8) if tags else 8


# ---------- métricas de ranking ----------
def precision_at(rank, rel, k):
    return sum(1 for x in rank[:k] if x in rel) / k if k else 0


def recall_at(rank, rel, k):
    return sum(1 for x in rank[:k] if x in rel) / len(rel) if rel else 0


def ndcg_at(rank, gain, k):
    dcg = sum(gain.get(x, 0) / math.log2(i + 2) for i, x in enumerate(rank[:k]))
    ideal = sorted(gain.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0
