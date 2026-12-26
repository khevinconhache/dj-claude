"""Listas a tu medida que pasaron la ronda 13 (evaluacion/r13_listas.py, 17-12-2026), armadas a pedido desde el widget.

  productores   Tus productores: canciones que casi no oíste (2 reproducciones o menos) hechas por los productores que más
                sonaron en tu último año. En la prueba con corte temporal, 29 % de las 20 primeras se volvieron tuyas
                (3+ reproducciones en los 90 días siguientes) contra 0 % de «lo más escuchado en seis meses».
  graves        Graves: canciones de muchos bajos (percentil 70 o más del audio propio) que ya te gustan y casi no saltás.
                Pasó por poco: 3,8 % de aciertos contra 0 %.
Usa el motor de playlists tal cual (mezcla armónica, ventana de 21 días sin repetir, aviso de orden) con un orden propio.
Uso: ~/.venvs/dj-audio/bin/python playlist_a_medida.py productores|graves
"""
import bisect, collections, importlib.util, json, math, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
CUAL = sys.argv[1] if len(sys.argv) > 1 else ""
if CUAL not in ("productores", "graves"): raise SystemExit(__doc__)
sys.argv = [os.path.join(AQUI, "motor_playlists.py")]
spec = importlib.util.spec_from_file_location("motor", os.path.join(AQUI, "motor_playlists.py")); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.path.insert(0, os.path.join(AQUI, "audio"))
import creditos  # noqa: E402

T, D = m.T, m.D
LASTM = D["meta"]["lastM"]
def meses(t, n):  # reproducciones de los últimos n meses (fila 12: pares mes, cantidad)
    a = t[12] or []; return sum(a[k + 1] for k in range(0, len(a), 2) if a[k] > LASTM - n)

if CUAL == "productores":
    cred, nombres = creditos.cargar(D)
    afin = collections.Counter()
    for i, c in cred.items():
        r = meses(T[i], 12)
        for p in c["productores"]: afin[p] += r
    pool = [i for i, c in cred.items() if T[i][0] and T[i][4] <= 2 and c["productores"]]
    sc = {i: max(afin[p] for p in cred[i]["productores"]) for i in pool}
    orden = [[i, T[i][0]] for i in sorted(pool, key=lambda i: (-sc[i], i)) if sc[i] > 0]
    top = [nombres.get(p, p) for p, _ in afin.most_common(6)]
    titulo, metodo = "Tus productores", "productores de tu último año: " + ", ".join(top)
    plan = [("Arranque", .45 + .02 * k) for k in range(6)] + [("Centro", .6 + .05 * math.sin(k / 3)) for k in range(18)] + [("Cierre", .55 - .03 * k) for k in range(6)]
    energia = {"Arranque": (.3, .7), "Centro": (.4, .85), "Cierre": (.3, .7)}
else:
    aud = {}
    pos = {t[0]: i for i, t in enumerate(T) if t[0]}
    for l in open(os.path.join(AQUI, "audio", "rasgos_audio.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r.get("estado") == "ok" and r["id"] in pos: aud[pos[r["id"]]] = r["audio"]["graves"]
    gs = sorted(aud.values()); pct = {i: bisect.bisect_left(gs, v) / len(gs) for i, v in aud.items()}
    pool = [i for i in aud if T[i][4] >= 3 and pct[i] >= .7]
    sc = {i: pct[i] * (1 - (T[i][8] or 0) / 100) * math.log1p(meses(T[i], 6) + 1) for i in pool}
    orden = [[i, T[i][0]] for i in sorted(pool, key=lambda i: (-sc[i], i))]
    titulo, metodo = "Graves", "muchos bajos (percentil 70+) que ya te gustan y casi no saltás"
    plan = [("Arranque", .5 + .03 * k) for k in range(6)] + [("Pico", .75 + .04 * math.sin(k / 2)) for k in range(18)] + [("Cierre", .65 - .03 * k) for k in range(6)]
    energia = {"Arranque": (.35, .8), "Pico": (.5, 1), "Cierre": (.35, .8)}

m.PLANES[CUAL] = {"titulo": titulo, "plan": plan, "energia": energia, "potencia": CUAL == "graves"}
_orig = m.orden_de
m.orden_de = lambda ctx: (orden, metodo) if ctx == CUAL else _orig(ctx)
out = m.armar(CUAL)
print(len(orden), "candidatas ·", len(out["canciones"]), "canciones ·", out["duracion_min"], "min ·", metodo)
