"""Valida el analizador de audio contra los rasgos que Spotify midió (3.942 canciones, Exportify de mayo de 2025).

Mide el emparejamiento con Deezer, el tempo (exactitud MIREX 1 y 2, y la tolerancia de la cabina: ±6 % con mitad
y doble), el tono (exacto, puntaje ponderado MIREX y compatibilidad Camelot) y, para energía, bailabilidad,
valencia y acústica, un modelo que las predice a partir del audio con validación cruzada agrupada por artista,
comparado con lo que la cabina usa hoy cuando falta el dato: la media de las otras canciones del artista.
Ojo: lo de Spotify también es una estimación de un algoritmo; acá mide coincidencia con él, no verdad absoluta.
Uso: ~/.venvs/dj-audio/bin/python audio/validar.py
"""
import collections, csv, json, os, sys
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
filas = {f"{f['i']}:{f['id']}": f for f in csv.DictReader(open(os.path.join(AQUI, "canciones.tsv"), encoding="utf-8"), delimiter="\t")}
regs = {}
for l in open(os.path.join(AQUI, "rasgos_audio.jsonl"), encoding="utf-8"):
    r = json.loads(l); regs[r["id_cabina"]] = r

sp = {k: f for k, f in filas.items() if f["sp_ene"] != ""}
intentadas = [k for k in regs if k in sp]
ok = [k for k in intentadas if regs[k]["estado"] == "ok"]
res = {"canciones_con_spotify": len(sp), "intentadas": len(intentadas), "analizadas": len(ok)}
est = collections.Counter(regs[k]["estado"] for k in intentadas)
res["estados"] = dict(est)

TEMP_MAY = [0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400]
TEMP_MEN = [0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330]
def tono_temperley(croma):
    c = np.log1p(10 * np.array(croma))
    sc = sorted([(float(np.corrcoef(np.roll(TEMP_MAY, r), c)[0, 1]), r, 1) for r in range(12)] +
                [(float(np.corrcoef(np.roll(TEMP_MEN, r), c)[0, 1]), r, 0) for r in range(12)], reverse=True)
    return sc[0][1], sc[0][2], sc[0][0] - sc[1][0]
def tempo_final(r):
    """Tempo que usaría la cabina: el BPM de Deezer cuando lo da; si no, el primer pico del tempograma."""
    b = (r.get("deezer") or {}).get("bpm") or 0
    return b if b > 0 else (r["audio"].get("tempo_cand") or [[r["audio"].get("tempo", 0)]])[0][0]

# ---------------- emparejamiento
dd = [regs[k]["match"]["dif_dur_s"] for k in ok if regs[k]["match"].get("dif_dur_s") is not None]
res["emparejamiento"] = {"aceptadas": round(len(ok) / max(len(intentadas), 1), 3),
                         "dif_duracion_mediana_s": float(np.median(dd)) if dd else None,
                         "dentro_de_2s": round(float(np.mean(np.array(dd) <= 2)), 3) if dd else None}

# ---------------- tempo
def acc(t, ref, tol, factores):
    return any(abs(t * f - ref) <= tol * ref for f in factores)
def evalua_tempo(fuente):
    pares = []
    for k in ok:
        ref = float(sp[k]["sp_tem"]); t = fuente(regs[k])
        if t and t > 0 and ref > 0: pares.append((t, ref))
    if not pares: return None
    return {"n": len(pares),
            "acc1_4pct": round(np.mean([acc(t, r, .04, [1]) for t, r in pares]), 3),
            "acc2_4pct_octavas": round(np.mean([acc(t, r, .04, [1, 2, .5, 3, 1 / 3]) for t, r in pares]), 3),
            "cabina_6pct_mitad_doble": round(np.mean([acc(t, r, .06, [1, 2, .5]) for t, r in pares]), 3)}
res["tempo"] = {"librosa_beat_track": evalua_tempo(lambda r: r["audio"].get("tempo")),
                "librosa_primer_pico": evalua_tempo(lambda r: (r["audio"].get("tempo_cand") or [[0]])[0][0]),
                "deezer_bpm": evalua_tempo(lambda r: (r.get("deezer") or {}).get("bpm") or 0)}
rng = np.random.default_rng(1)
res["tempo"]["al_azar_70_180"] = evalua_tempo(lambda r: float(rng.uniform(70, 180)))
res["tempo"]["deezer_o_primer_pico"] = evalua_tempo(tempo_final)

# ---------------- tono
# Perfil de Temperley sobre la croma comprimida (log): elegido entre cinco perfiles con la mitad de la muestra y
# verificado en la otra mitad (MIREX 0,517 y 0,518, contra 0,44 y 0,46 de Krumhansl-Kessler).
def mirex(k1, m1, k2, m2):
    if k1 == k2 and m1 == m2: return 1.0
    if m1 == m2 and (k1 - k2) % 12 in (5, 7): return 0.5
    if m1 == 1 and m2 == 0 and (k1 - 3) % 12 == k2: return 0.3
    if m1 == 0 and m2 == 1 and (k1 + 3) % 12 == k2: return 0.3
    if k1 == k2 and m1 != m2: return 0.2
    return 0.0
def camelot(k, m):
    n = ((k * 7) % 12 + (8 if m == 1 else 5)) % 12 or 12  # número de la rueda (do mayor = 8B, la menor = 8A)
    return n, "B" if m == 1 else "A"
def compatible(a, b):
    (n1, l1), (n2, l2) = a, b
    return (n1 == n2) or (l1 == l2 and ((n1 - n2) % 12 in (1, 11)))
