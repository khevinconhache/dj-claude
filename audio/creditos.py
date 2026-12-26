"""Créditos unidos y análisis propio de quién hace tu música.

Une tres fuentes por canción (id de Spotify): MusicBrainz (mb_creditos.jsonl: productores, mezcla, voces, autores…),
Wikipedia en inglés y español (wp_creditos.jsonl: productores y autores de la lista de canciones del disco o de la ficha
de la canción) y Wikidata (wd_creditos.jsonl). Los nombres se unifican sin tildes, guiones ni apóstrofos raros, con unos
pocos alias conocidos (Ye = Kanye West). `estadisticas(D)` devuelve lo que muestra la vista Archivo; correr el archivo
imprime el análisis.

Lo que mide, y cómo:
  - cobertura: parte de tus reproducciones con productor conocido, en total, por idioma y por fuente;
  - productores, autores (sin contar al propio intérprete) e ingenieros de mezcla, por reproducciones;
  - el productor de cada año, con la cobertura de ese año;
  - puentes (productores con artistas en inglés y en español) y conectores (más artistas distintos de tu archivo);
  - autoproducción y concentración (diez productores contra diez artistas, sobre las mismas canciones);
  - productores que terminás más o menos que el resto del mismo artista: diferencia de «la terminás %» entre las
    canciones de ese productor y las otras canciones con productor conocido del mismo artista, con intervalo por
    remuestreo y corrección de Benjamini-Hochberg por comparaciones múltiples. Es una asociación, no una causa.
Uso: python3 audio/creditos.py
"""
import collections, json, math, os, random, re, statistics, unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__)); DJ = os.path.dirname(AQUI)
ALIAS = {"ye": "kanye west", "kanye": "kanye west", "noah 40 shebib": "40", "noah shebib": "40", "boi 1da": "boi 1da",
         "mag": "mag", "subelo neo": "subelo neo", "the weeknd": "the weeknd", "abel tesfaye": "the weeknd",
         "aubrey graham": "drake", "kendrick duckworth": "kendrick lamar", "benito martinez": "bad bunny",
         "tyler okonma": "tyler the creator", "frank ocean": "frank ocean", "christopher breaux": "frank ocean",
         "jermaine cole": "j cole", "jacques webster": "travis scott", "jacques webster ii": "travis scott",
         "marco masis": "tainy", "marco efrain masis": "tainy", "marco borrero": "mag", "roberto rosado": "la paciencia", "malcolm mccormick": "mac miller"}

