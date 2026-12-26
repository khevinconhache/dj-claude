"""Ronda 2 de la evaluación: piezas comunes.

Pliegues anuales para entrenar (como entrenar.py) y ventanas trimestrales de prueba (1 de enero, abril, julio y
octubre de 2025 y 2026, con 90 días de verdad cada una), rivales reconocidos (EASE y ALS implícito sobre la matriz
sesiones × canciones, boosting de árboles sobre los mismos 26 rasgos) y márgenes de error por remuestreo de ventanas.
Correr con PYTHONHASHSEED=0 para que todo sea reproducible.
"""
import collections, math, random, sys, time
import numpy as np
import comun, estado as est, rankers as R, modelo as M

ANUALES = [("2023-01-01", 365), ("2024-01-01", 366), ("2025-01-01", 365)]
VENTANAS = ["2025-01-01", "2025-04-01", "2025-07-01", "2025-10-01", "2026-01-01", "2026-04-01", "2026-07-01"]
H_V = 90


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def pliegue(evs, base, gen, corte, H, con_patrones=True):
    t0 = time.time(); C = comun.dia_de(corte)
    E = est.estado(evs, base, gen, C); P, G = est.verdad(evs, base, C, H)
    U = sorted(E.universo)
    B = [k for k in U if 1 <= (E.st[k]["plays"] if k in E.st else 0) <= 3 and k not in E.inpl]
    mC = max(m for s in E.st.values() for m in s["months"])
    Dz = [k for k in U if k in E.st and E.st[k]["plays"] >= 5 and not any(m > mC - 12 for m in E.st[k]["months"])]
    X = M.rasgos(E, evs, U)
    pats = R.patrones_cabina(evs, E, set(B)) if con_patrones else None
    log(f"pliegue {corte} (H={H}): universo {len(U)}, B {len(B)}, dormidas {len(Dz)}, {time.time() - t0:.0f} s")
    return dict(corte=corte, C=C, H=H, E=E, P=P, G=G, U=U, B=B, Dz=Dz, X=X, pats=pats)


# Tareas. Las anuales (para entrenar) usan los umbrales de entrenar.py; las trimestrales, umbrales proporcionales.
def tareas(trimestral):
    a, c, d = (3, 2, 2) if trimestral else (5, 3, 3)
    return {
        "A_seguir": (lambda f: f["U"], lambda f, k: f["P"][k] >= a, lambda f, k: math.log2(1 + f["P"][k])),
        "B_tomo_nuevo": (lambda f: f["U"], lambda f, k: k in f["G"], lambda f, k: 1.0 if k in f["G"] else 0),
        "C_descubrir": (lambda f: f["B"], lambda f, k: f["P"][k] >= c or k in f["G"], lambda f, k: 1.0 if (f["P"][k] >= c or k in f["G"]) else 0),
        "D_redescubrir": (lambda f: f["Dz"], lambda f, k: f["P"][k] >= d, lambda f, k: math.log2(1 + f["P"][k])),
    }


def matriz(f, keys):
    return np.array([f["X"][k] for k in keys], dtype=float)


def entrenar(tarea, folds, tipo="logistica", etiqueta=None):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.ensemble import HistGradientBoostingClassifier
    uni, lab, _ = tareas(False)[tarea]
    lab = etiqueta or lab
    Xs, ys = [], []
    for f in folds:
        ks = uni(f); Xs.append(matriz(f, ks)); ys.append([1 if lab(f, k) else 0 for k in ks])
    X = np.vstack(Xs); y = np.concatenate(ys)
    sc = StandardScaler().fit(X)
    if tipo == "logistica":
        m = LogisticRegression(C=0.5, max_iter=2000).fit(sc.transform(X), y)
    else:
        m = HistGradientBoostingClassifier(max_iter=250, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0,
                                           min_samples_leaf=40, early_stopping=False, random_state=0).fit(sc.transform(X), y)
    return sc, m


def puntuar(f, keys, modelo):
    sc, m = modelo
    p = m.predict_proba(sc.transform(matriz(f, keys)))[:, 1]
    return dict(zip(keys, p))


# ---------------------------------------------------------------- matriz sesiones × canciones
def sesiones(evs, C, desde=None):
    ses, cur, sid = [], [], None
    for e in evs:
        if e.dia >= C: break
        if desde is not None and e.dia < desde: continue
        if e.ms < 30000: continue
        if e.sesion != sid:
            if cur: ses.append(cur)
            cur, sid = [], e.sesion
        cur.append(e.key)
    if cur: ses.append(cur)
    return ses


def perfil_reciente(evs, C, dias=90):
    """Lo que sonó en los últimos `dias`, con más peso lo más reciente (vida media de 30 días)."""
    u = collections.Counter()
    for e in evs:
        if e.dia >= C: break
        if e.dia >= C - dias and e.ms >= 30000:
            u[e.key] += math.exp(-(C - e.dia) / 30 * math.log(2))
    return u


