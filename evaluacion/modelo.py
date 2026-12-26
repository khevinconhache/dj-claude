"""Rasgos por canción en una fecha de corte, para aprender los pesos con los propios datos.

Todo se calcula con Python puro para que la etapa 2 pueda aplicar los mismos rasgos sin dependencias.
"""
import collections, math
import comun
from estado import vecindad, invitados_de

NOMBRES = ["log_plays", "log_p1m", "log_p3m", "log_p6m", "log_p12m", "recencia", "antiguedad", "tasa_salto",
           "tasa_completa", "tasa_eleccion", "log_atras", "en_tomo", "guardada_reciente", "log_art6m", "log_art_total",
           "coescucha", "familia_6m", "log_vec_n", "vec_completa", "hueco", "invitado", "disco", "pico", "log_semanas", "log_p60d", "recencia_30"]


def coocurrencia(evs, C, ventana=3):
    """Co-escucha dentro de sesión: pares a menos de `ventana` canciones, solo reproducciones de 30 s o más."""
    cnt, co = collections.Counter(), collections.defaultdict(collections.Counter)
    ses, buf = None, []
    def volcar(b):
        for i, a in enumerate(b):
            for j in range(i + 1, min(i + 1 + ventana, len(b))):
                if a != b[j]:
                    co[a][b[j]] += 1; co[b[j]][a] += 1
    for e in evs:
        if e.dia >= C:
            break
        if e.ms < 30000:
            continue
        if e.sesion != ses:
            volcar(buf); buf = []; ses = e.sesion
        buf.append(e.key); cnt[e.key] += 1
    volcar(buf)
    return cnt, co


def pesos_patrones(E, evs, U):
    """Pesos de los patrones de Descubrir para cada canción (0 si no aplica)."""
    st, meta = E.st, E.meta
    pl = lambda k: st[k]["plays"] if k in st else 0
    por_art, disco = collections.defaultdict(list), collections.defaultdict(list)
    for k in E.universo:
        n, a, al = meta[k]; por_art[a].append(k); disco[(al, a)].append(k)
    hueco = {}
    for (al, a), ks in disco.items():
        nucleo = [k for k in ks if pl(k) >= 12]
        if len(nucleo) >= 3:
            w = len(nucleo) * math.log(1 + sum(pl(k) for k in nucleo))
            for k in ks: hueco[k] = w
    hosts = collections.defaultdict(list)
    for k in E.universo:
        if E.afp.get(k, 0) >= 70:
            for x in invitados_de(meta[k][0]):
                if x != meta[k][1]: hosts[x].append(k)
    invit = {}
    for x, hs in hosts.items():
        anf = {meta[h][1] for h in hs}
        for k in por_art.get(x, []): invit[k] = len(hs) * len(anf)
    disc = {}
    for a, ks in por_art.items():
        if E.art_plays[a] >= 150:
            for k in ks: disc[k] = math.log(E.art_plays[a])
    vecA, vecS = vecindad(evs, E)
    vec = {}
    for k, v in vecS.items():
        n = sum(x[0] for x in v.values()); c = sum(x[1] for x in v.values()); vec[k] = (n, c)
    for a, v in vecA.items():
        n = sum(x[0] for x in v.values()); c = sum(x[1] for x in v.values())
        for k in por_art.get(a, []):
            if k not in vec or vec[k][0] < n: vec[k] = (n, c)
    return hueco, invit, disc, vec


def rasgos(E, evs, keys, co_cnt=None, patrones=None):
    C, st = E.C, E.st
    mC = max(m for s in st.values() for m in s["months"])
    cnt, co = co_cnt or coocurrencia(evs, C)
    hueco, invit, disc, vec = patrones or pesos_patrones(E, evs, keys)
    # lo reciente: canciones de los últimos 60 días, ponderadas por reproducciones
    recientes = collections.Counter()
    for e in evs:
        if e.dia >= C: break
        if e.dia >= C - 60 and e.ms >= 30000: recientes[e.key] += 1
    rec_top = recientes.most_common(300)
    art6, fam6 = collections.Counter(), collections.Counter()
    for k, s in st.items():
        c6 = sum(v for m, v in s["months"].items() if m > mC - 6)
        if c6:
            art6[E.meta[k][1]] += c6; fam6[comun.familia(E.tags.get(k, []) or E.gen.get(E.meta[k][1], []))] += c6
    tot6 = sum(fam6.values()) or 1
    X = {}
    for k in keys:
        s = st.get(k) or dict(plays=0, starts=0, skips=0, done=0, intent=0, back=0, months={}, first=None, last=None)
        meses = s["months"]
        pm = lambda n: sum(v for m, v in meses.items() if m > mC - n)
        stn = max(s["starts"], 1)
        adds = [d for (pi, pos) in E.inpl.get(k, []) for (kk, d) in [E.tomos[pi]["items"][pos]]]
        a = E.meta[k][1] if k in E.meta else ""
        col = 0.0
        if k in co and cnt.get(k):
            ck = co[k]
            for y, w in rec_top:
                if ck.get(y): col += w * ck[y] / math.sqrt(cnt[k] * cnt[y])
        n_v, c_v = vec.get(k, (0, 0))
        pico = max(meses.values()) if meses else 0
        X[k] = [math.log1p(s["plays"]), math.log1p(pm(1)), math.log1p(pm(3)), math.log1p(pm(6)), math.log1p(pm(12)),
                math.exp(-((C - s["last"]) if s["last"] is not None else 9999) / 180), math.log1p((C - s["first"]) if s["first"] is not None else 0),
                s["skips"] / stn, s["done"] / stn, s["intent"] / stn, math.log1p(s["back"]), min(len(adds), 2),
                math.exp(-(C - max(adds)) / 365) if adds else 0, math.log1p(art6[a]), math.log1p(E.art_plays[a]),
                math.log1p(col), fam6[comun.familia(E.tags.get(k, []))] / tot6, math.log1p(n_v), (c_v / n_v) if n_v else 0,
                math.log1p(hueco.get(k, 0)), math.log1p(invit.get(k, 0)), disc.get(k, 0) / 10, math.log1p(pico), math.log1p(len(meses)),
                math.log1p(recientes.get(k, 0)), math.exp(-((C - s["last"]) if s["last"] is not None else 9999) / 30)]
    return X
