"""Motor de playlists por contexto (ronda 4, 02-12-2026): un solo motor para gym, trabajo, sábado y noche.

Qué canciones: el orden que ganó (o empató arriba) en la ronda 4 para cada contexto, guardado en
evaluacion/r4_puntajes_actuales.json: EASE con el perfil de lo que sonó en ese contexto (gym, trabajo, noche) y session-kNN
(sábado), siempre sin lo que sonó en ese contexto en los últimos 60 días. Se quita además lo que ya sonó en las playlists
de DJ Claude de los últimos 21 días (7 hasta el 10-12-2026), incluidas las que el motor armó
hoy para otros contextos (desde el 09-12-2026).
En qué orden: un plan de energía por contexto y una búsqueda en haz que en cada lugar suma el puesto en ese orden, la
cercanía a la energía que pide el plan y una transición mezclable con la anterior (tono compatible y tempo a ±6 %).
Verificación impresa: Spearman entre el plan y la curva lograda, y proporción de transiciones mezclables.
Reglas del perfil de oyente (ronda 10, 02-12-2026; juzgadas con r10_juez.py según REGLA_RONDA10.md):
  P1 anclas conocidas en Descubrir: cada quinto lugar, una conocida que te gusta y no suena hace tiempo (corta las rachas)
  P2 sonido menor y oscuro: pequeño premio al tono menor y al ánimo bajo (lo alegre y lo mayor se saltan más)
  P3 reloj: la tarde de trabajo sube hacia el pico de las 16 h y la noche baja de a poco
  P4 idioma por hora: de noche, leve premio al inglés; de día (trabajo y sábado), al español
  P5 gym sin novedad: solo canciones con 3 reproducciones o más
  P6 desgaste: castigo a lo que ya sonó 5 veces o más en los últimos 3 meses
  P7 orden fijo: la lista se acompaña con el aviso de ponerla en orden (en aleatorio saltás mucho más)
Uso: ~/.venvs/dj-audio/bin/python motor_playlists.py [gym|trabajo|sabado|noche|dormidas|descubrir|todos]
       [--reglas P1,P2,... | --sin-perfil] [--salida DIR] [--sin-cabina]
"""
import bisect, collections, datetime as dt, glob, json, math, os, re, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
TODAS_REGLAS = ["P1", "P2", "P3", "P4", "P5", "P6", "P7"]
APAGADO = []  # razones por las que el motor apagó lo aprendido (juicios sellados), si las hay
def reglas_vigentes():
    """Ronda 10: quedan las siete. Ronda 11 (regla sellada 02-12-2026), aplicada sin intervención: P1 y P2 siguen solo si su efecto en
    el experimento del aleatorio excluye el cero; si el motor con reglas no le gana a lo servido por Spotify, queda solo el aviso P7;
    y si el juicio con el historial nuevo no aprueba al motor, también."""
    base = list(TODAS_REGLAS); ev = os.path.join(AQUI, "evaluacion")
    lee = lambda n: json.load(open(os.path.join(ev, n), encoding="utf-8")) if os.path.exists(os.path.join(ev, n)) else None
    a = lee("resultados_r11_aleatorio.json")
    if a:
        for r in ("P1", "P2"):
            if a[r]["decision"] != "se queda como mejora" and r in base: base.remove(r)
        if a["OPE"]["decision"] != "el motor se queda con reglas": base = ["P7"]; APAGADO.append("r11")
    rv = lee("resultados_r11_reserva.json")  # decisión posterior al sello (02-12-2026), declarada: lo que falla en el único tramo intacto sale
    if rv and rv.get("V2_P6_gastadas", {}).get("veredicto") == "falla" and "P6" in base: base.remove("P6")
    # ronda 12: queda solo lo que pasó su propia prueba en el barrido exhaustivo, si el motor final le gana a Spotify
    r12, o12 = lee("resultados_r12_atributos.json"), lee("resultados_r12_ope.json")
    if r12 and o12 and o12.get("decision") == "se instala el motor final" and base != ["P7"]:
        exige = {"P2": ("oscuro_alto (P2)", -1), "P3": ("P3 energía alta: tarde menos noche", -1), "P4": ("P4 español: día menos noche", -1), "P5": ("P5 nueva en el gym", 1)}
        for r_, (k_, sg) in exige.items():
            t_ = r12["pruebas"].get(k_)
            if r_ in base and not (t_ and t_["pasa"] and t_["signo"] == sg): base.remove(r_)
    f = lee("resultados_r11_futuro.json")
    if f and f.get("motor_pasa") is False: base = ["P7"]; APAGADO.append("futuro")
    return base
