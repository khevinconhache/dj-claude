"""Evaluación de la cabina con corte temporal. Uso: python3 evaluar.py > resultados.json"""
import collections, json, math, sys, time
import comun, estado as est, rankers as R

def metricas(rank, rel, gain=None, ks=(50, 100)):
    o = {}
    for k in ks:
        o[f"P@{k}"] = round(comun.precision_at(rank, rel, k), 3)
    o["R@100"] = round(comun.recall_at(rank, rel, 100), 3)
    if gain is not None: o["NDCG@100"] = round(comun.ndcg_at(rank, gain, 100), 3)
    return o

def correr(evs, base, gen, corte, H):
    C = comun.dia_de(corte); t0 = time.time()
    E = est.estado(evs, base, gen, C)
    P, G = est.verdad(evs, base, C, H)
    U = E.universo
    res = {"corte": corte, "horizonte_dias": H, "universo": len(U)}
    # A. seguir escuchando
    relA = {k for k in U if P[k] >= 5}; gainA = {k: math.log2(1 + P[k]) for k in U if P[k]}
    res["A_seguir"] = {"relevantes": len(relA), "tasa_base": round(len(relA) / len(U), 4), "rankers": {
        "cabina_afinidad": metricas(R.afinidad_cabina(E, U), relA, gainA),
        "popularidad": metricas(R.popularidad(E, U), relA, gainA),
        "reciente_6m": metricas(R.reciente(E, U), relA, gainA),
        "aleatorio": metricas(R.aleatorio(U), relA, gainA)}}
    # B. guardar en el tomo siguiente (entre lo ya conocido)
    relB = G & U; gainB = {k: 1 for k in relB}
    res["B_tomo_nuevo"] = {"guardadas_total": len(G), "guardadas_ya_conocidas": len(relB), "tasa_base": round(len(relB) / len(U), 4), "rankers": {
        "cabina_afinidad": metricas(R.afinidad_cabina(E, U), relB, gainB),
        "popularidad": metricas(R.popularidad(E, U), relB, gainB),
        "reciente_6m": metricas(R.reciente(E, U), relB, gainB),
        "aleatorio": metricas(R.aleatorio(U), relB, gainB)}}
    # C. descubrimiento: apenas conocidas (1 a 3 reproducciones, fuera de tomos)
    B = {k for k in U if 1 <= (E.st[k]["plays"] if k in E.st else 0) <= 3 and k not in E.inpl}
    relC = {k for k in B if P[k] >= 3 or k in G}; gainC = {k: 1 for k in relC}
    pats = R.patrones_cabina(evs, E, B)
    mix = R.mezclar_cuotas(pats, [("huecos", 3), ("rozados", 2), ("siguientes", 2), ("invitados", 2), ("discos", 1)], 300)
    rk = {f"cabina_{k}": v for k, v in pats.items()}
    rk["cabina_descubrimiento_mezcla"] = mix
    rk["ultimo_toque"] = R.ultimo_toque(E, B); rk["popularidad_en_B"] = R.popularidad(E, B)
    rk["genero_aleatorio"] = R.genero_aleatorio(E, B); rk["aleatorio"] = R.aleatorio(B)
    res["C_descubrir"] = {"universo": len(B), "relevantes": len(relC), "tasa_base": round(len(relC) / max(len(B), 1), 4),
        "rankers": {n: dict(metricas(v, relC, gainC), largo=len(v), aciertos_totales=sum(1 for x in v if x in relC)) for n, v in rk.items()}}
    # D. redescubrimiento: 5+ reproducciones y nada en los 12 meses previos
    lim = max(m for s in E.st.values() for m in s["months"]) - 11
    Dz = {k for k in U if k in E.st and E.st[k]["plays"] >= 5 and not any(m >= lim for m in E.st[k]["months"])}
    relD = {k for k in Dz if P[k] >= 3}; gainD = {k: math.log2(1 + P[k]) for k in Dz if P[k]}
    rkD = {"cabina_afinidad": R.afinidad_cabina(E, Dz), "cabina_idas": R.idas_cabina(E, Dz, C), "popularidad": R.popularidad(E, Dz),
           "ultimo_toque": R.ultimo_toque(E, Dz), "aleatorio": R.aleatorio(Dz)}
    res["D_redescubrir"] = {"universo": len(Dz), "relevantes": len(relD), "tasa_base": round(len(relD) / max(len(Dz), 1), 4),
        "rankers": {n: dict(metricas(v, relD, gainD), largo=len(v)) for n, v in rkD.items()}}
    res["segundos"] = round(time.time() - t0, 1)
    return res, E, P, G

if __name__ == "__main__":
    evs, _, _ = comun.cargar_eventos(); base, gen = comun.cargar_base()
    out = [correr(evs, base, gen, "2025-01-01", 365)[0], correr(evs, base, gen, "2026-01-01", 316)[0]]
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