def clave_cruda(n):
    s = unicodedata.normalize("NFKD", n or "").lower(); s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[‐-―\-’'`´\".,]", " ", s); s = re.sub(r"[^a-z0-9ñ&$ ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(); return re.sub(r"^the ", "", s)

def clave(n):
    s = clave_cruda(n); return ALIAS.get(s, s)

def cargar(D):
    """{indice en T: {"productores": [...], "autores": [...], "mezcla": [...], "fuentes": {...}}} y nombre visible por clave."""
    T = D["T"]; pos = {t[0]: i for i, t in enumerate(T) if t[0]}
    por = collections.defaultdict(lambda: {"productores": [], "autores": [], "mezcla": [], "fuentes": set(), "consultada": set()})
    vistos = collections.defaultdict(collections.Counter)
    def sumar(i, cat, nombres, fuente):
        for n in nombres or []:
            k = clave(n)
            if not k: continue
            vistos[k][n] += 1
            if k not in por[i][cat]: por[i][cat].append(k)
            por[i]["fuentes"].add(fuente)
    f = os.path.join(AQUI, "mb_creditos.jsonl")
    if os.path.exists(f):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l); i = pos.get(r["id_cabina"].split(":", 1)[1])
            if i is None: continue
            por[i]["consultada"].add("musicbrainz"); c = r.get("creditos") or {}
            sumar(i, "productores", c.get("productores"), "musicbrainz")
            sumar(i, "autores", (c.get("autores") or []) + (c.get("compositores") or []) + (c.get("letristas") or []), "musicbrainz")
            sumar(i, "mezcla", c.get("mezcla"), "musicbrainz")
    f = os.path.join(AQUI, "wp_creditos.jsonl")
    if os.path.exists(f):
        for l in open(f, encoding="utf-8"):
            for c in json.loads(l).get("canciones", []):
                i = pos.get(c["id"])
                if i is None: continue
                por[i]["consultada"].add("wikipedia")
                sumar(i, "productores", c.get("productores"), "wikipedia"); sumar(i, "autores", c.get("autores"), "wikipedia")
    f = os.path.join(AQUI, "wd_creditos.jsonl")
    if os.path.exists(f):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l); i = pos.get(r["id"])
            if i is None: continue
            c = r.get("creditos") or {}; por[i]["consultada"].add("wikidata")
            sumar(i, "productores", c.get("productores"), "wikidata")
            sumar(i, "autores", (c.get("compositores") or []) + (c.get("letristas") or []), "wikidata")
    f = os.path.join(AQUI, "gn_creditos.jsonl")
    if os.path.exists(f):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l); i = pos.get(r["id"])
            if i is None or r.get("estado") != "ok": continue
            por[i]["consultada"].add("genius"); otros = r.get("otros") or {}
            sumar(i, "productores", r.get("productores"), "genius"); sumar(i, "autores", r.get("autores"), "genius")
            sumar(i, "mezcla", [n for k, v in otros.items() if re.search(r"mix", k, re.I) for n in v], "genius")
    # nombre visible: la grafía más común entre las que ya son el nombre artístico (no un nombre legal con alias)
    nombre = {}
    for k, c in vistos.items():
        propias = [(v, n) for n, v in c.items() if clave_cruda(n) == k]
        nombre[k] = max(propias)[1] if propias else c.most_common(1)[0][0]
    for k, v in (("kanye west", "Kanye West"), ("40", "40"), ("drake", "Drake"), ("bad bunny", "Bad Bunny")):
        if k in nombre: nombre[k] = v
    return por, nombre

