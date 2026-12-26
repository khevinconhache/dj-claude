"""MusicBrainz para la cabina: géneros de una muestra de artistas (para medir con kappa los géneros asignados por
Claude) y créditos de las canciones (productores, compositores, letristas e intérpretes), a partir del ISRC que
dio Deezer. Solo viajan nombres de artistas e ISRC. MusicBrainz admite una
consulta por segundo; el script respeta ese ritmo y retoma donde quedó.

Uso (con ~/.venvs/dj-audio o python3):
  python audio/musicbrainz.py generos [--n 400]   -> audio/mb_generos.jsonl
  python audio/musicbrainz.py creditos            -> audio/mb_creditos.jsonl (canciones de tomos o con 5+ reproducciones)
  python audio/musicbrainz.py kappa               -> audio/kappa_musicbrainz.json
  python audio/musicbrainz.py creditos-todas      -> todas las canciones con ISRC, una consulta por canción (sin autores)
"""
import collections, csv, difflib, json, os, random, re, sys, time, unicodedata, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
DJ = os.path.dirname(AQUI)
sys.path.insert(0, os.path.join(DJ, "evaluacion"))
UA = "DJClaudeLocal/0.1 ( personal offline music analysis )"
_ult = [0.0]; _paso = [1.1]

class Fallo(Exception):
    """La consulta no se pudo hacer (red caída, la Mac despertando): no se anota y se reintenta en otra corrida."""

def mb(ruta, estricto=False, **q):
    """Con estricto=True un 404 (el ISRC no está en MusicBrainz) devuelve {} y un fallo de red levanta Fallo; antes del
    28-11-2026 ambos devolvían None y la canción quedaba como «sin grabación» aunque solo hubiera fallado la red."""
    q["fmt"] = "json"
    url = "https://musicbrainz.org/ws/2/" + ruta + "?" + urllib.parse.urlencode(q)
    for n in range(8 if estricto else 5):
        espera = _ult[0] + _paso[0] - time.monotonic()
        if espera > 0: time.sleep(espera)
        _ult[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=30) as r:
                _paso[0] = max(1.1, _paso[0] * .97)
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404: return {} if estricto else None
            if e.code == 503:  # MusicBrainz ocupado (de día limita más): aflojar el ritmo en vez de reintentar en ráfaga
                _paso[0] = min(6.0, _paso[0] * 1.4); time.sleep(int(e.headers.get("Retry-After") or 1) + _paso[0]); continue
            time.sleep(3 + 5 * n)
        except Exception:  # noqa: BLE001
            time.sleep(3 + 5 * n)
    if estricto: raise Fallo(ruta)
    return None

def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower()); s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

def hechos(ruta, campo):
    h = set()
    if os.path.exists(ruta):
        for l in open(ruta, encoding="utf-8"):
            try: h.add(json.loads(l)[campo])
            except Exception: pass  # noqa: BLE001
    return h

# ---------------------------------------------------------------- géneros de artistas
def generos(n):
    import comun
    D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8"))
    _, gen = comun.cargar_base()
    plays = collections.Counter()
    for t in D["T"]: plays[D["A"][t[2]][0]] += t[4]
    cand = sorted(a for a in gen if gen[a] and plays[a] >= 20 and not re.search(r",|&| y | x |feat", a))
    random.Random(26).shuffle(cand); cand = cand[:n]
    salida = os.path.join(AQUI, "mb_generos.jsonl"); ya = hechos(salida, "artista")
    with open(salida, "a", encoding="utf-8") as o:
        for i, a in enumerate(cand):
            if a in ya: continue
            reg = {"artista": a}
            r = mb("artist", query=f'artist:"{a}"', limit=5) or {}
            exactos = [x for x in r.get("artists", []) if norm(x.get("name")) == norm(a) and x.get("score", 0) >= 90]
            if not exactos: reg["estado"] = "no_encontrado"
            else:  # con dos o más homónimos exactos queda «ambiguo» y no entra en el kappa
                reg["estado"] = "ambiguo" if len(exactos) > 1 else "ok"
                if len(exactos) > 1: reg["candidatos"] = [[x["id"], x.get("disambiguation", "")] for x in exactos[:3]]
                x = exactos[0]; d = mb(f"artist/{x['id']}", inc="genres+tags") or {}
                reg.update({"mbid": x["id"], "pais": d.get("country"),
                            "generos": sorted([[g["name"], g.get("count", 0)] for g in d.get("genres", [])], key=lambda g: -g[1]),
                            "etiquetas": sorted([[g["name"], g.get("count", 0)] for g in d.get("tags", [])], key=lambda g: -g[1])[:10]})
            o.write(json.dumps(reg, ensure_ascii=False) + "\n"); o.flush()
            if i % 50 == 0: print(f"géneros {i}/{len(cand)}", file=sys.stderr, flush=True)