def terminos_r12():
    """Ronda 12: características que pasaron el barrido (réplica + IC + BH) y cambian a qué canción le toca; peso ±0,04 según su signo."""
    ev = os.path.join(AQUI, "evaluacion"); a, o = (os.path.join(ev, n) for n in ("resultados_r12_atributos.json", "resultados_r12_ope.json"))
    if not (os.path.exists(a) and os.path.exists(o)) or json.load(open(o, encoding="utf-8")).get("decision") != "se instala el motor final": return {}, {}
    r = json.load(open(a, encoding="utf-8"))
    return {k: -.04 * t["signo"] for k, t in r["pruebas"].items() if t["pasa"] and not k.startswith("P") and k not in ("oscuro_alto (P2)", "energia_alta")}, r["umbrales"]
REGLAS_ADOPTADAS = reglas_vigentes()
def anclas_por_10s():
    """Ronda 11, S1: si se confirmó, las anclas se ordenan por la parte de sus arranques que pasó de 10 s."""
    a = os.path.join(AQUI, "evaluacion", "resultados_r11_aleatorio.json")
    return os.path.exists(a) and json.load(open(a, encoding="utf-8")).get("S1", {}).get("decision") == "las anclas se eligen por supervivencia a 10 s"
_arg = sys.argv[1:]
def _opt(nombre, defecto=None):
    if nombre in _arg:
        k = _arg.index(nombre); v = _arg[k + 1] if k + 1 < len(_arg) else defecto; del _arg[k:k + 2]; return v
    return defecto
_r = _opt("--reglas")
REGLAS = set() if "--sin-perfil" in _arg else set(_r.split(",")) if _r else set(REGLAS_ADOPTADAS)
SALIDA = _opt("--salida") or None
SIN_CABINA = "--sin-cabina" in _arg
_arg = [a for a in _arg if a not in ("--sin-perfil", "--sin-cabina")]
D = json.load(open(os.path.join(AQUI, "dj_datos.json"), encoding="utf-8")); T, A = D["T"], D["A"]
ACT = json.load(open(os.path.join(AQUI, "evaluacion", "r4_puntajes_actuales.json"), encoding="utf-8"))
HOY = dt.datetime.now(dt.timezone(dt.timedelta(hours=-6))).date()
CABINA = os.path.expanduser("~/DJ-CLAUDE-CABINA")
FEAT = re.compile(r"[\(\[](?:feat\.?|ft\.?|with|con)\s+([^\)\]]+)[\)\]]", re.I)
PIEZA = re.compile(r"\b(intro|outro|interlud\w*|skit|acapella|a cappella|slowed|sped up)\b", re.I)
CAM_MAJ = [8, 3, 10, 5, 12, 7, 2, 9, 4, 11, 6, 1]; CAM_MIN = [5, 12, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10]
def cam(k, m): return None if k is None or k < 0 else ((CAM_MAJ[k], "B") if m == 1 else (CAM_MIN[k], "A"))
def cdist(a, b):
    if not a or not b: return 3
    d = min((a[0] - b[0]) % 12, (b[0] - a[0]) % 12); return d if a[1] == b[1] else (1 if d == 0 else d + 1)
def dbpm(a, b): return min(abs(a - b), abs(a * 2 - b), abs(a / 2 - b)) / b
def mezclable(a, b): return cdist(a["cam"], b["cam"]) <= 1 and dbpm(a["bpm"], b["bpm"]) <= .06
def clave(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", (s or "").lower()); s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9ñ]+", " ", re.sub(r"^the ", "", s)).strip()
def quienes(t, a):
    m = FEAT.search(t or ""); return {clave(a)} | ({clave(x) for x in re.split(r",|&| and | y ", m.group(1)) if clave(x)} if m else set())

