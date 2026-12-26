"""Puntajes aprendidos y vecinos de escucha para la Cabina de los Tomos.

Usa exactamente los mismos rasgos que la evaluación (evaluacion/modelo.py) y los pesos de modelo_cabina.json,
que se ajustaron con los cortes 2023-2025 y se probaron contra 2026. Es Python puro: lo corre etapa2_construir.py.

  puntuar(C=None) -> dict con, por clave de canción:
    A: probabilidad de seguir escuchándola (la «afinidad» de la cabina)
    B: probabilidad de guardarla en el tomo que viene
    C: probabilidad de adoptarla si hoy está apenas conocida (1 a 3 reproducciones, fuera de tomos)
    D: probabilidad de volver a ella si está dormida (5+ reproducciones y nada en 12 meses)
    nb: vecinos de escucha (transiciones + co-escucha + session-kNN dentro de tus sesiones)
    A_f, C_f: fusión del modelo con EASE (ronda 2), si hay numpy; ease: puntaje EASE de las apenas conocidas
"""
import collections, json, math, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "evaluacion"))
import comun, estado as est, modelo as M  # noqa: E402


def _prob(mod, x):
    z = mod["intercepto"] + sum(c * (v - m) / (s or 1) for c, v, m, s in zip(mod["coef"], x, mod["media"], mod["escala"]))
    return 1 / (1 + math.exp(-max(-40, min(40, z))))


def vecinos(evs, C, k=20, ventana=3):
    """Transiciones consecutivas y co-escucha normalizada, mezcladas por rango (lo que ganó la prueba de «qué sigue»)."""
    T = collections.defaultdict(collections.Counter)
    prev = None
    for e in evs:
        if e.dia >= C: break
        if prev and e.sesion == prev.sesion and e.ms >= 30000 and prev.ms >= 30000 and e.key != prev.key:
            T[prev.key][e.key] += 1
        prev = e
    cnt, co = M.coocurrencia(evs, C, ventana)
    # session-kNN desde la canción (ronda 2, 26-11-2026): sumado a lo anterior subió la canción siguiente de 12,8 % a
    # 13,6 % de aciertos entre las primeras 20, con intervalo del 95 % que no cruza el cero (evaluacion/r2_siguiente.py)
    ses, cur, sid = [], [], None
    for e in evs:
        if e.dia >= C: break
        if e.dia < C - 3 * 365 or e.ms < 30000: continue
        if e.sesion != sid:
            if cur: ses.append(set(cur))
            cur, sid = [], e.sesion
        cur.append(e.key)
    if cur: ses.append(set(cur))
    por_item = collections.defaultdict(list)
    for i, s in enumerate(ses):
        for x in s: por_item[x].append(i)
    def sknn(a, kses=100, muestra=1000):
        sim = sorted(((1 / math.sqrt(len(ses[i])), i) for i in por_item.get(a, [])[-muestra:]), key=lambda x: (-x[0], -x[1]))[:kses]
        sc = collections.Counter()
        for v, i in sim:
            for x in ses[i]: sc[x] += v
        sc.pop(a, None)
        return [y for y, _ in sorted(sc.items(), key=lambda x: (-x[1], x[0]))[:50]]
    out = {}
    for a in set(T) | set(co):
        if cnt.get(a, 0) < 2: continue
        sc = collections.Counter()
        for i, (y, _) in enumerate(T[a].most_common(50) if a in T else []): sc[y] += 3 / (i + 1)
        cs = sorted(((y, c / math.sqrt(cnt[a] * cnt[y])) for y, c in co.get(a, {}).items()), key=lambda x: -x[1])[:50]
        for i, (y, _) in enumerate(cs): sc[y] += 2 / (i + 1)
        for i, y in enumerate(sknn(a)): sc[y] += 3 / (i + 1)
        out[a] = [y for y, _ in sc.most_common(k)]
    return out


