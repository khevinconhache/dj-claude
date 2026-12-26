#!/usr/bin/env python3
"""Etapa 2 del DJ personal: convierte trabajo/etapa1.json + trabajo/generos_*.tsv en
la base compacta que lee la página (dj_datos.json) y en los agregados del perfil.

Uso: python3 etapa2_construir.py <carpeta_trabajo> <archivo_salida.json>
"""
import collections, datetime as dt, glob, json, math, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from configuracion import CONF  # noqa: E402
W = sys.argv[1]
OUTF = sys.argv[2]
EPOCH = dt.date(2014, 1, 1)
d = json.load(open(os.path.join(W, "etapa1.json")))
S = d["songs"]
TAGS = ["reggaeton", "trap_latino", "rap_es", "hiphop", "trap", "rnb", "soul_funk", "pop", "pop_latino",
        "indie", "alt_es", "rock", "rock_es", "cantautor", "folk", "clasica", "jazz", "electronica",
        "tropical", "balada", "regional_mx", "afro_caribe", "brasil", "otros"]
# familias para los gráficos (8 categorías + otros)
FAM = {
    "reggaeton": 0, "trap_latino": 0,
    "hiphop": 1, "trap": 1, "rap_es": 1,
    "rnb": 2, "soul_funk": 2,
    "pop": 3, "pop_latino": 3,
    "indie": 4, "alt_es": 4,
    "rock": 5, "rock_es": 5,
    "cantautor": 6, "folk": 6, "balada": 6, "tropical": 6, "regional_mx": 6, "brasil": 6,
    "clasica": 7, "jazz": 7,
}
FAMN = ["Urbano latino", "Hip hop y rap", "R&B y soul", "Pop", "Indie y alternativo", "Rock",
        "Cantautor y raíces", "Clásica y jazz", "Otros y sin clasificar"]

# ---------- géneros por artista ----------
gen = {}
for f in sorted(glob.glob(os.path.join(W, "generos_*.tsv"))):
    lines = open(f, encoding="utf-8").read().splitlines()
    for l in lines[1:]:
        p = l.split("\t")
        if len(p) < 5:
            continue
        tags = [t.strip() for t in p[1].split(",") if t.strip() in TAGS]
        gen[p[0]] = dict(t=tags, c=p[2].strip() if p[2].strip() != "?" else "", l=p[3].strip() if p[3].strip() != "?" else "",
                         q=p[4].strip())
print("artistas clasificados", len(gen))

# ---------- selección de canciones ----------
inpl = collections.defaultdict(list)
for pi, p in enumerate(d["anuales"]):
    for pos, it in enumerate(p["items"]):
        inpl[it["key"]].append((pi, pos))