# lo que ya sonó en playlists de DJ Claude en la ventana (21 días desde el 10-12-2026; antes 7)
VENTANA_DIAS = 21
# El orden de cada contexto trae 1.500 canciones: si la ventana deja muy pocas, se achica (21 → 14 → 7 → 3 → 0) y se avisa.
usadas = set(); usadas_hoy = collections.defaultdict(set)  # usadas_hoy: salidas del motor de hoy, por contexto
usadas_por_fecha = collections.defaultdict(set)
for f in glob.glob(os.path.join(AQUI, "setlists", "*.json")):
    try: fecha = dt.date.fromisoformat(os.path.basename(f)[:10])
    except ValueError: continue
    if (HOY - fecha).days <= VENTANA_DIAS:
        ids = {c["id"] for c in json.load(open(f, encoding="utf-8")).get("canciones", []) if c.get("id")}
        if fecha == HOY and "_contexto_" in os.path.basename(f):  # lo de hoy del motor cuenta para los demás contextos, no para el suyo (09-12-2026)
            usadas_hoy[os.path.basename(f).split("_contexto_", 1)[1][:-5]] |= ids
        else: usadas |= ids; usadas_por_fecha[fecha] |= ids
aud = {}
for l in open(os.path.join(AQUI, "audio", "rasgos_audio.jsonl"), encoding="utf-8"):
    r = json.loads(l)
    if r.get("estado") == "ok": aud[r["id"]] = (r["audio"]["graves"], r["audio"].get("onset_m", 0))
gs = sorted(v[0] for v in aud.values()); os_ = sorted(v[1] for v in aud.values())
pct = lambda arr, v: bisect.bisect_left(arr, v) / len(arr)

PESOS = {"calidad": .35, "curva": .30, "mezcla": .35, "decae": 500}  # elegido el 02-12 en un barrido de 4: cumple la meta en 3 de 4 contextos sin hundir el puesto
PLANES = {
    "gym": {"titulo": "Gym", "plan": [("Calentamiento", .45), ("Calentamiento", .60)] + [("Bloque de fuerza", x) for x in (.70, .75, .79, .82, .85)]
            + [("Primer pico", .95), ("Primer pico", .97), ("Respiro para el agua", .62)] + [("Segundo bloque", x) for x in (.78, .82, .85, .88, .91)]
            + [("Pico final", .98), ("Pico final", .99), ("Enfriamiento", .55), ("Enfriamiento", .35)],
            "energia": {"Calentamiento": (.55, .75), "Bloque de fuerza": (.68, 1), "Primer pico": (.78, 1), "Respiro para el agua": (.5, .78),
                        "Segundo bloque": (.68, 1), "Pico final": (.78, 1), "Enfriamiento": (.45, .72)}, "potencia": True},
    "trabajo": {"titulo": "Tarde de trabajo", "plan": [("Arranque" if k < 6 else "Concentración" if k < 40 else "Cierre",
                .52 + .22 * math.sin(2 * math.pi * 2 * k / 47 - math.pi / 2) * (1 if k < 40 else .5)) for k in range(48)], "energia": collections.defaultdict(lambda: (.35, .82)), "potencia": False},
    "sabado": {"titulo": "Sábado", "plan": [("Despertar", .25 + .45 * k / 9) for k in range(10)] + [("Ordenar y moverse", .7 + .08 * math.sin(k)) for k in range(20)]
               + [("Bajar", .65 - .05 * k) for k in range(6)], "energia": collections.defaultdict(lambda: (.35, .88)), "potencia": False},
    "noche": {"titulo": "Noche", "plan": [("Noche", .40 + .18 * math.sin(2 * math.pi * 1.5 * k / 35) + .05 * k / 35) for k in range(36)],
              "energia": collections.defaultdict(lambda: (.25, .72)), "potencia": False},
    # modos (ronda 6): con los modelos ya validados en vez de pesos a mano
    "dormidas": {"titulo": "Dormidas que vuelven", "plan": [("Volver", .35 + .4 * math.sin(math.pi * k / 39)) for k in range(40)],
                 "energia": collections.defaultdict(lambda: (.20, .92)), "potencia": False},
    "descubrir": {"titulo": "Descubrir en tu archivo", "plan": [("Descubrir", .40 + .3 * math.sin(math.pi * k / 39)) for k in range(40)],
                  "energia": collections.defaultdict(lambda: (.20, .92)), "potencia": False},
}