REGLAS = [  # género de MusicBrainz -> familia de la cabina (lo más específico primero)
    (("latin trap", "reggaeton", "reggaetón", "dembow", "latin urban", "urbano", "perreo", "moombahton", "trap latino"), 0),
    (("hip hop", "hip-hop", "rap", "drill", "trap", "boom bap", "grime"), 1),
    (("r&b", "rnb", "soul", "funk", "disco", "quiet storm"), 2),
    (("singer-songwriter", "folk", "bolero", "salsa", "cumbia", "bachata", "merengue", "vallenato", "tango", "mpb", "samba",
      "bossa nova", "ranchera", "corrido", "regional mexican", "mariachi", "nueva canción", "nueva trova", "trova", "tropical",
      "son cubano", "flamenco", "rumba", "latin folk", "country"), 6),
    (("rock", "punk", "grunge", "metal", "britpop"), 5),
    (("indie", "alternative", "bedroom", "shoegaze", "dream pop", "psychedelic", "lo-fi"), 4),
    (("classical", "orchestral", "opera", "baroque", "romantic", "jazz", "blues", "bossa"), 7),
    (("pop",), 3),
]
def fam_mb(gs):
    for g, _ in gs:
        g = g.lower()
        for claves, f in REGLAS:
            if any(c in g for c in claves): return f
    return None