def plays_anio(t):
    c = collections.Counter(); f = t[12] or []
    for k in range(0, len(f), 2): c[2014 + f[k] // 12] += f[k + 1]
    return c

def estadisticas(D):
    T, A = D["T"], D["A"]; por, nombre = cargar(D)
    N = lambda k: nombre.get(k, k)
    tot = sum(t[4] for t in T)
    conp = {i: v for i, v in por.items() if v["productores"]}
    p_con = sum(T[i][4] for i in conp)
    # cobertura por idioma y por fuente
    idi = collections.defaultdict(lambda: [0, 0])
    for i, t in enumerate(T):
        l = A[t[2]][3] if A[t[2]][3] in ("es", "en") else "otro"; idi[l][0] += t[4]
        if i in conp: idi[l][1] += t[4]
    fuentes = collections.Counter(f for v in conp.values() for f in v["fuentes"])
    cob = {"escuchas": tot, "con_productor": p_con, "canciones_con_productor": len(conp),
           "por_idioma": {l: [round(100 * b / a) if a else 0, a] for l, (a, b) in idi.items()}, "por_fuente": dict(fuentes)}
    # productores, autores detrás de otros, mezcla
    def ranking(cat, excluir_interprete=False, top=15):
        pl, can, arts, langs = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(set)
        for i, v in por.items():
            t = T[i]; art = A[t[2]]
            for k in v[cat]:
                if excluir_interprete and k == clave(art[0]): continue
                pl[k] += t[4]; can[k] += 1; arts[k][art[0]] += t[4]; langs[k].add(art[3])
        return [[N(k), pl[k], can[k], [a for a, _ in arts[k].most_common(3)], len(arts[k]), sorted(x for x in langs[k] if x in ("es", "en"))]
                for k, _ in pl.most_common(top)], arts, langs
    prod, arts_p, langs_p = ranking("productores", top=400)
    autores, _, _ = ranking("autores", excluir_interprete=True, top=12)
    mezcla, _, _ = ranking("mezcla", top=10)
    # épocas
    anios = {}
    tot_anio = collections.Counter(); con_anio = collections.Counter(); prod_anio = collections.defaultdict(collections.Counter)
    for i, t in enumerate(T):
        pa = plays_anio(t)
        for y, v in pa.items():
            tot_anio[y] += v
            if i in conp:
                con_anio[y] += v
                for k in conp[i]["productores"]: prod_anio[y][k] += v
    for y in sorted(tot_anio):
        if tot_anio[y] < 500: continue
        anios[str(y)] = {"cobertura": round(100 * con_anio[y] / tot_anio[y]), "top": [[N(k), v] for k, v in prod_anio[y].most_common(3)]}
    # puentes y conectores
    puentes = [[p[0], p[1], p[4], p[3]] for p in prod if p[5] == ["en", "es"]][:10]
    conectores = sorted(prod, key=lambda p: (-p[4], -p[1]))[:10]
    conectores = [[p[0], p[4], p[1], p[3]] for p in conectores]
    # autoproducción y concentración
    auto = sum(T[i][4] for i, v in conp.items() if clave(A[T[i][2]][0]) in v["productores"])
    pp = collections.Counter(); pa_ = collections.Counter()
    for i, v in conp.items():
        pa_[T[i][2]] += T[i][4]
        for k in v["productores"]: pp[k] += T[i][4] / len(v["productores"])
    c10p = round(100 * sum(x for _, x in pp.most_common(10)) / max(sum(pp.values()), 1))
    c10a = round(100 * sum(x for _, x in pa_.most_common(10)) / max(sum(pa_.values()), 1))
    # productores que terminás más o menos que el resto del mismo artista
    por_art = collections.defaultdict(list)
    for i in conp:
        if T[i][4] >= 3: por_art[T[i][2]].append(i)
    canc = collections.defaultdict(list)
    for i, v in conp.items():
        for k in v["productores"]: canc[k].append(i)
    efecto = []
    for k, ii in canc.items():
        difs, arts = [], set()
        for i in ii:
            if T[i][4] < 3: continue
            otras = [j for j in por_art[T[i][2]] if j != i and k not in conp[j]["productores"]]
            if len(otras) < 2: continue
            difs.append(T[i][9] - statistics.mean(T[j][9] for j in otras)); arts.add(T[i][2])
        if len(difs) < 6 or len(arts) < 2: continue
        m = statistics.mean(difs); se = statistics.stdev(difs) / math.sqrt(len(difs)) or 1e-9
        rng = random.Random(0); bs = sorted(statistics.mean(rng.choices(difs, k=len(difs))) for _ in range(2000))
        efecto.append({"p": N(k), "dif": round(m, 1), "ic": [round(bs[50], 1), round(bs[1949], 1)], "n": len(difs), "artistas": len(arts),
                       "pval": math.erfc(abs(m / se) / math.sqrt(2))})
    efecto.sort(key=lambda x: x["pval"]); m_ = len(efecto)
    for r_, x in enumerate(efecto, 1): x["q"] = min(1.0, x["pval"] * m_ / r_)
    for j in range(m_ - 2, -1, -1): efecto[j]["q"] = min(efecto[j]["q"], efecto[j + 1]["q"])
    sostiene = [dict(x, q=round(x["q"], 3), pval=None) for x in efecto if x["q"] < .10]
    return {"cobertura": cob, "productores": prod[:15], "autores": autores, "mezcla": mezcla, "anios": anios,
            "puentes": puentes, "conectores": conectores, "autoproduccion": round(100 * auto / max(p_con, 1)),
            "concentracion": {"productores_top10": c10p, "artistas_top10": c10a},
            "efecto": {"probados": m_, "se_sostienen": sorted(sostiene, key=lambda x: -x["dif"])}}

if __name__ == "__main__":
    D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8"))
    print(json.dumps(estadisticas(D), ensure_ascii=False, indent=1))
