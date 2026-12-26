"""Tu historia en datos.

Todo sale de contar el historial filtrado (evaluacion/comun.cargar_eventos, sin las reproducciones de otras personas), sin
inventar nada. La etapa 2 lo guarda como `hist` en dj_datos.json y la vista Archivo lo muestra en «Tu historia en datos».

  eras          tus etapas de gusto: la serie mensual de familias de género e idioma se parte en tramos homogéneos con
                programación dinámica (mínima suma de cuadrados), y el número de tramos se elige por BIC;
  obsesiones    las canciones con más reproducciones en 30 días seguidos, y qué pasó con ellas el año siguiente;
  vida          cuántos meses dura una canción en tu rotación después de su pico, en total y por familia;
  rutinas       a qué horas y qué días escuchás, año por año, y la matriz de día por hora;
  llegada       cómo llegás a una canción nueva (la elegiste, la puso Spotify sola o saltabas), por año;
  gym           sesiones de gym por mes (tramos con 60 % o más de tus listas de gym);
  animo         energía y ánimo medios de lo que sonó cada mes (Spotify o audio propio);
  novedad       qué parte de lo que sonó cada mes era música nueva para vos (primera escucha en los 30 días previos);
  wrapped       las cinco canciones principales de 2025 del archivo contra el Wrapped de Spotify (juez externo).
Uso directo: ~/.venvs/dj-audio/bin/python historia.py  (imprime un resumen)
"""
import bisect, collections, datetime as dt, glob, json, math, os, re, statistics, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "evaluacion")); sys.path.insert(0, AQUI)

