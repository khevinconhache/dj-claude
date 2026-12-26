"""Juez humano para el tono: el conjunto GiantSteps Key (Knees y colegas, ISMIR 2015; 604 fragmentos de música electrónica
de dos minutos con el tono anotado por personas).

Por qué: el juez de la ronda 3 fue lo que midió Spotify, que también es un algoritmo. Este conjunto dice qué analizador
acierta contra oídos humanos. Para que la comparación sea la de la cabina, cada analizador escucha 30 segundos del centro
del fragmento (como los de Deezer); madmom también escucha el fragmento entero, como referencia.
Analizadores: el actual (croma de librosa con Temperley sobre croma comprimido), Essentia con cinco perfiles y la red de
tono de madmom. Métrica: exacto, puntaje ponderado MIREX (mir_eval) y compatibilidad Camelot.
El audio se baja del respaldo oficial de la Universidad Johannes Kepler (el que usa el script del conjunto), se verifica su
md5, se analiza y se borra. Las anotaciones vienen del repositorio GiantSteps/giantsteps-key-dataset.
Uso: ~/.venvs/dj-audio/bin/python audio/giantsteps.py <carpeta del repositorio clonado> <carpeta temporal> [parte/partes, p. ej. 0/2]
"""
import hashlib, json, os, sys, time, urllib.request
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
REPO, TMP = sys.argv[1], sys.argv[2]
PARTE, PARTES = (int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "0/1").split("/"))  # para repartir en procesos
SALIDA = os.path.join(AQUI, "giantsteps_tono.jsonl")
BASE = "https://www.cp.jku.at/datasets/giantsteps/backup/"
UA = "DJClaudeLocal/0.1"
TEMP_MAY = [0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400]
TEMP_MEN = [0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330]
NOTAS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

def tono_actual(audio44):
    import librosa
    y = librosa.resample(audio44.astype(np.float32), orig_sr=44100, target_sr=22050)
    yh = librosa.effects.harmonic(y, margin=2.0)
    cm = librosa.feature.chroma_cqt(y=yh, sr=22050).mean(axis=1)
    c = np.log1p(10 * cm)
    sc = max([(float(np.corrcoef(np.roll(TEMP_MAY, r), c)[0, 1]), r, "major") for r in range(12)] +
             [(float(np.corrcoef(np.roll(TEMP_MEN, r), c)[0, 1]), r, "minor") for r in range(12)])
    return f"{NOTAS[sc[1]]} {sc[2]}"

def main():
    import essentia.standard as es
    from madmom.audio.signal import Signal
    from madmom.features.key import CNNKeyRecognitionProcessor, key_prediction_to_label
    cnn = CNNKeyRecognitionProcessor()
    hechas = set()
    if os.path.exists(SALIDA):
        for l in open(SALIDA, encoding="utf-8"): hechas.add(json.loads(l)["id"])
    ids = sorted(f[:-4] for f in os.listdir(os.path.join(REPO, "annotations", "key")) if f.endswith(".key"))
    ids = [x for k, x in enumerate(ids) if k % PARTES == PARTE]
    os.makedirs(TMP, exist_ok=True); out = open(SALIDA, "a", encoding="utf-8"); t0 = time.time(); n = 0
    for i in ids:
        if i in hechas: continue
        reg = {"id": i, "anotado": open(os.path.join(REPO, "annotations", "key", i + ".key"), encoding="utf-8").read().strip()}
        ruta = os.path.join(TMP, i + ".mp3")
        try:
            time.sleep(.5)
            req = urllib.request.Request(BASE + i + ".mp3", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r: data = r.read()
            md5 = open(os.path.join(REPO, "md5", i + ".md5"), encoding="utf-8").read().split()[0]
            if hashlib.md5(data).hexdigest() != md5: raise RuntimeError("md5 distinto")
            open(ruta, "wb").write(data)
            audio = es.MonoLoader(filename=ruta, sampleRate=44100)()
            ini = max(0, len(audio) // 2 - 15 * 44100); corte = audio[ini:ini + 30 * 44100]
            reg["actual_30s"] = tono_actual(corte)
            for prof in ("edma", "bgate", "temperley", "krumhansl", "shaath"):
                k, sc, _ = es.KeyExtractor(profileType=prof)(corte); reg[f"ess_{prof}_30s"] = f"{k} {sc}"
            reg["madmom_30s"] = key_prediction_to_label(cnn(Signal(corte, sample_rate=44100, num_channels=1)))
            reg["madmom_entero"] = key_prediction_to_label(cnn(Signal(audio, sample_rate=44100, num_channels=1)))
            reg["estado"] = "ok"
        except Exception as e:  # noqa: BLE001
            reg.update({"estado": "error", "error": repr(e)[:200]})
        finally:
            if os.path.exists(ruta): os.remove(ruta)
        out.write(json.dumps(reg, ensure_ascii=False) + "\n"); out.flush(); n += 1
        if n % 50 == 0: print(f"{n} fragmentos · {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
    print("listo", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