keys = [k for k, s in S.items() if s["plays"] >= 1 or k in inpl]
print("canciones en la base", len(keys))
LASTM = max(int(m) for s in S.values() for m in s["months"])
print("último mes con datos", LASTM, 2014 + LASTM // 12, LASTM % 12 + 1)

FEAT_RE = re.compile(r"[\(\[](?:feat\.?|ft\.?|featuring|with|con)\s+([^\)\]]+)[\)\]]", re.I)


def featured(name):
    out = []
    for m in FEAT_RE.finditer(name or ""):
        for a in re.split(r",|&| y | and | x ", m.group(1)):
            a = a.strip()
            if a and len(a) < 40:
                out.append(a)
    return out


# ---------- artistas ----------
A = {}
Alist = []


def aidx(name):
    if name not in A:
        A[name] = len(Alist)
        Alist.append(name)
    return A[name]


albums = {}
Llist = []


def lidx(name):
    if name not in albums:
        albums[name] = len(Llist)
        Llist.append(name)
    return albums[name]


# ---------- afinidad ----------
def aff_raw(s, k):
    st = max(s["starts"], 1)
    years = len({int(m) // 12 for m in s["months"]})
    pl = len(inpl.get(k, []))
    return (math.log1p(s["plays"]) + 1.6 * min(pl, 2) + 0.3 * min(years, 7)
            + 0.8 * s["done"] / st - 1.3 * s["skips"] / st
            + 0.45 * math.log1p(s["back"]) + 0.3 * math.log1p(s["intent"]))


raw = {k: aff_raw(S[k], k) for k in keys}
order = sorted(keys, key=lambda k: raw[k])
pct = {k: round(100 * i / (len(order) - 1)) for i, k in enumerate(order)}

# ---------- puntajes aprendidos (aprendido.py; pesos ajustados con 2023-2025 y probados contra 2026) ----------
# La afinidad pasa a ser la probabilidad aprendida de seguir escuchando la canción; se suman la de guardarla en el
# tomo que viene (B), la de adoptarla si hoy está apenas conocida (C), la de volver a ella si está dormida (D) y sus
# vecinos de escucha. Si algo falla, queda la fórmula anterior y se avisa. HIST apunta al historial extendido.
pB = pC = pD = pE = {}
AP = None
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import aprendido
    AP = aprendido.puntuar()
    def _pctl(dic):
        o = sorted(dic, key=dic.get); n = max(len(o) - 1, 1)
        return {k: round(100 * i / n) for i, k in enumerate(o)}
    # con numpy, la afinidad y la adopción salen de la fusión del modelo con EASE (ganó en la ronda 2)
    pA, pB, pC, pD = _pctl(AP.get("A_f") or AP["A"]), _pctl(AP["B"]), _pctl(AP.get("C_f") or AP["C_"]), _pctl(AP["D"])
    print("afinidad y adopción:", "fusión modelo + EASE" if AP.get("A_f") else "modelo solo (sin numpy)")
    pE = _pctl(AP["ease"]) if AP.get("ease") else {}  # rival EASE del experimento diario (ronda 2)
    pct = {k: pA.get(k, pct[k]) for k in keys}
    raw = {k: (AP.get("A_f") or AP["A"]).get(k, -1.0) for k in keys}
    print("puntajes aprendidos: A", len(pA), "B", len(pB), "C", len(pC), "D", len(pD), "vecinos", len(AP["nb"]))
except Exception as e:  # noqa: BLE001
    print("AVISO: sin puntajes aprendidos, queda la afinidad anterior:", repr(e))

T = []
kidx = {}
feats = d["feats"]
for k in sorted(keys, key=lambda k: -raw[k]):
    s = S[k]
    uri = max(s["uris"].items(), key=lambda x: x[1])[0] if s["uris"] else ""
    st = max(s["starts"], 1)
    months = sorted((int(m), c) for m, c in s["months"].items())
    flat = [x for mc in months for x in mc]
    f = feats.get(k)
    fv = [round(f["ene"] * 100), round(f["dan"] * 100), round(f["val"] * 100), round(f["tem"]), round(f["aco"] * 100),
          f.get("key", -1), f.get("mod", -1)] if f else 0
    rel = int(f["rel"]) if f and f.get("rel", "").isdigit() else 0
    ft = [aidx(a) for a in featured(s["name"]) if a != s["artist"]]
    kidx[k] = len(T)
    T.append([
        uri.rsplit(":", 1)[-1] if uri.startswith("spotify:track:") else "",
        s["name"], aidx(s["artist"]), lidx(s["album"]), s["plays"], round(s["ms"] / 60000),
        s["first"] if s["first"] is not None else -1, s["last"] if s["last"] is not None else -1,
        round(100 * s["skips"] / st), round(100 * s["done"] / st), s["intent"], s["back"],
        flat, pct[k], [list(x) for x in inpl.get(k, [])] or 0, fv, ft or 0, rel,
        1 if s.get("conocida") else 0,  # 18: ya está en «Me gusta» o en otra playlist de la cuenta
        pC.get(k, -1),  # 19: percentil de adopción si hoy está apenas conocida (-1: no aplica)
        pD.get(k, -1),  # 20: percentil de vuelta si está dormida (-1: no aplica)
        pB.get(k, -1),  # 21: percentil de guardarla en el tomo que viene
    ])
# 22: vecinos de escucha (índices en T), para «parecidas a»; 23: percentil del rival EASE (-1: no aplica)
# 24: rasgos de sonido del análisis de audio propio (mismo formato que la fila 15), solo si Spotify no la midió.
# Ronda 3: mejoran la mezcla armónica y la curva de energía; no se usan para recomendar (no ganaron ahí).
_fa = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio", "rasgos_pagina.json")
AUD = json.load(open(_fa, encoding="utf-8"))["rasgos"] if os.path.exists(_fa) else {}
n_aud = 0
for k, i in kidx.items():
    nbk = [kidx[y] for y in (AP["nb"].get(k, []) if AP else []) if y in kidx][:20]
    T[i].append(nbk or 0)
    T[i].append(pE.get(k, -1))
    fa = 0
    if not feats.get(k):
        for u, _ in sorted(S[k]["uris"].items(), key=lambda x: -x[1]):
            if u.startswith("spotify:track:") and u[14:] in AUD:
                fa = AUD[u[14:]]; n_aud += 1; break
    T[i].append(fa)
print("rival EASE del experimento:", len(pE), "canciones" if pE else "(sin numpy: el experimento queda sin rival)")
print("rasgos de sonido del audio propio:", n_aud, "canciones sin rasgos de Spotify" if AUD else "(falta audio/rasgos_pagina.json)")

# ---------- vecindad para Descubrir ----------
vec = d.get("vecindad", {"art": {}, "can": {}})
desc_art = []
for name, v in vec["art"].items():
    if name not in A:
        continue
    nb = [[A[a], n] for a, n in v["nb"] if a in A]
    if not nb:
        continue
    desc_art.append([A[name], v["n"], v["c"], nb])
desc_art.sort(key=lambda x: -(math.log1p(x[1]) * (x[2] / x[1]) * math.sqrt(len(x[3]))))
desc_can = []
for k, v in vec["can"].items():
    if k not in kidx:
        continue
    nb = [[kidx[k2], n] for k2, n in v["nb"] if k2 in kidx]
    if not nb:
        continue
    desc_can.append([kidx[k], v["n"], v["c"], nb])
desc_can.sort(key=lambda x: -(math.log1p(x[1]) * (x[2] / x[1])))
print("descubrir: artistas", len(desc_art), "canciones", len(desc_can))

# ---------- tabla de artistas ----------
astat = collections.defaultdict(lambda: dict(p=0, m=0, f=None, l=None, n=0, y=collections.Counter()))
for k in keys:
    s = S[k]
    a = astat[s["artist"]]
    a["p"] += s["plays"]
    a["m"] += s["ms"] / 60000
    a["n"] += 1
    if s["first"] is not None:
        a["f"] = s["first"] if a["f"] is None else min(a["f"], s["first"])
        a["l"] = s["last"] if a["l"] is None else max(a["l"], s["last"])
    for m, c in s["months"].items():
        a["y"][2014 + int(m) // 12] += c
AR = []
for name in Alist:
    g = gen.get(name, {})
    st = astat.get(name)
    AR.append([name, ",".join(g.get("t", [])), g.get("c", ""), g.get("l", ""),
               ", ".join(d["spgen"].get(name, [])),
               st["p"] if st else 0, round(st["m"]) if st else 0,
               st["f"] if st and st["f"] is not None else -1, st["l"] if st and st["l"] is not None else -1,
               st["n"] if st else 0])

# ---------- tomos (playlists anuales) ----------
P = []
for p in d["anuales"]:
    idx = [kidx[it["key"]] for it in p["items"]]
    added = []
    for it in p["items"]:
        a = it.get("added")
        added.append((dt.date.fromisoformat(a) - EPOCH).days if a else -1)
    P.append(dict(n=p["nombre"], per=p["periodo"], tm=p["tm"], otra=p["otra"], color=p["color"], i=idx, a=added))


# ---------- agregados del perfil ----------
def fam_of(artist):
    t = gen.get(artist, {}).get("t", [])
    return FAM.get(t[0], 8) if t else 8


months = [dict(min=0, plays=0, newS=0, newA=0) for _ in range(LASTM + 1)]
seenA = {}
for k in keys:
    s = S[k]
    for m, c in s["months"].items():
        months[int(m)]["plays"] += c
    if s["first"] is not None:
        fm = (EPOCH + dt.timedelta(days=s["first"]))
        mi = (fm.year - 2014) * 12 + fm.month - 1
        months[mi]["newS"] += 1
        a = s["artist"]
        if a not in seenA or s["first"] < seenA[a]:
            seenA[a] = s["first"]
for a, day in seenA.items():
    fm = EPOCH + dt.timedelta(days=day)
    months[(fm.year - 2014) * 12 + fm.month - 1]["newA"] += 1
# minutos por mes: repartimos los ms de cada canción según sus reproducciones válidas del mes
fam_month = [[0.0] * 9 for _ in range(LASTM + 1)]
lang_year = collections.defaultdict(collections.Counter)
country_year = collections.defaultdict(collections.Counter)
for k in keys:
    s = S[k]
    tot = sum(s["months"].values())
    if not tot:
        continue
    per = s["ms"] / 60000 / tot
    fam = fam_of(s["artist"])
    g = gen.get(s["artist"], {})
    for m, c in s["months"].items():
        m = int(m)
        months[m]["min"] += per * c
        fam_month[m][fam] += per * c
        lang_year[2014 + m // 12][g.get("l") or "?"] += per * c
        country_year[2014 + m // 12][g.get("c") or "?"] += per * c

years = []
for y in range(2014, 2014 + LASTM // 12 + 1):
    ms = range((y - 2014) * 12, min((y - 2014) * 12 + 12, LASTM + 1))
    ystat = dict(y=y, min=round(sum(months[m]["min"] for m in ms)), plays=sum(months[m]["plays"] for m in ms),
                 newA=sum(months[m]["newA"] for m in ms), newS=sum(months[m]["newS"] for m in ms))
    ac = collections.Counter()
    sc = collections.Counter()
    for k in keys:
        s = S[k]
        c = sum(cnt for m, cnt in s["months"].items() if int(m) in ms)
        if c:
            ac[s["artist"]] += c
            sc[kidx[k]] += c
    ystat["arts"] = len(ac)
    ystat["songs"] = len(sc)
    ystat["topA"] = [[A[a], c] for a, c in ac.most_common(8)]
    ystat["topS"] = [[i, c] for i, c in sc.most_common(8)]
    ystat["fam"] = [round(sum(fam_month[m][f] for m in ms)) for f in range(9)]
    ystat["lang"] = {l: round(v) for l, v in lang_year[y].most_common()}
    ystat["ctry"] = [[c, round(v)] for c, v in country_year[y].most_common(8)]
    years.append(ystat)

# comportamiento por año desde el historial crudo no está en etapa1 por año; se aproxima por canción
beh = collections.defaultdict(lambda: dict(st=0, sk=0, dn=0, it=0))
for k in keys:
    s = S[k]
    if s["firstany"] is None:
        continue
    tot = sum(s["months"].values()) or 1
    for m, c in s["months"].items():
        y = 2014 + int(m) // 12
        w = c / tot
        beh[y]["st"] += s["starts"] * w
        beh[y]["sk"] += s["skips"] * w
        beh[y]["dn"] += s["done"] * w
        beh[y]["it"] += s["intent"] * w
for ys in years:
    b = beh[ys["y"]]
    st = b["st"] or 1
    ys["skip"] = round(100 * b["sk"] / st)
    ys["done"] = round(100 * b["dn"] / st)
    ys["intent"] = round(100 * b["it"] / st)

# racha más larga y día más intenso
days = sorted(int(k) for k, v in d["daily"].items() if v >= 60000)
best = cur = 1
bstart = start = days[0]
bend = days[0]
for a, b in zip(days, days[1:]):
    if b == a + 1:
        cur += 1
    else:
        cur, start = 1, b
    if cur > best:
        best, bstart, bend = cur, start, b
topday = max(d["daily"].items(), key=lambda x: x[1])
grid = [[0] * 24 for _ in range(7)]
for dw, h, ms in d["hourgrid"]:
    grid[dw][h] = round(ms / 60000)

total_min = sum(s["ms"] for s in S.values()) / 60000
prof = dict(
    totalMin=round(total_min), plays=sum(S[k]["plays"] for k in keys), songs=len([k for k in keys if S[k]["plays"]]),
    artists=len({S[k]["artist"] for k in keys if S[k]["plays"]}), activeDays=len(days),
    firstDay=min(int(k) for k in d["daily"]), lastDay=max(int(k) for k in d["daily"]),
    streak=[best, bstart, bend], topDay=[int(topday[0]), round(topday[1] / 60000)],
    months=[[round(m["min"]), m["plays"], m["newS"], m["newA"]] for m in months],
    famMonth=[[round(x) for x in fm] for fm in fam_month],
    years=years, grid=grid, famNames=FAMN, podcastMin=round(sum(v for _, v in d["podcast"]) / 60000),
)

out = dict(
    meta=dict(generado=dt.date.today().isoformat(), hasta=(EPOCH + dt.timedelta(days=prof["lastDay"])).isoformat(),
              desde=(EPOCH + dt.timedelta(days=prof["firstDay"])).isoformat(), lastM=LASTM, tags=TAGS,
              complemento=d.get("complemento"), cuenta=d.get("cuenta"), nombre=CONF.get("nombre") or "vos", ejemplo=bool(CONF.get("ejemplo")),
              fam={t: f for t, f in FAM.items()}),
    T=T, A=AR, L=Llist, P=P, prof=prof, limpieza=d.get("limpieza"), desc=dict(art=desc_art[:700], can=desc_can[:900]),
)
# créditos unidos (MusicBrainz, Wikipedia, Wikidata y Genius) para la sección «Quién hace tu música» de Archivo
try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio"))
    import creditos as _cred
    out["cred"] = _cred.estadisticas(out)
    print("créditos:", out["cred"]["cobertura"]["canciones_con_productor"], "canciones con productor,",
          round(100 * out["cred"]["cobertura"]["con_productor"] / max(out["cred"]["cobertura"]["escuchas"], 1)), "% de las escuchas")
except Exception as e:  # noqa: BLE001
    print("AVISO: sin créditos:", repr(e))
# géneros e idiomas inferidos para los artistas sin etiqueta (ronda 8: propagación con 85 % de precisión en artistas
# retenidos); se guardan aparte y la página solo los usa cuando el artista no tiene etiqueta propia
_fi = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evaluacion", "r8_etiquetas_inferidas.json")
if os.path.exists(_fi):
    out["inf"] = json.load(open(_fi, encoding="utf-8"))
    print("inferidas: género", len(out["inf"].get("fam", {})), "artistas, idioma", len(out["inf"].get("lang", {})))
# tu historia en datos (eras, obsesiones, vida en rotación, rutinas, llegada, gym, ánimo, novedad; historia.py, 02-12-2026)
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import historia as _hist
    out["hist"] = _hist.calcular(out)
    print("historia:", len(out["hist"]["eras"]), "eras,", len(out["hist"]["obsesiones"]), "obsesiones,", len(out["hist"]["serie"]), "meses")
except Exception as e:  # noqa: BLE001
    print("AVISO: sin historia:", repr(e))
# tu perfil de oyente (ronda 9, 02-12-2026): solo lo confirmado con la regla sellada (evaluacion/r9_para_pagina.py)
_fp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evaluacion", "r9_perfil_pagina.json")
if os.path.exists(_fp):
    out["perfil"] = json.load(open(_fp, encoding="utf-8"))
    print("perfil:", len(out["perfil"]["rasgos"]), "rasgos confirmados")
json.dump(out, open(OUTF, "w"), ensure_ascii=False, separators=(",", ":"))
print("tamaño", os.path.getsize(OUTF) // 1024, "KB", "canciones", len(T), "artistas", len(AR), "álbumes", len(Llist))
