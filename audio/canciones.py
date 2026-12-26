"""Lista de canciones de la cabina para el análisis de audio (audio/canciones.tsv).

Una fila por canción de dj_datos.json, con lo que hace falta para buscarla en Deezer y para validar:
índice en T, id de Spotify, título, artista, reproducciones, duración estimada y, si existen, los rasgos
de Spotify (energía, bailabilidad, valencia, tempo, acústica, tono y modo). La duración es la mediana de
las reproducciones completas del historial extendido.
Uso: python3 audio/canciones.py
"""
import collections, glob, json, os, sys
AQUI = os.path.dirname(os.path.abspath(__file__))
DJ = os.path.dirname(AQUI)
sys.path.insert(0, DJ)
from configuracion import ruta  # noqa: E402
HIST = os.environ.get("HIST") or ruta("historial")

D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8"))
A = [a[0] for a in D["A"]]
dur = collections.defaultdict(list)
for f in glob.glob(os.path.join(HIST, "*Audio*.json")):
    for e in json.load(open(f, encoding="utf-8")):
        u = e.get("spotify_track_uri") or ""
        if u.startswith("spotify:track:") and e.get("reason_end") == "trackdone":
            if (e.get("ms_played") or 0) >= 30000: dur[u[14:]].append(e["ms_played"])
dur = {k: sorted(v)[len(v) // 2] for k, v in dur.items()}  # mediana: la máxima se infla con pausas y retrocesos
filas = []
for i, t in enumerate(D["T"]):
    fv = t[15] or None
    filas.append([i, t[0], t[1], A[t[2]], t[4], dur.get(t[0], 0)] + (fv if fv else [""] * 7))
with open(os.path.join(AQUI, "canciones.tsv"), "w", encoding="utf-8") as o:
    o.write("\t".join(["i", "id", "titulo", "artista", "plays", "dur_ms", "sp_ene", "sp_dan", "sp_val", "sp_tem", "sp_aco", "sp_key", "sp_mod"]) + "\n")
    for r in filas:
        o.write("\t".join(str(x).replace("\t", " ") for x in r) + "\n")
print("canciones", len(filas), "con rasgos de Spotify", sum(1 for r in filas if r[6] != ""), "con duración", sum(1 for r in filas if r[5]))
