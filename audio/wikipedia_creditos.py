"""Créditos por canción desde Wikipedia (inglés y español): productores y autores de cada tema, leídos de la lista de
canciones de la página del disco ({{Track listing}} / {{Lista de canciones}}) y, si no hay disco, del cuadro de la
canción ({{Infobox song}} / {{Ficha de sencillo}}). Sirve para completar los créditos con todas las
fuentes posibles; MusicBrainz casi no tiene créditos de música urbana latina (6 % de las escuchas en español).

Solo viajan a Wikipedia nombres de discos, canciones y artistas. Sin cuenta ni clave. De una en una, respetando el límite
de Wikimedia (429 con Retry-After). Retoma donde quedó. Primero los discos con más escuchas. Desde el 28-11-2026 los discos
se piden primero en lote por su título esperado (ver por_titulos); la búsqueda queda para los de 10 escuchas o más que
no aparecieron así y no son sencillos; la página de una canción, solo por título, para las de 10 escuchas o más.
Salida: audio/wp_creditos.jsonl, una línea por disco con las canciones emparejadas y sus créditos.
Uso: python3 audio/wikipedia_creditos.py [--min-escuchas 10]
"""
import collections, difflib, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__)); DJ = os.path.dirname(AQUI)
SALIDA = os.path.join(AQUI, "wp_creditos.jsonl")
UA = "DJClaudeLocal/0.1 (personal offline music analysis)"
_ult = [0.0]; _paso = [2.0]

class Limite(Exception):
    """Wikimedia sigue limitando: el disco no se da por hecho y se reintenta en otra corrida."""