def tono_resumen(tk):
    conf = np.array([t[4] for t in tk]); alto = conf >= np.median(conf)
    ex = np.array([t[0] == t[2] and t[1] == t[3] for t in tk]); mx = np.array([mirex(*t[:4]) for t in tk])
    cm = np.array([compatible(camelot(t[0], t[1]), camelot(t[2], t[3])) for t in tk])
    return {"n": len(tk), "exacto": round(ex.mean(), 3), "mirex_ponderado": round(mx.mean(), 3),
            "camelot_compatible": round(cm.mean(), 3), "modo_coincide": round(np.mean([t[1] == t[3] for t in tk]), 3),
            "exacto_mitad_mas_segura": round(ex[alto].mean(), 3), "exacto_mitad_menos_segura": round(ex[~alto].mean(), 3)}
tk, tt = [], []
for k in ok:
    a = regs[k]["audio"]; ks, ms = int(sp[k]["sp_key"]), int(sp[k]["sp_mod"])
    if ks < 0 or ms < 0: continue
    tk.append((a["key"], a["mode"], ks, ms, a.get("key_conf", 0)))
    kt, mt, ct = tono_temperley(a["croma"]); tt.append((kt, mt, ks, ms, ct))
if tk:
    res["tono_temperley_log"] = tono_resumen(tt)
    conf = np.array([t[4] for t in tk]); alto = conf >= np.median(conf)
    ex = np.array([t[0] == t[2] and t[1] == t[3] for t in tk]); mx = np.array([mirex(*t[:4]) for t in tk])
    cm = np.array([compatible(camelot(t[0], t[1]), camelot(t[2], t[3])) for t in tk])
    res["tono"] = {"n": len(tk), "exacto": round(ex.mean(), 3), "mirex_ponderado": round(mx.mean(), 3),
                   "camelot_compatible": round(cm.mean(), 3), "modo_coincide": round(np.mean([t[1] == t[3] for t in tk]), 3),
                   "exacto_mitad_mas_segura": round(ex[alto].mean(), 3), "exacto_mitad_menos_segura": round(ex[~alto].mean(), 3),
                   "azar_exacto": round(1 / 24, 3), "azar_camelot_compatible": round(4 / 24, 3)}

# ---------------- energía, bailabilidad, valencia y acústica
def vector(a):
    v = [a["rms_db"], a["rms_std"], a["graves"], a["agudos"], a["centroide"] / 1000, a["ancho"] / 1000, a["rolloff"] / 1000,
         a["planitud"], a["zcr"], a["onset_m"], a["onset_s"], a["armonico"], a.get("pulso", 0), a.get("beat_cv", 0.1),
         a["tempo"] / 100, a["mode"], a.get("key_conf", 0), a.get("n_beats", 0) / 60]
    return v + a["contraste"] + a["mfcc_m"] + a["mfcc_s"]
X = np.array([vector(regs[k]["audio"]) for k in ok]); arts = [sp[k]["artista"] for k in ok]
res["rasgos"] = {}
if len(ok) >= 100:
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.model_selection import GroupKFold
    grupos = np.array([hash(a) % 10_000_019 for a in arts])
    # media del artista con las demás canciones de Spotify (lo que la cabina usa hoy cuando falta el dato)
    porart = collections.defaultdict(list)
    for k, f in sp.items(): porart[f["artista"]].append(k)
    for nombre, col in (("energia", "sp_ene"), ("bailabilidad", "sp_dan"), ("valencia", "sp_val"), ("acustica", "sp_aco")):
        y = np.array([float(sp[k][col]) for k in ok])
        glob = float(np.mean([float(f[col]) for f in sp.values()]))
        base = []
        for k in ok:
            otras = [float(sp[o][col]) for o in porart[sp[k]["artista"]] if o != k]
            base.append(np.mean(otras) if otras else glob)
        base = np.array(base); tiene_art = np.array([len(porart[sp[k]["artista"]]) > 1 for k in ok])
        pred = np.zeros(len(y)); pred_mix = np.zeros(len(y))
        Xm = np.column_stack([X, base, tiene_art])
        for tr, te in GroupKFold(5).split(X, y, grupos):
            m = HistGradientBoostingRegressor(max_iter=300, learning_rate=.05, l2_regularization=1.0, random_state=0).fit(X[tr], y[tr])
            pred[te] = m.predict(X[te])
            m2 = HistGradientBoostingRegressor(max_iter=300, learning_rate=.05, l2_regularization=1.0, random_state=0).fit(Xm[tr], y[tr])
            pred_mix[te] = m2.predict(Xm[te])
        def met(p, msk=None):
            msk = np.ones(len(y), bool) if msk is None else msk
            return {"r": round(float(np.corrcoef(p[msk], y[msk])[0, 1]), 3), "error_medio": round(float(np.mean(np.abs(p[msk] - y[msk]))), 1)}
        res["rasgos"][nombre] = {"audio": met(pred), "media_del_artista": met(base), "audio_mas_artista": met(pred_mix),
                                 "sin_otras_del_artista": {"n": int((~tiene_art).sum()), "audio": met(pred, ~tiene_art) if (~tiene_art).sum() > 10 else None,
                                                           "media_global": round(float(np.mean(np.abs(glob - y[~tiene_art]))), 1) if (~tiene_art).sum() else None}}
json.dump(res, open(os.path.join(AQUI, "validacion_analizador.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False, indent=1))
