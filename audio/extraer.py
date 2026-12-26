"""Rasgos de audio para la cabina: empareja cada canción con Deezer, baja su fragmento de 30 s, lo analiza
en la Mac con librosa y lo borra. Deja una línea JSON por canción en audio/rasgos_audio.jsonl.

A Deezer solo viajan el título y el artista de cada canción. El
fragmento se guarda unos segundos en una carpeta temporal y se borra apenas se analiza: no se conserva audio.

Uso (con el entorno ~/.venvs/dj-audio):
  python audio/extraer.py [--muestra N] [--solo-spotify] [--procesos 4] [--tmp carpeta]
--muestra N toma N canciones al azar entre las que tienen rasgos de Spotify (para validar primero).
Retoma donde quedó: salta las canciones que ya están en el archivo de salida.
"""
import argparse, concurrent.futures as cf, csv, difflib, json, os, random, re, sys, tempfile, threading, time
import unicodedata, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
# La caché de numba que librosa deja junto a su código quedó corrupta y hacía caer el proceso: usar una propia.
os.environ.setdefault("NUMBA_CACHE_DIR", os.path.expanduser("~/.venvs/dj-audio/numba_cache"))
SALIDA = os.path.join(AQUI, "rasgos_audio.jsonl")
UA = "DJClaudeLocal/0.1"

# ---------------------------------------------------------------- emparejamiento con Deezer
def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s*[\(\[][^\)\]]*(feat|ft\.|with|con |remaster|version|versión|live|en vivo|edit|mix)[^\)\]]*[\)\]]", "", s)
    s = re.sub(r"\s+-\s+.*(remaster|version|versión|live|en vivo|edit|mix|sessions).*$", "", s)
    s = re.sub(r"\s+-\s+(con|feat|ft\.?|with)\s.*$", "", s)
    s = re.sub(r"[^a-z0-9ñ ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b: return 0.0
    if a == b: return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()

def sim_artista(a, b):
    a1, b1 = norm(a), norm(b)
    if a1 and b1 and (a1 in b1 or b1 in a1): return 1.0
    return sim(a, b)

class Limitador:
    """Cubo de fichas compartido: Deezer admite 50 consultas cada 5 s; usamos 8 por segundo."""
    def __init__(self, por_seg):
        self.int = 1.0 / por_seg; self.lock = threading.Lock(); self.prox = time.monotonic()
    def esperar(self):
        with self.lock:
            ahora = time.monotonic(); t = max(self.prox, ahora); self.prox = t + self.int
        if t > ahora: time.sleep(t - ahora)

LIM = Limitador(8)

def api(url, intentos=5):
    for n in range(intentos):
        LIM.esperar()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode("utf-8"))
            if isinstance(d, dict) and d.get("error"):
                if d["error"].get("code") == 4: time.sleep(5 + 5 * n); continue  # cuota: esperar y reintentar
                return d
            return d
        except Exception:  # noqa: BLE001
            time.sleep(2 + 3 * n)
    return {"error": {"message": "sin respuesta"}}

def buscar(titulo, artista, dur_ms):
    q1 = f'artist:"{artista}" track:"{titulo}"'
    q2 = f"{artista} {norm(titulo)}"
    mejor = None
    for q in (q1, q2):
        d = api("https://api.deezer.com/search?limit=10&q=" + urllib.parse.quote(q))
        for x in d.get("data", []) or []:
            st, sa = sim(titulo, x.get("title", "")), sim_artista(artista, x.get("artist", {}).get("name", ""))
            dd = abs(x.get("duration", 0) * 1000 - dur_ms) / 1000 if dur_ms else None
            puntaje = st + sa - (min(dd, 30) / 30 if dd is not None else 0.2)
            if mejor is None or puntaje > mejor[0]:
                mejor = (puntaje, x, st, sa, dd)
        if mejor and mejor[2] >= 0.85 and mejor[3] >= 0.8 and (mejor[4] is None or mejor[4] <= 5):
            break
    if not mejor: return None
    _, x, st, sa, dd = mejor
    ok = st >= 0.8 and sa >= 0.6 and (dd is None and st >= 0.9 and sa >= 0.9 or dd is not None and dd <= 6)
    return {"dz_id": x["id"], "dz_titulo": x.get("title"), "dz_artista": x.get("artist", {}).get("name"),
            "dz_album": x.get("album", {}).get("title"), "dz_dur": x.get("duration"), "dz_rank": x.get("rank"),
            "sim_titulo": round(st, 3), "sim_artista": round(sa, 3), "dif_dur_s": None if dd is None else round(dd, 1),
            "aceptado": bool(ok), "preview": x.get("preview")}