if "P3" in REGLAS:  # el reloj del perfil: energía que sube hacia las 16 h en la tarde de trabajo y noche que baja de a poco
    PLANES["trabajo"]["plan"] = [("Arranque" if k < 6 else "Concentración" if k < 40 else "Cierre",
                                  .42 + .28 * math.exp(-((k - 30) / 14) ** 2) + .06 * math.sin(2 * math.pi * k / 12)) for k in range(48)]
    PLANES["noche"]["plan"] = [("Noche", .55 - .22 * k / 35 + .10 * math.sin(2 * math.pi * 1.5 * k / 35)) for k in range(36)]
if "P1" in REGLAS:  # anclas conocidas cada cinco lugares en Descubrir
    PLANES["descubrir"]["plan"] = [("Ancla conocida" if (k + 1) % 5 == 0 else "Descubrir", .40 + .3 * math.sin(math.pi * k / 39)) for k in range(40)]
FAMT = D["meta"]["fam"]; INF = D.get("inf", {})
def lang_de(a):
    return A[a][3] or (INF.get("lang", {}).get(str(a)) or [None])[0]
LASTM = D["meta"]["lastM"]
def recientes(t):  # reproducciones de los últimos 3 meses del historial
    m = t[12] or []; return sum(m[k + 1] for k in range(0, len(m), 2) if m[k] >= LASTM - 2)

TERM, UMB = terminos_r12() if (REGLAS and not APAGADO and "--sin-perfil" not in sys.argv) else ({}, {})
_ext = {}
def _cargar_ext():
    if _ext: return _ext
    dz = {}
    for l in open(os.path.join(AQUI, "audio", "rasgos_audio.jsonl"), encoding="utf-8"):
        r = json.loads(l); m = r.get("match") or {}
        if m.get("aceptado") and m.get("dz_dur"): dz[r["id"]] = m["dz_dur"]
    _ext["dur"] = dz
    _ext["nucleo"] = set(json.load(open(os.path.join(AQUI, "evaluacion", "resultados_r9_perfil_descubrimiento.json"), encoding="utf-8"))["G_lealtad"]["nucleo"][:15])
    if "productor_top20" in TERM:
        sys.path.insert(0, os.path.join(AQUI, "audio")); import creditos as _cr
        por, _ = _cr.cargar(D); top = {_cr.clave(p[0]) for p in D["cred"]["productores"][:20]}
        _ext["prod"] = {i: bool(set(v.get("productores", [])) & top) for i, v in por.items()}
    if "reputacion_10s" in TERM:
        sys.path.insert(0, os.path.join(AQUI, "evaluacion")); import comun as _c
        ini, ok10 = collections.Counter(), collections.Counter()
        for e in _c.cargar_eventos()[0]: u = e.uri.split(":")[-1]; ini[u] += 1; ok10[u] += e.ms >= 10000
        _ext["s10"] = {u: ok10[u] / ini[u] for u in ini if ini[u] >= 3}
    return _ext
def atributo(nom, c):
    t = T[c["i"]]; fe = t[15] or (t[24] if len(t) > 24 else 0); x = _cargar_ext()
    if nom == "groove_alto": return float(c["Dz"] * 100 > UMB[nom])
    if nom == "bpm_alto": return float(c["bpm"] > UMB[nom])
    if nom == "acustica_alta": return None if not fe or fe[4] is None or fe[4] < 0 else float(fe[4] > UMB[nom])
    if nom == "graves_altos": b = aud.get(c["id"], (None, None))[0]; return None if b is None else float(b > UMB[nom])
    if nom == "duracion_larga": d = x["dur"].get(c["id"]); return None if d is None else float(d > UMB[nom])
    if nom == "antigua (5+ años)": return None if not t[17] else float(HOY.year - t[17] >= 5)
    if nom == "en_espanol": return 1. if c["lang"] == "es" else 0. if c["lang"] == "en" else None
    if nom == "urbano_latino":
        f = FAMT.get(A[t[2]][1].split(",")[0], 8) if A[t[2]][1] else (INF.get("fam", {}).get(str(t[2])) or [8])[0]
        return None if f == 8 else float(f == 0)
    if nom == "artista_nucleo": return float(c["a"] in x["nucleo"])
    if nom == "productor_top20": v = x.get("prod", {}).get(c["i"]); return None if v is None else float(v)
    if nom == "en_rotacion (5+ en 90 días)": return float(c["rec"] >= 5)
    if nom == "reputacion_10s": v = x.get("s10", {}).get(c["id"]); return None if v is None else float(v > UMB[nom])
    if nom == "muy_escuchada (33+)": return float(t[4] >= 33)
    return None

