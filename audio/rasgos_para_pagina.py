"""Rasgos de sonido del análisis propio para las canciones que Spotify nunca midió (ronda 3, 27-11-2026).

Por qué: en la ronda 3 el audio propio subió los cambios mezclables de la mezcla armónica de 1,8 % a 11,1 % y la
fidelidad de la curva de energía de 0,40 a 0,78 (juez: lo que midió Spotify), en canciones sin rasgos de Spotify.
No mejoró las recomendaciones ni la canción siguiente, así que solo se usa para el sonido.

Energía, bailabilidad, valencia y acústica se predicen desde el vector de audio con boosting de árboles entrenado con
las 3.700 canciones que tienen a la vez rasgos de Spotify y audio (validado agrupando por artista: r 0,79, 0,66, 0,57
y 0,81). BPM: el de Deezer cuando lo da; si no, el primer pico del tempograma (90 % dentro de la tolerancia de la
cabina). Tono: Temperley sobre croma comprimido (39 % exacto, 68 % compatible en Camelot).
Salida: audio/rasgos_pagina.json con {id: [energía, bailabilidad, valencia, BPM, acústica, tono, modo]}, el mismo
formato que la fila 15 de T. La etapa 2 lo usa como fila 24 solo cuando la canción no tiene rasgos de Spotify.
Uso: ~/.venvs/dj-audio/bin/python audio/rasgos_para_pagina.py [--tono campo]
Con --tono (por ejemplo mm_tono o ess_edma), el tono sale de la segunda medición (audio/tono_resto.jsonl) cuando la
canción la tiene; las demás siguen con Temperley. Solo se usa si ese analizador ganó según evaluacion/REGLA_TONO_RONDA3.md.
"""
import csv, json, os, sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

AQUI = os.path.dirname(os.path.abspath(__file__))
def vector(a):
    return [a["rms_db"], a["rms_std"], a["graves"], a["agudos"], a["centroide"] / 1000, a["ancho"] / 1000, a["rolloff"] / 1000,
            a["planitud"], a["zcr"], a["onset_m"], a["onset_s"], a["armonico"], a.get("pulso", 0), a.get("beat_cv", .1),
            a["tempo"] / 100, a["mode"], a.get("key_conf", 0), a.get("n_beats", 0) / 60] + a["contraste"] + a["mfcc_m"] + a["mfcc_s"]
TEMP_MAY = [0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400]
TEMP_MEN = [0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330]
def tono(croma):
    c = np.log1p(10 * np.array(croma))
    sc = max([(float(np.corrcoef(np.roll(TEMP_MAY, r), c)[0, 1]), r, 1) for r in range(12)] +
             [(float(np.corrcoef(np.roll(TEMP_MEN, r), c)[0, 1]), r, 0) for r in range(12)])
    return sc[1], sc[2]
def tempo(r):
    b = (r.get("deezer") or {}).get("bpm") or 0
    return b if b > 0 else (r["audio"].get("tempo_cand") or [[r["audio"]["tempo"]]])[0][0]

regs = {}
for l in open(os.path.join(AQUI, "rasgos_audio.jsonl"), encoding="utf-8"):
    r = json.loads(l)
    if r.get("estado") == "ok": regs[r["id"]] = r
sp = {}
for f in csv.DictReader(open(os.path.join(AQUI, "canciones.tsv"), encoding="utf-8"), delimiter="\t"):
    if f["sp_ene"] != "" and f["id"] in regs: sp[f["id"]] = f
ids_ent = sorted(sp); ids_todos = sorted(regs)
X = np.array([vector(regs[i]["audio"]) for i in ids_ent]); XT = np.array([vector(regs[i]["audio"]) for i in ids_todos])
pred = {}
for col in ("sp_ene", "sp_dan", "sp_val", "sp_aco"):
    y = np.array([float(sp[i][col]) for i in ids_ent])
    m = HistGradientBoostingRegressor(max_iter=300, learning_rate=.05, l2_regularization=1.0, random_state=0).fit(X, y)
    pred[col] = np.clip(m.predict(XT), 0, 100)
CAMPO = sys.argv[sys.argv.index("--tono") + 1] if "--tono" in sys.argv else None
PCN = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}
nuevo = {}
if CAMPO:
    for l in open(os.path.join(AQUI, "tono_resto.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r.get("estado") == "ok" and CAMPO in r:
            t, m = r[CAMPO][0].split()[:2]; nuevo[r["id"]] = (PCN[t.upper()], 1 if m.startswith("maj") else 0)
out = {}
for j, i in enumerate(ids_todos):
    k, mo = nuevo[i] if i in nuevo else tono(regs[i]["audio"]["croma"])
    out[i] = [round(float(pred["sp_ene"][j])), round(float(pred["sp_dan"][j])), round(float(pred["sp_val"][j])), round(float(tempo(regs[i]))),
              round(float(pred["sp_aco"][j])), int(k), int(mo)]
json.dump({"_nota": "Rasgos predichos desde el audio propio (fragmentos de 30 s de Deezer analizados con librosa). Ver rasgos_para_pagina.py.",
           "entrenadas_con": len(ids_ent), "tono": CAMPO or "temperley_librosa", "con_tono_nuevo": len(nuevo), "rasgos": out}, open(os.path.join(AQUI, "rasgos_pagina.json"), "w"), ensure_ascii=False, separators=(",", ":"))
print("entrenado con", len(ids_ent), "canciones medidas por Spotify; rasgos para", len(out), "canciones;",
      f"tono de {CAMPO} en {len(nuevo)}" if CAMPO else "tono de Temperley en todas")