def api(wiki, **q):
    """Wikimedia limita las consultas sin cuenta (error 429 con Retry-After). Se espera lo que pide, se aflojan las
    consultas y, si sigue limitando, se corta el disco sin anotarlo como hecho."""
    q.update(format="json", formatversion="2")
    url = f"https://{wiki}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q)
    for n in range(6):
        espera = _ult[0] + _paso[0] - time.monotonic()
        if espera > 0: time.sleep(espera)
        _ult[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                _paso[0] = max(2.0, _paso[0] * .95)
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                ra = int(e.headers.get("Retry-After") or 30); _paso[0] = min(12.0, _paso[0] * 1.5)
                print(f"429: espera {ra} s, paso {_paso[0]:.1f} s", file=sys.stderr, flush=True); time.sleep(ra + 2); continue
            if e.code == 404: return {}
            time.sleep(3 + 5 * n)
        except Exception:  # noqa: BLE001
            time.sleep(3 + 5 * n)
    raise Limite()

def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower()); s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s*[\(\[][^\)\]]*(feat|ft\.|with|con |remaster|version|versión|live|en vivo|edit|mix|album|álbum|song|canción|sencillo)[^\)\]]*[\)\]]", "", s)
    s = re.sub(r"\s+-\s+.*$", "", s)
    s = re.sub(r"[^a-z0-9ñ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()
def sim(a, b):
    a, b = norm(a), norm(b)
    return 1.0 if a and a == b else (difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0)

# ---------------- lectura de plantillas
def plantilla(w, nombres):
    """Devuelve el cuerpo de cada plantilla cuyo nombre esté en `nombres`, respetando llaves anidadas."""
    out = []
    for m in re.finditer(r"\{\{\s*(" + "|".join(nombres) + r")\s*[\|\n]", w, re.I):
        j, prof = m.start(), 0
        while j < len(w) - 1:
            if w[j:j + 2] == "{{": prof += 1; j += 2; continue
            if w[j:j + 2] == "}}":
                prof -= 1
                if prof == 0: out.append(w[m.end() - 1:j]); break
                j += 2; continue
            j += 1
    return out
def parametros(cuerpo):
    partes, prof, cur = [], 0, ""
    k = 0
    while k < len(cuerpo):
        dos = cuerpo[k:k + 2]
        if dos in ("{{", "[["): prof += 1; cur += dos; k += 2; continue
        if dos in ("}}", "]]"): prof -= 1; cur += dos; k += 2; continue
        if cuerpo[k] == "|" and prof == 0: partes.append(cur); cur = ""; k += 1; continue
        cur += cuerpo[k]; k += 1
    partes.append(cur); d = {}
    for p in partes:
        if "=" in p:
            a, b = p.split("=", 1); d[a.strip().lower()] = b.strip()
    return d
LISTAS = r"hlist|flatlist|plainlist|ubl|unbulleted list|lista horizontal|lista sin viñetas|lista simple|lista"
def nombres(valor, alias=None):
    """Lista de personas en un valor: hlist, flatlist, enlaces, saltos y comas; sin refs ni notas. Si se pasa `alias`,
    anota el nombre completo que se ve en el texto (y su apellido) apuntando al nombre del enlace, para resolver después
    las menciones que llevan solo el apellido."""
    v = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", valor or "", flags=re.S)
    v = re.sub(r"\{\{\s*(efn|refn|sfn|ref|r|nbsp|small|sup)\s*\|[^{}]*\}\}", "", v, flags=re.I)
    v = re.sub(r"\{\{\s*(" + LISTAS + r")\s*\|?", "", v, flags=re.I).replace("}}", "")
    v = re.sub(r"<br\s*/?>|\n\*|^\*|\n", "|", v)
    enl = []
    def guardar(m):
        enl.append((m.group(1), m.group(2) if m.group(2) else m.group(1))); return f"\x00{len(enl) - 1}\x00"
    v = re.sub(r"\[\[([^\]\|]*)(?:\|([^\]]*))?\]\]", guardar, v)
    piezas = []
    for p in re.split(r"\||,|;|\s+(?:and|y|&)\s+(?!the\s|los\s|las\s|la\s|el\s)", v):
        p = re.sub(r"''+|<[^>]+>|\{\{[^{}]*\}\}", "", p).strip(" *·-–\t")
        m = re.fullmatch(r"\x00(\d+)\x00(.*)", p)
        if m:
            destino, texto = enl[int(m.group(1))]
            p = re.sub(r"\s*\([^)]*\)$", "", destino).strip() or texto
            if alias is not None:
                for t in {texto.strip(), destino.strip()}:
                    if " " in t: alias[t.split()[-1].lower()] = alias.get(t.split()[-1].lower(), p) if alias.get(t.split()[-1].lower(), p) == p else None
        p = re.sub(r"\x00\d+\x00", "", p)
        p = re.sub(r"\s*\((co|add|addl|additional|adicional|vocal|misc|exec|executive|ejecutivo|remix|uncredited)[^)]*\)\.?$", "", p, flags=re.I).strip()
        if alias is not None and " " in p and p.split()[-1].lower() not in alias: alias[p.split()[-1].lower()] = p
        if 1 < len(p) < 60 and not re.match(r"^(none|ninguno|n/a|—|-)$", p, re.I) and p not in piezas: piezas.append(p)
    return piezas
def completar_apellidos(lista, alias):
    """En las listas de canciones, a partir de la segunda mención suele ir solo el apellido: se completa con la primera."""
    out = []
    for n in lista:
        if " " not in n and alias.get(n.lower()): n = alias[n.lower()]
        if n not in out: out.append(n)
    return out

def leer_lista(w):
    """Canciones de un disco: [{titulo, productores, autores}] desde todas sus listas de canciones."""
    filas = []
    for cuerpo in plantilla(w, ["Track listing", "Tracklist", "Lista de canciones", "Lista de pistas"]):
        p = parametros(cuerpo); extra = (p.get("extra_column") or p.get("columna_extra") or "").lower()
        es_prod = bool(re.search(r"produc|director|realiza", extra))
        alias = {}
        for k in sorted((int(m.group(1)) for m in (re.match(r"(?:title|título|titulo)(\d+)$", x) for x in p) if m)):
            titulo = re.sub(r"\[\[(?:[^\]\|]*\|)?([^\]]*)\]\]", r"\1", p.get(f"title{k}") or p.get(f"título{k}") or p.get(f"titulo{k}") or "")
            titulo = re.sub(r"''+|\{\{[^{}]*\}\}|<[^>]+>", "", titulo).strip(' "“”')
            aut = nombres(p.get(f"writer{k}") or p.get(f"escritor{k}") or p.get(f"autor{k}") or p.get(f"compositor{k}") or "", alias)
            prod = nombres(p.get(f"extra{k}") or "", alias) if es_prod else []
            filas.append(dict(titulo=titulo, autores=completar_apellidos(aut, alias), productores=completar_apellidos(prod, alias)))
    return filas
def leer_ficha(w):
    for cuerpo in plantilla(w, ["Infobox song", "Infobox single", "Ficha de sencillo", "Ficha de canción"]):
        p = parametros(cuerpo)
        prod = nombres(p.get("producer") or p.get("productor") or p.get("productores") or "")
        aut = nombres(p.get("writer") or p.get("songwriter") or p.get("escritor") or p.get("compositor") or p.get("autor") or "")
        if prod or aut: return dict(productores=prod, autores=aut)
    return None

def buscar_pagina(wiki, consulta, nombre, artista, tipo):
    """Una sola consulta: los tres primeros resultados de la búsqueda con su texto completo."""
    r = api(wiki, action="query", generator="search", gsrsearch=consulta, gsrlimit=3, gsrnamespace=0,
            prop="revisions", rvprop="content", rvslots="main")
    paginas = sorted((r.get("query") or {}).get("pages", []), key=lambda p: p.get("index", 99))
    for pg in paginas:
        t = pg.get("title", "")
        if sim(re.sub(r"\s*\(.*\)$", "", t), nombre) < .82: continue
        w = ((pg.get("revisions") or [{}])[0].get("slots") or {}).get("main", {}).get("content", "")
        if norm(artista) and norm(artista) not in norm(w[:6000]): continue
        if tipo == "disco" and not plantilla(w, ["Track listing", "Tracklist", "Lista de canciones", "Lista de pistas"]): continue
        return t, w
    return None, ""

FICHA_MIN = 25
BUSQUEDA_MIN = 10  # discos con menos escuchas: solo la consulta en lote por título, sin búsqueda (28-11-2026)
PLANTILLAS_LISTA = ["Track listing", "Tracklist", "Lista de canciones", "Lista de pistas"]

# ---------------- consulta en lote por título (28-11-2026)
# Wikimedia limita por número de consultas (unas 9 por minuto sin cuenta), no por su tipo, y una búsqueda resuelve un solo
# disco. Una consulta por títulos pide hasta 50 páginas a la vez («Astroworld (Travis Scott album)», «Astroworld (album)»,
# «Astroworld»; para canciones «X (Y song)», «X (song)», «X»), sigue las redirecciones y trae el texto. La búsqueda queda
# solo para discos de verdad (no sencillos) con 10 escuchas o más que no aparecieron por título; la página de la canción
# se pide solo por título, para las canciones con 10 escuchas o más que la lista del disco no cubrió.
LIMPIAR = re.compile(r"\s*[\(\[][^\)\]]*(deluxe|edition|edición|remaster|expanded|anniversary|aniversario|version|versión|bonus|special|especial)[^\)\]]*[\)\]]", re.I)
def titulo_limpio(album):
    s = LIMPIAR.sub("", album or ""); s = re.sub(r"\s+-\s+.*$", "", s).strip()
    return "" if re.search(r"[|#<>\[\]{}]", s) else s

def candidatos(wiki, album, artista):
    a = titulo_limpio(album)
    if not a: return []
    if wiki == "en": return [f"{a} ({artista} album)", f"{a} (album)", a]
    return [f"{a} (álbum de {artista})", f"{a} (álbum)", a]

def candidatos_cancion(wiki, titulo, artista):
    a = titulo_limpio(norm_titulo_cancion(titulo))
    if not a: return []
    if wiki == "en": return [f"{a} ({artista} song)", f"{a} (song)", a]
    return [f"{a} (canción de {artista})", f"{a} (canción)", f"{a} (sencillo)", a]

def norm_titulo_cancion(t):
    """Quita «(feat. …)», «- Remastered 2011» y parecidos, conservando mayúsculas y tildes."""
    t = re.sub(r"\s*[\(\[][^\)\]]*(feat|ft\.|with|con |remaster|version|versión|live|en vivo|edit|mix)[^\)\]]*[\)\]]", "", t or "", flags=re.I)
    return re.sub(r"\s+-\s+.*$", "", t).strip()

def por_titulos(wiki, titulos):
    """{candidato: (título real, texto)} para los títulos que existen, en consultas de 50."""
    titulos = list(dict.fromkeys(titulos)); out = {}
    for j in range(0, len(titulos), 50):
        lote = titulos[j:j + 50]
        q = (api(wiki, action="query", titles="|".join(lote), redirects=1, prop="revisions", rvprop="content", rvslots="main")
             .get("query") or {})
        normal = {x["from"]: x["to"] for x in q.get("normalized", [])}
        red = {x["from"]: x["to"] for x in q.get("redirects", [])}
        pags = {p.get("title"): p for p in q.get("pages", []) if not p.get("missing") and not p.get("invalid")}
        for c in lote:
            t = normal.get(c, c); t = red.get(t, t); p = pags.get(t)
            w = ((p.get("revisions") or [{}])[0].get("slots") or {}).get("main", {}).get("content", "") if p else ""
            if w: out[c] = (t, w)
    return out

def pagina_disco(wiki, palabra, album, artista, pre, con_busqueda):
    for c in candidatos(wiki, album, artista):
        if c not in pre: continue
        t, w = pre[c]
        if norm(artista) and norm(artista) not in norm(w[:6000]): continue
        if not plantilla(w, PLANTILLAS_LISTA): continue
        return t, w
    if con_busqueda: return buscar_pagina(wiki, f"{album} {artista} {palabra}", album, artista, "disco")
    return None, ""

def ficha_cancion(wiki, titulo, artista, pre):
    for c in candidatos_cancion(wiki, titulo, artista):
        if c not in pre: continue
        t, w = pre[c]
        if norm(artista) and norm(artista) not in norm(w[:6000]): continue
        f = leer_ficha(w)
        if f: return t, f
    return None, None

def emparejar(w, canciones, T, faltan, reg, wiki, titulo, extra=None):
    filas = [f for f in leer_lista(w) if f["productores"] or f["autores"]]
    for i in list(faltan):
        mejor = max(filas, key=lambda f: sim(f["titulo"], T[i][1]), default=None)
        if mejor and sim(mejor["titulo"], T[i][1]) >= .85:
            reg["canciones"].append({"id": T[i][0], "titulo": T[i][1], "fuente": f"wikipedia-{wiki}", "pagina": titulo,
                                     "productores": mejor["productores"], "autores": mejor["autores"], **(extra or {})}); faltan.discard(i)

def repaso(D, discos):
    """Discos que la búsqueda dejó sin página: se prueban otra vez por título en lote y lo hallado se agrega en una línea
    nueva marcada «repaso» (creditos.py suma todas las líneas, así que no se pisa nada)."""
    T, A, L = D["T"], D["A"], D["L"]
    todos = [json.loads(l) for l in open(SALIDA, encoding="utf-8")]
    ya = {r["clave"] for r in todos if r.get("canciones") or r.get("repasado")}
    vacios = list({r["clave"]: r for r in todos if r["clave"] not in ya}.values())
    print(f"repaso de {len(vacios)} discos sin página", file=sys.stderr, flush=True); hallados = 0
    with open(SALIDA, "a", encoding="utf-8") as o:
        for j in range(0, len(vacios), BLOQUE):
            grupo = vacios[j:j + BLOQUE]
            try: pre = {wiki: por_titulos(wiki, [c for r in grupo for c in candidatos(wiki, r["album"], r["artista"])]) for wiki in ("en", "es")}
            except Limite: continue
            for r in grupo:
                a, b = r["clave"].split(":"); canciones = discos.get((int(a), int(b)), [])
                reg = {"clave": r["clave"], "album": r["album"], "artista": r["artista"], "canciones": [], "repasado": True}
                faltan = set(canciones)
                for wiki in ("en", "es"):
                    if not faltan: break
                    titulo, w = pagina_disco(wiki, "", r["album"], r["artista"], pre[wiki], False)
                    if titulo: emparejar(w, canciones, T, faltan, reg, wiki, titulo, {"repaso": True})
                hallados += bool(reg["canciones"])
                o.write(json.dumps(reg, ensure_ascii=False) + "\n"); o.flush()
    print(f"repaso listo: {hallados} discos con página nueva", file=sys.stderr, flush=True)

BLOQUE = 13

def main():
    global FICHA_MIN
    minimo = int(sys.argv[sys.argv.index("--min-escuchas") + 1]) if "--min-escuchas" in sys.argv else 0
    FICHA_MIN = int(sys.argv[sys.argv.index("--ficha-min") + 1]) if "--ficha-min" in sys.argv else BUSQUEDA_MIN
    D = json.load(open(os.path.join(DJ, "dj_datos.json"), encoding="utf-8")); T, A, L = D["T"], D["A"], D["L"]
    discos = collections.defaultdict(list)
    for i, t in enumerate(T): discos[(t[3], t[2])].append(i)
    if "--repaso" in sys.argv: return repaso(D, discos)
    orden = sorted(discos, key=lambda k: -sum(T[i][4] for i in discos[k]))
    hechos = set()
    if os.path.exists(SALIDA):
        for l in open(SALIDA, encoding="utf-8"):
            try: hechos.add(json.loads(l)["clave"])
            except Exception: pass  # noqa: BLE001
    pend = [k for k in orden if f"{k[0]}:{k[1]}" not in hechos and sum(T[i][4] for i in discos[k]) >= minimo]
    print(f"discos pendientes {len(pend)} (ya hechos {len(hechos)})", file=sys.stderr, flush=True); t0 = time.time()
    sencillo = lambda k: len(discos[k]) == 1 and sim(L[k[0]], T[discos[k][0]][1]) >= .85
    pre = {"en": {}, "es": {}}; bloque_fallido = False
    with open(SALIDA, "a", encoding="utf-8") as o:
        for n, k in enumerate(pend):
            if n % BLOQUE == 0:  # consultas en lote por idioma para los próximos 13 discos y sus canciones de 10+ escuchas
                bloque = pend[n:n + BLOQUE]; bloque_fallido = False
                for wiki in pre:
                    tit = [c for x in bloque for c in candidatos(wiki, L[x[0]], A[x[1]][0])]
                    tit += [c for x in bloque for i in discos[x] if T[i][4] >= FICHA_MIN for c in candidatos_cancion(wiki, T[i][1], A[x[1]][0])]
                    try: pre[wiki] = por_titulos(wiki, tit)
                    except Limite: pre[wiki] = {}; bloque_fallido = True
                if bloque_fallido:  # sin la consulta en lote un sencillo quedaría «sin página» por error: se deja para otra corrida
                    print(f"bloque de {len(bloque)} discos sin terminar (falló la consulta en lote)", file=sys.stderr, flush=True)
            if bloque_fallido: continue
            album, artista = L[k[0]], A[k[1]][0]; canciones = discos[k]
            reg = {"clave": f"{k[0]}:{k[1]}", "album": album, "artista": artista, "canciones": []}
            con_busqueda = sum(T[i][4] for i in canciones) >= BUSQUEDA_MIN and not sencillo(k)
            try:
                faltan = set(canciones)
                for wiki, palabra in (("en", "album"), ("es", "álbum")):
                    if not faltan: break
                    # en español solo se busca si el artista no canta en inglés (la consulta en lote sí va siempre)
                    buscar = con_busqueda and not (wiki == "es" and A[k[1]][3] == "en")
                    titulo, w = pagina_disco(wiki, palabra, album, artista, pre[wiki], buscar)
                    if titulo: emparejar(w, canciones, T, faltan, reg, wiki, titulo)
                # canciones sueltas (sencillos) o que no aparecieron en la lista del disco: la página de la canción, por título
                for i in sorted(faltan, key=lambda i: -T[i][4]):
                    if T[i][4] < FICHA_MIN: continue
                    for wiki in ("en", "es"):
                        titulo, f = ficha_cancion(wiki, T[i][1], artista, pre[wiki])
                        if f:
                            reg["canciones"].append({"id": T[i][0], "titulo": T[i][1], "fuente": f"wikipedia-{wiki}-ficha", "pagina": titulo, **f}); break
            except Limite:
                print(f"disco sin terminar por el límite de Wikimedia: {album}", file=sys.stderr, flush=True); continue
            o.write(json.dumps(reg, ensure_ascii=False) + "\n"); o.flush()
            if n % 50 == 0: print(f"discos {n}/{len(pend)} · {time.strftime('%H:%M')} · {n / max(time.time() - t0, 1) * 60:.0f} por minuto", file=sys.stderr, flush=True)
    print("wikipedia listo", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