def orden_de(ctx):
    """El orden de candidatas de cada contexto o modo, con el método que ganó su prueba."""
    if ctx in ACT: return ACT[ctx]["orden"], ACT[ctx]["metodo"]
    if ctx == "dormidas":  # ronda 2: la probabilidad aprendida de volver (fila 20) ganó «volver a las dormidas»
        return [[i, t[0]] for i, t in sorted(enumerate(T), key=lambda x: (-x[1][20], x[0])) if t[20] is not None and t[20] >= 0], "vuelta"
    if ctx == "descubrir":  # ronda 5: probabilidad de adoptar (fila 19) combinada por puestos con lo que elegiste a propósito
        base = [i for i, t in enumerate(T) if t[19] is not None and t[19] >= 0 and not t[14] and not t[18] and 1 <= t[4] <= 3]
        ele = {i: min(T[i][10] + T[i][11], T[i][4]) for i in base}
        r_pc = {i: k for k, i in enumerate(sorted(base, key=lambda i: (-T[i][19], i)))}
        r_el = {i: k for k, i in enumerate(sorted([i for i in base if ele[i] > 0], key=lambda i: (-ele[i], -T[i][19], i)))}
        sc = {i: 1 / (60 + r_pc[i]) + (1 / (60 + r_el[i]) if i in r_el else 0) for i in base}
        return [[i, T[i][0]] for i in sorted(base, key=lambda i: (-sc[i], i))], "adopcion+intencion"
    raise KeyError(ctx)

