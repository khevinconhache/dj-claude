"""Segunda medición de tono y tempo con herramientas del oficio.

Por qué: en la ronda 3 el tono fue lo más débil del analizador (39 % exacto contra Spotify) y es lo que más separa la
mezcla con audio propio (11 % de cambios mezclables) del techo con Spotify (29 %). Aquí se mide de nuevo con:
  - Essentia: KeyExtractor (HPCP) con cinco perfiles (edma, bgate, temperley, krumhansl, shaath), RhythmExtractor2013
    (multifeature) y el estimador de Percival;
  - madmom: la red convolucional de tono de Korzeniowski y Widmer y el tempo de su red recurrente de pulsos.
Vuelve a pedir a Deezer el fragmento de 30 s de cada canción ya emparejada (solo el id de Deezer viaja), lo analiza en la
Mac y lo borra. No se conserva audio. Retoma donde quedó.
Uso (entorno ~/.venvs/dj-audio):
  python audio/tono_tempo.py --validacion [--muestra 1000]   # canciones con rasgos de Spotify (para juzgar)
  python audio/tono_tempo.py --validacion --muestra 1000 --sin-tempo --procesos 1   # solo tono, poca memoria
  python audio/tono_tempo.py --solo-madmom-tono --salida audio/tono_resto.jsonl          # aplicar madmom a las canciones sin Spotify
  python audio/tono_tempo.py --solo-essentia edma --salida audio/tono_resto.jsonl        # o el perfil de Essentia que gane
Ojo con la memoria: cada proceso con la red de pulsos de madmom ocupa unos 450 MB; con seis procesos el intercambio
llevó el disco a 1,7 GB libres el 27-11. Correr de a uno o dos.
"""
import argparse, concurrent.futures as cf, csv, json, os, random, sys, tempfile, threading, time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from extraer import api, bajar  # noqa: E402  (mismo limitador de 8 consultas por segundo y mismo agente)

SALIDA = os.path.join(AQUI, "tono_tempo.jsonl")
_P = {}

