"""Rankers de la cabina (réplica de la página) y recomendadores simples para comparar."""
import collections, math, random, re
import comun
from estado import invitados_de, vecindad

RECOP = re.compile(r"greatest|best of|lo mejor|grandes exitos|hits|collection|coleccion|essentials|en vivo|live|deluxe edition", re.I)


def ordenar(scores):
    return [k for k, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))]


# ---------- recomendadores simples ----------
def popularidad(E, U):
    return ordenar({k: E.st[k]["plays"] if k in E.st else 0 for k in U})


def reciente(E, U, meses=6):
    m0 = (E.C and None)
    lim = max(m for s in E.st.values() for m in s["months"]) - meses + 1 if E.st else 0
    return ordenar({k: sum(c for m, c in E.st[k]["months"].items() if m >= lim) + 1e-3 * E.st[k]["plays"] if k in E.st else 0 for k in U})


def ultimo_toque(E, U):
    return ordenar({k: (E.st[k]["last"] or -1) if k in E.st else -1 for k in U})


def aleatorio(U, semilla=7):
    r = random.Random(semilla); u = sorted(U); r.shuffle(u); return u


def genero_aleatorio(E, U, semilla=7):
    """Al azar, pero solo entre canciones de las familias de género que más sonaron en los últimos 6 meses."""
    lim = max(m for s in E.st.values() for m in s["months"]) - 5
    fam = collections.Counter()
    for k, s in E.st.items():
        c = sum(v for m, v in s["months"].items() if m >= lim)
        if c: fam[comun.familia(E.tags.get(k, []))] += c
    top = {f for f, _ in fam.most_common(3)}
    dentro = [k for k in U if comun.familia(E.tags.get(k, [])) in top]
    fuera = [k for k in U if k not in set(dentro)]
    r = random.Random(semilla); r.shuffle(dentro); r.shuffle(fuera)
    return dentro + fuera


# ---------- reglas de la cabina ----------
def afinidad_cabina(E, U):
    return ordenar({k: E.af[k] for k in U})


def patrones_cabina(evs, E, B):
    """Ranking de cada patrón de Descubrir sobre el universo B (canciones apenas conocidas)."""
    st, meta, tags = E.st, E.meta, E.tags
    pl = lambda k: st[k]["plays"] if k in st else 0
    out = {}
    por_art = collections.defaultdict(list)
    for k in E.universo: por_art[meta[k][1]].append(k)
    # huecos en discos que amás
    disco = collections.defaultdict(list)
    for k in E.universo:
        n, a, al = meta[k]
        disco[(al, a)].append(k)
    huecos = {}
    for (al, a), ks in disco.items():
        nucleo = [k for k in ks if pl(k) >= 12]
        if len(nucleo) < 3: continue
        tot = sum(pl(k) for k in nucleo)
        w = len(nucleo) * math.log(1 + tot)
        for k in ks:
            if k in B and pl(k) <= 3 and (st[k]["skips"] / max(st[k]["starts"], 1)) <= .6:
                huecos[k] = w - pl(k) * 1e-3
    out["huecos"] = ordenar(huecos)
    # vecindad: artistas rozados y siguientes naturales
    vecA, vecS = vecindad(evs, E)
    roz = {}
    for a, vec in vecA.items():
        n = sum(v[0] for v in vec.values()); c = sum(v[1] for v in vec.values())
        if n < 2 or E.art_plays[a] > 10: continue
        w = math.log1p(n) * (c / n) * math.sqrt(len(vec))
        for k in por_art.get(a, []):
            if k in B: roz[k] = max(roz.get(k, 0), w + pl(k) * 1e-3)
    out["rozados"] = ordenar(roz)
    sig = {}
    for k, vec in vecS.items():
        n = sum(v[0] for v in vec.values()); c = sum(v[1] for v in vec.values())
        if n < 2 or k not in B: continue
        sig[k] = math.log1p(n) * (c / n)
    out["siguientes"] = ordenar(sig)
    # invitados que conectan
    hosts = collections.defaultdict(list)
    for k in E.universo:
        if E.afp.get(k, 0) >= 70:
            for x in invitados_de(meta[k][0]):
                if x != meta[k][1]: hosts[x].append(k)
    inv = {}
    for x, hs in hosts.items():
        if len(hs) < 2 or E.art_plays.get(x, 0) > 40: continue
        anf = {meta[h][1] for h in hs}
        if len(anf) < 2 and len(hs) < 3: continue
        for k in por_art.get(x, []):
            if k in B: inv[k] = len(hs) * len(anf) + pl(k) * 1e-3
    out["invitados"] = ordenar(inv)
    # discos por abrir
    porArt = collections.defaultdict(list)
    for (al, a), ks in disco.items(): porArt[a].append((al, ks))
    dis = {}
    for a, discs in porArt.items():
        if E.art_plays[a] < 150: continue
        fuertes = sum(1 for al, ks in discs if sum(pl(k) for k in ks) >= 25)
        for al, ks in discs:
            tot = sum(pl(k) for k in ks)
            if len(ks) > 2 or tot > 5 or RECOP.search(al or "") or any(comun.norm(meta[k][0]) == comun.norm(al) for k in ks): continue
            for k in ks:
                if k in B: dis[k] = math.log(E.art_plays[a]) * (1 + fuertes)
    out["discos"] = ordenar(dis)
    return out


def idas_cabina(E, U, hoy):
    sc = {}
    for k in U:
        s = E.st.get(k)
        if not s or not s["months"]: continue
        pm, pk = max(s["months"].items(), key=lambda x: x[1])
        if pk >= 8 and s["last"] is not None and s["last"] < hoy - 730:
            sc[k] = pk
    return ordenar(sc)


def mezclar_cuotas(listas, cuotas, n):
    """Intercala patrones según cuotas, como el descubrimiento del día."""
    out, vistos = [], set()
    ptr = {k: 0 for k in listas}
    while len(out) < n and any(ptr[k] < len(listas[k]) for k in listas):
        for k, q in cuotas:
            for _ in range(q):
                L = listas.get(k, [])
                while ptr[k] < len(L) and L[ptr[k]] in vistos: ptr[k] += 1
                if ptr[k] < len(L):
                    out.append(L[ptr[k]]); vistos.add(L[ptr[k]]); ptr[k] += 1
    return out[:n]