def armar(ctx, dias=None):
    cfg = PLANES[ctx]; PLAN = cfg["plan"]; orden, metodo = orden_de(ctx)
    base_v = usadas if dias is None else set().union(*(v for f_, v in usadas_por_fecha.items() if (HOY - f_).days <= dias))
    vetadas = base_v.union(*(v for k, v in usadas_hoy.items() if k != ctx))
    dias = VENTANA_DIAS if dias is None else dias
    cand = []
    fuentes = [(orden, False)]
    if "P1" in REGLAS and ctx == "descubrir":
        pool = orden_de("dormidas")[0][:400]
        if anclas_por_10s():
            sys.path.insert(0, os.path.join(AQUI, "evaluacion")); import comun as _c
            ini10 = collections.Counter(); ini = collections.Counter()
            for e in _c.cargar_eventos()[0]: u = e.uri.split(":")[-1]; ini[u] += 1; ini10[u] += e.ms >= 10000
            pool = sorted(pool, key=lambda x: -(ini10[x[1]] / ini[x[1]] if ini[x[1]] else 0))
        fuentes.append((pool, True))
    for orden_f, es_ancla in fuentes:
      for r, (i, sid) in enumerate(orden_f):
        t = T[i]
        if not sid or sid in vetadas or PIEZA.search(t[1] or "") or t[8] > 45: continue
        if "P5" in REGLAS and ctx == "gym" and t[4] < 3: continue
        fe = t[15] or (t[24] if len(t) > 24 else 0)
        if not fe or not fe[3]: continue
        E, Dz, Va = fe[0] / 100, fe[1] / 100, fe[2] / 100
        b, o = aud.get(sid, (None, None))
        nivel = (.50 * E + .20 * pct(gs, b) + .15 * pct(os_, o) + .15 * Dz) if (cfg["potencia"] and b is not None) else (.55 * E + .25 * Dz + .20 * Va)
        cand.append(dict(i=i, id=sid, t=t[1], a=A[t[2]][0], E=E, Dz=Dz, Va=Va, bpm=fe[3], cam=cam(fe[5], fe[6]), nivel=nivel, puesto=r + 1, ancla=es_ancla,
                         lang=lang_de(t[2]), rec=recientes(t),
                         calidad=math.exp(-r / PESOS["decae"]), p=t[4], dn=t[9], af=t[13], fuente="Spotify" if t[15] else "audio propio",
                         dur=min(max(t[5] / t[4], 1.8), 6.5) * 60 if t[4] else 210, quien=quienes(t[1], A[t[2]][0])))
    for c in cand:  # términos de la ronda 12: fijos por canción, se calculan una vez
        c["term"] = sum(w_t * x_t for n_t, w_t in TERM.items() for x_t in [atributo(n_t, c)] if x_t is not None)
    srt = sorted(c["nivel"] for c in cand)
    for c in cand: c["pp"] = pct(srt, c["nivel"])
    pre = [c for c in cand if not c["ancla"]][:900] + [c for c in cand if c["ancla"]][:300]
    def ganancia(sec, c, k):
        g = PESOS["calidad"] * c["calidad"] + PESOS["curva"] * max(0, 1 - abs(c["pp"] - PLAN[k][1]) / .25)
        if "P2" in REGLAS:  # menor y oscuro: de −0,04 a +0,04
            menor = 1. if (c["cam"] and c["cam"][1] == "A") else 0. if c["cam"] else .5
            g += .08 * (.5 * menor + .5 * (1 - c["Va"]) - .5)
        if "P4" in REGLAS and ((ctx == "noche" and c["lang"] == "en") or (ctx in ("trabajo", "sabado") and c["lang"] == "es")): g += .03
        if "P6" in REGLAS: g -= .06 if c["rec"] >= 9 else .03 if c["rec"] >= 5 else 0
        g += c["term"]
        if sec:
            p = sec[-1]; g += PESOS["mezcla"] * (1 if mezclable(p, c) else .5 if cdist(p["cam"], c["cam"]) <= 1 or dbpm(p["bpm"], c["bpm"]) <= .06 else 0)
        return g
    def valido(sec, c, k):
        lo, hi = cfg["energia"][PLAN[k][0]]
        if any(x["id"] == c["id"] for x in sec) or not (lo <= c["E"] <= hi): return False
        if "P1" in REGLAS and ctx == "descubrir" and (PLAN[k][0] == "Ancla conocida") != c["ancla"]: return False
        cuenta = collections.Counter(q for x in sec for q in x["quien"])
        return not any(cuenta[q] >= 2 for q in c["quien"]) and not (sec and sec[-1]["quien"] & c["quien"])
    haz = [([], 0.)]
    for k in range(len(PLAN)):
        nuevo = []
        for sec, val in haz:
            ops = sorted(((ganancia(sec, c, k), c) for c in pre if valido(sec, c, k)), key=lambda x: -x[0])[:12]
            nuevo += [(sec + [c], val + g) for g, c in ops]
        vistos, haz = set(), []
        for sec, val in sorted(nuevo, key=lambda x: -x[1]):
            if sec[-1]["id"] in vistos: continue
            vistos.add(sec[-1]["id"]); haz.append((sec, val))
            if len(haz) >= 40: break
    if not haz:  # la ventana dejó muy pocas candidatas para el plan: se achica y se avisa
        sig = [d_ for d_ in (14, 7, 3, 0) if d_ < dias]
        if not sig: raise RuntimeError(f"{ctx}: no alcanzan las candidatas ni sin ventana")
        print(f"aviso: {ctx} no se llena sin repetir {dias} días; se arma sin repetir {sig[0]}", file=sys.stderr)
        return armar(ctx, sig[0])
    lista = haz[0][0]
    def spearman(a, b):
        ra = {v: r for r, v in enumerate(sorted(range(len(a)), key=lambda i: a[i]))}; rb = {v: r for r, v in enumerate(sorted(range(len(b)), key=lambda i: b[i]))}
        n = len(a); return 1 - 6 * sum((ra[i] - rb[i]) ** 2 for i in range(n)) / (n * (n * n - 1))
    curva = spearman([p[1] for p in PLAN[:len(lista)]], [c["pp"] for c in lista])
    mezc = sum(mezclable(a, b) for a, b in zip(lista, lista[1:])) / max(len(lista) - 1, 1)
    met = {"ease": "EASE con lo que sonó en este contexto", "sknn": "session-kNN desde tus últimas sesiones de este contexto",
           "vuelta": "la probabilidad aprendida de que vuelvas a ella", "adopcion+intencion": "la probabilidad de adoptarla combinada con las veces que la elegiste vos",
           "fusion": "EASE y session-kNN combinados"}.get(metodo, metodo)
    reloj, canciones = 0., []
    for k, c in enumerate(lista):
        origen = (f"una conocida que te gusta y no suena hace tiempo (puesto {c['puesto']} en «dormidas que vuelven»)" if c["ancla"]
                  else f"puesto {c['puesto']} en el orden de {met}{' (sin lo que sonó aquí en 60 días)' if ctx in ACT else ''}")
        why = (f"{PLAN[k][0]} · {origen}. Energía {round(c['E'] * 100)}, "
               f"{round(c['bpm'])} BPM, medidos por {c['fuente']}; la terminás {c['dn']} % y afinidad {c['af']}"
               + ("; empalma con la anterior." if k and mezclable(lista[k - 1], c) else "."))
        ETQ = {"graves_altos": "con graves", "artista_nucleo": "de tus artistas de siempre", "productor_top20": "de tus productores", "en_rotacion (5+ en 90 días)": "en tu rotación",
               "reputacion_10s": "de las que no solés saltar", "muy_escuchada (33+)": "muy escuchada", "duracion_larga": "larga"}
        a_t = [ETQ.get(n_, n_) for n_, w_ in TERM.items() if w_ > 0 and atributo(n_, c) == 1.]
        if a_t: why += " Pesó a favor: " + ", ".join(a_t) + "."
        canciones.append({"n": k + 1, "minuto": round(reloj / 60), "tramo": PLAN[k][0], "i": c["i"], "id": c["id"], "titulo": c["t"], "artista": c["a"],
                          "energia": round(c["E"] * 100), "bpm": round(c["bpm"]), "tono": f"{c['cam'][0]}{c['cam'][1]}" if c["cam"] else "",
                          "mezcla_con_anterior": bool(k and mezclable(lista[k - 1], c)), "por_que": why})
        reloj += c["dur"]
    out = {"titulo": f"{cfg['titulo']} · {HOY.strftime('%d-%m')}", "contexto": ctx, "metodo": metodo, "duracion_min": round(reloj / 60), "reglas_del_perfil": sorted(REGLAS), "terminos_ronda12": {k: v for k, v in TERM.items()},
           "nota": (("Ponela en orden, sin aleatorio: en aleatorio saltás mucho más." if "P7" in REGLAS else "")
                    + (f" Esta vez no alcanzaban las canciones para no repetir en {VENTANA_DIAS} días: no repite lo de los últimos {dias}." if dias < VENTANA_DIAS else "")).strip(),
           "verificacion": {"curva_spearman": round(curva, 3), "transiciones_mezclables": round(mezc, 3), "ventana_dias": dias, "repetidas_en_ventana": sum(c["id"] in vetadas for c in lista),
                            "puesto_mediano": sorted(c["puesto"] for c in lista)[len(lista) // 2]}, "pesos": dict(PESOS),
           "canciones": canciones}
    base = os.path.join(SALIDA or os.path.join(AQUI, "setlists"), f"{HOY.isoformat()}_contexto_{ctx}")
    json.dump(out, open(base + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    md = [f"# {out['titulo']}", "", f"{len(lista)} canciones, unas {out['duracion_min']} minutos. Elegidas con {met} (lo que mejor predijo tus sesiones reales en la ronda 4) "
          f"y ordenadas con la búsqueda en haz. Curva contra el plan: Spearman {out['verificacion']['curva_spearman']}; transiciones mezclables "
          f"{round(mezc * 100)} %." + (f" {out['nota']}" if out["nota"] else ""), "", "| # | Min. | Tramo | Canción | Artista | Energía | BPM | Tono | Por qué |", "|---|---|---|---|---|---|---|---|---|"]
    for c in canciones:
        md.append(f"| {c['n']} | {c['minuto']} | {c['tramo']} | [{c['titulo']}](https://open.spotify.com/track/{c['id']}) | {c['artista']} | {c['energia']} | {c['bpm']} | {c['tono']}{' ↔' if c['mezcla_con_anterior'] else ''} | {c['por_que']} |")
    open(base + ".md", "w", encoding="utf-8").write("\n".join(md) + "\n")
    if os.path.isdir(CABINA) and not SIN_CABINA and not SALIDA:
        json.dump({"titulo": out["titulo"], "nota": out["nota"], "reglas": out["reglas_del_perfil"], "items": [{"i": c["i"], "id": c["id"], "why": c["por_que"]} for c in canciones]},
                  open(os.path.join(CABINA, f"contexto_{ctx}.json"), "w"), ensure_ascii=False)
    print(ctx, json.dumps({k: out[k] for k in ("metodo", "duracion_min", "verificacion")}, ensure_ascii=False), "· canciones", len(lista))
    return out

if __name__ == "__main__":
    pedidos = PLANES if (not _arg or _arg[0] == "todos") else [_arg[0]]
    for c in pedidos: armar(c)