def analizar(ruta, completo=True, con_tempo=True, perfil=None):
    import numpy as np
    import essentia.standard as es
    if perfil:  # solo el perfil de Essentia que ganó: sin cargar madmom
        try:
            audio = es.MonoLoader(filename=ruta, sampleRate=44100)()
            if len(audio) < 44100 * 5: return {"error": "fragmento corto"}
            k, sc, st = es.KeyExtractor(profileType=perfil)(audio)
            return {"dur": round(len(audio) / 44100, 1), f"ess_{perfil}": [f"{k} {sc}", round(float(st), 3)]}
        except Exception as e:  # noqa: BLE001
            return {"error": repr(e)[:200]}
        finally:
            try: os.remove(ruta)
            except OSError: pass
    from madmom.audio.signal import Signal
    from madmom.features.key import CNNKeyRecognitionProcessor, key_prediction_to_label
    if not _P:
        _P["key"] = CNNKeyRecognitionProcessor()
        if completo and con_tempo:
            from madmom.features.beats import RNNBeatProcessor
            from madmom.features.tempo import TempoEstimationProcessor
            _P["rnn"] = RNNBeatProcessor(); _P["tempo"] = TempoEstimationProcessor(fps=100)
    try:
        audio = es.MonoLoader(filename=ruta, sampleRate=44100)()
        if len(audio) < 44100 * 5: return {"error": "fragmento corto"}
        out = {"dur": round(len(audio) / 44100, 1)}
        sig = Signal(audio, sample_rate=44100, num_channels=1)
        p = _P["key"](sig)
        out["mm_tono"] = [key_prediction_to_label(p), round(float(np.max(p)), 3)]
        if completo:
            for prof in ("edma", "bgate", "temperley", "krumhansl", "shaath"):
                k, sc, st = es.KeyExtractor(profileType=prof)(audio)
                out[f"ess_{prof}"] = [f"{k} {sc}", round(float(st), 3)]
        if completo and con_tempo:
            bpm, _, conf, _, _ = es.RhythmExtractor2013(method="multifeature")(audio)
            out["ess_bpm"] = [round(float(bpm), 2), round(float(conf), 2)]
            out["ess_percival"] = round(float(es.PercivalBpmEstimator()(audio)), 2)
            t = _P["tempo"](_P["rnn"](sig))
            out["mm_tempo"] = [[round(float(a), 2), round(float(b), 3)] for a, b in t[:3]]
        return out
    except Exception as e:  # noqa: BLE001
        return {"error": repr(e)[:200]}
    finally:
        try: os.remove(ruta)
        except OSError: pass

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--validacion", action="store_true"); ap.add_argument("--todas", action="store_true")
    ap.add_argument("--muestra", type=int, default=0); ap.add_argument("--solo-madmom-tono", action="store_true")
    ap.add_argument("--sin-tempo", action="store_true", help="solo tono (Essentia y madmom): menos memoria")
    ap.add_argument("--solo-essentia", default=None, help="solo el tono de Essentia con este perfil (edma, bgate, temperley, krumhansl, shaath)")
    ap.add_argument("--procesos", type=int, default=3); ap.add_argument("--hilos", type=int, default=4)
    ap.add_argument("--tmp", default=tempfile.gettempdir()); ap.add_argument("--salida", default=SALIDA)
    a = ap.parse_args()
    sp = {f["id"] for f in csv.DictReader(open(os.path.join(AQUI, "canciones.tsv"), encoding="utf-8"), delimiter="\t") if f["sp_ene"] != ""}
    regs = {}
    for l in open(os.path.join(AQUI, "rasgos_audio.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r.get("estado") == "ok" and r.get("match", {}).get("dz_id"): regs[r["id"]] = r["match"]["dz_id"]
    ids = sorted(i for i in regs if (i in sp) == bool(a.validacion)) if not a.todas else sorted(regs)
    if a.muestra: random.Random(27).shuffle(ids); ids = ids[:a.muestra]
    hechas = set()
    if os.path.exists(a.salida):
        for l in open(a.salida, encoding="utf-8"):
            try:  # se reintentan los errores de red (02-12-2026); los de fragmento corto o sin fragmento no
                r = json.loads(l)
                if r.get("estado") == "ok" or "fragmento" in str(r.get("error", "")): hechas.add(r["id"])
            except Exception: pass  # noqa: BLE001
    ids = [i for i in ids if i not in hechas]
    print(f"pendientes {len(ids)} (ya hechas {len(hechas)})", file=sys.stderr, flush=True)
    os.makedirs(a.tmp, exist_ok=True)
    lock = threading.Lock(); salida = open(a.salida, "a", encoding="utf-8"); cont = {"ok": 0, "error": 0}; t0 = time.time()
    pp = cf.ProcessPoolExecutor(a.procesos)

    def tarea(i):
        reg = {"id": i, "dz_id": regs[i]}
        try:
            info = api(f"https://api.deezer.com/track/{regs[i]}")
            if not info.get("preview"): raise RuntimeError("sin fragmento")
            res = pp.submit(analizar, bajar(info["preview"], a.tmp), not a.solo_madmom_tono, not a.sin_tempo, a.solo_essentia).result(timeout=300)
            reg.update({"estado": "error", "error": res["error"]} if "error" in res else {"estado": "ok", **res})
        except Exception as e:  # noqa: BLE001
            reg.update({"estado": "error", "error": repr(e)[:200]})
        with lock:
            cont["ok" if reg["estado"] == "ok" else "error"] += 1
            salida.write(json.dumps(reg, ensure_ascii=False) + "\n"); salida.flush()
            n = sum(cont.values())
            if n % 50 == 0: print(f"{n} canciones · {cont} · {n / (time.time() - t0):.2f}/s", file=sys.stderr, flush=True)

    with cf.ThreadPoolExecutor(a.hilos) as tp:
        list(tp.map(tarea, ids))
    pp.shutdown()
    print(f"listo · {cont} · {time.time() - t0:.0f} s", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