def puntuar(C=None, con_vecinos=True):
    evs, _, _ = comun.cargar_eventos()
    base, gen = comun.cargar_base()
    if C is None:
        C = evs[-1].dia + 1
    mods = json.load(open(os.path.join(AQUI, "modelo_cabina.json")))["modelos"]
    E = est.estado(evs, base, gen, C)
    U = sorted(E.universo)
    X = M.rasgos(E, evs, U)
    mC = max(m for s in E.st.values() for m in s["months"])
    pl = lambda k: E.st[k]["plays"] if k in E.st else 0
    B = {k for k in U if 1 <= pl(k) <= 3 and k not in E.inpl}
    Dz = {k for k in U if pl(k) >= 5 and not any(m > mC - 12 for m in E.st[k]["months"])}
    res = dict(C=C, A={}, B={}, C_={}, D={}, nb={})
    for k in U:
        x = X[k]
        res["A"][k] = _prob(mods["A_seguir"], x)
        res["B"][k] = _prob(mods["B_tomo_nuevo"], x)
        if k in B: res["C_"][k] = _prob(mods["C_descubrir"], x)
        if k in Dz: res["D"][k] = _prob(mods["D_redescubrir"], x)
    if con_vecinos:
        res["nb"] = vecinos(evs, C)
        sc = ease_todo(evs, C)
        if sc:
            pop = {k: pl(k) for k in U}
            res["A_f"] = fusion(res["A"], sc, U, pop)
            res["C_f"] = fusion(res["C_"], sc, sorted(B), pop)
            res["ease"] = {k: sc[k] for k in B if k in sc}
    return res


def fusion(prob, sc_ease, keys, pop):
    """Fusión por puestos (1/(60+puesto)) del modelo y EASE, idéntica a evaluacion/r2_fusion.py. En siete ventanas
    trimestrales le ganó al modelo solo: seguir escuchando P@50 0,846 contra 0,800 y NDCG@100 0,685 contra 0,640;
    Descubrir NDCG@100 0,184 contra 0,167 (intervalos del 95 % por encima de cero)."""
    rm = sorted(keys, key=lambda k: (-prob[k], k))
    re_ = sorted(keys, key=lambda k: (-sc_ease.get(k, -1e18), -pop.get(k, 0), k))
    pm = {k: i for i, k in enumerate(rm)}; pe = {k: i for i, k in enumerate(re_)}
    return {k: 1 / (60 + pm[k]) + 1 / (60 + pe[k]) for k in keys}


def ease_todo(evs, C):
    """Puntajes EASE (Steck 2019) sobre las sesiones de los últimos tres años, con lo que sonó en los últimos 90 días.
    Necesita numpy (entorno ~/.venvs/dj-audio): si no está, devuelve None y quedan el modelo solo y el experimento
    diario sin rival."""
    try:
        from r2_base import EASE, sesiones, perfil_reciente
    except Exception as e:  # noqa: BLE001
        print("AVISO: sin numpy no hay EASE (ni fusión ni rival del experimento):", repr(e))
        return None
    ease = EASE(sesiones(evs, C, desde=C - 3 * 365))
    return ease.puntajes(perfil_reciente(evs, C))


if __name__ == "__main__":
    # verificación: con el corte 2026-01-01 debe reproducir las cifras de evaluacion/entrenar.py
    r = puntuar(comun.dia_de("2026-01-01"), con_vecinos=False)
    evs, _, _ = comun.cargar_eventos(); base, gen = comun.cargar_base()
    P, G = est.verdad(evs, base, r["C"], 316)
    rank = sorted(r["A"], key=lambda k: -r["A"][k]); rel = {k for k in r["A"] if P[k] >= 5}; gain = {k: math.log2(1 + P[k]) for k in r["A"] if P[k]}
    print("A NDCG@100", round(comun.ndcg_at(rank, gain, 100), 3), "P@100", round(comun.precision_at(rank, rel, 100), 3))
    rank = sorted(r["C_"], key=lambda k: -r["C_"][k]); rel = {k for k in r["C_"] if P[k] >= 3 or k in G}
    print("C P@50", round(comun.precision_at(rank, rel, 50), 3))