def kappa():
    import comun
    _, gen = comun.cargar_base()
    pares, sin = [], collections.Counter()
    for l in open(os.path.join(AQUI, "mb_generos.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r.get("estado") != "ok": sin[r.get("estado")] += 1; continue
        f = fam_mb(r.get("generos") or []) if r.get("generos") else None
        if f is None: sin["sin_generos_en_mb"] += 1; continue
        pares.append((comun.familia(gen[r["artista"]]), f, r["artista"], [g for g, _ in r["generos"][:2]], gen[r["artista"]][:2]))
    n = len(pares); acu = sum(1 for x, y, *_ in pares if x == y) / n
    ca, cb = collections.Counter(x for x, *_ in pares), collections.Counter(y for _, y, *_ in pares)
    pe = sum(ca[k] * cb[k] for k in range(9)) / n / n
    mat = [[sum(1 for x, y, *_ in pares if x == i and y == j) for j in range(9)] for i in range(9)]
    out = {"artistas_comparados": n, "excluidos": dict(sin), "acuerdo": round(acu, 3), "kappa_cohen": round((acu - pe) / (1 - pe), 3),
           "familias": comun.FAMN, "matriz_claude_filas_mb_columnas": mat,
           "desacuerdos_ejemplo": [(a, gm, gc) for x, y, a, gm, gc in pares if x != y][:15]}
    json.dump(out, open(os.path.join(AQUI, "kappa_musicbrainz.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "matriz_claude_filas_mb_columnas"}, ensure_ascii=False, indent=1))

# ---------------------------------------------------------------- créditos de canciones
TIPOS_GRAB = {"producer": "productores", "co-producer": "productores", "mix": "mezcla", "recording": "grabacion",
              "vocal": "voces", "instrument": "instrumentos", "programming": "programacion", "arranger": "arreglos",
              "remixer": "remezcla", "engineer": "ingenieria", "audio": "ingenieria", "mastering": "masterizacion"}
TIPOS_OBRA = {"composer": "compositores", "lyricist": "letristas", "writer": "autores", "arranger": "arreglos"}

def creditos():
    D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8"))
    # 27-11-2026: el campo «i» de rasgos_audio.jsonl es la posición en T del 26-11 a las 22:34 y la etapa 2 reordenó T
    # después; se mapea siempre por el id de Spotify.
    pos = {t[0]: i for i, t in enumerate(D["T"])}
    prio = {i for i, t in enumerate(D["T"]) if t[14] or t[4] >= 5}
    salida = os.path.join(AQUI, "mb_creditos.jsonl"); ya = {x.split(":", 1)[1] for x in hechos(salida, "id_cabina")}
    pend = []
    for l in open(os.path.join(AQUI, "rasgos_audio.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        isrc = (r.get("deezer") or {}).get("isrc"); i = pos.get(r["id"])
        if r.get("estado") == "ok" and isrc and i in prio and r["id"] not in ya:
            pend.append((-D["T"][i][4], r["id_cabina"], i, isrc, r["match"].get("dz_titulo"), r["match"].get("dz_dur")))
    pend.sort()
    print(f"créditos pendientes {len(pend)} (prioritarias {len(prio)}, ya hechas {len(ya)})", file=sys.stderr, flush=True)
    if not pend: return 0
    with open(salida, "a", encoding="utf-8") as o:
        for n, (_, idc, i, isrc, titulo, dur) in enumerate(pend):
            reg = {"id_cabina": idc, "id": idc.split(":", 1)[1], "i_vigente": i, "isrc": isrc}
            r = mb(f"isrc/{isrc}", inc="artist-credits") or {}
            recs = r.get("recordings", [])
            if not recs: reg["estado"] = "sin_grabacion"
            else:
                def ptj(x):
                    d = abs((x.get("length") or 0) / 1000 - (dur or 0)) if x.get("length") and dur else 30
                    return difflib.SequenceMatcher(None, norm(x.get("title")), norm(titulo)).ratio() - min(d, 30) / 60
                x = max(recs, key=ptj)
                d = mb(f"recording/{x['id']}", inc="artist-credits+artist-rels+work-rels+work-level-rels+genres+tags") or {}
                c = collections.defaultdict(list)
                for rel in d.get("relations", []):
                    if rel.get("target-type") == "artist" and rel.get("type") in TIPOS_GRAB:
                        nom = rel["artist"]["name"]; cat = TIPOS_GRAB[rel["type"]]
                        if nom not in c[cat]: c[cat].append(nom)
                    if rel.get("target-type") == "work":
                        w = rel.get("work", {}); reg.setdefault("obras", []).append(w.get("title"))
                        for wr in w.get("relations", []):
                            if wr.get("target-type") == "artist" and wr.get("type") in TIPOS_OBRA:
                                nom = wr["artist"]["name"]; cat = TIPOS_OBRA[wr["type"]]
                                if nom not in c[cat]: c[cat].append(nom)
                reg.update({"estado": "ok", "mbid": x["id"], "titulo_mb": d.get("title"),
                            "artistas": [a.get("name") for a in d.get("artist-credit", []) if isinstance(a, dict)],
                            "creditos": dict(c), "generos": [g["name"] for g in sorted(d.get("genres", []), key=lambda g: -g.get("count", 0))][:5]})
            o.write(json.dumps(reg, ensure_ascii=False) + "\n"); o.flush()
            if n % 100 == 0: print(f"créditos {n}/{len(pend)}", file=sys.stderr, flush=True)
    return len(pend)

def creditos_todas():
    """Todas las canciones con ISRC, en una sola consulta por canción. La búsqueda por ISRC trae las relaciones de la grabación (productores, mezcla, voces, instrumentos,
    ingeniería) y los títulos e ids de sus obras; los compositores y letristas, que cuelgan de la obra, quedan para la
    pasada `autores`. Primero las prioritarias (tomos o 5+ reproducciones), después por reproducciones."""
    D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8"))
    pos = {t[0]: i for i, t in enumerate(D["T"])}
    salida = os.path.join(AQUI, "mb_creditos.jsonl"); ya = {x.split(":", 1)[1] for x in hechos(salida, "id_cabina")}
    pend = []
    for l in open(os.path.join(AQUI, "rasgos_audio.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        isrc = (r.get("deezer") or {}).get("isrc"); i = pos.get(r["id"])
        if r.get("estado") == "ok" and isrc and i is not None and r["id"] not in ya:
            t = D["T"][i]; ya.add(r["id"])
            pend.append((0 if (t[14] or t[4] >= 5) else 1, -t[4], r["id_cabina"], i, isrc, r["match"].get("dz_titulo"), r["match"].get("dz_dur")))
    pend.sort()
    print(f"créditos (todas) pendientes {len(pend)}", file=sys.stderr, flush=True)
    t0 = time.time()
    with open(salida, "a", encoding="utf-8") as o:
        for n, (_, _, idc, i, isrc, titulo, dur) in enumerate(pend):
            reg = {"id_cabina": idc, "id": idc.split(":", 1)[1], "i_vigente": i, "isrc": isrc, "modo": "isrc_rels"}
            try: r = mb(f"isrc/{isrc}", estricto=True, inc="artist-credits+artist-rels+work-rels")
            except Fallo: continue
            recs = r.get("recordings", [])
            if not recs: reg["estado"] = "sin_grabacion"
            else:
                def ptj(x):
                    d = abs((x.get("length") or 0) / 1000 - (dur or 0)) if x.get("length") and dur else 30
                    return difflib.SequenceMatcher(None, norm(x.get("title")), norm(titulo)).ratio() - min(d, 30) / 60
                x = max(recs, key=ptj); c = collections.defaultdict(list)
                for rel in x.get("relations", []):
                    if rel.get("target-type") == "artist" and rel.get("type") in TIPOS_GRAB:
                        nom = rel["artist"]["name"]; cat = TIPOS_GRAB[rel["type"]]
                        if nom not in c[cat]: c[cat].append(nom)
                    if rel.get("target-type") == "work":
                        w = rel.get("work", {}); reg.setdefault("obras", []).append(w.get("title")); reg.setdefault("obras_id", []).append(w.get("id"))
                reg.update({"estado": "ok", "mbid": x["id"], "titulo_mb": x.get("title"),
                            "artistas": [a.get("name") for a in x.get("artist-credit", []) if isinstance(a, dict)], "creditos": dict(c)})
            o.write(json.dumps(reg, ensure_ascii=False) + "\n"); o.flush()
            if n % 200 == 0: print(f"créditos {n}/{len(pend)} · {time.strftime('%H:%M')} · {n / max(time.time() - t0, 1) * 60:.0f} por minuto", file=sys.stderr, flush=True)
    print("créditos (todas) listo", file=sys.stderr, flush=True)

def creditos_continuo():
    """Repite mientras la extracción de Deezer siga sumando ISRC; termina cuando extraer.py dejó «listo» en su log."""
    log = os.path.join(AQUI, "extraer_completo.log")
    while True:
        n = creditos()
        termino = os.path.exists(log) and "listo" in open(log, encoding="utf-8", errors="ignore").read()[-2000:]
        if n == 0 and termino: break
        if n == 0: time.sleep(300)

if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else ""
    if modo == "generos": generos(int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 400)
    elif modo == "kappa": kappa()
    elif modo == "creditos": creditos_continuo()
    elif modo == "creditos-todas": creditos_todas()
    else: print(__doc__)