def calcular(D):
    import comun
    CR = comun.CR
    T, A = D["T"], D["A"]; FAM = D["meta"]["fam"]; NF = 9
    famde = lambda a: FAM.get((A[a][1].split(",") or [""])[0], 8) if A[a][1] else 8
    evs, _, _ = comun.cargar_eventos()
    pos_id = {t[0]: i for i, t in enumerate(T) if t[0]}; pos_key = {}
    for i, t in enumerate(T): pos_key.setdefault(comun.norm(t[1]) + "\x00" + comun.norm(A[t[2]][0]), i)
    def item(e):
        i = pos_id.get(e.uri.split(":")[-1]); return i if i is not None else pos_key.get(e.key)
    feats = {}
    for i, t in enumerate(T):
        fe = t[15] or (t[24] if len(t) > 24 else 0)
        if fe: feats[i] = (fe[0] / 100, fe[2] / 100)
    buenas = []
    for e in evs:
        if e.ms < 30000: continue
        i = item(e)
        if i is not None: buenas.append((e, i, dt.datetime.fromtimestamp(e.fin, CR)))
    mes = lambda d: f"{d.year}-{d.month:02d}"
    # ---- serie mensual
    porMes = collections.defaultdict(lambda: {"n": 0, "fam": [0] * NF, "es": 0, "en": 0, "E": 0., "V": 0., "nf": 0, "nuevas": 0})
    primera = {}
    for e, i, d in buenas:
        primera.setdefault(i, e.fin)
    for e, i, d in buenas:
        m = porMes[mes(d)]; m["n"] += 1; m["fam"][famde(T[i][2])] += 1
        lang = A[T[i][2]][3]
        if lang == "es": m["es"] += 1
        elif lang == "en": m["en"] += 1
        if i in feats: m["E"] += feats[i][0]; m["V"] += feats[i][1]; m["nf"] += 1
        if e.fin - primera[i] <= 30 * 86400: m["nuevas"] += 1
    meses = sorted(k for k, v in porMes.items() if v["n"] >= 200)
    serie = [{"mes": k, "n": porMes[k]["n"], "fam": [round(x / porMes[k]["n"], 4) for x in porMes[k]["fam"]],
              "es": round(porMes[k]["es"] / porMes[k]["n"], 3), "energia": round(porMes[k]["E"] / max(porMes[k]["nf"], 1), 3),
              "animo": round(porMes[k]["V"] / max(porMes[k]["nf"], 1), 3), "novedad": round(porMes[k]["nuevas"] / porMes[k]["n"], 3)} for k in meses]
    # ---- eras: segmentación óptima de cada tramo continuo de la serie (familias + idioma) por programación dinámica;
    # el número de tramos de cada bloque se elige por BIC. Un hueco de más de 2 meses sin datos separa bloques (2017-2018).
    fam_names = D["prof"]["famNames"]
    def idx_mes(k): y, m_ = map(int, k.split("-")); return y * 12 + m_
    bloques, ini = [], 0
    for k in range(1, len(meses) + 1):
        if k == len(meses) or idx_mes(meses[k]) - idx_mes(meses[k - 1]) > 2: bloques.append((ini, k)); ini = k
    eras, bic_out = [], {}
    for (o, f) in bloques:
        X = [serie[k]["fam"] + [serie[k]["es"]] for k in range(o, f)]; n, dim = len(X), len(X[0])
        pref = [[0.] * dim for _ in range(n + 1)]; pref2 = [0.] * (n + 1)
        for k, x in enumerate(X):
            pref[k + 1] = [pref[k][j] + x[j] for j in range(dim)]; pref2[k + 1] = pref2[k] + sum(v * v for v in x)
        def sse(a, b):
            m = b - a; s_ = [pref[b][j] - pref[a][j] for j in range(dim)]
            return pref2[b] - pref2[a] - sum(v * v for v in s_) / m
        KMAX, MIN = min(8, n // 6), 6
        INF = float("inf"); C = [[INF] * (n + 1) for _ in range(KMAX + 1)]; R = [[0] * (n + 1) for _ in range(KMAX + 1)]; C[0][0] = 0.
        for k in range(1, KMAX + 1):
            for b in range(MIN * k, n + 1):
                for a in range(MIN * (k - 1), b - MIN + 1):
                    if C[k - 1][a] < INF:
                        v = C[k - 1][a] + sse(a, b)
                        if v < C[k][b]: C[k][b], R[k][b] = v, a
        bic = {k: n * math.log(max(C[k][n], 1e-9) / n) + k * dim * math.log(n) for k in range(1, KMAX + 1) if C[k][n] < INF}
        bic_out[f"{meses[o]}→{meses[f - 1]}"] = {str(k): round(v, 1) for k, v in bic.items()}
        K = min(bic, key=bic.get); cortes, b = [], n
        for k in range(K, 0, -1): a = R[k][b]; cortes.append((o + a, o + b)); b = a
        for a, b in reversed(cortes):
            ms = set(meses[a:b]); cnt_a = collections.Counter(); cnt_s = collections.Counter()
            for e, i, d in buenas:
                if mes(d) in ms: cnt_a[A[T[i][2]][0]] += 1; cnt_s[i] += 1
            tot = sum(serie[k]["n"] for k in range(a, b))
            fams = [sum(serie[k]["fam"][j] * serie[k]["n"] for k in range(a, b)) / tot for j in range(NF)]
            top = sorted(range(NF), key=lambda j: -fams[j])[:3]
            eras.append({"desde": meses[a], "hasta": meses[b - 1], "meses": b - a, "reproducciones": tot, "familias": [[fam_names[j], round(100 * fams[j])] for j in top],
                         "espanol": round(100 * sum(serie[k]["es"] * serie[k]["n"] for k in range(a, b)) / tot),
                         "artistas": [x for x, _ in cnt_a.most_common(5)], "canciones": [[T[i][1], A[T[i][2]][0], c] for i, c in cnt_s.most_common(3)]})
    bic = bic_out
    # ---- obsesiones: más reproducciones en 30 días seguidos
    porCanc = collections.defaultdict(list)
    for e, i, d in buenas: porCanc[i].append(e.fin)
    obs = []
    for i, ts in porCanc.items():
        if len(ts) < 15: continue
        ts.sort(); mejor, ini = 0, 0; j = 0
        for k in range(len(ts)):
            while ts[k] - ts[j] > 30 * 86400: j += 1
            if k - j + 1 > mejor: mejor, ini = k - j + 1, ts[j]
        if mejor >= 15:
            fin_v = ini + 30 * 86400; despues = sum(1 for x in ts if fin_v <= x < fin_v + 365 * 86400)
            obs.append({"cancion": T[i][1], "artista": A[T[i][2]][0], "id": T[i][0], "desde": dt.datetime.fromtimestamp(ini, CR).date().isoformat(),
                        "en_30_dias": mejor, "total": len(ts), "el_anio_siguiente": despues})
    obs.sort(key=lambda o: -o["en_30_dias"])
    # ---- vida en rotación: semanas seguidas desde la semana pico con al menos la mitad de sus reproducciones
    vida = collections.defaultdict(list); volvio = 0; base_v = 0
    for i, ts in porCanc.items():
        cw = collections.Counter(int(x // (7 * 86400)) for x in ts)
        pico_w, pico = max(cw.items(), key=lambda kv: (kv[1], kv[0]))
        if pico < 5: continue
        dur = 0; w = pico_w + 1
        while cw.get(w, 0) >= pico / 2: dur += 1; w += 1
        vida[famde(T[i][2])].append(dur); vida["todas"].append(dur); base_v += 1
        if any(k - pico_w >= 52 and v >= pico / 2 for k, v in cw.items()): volvio += 1
    vida_out = {"canciones": base_v, "semanas_mediana": statistics.median(vida["todas"]) if vida["todas"] else None,
                "semanas_media": round(statistics.mean(vida["todas"]), 2) if vida["todas"] else None,
                "una_semana_pct": round(100 * sum(1 for x in vida["todas"] if x == 0) / max(base_v, 1)),
                "tres_o_mas_pct": round(100 * sum(1 for x in vida["todas"] if x >= 3) / max(base_v, 1)),
                "volvieron_pct": round(100 * volvio / max(base_v, 1)),
                "por_familia": sorted([[fam_names[f], len(v), round(statistics.mean(v), 2)] for f, v in vida.items() if f != "todas" and len(v) >= 20], key=lambda x: -x[2])}
    # ---- rutinas
    rut = collections.defaultdict(lambda: [0] * 24); matriz = [[0] * 24 for _ in range(7)]
    for e, i, d in buenas: rut[d.year][d.hour] += 1; matriz[d.weekday()][d.hour] += 1
    franja = lambda h: "madrugada" if h < 6 else "mañana" if h < 12 else "tarde" if h < 18 else "noche"
    rutinas = []
    for y in sorted(rut):
        tot = sum(rut[y])
        if tot < 500: continue
        fr = collections.Counter()
        for h, v in enumerate(rut[y]): fr[franja(h)] += v
        rutinas.append({"anio": y, "hora_pico": max(range(24), key=lambda h: rut[y][h]), **{k: round(100 * fr[k] / tot) for k in ("mañana", "tarde", "noche", "madrugada")}})
    # ---- cómo llegás a una canción nueva
    INT = comun.INTENCION; lleg = collections.defaultdict(collections.Counter); visto = set()
    for e, i, d in buenas:
        if i in visto: continue
        visto.add(i)
        cat = "la elegiste" if e.rs in INT else "la puso Spotify" if e.rs in ("trackdone", "appload", "remote") else "saltando" if e.rs == "fwdbtn" else "otra"
        lleg[d.year][cat] += 1
    llegada = [{"anio": y, **{k: round(100 * c[k] / sum(c.values())) for k in ("la elegiste", "la puso Spotify", "saltando")}, "nuevas": sum(c.values())}
               for y, c in sorted(lleg.items()) if sum(c.values()) >= 100]
    # ---- gym: sesiones por mes (mismo criterio de las rondas 4 a 6)
    gym_ids = set()
    for f in glob.glob(os.path.join(os.path.dirname(AQUI), "Spotify Account Data 2026-11-19", "Playlist*.json")):
        for p in json.load(open(f, encoding="utf-8")).get("playlists", []):
            if re.search(r"gym", p["name"], re.I):
                for it in p.get("items", []):
                    u = ((it.get("track") or {}).get("trackUri") or "")
                    if u.startswith("spotify:track:"): gym_ids.add(u[14:])
    gym = collections.Counter(); cur, prev = [], None
    def cerrar(s):
        b = [e for e in s if e.ms >= 30000]
        if len(b) >= 8 and sum(e.uri.split(":")[-1] in gym_ids for e in b) / len(b) >= .6: gym[mes(dt.datetime.fromtimestamp(s[0].ini, CR))] += 1
    for e in evs:
        if prev is not None and e.ini - prev > 1200: cerrar(cur); cur = []
        cur.append(e); prev = e.fin
    if cur: cerrar(cur)
    # ---- viajes: reproducciones fuera de tu país (conn_country), con el mismo filtro
    musica = []
    for fn in sorted(glob.glob(os.path.join(comun.HIST, "Streaming_History_Audio_*.json"))):
        for r in json.load(open(fn, encoding="utf-8")):
            if r.get("spotify_track_uri"): musica.append(r)
    musica.sort(key=lambda r: r["ts"]); _, _, excl = comun.cargar_eventos() if False else (None, None, None)
    import filtro_dispositivos
    from configuracion import CONF, ruta
    excl, _, _ = filtro_dispositivos.clasificar(musica)
    PAISES = {"GB": "Reino Unido", "CO": "Colombia", "US": "Estados Unidos", "IT": "Italia", "BR": "Brasil", "NL": "Países Bajos", "FI": "Finlandia",
              "PL": "Polonia", "CH": "Suiza", "CZ": "Chequia", "ES": "España", "MX": "México", "FR": "Francia", "DE": "Alemania", "PA": "Panamá", "AR": "Argentina"}
    fuera = collections.defaultdict(list)
    for k, r in enumerate(musica):
        if k in excl or (r.get("ms_played") or 0) < 30000 or r.get("conn_country") in (None, CONF.get("pais"), "ZZ"): continue
        d = dt.datetime.fromisoformat(r["ts"].replace("Z", "+00:00")).date()
        fuera[r["conn_country"]].append((d, r.get("master_metadata_track_name"), r.get("master_metadata_album_artist_name")))
    viajes = []
    for pais, lst in fuera.items():
        lst.sort(); grupo = [lst[0]]
        for x in lst[1:] + [None]:
            if x is not None and (x[0] - grupo[-1][0]).days <= 3: grupo.append(x); continue
            if len(grupo) >= 20:
                cc = collections.Counter((t, a) for _, t, a in grupo)
                viajes.append({"pais": PAISES.get(pais, pais), "desde": grupo[0][0].isoformat(), "hasta": grupo[-1][0].isoformat(), "reproducciones": len(grupo),
                               "canciones": [[t, a, n] for (t, a), n in cc.most_common(4)]})
            if x is not None: grupo = [x]
    viajes.sort(key=lambda v: v["desde"])
    # ---- juez externo: Wrapped 2025
    wrapped = None
    fw = os.path.join(ruta("cuenta"), "Wrapped2025.json")
    if os.path.exists(fw):
        W = json.load(open(fw, encoding="utf-8")); wt = [u if isinstance(u, str) else (u.get("trackUri") or "") for u in W.get("topTracks", {}).get("topTracks", [])][:5]
        ms25 = collections.Counter()
        for e, i, d in buenas:
            if d.year == 2025: ms25[i] += e.ms
        nuestras = [T[i][0] for i, _ in ms25.most_common(5)]
        wrapped = {"archivo": [T[i][1] for i, _ in ms25.most_common(5)], "coinciden": len({u.split(":")[-1] for u in wt} & set(nuestras)), "de": len(wt)}
    return {"serie": serie, "eras": eras, "eras_bic": bic, "obsesiones": obs[:25], "vida": vida_out,
            "rutinas": rutinas, "matriz_dia_hora": matriz, "llegada": llegada, "gym": sorted(gym.items()), "viajes": viajes, "wrapped": wrapped}

if __name__ == "__main__":
    D = json.load(open(os.path.join(AQUI, "dj_datos.json"), encoding="utf-8"))
    h = calcular(D)
    print("eras", len(h["eras"]), "BIC", h["eras_bic"])
    for e in h["eras"]: print(" ", e["desde"], "→", e["hasta"], e["familias"], f"español {e['espanol']} %", e["artistas"][:3], [c[0] for c in e["canciones"]])
    print("obsesiones", [(o["cancion"], o["artista"], o["desde"], o["en_30_dias"], o["el_anio_siguiente"]) for o in h["obsesiones"][:8]])
    print("vida", {k: v for k, v in h["vida"].items() if k != "por_familia"}, h["vida"]["por_familia"][:6])
    print("rutinas", h["rutinas"]); print("llegada", h["llegada"]); print("wrapped", h["wrapped"])
    print("gym por año", dict(collections.Counter({m[:4]: 0 for m, _ in h["gym"]}) + collections.Counter({})), {y: sum(v for m, v in h["gym"] if m.startswith(y)) for y in sorted({m[:4] for m, _ in h["gym"]})})
