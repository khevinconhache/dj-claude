"""Aprende los pesos con validación temporal y compara contra la cabina actual y los recomendadores simples.

Pliegues: rasgos al 1 de enero de cada año, verdad durante ese año.
Validación: se ajusta con 2023 y 2024 y se mide en 2025. Prueba: se ajusta con 2023-2025 y se mide en 2026.
Corre con un Python que tenga numpy y scikit-learn (sin instalar nada: el entorno del tutor de ajedrez).
"""
import json, math, sys, time
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
import comun, estado as est, rankers as R, modelo as M

CORTES = [("2023-01-01", 365), ("2024-01-01", 366), ("2025-01-01", 365), ("2026-01-01", 316)]
evs, _, _ = comun.cargar_eventos(); base, gen = comun.cargar_base()

pliegues = {}
for corte, H in CORTES:
    t0 = time.time(); C = comun.dia_de(corte)
    E = est.estado(evs, base, gen, C); P, G = est.verdad(evs, base, C, H)
    U = sorted(E.universo)
    B = [k for k in U if 1 <= (E.st[k]["plays"] if k in E.st else 0) <= 3 and k not in E.inpl]
    mC = max(m for s in E.st.values() for m in s["months"])
    Dz = [k for k in U if k in E.st and E.st[k]["plays"] >= 5 and not any(m > mC - 12 for m in E.st[k]["months"])]
    X = M.rasgos(E, evs, U)
    pats = R.patrones_cabina(evs, E, set(B))
    pliegues[corte] = dict(E=E, P=P, G=G, U=U, B=B, Dz=Dz, X=X, pats=pats)
    print(f"pliegue {corte}: universo {len(U)}, B {len(B)}, dormidas {len(Dz)}, {time.time()-t0:.0f} s", file=sys.stderr)

TAREAS = {
    "A_seguir": (lambda f: f["U"], lambda f, k: f["P"][k] >= 5, lambda f, k: math.log2(1 + f["P"][k])),
    "B_tomo_nuevo": (lambda f: f["U"], lambda f, k: k in f["G"], lambda f, k: 1.0 if k in f["G"] else 0),
    "C_descubrir": (lambda f: f["B"], lambda f, k: f["P"][k] >= 3 or k in f["G"], lambda f, k: 1.0 if (f["P"][k] >= 3 or k in f["G"]) else 0),
    "D_redescubrir": (lambda f: f["Dz"], lambda f, k: f["P"][k] >= 3, lambda f, k: math.log2(1 + f["P"][k])),
}

def matriz(f, keys):
    return np.array([f["X"][k] for k in keys], dtype=float)

def ajustar(tarea, cortes):
    uni, lab, _ = TAREAS[tarea]
    Xs, ys = [], []
    for c in cortes:
        f = pliegues[c]; ks = uni(f); Xs.append(matriz(f, ks)); ys.append([1 if lab(f, k) else 0 for k in ks])
    X = np.vstack(Xs); y = np.concatenate(ys)
    sc = StandardScaler().fit(X)
    lr = LogisticRegression(C=0.5, max_iter=2000).fit(sc.transform(X), y)
    return sc, lr

def medir(tarea, corte, sc, lr):
    uni, lab, gan = TAREAS[tarea]
    f = pliegues[corte]; ks = uni(f)
    p = lr.predict_proba(sc.transform(matriz(f, ks)))[:, 1]
    rank = [k for _, k in sorted(zip(-p, ks))]
    rel = {k for k in ks if lab(f, k)}; gain = {k: gan(f, k) for k in ks if gan(f, k)}
    return rank, rel, gain

def m(rank, rel, gain):
    return {"P@50": round(comun.precision_at(rank, rel, 50), 3), "P@100": round(comun.precision_at(rank, rel, 100), 3),
            "R@100": round(comun.recall_at(rank, rel, 100), 3), "NDCG@100": round(comun.ndcg_at(rank, gain, 100), 3)}

def base_cabina(tarea, corte):
    f = pliegues[corte]; uni, lab, gan = TAREAS[tarea]; ks = uni(f); E = f["E"]
    rel = {k for k in ks if lab(f, k)}; gain = {k: gan(f, k) for k in ks if gan(f, k)}
    out = {}
    if tarea in ("A_seguir", "B_tomo_nuevo", "D_redescubrir"):
        out["cabina_afinidad"] = m(R.afinidad_cabina(E, ks), rel, gain)
    if tarea == "C_descubrir":
        mix = R.mezclar_cuotas(f["pats"], [("huecos", 3), ("rozados", 2), ("siguientes", 2), ("invitados", 2), ("discos", 1)], 300)
        out["cabina_descubrimiento"] = m(mix, rel, gain)
        out["ultimo_toque"] = m(R.ultimo_toque(E, ks), rel, gain)
    if tarea == "D_redescubrir":
        out["cabina_idas"] = m(R.idas_cabina(E, ks, E.C), rel, gain); out["ultimo_toque"] = m(R.ultimo_toque(E, ks), rel, gain)
    out["popularidad"] = m(R.popularidad(E, ks), rel, gain)
    out["reciente_6m"] = m(R.reciente(E, ks), rel, gain)
    out["aleatorio"] = m(R.aleatorio(ks), rel, gain)
    return out, len(ks), len(rel)

res, modelos = {}, {}
for tarea in TAREAS:
    res[tarea] = {}
    for corte, entreno in (("2025-01-01", ["2023-01-01", "2024-01-01"]), ("2026-01-01", ["2023-01-01", "2024-01-01", "2025-01-01"])):
        sc, lr = ajustar(tarea, entreno)
        rank, rel, gain = medir(tarea, corte, sc, lr)
        b, n, nr = base_cabina(tarea, corte)
        b["modelo_aprendido"] = m(rank, rel, gain)
        res[tarea][corte] = dict(universo=n, relevantes=nr, tasa_base=round(nr / max(n, 1), 4), rankers=b)
        if corte == "2026-01-01":
            modelos[tarea] = dict(media=sc.mean_.round(6).tolist(), escala=sc.scale_.round(6).tolist(), coef=lr.coef_[0].round(6).tolist(),
                                  intercepto=round(float(lr.intercept_[0]), 6), rasgos=M.NOMBRES)
json.dump(dict(resultados=res, modelos=modelos), open("resultados_modelo.json", "w"), ensure_ascii=False, indent=1)
for t, x in res.items():
    for c, r in x.items():
        print(f"\n== {t} · {c} · universo {r['universo']} · relevantes {r['relevantes']} · base {r['tasa_base']}")
        for n, v in r["rankers"].items(): print(f"   {n:24} " + "  ".join(f"{k}={vv}" for k, vv in v.items()))
