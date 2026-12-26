"""Estado del archivo congelado en una fecha de corte y verdad posterior.

estado(C) solo ve eventos y tomos anteriores al día C; verdad(C, H) cuenta lo que pasó en [C, C+H).
Las reglas replican las de la página (cabina_de_los_tomos.html) y de etapa2_construir.py.
"""
import collections, math, re
import comun

FEAT_RE = re.compile(r"[\(\[](?:feat\.?|ft\.?|featuring|with|con)\s+([^\)\]]+)[\)\]]", re.I)


def invitados_de(name):
    out = []
    for m in FEAT_RE.finditer(name or ""):
        for a in re.split(r",|&| y | and | x ", m.group(1)):
            a = a.strip()
            if a and len(a) < 40:
                out.append(a)
    return out


class Estado:
    pass


def estado(evs, base, gen, C):
    d = base
    E = Estado(); E.C = C
    st = collections.defaultdict(lambda: dict(plays=0, starts=0, skips=0, done=0, intent=0, back=0, months=collections.Counter(), first=None, last=None, ms=0))
    for e in evs:
        if e.dia >= C:
            break
        s = st[e.key]
        s["starts"] += 1; s["ms"] += e.ms
        if e.skip: s["skips"] += 1
        if e.re == "trackdone": s["done"] += 1
        if e.rs in ("clickrow", "playbtn", "clickside", "uriopen"): s["intent"] += 1
        if e.rs == "backbtn": s["back"] += 1
        if e.ms >= 30000:
            s["plays"] += 1; s["months"][e.mes] += 1
            s["first"] = e.dia if s["first"] is None else s["first"]
            s["last"] = e.dia
    E.st = st
    S = d["songs"]
    E.meta = {k: (S[k]["name"], S[k]["artist"], S[k]["album"]) for k in S}
    # tomos: solo lo guardado antes del corte
    E.inpl = collections.defaultdict(list)
    E.tomos = []
    for pi, p in enumerate(d["anuales"]):
        items = [(it["key"], comun.dia_de(it["added"])) for it in p["items"] if it.get("added") and comun.dia_de(it["added"]) < C]
        E.tomos.append(dict(n=p["nombre"], items=items))
        for pos, (k, _) in enumerate(items):
            E.inpl[k].append((pi, pos))
    E.universo = {k for k, s in st.items() if s["plays"] >= 1} | set(E.inpl)
    E.gen = gen
    E.tags = {k: gen.get(E.meta[k][1], []) if k in E.meta else [] for k in E.universo}
    E.feats = d["feats"]
    # afinidad de la cabina (misma fórmula que etapa2_construir.py)
    E.af = {k: aff_cabina(E, k) for k in E.universo}
    orden = sorted(E.af, key=E.af.get)
    E.afp = {k: round(100 * i / max(len(orden) - 1, 1)) for i, k in enumerate(orden)}
    E.art_plays = collections.Counter()
    for k in E.universo:
        E.art_plays[E.meta[k][1]] += st[k]["plays"] if k in st else 0
    return E


def aff_cabina(E, k):
    s = E.st.get(k)
    if not s:
        s = dict(plays=0, starts=0, skips=0, done=0, intent=0, back=0, months={})
    stn = max(s["starts"], 1)
    years = len({int(m) // 12 for m in s["months"]})
    pl = len(E.inpl.get(k, []))
    return (math.log1p(s["plays"]) + 1.6 * min(pl, 2) + 0.3 * min(years, 7) + 0.8 * s["done"] / stn
            - 1.3 * s["skips"] / stn + 0.45 * math.log1p(s["back"]) + 0.3 * math.log1p(s["intent"]))


def verdad(evs, base, C, H):
    plays = collections.Counter()
    for e in evs:
        if C <= e.dia < C + H and e.ms >= 30000:
            plays[e.key] += 1
    guardadas = set()
    for p in base["anuales"]:
        for it in p["items"]:
            if it.get("added") and C <= comun.dia_de(it["added"]) < C + H:
                guardadas.add(it["key"])
    return plays, guardadas


def vecindad(evs, E):
    """Igual que etapa1: transiciones dentro de sesión (<10 min) hacia artistas y canciones periféricas."""
    st = E.st
    art_plays = E.art_plays
    vecA = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    vecS = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    prev = None
    for e in evs:
        if e.dia >= E.C:
            break
        if prev and e.ini - prev[0] < 600 and prev[3] >= 30000:
            comp = 1 if (e.re == "trackdone" or e.ms >= 120000) else 0
            a1, k1 = prev[1], prev[2]
            if a1 != e.artista and art_plays[e.artista] <= 10 and art_plays[a1] >= 80:
                x = vecA[e.artista][a1]; x[0] += 1; x[1] += comp
            if k1 != e.key and st[e.key]["plays"] <= 3 and st[k1]["plays"] >= 15:
                x = vecS[e.key][k1]; x[0] += 1; x[1] += comp
        prev = (e.fin, e.artista, e.key, e.ms)
    return vecA, vecS