def bajar(url, carpeta):
    LIM.esperar()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    fd, ruta = tempfile.mkstemp(suffix=".mp3", dir=carpeta)
    with os.fdopen(fd, "wb") as o, urllib.request.urlopen(req, timeout=30) as r:
        o.write(r.read())
    return ruta

# ---------------------------------------------------------------- análisis con librosa (en procesos aparte)
KK_MAY = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KK_MEN = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

def analizar(ruta):
    import numpy as np, librosa
    try:
        y, sr = librosa.load(ruta, sr=22050, mono=True)
    finally:
        try: os.remove(ruta)
        except OSError: pass
    if len(y) < sr * 10: return {"error": "fragmento corto"}
    out = {"seg": round(len(y) / sr, 1)}
    oenv = librosa.onset.onset_strength(y=y, sr=sr)
    tempo, beats = librosa.beat.beat_track(onset_envelope=oenv, sr=sr)
    out["tempo"] = round(float(np.atleast_1d(tempo)[0]), 2)
    out["n_beats"] = int(len(beats))
    if len(beats) > 4:
        ib = np.diff(librosa.frames_to_time(beats, sr=sr)); out["beat_cv"] = round(float(np.std(ib) / np.mean(ib)), 4)
    # candidatos de tempo: picos de la autocorrelación del tempograma
    tg = librosa.feature.tempogram(onset_envelope=oenv, sr=sr)
    ac = tg.mean(axis=1); bpms = librosa.tempo_frequencies(tg.shape[0], sr=sr)
    m = (bpms >= 50) & (bpms <= 220)
    idx = np.where(m)[0]; vals = ac[idx]
    picos = [i for j, i in enumerate(idx) if 0 < j < len(idx) - 1 and vals[j] >= vals[j - 1] and vals[j] >= vals[j + 1]]
    picos.sort(key=lambda i: -ac[i])
    out["tempo_cand"] = [[round(float(bpms[i]), 1), round(float(ac[i]), 3)] for i in picos[:3]]
    out["pulso"] = round(float(ac[picos[0]] / (ac[0] + 1e-9)), 4) if picos else 0.0
    # tono: croma de la parte armónica contra los perfiles de Krumhansl-Kessler
    yh = librosa.effects.harmonic(y, margin=2.0)
    ch = librosa.feature.chroma_cqt(y=yh, sr=sr)
    cm = ch.mean(axis=1); out["croma"] = [round(float(v), 4) for v in cm]
    def corr(p, r): return float(np.corrcoef(np.roll(p, r), cm)[0, 1])
    sc = [(corr(KK_MAY, r), r, 1) for r in range(12)] + [(corr(KK_MEN, r), r, 0) for r in range(12)]
    sc.sort(reverse=True)
    out["key"], out["mode"], out["key_conf"] = sc[0][1], sc[0][2], round(sc[0][0] - sc[1][0], 4)
    # timbre, sonoridad y percusión
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    rms = librosa.feature.rms(S=S)[0]
    out["rms_db"] = round(float(20 * np.log10(np.mean(rms) + 1e-9)), 2)
    out["rms_std"] = round(float(np.std(rms) / (np.mean(rms) + 1e-9)), 4)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    pot = S ** 2; tot = pot.sum() + 1e-9
    out["graves"] = round(float(pot[freqs < 150].sum() / tot), 4)
    out["agudos"] = round(float(pot[freqs > 4000].sum() / tot), 4)
    out["centroide"] = round(float(librosa.feature.spectral_centroid(S=S, sr=sr).mean()), 1)
    out["ancho"] = round(float(librosa.feature.spectral_bandwidth(S=S, sr=sr).mean()), 1)
    out["rolloff"] = round(float(librosa.feature.spectral_rolloff(S=S, sr=sr).mean()), 1)
    out["planitud"] = round(float(librosa.feature.spectral_flatness(S=S).mean()), 5)
    out["zcr"] = round(float(librosa.feature.zero_crossing_rate(y).mean()), 5)
    out["contraste"] = [round(float(v), 3) for v in librosa.feature.spectral_contrast(S=S, sr=sr).mean(axis=1)]
    mf = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=20)
    out["mfcc_m"] = [round(float(v), 3) for v in mf.mean(axis=1)]
    out["mfcc_s"] = [round(float(v), 3) for v in mf.std(axis=1)]
    out["onset_m"] = round(float(oenv.mean()), 4); out["onset_s"] = round(float(oenv.std()), 4)
    eh = float(np.sum(yh ** 2)); ey = float(np.sum(y ** 2)) + 1e-9
    out["armonico"] = round(eh / ey, 4)
    return out