class EASE:
    """Steck (2019): modelo lineal ítem-ítem de forma cerrada. Vocabulario: las canciones con más sesiones."""
    def __init__(self, ses, lam=300.0, vocab=6000):
        cnt = collections.Counter(k for s in ses for k in set(s))
        self.voc = [k for k, _ in cnt.most_common(vocab)]
        self.idx = {k: i for i, k in enumerate(self.voc)}
        n = len(self.voc)
        Xr = np.zeros((len(ses), n), dtype=np.float32)
        for r, s in enumerate(ses):
            for k in set(s):
                if k in self.idx: Xr[r, self.idx[k]] = 1.0
        G = (Xr.T @ Xr).astype(np.float64); G[np.diag_indices(n)] += lam
        Pm = np.linalg.inv(G); Bm = Pm / (-np.diag(Pm)); Bm[np.diag_indices(n)] = 0
        self.B = Bm.astype(np.float32)

    def puntajes(self, perfil):
        u = np.zeros(len(self.voc), dtype=np.float32)
        for k, w in perfil.items():
            if k in self.idx: u[self.idx[k]] = w
        s = u @ self.B
        return {k: float(s[i]) for i, k in enumerate(self.voc)}

    def vecinos(self, a, n=50):
        if a not in self.idx: return []
        fila = self.B[self.idx[a]]; top = np.argpartition(-fila, n)[:n]; top = top[np.argsort(-fila[top])]
        return [self.voc[i] for i in top]


class ALS:
    """Hu, Koren y Volinsky (2008): factorización con retroalimentación implícita; sesiones como «usuarios»."""
    def __init__(self, ses, f=48, alpha=20.0, reg=0.1, iters=8, semilla=0):
        from scipy import sparse
        cnt = collections.Counter(k for s in ses for k in s)
        self.voc = sorted(cnt); self.idx = {k: i for i, k in enumerate(self.voc)}
        filas, cols, vals = [], [], []
        for r, s in enumerate(ses):
            for k, c in collections.Counter(s).items():
                filas.append(r); cols.append(self.idx[k]); vals.append(c)
        Cu = sparse.csr_matrix((np.array(vals, float), (filas, cols)), shape=(len(ses), len(self.voc)))
        Ci = Cu.T.tocsr()
        rng = np.random.default_rng(semilla)
        self.Xu = rng.normal(0, .01, (len(ses), f)); self.Yi = rng.normal(0, .01, (len(self.voc), f))
        self.alpha, self.reg, self.f = alpha, reg, f
        for _ in range(iters):
            self.Xu = self._paso(Cu, self.Yi)
            self.Yi = self._paso(Ci, self.Xu)

    def _paso(self, Cm, Y):
        YtY = Y.T @ Y; out = np.zeros((Cm.shape[0], self.f)); I = self.reg * np.eye(self.f)
        for u in range(Cm.shape[0]):
            ini, fin = Cm.indptr[u], Cm.indptr[u + 1]
            if ini == fin: continue
            ids = Cm.indices[ini:fin]; c = 1 + self.alpha * Cm.data[ini:fin]
            Yu = Y[ids]
            A = YtY + (Yu.T * (c - 1)) @ Yu + I
            out[u] = np.linalg.solve(A, (Yu.T * c).sum(axis=1))
        return out

    def puntajes(self, perfil):
        ids = [self.idx[k] for k in perfil if k in self.idx]
        if not ids: return {}
        w = np.array([perfil[self.voc[i]] for i in ids]); c = 1 + self.alpha * w
        Yu = self.Yi[ids]; YtY = self.Yi.T @ self.Yi
        A = YtY + (Yu.T * (c - 1)) @ Yu + self.reg * np.eye(self.f)
        u = np.linalg.solve(A, (Yu.T * c).sum(axis=1))
        s = self.Yi @ u
        return {k: float(s[i]) for i, k in enumerate(self.voc)}

    def vecinos(self, a, n=50):
        if a not in self.idx: return []
        Yn = self.Yi / (np.linalg.norm(self.Yi, axis=1, keepdims=True) + 1e-9)
        s = Yn @ Yn[self.idx[a]]; s[self.idx[a]] = -2
        top = np.argpartition(-s, n)[:n]; top = top[np.argsort(-s[top])]
        return [self.voc[i] for i in top]


def ordenar(sc, keys, desempate=None):
    """Ordena `keys` por puntaje (las que no tienen puntaje van al final, por `desempate`)."""
    d = desempate or {}
    return sorted(keys, key=lambda k: (-(sc.get(k, -1e18)), -d.get(k, 0), k))


# ---------------------------------------------------------------- métricas e incertidumbre
def metricas(rank, rel, gain):
    return {"P@50": comun.precision_at(rank, rel, 50), "P@100": comun.precision_at(rank, rel, 100),
            "NDCG@100": comun.ndcg_at(rank, gain, 100)}


def remuestreo(difs, n=10000, semilla=0):
    """Media de las diferencias por ventana, intervalo del 95 % por remuestreo y prueba de signos."""
    d = np.array(difs, float); rng = np.random.default_rng(semilla)
    medias = d[rng.integers(0, len(d), (n, len(d)))].mean(axis=1)
    gana, pierde = int((d > 1e-12).sum()), int((d < -1e-12).sum())
    m = gana + pierde
    p = min(1.0, 2 * sum(math.comb(m, i) for i in range(min(gana, pierde) + 1)) / 2 ** m) if m else 1.0
    lo, hi = np.percentile(medias, [2.5, 97.5])
    return {"media": round(float(d.mean()), 4), "ic95": [round(float(lo), 4), round(float(hi), 4)],
            "gana": gana, "pierde": pierde, "p_signos": round(p, 4),
            "veredicto": "gana" if lo > 0 else ("pierde" if hi < 0 else "empate")}