# ---------------------------------------------------------------- orquestación
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--muestra", type=int, default=0)
    ap.add_argument("--solo-spotify", action="store_true")
    ap.add_argument("--procesos", type=int, default=4)
    ap.add_argument("--hilos", type=int, default=6)
    ap.add_argument("--tmp", default=tempfile.gettempdir())
    ap.add_argument("--salida", default=SALIDA)
    a = ap.parse_args()
    filas = list(csv.DictReader(open(os.path.join(AQUI, "canciones.tsv"), encoding="utf-8"), delimiter="\t"))
    hechas = set()
    if os.path.exists(a.salida):
        for l in open(a.salida, encoding="utf-8"):
            try: hechas.add(json.loads(l)["id_cabina"])
            except Exception: pass  # noqa: BLE001
    if a.muestra:
        sp = [f for f in filas if f["sp_ene"] != ""]
        random.Random(26).shuffle(sp); filas = sp[:a.muestra]
    elif a.solo_spotify:
        filas = [f for f in filas if f["sp_ene"] != ""]
    else:  # primero las que tienen rasgos de Spotify (validación), después por reproducciones
        filas.sort(key=lambda f: (f["sp_ene"] == "", -int(f["plays"])))
    filas = [f for f in filas if f"{f['i']}:{f['id']}" not in hechas]
    print(f"pendientes {len(filas)} (ya hechas {len(hechas)})", file=sys.stderr, flush=True)
    os.makedirs(a.tmp, exist_ok=True)
    lock = threading.Lock(); salida = open(a.salida, "a", encoding="utf-8")
    cont = {"ok": 0, "sin_match": 0, "error": 0}; t0 = time.time()
    pp = cf.ProcessPoolExecutor(a.procesos)

    def escribir(reg):
        with lock:
            salida.write(json.dumps(reg, ensure_ascii=False) + "\n"); salida.flush()
            n = sum(cont.values())
            if n % 100 == 0:
                print(f"{n} canciones · {cont} · {n / (time.time() - t0):.2f}/s", file=sys.stderr, flush=True)

    def tarea(f):
        reg = {"id_cabina": f"{f['i']}:{f['id']}", "i": int(f["i"]), "id": f["id"]}
        try:
            m = buscar(f["titulo"], f["artista"], int(f["dur_ms"] or 0))
            if not m or not m["aceptado"] or not m.get("preview"):
                reg.update({"estado": "sin_match", "match": {k: v for k, v in (m or {}).items() if k != "preview"}})
                cont["sin_match"] += 1; escribir(reg); return
            info = api(f"https://api.deezer.com/track/{m['dz_id']}")
            prev = info.get("preview") or m["preview"]
            reg["match"] = {k: v for k, v in m.items() if k != "preview"}
            reg["deezer"] = {"isrc": info.get("isrc"), "bpm": info.get("bpm"), "gain": info.get("gain"),
                             "fecha": info.get("release_date"), "contrib": [c.get("name") for c in info.get("contributors", []) or []]}
            ruta = bajar(prev, a.tmp)
            res = pp.submit(analizar, ruta).result(timeout=180)
            if "error" in res:
                reg.update({"estado": "error", "error": res["error"]}); cont["error"] += 1
            else:
                reg.update({"estado": "ok", "audio": res}); cont["ok"] += 1
        except Exception as e:  # noqa: BLE001
            reg.update({"estado": "error", "error": repr(e)[:200]}); cont["error"] += 1
        escribir(reg)

    with cf.ThreadPoolExecutor(a.hilos) as tp:
        list(tp.map(tarea, filas))
    pp.shutdown()
    print(f"listo · {cont} · {time.time() - t0:.0f} s", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
